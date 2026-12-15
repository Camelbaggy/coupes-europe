#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Collecte des championnats nationaux via FotMob (données Opta brutes).

Utilise EXCLUSIVEMENT les pages SSR FotMob (`__NEXT_DATA__`) et le CDN brut Opta
(`data.fotmob.com/webcl/ltc/gsm/<id>_en_gen.json.gz`) via `enrichir_matchs`.
Aucun appel `/api/*` n'est jamais effectué.

Contraintes absolues :
  - Ne jamais copier les notes FotMob (`rating_title`, `rating`) ni le momentum
    FotMob (`content.momentum`) : tout est calculé en interne par
    `ratings.rate_matches` et `uefa.compute_momentum`.
  - Identifiants propres sans collision avec ESPN : `fm-<id>` et `fm_id`
    (jamais `espn_id` sur les objets FotMob).
  - Contrat public aligné sur `ligues.py` (`scoreboard`, `match_de_base`,
    `completer_match`, `classement_complet`, `classement`, `equipes`, `saison`,
    `effectif`, `meta_equipe`, `historique_classement`).
"""

import argparse
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

import enrichir_matchs
import ligues
import uefa
from netutil import FLAG_CODES

try:
    from zoneinfo import ZoneInfo
    _PARIS = ZoneInfo("Europe/Paris")
except Exception:  # pragma: no cover
    _PARIS = timezone(timedelta(hours=1))

SOURCE = "FotMob (Opta)"

# Caches mémoire par processus (évite de recharger plusieurs fois la même page SSR)
_FIXTURES_BRUT: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
_FIXTURES_SAISON_DEF: Dict[str, str] = {}
_FIXTURES_SAISONS_DISPO: Dict[str, List[str]] = {}

_TABLES_BRUT: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]] = {}
_TABLES_SAISON_DEF: Dict[str, str] = {}
_TABLES_SAISONS_DISPO: Dict[str, List[str]] = {}

_EQUIPES_BRUT: Dict[str, Dict[str, Any]] = {}

# Correspondance codes ISO-3 / noms de pays FotMob -> clés de `netutil.FLAG_CODES`
_ISO3_VERS_FLAG: Dict[str, str] = {
    "ARE": "UAE",
    "AGO": "ANG",
    "BGD": "BAN",
    "BGR": "BUL",
    "BHR": "BHR",
    "BFA": "BFA",
    "CAF": "CTA",
    "CHE": "SUI",
    "CHL": "CHI",
    "COG": "CGO",
    "CRI": "CRC",
    "DEU": "GER",
    "DNK": "DEN",
    "DZA": "ALG",
    "FJI": "FIJ",
    "GBR": "ENG",
    "GIN": "GUI",
    "GMB": "GAM",
    "GNQ": "EQG",
    "GRC": "GRE",
    "GTM": "GUA",
    "HND": "HON",
    "HRV": "CRO",
    "HTI": "HAI",
    "IRN": "IRN",
    "KWT": "KUW",
    "LBY": "LBY",
    "MDG": "MAD",
    "MRT": "MTN",
    "MUS": "MRI",
    "MWI": "MWI",
    "NER": "NIG",
    "NLD": "NED",
    "OMN": "OMA",
    "PHL": "PHI",
    "PRT": "POR",
    "PRY": "PAR",
    "PSE": "PLE",
    "PYF": "TAH",
    "SAU": "KSA",
    "SDN": "SUD",
    "SLB": "SOL",
    "SLV": "SLV",
    "TCD": "CHA",
    "TGO": "TOG",
    "TTO": "TRI",
    "TZA": "TAN",
    "URY": "URU",
    "VNM": "VIE",
    "VUT": "VAN",
    "ZAF": "RSA",
    "ZMB": "ZAM",
    "ZWE": "ZIM",
}

_NOM_PAYS_VERS_FLAG: Dict[str, str] = {
    "algeria": "ALG",
    "algerie": "ALG",
    "argentina": "ARG",
    "australia": "AUS",
    "austria": "AUT",
    "belgium": "BEL",
    "brazil": "BRA",
    "cameroon": "CMR",
    "canada": "CAN",
    "croatia": "CRO",
    "denmark": "DEN",
    "dr congo": "COD",
    "egypt": "EGY",
    "egypte": "EGY",
    "england": "ENG",
    "fiji": "FIJ",
    "france": "FRA",
    "germany": "GER",
    "ghana": "GHA",
    "greece": "GRE",
    "ireland": "IRL",
    "italy": "ITA",
    "ivory coast": "CIV",
    "japan": "JPN",
    "korea republic": "KOR",
    "south korea": "KOR",
    "morocco": "MAR",
    "maroc": "MAR",
    "netherlands": "NED",
    "new zealand": "NZL",
    "nigeria": "NGA",
    "norway": "NOR",
    "papua new guinea": "PNG",
    "portugal": "POR",
    "qatar": "QAT",
    "saudi arabia": "KSA",
    "scotland": "SCO",
    "senegal": "SEN",
    "solomon islands": "SOL",
    "south africa": "RSA",
    "spain": "ESP",
    "sweden": "SWE",
    "switzerland": "SUI",
    "tahiti": "TAH",
    "tunisia": "TUN",
    "tunisie": "TUN",
    "turkey": "TUR",
    "turkiye": "TUR",
    "uae": "UAE",
    "united arab emirates": "UAE",
    "united states": "USA",
    "usa": "USA",
    "vanuatu": "VAN",
    "wales": "WAL",
}


# ------------------------------------------------------------------------------
# Utilitaires généraux
# ------------------------------------------------------------------------------
def _fm_league_id(lg: str) -> str:
    cfg = ligues.LIGUES.get(lg) or {}
    fm_id = cfg.get("fm_id") or cfg.get("fotmob_id") or ""
    return str(fm_id).strip()


def saison_fotmob(lg: str, annee: int) -> str:
    """Libellé de saison FotMob : `str(annee)` si `annee_civile`, sinon `f'{annee}/{annee + 1}'`."""
    cfg = ligues.LIGUES.get(lg) or {}
    if cfg.get("annee_civile"):
        return str(annee)
    return f"{annee}/{annee + 1}"


def _dt(iso: str) -> Optional[datetime]:
    try:
        s = (iso or "").strip()
        if not s:
            return None
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except ValueError:
        return None


def _kickoff_paris(iso: str) -> str:
    d = _dt(iso)
    return d.astimezone(_PARIS).strftime("%d/%m %H:%M") if d else ""


def _team_logo(tid: str) -> str:
    return f"https://images.fotmob.com/image_resources/logo/teamlogo/{tid}_small.png" if tid else ""


def _player_photo(pid: str) -> str:
    return f"https://images.fotmob.com/image_resources/playerimages/{pid}.png" if pid else ""


def _resoudre_code_pays(ccode: str, cname: str = "") -> str:
    """Convertit un code pays ou nom de pays FotMob vers une clé de `FLAG_CODES`."""
    cc = (ccode or "").strip().upper()
    if cc in FLAG_CODES:
        return cc
    if cc in _ISO3_VERS_FLAG:
        return _ISO3_VERS_FLAG[cc]
    if len(cc) == 2:
        low = cc.lower()
        for k, v in FLAG_CODES.items():
            if v == low:
                return k
    cn = (cname or "").strip().lower()
    if cn in _NOM_PAYS_VERS_FLAG:
        return _NOM_PAYS_VERS_FLAG[cn]
    return cc


def _extraire_journee(ev: Dict[str, Any]) -> Optional[int]:
    for val in (ev.get("round"), ev.get("roundName")):
        s = str(val if val is not None else "").strip()
        if re.fullmatch(r"\d+", s):
            return int(s)
    return None


def _extraire_selected_season(pp: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> str:
    if isinstance(data, dict) and data.get("selectedSeason"):
        return str(data["selectedSeason"])
    det = pp.get("details") or {}
    if isinstance(det, dict) and det.get("selectedSeason"):
        return str(det["selectedSeason"])
    if pp.get("selectedSeason"):
        return str(pp["selectedSeason"])
    return ""


# ------------------------------------------------------------------------------
# Fixtures & matchs du jour
# ------------------------------------------------------------------------------
def _charger_fixtures(lg: str, s_key: str) -> Tuple[List[Dict[str, Any]], str]:
    """Charge et met en cache les fixtures brutes (`allMatches`) d'une ligue/saison."""
    fm_id = _fm_league_id(lg)
    if not fm_id:
        return [], "erreur"
    if (fm_id, s_key) in _FIXTURES_BRUT:
        return _FIXTURES_BRUT[(fm_id, s_key)], "ok"

    # Charger d'abord la page par défaut si pas encore vue pour connaître `selectedSeason`
    if fm_id not in _FIXTURES_SAISON_DEF:
        pp, st = enrichir_matchs._fm_page_props(f"https://www.fotmob.com/leagues/{fm_id}/fixtures/x")
        if st != "ok" or not isinstance(pp, dict):
            return [], "erreur"
        sel = _extraire_selected_season(pp)
        avail = [str(s) for s in (pp.get("allAvailableSeasons") or [])]
        matches_def = list((pp.get("fixtures") or {}).get("allMatches") or [])
        _FIXTURES_SAISONS_DISPO[fm_id] = avail
        if sel:
            _FIXTURES_SAISON_DEF[fm_id] = sel
            _FIXTURES_BRUT[(fm_id, sel)] = matches_def
        else:
            _FIXTURES_SAISON_DEF[fm_id] = s_key
            _FIXTURES_BRUT[(fm_id, s_key)] = matches_def

    if (fm_id, s_key) in _FIXTURES_BRUT:
        return _FIXTURES_BRUT[(fm_id, s_key)], "ok"

    avail = _FIXTURES_SAISONS_DISPO.get(fm_id) or []
    if avail and s_key not in avail:
        _FIXTURES_BRUT[(fm_id, s_key)] = []
        return [], "ok"

    q = urllib.parse.quote(s_key, safe="")
    pp2, st2 = enrichir_matchs._fm_page_props(f"https://www.fotmob.com/leagues/{fm_id}/fixtures/x?season={q}")
    if st2 != "ok" or not isinstance(pp2, dict):
        return [], "erreur"
    matches_s = list((pp2.get("fixtures") or {}).get("allMatches") or [])
    _FIXTURES_BRUT[(fm_id, s_key)] = matches_s
    return matches_s, "ok"


def scoreboard(lg: str, jour: str) -> Tuple[List[Dict[str, Any]], str]:
    """Matchs bruts FotMob d'une ligue pour `jour` (AAAA-MM-JJ, heure Europe/Paris)."""
    fm_id = _fm_league_id(lg)
    if not fm_id:
        return [], "erreur"
    annee = ligues.saison_de(jour, lg)
    s_req = saison_fotmob(lg, annee)
    ms, st = _charger_fixtures(lg, s_req)
    if st != "ok":
        return [], "erreur"

    cands = list(ms)
    # Autour du 31 décembre (ex. `ofcpl` ou année civile), vérifier aussi la saison par défaut déjà chargée
    cfg = ligues.LIGUES.get(lg) or {}
    if lg == "ofcpl" or cfg.get("annee_civile"):
        s_def = _FIXTURES_SAISON_DEF.get(fm_id)
        if s_def and s_def != s_req and (fm_id, s_def) in _FIXTURES_BRUT:
            cands.extend(_FIXTURES_BRUT[(fm_id, s_def)])

    out: List[Dict[str, Any]] = []
    vus: Set[str] = set()
    for ev in cands:
        mid = str(ev.get("id") or "")
        if not mid or mid in vus:
            continue
        utc = str(((ev.get("status") or {}).get("utcTime")) or "")
        if enrichir_matchs._paris_date(utc) == jour:
            vus.add(mid)
            out.append(ev)
    return out, "ok"


def _statut_fr(st: Dict[str, Any]) -> Tuple[str, bool]:
    """Traduit `ev['status']` FotMob vers `(libellé FR, finished)`."""
    reason = st.get("reason") or {}
    short = str(reason.get("short") or "").strip()
    long_ = str(reason.get("long") or "").strip()
    s_key = str(reason.get("shortKey") or "").strip().lower()
    l_key = str(reason.get("longKey") or "").strip().lower()
    sl = short.lower()
    ll = long_.lower()

    if sl in ("ppd", "postponed") or "postponed" in ll or "postponed" in s_key or "postponed" in l_key:
        return "Reporté", False
    if sl in ("aban.", "aban", "abandoned") or "abandoned" in ll or "abandoned" in s_key or "abandoned" in l_key:
        return "Arrêté", False
    if sl in ("canc.", "canc", "cancelled", "canceled") or "cancel" in ll or "cancel" in s_key or st.get("cancelled"):
        return "Annulé", False
    if sl in ("ft", "aet", "pen", "ap") or st.get("finished"):
        return "Terminé", True
    if sl == "ht" or "halftime" in s_key or "half-time" in ll or "halftime" in ll:
        return "Mi-temps", False
    if sl == "live" or st.get("started"):
        return "En cours", False
    return "À venir", False


def _scores_ev(ev: Dict[str, Any]) -> Tuple[int, int, Optional[Tuple[int, int]]]:
    """Retourne `(score_home_int, score_away_int, (sh, sa) ou None)`."""
    h = ev.get("home") or {}
    a = ev.get("away") or {}
    st = ev.get("status") or {}
    hs, as_ = h.get("score"), a.get("score")
    if hs is not None and as_ is not None:
        try:
            sh, sa = int(hs), int(as_)
            return sh, sa, (sh, sa)
        except (TypeError, ValueError):
            pass
    sc = enrichir_matchs._parse_score_str(st.get("scoreStr") or "")
    if sc is not None:
        return sc[0], sc[1], sc
    return 0, 0, None


def _equipe_match(side_obj: Dict[str, Any], lg: str, score: int) -> Dict[str, Any]:
    cfg = ligues.LIGUES[lg]
    pays = cfg["country"]
    tid = str(side_obj.get("id") or "")
    short_raw = str(side_obj.get("shortName") or "").strip()
    full_raw = str(side_obj.get("name") or "").strip()
    return {
        "flag": FLAG_CODES.get(pays, ""),
        "country_name": cfg["country_name"],
        "id": f"fm-{tid}",
        "fm_id": tid,
        "name": short_raw or full_raw,
        "official_name": full_raw or short_raw,
        "short": short_raw or full_raw,
        "country": pays,
        "is_french": pays == "FRA",
        "logo": _team_logo(tid),
        "score": score,
    }


def match_de_base(lg: str, ev: Dict[str, Any]) -> Dict[str, Any]:
    """Convertit une fixture brute FotMob au schéma exact de `ligues.match_de_base`."""
    mid = str(ev.get("id") or "")
    st = ev.get("status") or {}
    utc = str(st.get("utcTime") or "")
    status_fr, fini = _statut_fr(st)
    finished = bool(fini) and not st.get("cancelled") and status_fr not in ("Reporté", "Annulé", "Arrêté")
    sh, sa, _ = _scores_ev(ev)
    journee = _extraire_journee(ev)
    return {
        "match_id": f"fm-{mid}",
        "fm_id": mid,
        "ligue": lg,
        "date": enrichir_matchs._paris_date(utc),
        "date_utc": utc,
        "kickoff": _kickoff_paris(utc),
        "status": status_fr,
        "finished": finished,
        "matchday": f"Journée {journee}" if journee is not None else "",
        "journee": journee,
        "venue": "",
        "attendance": None,
        "player_of_match": "",
        "penalties": "",
        "home_team": _equipe_match(ev.get("home") or {}, lg, sh),
        "away_team": _equipe_match(ev.get("away") or {}, lg, sa),
        "events": [],
        "goals": [],
        "momentum": [],
        "lineups": {},
        "players": {},
        "stats": {"all": [], "1st": [], "2nd": []},
        "stage": "league",
        "is_french_match": False,
    }


# ------------------------------------------------------------------------------
# Match complet (`completer_match`)
# ------------------------------------------------------------------------------
def _extraire_events_goals_fotmob(content: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Extrait `(events, goals)` depuis `matchFacts.events.events` même sans compos/playerStats."""
    events_raw = ((content.get("matchFacts") or {}).get("events") or {}).get("events") or []
    goals_list: List[Dict[str, Any]] = []
    evs_list: List[Dict[str, Any]] = []
    sh_sc = sa_sc = 0

    for ev in events_raw:
        et = str(ev.get("type") or "")
        if ev.get("isPenaltyShootoutEvent"):
            continue
        mb = int(ev.get("time") or 0)
        ma = ev.get("overloadTime")
        lbl = enrichir_matchs._minute_label(mb, int(ma) if ma else None)
        side = "home" if ev.get("isHome") else "away"
        if et == "Goal":
            if side == "home":
                sh_sc += 1
            else:
                sa_sc += 1
            pl = ev.get("player") or {}
            pid = f"fm-{pl.get('id')}" if pl.get("id") else ""
            sc_name = str(pl.get("name") or ev.get("nameStr") or "")
            ast_obj = ev.get("assistInput") or ev.get("assistStr") or ""
            ap = ev.get("assistPlayer") or {}
            aid_num = ap.get("id") or ev.get("assistPlayerId")
            aid = f"fm-{aid_num}" if aid_num else ""
            is_pen = bool(ev.get("isPenalty")) or str(ev.get("goalDescriptionKey") or "").lower() == "penalty"
            kind = "og" if ev.get("ownGoal") else "pen" if is_pen else ""
            goals_list.append({
                "minute": lbl,
                "scorer": sc_name,
                "assist": str(ast_obj) or None,
                "team": side,
                "kind": kind,
                "scorer_id": pid,
                "assist_id": aid,
                "base_minute": mb,
                "phase": enrichir_matchs._phase_de(mb),
                "score_after": f"{sh_sc}-{sa_sc}",
            })
            evs_list.append({
                "minute": mb,
                "minute_label": lbl,
                "type": "goal",
                "team": side,
                "player": sc_name,
                "player_id": pid,
                "detail": "Penalty" if kind == "pen" else "CSC" if kind == "og" else "But",
                "other_id": aid,
            })
        elif et == "Card":
            pl = ev.get("player") or {}
            pid = f"fm-{pl.get('id')}" if pl.get("id") else ""
            c_txt = str(ev.get("card") or "").lower()
            is_red = "red" in c_txt
            evs_list.append({
                "minute": mb,
                "minute_label": lbl,
                "type": "red_card" if is_red else "yellow_card",
                "team": side,
                "player": str(pl.get("name") or ev.get("nameStr") or ""),
                "player_id": pid,
                "detail": "Carton rouge" if is_red else "Carton jaune",
            })
        elif et == "Substitution":
            swap = ev.get("swap") or []
            if len(swap) >= 2:
                pin, pout = swap[0] or {}, swap[1] or {}
                pid_in = f"fm-{pin.get('id')}" if pin.get("id") else ""
                pid_out = f"fm-{pout.get('id')}" if pout.get("id") else ""
                evs_list.append({
                    "minute": mb,
                    "minute_label": lbl,
                    "type": "sub",
                    "team": side,
                    "player": str(pin.get("name") or ""),
                    "player_id": pid_in,
                    "other_id": pid_out,
                    "detail": f"Remplace {pout.get('name') or ''}",
                })
    return evs_list, goals_list


def _parse_attendance(val: Any) -> Optional[int]:
    if isinstance(val, dict):
        val = val.get("attendance") or val.get("value")
    if isinstance(val, int) and not isinstance(val, bool) and val > 0:
        return val
    if isinstance(val, str):
        digits = re.sub(r"[^\d]", "", val)
        if digits and int(digits) > 0:
            return int(digits)
    return None


def _nb_joueurs_stats_reelles(match: Dict[str, Any]) -> int:
    """Compte les joueurs ayant au moins une vraie stat Opta au-delà de minutes/cartons."""
    n = 0
    for p in (match.get("players") or {}).values():
        st = p.get("stats") or {}
        if any(k not in ("minutes_played_official", "yellow_cards", "red_cards") and v not in (None, 0, 0.0)
               for k, v in st.items()):
            n += 1
    return n


def completer_match(lg: str, match: Dict[str, Any], avec_stats_joueurs: bool = True) -> str:
    """Complète un match FotMob (stade, affluence, couleurs, compos, events/goals, stats Opta, momentum)."""
    detail = enrichir_matchs._fm_match_detail(str(match["fm_id"]))
    if detail is None:
        return "erreur"

    pp = detail.get("pageProps") or {}
    gen = pp.get("general") or {}
    cont = pp.get("content") or {}
    mf = cont.get("matchFacts") or {}
    ib = mf.get("infoBox") or {}
    ltc = detail.get("ltc") or []

    st_box = ib.get("Stadium") or {}
    if isinstance(st_box, dict) and st_box.get("name"):
        match["venue"] = str(st_box["name"]).strip()
    att = _parse_attendance(ib.get("Attendance"))
    if att is not None:
        match["attendance"] = att

    dark_colors = (gen.get("teamColors") or {}).get("darkMode") or {}
    for side in ("home", "away"):
        col = str(dark_colors.get(side) or "").strip()
        if re.fullmatch(r"[0-9a-fA-F]{6}", col):
            col = "#" + col
        if re.fullmatch(r"#[0-9a-fA-F]{6}", col):
            match[f"{side}_team"]["shirt_color"] = col.lower()

    ps_fm = cont.get("playerStats") or {}
    lu_fm = cont.get("lineup") or {}
    a_starters = bool((lu_fm.get("homeTeam") or {}).get("starters") or (lu_fm.get("awayTeam") or {}).get("starters"))

    # Si `playerStats` est vide mais que les titulaires sont présents, construire compos + events/goals sans `notes_source`
    if not ps_fm and a_starters and not match.get("players"):
        enrichir_matchs._construire_compos_fotmob(match, cont)

    _, a_eu_joueurs = enrichir_matchs._appliquer_fotmob(match, detail, lg)

    # Si ni `playerStats` ni `starters` (ou pas d'events extraits), extraire `events` et `goals` sans inventer de compos
    if not match.get("events") and not match.get("goals"):
        evs, goals = _extraire_events_goals_fotmob(cont)
        if evs:
            match["events"] = evs
        if goals:
            match["goals"] = goals

    lu = match.get("lineups") or {}
    if lu.get("home_formation"):
        match["home_team"]["formation"] = lu["home_formation"]
    if lu.get("away_formation"):
        match["away_team"]["formation"] = lu["away_formation"]

    nb_stats_reelles = _nb_joueurs_stats_reelles(match)
    reduit = ligues.flux_reduit(lg) or not a_eu_joueurs or nb_stats_reelles < 10 or not match.get("momentum")
    if not avec_stats_joueurs:
        reduit = True

    if reduit:
        match["flux"] = "reduit"
        match["source"] = "FotMob"
        if not a_eu_joueurs or nb_stats_reelles < 10:
            match.pop("notes_source", None)
    else:
        match.pop("flux", None)
        match["source"] = SOURCE
        if ltc:
            match["actions_opta"] = len(ltc)

    # Complément LFP (Ligue 3) : stats d'équipe, stade, affluence, arbitre, compos avec poste, buteurs / passeurs.
    if (ligues.LIGUES.get(lg) or {}).get("lfp"):
        import lfp_matchs
        lfp_matchs.appliquer(match, int(ligues.LIGUES[lg]["lfp"]))

    h, a = match["home_team"], match["away_team"]
    sh, sa = int(h.get("score") or 0), int(a.get("score") or 0)
    goals = match.get("goals") or []
    reconst = goals[-1]["score_after"] if goals else "0-0"
    if (sh > 0 or sa > 0 or goals) and reconst != f"{sh}-{sa}":
        match["buts_incomplets"] = True

    return "ok"


# ------------------------------------------------------------------------------
# Classement & équipes
# ------------------------------------------------------------------------------
def _zone_depuis_legende(title: str, tkey: str) -> Optional[str]:
    txt = (title or "").strip().lower()
    tk = (tkey or "").strip().lower()
    if not txt and not tk:
        return None
    if ("relegation" in txt and ("playoff" in txt or "qual" in txt or "barrage" in txt)) or "relegationqual" in tk:
        return "barrage"
    if "relegation" in txt or "relegation" in tk:
        return "relegation"
    if "promotion" in txt and ("playoff" in txt or "qual" in txt or "barrage" in txt):
        return "barrage_promo"
    if "promotion" in txt or "promotion" in tk:
        return "promotion"
    if "europa" in txt or "afccup" in tk or "champions league two" in txt or "confederation" in txt:
        return "uel"
    if "conference" in txt:
        return "uecl"
    if ("champions" in txt and "championship" not in txt) or ("champions" in tk and "championship" not in tk):
        return "ucl"
    if "championship" in txt or "playoff" in txt or "qualification" in txt:
        return "barrage_promo"
    return None


def _legende_pour_ligne(idx0: int, qual_color: str, legend: List[Dict[str, Any]]) -> Tuple[Optional[str], str]:
    qc = (qual_color or "").strip().lower()
    if qc:
        for leg in legend:
            if str(leg.get("color") or "").strip().lower() == qc and idx0 in (leg.get("indices") or []):
                title = str(leg.get("title") or "").strip()
                return _zone_depuis_legende(title, str(leg.get("tKey") or "")), title
        for leg in legend:
            if str(leg.get("color") or "").strip().lower() == qc and not leg.get("indices"):
                title = str(leg.get("title") or "").strip()
                return _zone_depuis_legende(title, str(leg.get("tKey") or "")), title
    for leg in legend:
        if idx0 in (leg.get("indices") or []):
            title = str(leg.get("title") or "").strip()
            return _zone_depuis_legende(title, str(leg.get("tKey") or "")), title
    return None, ""


def _parse_table_rows(
    entries: List[Dict[str, Any]],
    pays: str,
    country_name: str,
    legend: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Convertit un tableau FotMob (`table.all`) vers les lignes du classement `ligues`."""
    leg_list = legend or []
    rows: List[Dict[str, Any]] = []
    for pos_i, e in enumerate(entries or []):
        if e.get("idx") is None and e.get("id") is None:
            continue
        tid = str(e.get("id") or "")
        rank = int(e["idx"]) if e.get("idx") is not None else (pos_i + 1)
        sc = enrichir_matchs._parse_score_str(e.get("scoresStr") or "")
        gf, ga = sc if sc is not None else (0, 0)
        gd_raw = e.get("goalConDiff")
        gd_val = int(gd_raw) if gd_raw is not None else (gf - ga)
        gd_str = f"+{gd_val}" if gd_val > 0 else str(gd_val)

        idx0 = rank - 1 if e.get("idx") is not None else pos_i
        zone, zone_lib = _legende_pour_ligne(idx0, str(e.get("qualColor") or ""), leg_list)

        row: Dict[str, Any] = {
            "rank": rank,
            "team_id": f"fm-{tid}",
            "team": str(e.get("name") or e.get("shortName") or "").strip(),
            "short_name": str(e.get("shortName") or e.get("name") or "").strip(),
            "country": pays,
            "country_name": country_name,
            "flag": FLAG_CODES.get(pays, ""),
            "logo": _team_logo(tid),
            "is_french": pays == "FRA",
            "played": int(e.get("played") or 0),
            "won": int(e.get("wins") or 0),
            "drawn": int(e.get("draws") or 0),
            "lost": int(e.get("losses") or 0),
            "gf": gf,
            "ga": ga,
            "gd": gd_str,
            "points": int(e.get("pts") or 0),
        }
        if zone:
            row["zone"] = zone
        if zone_lib:
            row["zone_libelle"] = zone_lib
        ded = e.get("deduction")
        if ded is not None and str(ded).strip().lstrip("-").isdigit() and int(ded) != 0:
            row["penalite"] = int(ded)
        rows.append(row)
    rows.sort(key=lambda r: r["rank"])
    return rows


def _extraire_table_data(pp: Dict[str, Any]) -> Dict[str, Any]:
    tbl = pp.get("table")
    if isinstance(tbl, list) and tbl:
        first = tbl[0] if isinstance(tbl[0], dict) else {}
        return first.get("data") if isinstance(first.get("data"), dict) else first
    if isinstance(tbl, dict):
        return tbl.get("data") if isinstance(tbl.get("data"), dict) else tbl
    return {}


def _parser_bloc_table(pp: Dict[str, Any], lg: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    cfg = ligues.LIGUES[lg]
    pays, country_name = cfg["country"], cfg["country_name"]
    data = _extraire_table_data(pp)
    if not data:
        return [], []

    legend_top = data.get("legend") or []
    all_entries = (data.get("table") or {}).get("all")
    if isinstance(all_entries, list) and all_entries:
        rows = _parse_table_rows(all_entries, pays, country_name, legend_top)
        return rows, []

    tables = data.get("tables") or []
    poules_brut: List[Dict[str, Any]] = []
    for i, t in enumerate(tables, 1):
        entries = (t.get("table") or {}).get("all") or []
        if not entries:
            continue
        sub_rows = _parse_table_rows(entries, pays, country_name, t.get("legend") or legend_top)
        if sub_rows:
            poules_brut.append({
                "nom": str(t.get("leagueName") or f"Poule {i}"),
                "ligue": lg,
                "rows": sub_rows,
            })
    if not poules_brut:
        return [], []
    rows = list(poules_brut[0]["rows"])
    poules = poules_brut if len(poules_brut) > 1 else []
    return rows, poules


def classement_complet(lg: str, annee: Optional[int] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Lit `/leagues/<fm_id>/table/x` (ou `?season=...`) et retourne `(rows, poules, statut)`."""
    fm_id = _fm_league_id(lg)
    if not fm_id:
        return [], [], "erreur"

    if fm_id not in _TABLES_SAISON_DEF:
        pp, st = enrichir_matchs._fm_page_props(f"https://www.fotmob.com/leagues/{fm_id}/table/x")
        if st != "ok" or not isinstance(pp, dict):
            return [], [], "erreur"
        data = _extraire_table_data(pp)
        sel = _extraire_selected_season(pp, data)
        avail = [str(s) for s in (pp.get("allAvailableSeasons") or [])]
        _TABLES_SAISONS_DISPO[fm_id] = avail
        rows_def, poules_def = _parser_bloc_table(pp, lg)
        if sel:
            _TABLES_SAISON_DEF[fm_id] = sel
            _TABLES_BRUT[(fm_id, sel)] = (rows_def, poules_def)
        else:
            _TABLES_SAISON_DEF[fm_id] = "__default__"
            _TABLES_BRUT[(fm_id, "__default__")] = (rows_def, poules_def)

    if annee is None:
        s_key = _TABLES_SAISON_DEF[fm_id]
        rows, poules = _TABLES_BRUT.get((fm_id, s_key), ([], []))
        return rows, poules, "ok"

    s_req = saison_fotmob(lg, annee)
    if (fm_id, s_req) in _TABLES_BRUT:
        rows, poules = _TABLES_BRUT[(fm_id, s_req)]
        return rows, poules, "ok"

    avail = _TABLES_SAISONS_DISPO.get(fm_id) or []
    if avail and s_req not in avail:
        return [], [], "absent"

    q = urllib.parse.quote(s_req, safe="")
    pp2, st2 = enrichir_matchs._fm_page_props(f"https://www.fotmob.com/leagues/{fm_id}/table/x?season={q}")
    if st2 != "ok" or not isinstance(pp2, dict):
        return [], [], "erreur"
    rows_s, poules_s = _parser_bloc_table(pp2, lg)
    _TABLES_BRUT[(fm_id, s_req)] = (rows_s, poules_s)
    return rows_s, poules_s, "ok"


def classement(lg: str) -> Tuple[List[Dict[str, Any]], str]:
    """Classement principal seul `(rows, statut)`."""
    rows, _poules, st = classement_complet(lg)
    return rows, st


def equipes(lg: str) -> Dict[str, List[str]]:
    """Retourne `{tid_brut: [team, short_name]}` pour toutes les équipes (`rows` + `poules`)."""
    rows, poules, st = classement_complet(lg)
    if st != "ok":
        return {}
    out: Dict[str, List[str]] = {}
    toutes = list(rows) + [r for p in poules for r in (p.get("rows") or [])]
    for r in toutes:
        tid = str(r.get("team_id") or "").removeprefix("fm-")
        if not tid:
            continue
        if tid not in out:
            noms = [x for x in (r.get("team"), r.get("short_name")) if x]
            out[tid] = noms if len(noms) == 2 else [str(r.get("team") or ""), str(r.get("short_name") or r.get("team") or "")]
    return out


# ------------------------------------------------------------------------------
# Saison complète (`run_ligues` / `classement_ligue` / `fiches_ligues`)
# ------------------------------------------------------------------------------
def saison(lg: str, annee: int, clubs: Optional[Dict[str, List[str]]] = None) -> Optional[List[Dict[str, Any]]]:
    """Tous les matchs de la saison `saison_fotmob(lg, annee)` au format attendu par `run_ligues` / `classement_ligue`."""
    del clubs  # FotMob fournit toute la ligue en un seul appel `/fixtures/x`
    ms, st = _charger_fixtures(lg, saison_fotmob(lg, annee))
    if st != "ok":
        return None
    out: List[Dict[str, Any]] = []
    for ev in ms:
        mid = str(ev.get("id") or "")
        h_obj = ev.get("home") or {}
        a_obj = ev.get("away") or {}
        h_id = str(h_obj.get("id") or "")
        a_id = str(a_obj.get("id") or "")
        if not mid or not h_id or not a_id:
            continue
        m = match_de_base(lg, ev)
        _, _, sc = _scores_ev(ev)
        entree: Dict[str, Any] = {
            "id": f"fm-{mid}",
            "fm_id": mid,
            "home": h_id,
            "away": a_id,
            "date_utc": m["date_utc"],
            "score": sc if m["finished"] and sc is not None else None,
            "statut": m["status"],
            "equipes": [m["home_team"], m["away_team"]],
            "stade": "",
        }
        if m.get("journee") is not None:
            entree["journee"] = m["journee"]
        out.append(entree)
    out.sort(key=lambda x: x["date_utc"])
    return out


# ------------------------------------------------------------------------------
# Fiches d'équipe et effectifs (`/teams/<id>/squad/x`)
# ------------------------------------------------------------------------------
def _charger_equipe(team_id: str) -> Optional[Dict[str, Any]]:
    tid = str(team_id).removeprefix("fm-").strip()
    if not tid:
        return None
    if tid in _EQUIPES_BRUT:
        return _EQUIPES_BRUT[tid]
    pp, st = enrichir_matchs._fm_page_props(f"https://www.fotmob.com/teams/{tid}/squad/x")
    if st != "ok" or not isinstance(pp, dict):
        return None
    fb = pp.get("fallback") or {}
    td = fb.get(f"team-{tid}")
    if not isinstance(td, dict):
        td = next((v for k, v in fb.items() if k.startswith("team-") and isinstance(v, dict)), None)
    if not isinstance(td, dict):
        td = pp
    _EQUIPES_BRUT[tid] = td
    return td


def meta_equipe(team_id: str) -> Dict[str, Any]:
    """Métadonnées FotMob d'un club (`coach`, `country`, `stade`, `name`, `short_name`)."""
    tid = str(team_id).removeprefix("fm-").strip()
    td = _charger_equipe(tid)
    if not td:
        return {}
    details = td.get("details") or {}
    overview = td.get("overview") or {}
    venue_w = (overview.get("venue") or {}).get("widget") or {}
    sq_groups = (td.get("squad") or {}).get("squad") or []
    coach = ""
    for grp in sq_groups:
        if str(grp.get("title") or "").lower() == "coach":
            mem = grp.get("members") or []
            if mem:
                coach = str(mem[0].get("name") or "").strip()
                break
    return {
        "id": f"fm-{tid}",
        "fm_id": tid,
        "name": str(details.get("name") or "").strip(),
        "short_name": str(details.get("shortName") or "").strip(),
        "coach": coach,
        "country": str(details.get("country") or "").strip(),
        "stade": str(venue_w.get("name") or "").strip(),
    }


_GROUPE_POSTE = {
    "keepers": "Goalkeeper",
    "defenders": "Defender",
    "midfielders": "Midfielder",
    "attackers": "Forward",
}


def effectif(lg: str, team_id: str) -> Dict[str, Dict[str, Any]]:
    """Effectif FotMob d'un club au schéma compatible `fiches_ligues` (`id` = `fm-<pid>`)."""
    del lg
    tid = str(team_id).removeprefix("fm-").strip()
    td = _charger_equipe(tid)
    if not td:
        return {}
    sq_groups = (td.get("squad") or {}).get("squad") or []
    out: Dict[str, Dict[str, Any]] = {}
    for grp in sq_groups:
        titre = str(grp.get("title") or "").strip().lower()
        poste_en = _GROUPE_POSTE.get(titre)
        if not poste_en:
            continue
        for m in grp.get("members") or []:
            pid = str(m.get("id") or "").strip()
            if not pid:
                continue
            nom = str(m.get("name") or "").strip()
            parts = nom.split()
            court = parts[-1] if parts else ""
            code_pays = _resoudre_code_pays(str(m.get("ccode") or ""), str(m.get("cname") or ""))
            jersey = str(m["shirtNumber"]) if m.get("shirtNumber") is not None else ""
            dob = (str(m.get("dateOfBirth") or "").strip()[:10]) or None
            out[pid] = {
                "id": f"fm-{pid}",
                "displayName": nom,
                "lastName": court,
                "shortName": court,
                "jersey": jersey,
                "age": m.get("age"),
                "dateOfBirth": dob,
                "citizenship": str(m.get("cname") or "").strip(),
                "citizenshipCountry": {"abbreviation": code_pays},
                "position": {"name": poste_en},
                "headshot": {"href": _player_photo(pid)},
            }
    return out


# ------------------------------------------------------------------------------
# Historique des classements
# ------------------------------------------------------------------------------
def _vers_ligne_historique(r: Dict[str, Any]) -> Dict[str, Any]:
    tid = str(r.get("team_id") or "").removeprefix("fm-")
    out: Dict[str, Any] = {
        "rang": int(r["rank"]),
        "club": str(r.get("team") or ""),
        "fm_id": tid,
        "j": int(r.get("played") or 0),
        "g": int(r.get("won") or 0),
        "n": int(r.get("drawn") or 0),
        "p": int(r.get("lost") or 0),
        "bp": int(r.get("gf") or 0),
        "bc": int(r.get("ga") or 0),
        "pts": int(r.get("points") or 0),
    }
    if r.get("penalite") not in (None, 0, ""):
        out["penalite"] = int(r["penalite"])
    return out


def historique_classement(lg: str, annee: int) -> Optional[Dict[str, Any]]:
    """Classement final d'une saison passée au schéma `historique_classements` (garde `allAvailableSeasons`)."""
    fm_id = _fm_league_id(lg)
    if not fm_id:
        return None
    s_fm = saison_fotmob(lg, annee)
    avail_connu = _TABLES_SAISONS_DISPO.get(fm_id)
    if avail_connu and s_fm not in avail_connu:
        return None

    rows, poules, st = classement_complet(lg, annee=annee)
    if st != "ok" or not rows:
        return None

    sel = _TABLES_SAISON_DEF.get(fm_id)
    if sel and s_fm == sel:
        url = f"https://www.fotmob.com/leagues/{fm_id}/table/x"
    else:
        url = f"https://www.fotmob.com/leagues/{fm_id}/table/x?season={urllib.parse.quote(s_fm, safe='')}"

    hist_rows = [_vers_ligne_historique(r) for r in rows]
    hist_poules = [
        {"nom": p["nom"], "ligue": p["ligue"], "rows": [_vers_ligne_historique(r) for r in (p.get("rows") or [])]}
        for p in poules
    ]
    return {
        "url": url,
        "rows": hist_rows,
        "poules": hist_poules,
        "available_seasons": list(_TABLES_SAISONS_DISPO.get(fm_id) or []),
    }


# ------------------------------------------------------------------------------
# Tests unitaires hors ligne (--test)
# ------------------------------------------------------------------------------
def _vider_caches() -> None:
    _FIXTURES_BRUT.clear()
    _FIXTURES_SAISON_DEF.clear()
    _FIXTURES_SAISONS_DISPO.clear()
    _TABLES_BRUT.clear()
    _TABLES_SAISON_DEF.clear()
    _TABLES_SAISONS_DISPO.clear()
    _EQUIPES_BRUT.clear()


def _test() -> None:
    ancien_ligues = dict(ligues.LIGUES)
    ancien_pp = enrichir_matchs._fm_page_props
    ancien_det = enrichir_matchs._fm_match_detail
    try:
        ligues.LIGUES.update({
            "egy": {"fm_id": 519, "name": "Premier League EGY", "short_name": "EGY", "country": "EGY", "country_name": "Égypte"},
            "kor": {"fm_id": 9080, "name": "K League 1", "short_name": "KOR", "country": "KOR", "country_name": "Corée du Sud", "annee_civile": True},
            "mar": {"fm_id": 530, "name": "Botola Pro", "short_name": "MAR", "country": "MAR", "country_name": "Maroc", "flux": "reduit"},
            "ofcpl": {"fm_id": 11527, "name": "OFC Pro League", "short_name": "OFC", "country": "NZL", "country_name": "Océanie", "annee_civile": True},
        })
        assert saison_fotmob("egy", 2026) == "2026/2027"
        assert saison_fotmob("kor", 2026) == "2026"
        assert saison_fotmob("ofcpl", 2026) == "2026"

        # 1. Table simple + pénalité + légende + garde allAvailableSeasons
        _vider_caches()
        appels_table: List[str] = []

        def fake_pp_table_simple(url: str) -> Tuple[Optional[Dict[str, Any]], str]:
            appels_table.append(url)
            if "season=2025%2F2026" in url:
                return {
                    "details": {"selectedSeason": "2025/2026"},
                    "allAvailableSeasons": ["2026/2027", "2025/2026"],
                    "table": [{"data": {
                        "selectedSeason": "2025/2026",
                        "legend": [{"title": "Relegation", "tKey": "relegation", "color": "#FF4646", "indices": [1]}],
                        "table": {"all": [
                            {"idx": 1, "id": 517894, "name": "Pyramids FC", "shortName": "Pyramids", "played": 34, "wins": 24, "draws": 7, "losses": 3, "scoresStr": "60-20", "goalConDiff": 40, "pts": 79, "deduction": None, "qualColor": None},
                            {"idx": 2, "id": 1000, "name": "Club B", "shortName": "B", "played": 34, "wins": 10, "draws": 10, "losses": 14, "scoresStr": "30-40", "goalConDiff": -10, "pts": 37, "deduction": -3, "qualColor": "#FF4646"},
                        ]},
                    }}],
                }, "ok"
            return {
                "details": {"selectedSeason": "2026/2027"},
                "allAvailableSeasons": ["2026/2027", "2025/2026"],
                "table": [{"data": {
                    "selectedSeason": "2026/2027",
                    "legend": [
                        {"title": "CAF Champions League", "tKey": "cafchampions", "color": "#2AD572", "indices": [0]},
                        {"title": "Relegation playoff", "tKey": "relegationqual", "color": "#FFA72F", "indices": [1]},
                    ],
                    "table": {"all": [
                        {"idx": 1, "id": 517894, "name": "Pyramids FC", "shortName": "Pyramids FC", "played": 10, "wins": 10, "draws": 0, "losses": 0, "scoresStr": "23-4", "goalConDiff": 19, "pts": 30, "deduction": None, "qualColor": "#2AD572"},
                        {"idx": 2, "id": 205190, "name": "Wadi Degla FC", "shortName": "Wadi Degla", "played": 10, "wins": 2, "draws": 3, "losses": 5, "scoresStr": "8-13", "goalConDiff": -5, "pts": 6, "deduction": -3, "qualColor": "#FFA72F"},
                    ]},
                }}],
            }, "ok"

        enrichir_matchs._fm_page_props = fake_pp_table_simple
        rows, poules, st = classement_complet("egy")
        assert st == "ok" and poules == [] and len(rows) == 2
        assert rows[0]["team_id"] == "fm-517894" and rows[0]["gd"] == "+19" and rows[0]["gf"] == 23 and rows[0]["ga"] == 4
        assert rows[0]["zone"] == "ucl" and rows[0]["zone_libelle"] == "CAF Champions League"
        assert rows[0]["logo"] == "https://images.fotmob.com/image_resources/logo/teamlogo/517894_small.png"
        assert "espn_id" not in rows[0]
        assert rows[1]["gd"] == "-5" and rows[1]["penalite"] == -3 and rows[1]["zone"] == "barrage"

        h_ok = historique_classement("egy", 2025)
        assert h_ok and len(h_ok["rows"]) == 2 and h_ok["rows"][1]["penalite"] == -3 and h_ok["rows"][1]["fm_id"] == "1000"
        assert "espn_id" not in h_ok["rows"][0]
        nb_appels_avant = len(appels_table)
        assert historique_classement("egy", 2005) is None
        assert len(appels_table) == nb_appels_avant, "Ne doit pas requêter une saison absente de allAvailableSeasons"

        # 2. Table composite `kor` + `equipes`
        _vider_caches()

        def fake_pp_kor(url: str) -> Tuple[Optional[Dict[str, Any]], str]:
            assert url == "https://www.fotmob.com/leagues/9080/table/x"
            return {
                "details": {"selectedSeason": "2026"},
                "allAvailableSeasons": ["2026"],
                "table": [{"data": {
                    "composite": True,
                    "tables": [
                        {
                            "leagueName": "K-League 1",
                            "legend": [{"title": "AFC Champions League Elite", "tKey": "tr_afcchampionsleague", "color": "#c9dd03", "indices": [0]}],
                            "table": {"all": [
                                {"idx": 1, "id": 92630, "name": "FC Seoul", "shortName": "FC Seoul", "played": 33, "wins": 20, "draws": 7, "losses": 6, "scoresStr": "61-29", "goalConDiff": 32, "pts": 67, "qualColor": "#c9dd03"},
                            ]},
                        },
                        {
                            "leagueName": "K-League 1 Final Group A",
                            "legend": [],
                            "table": {"all": [
                                {"idx": 1, "id": 92630, "name": "FC Seoul", "shortName": "FC Seoul", "played": 38, "wins": 22, "draws": 8, "losses": 8, "scoresStr": "68-33", "goalConDiff": 35, "pts": 74},
                            ]},
                        },
                        {
                            "leagueName": "K-League 1 Final Group B",
                            "legend": [{"title": "Relegation", "tKey": "relegation", "color": "#FF4646", "indices": [0]}],
                            "table": {"all": [
                                {"idx": 1, "id": 92631, "name": "Incheon", "shortName": "Incheon", "played": 38, "wins": 8, "draws": 10, "losses": 20, "scoresStr": "30-55", "goalConDiff": -25, "pts": 34, "qualColor": "#FF4646"},
                            ]},
                        },
                    ],
                }}],
            }, "ok"

        enrichir_matchs._fm_page_props = fake_pp_kor
        rows_k, poules_k, st_k = classement_complet("kor")
        assert st_k == "ok" and len(rows_k) == 1 and rows_k[0]["zone"] == "ucl"
        assert len(poules_k) == 3 and poules_k[0]["nom"] == "K-League 1" and poules_k[2]["rows"][0]["zone"] == "relegation"
        eq_k = equipes("kor")
        assert eq_k == {"92630": ["FC Seoul", "FC Seoul"], "92631": ["Incheon", "Incheon"]}, eq_k

        # 3. Match complet vs réduit & 4. Events/goals sans `playerStats`
        def mk_ps(pid: int, tid: int, gk: bool) -> Dict[str, Any]:
            return {
                "id": pid, "name": f"Joueur {pid}", "teamId": tid, "shirtNumber": str(pid % 20 + 1),
                "isGoalkeeper": gk, "positionId": 11 if gk else 50,
                "stats": [{"stats": {
                    "rating_title": {"key": "rating_title", "stat": {"value": 9.8}},
                    "minutes_played": {"key": "minutes_played", "stat": {"value": 90}},
                    "accurate_passes": {"key": "accurate_passes", "stat": {"value": 30, "total": 36}},
                    "recoveries": {"key": "recoveries", "stat": {"value": 4}},
                    **({"saves": {"key": "saves", "stat": {"value": 3}}} if gk else {}),
                }}],
            }

        shots_ok = [{"min": k * 3 + 2, "teamId": 1 if k % 2 == 0 else 2, "eventType": "AttemptSaved", "period": "FirstHalf"} for k in range(15)]
        ltc_ok = [{"IncidentCode": "corner" if k % 2 == 0 else "free kick won", "Elapsed": k * 3 + 1, "ElapsedPlus": -1,
                   "HometeamEvent": (k % 2 == 0), "Description": "Corner, Team A. Conceded by X."} for k in range(20)]

        def fake_detail(mid: str) -> Optional[Dict[str, Any]]:
            if mid == "9001":  # complet (`kor`)
                ps = {str(100 + i): mk_ps(100 + i, 1, i == 0) for i in range(11)} | {str(200 + i): mk_ps(200 + i, 2, i == 0) for i in range(11)}
                return {
                    "pageProps": {
                        "general": {"teamColors": {"darkMode": {"home": "#AA1122", "away": "#1122AA"}}},
                        "content": {
                            "lineup": {
                                "homeTeam": {"id": 1, "formation": "4-3-3", "coach": {"name": "Coach H"},
                                             "starters": [{"id": 100 + i, "name": f"J{i}", "shirtNumber": i + 1, "positionId": 11 if i == 0 else 50} for i in range(11)], "subs": []},
                                "awayTeam": {"id": 2, "formation": "4-4-2", "coach": {"name": "Coach A"},
                                             "starters": [{"id": 200 + i, "name": f"A{i}", "shirtNumber": i + 1, "positionId": 11 if i == 0 else 50} for i in range(11)], "subs": []},
                            },
                            "playerStats": ps,
                            "shotmap": {"shots": shots_ok},
                            "momentum": {"main": {"data": [{"minute": 1, "value": 99}]}},
                            "matchFacts": {
                                "infoBox": {"Stadium": {"name": "Seoul World Cup"}, "Attendance": 18108},
                                "events": {"events": [{"type": "Goal", "time": 25, "isHome": True, "player": {"id": 110, "name": "J10"}}]},
                            },
                            "stats": {"Periods": {"All": {"stats": [{"key": "top", "stats": [{"key": "expected_goals", "stats": ["1.50", "0.70"]}]}]}}},
                        },
                    },
                    "ltc": ltc_ok,
                }
            if mid == "9002":  # `playerStats` vide + pas de `starters`, mais `events` présent -> pas de compos inventées
                return {
                    "pageProps": {
                        "general": {"teamColors": {"darkMode": {"home": "#123456", "away": "#654321"}}},
                        "content": {
                            "lineup": {},
                            "playerStats": {},
                            "matchFacts": {
                                "infoBox": {"Stadium": {"name": "Stade Rabat"}, "Attendance": None},
                                "events": {"events": [
                                    {"type": "Goal", "time": 12, "isHome": True, "player": {"id": 77, "name": "Buteur M"}},
                                    {"type": "Card", "time": 34, "isHome": False, "card": "Yellow", "player": {"id": 88, "name": "Fautif"}},
                                    {"type": "Substitution", "time": 60, "isHome": True, "swap": [{"id": 91, "name": "Entrant"}, {"id": 77, "name": "Buteur M"}]},
                                ]},
                            },
                            "stats": {"Periods": {}},
                        },
                    },
                    "ltc": [],
                }
            if mid == "9003":  # `playerStats` vide MAIS `starters` présent -> compos + events construits, flux réduit
                return {
                    "pageProps": {
                        "general": {},
                        "content": {
                            "lineup": {
                                "homeTeam": {"id": 1, "formation": "4-2-3-1",
                                             "starters": [{"id": 300 + i, "name": f"H{i}", "shirtNumber": i + 1, "positionId": 11 if i == 0 else 50} for i in range(11)], "subs": []},
                                "awayTeam": {"id": 2, "formation": "4-3-3",
                                             "starters": [{"id": 400 + i, "name": f"A{i}", "shirtNumber": i + 1, "positionId": 11 if i == 0 else 50} for i in range(11)], "subs": []},
                            },
                            "playerStats": {},
                            "matchFacts": {
                                "infoBox": {},
                                "events": {"events": [{"type": "Goal", "time": 40, "isHome": True, "player": {"id": 310, "name": "H10"}}]},
                            },
                            "stats": {"Periods": {}},
                        },
                    },
                    "ltc": [],
                }
            return None

        enrichir_matchs._fm_match_detail = fake_detail

        ev_complet = {
            "id": "9001", "round": "5", "roundName": 5,
            "home": {"id": "1", "name": "Seoul", "shortName": "Seoul"},
            "away": {"id": "2", "name": "Ulsan", "shortName": "Ulsan"},
            "status": {"utcTime": "2026-04-04T05:00:00Z", "finished": True, "started": True, "cancelled": False, "scoreStr": "1 - 0", "reason": {"short": "FT"}},
        }
        m_comp = match_de_base("kor", ev_complet)
        assert m_comp["match_id"] == "fm-9001" and m_comp["fm_id"] == "9001" and "espn_id" not in m_comp
        assert m_comp["journee"] == 5 and m_comp["finished"] is True and m_comp["status"] == "Terminé"
        assert completer_match("kor", m_comp) == "ok"
        assert m_comp.get("flux") is None and m_comp["source"] == SOURCE and m_comp["actions_opta"] == len(ltc_ok)
        assert m_comp["venue"] == "Seoul World Cup" and m_comp["attendance"] == 18108
        assert m_comp["home_team"]["shirt_color"] == "#aa1122" and m_comp["home_team"]["formation"] == "4-3-3"
        assert all(p.get("rating") is None for p in m_comp["players"].values()), "Jamais copier les notes FotMob !"
        assert m_comp["momentum"] and m_comp["momentum"][0]["value"] != 99, "Jamais copier content.momentum !"
        assert "buts_incomplets" not in m_comp

        # Match `mar` (flux réduit, sans `playerStats` ni `starters`, avec `events` + `goals`)
        ev_red = {
            "id": "9002", "round": "1",
            "home": {"id": "10", "name": "Wydad", "shortName": "WAC"},
            "away": {"id": "20", "name": "Raja", "shortName": "RCA"},
            "status": {"utcTime": "2026-04-04T19:00:00Z", "finished": True, "started": True, "cancelled": False, "scoreStr": "2 - 0", "reason": {"short": "FT"}},
        }
        m_red = match_de_base("mar", ev_red)
        assert completer_match("mar", m_red) == "ok"
        assert m_red["flux"] == "reduit" and m_red["source"] == "FotMob" and "notes_source" not in m_red
        assert m_red["players"] == {} and m_red["lineups"] == {}
        assert len(m_red["goals"]) == 1 and len(m_red["events"]) == 3
        assert m_red.get("buts_incomplets") is True

        # Match `mar` sans `playerStats` mais avec `starters`
        ev_st = dict(ev_red, id="9003", status={"utcTime": "2026-04-04T19:00:00Z", "finished": True, "started": True, "cancelled": False, "scoreStr": "1 - 0", "reason": {"short": "FT"}})
        m_st = match_de_base("mar", ev_st)
        assert completer_match("mar", m_st) == "ok"
        assert m_st["flux"] == "reduit" and len(m_st["players"]) == 22 and len(m_st["lineups"]["home"]) == 11
        assert len(m_st["goals"]) == 1 and "notes_source" not in m_st

        # 5. `effectif` + `meta_equipe` (structure `fallback["team-..."]` + ISO-3)
        _vider_caches()

        def fake_pp_squad(url: str) -> Tuple[Optional[Dict[str, Any]], str]:
            assert url == "https://www.fotmob.com/teams/517894/squad/x"
            return {"fallback": {"team-517894": {
                "details": {"id": 517894, "name": "Pyramids FC", "shortName": "Pyramids FC", "country": "EGY"},
                "overview": {"venue": {"widget": {"name": "30 June Air Defence Stadium"}}},
                "squad": {"squad": [
                    {"title": "coach", "members": [{"id": 1144040, "name": "Rhulani Mokwena"}]},
                    {"title": "keepers", "members": [{"id": 297554, "name": "Ahmed El Shenawy", "shirtNumber": 1, "ccode": "EGY", "cname": "Egypt", "age": 35, "dateOfBirth": "1991-05-14"}]},
                    {"title": "defenders", "members": [{"id": 899201, "name": "Player D", "shirtNumber": 4, "ccode": "DZA", "cname": "Algeria", "age": 25, "dateOfBirth": "2001-01-01"}]},
                    {"title": "midfielders", "members": [{"id": 899202, "name": "Player M", "shirtNumber": None, "ccode": "KOR", "cname": "South Korea", "age": 22, "dateOfBirth": "2004-02-02"}]},
                    {"title": "attackers", "members": [{"id": 899203, "name": "Player F", "shirtNumber": 9, "ccode": "", "cname": "Morocco", "age": 24, "dateOfBirth": "2002-03-03"}]},
                ]},
            }}}, "ok"

        enrichir_matchs._fm_page_props = fake_pp_squad
        meta = meta_equipe("fm-517894")
        assert meta["coach"] == "Rhulani Mokwena" and meta["country"] == "EGY" and meta["stade"] == "30 June Air Defence Stadium"
        eff = effectif("egy", "517894")
        assert len(eff) == 4
        assert eff["297554"]["id"] == "fm-297554"
        assert eff["297554"]["headshot"]["href"] == "https://images.fotmob.com/image_resources/playerimages/297554.png"
        assert eff["297554"]["position"]["name"] == "Goalkeeper" and ligues.POSTE[eff["297554"]["position"]["name"]] == "GOALKEEPER"
        assert eff["899201"]["citizenshipCountry"]["abbreviation"] == "ALG" and FLAG_CODES["ALG"] == "dz"
        assert eff["899202"]["citizenshipCountry"]["abbreviation"] == "KOR" and eff["899202"]["jersey"] == ""
        assert eff["899203"]["citizenshipCountry"]["abbreviation"] == "MAR" and FLAG_CODES["MAR"] == "ma"

        # 6. `ofcpl` 2026 vs 2027 (changement d'année autour du 31 déc + `saison()`)
        _vider_caches()

        def fake_pp_ofcpl(url: str) -> Tuple[Optional[Dict[str, Any]], str]:
            if "season=2026" in url:
                return {
                    "details": {"selectedSeason": "2026"},
                    "allAvailableSeasons": ["2027", "2026"],
                    "fixtures": {"allMatches": [
                        {"id": "1001", "round": "Final", "roundName": "Final",
                         "home": {"id": "162314", "name": "South Melbourne", "shortName": "South Melbourne"},
                         "away": {"id": "1814318", "name": "Auckland FC B", "shortName": "Auckland FC B"},
                         "status": {"utcTime": "2026-12-31T22:00:00Z", "finished": True, "started": True, "cancelled": False, "scoreStr": "1 - 2", "reason": {"short": "FT"}}},
                    ]},
                }, "ok"
            return {
                "details": {"selectedSeason": "2027"},
                "allAvailableSeasons": ["2027", "2026"],
                "fixtures": {"allMatches": [
                    {"id": "2001", "round": "1", "roundName": 1,
                     "home": {"id": "1896042", "name": "Vanuatu United", "shortName": "Vanuatu United"},
                     "away": {"id": "1896044", "name": "Bula FC", "shortName": "Bula FC"},
                     "status": {"utcTime": "2026-12-31T23:30:00Z", "finished": False, "started": False, "cancelled": False}},
                    {"id": "2002", "round": "2", "roundName": 2,
                     "home": {"id": "1896044", "name": "Bula FC", "shortName": "Bula FC"},
                     "away": {"id": "1896042", "name": "Vanuatu United", "shortName": "Vanuatu United"},
                     "status": {"utcTime": "2027-01-03T02:00:00Z", "finished": False, "started": False, "cancelled": False}},
                ]},
            }, "ok"

        enrichir_matchs._fm_page_props = fake_pp_ofcpl
        sb_dec = scoreboard("ofcpl", "2026-12-31")
        assert sb_dec[1] == "ok" and len(sb_dec[0]) == 1 and sb_dec[0][0]["id"] == "1001"
        sb_jan = scoreboard("ofcpl", "2027-01-01")
        # 2026-12-31T23:30:00Z = 2027-01-01 00:30 à Paris -> trouvé dans la saison par défaut 2027
        assert sb_jan[1] == "ok" and len(sb_jan[0]) == 1 and sb_jan[0][0]["id"] == "2001"
        s2026 = saison("ofcpl", 2026)
        s2027 = saison("ofcpl", 2027)
        assert s2026 is not None and len(s2026) == 1 and s2026[0]["score"] == (1, 2) and "journee" not in s2026[0]
        assert s2027 is not None and len(s2027) == 2 and s2027[0]["journee"] == 1 and s2027[0]["score"] is None

        # Statuts variés (Reporté / Annulé / Arrêté / Mi-temps / En cours)
        assert match_de_base("ofcpl", {"id": "1", "home": {"id": "1"}, "away": {"id": "2"}, "status": {"utcTime": "", "cancelled": True, "reason": {"short": "PPD"}}})["status"] == "Reporté"
        assert match_de_base("ofcpl", {"id": "2", "home": {"id": "1"}, "away": {"id": "2"}, "status": {"utcTime": "", "cancelled": True, "reason": {"short": "Canc."}}})["status"] == "Annulé"
        assert match_de_base("ofcpl", {"id": "3", "home": {"id": "1"}, "away": {"id": "2"}, "status": {"utcTime": "", "reason": {"short": "Aban."}}})["status"] == "Arrêté"
        assert match_de_base("ofcpl", {"id": "4", "home": {"id": "1"}, "away": {"id": "2"}, "status": {"utcTime": "", "started": True, "reason": {"short": "HT"}}})["status"] == "Mi-temps"
        assert match_de_base("ofcpl", {"id": "5", "home": {"id": "1"}, "away": {"id": "2"}, "status": {"utcTime": "", "started": True, "reason": {"short": "Live"}}})["status"] == "En cours"

        # 7. Intégration ratings.rate_matches + gestion des erreurs HTTP
        import ratings
        notes = ratings.rate_matches([m_comp])
        assert notes["players"] == 22
        assert all(p["rating"] is not None and p["rating"] != 9.8 for p in m_comp["players"].values())
        _vider_caches()
        enrichir_matchs._fm_page_props = lambda url: (None, "erreur")
        enrichir_matchs._fm_match_detail = lambda mid: None
        assert scoreboard("egy", "2026-12-10") == ([], "erreur")
        assert saison("egy", 2026) is None
        assert classement_complet("egy") == ([], [], "erreur")
        assert completer_match("egy", m_comp) == "erreur"

        print("[OK] fotmob_ligues : tests passés")
    finally:
        ligues.LIGUES.clear()
        ligues.LIGUES.update(ancien_ligues)
        enrichir_matchs._fm_page_props = ancien_pp
        enrichir_matchs._fm_match_detail = ancien_det
        _vider_caches()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Collecte des championnats nationaux via FotMob (Opta)")
    ap.add_argument("--test", action="store_true", help="tests unitaires hors ligne")
    args = ap.parse_args()
    if args.test:
        _test()
    else:
        ap.print_help()
