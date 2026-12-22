#!/usr/bin/env python3
"""
CONCACAF : plateforme de données officielle (`api-sdp.concacaf.com`), accord de la CONCACAF obtenu par le propriétaire le 12/12/2026
(lecture par programme et affichage, crédit « CONCACAF »). Données d'origine Opta. Sans clé ; User-Agent qui mentionne l'accord,
1 requête par seconde au plus.

Compétitions : Coupe des champions de la CONCACAF (`ccc`, clubs), Gold Cup (`gold`) et Ligue des nations de la CONCACAF (`cnl`).
Ce module ne fait que LIRE la plateforme et convertir un match au schéma des coupes (même schéma que `ligues.completer_match`) ;
l'intégration (listes, jours, état, fichiers) est dans `internationales.py` / `run_internationales.py` (source « sdp »).

Pièges vérifiés sur les données réelles (finale de la Coupe des champions 2026 Toluca 1-1 Tigres, 6-5 aux t.a.b. ; finale de la
Gold Cup 2023 Mexique 1-0 Panama) :
- fil d'actions (`matches/<id>/feed?page=N`, 30 par page, du plus récent au plus ancien) : l'équipe est dans `home` OU `away`
  (`own-goal` : équipe BÉNÉFICIAIRE, joueur = auteur du contre son camp ; `penalty-goal` = penalty marqué)
  (l'autre clé vaut null) ; `attempt-saved` porte l'équipe qui ARRÊTE (gardien ou joueur de champ qui contre : « L. García (Toluca)
  makes a save ») ; `attempt-missed` = tireur ; `corner` = équipe qui le tire ; `foul` = équipe FAUTIVE ; `substitution` : `player` =
  ENTRANT, `relatedPlayer…` = SORTANT ; `goal` : `player` = buteur, `assist…` = passeur ; `penalty-shoot-out` sans équipe (ignoré :
  les tirs au but viennent de `providerPenaltyScore…`) ;
- `playerstats` : certaines clés apparaissent DEUX fois dans la liste d'un joueur (`saves`, `chances-created`) : seule la première compte ;
- clés Opta (`totalPass`, `accuratePass`, `wonTackle`…) : ramenées aux noms ESPN pour réutiliser `ligues.JOUEUR_CLES` et
  `ligues.construire_stats` (mêmes définitions Opta) ;
- `countryCode` des clubs = code ISO à 2 lettres (« MX ») ; sélections : `acronymName` = code FIFA (« MEX »).
"""
import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import ligues
import uefa
from netutil import FLAG_CODES

BASE = "https://api-sdp.concacaf.com/v1/concacaf/football"
MEDIA = "https://media-sdp.concacaf.com/"
UA = "coupes-europe/1.0 (accord Concacaf ; https://github.com/Camelbaggy/coupes-europe)"
PAUSE_S = 1.0
SOURCE = "CONCACAF (Opta)"

# Identifiants de compétition de la plateforme
COMPETITIONS_SDP = {
    "ccc": "concacaf::Football_Competition::6430d6c8e51644b49a2c2a9d7e119959",
    "gold": "concacaf::Football_Competition::f87088fdc8934ca0b5b42a935de73ecc",
    "cnl": "concacaf::Football_Competition::8f4d0567b7104de7ad50b23af41ee9d8",
}

ALPHA2_FIFA = {v.upper(): k for k, v in FLAG_CODES.items() if len(v) == 2}

# Noms français des sélections (traduction des noms de pays ; code inconnu = nom de la source)
PAYS_FR = {
    "MEX": "Mexique", "USA": "États-Unis", "CAN": "Canada", "CRC": "Costa Rica", "PAN": "Panama", "JAM": "Jamaïque",
    "HON": "Honduras", "SLV": "Salvador", "GUA": "Guatemala", "HAI": "Haïti", "TRI": "Trinité-et-Tobago", "CUW": "Curaçao",
    "SUR": "Suriname", "NCA": "Nicaragua", "CUB": "Cuba", "DOM": "République dominicaine", "GLP": "Guadeloupe",
    "MTQ": "Martinique", "GUF": "Guyane", "GUY": "Guyana", "BER": "Bermudes", "BLZ": "Belize", "PUR": "Porto Rico",
    "GRN": "Grenade", "ATG": "Antigua-et-Barbuda", "SKN": "Saint-Christophe-et-Niévès", "LCA": "Sainte-Lucie",
    "VIN": "Saint-Vincent-et-les-Grenadines", "BRB": "Barbade", "DMA": "Dominique", "MSR": "Montserrat", "ARU": "Aruba",
    "BAH": "Bahamas", "CAY": "Îles Caïmans", "TCA": "Îles Turques-et-Caïques", "VGB": "Îles Vierges britanniques",
    "VIR": "Îles Vierges des États-Unis", "AIA": "Anguilla", "SMN": "Saint-Martin", "SXM": "Sint Maarten", "BOE": "Bonaire",
    "QAT": "Qatar", "KSA": "Arabie saoudite", "BRA": "Brésil", "COL": "Colombie", "ECU": "Équateur", "PER": "Pérou",
    "VEN": "Venezuela", "CHI": "Chili",
}

TOURS = {"round 1": "1er tour", "round one": "1er tour", "first round": "1er tour", "round of 16": "Huitièmes de finale",
         "quarter finals": "Quarts de finale", "quarter-finals": "Quarts de finale", "quarterfinals": "Quarts de finale",
         "semi finals": "Demi-finales", "semi-finals": "Demi-finales", "semifinals": "Demi-finales", "final": "Finale",
         "third place": "Match pour la 3e place", "3rd place": "Match pour la 3e place", "group stage": "Phase de groupes",
         "preliminary round": "Tour préliminaire", "prelims": "Tour préliminaire", "play-in": "Barrages", "playoffs": "Barrages",
         "play-in round": "Barrages", "third place": "Match pour la 3e place", "3rd place final": "Match pour la 3e place",
         "league stage": "Phase de ligue", "league a": "Ligue A", "league b": "Ligue B", "league c": "Ligue C"}
PHASES = {"FirstHalf": "FIRST_HALF", "SecondHalf": "SECOND_HALF", "ExtraTimeFirstHalf": "FIRST_EXTRA_TIME",
          "ExtraTimeSecondHalf": "SECOND_EXTRA_TIME"}
STATUTS = {"FINISHED": "Terminé", "UPCOMING": "À venir", "SCHEDULED": "À venir", "POSTPONED": "Reporté", "CANCELLED": "Annulé",
           "CANCELED": "Annulé", "ABANDONED": "Arrêté", "SUSPENDED": "Arrêté"}

_dernier = [0.0]


def _get(chemin: str, essais: int = 3) -> Tuple[Optional[Any], str]:
    """(données, statut) : « ok », « absent » (HTTP 400 / 404) ou « erreur ». Une requête par seconde au plus."""
    url = chemin if chemin.startswith("http") else f"{BASE}/{chemin}"
    for k in range(essais):
        attente = PAUSE_S - (time.time() - _dernier[0])
        if attente > 0:
            time.sleep(attente)
        _dernier[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8")), "ok"
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None, "absent"
            if e.code in (403, 429):
                print(f"[WARN] CONCACAF : HTTP {e.code} sur {url}, arrêt de la lecture")
                return None, "erreur"
        except Exception:
            pass
        time.sleep(2 * (k + 1))
    return None, "erreur"


def _q(x: str) -> str:
    return urllib.parse.quote(x, safe="")


def _hex(i: str) -> str:
    return (i or "").split("::")[-1]


# ------------------------------------------------------------------------------
# Saisons et listes
# ------------------------------------------------------------------------------
def saison(comp: str, edition: int, edition_saison: bool = False) -> Optional[str]:
    """Identifiant de la saison de l'édition : nom de saison dont la PREMIÈRE année (Gold Cup « 2025 USA / Canada », Coupe des
    champions « 2026 ») ou, pour une édition sur deux années (Ligue des nations « 2026/2027 »), la DERNIÈRE vaut `edition`."""
    d, st = _get(f"competitions/{_q(COMPETITIONS_SDP[comp])}/seasons")
    if st != "ok":
        return None
    for s in (d or {}).get("seasons") or []:
        ans = [int(x) for x in re.findall(r"\b(?:19|20)\d{2}\b", s.get("seasonName") or s.get("name") or "")]
        if ans and (ans[-1] if edition_saison else ans[0]) == edition:
            return s.get("seasonId")
    return None


def matchs_saison(sid: str) -> Optional[List[Dict[str, Any]]]:
    """Matchs de la saison ; None = illisible. Une saison encore VIDE (Coupe des champions 2027, mesuré le 12/12/2026) répond HTTP 500 sur
    `matches` : elle n'est déclarée vide (liste vide) que si `matchdays` répond normalement avec une liste VIDE ; sinon illisible."""
    d, st = _get(f"seasons/{_q(sid)}/matches")
    if st == "ok" and isinstance((d or {}).get("matches"), list):
        return d["matches"]
    j, stj = _get(f"seasons/{_q(sid)}/matchdays", essais=1)
    if stj == "ok" and isinstance((j or {}).get("matchdays"), list) and not j["matchdays"]:
        return []
    return None


def _jour_paris(iso: str) -> str:
    return ligues._jour_paris(iso)


def traduire_tour(x: str) -> str:
    """Nom de tour de la source en français : table `TOURS`, « League A » -> « Ligue A », « League A - Semifinals » -> « Ligue A ·
    Demi-finales », « League A and C Play-In » -> « Barrages (ligues A et C) » ; inconnu = nom de la source."""
    x = (x or "").strip()
    if not x:
        return ""
    if " - " in x:
        return " · ".join(traduire_tour(p) for p in x.split(" - "))
    k = x.lower()
    if k in TOURS:
        return TOURS[k]
    m = re.fullmatch(r"(?i)league ([a-z])", x)
    if m:
        return f"Ligue {m.group(1).upper()}"
    m = re.fullmatch(r"(?i)league ([a-z]) and ([a-z]) play-?in(?: round)?", x)
    if m:
        return f"Barrages (ligues {m.group(1).upper()} et {m.group(2).upper()})"
    return x


def tour_de(m: Dict[str, Any]) -> Tuple[str, str, Optional[str], Optional[int]]:
    """(phase, tour en français, groupe, journée) d'un match de la liste. Ligue des nations : la ligue est dans `roundName` et les
    groupes portent le même nom d'une ligue à l'autre -> groupe « Ligue A · Groupe A » (le nom de `matchSet` y est incohérent en 2024-25)."""
    ms = ((m.get("matchSet") or {}).get("name") or "").strip()
    rn = (m.get("roundName") or "").strip()
    g = m.get("groupName") or None
    jm = re.match(r"(?i)matchday\s*(\d+)$", ms)
    journee = int(jm.group(1)) if jm else None
    if g:
        g = re.sub(r"(?i)^group\b", "Groupe", g.strip())
        ligue = traduire_tour(rn) if re.fullmatch(r"(?i)league [a-z]", rn) else ""
        if ligue:
            return "groupes", ligue, f"{ligue} · {g}", journee
        return "groupes", traduire_tour(rn) or "Phase de groupes", g, journee
    tour = traduire_tour(ms if (ms and not jm) else rn)
    phase = "groupes" if (rn.lower() in ("group stage", "league stage") or journee) else "finale"
    return phase, tour, None, journee


def equipe(t: Dict[str, Any], club: bool) -> Dict[str, Any]:
    """Équipe au schéma des matchs. Drapeau = pays du club (code ISO de la source) ou de la sélection (code FIFA)."""
    t = t or {}
    if club:
        code = ALPHA2_FIFA.get((t.get("countryCode") or "").upper(), "")
        nom = (t.get("shortName") or t.get("officialName") or "").strip()
    else:
        code = (t.get("acronymName") or "").upper()
        code = code if code in FLAG_CODES or code in PAYS_FR else ""
        nom = PAYS_FR.get(code) or (t.get("officialName") or t.get("shortName") or "").strip()
    logo = ((t.get("imagery") or {}).get("teamLogo") or "")
    return {"flag": FLAG_CODES.get(code, ""), "country_name": PAYS_FR.get(code, ""), "id": f"concacaf-{_hex(t.get('teamId'))}",
            "sdp_id": t.get("teamId") or "", "name": nom, "official_name": (t.get("officialName") or nom).strip(),
            "short": (t.get("acronymName") or "").upper(), "country": code, "is_french": code == "FRA",
            "logo": (MEDIA + logo) if logo else "", "intl": True, "score": 0}


def entree(comp: str, m: Dict[str, Any], club: bool) -> Dict[str, Any]:
    """Entrée de liste (même forme que `internationales.entree_fifa`)."""
    phase, tour, groupe, journee = tour_de(m)
    debut = m.get("matchDateUtc") or ""
    st = (m.get("status") or "").upper()
    fini = st == "FINISHED" and m.get("homeScorePush") is not None and m.get("awayScorePush") is not None
    h, a = m.get("home"), m.get("away")
    tab = None
    if fini and (m.get("providerPenaltyScoreHome") is not None or m.get("providerPenaltyScoreAway") is not None) \
            and (m.get("winReason") or "").lower().startswith("pen"):
        tab = (m.get("providerPenaltyScoreHome"), m.get("providerPenaltyScoreAway"))
    return {"source": "sdp", "sdp_id": m.get("matchId") or "", "sdp_saison": m.get("seasonId") or "",
            "debut": debut, "jour": _jour_paris(debut), "phase": phase, "tour": tour, "groupe": groupe, "num_journee": journee,
            "home_team": equipe(h, club) if h and not h.get("isTeamFake") else None,
            "away_team": equipe(a, club) if a and not a.get("isTeamFake") else None,
            "attente": [(h or {}).get("shortName") or "", (a or {}).get("shortName") or ""],
            "score": (int(m["homeScorePush"]), int(m["awayScorePush"])) if fini else None, "tab": tab, "fini": fini,
            "statut": STATUTS.get(st, "En cours" if st and st not in STATUTS else "À venir"),
            "stade": m.get("stadiumName") or "", "ville": m.get("cityName") or "", "_brut": m,
            "_set": (m.get("matchSet") or {}).get("matchSetId") or ""}


TOURS_PAR_TAILLE = {1: "Finale", 2: "Demi-finales", 4: "Quarts de finale", 8: "Huitièmes de finale", 16: "Seizièmes de finale"}


def nommer_tours(entrees: List[Dict[str, Any]]) -> None:
    """Tours à élimination directe SANS nom dans la source (Gold Cup : `matchSet.name` vide) : les matchs d'un même ensemble
    (`matchSetId`) forment un tour ; nommés d'après leur nombre SEULEMENT si, dans l'ordre chronologique, ces tours sans nom ont
    des tailles qui se divisent par deux jusqu'à 1 (8, 4, 2, 1 ou 4, 2, 1). Sinon rien (jamais deviné)."""
    sans = [e for e in entrees if e["phase"] == "finale" and not e["tour"] and e.get("_set")]
    par: Dict[str, List[Dict[str, Any]]] = {}
    for e in sans:
        par.setdefault(e["_set"], []).append(e)
    tours = sorted(par.values(), key=lambda l: min(x["debut"] for x in l))
    tailles = [len(l) for l in tours]
    if not tailles or tailles[-1] != 1 or any(tailles[i] != 2 * tailles[i + 1] for i in range(len(tailles) - 1)) \
            or any(t not in TOURS_PAR_TAILLE for t in tailles):
        return
    for l in tours:
        for e in l:
            e["tour"] = TOURS_PAR_TAILLE[len(l)]


# ------------------------------------------------------------------------------
# Match complet
# ------------------------------------------------------------------------------
def fil(sid: str, mid: str, max_pages: int = 30) -> Optional[List[Dict[str, Any]]]:
    out: List[Dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        d, st = _get(f"seasons/{_q(sid)}/matches/{_q(mid)}/feed?page={page}")
        if st != "ok":
            return None if st == "erreur" or page == 1 and st != "absent" else out
        evs = d if isinstance(d, list) else (d or {}).get("events") or (d or {}).get("items") or []
        out += evs
        pag = (d or {}).get("pagination") if isinstance(d, dict) else None
        if not evs or (pag and pag.get("isLastPage")) or (pag is None and len(evs) < 30):
            break
    return out


def _cote(e: Dict[str, Any]) -> Optional[str]:
    return "home" if e.get("home") else "away" if e.get("away") else None


def _minute(x: Dict[str, Any]) -> Tuple[str, int, str]:
    t = int(x.get("time") or 0)
    add = int(x.get("additionalTime") or 0)
    ph = PHASES.get(x.get("phase") or "")
    if not ph:   # phases de transition (« EndSecondHalf », « Penalty ») : d'après la minute
        ph = "FIRST_HALF" if t <= 45 else "SECOND_HALF" if t <= 90 else "FIRST_EXTRA_TIME" if t <= 105 else "SECOND_EXTRA_TIME"
    return (f"{t}'+{add}" if add else f"{t}'"), t, ph


def _pid(i: Optional[str]) -> str:
    return f"concacaf-{_hex(i)}" if i else ""


def lire_fil(evs: List[Dict[str, Any]], gardiens: set) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(déroulé affiché, buts, actions) au format de `ligues.lire_actions`."""
    shown, goals, actions = [], [], []
    ordre = sorted(evs, key=lambda e: (e.get("timeStamp") or "", int(e.get("eventId") or 0) if str(e.get("eventId") or "").isdigit() else 0))
    for e in ordre:
        typ = (e.get("type") or "").lower()
        side = _cote(e)
        if not side:
            continue
        autre = "away" if side == "home" else "home"
        x = e[side]
        p = x.get("player") or {}
        pid, nom = _pid(p.get("playerId")), p.get("shortName") or p.get("displayName") or ""
        label, minute, phase = _minute(x)
        sk = (minute, int(x.get("additionalTime") or 0), e.get("timeStamp") or "")
        desc = (e.get("description") or "").lower()
        if typ in ("goal", "own-goal", "penalty-goal"):
            csc = typ == "own-goal" or "own goal" in desc
            pen = typ == "penalty-goal" or "penalty" in desc or (e.get("shotOrigin") or "").lower().startswith("pen")
            equipe_but = side   # contre son camp : l'action porte l'équipe BÉNÉFICIAIRE (vérifié : Haïti-Mexique, Gold Cup 2023)
            passeur = _pid(p.get("assistPlayerId")) if not csc else ""
            goals.append({"minute": label, "scorer": nom or "—", "assist": p.get("assistShortName") if passeur else None,
                          "team": equipe_but, "kind": "csc" if csc else "pen" if pen else "", "scorer_id": pid,
                          "assist_id": passeur or None, "base_minute": minute, "phase": phase, "sort": sk})
            detail = "Contre son camp" if csc else "Penalty" if pen else \
                (f"Passe déc. : {p['assistShortName']}" if passeur and p.get("assistShortName") else "But")
            shown.append({"minute": minute, "minute_label": label, "type": "goal", "team": equipe_but, "player": nom or "—",
                          "player_id": pid, "detail": detail, "other_id": passeur or None})
            actions.append({"minute": label, "phase": phase, "type": "GOAL", "team": equipe_but, "player": nom, "other": "", "sort": sk})
        elif typ == "attempt-saved":
            # l'équipe de l'action ARRÊTE le tir : tir cadré (gardien) ou contré (joueur de champ) de l'adversaire
            gk = pid in gardiens
            actions.append({"minute": label, "phase": phase, "type": "SHOT_ON_GOAL" if gk else "SHOT_BLOCKED", "team": autre,
                            "player": "", "other": "", "sort": sk})
            actions.append({"minute": label, "phase": phase, "type": "SAVE", "team": side, "player": nom, "other": "", "sort": sk,
                            **({"gardien": True} if gk else {})})
        elif typ == "attempt-missed":
            actions.append({"minute": label, "phase": phase, "type": "SHOT_WIDE", "team": side, "player": nom, "other": "", "sort": sk})
        elif typ == "corner":
            actions.append({"minute": label, "phase": phase, "type": "CORNER", "team": side, "player": nom, "other": "", "sort": sk})
        elif typ == "offside":
            actions.append({"minute": label, "phase": phase, "type": "OFFSIDE", "team": side, "player": nom, "other": "", "sort": sk})
        elif typ == "foul":
            actions.append({"minute": label, "phase": phase, "type": "FOUL", "team": side, "player": nom, "other": "", "sort": sk})
            actions.append({"minute": label, "phase": phase, "type": "FREE_KICK", "team": autre, "player": "", "other": "", "sort": sk})
        elif typ in ("yellow-card", "red-card", "second-yellow-card", "yellow-red-card") and pid:
            rouge = "red" in typ or "second" in typ
            shown.append({"minute": minute, "minute_label": label, "type": "red_card" if rouge else "yellow_card", "team": side,
                          "player": nom or "—", "player_id": pid, "detail": "Carton rouge" if rouge else "Carton jaune"})
            actions.append({"minute": label, "phase": phase, "type": "RED_CARD" if rouge else "YELLOW_CARD", "team": side,
                            "player": nom, "other": "", "sort": sk})
        elif typ == "substitution":
            sortant = _pid(p.get("relatedPlayerId"))
            shown.append({"minute": minute, "minute_label": label, "type": "sub", "team": side, "player": nom or "Entrant",
                          "player_id": pid, "other_id": sortant or None,
                          "detail": f"Remplace {p['relatedShortName']}" if p.get("relatedShortName") else "Entrée en jeu",
                          "_in": pid, "_out": sortant})
    goals.sort(key=lambda g: g.pop("sort"))
    shown.sort(key=lambda s: (s["minute"], s.get("minute_label") or ""))
    actions.sort(key=lambda a: a.pop("sort"))
    h = a = 0
    for g in goals:
        h, a = (h + 1, a) if g["team"] == "home" else (h, a + 1)
        g["score_after"] = f"{h}-{a}"
    return shown, goals, actions


def _valeurs(stats: List[Dict[str, Any]], cle_h: str = "statsValue") -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for s in stats or []:
        k = s.get("statsId")
        if k and k not in out:   # une clé peut apparaître deux fois : seule la première compte
            out[k] = s.get(cle_h)
    return out


def _nombre(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


# Clés Opta de la plateforme -> noms ESPN (mêmes définitions Opta), pour `ligues.JOUEUR_CLES` / `ligues.STATS_EQUIPE`
OPTA_ESPN = {"minsPlayed": "minutes", "goals": "totalGoals", "goalAssist": "goalAssists", "totalScoringAtt": "totalShots",
             "ontargetScoringAtt": "shotsOnTarget", "shotOffTarget": "shotsOffTarget", "totalAttAssist": "shotAssists",
             "totalContest": "totalContest", "wonContest": "wonContest", "totalCross": "totalCrosses",
             "accurateCross": "accurateCrosses", "totalOffside": "offsides", "totalPass": "totalPasses",
             "accuratePass": "accuratePasses", "accurateLongBalls": "accurateLongBalls",
             "successfulFinalThirdPasses": "successfulFinalThirdPasses", "penAreaEntries": "penAreaEntries",
             "ballRecovery": "ballRecovery", "totalTackle": "totalTackles", "wonTackle": "effectiveTackles",
             "totalClearance": "totalClearance", "effectiveClearance": "effectiveClearance", "outfielderBlock": "outfielderBlock",
             "turnover": "turnover", "wasFouled": "foulsSuffered", "yellowCard": "yellowCards", "saves": "saves",
             "goalsConceded": "goalsConceded", "expected-goals": "expectedGoals", "bigChanceCreated": "bigChanceCreated",
             "bigChanceMissed": "bigChanceMissed", "touches": "touches", "interceptionWon": "interceptions",
             "duelWon": "duelsWon", "aerialWon": "aerialsWon", "aerialLost": "aerialsLost", "fouls": "foulsCommitted",
             "red-cards": "redCards"}
OPTA_ESPN_EQUIPE = {"possessionPercentage": "possessionPct", "totalScoringAtt": "totalShots", "ontargetScoringAtt": "shotsOnTarget",
                    "shotOffTarget": "shotsOffTarget", "blockedScoringAtt": "blockedShotsTaken", "attemptsIbox": "attemptsIbox",
                    "bigChanceCreated": "bigChanceCreated", "expected-goals": "expectedGoals", "accuratePass": "accuratePasses",
                    "totalAttAssist": "shotAssists", "penAreaEntries": "penAreaEntries", "totalCross": "totalCrosses",
                    "accurateLongBalls": "accurateLongBalls", "finalThirdEntries": "finalThirdEntries",
                    "touchesInOppBox": "touchesInOppBox", "wonCorners": "wonCorners", "totalOffside": "offsides",
                    "wonContest": "wonContest", "saves": "saves", "ballRecovery": "ballRecovery", "wonTackle": "effectiveTackles",
                    "interceptionWon": "interceptions", "totalClearance": "totalClearance", "duelWon": "duelsWon",
                    "aerialWon": "aerialsWon", "ppda": "ppda", "fkFoulLost": "foulsCommitted", "totalYellowCard": "yellowCards",
                    "totalRedCard": "redCards"}


def vers_espn(brut: Dict[str, Any], table: Dict[str, str]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for k, nom in table.items():
        v = _nombre(brut.get(k))
        if v is not None:
            out[nom] = v
    if out.get("totalPasses") and "accuratePasses" in out:
        out["passPct"] = out["accuratePasses"] / out["totalPasses"]
    if "duelsWon" in out and _nombre(brut.get("duelLost")) is not None:
        out["duels"] = out["duelsWon"] + float(brut["duelLost"])
    return out


def stats_equipes(ts: Dict[str, Any]) -> List[Dict[str, Any]]:
    h, a = {}, {}
    for s in ts.get("stats") or []:
        k = s.get("statsId")
        if k and k not in h:
            h[k], a[k] = s.get("statsValueHome"), s.get("statsValueAway")
    eh, ea = vers_espn(h, OPTA_ESPN_EQUIPE), vers_espn(a, OPTA_ESPN_EQUIPE)
    for d, b in ((eh, h), (ea, a)):
        if _nombre(b.get("totalPass")):
            d["passPct"] = float(b.get("accuratePass") or 0) / float(b["totalPass"])
    eh.pop("blockedShotsTaken", None), ea.pop("blockedShotsTaken", None)
    rows = ligues.construire_stats(eh, ea)
    # tirs contrés : tirs de l'équipe contrés par l'adversaire (`blockedScoringAtt` de l'équipe elle-même chez Opta)
    bh, ba = _nombre(h.get("blockedScoringAtt")), _nombre(a.get("blockedScoringAtt"))
    if bh is not None and ba is not None:
        i = next((n for n, r in enumerate(rows) if r["key"] == "attempts_off_target"), len(rows) - 1) + 1
        rows.insert(i, {"key": "attempts_blocked", "label": "Tirs contrés", "home": int(bh), "away": int(ba)})
    return rows


POSTE = {"goalkeeper": "GOALKEEPER", "defender": "DEFENDER", "midfielder": "MIDFIELDER", "forward": "FORWARD"}


def _photo(img: Dict[str, Any]) -> str:
    for k, v in (img or {}).items():
        if isinstance(v, str) and v and "player" in k.lower():
            return MEDIA + v
    return ""


def _age(naissance: str, jour: str) -> Optional[int]:
    try:
        n, d = date.fromisoformat(naissance[:10]), date.fromisoformat(jour[:10])
    except ValueError:
        return None
    return d.year - n.year - ((d.month, d.day) < (n.month, n.day))


def joueurs_et_compos(lu: Dict[str, Any], ps: Dict[str, Any], match: Dict[str, Any], subs: List[Dict[str, Any]]
                      ) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]], set]:
    entrees = {s["_in"]: s for s in subs if s.get("_in")}
    sorties = {s["_out"]: s for s in subs if s.get("_out")}
    stats_par = {}
    infos = {}
    for x in (ps or {}).get("players") or []:
        pl = x.get("player") or {}
        pid = _pid(pl.get("playerId"))
        stats_par[pid] = _valeurs(x.get("stats") or [])
        infos[pid] = pl
    players: Dict[str, Dict[str, Any]] = {}
    gardiens = set()
    out: Dict[str, Any] = {"home": [], "away": [], "home_subs": [], "away_subs": [],
                           "home_formation": "", "away_formation": "", "home_coach": "", "away_coach": ""}
    for side in ("home", "away"):
        eq = (lu or {}).get(side) or {}
        out[f"{side}_formation"] = eq.get("tacticalFormation") or ""
        coach = next((s for s in eq.get("staff") or [] if "coach" in (s.get("roleLabel") or "").lower()), None)
        if coach:
            out[f"{side}_coach"] = coach.get("shortName") or ""
        for titulaire, liste in ((True, eq.get("fielded") or []), (False, eq.get("benched") or [])):
            for r in liste:
                pid = _pid(r.get("playerId"))
                e_in, e_out = entrees.get(pid), sorties.get(pid)
                st_brut = stats_par.get(pid, {})
                mins = _nombre(st_brut.get("minsPlayed"))
                if not titulaire and not e_in and not mins:
                    continue
                pos = POSTE.get((r.get("roleLabel") or "").lower(), "")
                if pos == "GOALKEEPER":
                    gardiens.add(pid)
                stats = {}
                if st_brut:
                    s = vers_espn(st_brut, OPTA_ESPN)
                    for cle, f in ligues.JOUEUR_CLES:
                        try:
                            v = f(s)
                        except (KeyError, TypeError, ZeroDivisionError):
                            v = None
                        if v is not None:
                            stats[cle] = int(v) if isinstance(v, float) and v == int(v) else (round(v, 3) if isinstance(v, float) else v)
                if mins is None:
                    debut = 0 if titulaire else (e_in["minute"] if e_in else 90)
                    mins = max(0, (e_out["minute"] if e_out else 90) - debut)
                info = infos.get(pid, {})
                code = (r.get("nationalityIsoCode") or info.get("nationalityIsoCode") or "").upper()
                players[pid] = {
                    "id": pid, "name": " ".join(x for x in (r.get("mediaFirstName"), r.get("mediaLastName")) if x) or r.get("shortName") or "",
                    "short": r.get("mediaLastName") or r.get("shortName") or "", "number": str(r.get("bibNumber") or ""),
                    "team": side, "pos": pos, "pos_fr": uefa.POSITION_FR.get(pos, ""),
                    "nationality": PAYS_FR.get(code) or r.get("nationality") or "", "flag": FLAG_CODES.get(code, ""),
                    "age": _age(info.get("dateOfBirth") or "", match.get("date") or ""),
                    **({"naissance": info["dateOfBirth"][:10]} if info.get("dateOfBirth") else {}),
                    "photo": _photo(r.get("imagery") or info.get("imagery") or {}),
                    "captain": bool(r.get("isCaptain")), "potm": False, "starter": titulaire,
                    "subbed_in": e_in["minute_label"] if e_in else None, "subbed_in_minute": e_in["minute"] if e_in else None,
                    "subbed_out": e_out["minute_label"] if e_out else None, "subbed_out_minute": e_out["minute"] if e_out else None,
                    "minutes": int(mins or 0), "stats": stats, "rating": None, "factors": []}
                c = players[pid]
                if titulaire:
                    tx, ty = _nombre(r.get("tacticalXPosition")), _nombre(r.get("tacticalYPosition"))
                    if tx is None or ty is None:
                        x, y = 50.0, 30.0
                    else:   # plateforme : y = 1 au but de l'équipe, ~0,1 en attaque ; x de 0 à 1 -> échelle des compos UEFA
                        y = 6.2 + max(0.0, min(1.0, (1.03 - ty) / 0.93)) * (45 - 6.2)
                        x = 100 * tx
                    out[side].append({"id": pid, "number": c["number"], "name": c["short"], "pos": pos, "captain": c["captain"],
                                      "potm": False, "x": round(x if side == "home" else 100 - x, 1),
                                      "y": round(y if side == "home" else 100 - y, 1), "rating": None, "subbed_out": c["subbed_out"]})
                else:
                    out[f"{side}_subs"].append({"id": pid, "number": c["number"], "name": c["short"], "minute": c["subbed_in"],
                                                "potm": False, "rating": None})
    return out, players, gardiens


def match_de_base(comp: str, e: Dict[str, Any]) -> Dict[str, Any]:
    m = e["_brut"]
    debut = e["debut"]
    h, a = dict(e["home_team"] or {}), dict(e["away_team"] or {})
    if e["score"]:
        h["score"], a["score"] = e["score"]
    return {"match_id": f"concacaf-{_hex(e['sdp_id'])}", "sdp_id": e["sdp_id"], "date": e["jour"], "date_utc": debut,
            "kickoff": ligues._kickoff_paris(debut), "status": e["statut"], "finished": e["fini"], "matchday": "",
            "venue": e["stade"], "attendance": None, "player_of_match": "", "penalties": f"{e['tab'][0]}-{e['tab'][1]}" if e["tab"] else "",
            "home_team": h, "away_team": a, "events": [], "goals": [], "momentum": [], "lineups": {}, "players": {},
            "stats": {"all": [], "1st": [], "2nd": []}, "is_french_match": h.get("is_french") or a.get("is_french"),
            **({"tab": list(e["tab"])} if e["tab"] else {}), "_saison": m.get("seasonId") or e.get("sdp_saison")}


def completer(match: Dict[str, Any]) -> str:
    """Détail d'un match terminé : « ok » ou « erreur » (le match reste au niveau de base ; le passage suivant réessaie)."""
    sid, mid = match.get("_saison") or "", match["sdp_id"]
    evs = fil(sid, mid)
    if evs is None:
        return "erreur"
    lu, st = _get(f"seasons/{_q(sid)}/matches/{_q(mid)}/lineups")
    if st == "erreur":
        return "erreur"
    ts, st2 = _get(f"seasons/{_q(sid)}/match/{_q(mid)}/teamstats")
    ps, st3 = _get(f"seasons/{_q(sid)}/match/{_q(mid)}/playerstats")
    if "erreur" in (st2, st3):
        return "erreur"
    mf, _ = _get(f"seasons/{_q(sid)}/match/{_q(mid)}/matchfacts")
    gardiens = {_pid(r.get("playerId")) for s in ("home", "away") for r in ((lu or {}).get(s) or {}).get("fielded", []) +
                ((lu or {}).get(s) or {}).get("benched", []) if (r.get("roleLabel") or "").lower() == "goalkeeper"}
    shown, goals, actions = lire_fil(evs, gardiens)
    subs = [s for s in shown if s["type"] == "sub"]
    lineups, players, _ = joueurs_et_compos(lu or {}, ps or {}, match, subs)
    for s in shown:
        s.pop("_in", None)
        s.pop("_out", None)
    h, a = match["home_team"], match["away_team"]
    h["formation"], a["formation"] = lineups.get("home_formation", ""), lineups.get("away_formation", "")
    att = _nombre(((mf or {}).get("matchFacts") or mf or {}).get("attendance")) if isinstance(mf, dict) else None
    if att and att > 0:
        match["attendance"] = int(att)
    rows = stats_equipes(ts or {})
    match.update({"events": shown, "goals": goals, "momentum": uefa.compute_momentum(actions) if actions else [],
                  "lineups": lineups, "players": players, "actions": actions,
                  "stats": {"all": rows, "1st": uefa.half_stats(actions, "FIRST_HALF"), "2nd": uefa.half_stats(actions, "SECOND_HALF")},
                  "source": SOURCE, "actions_sdp": len(evs)})
    if any(r["key"] == "xg" for r in rows):   # `construire_stats` écarte déjà un xG 0 / 0
        match["xg_source"] = SOURCE
    officiel = f"{h['score']}-{a['score']}"
    if (goals[-1]["score_after"] if goals else "0-0") != officiel:
        print(f"[WARN] {h['name']}-{a['name']} : buts reconstitués {goals[-1]['score_after'] if goals else '0-0'} ≠ score officiel {officiel}")
        match["buts_incomplets"] = True
    return "ok"


# ------------------------------------------------------------------------------
# Tests sans réseau (fixtures réelles allégées : tools/fixtures/concacaf/)
# ------------------------------------------------------------------------------

# ------------------------------------------------------------------------------
# Classements des groupes : ESPN, publiés seulement s'ils CONCORDENT avec les résultats de la plateforme
# ------------------------------------------------------------------------------
# La plateforme renvoie ses classements sans équipes ; ESPN les a (Gold Cup, Ligue des nations), mais son paramètre `season`
# est mal étiqueté (mesuré le 12/12/2026 : season=2024 et season=2026 renvoient tous deux « 2026-27 », avec des chiffres
# différents). Règle : chaque groupe ESPN des saisons voisines est comparé au bilan RECALCULÉ sur nos matchs de groupe terminés
# (mêmes équipes, et pour chacune joués, V, N, D, buts pour et contre, points à 3 / 1 / 0) ; un groupe n'est publié que si un
# groupe ESPN concorde exactement, avec le nom français de la plateforme. Sinon : pas de classement (jamais deviné).
ESPN_SLUG = {"ccc": "concacaf.champions", "gold": "concacaf.gold", "cnl": "concacaf.nations.league"}
# Codes ESPN différents des codes FIFA / CONCACAF (constatés le 12/12/2026, la concordance des bilans reste exigée) :
# Guadeloupe GDL (CONCACAF GLP), îles Vierges britanniques BVI (VGB), Bonaire BOE (BON), îles Vierges des États-Unis USVI (VIR).
CODES_ESPN = {"GDL": "GLP", "BVI": "VGB", "BOE": "BON", "USVI": "VIR"}


def zone_espn(note: str, ligue: str) -> Optional[str]:
    """Zone d'après la note ESPN. Une note peut viser plusieurs ligues de la Ligue des nations (« A: Qualifies for
    quarterfinals; B, C: Promoted ») : seule la partie de la ligue du groupe compte. « Possible promotion » = aucune zone."""
    parts = []
    for p in (note or "").split(";"):
        m = re.match(r"\s*([A-C](?:\s*,\s*[A-C])*)\s*:\s*(.*)", p)
        if m:
            if ligue and ligue in re.findall(r"[A-C]", m.group(1)):
                parts.append(m.group(2))
        else:
            parts.append(p)
    t = " ".join(parts).lower()
    if not t.strip() or "possible" in t:
        return None
    if "quarterfinal" in t or "qualif" in t:
        return "qualifie"
    if "promot" in t:
        return "promu"
    if "relegat" in t:
        return "relegue"
    if "eliminat" in t:
        return "elimine"
    return None


def bilans_groupes(liste: List[Dict[str, Any]]) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """{groupe: {code: {equipe, j, v, n, d, bp, bc, pts}}} d'après les matchs de groupe TERMINÉS de la liste."""
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for e in liste:
        if e.get("phase") != "groupes" or not e.get("groupe"):
            continue
        g = out.setdefault(e["groupe"], {})
        for t in (e.get("home_team"), e.get("away_team")):
            if t and t.get("short"):
                g.setdefault(t["short"], {"equipe": t, "j": 0, "v": 0, "n": 0, "d": 0, "bp": 0, "bc": 0, "pts": 0})
        if not e.get("fini") or not e.get("score") or not e.get("home_team") or not e.get("away_team"):
            continue
        (sh, sa), h, a = e["score"], e["home_team"]["short"], e["away_team"]["short"]
        for c, bp, bc in ((h, sh, sa), (a, sa, sh)):
            b = g[c]
            b["j"] += 1; b["bp"] += bp; b["bc"] += bc
            if bp > bc:
                b["v"] += 1; b["pts"] += 3
            elif bp == bc:
                b["n"] += 1; b["pts"] += 1
            else:
                b["d"] += 1
    return out


def lignes_espn(ch: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Lignes d'un groupe ESPN ; `note` brute gardée (zone décidée quand on connaît la ligue du groupe)."""
    out = []
    for x in ((ch.get("standings") or {}).get("entries")) or []:
        s = {y.get("name"): y.get("value") for y in x.get("stats") or []}
        t = x.get("team") or {}
        if s.get("rank") is None or not t.get("abbreviation"):
            continue
        note = (x.get("note") or {}).get("description") or ""
        code = t["abbreviation"].upper()
        out.append({"code": CODES_ESPN.get(code, code), "rank": int(s["rank"]), "j": int(s.get("gamesPlayed") or 0),
                    "v": int(s.get("wins") or 0), "n": int(s.get("ties") or 0), "d": int(s.get("losses") or 0),
                    "bp": int(s.get("pointsFor") or 0), "bc": int(s.get("pointsAgainst") or 0),
                    "pts": int(s.get("points") or 0), "note": note})
    return out


def concorde(bilan: Dict[str, Dict[str, Any]], lignes: List[Dict[str, Any]]) -> bool:
    if not lignes or {l["code"] for l in lignes} != set(bilan) or len(lignes) != len(bilan):
        return False
    if sorted(l["rank"] for l in lignes) != list(range(1, len(lignes) + 1)):
        return False
    return all(all(bilan[l["code"]][k] == l[k] for k in ("j", "v", "n", "d", "bp", "bc", "pts")) for l in lignes)


def groupe_publie(nom: str, bilan: Dict[str, Dict[str, Any]], lignes: List[Dict[str, Any]]) -> Dict[str, Any]:
    out = []
    m = re.match(r"Ligue ([A-C])\b", nom)
    ligue = m.group(1) if m else ""
    for l in sorted(lignes, key=lambda r: r["rank"]):
        t = bilan[l["code"]]["equipe"]
        zone = zone_espn(l["note"], ligue)
        gd = l["bp"] - l["bc"]
        out.append({"rank": l["rank"], "team_id": t.get("id"), "team": t.get("name"), "short_name": t.get("short"),
                    "country": t.get("country"), "flag": t.get("flag"), "logo": t.get("logo") or "", "is_french": bool(t.get("is_french")),
                    "played": l["j"], "won": l["v"], "drawn": l["n"], "lost": l["d"], "gf": l["bp"], "ga": l["bc"],
                    "gd": f"+{gd}" if gd > 0 else str(gd), "points": l["pts"], **({"zone": zone} if zone else {})})
    return {"id": nom, "nom": nom, "phase": "groupes", "lignes": out, "controle": "ESPN = résultats CONCACAF"}


def classements(comp: str, edition: int, liste: List[Dict[str, Any]],
                lire=None) -> List[Dict[str, Any]]:
    """Groupes de l'édition, ESPN contrôlé par nos résultats (voir plus haut). `lire(saison)` -> réponse ESPN (tests)."""
    bilans = bilans_groupes(liste)
    if not bilans or comp not in ESPN_SLUG:
        return []
    if lire is None:
        def lire(saison):
            d, st = ligues._get(f"{ligues.STANDINGS}/{ESPN_SLUG[comp]}/standings?season={saison}")
            return d if st == "ok" else None
    candidats = []
    for saison in (edition, edition - 1, edition - 2, edition + 1):
        d = lire(saison)
        for ch in (d or {}).get("children") or []:
            candidats.append(lignes_espn(ch))
    out, refus = [], []
    for nom in sorted(bilans):
        l = next((c for c in candidats if concorde(bilans[nom], c)), None)
        if l:
            out.append(groupe_publie(nom, bilans[nom], l))
        else:
            refus.append(nom)
    print(f"[CLASSEMENTS] {comp} {edition} : {len(out)} groupe(s) contrôlé(s) ESPN = CONCACAF"
          + (f", {len(refus)} sans concordance (non publiés) : {', '.join(refus)}" if refus else ""))
    return out

def _test() -> None:
    import os
    fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "concacaf")
    lire = lambda n: json.load(open(os.path.join(fx, n), encoding="utf-8"))
    # Liste : finale de la Coupe des champions 2026 (tirs au but), Gold Cup 2023 (groupes, sélections)
    cc = lire("ccc_2026_liste.json")["matches"]
    fin = entree("ccc", [m for m in cc if (m.get("matchSet") or {}).get("name") == "Final"][0], club=True)
    assert fin["tour"] == "Finale" and fin["phase"] == "finale" and fin["score"] == (1, 1) and fin["tab"] == (6, 5), fin
    assert fin["home_team"]["name"] == "Toluca" and fin["home_team"]["country"] == "MEX" and fin["home_team"]["flag"] == "mx"
    assert fin["jour"] == "2026-05-31" and fin["stade"] == "Estadio Nemesio Díez"
    r1 = entree("ccc", [m for m in cc if (m.get("matchSet") or {}).get("name") == "Round 1"][0], club=True)
    assert r1["tour"] == "1er tour" and r1["phase"] == "finale"
    gc = lire("gold_2023_liste.json")["matches"]
    assert traduire_tour("League A - Semifinals") == "Ligue A · Demi-finales" and traduire_tour("League C - 3rd Place Final") == \
        "Ligue C · Match pour la 3e place" and traduire_tour("League A and C Play-In") == "Barrages (ligues A et C)"
    assert tour_de({"roundName": "League B", "matchSet": {"name": "League C"}, "groupName": "Group A"}) == \
        ("groupes", "Ligue B", "Ligue B · Groupe A", None)
    eg = [entree("gold", m, club=False) for m in gc]
    nommer_tours(eg)
    assert [e["tour"] for e in eg if e["phase"] == "finale"] == ["Quarts de finale"] * 4 + ["Demi-finales"] * 2 + ["Finale"], \
        [e["tour"] for e in eg if e["phase"] == "finale"]
    assert next(e for e in eg if e["tour"] == "Finale")["home_team"]["name"] == "Mexique"
    bis = [dict(e, tour="") for e in eg if e["phase"] == "finale"][:5]   # 4 puis 1 : ne se divise pas par deux -> rien
    nommer_tours(bis)
    assert all(not e["tour"] for e in bis)
    g1 = entree("gold", [m for m in gc if m.get("groupName") == "Group A"][0], club=False)
    assert g1["phase"] == "groupes" and g1["groupe"] == "Groupe A" and g1["num_journee"] == 1 and g1["tour"] == "Phase de groupes"
    assert g1["home_team"]["country"] == "USA" and g1["home_team"]["name"] == "États-Unis"
    # Match complet : finale CC 2026
    base = match_de_base("ccc", fin)
    assert base["match_id"].startswith("concacaf-") and base["tab"] == [6, 5] and base["penalties"] == "6-5"
    gard = {_pid(r["playerId"]) for s in ("home", "away") for r in lire("ccc_finale_lineups.json")[s]["fielded"]
            if r["roleLabel"] == "Goalkeeper"}
    shown, goals, actions = lire_fil(lire("ccc_finale_feed.json"), gard)
    assert [(g["minute"], g["team"], g["scorer"], g["assist"], g["phase"]) for g in goals] == [
        ("104'", "home", "J. Díaz", "F. Arce", "FIRST_EXTRA_TIME"), ("114'", "away", "Joaquim", "J. Brunetta", "SECOND_EXTRA_TIME")], goals
    assert goals[-1]["score_after"] == "1-1"
    subs = [s for s in shown if s["type"] == "sub"]
    assert len(subs) == 12 and any(s["player"] == "J. Purata" and s["detail"] == "Remplace J. Garza" for s in subs)
    jaunes = [s for s in shown if s["type"] == "yellow_card"]
    assert len(jaunes) == 4
    # arrêt de L. García (gardien de Toluca, domicile) = tir cadré de Tigres (extérieur) + arrêt du gardien
    sv = [a for a in actions if a["type"] == "SAVE" and a["player"] == "L. García"]
    assert sv and all(a["team"] == "home" and a.get("gardien") for a in sv)
    assert sum(1 for a in actions if a["type"] == "SHOT_ON_GOAL" and a["team"] == "away") >= len(sv)
    mom = uefa.compute_momentum(actions)
    assert mom and all(-100 <= p["value"] <= 100 for p in mom) and mom[-1]["minute"] >= 120
    lu, ps, ts = lire("ccc_finale_lineups.json"), lire("ccc_finale_playerstats.json"), lire("ccc_finale_teamstats.json")
    lineups, players, _ = joueurs_et_compos(lu, ps, base, subs)
    assert lineups["home_formation"] == "4-4-2" and len(lineups["home"]) == 11 and len(lineups["away"]) == 11
    gk = [p for p in lineups["home"] if p["pos"] == "GOALKEEPER"][0]
    assert gk["y"] < 8 and [p for p in lineups["away"] if p["pos"] == "GOALKEEPER"][0]["y"] > 92
    assert all(p["y"] <= 46 for p in lineups["home"]) and all(p["y"] >= 54 for p in lineups["away"])
    rom = next(p for p in players.values() if p["short"] == "Romero")
    assert rom["minutes"] == 120 and rom["stats"]["passes_attempted"] == 50 and rom["stats"]["passes_completed"] == 40
    assert rom["stats"]["recovered_ball"] == 5
    purata = next(p for p in players.values() if p["short"] == "Purata")
    assert purata["subbed_in"] == "109'" and not purata["starter"]
    garza = next(p for p in players.values() if p["short"] == "Garza")
    assert garza["subbed_out"] == "109'"
    rows = {r["key"]: r for r in stats_equipes(ts)}
    assert rows["ball_possession"]["home"] == 44.7 and rows["attempts"]["home"] == 13 and rows["attempts"]["away"] == 15
    assert rows["xg"]["home"] == 0.744 and rows["corners"]["away"] == 7 and rows["attempts_blocked"]["home"] == 3
    assert rows["passes_accuracy"]["home"] == round(100 * 329 / 418, 1) and rows["fouls_committed"]["home"] == 24
    # noms des saisons
    assert ALPHA2_FIFA["MX"] == "MEX" and ALPHA2_FIFA["US"] == "USA"
    # Classements : groupe C de la Gold Cup 2025 (ESPN réel, Guadeloupe GDL chez ESPN = GLP), contrôle par nos résultats
    gc = lire("gold_2025_groupe_c.json")
    g = classements("gold", 2025, gc["liste"], lire=lambda s: gc["espn"] if s == 2025 else None)
    assert len(g) == 1 and g[0]["nom"] == "Groupe C", g
    assert [(r["short_name"], r["points"]) for r in g[0]["lignes"]] == [("PAN", 9), ("GUA", 6), ("JAM", 3), ("GLP", 0)], g
    assert g[0]["lignes"][0]["zone"] == "qualifie" and "zone" not in g[0]["lignes"][3]
    faux = json.loads(json.dumps(gc["liste"]))
    faux[0]["score"] = [faux[0]["score"][0] + 1, faux[0]["score"][1]]
    assert classements("gold", 2025, faux, lire=lambda s: gc["espn"]) == []   # un écart = groupe non publié
    assert zone_espn("A: Qualifies for quarterfinals; B, C: Promoted", "A") == "qualifie"
    assert zone_espn("A: Qualifies for quarterfinals; B, C: Promoted", "B") == "promu"
    assert zone_espn("A: Qualifies for quarterfinals; C: Possible promotion", "C") is None
    assert zone_espn("A: Relegated to League B", "A") == "relegue" and zone_espn("A: Relegated to League B", "B") is None
    print("[OK] concacaf : liste, tours, tirs au but, déroulé, arrêts, momentum, compos, stats joueurs / équipes")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Plateforme de données CONCACAF (accord du 12/12/2026)")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--liste", help="comp:édition (ex. ccc:2026)")
    a = ap.parse_args()
    if a.test:
        _test()
    elif a.liste:
        c, e = a.liste.split(":")
        sid = saison(c, int(e), c == "cnl")
        ms = matchs_saison(sid) if sid else None
        for m in ms or []:
            x = entree(c, m, c == "ccc")
            print(x["jour"], x["tour"], x["groupe"] or "", (x["home_team"] or {}).get("name"), x["score"], (x["away_team"] or {}).get("name"), x["statut"])
