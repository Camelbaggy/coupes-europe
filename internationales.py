#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compétitions internationales : sélections (Coupe du monde, Euro, Ligue des nations, avec leurs éliminatoires) et compétitions
mondiales de clubs (Coupe du monde des clubs, Coupe intercontinentale). Étude, mesures et décisions : docs/etude_internationales.md.

Sources (mesurées le 26/11/2026, sans clé) :
- UEFA (même API que les coupes d'Europe, `collector.build_match`) : Euro (`3`), Ligue des nations (`2014`), éliminatoires de la
  Coupe du monde zone Europe (`17`, phase QUALIFYING). Données riches : actions, ~200-380 stats d'équipe, stats des joueurs, compos.
- FIFA (`api.fifa.com/api/v3`, accord du propriétaire du 26/11/2026) : liste OFFICIELLE des matchs de la phase finale de la Coupe du
  monde, de la Coupe du monde des clubs et de la Coupe intercontinentale (noms français, tours, groupes, stades, pays des clubs).
- ESPN (`ligues.py`, flux Opta) : détail de ces mêmes matchs (actions, stats, xG en 2026, compos, joueurs). L'UEFA a aussi la phase
  finale de la Coupe du monde 2026 mais sans AUCUNE statistique : on ne l'utilise pas pour elle.

Rapprochement FIFA <-> ESPN (strict, jamais deviné) : sélection = code (abréviation ESPN == code FIFA) ; club = noms concordants
(`espn._noms_concordent`), UN SEUL club FIFA de l'édition ; match = mêmes deux équipes, jour UTC à ±1. Sinon : nom anglais ESPN, pas de
drapeau, tour ESPN traduit (`TOURS_ESPN`).

Flux ESPN réduit (anciens matchs, Coupe intercontinentale : < `SEUIL_FLUX_COMPLET` actions) : ni momentum, ni stats par mi-temps, ni
notes (règle de la Ligue 2) ; le match porte `flux: "reduit"`.

Édition = `seasonYear` UEFA (année de fin : Euro 2024 -> 2024, Ligue des nations 2026-27 -> 2027, Coupe du monde 2026 -> 2026) ; pour
les compétitions FIFA : année du tournoi (Coupe du monde des clubs 2025 -> 2025, Coupe intercontinentale 2026 -> 2026).
"""

import argparse
import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import collector
import espn
import ligues
import afc
import concacaf
import ratings
import uefa
from netutil import FLAG_CODES, fetch_json, fr

COMPETITIONS: Dict[str, Dict[str, Any]] = {
    "cdm": {"nom": "Coupe du monde", "court": "CdM", "famille": "selections", "uefa": 17, "fifa": [17],
            "espn": "fifa.world", "uefa_qualif_seulement": True, "majeure": True},
    "euro": {"nom": "Euro", "court": "Euro", "famille": "selections", "uefa": 3, "espn": "uefa.euro", "majeure": True},
    "ldn": {"nom": "Ligue des nations", "court": "LdN", "famille": "selections", "uefa": 2014, "espn": "uefa.nations",
            "edition_saison": True},
    "cdmc": {"nom": "Coupe du monde des clubs", "court": "CdMC", "famille": "clubs", "fifa": [10005, 107],
             "fifa_motif": "Clubs", "espn": "fifa.cwc"},
    "ci": {"nom": "Coupe intercontinentale", "court": "CI", "famille": "clubs", "fifa": [107],
           "fifa_motif": "Intercontinentale", "espn": "fifa.intercontinental_cup"},
    # CONCACAF : plateforme officielle (accord du 12/12/2026, concacaf.py) ; compétitions secondaires (jamais nommées dans la
    # notification commune, aucune alerte en direct)
    "ccc": {"nom": "Coupe des champions de la CONCACAF", "court": "CCC", "famille": "clubs", "sdp": "ccc", "confederation": "CONCACAF"},
    "gold": {"nom": "Gold Cup", "court": "Gold Cup", "famille": "selections", "sdp": "gold", "confederation": "CONCACAF"},
    "cnl": {"nom": "Ligue des nations de la CONCACAF", "court": "LdN CONCACAF", "famille": "selections", "sdp": "cnl",
            "edition_saison": True, "confederation": "CONCACAF"},
    # CAF et CONMEBOL (12/12/2026) : liste officielle FIFA (identifiants de compétition FIFA en chaînes pour les plus récentes) + détail ESPN
    # (flux réduit sauf la Libertadores : flux Opta complet mesuré, 1 285 actions) ; secondaires comme la CONCACAF (jamais nommées dans la
    # notification commune, aucune alerte en direct). Ligue des champions / Coupe de la Confédération : édition = année de FIN (« 2026/2027 » -> 2027).
    "cafcl": {"nom": "Ligue des champions de la CAF", "court": "LdC CAF", "famille": "clubs", "fifa": ["cse5oqqt2pzfcy8uz6yz3tkbj"],
              "espn": "caf.champions", "edition_saison": True, "confederation": "CAF", "espn_liste": True},
    "cafcc": {"nom": "Coupe de la Confédération de la CAF", "court": "C. Confédération", "famille": "clubs", "fifa": ["bx57cmq1edfq53ckfk791supi"],
              "espn": "caf.confed", "edition_saison": True, "confederation": "CAF", "espn_liste": True},
    "can": {"nom": "Coupe d'Afrique des nations", "court": "CAN", "famille": "selections", "fifa": [400132623], "espn": "caf.nations",
            "confederation": "CAF"},
    "lib": {"nom": "Copa Libertadores", "court": "Libertadores", "famille": "clubs", "fifa": [2000001035], "espn": "conmebol.libertadores",
            "confederation": "CONMEBOL"},
    "sud": {"nom": "Copa Sudamericana", "court": "Sudamericana", "famille": "clubs", "fifa": [2000001042], "espn": "conmebol.sudamericana",
            "confederation": "CONMEBOL"},
    "copa": {"nom": "Copa América", "court": "Copa América", "famille": "selections", "fifa": [400125862], "espn": "conmebol.america",
             "confederation": "CONMEBOL"},
    # AFC : API officielle du site the-afc.com (accord total de l'AFC du 12/12/2026, afc.py) pour la liste et les classements, ESPN pour le détail
    "acle": {"nom": "Ligue des champions Élite de l'AFC", "court": "LdC Élite AFC", "famille": "clubs", "afc": True, "espn": "afc.champions",
             "edition_saison": True, "confederation": "AFC"},
    "acl2": {"nom": "Ligue des champions Two de l'AFC", "court": "LdC Two AFC", "famille": "clubs", "afc": True, "espn": "afc.cup",
             "edition_saison": True, "confederation": "AFC"},
    "acup": {"nom": "Coupe d'Asie des nations", "court": "Coupe d'Asie", "famille": "selections", "afc": True, "espn": "afc.asian.cup",
             "confederation": "AFC"},
    # OFC (12/12/2026) : ni ESPN ni site officiel exploitable ; liste officielle de la FIFA = RÉSULTATS SEULS (score, tirs au but, tour, groupe, stade ;
    # aucun buteur, aucune composition, aucune statistique : la FIFA ne publie ni chronologie ni compo pour ces compétitions, mesuré sur les finales 2024 / 2026)
    "ofccl": {"nom": "Ligue des champions de l'OFC", "court": "LdC OFC", "famille": "clubs", "fifa": ["4y9msam43q5ddjdrhsvd7fo85"],
              "confederation": "OFC", "resultats_seuls": True},
    "ofcn": {"nom": "Coupe d'Océanie des nations", "court": "Coupe d'Océanie", "famille": "selections", "fifa": ["1aqs3ix3jq4deh7v9zl6n6cph"],
             "confederation": "OFC", "resultats_seuls": True},
}
ACTIONS_GARDEES: Dict[str, List[Dict[str, Any]]] = {}   # actions UEFA des matchs détaillés de ce processus (jamais publiées)
SEUIL_FLUX_COMPLET = 500       # actions ESPN : au-dessous, ancien flux / actions clés seulement (mesuré : 20-290 contre 1 340-1 970)
FIFA = "https://api.fifa.com/api/v3"
SOURCE_UEFA = "UEFA"
PAUSE_FIFA_S = 0.3

try:
    from zoneinfo import ZoneInfo
    PARIS = ZoneInfo("Europe/Paris")
except Exception:  # pragma: no cover
    PARIS = timezone(timedelta(hours=1))

# Tours ESPN (season.slug) quand le match FIFA n'est pas retrouvé
TOURS_ESPN = {"group-stage": ("Phase de groupes", "groupes"), "round-of-32": ("Seizièmes de finale", "finale"),
              "round-of-16": ("Huitièmes de finale", "finale"), "quarterfinals": ("Quarts de finale", "finale"),
              "semifinals": ("Demi-finales", "finale"), "3rd-place-match": ("Match pour la 3e place", "finale"),
              "final": ("Finale", "finale"),
              # tours de qualification des coupes de clubs CAF / CONMEBOL (slugs ESPN mesurés le 12/12/2026)
              "first-preliminary-round": ("1er tour préliminaire", "qualification"), "second-preliminary-round": ("2e tour préliminaire", "qualification"),
              "first-stage": ("1er tour", "qualification"), "second-stage": ("2e tour", "qualification"), "third-stage": ("3e tour", "qualification")}


def cle_ligue(comp: str) -> str:
    """Clé enregistrée dans `ligues.LIGUES` pour réutiliser son collecteur ESPN (dans CE processus seulement)."""
    k = f"int-{comp}"
    if k not in ligues.LIGUES:
        ligues.LIGUES[k] = {"slug": COMPETITIONS[comp]["espn"], "name": COMPETITIONS[comp]["nom"],
                            "short_name": COMPETITIONS[comp]["court"], "country": "", "country_name": ""}
    return k


def libelle_edition(comp: str, edition: int) -> str:
    return f"{edition - 1}-{str(edition)[2:]}" if COMPETITIONS[comp].get("edition_saison") else str(edition)


def edition_de(comp: str, jour: str) -> int:
    """Édition d'une date : saison UEFA (juillet -> juin) pour la Ligue des nations, année civile sinon (éliminatoires de l'Euro
    2028 joués en 2027 : édition donnée explicitement par l'appelant)."""
    d = date.fromisoformat(jour)
    return uefa.season_year_for(d) if COMPETITIONS[comp].get("edition_saison") else d.year


def jour_paris(iso: str) -> str:
    try:
        return datetime.fromisoformat((iso or "").replace("Z", "+00:00")).astimezone(PARIS).date().isoformat()
    except ValueError:
        return ""


def _fr_liste(v: Any) -> str:
    """Texte localisé FIFA ([{Locale, Description}]) : le français, sinon le premier."""
    if isinstance(v, list) and v:
        x = next((t for t in v if str(t.get("Locale", "")).lower().startswith("fr")), v[0])
        return (x.get("Description") or "").replace("\xa0", " ").replace("™", "").strip()
    return ""


# ------------------------------------------------------------------------------
# FIFA : liste officielle des matchs d'une édition
# ------------------------------------------------------------------------------
def fifa_saison(comp: str, edition: int) -> Optional[Tuple[Any, str]]:
    """(identifiant de compétition FIFA, identifiant de saison) de l'édition : nom de saison contenant l'année (et le motif de la
    compétition quand l'identifiant FIFA en regroupe plusieurs, ex. 107 = Coupe du monde des clubs ET Coupe intercontinentale)."""
    motif = COMPETITIONS[comp].get("fifa_motif", "")
    for idc in COMPETITIONS[comp].get("fifa") or []:
        d = fetch_json(f"{FIFA}/seasons?idCompetition={idc}&language=fr&count=100")
        for s in (d or {}).get("Results") or []:
            nom = _fr_liste(s.get("Name"))
            # saison à cheval (« 2026/2027 ») : l'édition est l'année de FIN, jamais l'année de début d'une autre saison
            ok = (re.search(rf"\b{edition - 1}\s*[/-]\s*{edition}\b", nom) if COMPETITIONS[comp].get("edition_saison")
                  else re.search(rf"\b{edition}\b", nom))
            if ok and (not motif or motif.lower() in nom.lower()):
                return idc, str(s.get("IdSeason"))
    return None


def fifa_matchs(idc: Any, ids: str) -> Optional[List[Dict[str, Any]]]:
    time.sleep(PAUSE_FIFA_S)
    d = fetch_json(f"{FIFA}/calendar/matches?language=fr&count=500&idCompetition={idc}&idSeason={ids}")
    if not isinstance(d, dict) or not isinstance(d.get("Results"), list):
        return None
    return d["Results"]


# Drapeaux (flagcdn) des membres de l'OFC absents de FLAG_CODES (codes FIFA) : Tahiti = Polynésie française
ISO_OFC = {"SOL": "sb", "TAH": "pf", "VAN": "vu", "FIJ": "fj", "PNG": "pg", "COK": "ck", "SAM": "ws", "ASA": "as", "TGA": "to", "NCL": "nc"}
STATUT_FIFA = {0: "Terminé", 1: "À venir", 3: "En cours", 4: "Abandonné", 7: "Reporté", 8: "Annulé", 9: "Forfait", 12: "Programmé"}   # 9 : sans score


def equipe_fifa(t: Optional[Dict[str, Any]], club: bool) -> Optional[Dict[str, Any]]:
    """Équipe FIFA au schéma des équipes de match (flag, country, name…). None pour une place à déterminer."""
    if not t or not t.get("IdTeam"):
        return None
    pays = (t.get("IdCountry") or "").upper()
    nom = _fr_liste(t.get("TeamName"))
    return {"flag": FLAG_CODES.get(pays, "") or ISO_OFC.get(pays, ""), "country": pays, "country_name": "" if club else nom,
            "id": f"fifa-{t['IdTeam']}", "fifa_id": str(t["IdTeam"]), "name": nom, "official_name": nom,
            "short": t.get("Abbreviation") or "", "is_french": pays == "FRA", "logo": "",
            "_noms": [x for x in {nom, t.get("ShortClubName") or "", t.get("Abbreviation") or ""} if x]}


# Libellés FIFA ramenés à ceux de l'UEFA (même tour = même libellé dans le menu et le tableau final ; « Bronze final » est le libellé FIFA,
# en anglais, du match pour la 3e place, mesuré le 26/11/2026 sur la Coupe du monde 2026)
TOURS_FIFA_FR = {"Bronze final": "Match pour la 3e place", "Match pour la troisième place": "Match pour la 3e place",
                 "Huitième de finale": "Huitièmes de finale", "Quart de finale": "Quarts de finale", "Demi-finale": "Demi-finales",
                 "Seizième de finale": "Seizièmes de finale",
                 # CAF / CONMEBOL (libellés FIFA mesurés le 12/12/2026)
                 "8èmes de finale": "Huitièmes de finale", "16èmes de finale": "Seizièmes de finale", "Match pour la 3ème place": "Match pour la 3e place",
                 "1e Tour préliminaire": "1er tour préliminaire", "2e Tour préliminaire": "2e tour préliminaire", "2ème tour": "2e tour", "3ème tour": "3e tour"}
# Tours de QUALIFICATION des coupes de clubs continentales (avant la phase de poules) : phase « qualification », jamais « finale »
QUALIF_FIFA = {"cafcl": ("1er tour préliminaire", "2e tour préliminaire"), "cafcc": ("1er tour préliminaire", "2e tour préliminaire"),
               "lib": ("1er tour", "2e tour", "3e tour"), "sud": ("1er tour",)}


def entree_fifa(comp: str, m: Dict[str, Any]) -> Dict[str, Any]:
    club = COMPETITIONS[comp]["famille"] == "clubs"
    # « Finale de la Coupe intercontinentale de la FIFA 2026 » -> « Finale de la Coupe intercontinentale »
    stage = re.sub(r"\s+de la FIFA(\s+\d{4})?$", "", _fr_liste(m.get("StageName")))
    stage = TOURS_FIFA_FR.get(stage, stage)
    groupe = _fr_liste(m.get("GroupName"))
    ko = not groupe
    qualif = stage in QUALIF_FIFA.get(comp, ())
    statut = m.get("MatchStatus")
    h, a = equipe_fifa(m.get("Home"), club), equipe_fifa(m.get("Away"), club)
    fini = statut == 0 and m.get("HomeTeamScore") is not None and m.get("AwayTeamScore") is not None
    stade = m.get("Stadium") or {}
    return {"source": "fifa", "fifa_id": str(m.get("IdMatch")), "debut": m.get("Date") or "", "jour": jour_paris(m.get("Date") or ""),
            "phase": "qualification" if qualif else ("finale" if ko else "groupes"), "tour": stage, "groupe": groupe or None,
            "home_team": h, "away_team": a,
            "attente": [m.get("PlaceHolderA") or "", m.get("PlaceHolderB") or ""],
            "score": (int(m["HomeTeamScore"]), int(m["AwayTeamScore"])) if fini else None,
            "tab": (m.get("HomeTeamPenaltyScore"), m.get("AwayTeamPenaltyScore"))
            if fini and (m.get("HomeTeamPenaltyScore") or m.get("AwayTeamPenaltyScore")) else None,
            "fini": fini, "statut": STATUT_FIFA.get(statut, "À venir"),
            # forfait (statut 9) : score ATTRIBUÉ par la FIFA quand il est donné (Medellín - Flamengo 0-3, Libertadores 2026) ; jamais un match joué
            **({"score_forfait": (int(m["HomeTeamScore"]), int(m["AwayTeamScore"]))}
               if statut == 9 and m.get("HomeTeamScore") is not None and m.get("AwayTeamScore") is not None else {}),
            "stade": _fr_liste(stade.get("Name")), "ville": _fr_liste(stade.get("CityName"))}


# ------------------------------------------------------------------------------
# UEFA : liste de l'édition
# ------------------------------------------------------------------------------
_UEFA: Dict[Tuple[int, int], Optional[List[Dict[str, Any]]]] = {}


def uefa_matchs(cid: int, edition: int) -> Optional[List[Dict[str, Any]]]:
    """Tous les matchs UEFA de l'édition (pagination par 500) ; None si une page est illisible (jamais de liste tronquée)."""
    if (cid, edition) not in _UEFA:
        out: List[Dict[str, Any]] = []
        for off in range(0, 5000, 500):
            data = fetch_json(f"https://match.uefa.com/v5/matches?competitionId={cid}&seasonYear={edition}"
                              f"&offset={off}&limit=500&order=ASC&language=FR")
            if not isinstance(data, list):
                out = None  # type: ignore[assignment]
                break
            out.extend(data)
            if len(data) < 500:
                break
        _UEFA[(cid, edition)] = out
    return _UEFA[(cid, edition)]


def phase_uefa(m: Dict[str, Any]) -> Tuple[str, str]:
    """(phase, tour) d'un match UEFA : qualification (round.phase QUALIFYING : groupes d'éliminatoires et barrages), groupes
    (phase de groupes / de ligue), finale (élimination directe)."""
    r = m.get("round") or {}
    tour = fr(r.get("translations"), "name") or (r.get("metaData") or {}).get("name", "")
    if (r.get("phase") or "") == "QUALIFYING":
        return "qualification", tour
    return ("groupes" if (r.get("mode") or "") == "GROUP" else "finale"), tour


def entree_uefa(m: Dict[str, Any]) -> Dict[str, Any]:
    phase, tour = phase_uefa(m)
    g = m.get("group") or {}
    total = (m.get("score") or {}).get("total") or {}
    pen = (m.get("score") or {}).get("penalty") or {}
    fini = m.get("status") == "FINISHED"
    debut = (m.get("kickOffTime") or {}).get("dateTime") or ""
    h, a = uefa.team_info(m.get("homeTeam") or {}), uefa.team_info(m.get("awayTeam") or {})
    md = m.get("matchday") or {}
    seq = str(md.get("sequenceNumber") or "")
    groupe_mode = ((m.get("round") or {}).get("mode") or "") == "GROUP"
    return {"source": "uefa", "uefa_id": str(m.get("id")), "debut": debut, "jour": jour_paris(debut), "phase": phase,
            "num_journee": int(seq) if groupe_mode and seq.isdigit() else None,
            "tour": tour, "groupe": fr(g.get("translations"), "name") or (g.get("metaData") or {}).get("groupName") or None,
            "journee": fr(md.get("translations"), "name") or None,
            "home_team": h, "away_team": a,
            "score": (int(total.get("home", 0)), int(total.get("away", 0))) if fini and total else None,
            "tab": (pen.get("home"), pen.get("away")) if fini and pen else None,
            "fini": fini, "statut": uefa.STATUS_FR.get(m.get("status", ""), (m.get("status") or "").title()),
            "stade": fr((m.get("stadium") or {}).get("translations"), "name"), "_brut": m}


def liste_edition(comp: str, edition: int) -> Optional[List[Dict[str, Any]]]:
    """Tous les matchs de l'édition (joués et à venir), triés par coup d'envoi ; None si une source est illisible."""
    cfg = COMPETITIONS[comp]
    out: List[Dict[str, Any]] = []
    if cfg.get("uefa"):
        brut = uefa_matchs(cfg["uefa"], edition)
        if brut is None:
            return None
        for m in brut:
            e = entree_uefa(m)
            if cfg.get("uefa_qualif_seulement") and e["phase"] != "qualification":
                continue   # phase finale de la Coupe du monde : FIFA + ESPN (l'UEFA n'en a aucune statistique)
            out.append(e)
    if cfg.get("fifa"):
        s = fifa_saison(comp, edition)
        if s:
            ms = fifa_matchs(*s)
            if ms is None:
                return None
            out += [entree_fifa(comp, m) for m in ms]
    if cfg.get("sdp"):
        sid = concacaf.saison(cfg["sdp"], edition, bool(cfg.get("edition_saison")))
        if sid:
            ms = concacaf.matchs_saison(sid)
            if ms is None:
                return None
            es = [concacaf.entree(comp, m, cfg["famille"] == "clubs") for m in ms]
            concacaf.nommer_tours(es)
            out += es
    if cfg.get("afc"):
        ms = afc.matchs(comp, edition, bool(cfg.get("edition_saison")))
        if ms is None:
            return None
        out += [afc.entree(comp, m, cfg["famille"] == "clubs", jour_paris) for m in ms]
    if cfg.get("espn_liste"):
        es = entrees_espn(comp, edition, out)
        if es is None:
            return None
        # match FIFA resté « à venir » plus de 3 jours après son coup d'envoi et absent d'ESPN : liste FIFA figée, retiré (ESPN fait foi)
        perime = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
        out = [e for e in out if not (e["source"] == "fifa" and not e["fini"] and e["statut"] == "À venir" and (e["debut"] or "9") < perime)]
        out += es
    out.sort(key=lambda e: (e["debut"], e.get("uefa_id") or e.get("fifa_id") or e.get("sdp_id") or e.get("espn_id") or ""))
    journees_fifa(out)
    for e in out:
        e["tour_court"] = tour_court(e["phase"], e["tour"], e.get("num_journee"))
    return out


_ESPN_MOIS: Dict[Tuple[str, str], Tuple[float, Optional[List[Dict[str, Any]]]]] = {}
TTL_ESPN_MOIS_S = 600


def mois_edition(comp: str, edition: int) -> List[str]:
    """Mois (AAAAMM) d'une édition : juillet -> juin pour une saison à cheval, janvier -> décembre sinon."""
    debut = date(edition - 1, 7, 1) if COMPETITIONS[comp].get("edition_saison") else date(edition, 1, 1)
    return [f"{debut.year + (debut.month - 1 + k) // 12}{(debut.month - 1 + k) % 12 + 1:02d}" for k in range(12)]


def meme_match_fifa(comp: str, ev: Dict[str, Any], m: Dict[str, Any], fifa: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Match FIFA d'un événement ESPN dont une seule équipe est reconnue (orthographes ESPN / FIFA différentes : « Al-Merrikh » / « Al
    Merreikh ») : jour ±1, équipe reconnue présente, même score si les deux sont terminés ; UN SEUL candidat, sinon None."""
    club = COMPETITIONS[comp]["famille"] == "clubs"
    equipes = {t["fifa_id"]: t for e in fifa for t in (e.get("home_team"), e.get("away_team")) if t}
    cs = (ev.get("competitions") or [{}])[0].get("competitors") or []
    connus = {c.get("homeAway"): f["fifa_id"] for c in cs for f in [equipe_fifa_de_espn(c, list(equipes.values()), club)] if f}
    if not connus or not m.get("date"):
        return None
    sc = (m["home_team"].get("score"), m["away_team"].get("score")) if m.get("finished") else None
    cand = []
    for e in fifa:
        if not e.get("home_team") or not e.get("away_team") or not e.get("jour"):
            continue
        if abs((date.fromisoformat(e["jour"]) - date.fromisoformat(m["date"])).days) > 1:
            continue
        ids = (e["home_team"]["fifa_id"], e["away_team"]["fifa_id"])
        cotes = {side: ids.index(fid) for side, fid in connus.items() if fid in ids}
        if not cotes:
            continue
        inv = any((side == "home") != (i == 0) for side, i in cotes.items())
        if sc and e["fini"] and e["score"] and (e["score"] if not inv else e["score"][::-1]) != sc:
            continue
        cand.append((e, inv))
    if len(cand) != 1:
        return None
    return cand[0][0]


def entrees_espn(comp: str, edition: int, fifa: List[Dict[str, Any]], lire: Optional[Callable[[str], Optional[List[Dict[str, Any]]]]] = None
                 ) -> Optional[List[Dict[str, Any]]]:
    """Matchs ESPN de l'édition ABSENTS de la liste FIFA (la FIFA n'a plus mis à jour la Ligue des champions et la Coupe de la
    Confédération de la CAF après les tours préliminaires, constaté le 12/12/2026). ESPN : `scoreboard?dates=AAAAMM` (un mois par requête ;
    l'intervalle de dates n'est pas servi pour ces compétitions). Un événement rapproché d'un match FIFA (mêmes équipes, jour ±1 :
    `match_espn`) est ignoré ; sinon entrée `source: "espn"` (tour d'après le slug ESPN, vide si inconnu). None si un mois est illisible."""
    slug = COMPETITIONS[comp]["espn"]

    def lire_mois(mois: str) -> Optional[List[Dict[str, Any]]]:
        cle = (slug, mois)
        t, v = _ESPN_MOIS.get(cle, (0.0, None))
        if v is not None and time.time() - t < TTL_ESPN_MOIS_S:
            return v
        d = fetch_json(f"{ligues.SITE}/{slug}/scoreboard?dates={mois}&limit=500")
        v = d.get("events") if isinstance(d, dict) and isinstance(d.get("events"), list) else None
        if v is not None:
            _ESPN_MOIS[cle] = (time.time(), v)
        return v
    lire = lire or lire_mois
    out: List[Dict[str, Any]] = []
    vus = set()
    for mois in mois_edition(comp, edition):
        evs = lire(mois)
        if evs is None:
            return None
        for ev in evs:
            if str(ev.get("id")) in vus:
                continue
            vus.add(str(ev.get("id")))
            m = match_espn(comp, ev, fifa)
            if not m.get("fifa_id"):
                fm = meme_match_fifa(comp, ev, m, fifa)
                if fm:
                    m["fifa_id"] = fm["fifa_id"]
            if m.get("fifa_id"):
                fm = next((e for e in fifa if e.get("fifa_id") == m["fifa_id"]), None)
                if fm and m["finished"] and not fm["fini"] and fm["statut"] not in ("Forfait", "Annulé"):
                    # liste FIFA figée « à venir » : le match est terminé chez ESPN (score orienté comme la liste FIFA)
                    hs, as_ = m["home_team"].get("score"), m["away_team"].get("score")
                    if hs is not None and as_ is not None:
                        hid, aid, fh = m["home_team"].get("fifa_id"), m["away_team"].get("fifa_id"), fm["home_team"]["fifa_id"]
                        inv = bool((hid and hid != fh) or (not hid and aid and aid == fh))
                        fm.update({"fini": True, "statut": "Terminé", "score": (as_, hs) if inv else (hs, as_), "score_source": "ESPN"})
                continue
            if not m.get("home_team") or not m.get("away_team"):
                continue
            h, a = m["home_team"], m["away_team"]
            out.append({"source": "espn", "espn_id": m["espn_id"], "debut": m.get("date_utc") or "", "jour": m["date"],
                        "phase": m["phase"], "tour": m["round"]["name"], "groupe": m.get("groupe"),
                        "home_team": h, "away_team": a, "attente": ["", ""],
                        "score": (h["score"], a["score"]) if m["finished"] and h.get("score") is not None and a.get("score") is not None else None,
                        "tab": None, "fini": bool(m["finished"]), "statut": "Terminé" if m["finished"] else (m.get("status") or "À venir"),
                        "stade": m.get("venue") or ""})
    return out


def journees_fifa(liste: List[Dict[str, Any]]) -> None:
    """Journée des matchs de groupe FIFA (la FIFA n'en donne pas) : k-ième match de CHACUNE des deux équipes dans l'ordre des coups
    d'envoi ; attribuée seulement si ce rang est le même pour les deux équipes (sinon absente, jamais devinée)."""
    vus: Dict[str, int] = {}
    for e in liste:
        if e["source"] != "fifa" or e["phase"] != "groupes" or not e.get("home_team") or not e.get("away_team"):
            continue
        h, a = e["home_team"]["fifa_id"], e["away_team"]["fifa_id"]
        vus[h], vus[a] = vus.get(h, 0) + 1, vus.get(a, 0) + 1
        e["num_journee"] = vus[h] if vus[h] == vus[a] else None


def tour_court(phase: str, tour: str, journee: Optional[int]) -> str:
    """Libellé du tour pour le menu (une entrée = un ensemble de matchs) : journée pour les phases de groupes et les groupes
    d'éliminatoires, nom du tour sinon."""
    if phase == "qualification" and journee:
        return f"Éliminatoires · J{journee}"
    if phase == "groupes" and journee:
        return f"{tour} · J{journee}"
    return tour


# ------------------------------------------------------------------------------
# ESPN : détail des matchs FIFA
# ------------------------------------------------------------------------------
def equipe_fifa_de_espn(c: Dict[str, Any], equipes: List[Dict[str, Any]], club: bool) -> Optional[Dict[str, Any]]:
    """Équipe FIFA de l'édition correspondant au participant ESPN `c` : par code pour une sélection, par les noms pour un club ;
    un SEUL candidat, sinon None."""
    t = c.get("team") or {}
    if not club:
        ab = (t.get("abbreviation") or "").upper()
        cand = [e for e in equipes if e["short"].upper() == ab or e["country"] == ab]
    else:
        noms = [x for x in (t.get("displayName"), t.get("shortDisplayName"), t.get("name"), t.get("location")) if x]
        cand = [e for e in equipes if espn._noms_concordent(e["_noms"], noms)]
    ids = {e["fifa_id"] for e in cand}
    return cand[0] if len(ids) == 1 else None


def _sans_prive(e: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in e.items() if not k.startswith("_")}


def match_espn(comp: str, ev: Dict[str, Any], liste: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Match de base ESPN (ligues.match_de_base) complété par la liste FIFA : noms français, pays, tour, groupe, stade."""
    lg = cle_ligue(comp)
    club = COMPETITIONS[comp]["famille"] == "clubs"
    m = ligues.match_de_base(lg, ev)
    m.pop("ligue", None)
    m["is_french_match"] = False
    equipes = {}
    for e in liste:
        for t in (e.get("home_team"), e.get("away_team")):
            if t and e["source"] == "fifa":
                equipes[t["fifa_id"]] = t
    cs = (ev.get("competitions") or [{}])[0].get("competitors") or []
    rap = {}
    for c in cs:
        side = c.get("homeAway")
        f = equipe_fifa_de_espn(c, list(equipes.values()), club)
        t = m.get(f"{side}_team")
        if t is None:
            continue
        if f:
            rap[side] = f["fifa_id"]
            t.update({k: f[k] for k in ("flag", "country", "country_name", "name", "official_name", "is_french", "fifa_id")})
            if not club:
                t["short"] = f["short"] or t["short"]
        else:
            t.update({"flag": "", "country": "", "country_name": "", "is_french": False})
            if not club:   # sélection non rapprochée : le code ESPN reste celui d'un pays (mesuré 48/48 en 2026)
                code = (t.get("short") or "").upper()
                t.update({"flag": FLAG_CODES.get(code, ""), "country": code if code in FLAG_CODES else "",
                          "is_french": code == "FRA"})
    m["is_french_match"] = m["home_team"]["is_french"] or m["away_team"]["is_french"]
    fm = None
    if len(rap) == 2:
        jour = (ev.get("date") or "")[:10]
        cand = [e for e in liste if e["source"] == "fifa" and e.get("home_team") and e.get("away_team")
                and {e["home_team"]["fifa_id"], e["away_team"]["fifa_id"]} == set(rap.values())
                and abs((date.fromisoformat(e["debut"][:10]) - date.fromisoformat(jour)).days) <= 1]
        fm = cand[0] if len(cand) == 1 else None
    if fm:
        m.update({"fifa_id": fm["fifa_id"], "phase": fm["phase"], "groupe": fm["groupe"],
                  "round": {"name": fm["tour"], "type": ""}, "tour_court": fm.get("tour_court") or fm["tour"],
                  "journee": fm.get("num_journee")})
        if fm.get("num_journee"):
            m["matchday_short"] = f"J{fm['num_journee']}"
        if fm.get("stade"):
            m["venue"] = m["venue_fifa"] = fm["stade"]   # nom officiel FIFA (en français), prioritaire sur celui d'ESPN
    else:
        tour, phase = TOURS_ESPN.get(((ev.get("season") or {}).get("slug") or ""), ("", "finale"))
        g = ((ev.get("competitions") or [{}])[0].get("group") or {}).get("name") or ""
        g = g.rsplit(" - ", 1)[-1]   # « 2026-27 CAF Champions League - Group A » -> « Group A »
        m.update({"phase": "groupes" if g else phase, "groupe": g.replace("Group", "Groupe") or None,
                  "round": {"name": tour, "type": ""}, "tour_court": tour, "journee": None})
    m["stage"] = "league" if m["phase"] == "groupes" else "qualifying" if m["phase"] == "qualification" else "knockout"
    return m


def match_fifa(comp: str, e: Dict[str, Any]) -> Dict[str, Any]:
    """Match RÉSULTAT SEUL d'après la liste FIFA (compétitions sans source de détail : OFC) : schéma des coupes, déroulé, compos et
    statistiques VIDES (jamais reconstitués), `flux: "reduit"`, `detail: "resultat"`."""
    h, a = _sans_prive(e["home_team"]), _sans_prive(e["away_team"])
    sh, sa = e["score"] if e.get("score") else (None, None)
    h["score"], a["score"] = sh, sa
    m: Dict[str, Any] = {
        "match_id": f"fifa-{e['fifa_id']}", "fifa_id": e["fifa_id"], "date": e["jour"], "date_utc": e["debut"],
        "kickoff": ligues._kickoff_paris(e["debut"]), "status": e["statut"], "finished": bool(e["fini"]),
        "matchday": "", "venue": e.get("stade") or "", "attendance": None, "player_of_match": "", "penalties": "",
        "home_team": h, "away_team": a, "events": [], "goals": [], "momentum": [], "lineups": {}, "players": {},
        "stats": {"all": [], "1st": [], "2nd": []}, "is_french_match": bool(h.get("is_french") or a.get("is_french")),
        "phase": e["phase"], "groupe": e.get("groupe"), "round": {"name": e["tour"], "type": ""},
        "tour_court": e.get("tour_court") or e["tour"], "journee": e.get("num_journee"),
        "flux": "reduit", "detail": "resultat", "source": "FIFA"}
    if e.get("num_journee"):
        m["matchday_short"] = f"J{e['num_journee']}"
    if e.get("tab") and None not in e["tab"]:
        m["tab"] = [e["tab"][0], e["tab"][1]]
        m["penalties"] = f"{e['tab'][0]}-{e['tab'][1]}"
    m["stage"] = "league" if m["phase"] == "groupes" else "qualifying" if m["phase"] == "qualification" else "knockout"
    return m


def completer_espn(comp: str, m: Dict[str, Any], avec_stats_joueurs: bool = True) -> str:
    r = ligues.completer_match(cle_ligue(comp), m, avec_stats_joueurs)
    if m.get("venue_fifa"):
        m["venue"] = m.pop("venue_fifa")
    if r == "ok" and (m.get("actions_opta") or 0) < SEUIL_FLUX_COMPLET:
        # ancien flux / actions clés : valeurs calculées fausses -> retirées (règle de la Ligue 2)
        m.update({"momentum": [], "flux": "reduit", "source": "ESPN"})
        m["stats"]["1st"], m["stats"]["2nd"] = [], []
        for p in (m.get("players") or {}).values():
            p["rating"], p["factors"] = None, []
    return r


# ------------------------------------------------------------------------------
# Collecte d'un jour
# ------------------------------------------------------------------------------
DELAI_APRES_COUP_MIN = 120   # match terminé collecté 2 h après le coup d'envoi (stats finalisées), comme les championnats


def _trop_tot(debut: str, maintenant: Optional[datetime]) -> bool:
    try:
        d = datetime.fromisoformat((debut or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    return maintenant is not None and maintenant < d + timedelta(minutes=DELAI_APRES_COUP_MIN)


def collecter_jour(comp: str, edition: int, jour: str, liste: Optional[List[Dict[str, Any]]] = None,
                   avec_stats_joueurs: bool = True, max_matchs: Optional[int] = None,
                   deja: Optional[Dict[str, Dict[str, Any]]] = None, maintenant: Optional[datetime] = None) -> Dict[str, Any]:
    """Matchs de l'édition joués le `jour` (heure de Paris), au schéma des coupes, plus `phase`, `groupe`, `tab`.
    `deja` : matchs complets d'un passage précédent ({match_id: match}), repris sans requête. `maintenant` : un match fini depuis
    moins de `DELAI_APRES_COUP_MIN` après son coup d'envoi n'est pas détaillé (`en_attente`).
    Bloc de compétition : {id, name, short_name, famille, edition, matches, incomplet, notes}."""
    deja = deja or {}
    cfg = COMPETITIONS[comp]
    liste = liste if liste is not None else liste_edition(comp, edition)
    incomplet = liste is None
    liste = liste or []
    du_jour = [e for e in liste if e["jour"] == jour]
    matchs: List[Dict[str, Any]] = []
    n = 0
    if cfg.get("resultats_seuls"):   # OFC : la liste FIFA est la seule source, résultat seul (rien à détailler, rien en attente)
        for e in du_jour:
            if e["source"] == "fifa" and e.get("home_team") and e.get("away_team") and (e["fini"] or e["statut"] not in ("À venir", "", "Programmé")):
                matchs.append(match_fifa(comp, e))
    for e in du_jour:
        if e["source"] != "uefa":
            continue
        if not e["fini"] and e["statut"] in ("À venir", ""):
            continue
        if e["uefa_id"] in deja:
            matchs.append(deja[e["uefa_id"]])
            continue
        if e["fini"] and _trop_tot(e["debut"], maintenant):
            print(f"[INFO] {cfg['court']} {e['home_team']['name']}-{e['away_team']['name']} : fini depuis trop peu, au passage suivant")
            incomplet = True
            continue
        if max_matchs is not None and n >= max_matchs:
            break
        n += 1
        t0 = time.time()
        m = collector.build_match(comp, e["_brut"], detailed=bool(e["home_team"]["is_french"] or e["away_team"]["is_french"]))
        m.update({"phase": e["phase"], "groupe": e["groupe"], "source": SOURCE_UEFA, "date": jour,
                  "tour_court": e["tour_court"], "journee": e.get("num_journee")})
        if e.get("tab"):
            m["tab"] = list(e["tab"])
        print(f"[INFO] {cfg['court']} {m['home_team']['name']} {m['home_team']['score']}-{m['away_team']['score']} "
              f"{m['away_team']['name']} (UEFA) : {len(m['events'])} actions, {len(m['players'])} joueurs, {time.time() - t0:.0f} s")
        matchs.append(m)
    for e in du_jour:
        if e["source"] != "sdp" or not e.get("home_team") or not e.get("away_team"):
            continue
        if not e["fini"] and e["statut"] in ("À venir", "Reporté", "Annulé", ""):
            continue
        mid = f"concacaf-{concacaf._hex(e['sdp_id'])}"
        if mid in deja:
            matchs.append(deja[mid])
            continue
        m = concacaf.match_de_base(comp, e)
        m.update({"phase": e["phase"], "groupe": e["groupe"], "round": {"name": e["tour"], "type": ""},
                  "tour_court": e["tour_court"], "journee": e.get("num_journee"),
                  "stage": "league" if e["phase"] == "groupes" else "knockout"})
        if e.get("num_journee"):
            m["matchday_short"] = f"J{e['num_journee']}"
        if e["fini"] and _trop_tot(e["debut"], maintenant):
            m["en_attente"] = True
            incomplet = True
        elif e["fini"] and (max_matchs is None or n < max_matchs):
            n += 1
            t0 = time.time()
            r = concacaf.completer(m)
            print(f"[INFO] {cfg['court']} {m['home_team']['name']} {m['home_team']['score']}-{m['away_team']['score']} "
                  f"{m['away_team']['name']} (CONCACAF) : {r}, {m.get('actions_sdp', 0)} actions, {len(m['players'])} joueurs, "
                  f"{time.time() - t0:.0f} s")
            if r != "ok":
                m["detail_manquant"] = True
                incomplet = True
        elif e["fini"]:
            m["detail_manquant"] = True
            incomplet = True
        m.pop("_saison", None)
        matchs.append(m)
    if cfg.get("resultats_seuls"):
        pass
    elif any(e["source"] in ("fifa", "espn") for e in du_jour) or (not cfg.get("uefa") and not cfg.get("sdp") and cfg.get("espn")):
        veille = (date.fromisoformat(jour) - timedelta(days=1)).isoformat()
        vus = set()
        for j in (veille, jour):
            evs, st = ligues.scoreboard(cle_ligue(comp), j)
            incomplet |= st != "ok"
            for ev in evs:
                m = match_espn(comp, ev, liste)
                if m["date"] != jour or m["espn_id"] in vus:
                    continue
                vus.add(m["espn_id"])
                if m["match_id"] in deja:
                    dm = deja[m["match_id"]]
                    fm = next((e for e in liste if dm.get("fifa_id") and e.get("fifa_id") == dm["fifa_id"]), None)
                    if fm:   # match déjà complet : seuls le tour et son libellé sont relus (libellés FIFA ramenés à ceux de l'UEFA)
                        dm["round"] = {**(dm.get("round") or {}), "name": fm["tour"]}
                        dm["tour_court"] = fm.get("tour_court") or fm["tour"]
                    matchs.append(dm)
                    continue
                if m["finished"] and _trop_tot(m.get("date_utc", ""), maintenant):
                    m["en_attente"] = True
                    incomplet = True
                elif m["finished"] and (max_matchs is None or n < max_matchs):
                    n += 1
                    t0 = time.time()
                    r = completer_espn(comp, m, avec_stats_joueurs)
                    print(f"[INFO] {cfg['court']} {m['home_team']['name']} {m['home_team']['score']}-{m['away_team']['score']} "
                          f"{m['away_team']['name']} (ESPN) : {r}, {m.get('actions_opta', 0)} actions, "
                          f"{len(m['players'])} joueurs, {time.time() - t0:.0f} s")
                    if r != "ok":
                        m["detail_manquant"] = True
                        incomplet = True
                    else:
                        espn_tab(m, liste)
                matchs.append(m)
        attendus = [e for e in du_jour if e["source"] == "fifa" and e["fini"]]
        if len([m for m in matchs if m.get("espn_id") and m["finished"]]) < len(attendus):
            print(f"[WARN] {cfg['court']} {jour} : {len(attendus)} match(s) terminé(s) chez la FIFA, "
                  f"{len([m for m in matchs if m.get('espn_id') and m['finished']])} chez ESPN")
            incomplet = True
    try:   # Complément non bloquant (FotMob / 365Scores) : notes internes, momentum interne, mi-temps, xG
        import enrichir_matchs
        enrichir_matchs.enrichir_matchs_jour("internationale", comp, matchs, saison=str(edition))
    except Exception as e:
        print(f"[ENRICHIR] {comp} {jour} : ignoré ({type(e).__name__}: {e})")
    # Notes : par source (stats UEFA, ESPN et compléments distincts)
    notes: Dict[str, Any] = {}
    def src_de(m: Dict[str, Any]) -> str:
        ns = m.get("notes_source")
        if ns == "FotMob (Opta)":
            return "fotmob"
        if ns == "365Scores":
            return "365scores"
        if ns == "LFP (Opta)":
            return "lfp"
        return "espn" if m.get("espn_id") else "sdp" if m.get("sdp_id") else "uefa"
    srcs = sorted({src_de(m) for m in matchs if m.get("players") and (not m.get("flux") or m.get("notes_source"))})
    for src in srcs:
        lot = [m for m in matchs if m.get("players") and (not m.get("flux") or m.get("notes_source")) and src_de(m) == src]
        if lot:
            notes[src] = ratings.rate_matches(lot)
            for m in lot:
                if sum(1 for p in (m.get("players") or {}).values() if p.get("rating") is not None) >= 14 and m.get("momentum") and m.get("flux") == "reduit":
                    m.pop("flux", None)
    for m in matchs:
        if m.get("actions") and m.get("match_id"):
            ACTIONS_GARDEES[m["match_id"]] = m["actions"]   # relues par resumes_intl (dossier IA) sans nouvelle requête
        m.pop("actions", None)   # jamais publiées (comme data.json) : le dossier IA les relit à l'UEFA
    matchs.sort(key=lambda x: (x.get("date_utc") or x.get("kickoff") or "", x["home_team"]["name"]))
    print(f"[INFO] {cfg['nom']} {libelle_edition(comp, edition)} : {len(matchs)} match(s) le {jour}")
    return {"id": comp, "name": cfg["nom"], "short_name": cfg["court"], "famille": cfg["famille"], "edition": edition,
            "edition_libelle": libelle_edition(comp, edition), "stage_type": "international",
            "matches": matchs, "incomplet": incomplet, "notes": notes}


def espn_tab(m: Dict[str, Any], liste: List[Dict[str, Any]]) -> None:
    """Tirs au but : lus dans la liste FIFA du même match (ESPN ne les donne pas dans le score)."""
    fm = next((e for e in liste if e.get("fifa_id") == m.get("fifa_id")), None)
    if fm and fm.get("tab"):
        h, a = fm["tab"]
        # la liste FIFA peut avoir domicile / extérieur inversés par rapport à ESPN (terrain neutre)
        if fm["home_team"] and fm["home_team"]["fifa_id"] != m["home_team"].get("fifa_id"):
            h, a = a, h
        m["tab"] = [h, a]
        m["penalties"] = f"{h}-{a}"


# ------------------------------------------------------------------------------
# Classements par groupe (officiels, état ACTUEL de l'édition)
# ------------------------------------------------------------------------------
def classements_uefa(cid: int, edition: int) -> Optional[List[Dict[str, Any]]]:
    """Groupes UEFA de l'édition : éliminatoires (`phase=QUALIFYING`, à demander à part : mesuré, sans elle seuls les groupes de la
    phase finale reviennent) puis phase de groupes / de ligue."""
    data: List[Dict[str, Any]] = []
    for ph in ("&phase=QUALIFYING", ""):
        d = fetch_json(f"https://standings.uefa.com/v1/standings?competitionId={cid}&seasonYear={edition}{ph}&language=FR")
        if d is None and not ph:
            return None
        if isinstance(d, list):
            for g in d:
                if ph:
                    (g.setdefault("group", {}))["phase"] = "QUALIFYING"
                if all((g.get("group") or {}).get("id") != (x.get("group") or {}).get("id") for x in data):
                    data.append(g)
    out = []
    for g in data:
        gr = g.get("group") or {}
        lignes = []
        for it in g.get("items") or []:
            t = uefa.team_info(it.get("team") or {})
            gd = int(it.get("goalDifference") or 0)
            lignes.append({"rank": int(it.get("rank") or len(lignes) + 1), "team_id": t["id"], "team": t["name"],
                           "short_name": t["short"], "country": t["country"], "flag": t["flag"], "logo": t["logo"],
                           "is_french": t["is_french"], "played": int(it.get("played") or 0), "won": int(it.get("won") or 0),
                           "drawn": int(it.get("drawn") or 0), "lost": int(it.get("lost") or 0),
                           "gf": int(it.get("goalsFor") or 0), "ga": int(it.get("goalsAgainst") or 0),
                           "gd": f"+{gd}" if gd > 0 else str(gd), "points": int(it.get("points") or 0),
                           **({"qualifie": True} if it.get("qualified") else {})})
        lignes.sort(key=lambda r: r["rank"])
        out.append({"id": str(gr.get("id") or ""), "nom": fr(gr.get("translations"), "name") or
                    (gr.get("metaData") or {}).get("groupName", ""),
                    "phase": "qualification" if gr.get("phase") == "QUALIFYING" else "groupes", "lignes": lignes})
    return out


ZONES_ESPN = [("best", "meilleur_troisieme"), ("advance", "qualifie"), ("eliminated", "elimine")]


def classements_espn(comp: str, edition: int, liste: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    saison_espn = edition - 1 if COMPETITIONS[comp].get("edition_saison") else edition   # ESPN : année de DÉBUT (« 2026-27 » -> 2026)
    data, st = ligues._get(f"{ligues.STANDINGS}/{COMPETITIONS[comp]['espn']}/standings?season={saison_espn}")
    if st != "ok":
        return None
    club = COMPETITIONS[comp]["famille"] == "clubs"
    equipes = {t["fifa_id"]: t for e in liste for t in (e.get("home_team"), e.get("away_team")) if t and e["source"] == "fifa"}
    out = []
    for ch in data.get("children") or []:
        lignes = []
        for x in ((ch.get("standings") or {}).get("entries")) or []:
            s = {y.get("name"): y.get("value") for y in x.get("stats") or []}
            if s.get("rank") is None:
                continue
            f = equipe_fifa_de_espn({"team": x.get("team") or {}}, list(equipes.values()), club)
            t = x.get("team") or {}
            code = (t.get("abbreviation") or "").upper()
            pays = f["country"] if f else (code if not club and code in FLAG_CODES else "")
            note = ((x.get("note") or {}).get("description") or "").lower()
            zone = next((z for motif, z in ZONES_ESPN if motif in note), None)
            gd = int(s.get("pointDifferential") or 0)
            lignes.append({"rank": int(s["rank"]), "team_id": f"espn-{t.get('id')}", "team": f["name"] if f else
                           (t.get("shortDisplayName") or t.get("displayName") or ""), "short_name": code, "country": pays,
                           "flag": FLAG_CODES.get(pays, ""), "is_french": pays == "FRA",
                           "played": int(s.get("gamesPlayed") or 0), "won": int(s.get("wins") or 0),
                           "drawn": int(s.get("ties") or 0), "lost": int(s.get("losses") or 0),
                           "gf": int(s.get("pointsFor") or 0), "ga": int(s.get("pointsAgainst") or 0),
                           "gd": f"+{gd}" if gd > 0 else str(gd), "points": int(s.get("points") or 0),
                           **({"zone": zone} if zone else {})})
        lignes.sort(key=lambda r: r["rank"])
        out.append({"id": ch.get("abbreviation") or ch.get("name") or "",
                    "nom": (ch.get("name") or "").rsplit(" - ", 1)[-1].replace("Group", "Groupe"), "phase": "groupes", "lignes": lignes})
    return out


def classements_calcules(liste: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Classement de chaque groupe RECALCULÉ sur les résultats de la liste (compétitions sans classement publié : OFC). Victoire 3 points,
    nul 1 ; rang = POINTS SEULS (règlement de départage non vérifié : égalité de points = même rang + `ex_aequo`, jamais de départage
    deviné ; différence de buts puis buts marqués servent seulement à l'ordre d'affichage). Forfait sur tapis vert compté s'il a un score."""
    groupes: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for e in liste:
        if e.get("phase") != "groupes" or not e.get("groupe") or not e.get("home_team") or not e.get("away_team"):
            continue
        g = groupes.setdefault(e["groupe"], {})
        for t in (e["home_team"], e["away_team"]):
            g.setdefault(t["fifa_id"], {"t": t, "j": 0, "v": 0, "n": 0, "d": 0, "bp": 0, "bc": 0})
        sc = e["score"] if e.get("fini") and e.get("score") else e.get("score_forfait")
        if not sc:
            continue
        for t, pour, contre in ((e["home_team"], sc[0], sc[1]), (e["away_team"], sc[1], sc[0])):
            x = g[t["fifa_id"]]
            x["j"] += 1; x["bp"] += pour; x["bc"] += contre
            x["v" if pour > contre else "n" if pour == contre else "d"] += 1
    out = []
    for nom in sorted(groupes):
        xs = list(groupes[nom].values())
        if not any(x["j"] for x in xs):
            continue
        for x in xs:
            x["pts"] = 3 * x["v"] + x["n"]
        xs.sort(key=lambda x: (-x["pts"], -(x["bp"] - x["bc"]), -x["bp"], x["t"]["name"]))
        lignes = []
        for x in xs:
            t, gd = x["t"], x["bp"] - x["bc"]
            rang = 1 + sum(1 for y in xs if y["pts"] > x["pts"])
            lignes.append({"rank": rang, "team_id": t["id"], "team": t["name"], "short_name": t.get("short") or "", "country": t.get("country") or "",
                           "flag": t.get("flag") or "", "is_french": bool(t.get("is_french")), "played": x["j"], "won": x["v"], "drawn": x["n"],
                           "lost": x["d"], "gf": x["bp"], "ga": x["bc"], "gd": f"+{gd}" if gd > 0 else str(gd), "points": x["pts"],
                           **({"ex_aequo": True} if sum(1 for y in xs if y["pts"] == x["pts"]) > 1 else {})})
        out.append({"id": nom, "nom": nom, "phase": "groupes", "calcule": True, "lignes": lignes})
    return out


def classement_concorde(groupes: List[Dict[str, Any]], liste: List[Dict[str, Any]]) -> bool:
    """Contrôle d'un classement ESPN d'une compétition continentale (le paramètre `season` d'ESPN est parfois mal étiqueté, vu sur la
    CONCACAF) : matchs joués (somme / 2) ET buts marqués du classement = ceux des matchs de groupe terminés de notre liste."""
    scores = [e["score"] if e.get("fini") else e["score_forfait"] for e in liste if e.get("phase") == "groupes"
              and ((e.get("fini") and e.get("score")) or e.get("score_forfait"))]   # un forfait sur tapis vert compte au classement
    j = sum(l["played"] for g in groupes for l in g["lignes"])
    bp = sum(l["gf"] for g in groupes for l in g["lignes"])
    return j == 2 * len(scores) and bp == sum(a + b for a, b in scores)


def classements(comp: str, edition: int, liste: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Classements officiels ACTUELS des groupes de l'édition (UEFA, sinon ESPN pour les compétitions FIFA). Pas de classement
    recalculé à une date passée à cette étape (règlements de départage à vérifier par compétition)."""
    cfg = COMPETITIONS[comp]
    groupes: List[Dict[str, Any]] = []
    sources = []
    if cfg.get("uefa"):
        g = classements_uefa(cfg["uefa"], edition)
        if g:
            groupes += [x for x in g if not (cfg.get("uefa_qualif_seulement") and x["phase"] != "qualification")]
            sources.append("UEFA")
    if cfg.get("fifa") and cfg.get("espn") and any(e["source"] in ("fifa", "espn") and e["phase"] == "groupes" for e in liste):
        g = classements_espn(comp, edition, liste)
        if g and cfg.get("confederation") and not classement_concorde(g, liste):
            print(f"[WARN] {cfg['court']} {edition} : classement ESPN non concordant avec nos matchs de groupe (saison ESPN ?) : non publié")
            g = None
        if g:
            groupes += g
            sources.append("ESPN" if not cfg.get("confederation") else "ESPN (contrôlé par nos résultats)")
    if cfg.get("resultats_seuls") and any(e.get("phase") == "groupes" for e in liste):
        g = classements_calcules(liste)
        if g:
            groupes += g
            sources.append("calculé sur les résultats FIFA (points seuls)")
    if cfg.get("afc"):   # AFC : classements OFFICIELS de l'API de l'AFC
        g = afc.classements(comp, edition, bool(cfg.get("edition_saison")), liste)
        if g:
            groupes += g
            sources.append("AFC")
    if cfg.get("sdp"):   # CONCACAF : ESPN seulement s'il concorde avec les résultats de la plateforme
        g = concacaf.classements(comp, edition, liste)
        if g:
            groupes += g
            sources.append("ESPN (contrôlé par les résultats CONCACAF)")
    return {"source": " + ".join(sources), "groupes": groupes}


# ------------------------------------------------------------------------------
# Programme (matchs à venir)
# ------------------------------------------------------------------------------
def programme(comp: str, liste: List[Dict[str, Any]], maintenant: datetime) -> List[Dict[str, Any]]:
    seuil = (maintenant - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
    out = []
    for e in liste:
        if e["fini"] or e["statut"] in ("Annulé", "Abandonné", "Arrêté", "Forfait"):
            continue
        if e["statut"] != "Reporté" and (e["debut"] or "") < seuil:
            continue
        x = {"id": e.get("uefa_id") or (f"concacaf-{concacaf._hex(e['sdp_id'])}" if e.get("sdp_id") else
                                        f"espn-{e['espn_id']}" if e.get("espn_id") else f"fifa-{e.get('fifa_id')}"), "debut": e["debut"], "date": e["jour"],
             "phase": e["phase"], "tour": e["tour"], "tour_court": e.get("tour_court") or e["tour"], "statut": e["statut"]}
        for side, att in (("home_team", 0), ("away_team", 1)):
            if e.get(side):
                x[side] = _sans_prive(e[side])
            else:
                x[side] = None
                x.setdefault("a_determiner", []).append(e.get("attente", ["", ""])[att] or "?")
        for k in ("groupe", "journee", "stade", "ville"):
            if e.get(k):
                x[k] = e[k]
        out.append(x)
    return out


def jours_joues(liste: List[Dict[str, Any]]) -> List[str]:
    return sorted({e["jour"] for e in liste if e["fini"] and e["jour"]})


# ------------------------------------------------------------------------------
# Tests sans réseau
# ------------------------------------------------------------------------------
def _test() -> None:
    assert libelle_edition("ldn", 2027) == "2026-27" and libelle_edition("cdm", 2026) == "2026"
    assert edition_de("ldn", "2026-11-17") == 2027 and edition_de("ldn", "2027-03-25") == 2027 and edition_de("cdm", "2026-07-19") == 2026
    assert jour_paris("2026-07-19T22:30:00Z") == "2026-07-20" and jour_paris("2026-07-19T19:00Z") == "2026-07-19"
    assert _fr_liste([{"Locale": "en-GB", "Description": "Spain"}, {"Locale": "fr-FR", "Description": "Espagne\xa0™"}]) == "Espagne"
    # Équipes FIFA (structure réelle allégée, calendrier 2026)
    fra = equipe_fifa({"IdTeam": "43946", "IdCountry": "FRA", "TeamName": [{"Locale": "fr-FR", "Description": "France"}],
                       "Abbreviation": "FRA", "ShortClubName": "France"}, club=False)
    sen = equipe_fifa({"IdTeam": "43879", "IdCountry": "SEN", "TeamName": [{"Locale": "fr-FR", "Description": "Sénégal"}],
                       "Abbreviation": "SEN", "ShortClubName": "Senegal"}, club=False)
    assert fra["is_french"] and fra["flag"] and sen["name"] == "Sénégal"
    assert equipe_fifa({"IdTeam": None}, False) is None
    # OFC : résultat seul (liste FIFA), drapeau d'un membre absent de FLAG_CODES, classement recalculé aux points seuls
    tah = equipe_fifa({"IdTeam": "9", "IdCountry": "TAH", "TeamName": [{"Locale": "fr-FR", "Description": "Tahiti"}], "Abbreviation": "TAH"}, club=False)
    fij = equipe_fifa({"IdTeam": "8", "IdCountry": "FIJ", "TeamName": [{"Locale": "fr-FR", "Description": "Fidji"}], "Abbreviation": "FIJ"}, club=False)
    assert tah["flag"] == "pf" and not tah["is_french"]
    eo = {"source": "fifa", "fifa_id": "x1", "debut": "2024-06-30T02:00:00Z", "jour": "2024-06-30", "phase": "finale", "tour": "Finale", "groupe": None,
          "home_team": tah, "away_team": fij, "score": (1, 1), "tab": (4, 3), "fini": True, "statut": "Terminé", "stade": "Stade X"}
    mo = match_fifa("ofcn", eo)
    assert mo["match_id"] == "fifa-x1" and mo["flux"] == "reduit" and mo["detail"] == "resultat" and mo["events"] == [] and mo["tab"] == [4, 3]
    assert mo["home_team"]["score"] == 1 and mo["stage"] == "knockout" and "_noms" not in mo["home_team"]
    gl = [{"phase": "groupes", "groupe": "Groupe A", "home_team": tah, "away_team": fij, "fini": True, "score": (2, 2)}]
    cg = classements_calcules(gl)
    assert [(l["rank"], l["points"], l.get("ex_aequo")) for l in cg[0]["lignes"]] == [(1, 1, True), (1, 1, True)]
    # Rapprochement ESPN -> FIFA : sélection par code
    assert equipe_fifa_de_espn({"team": {"abbreviation": "SEN", "displayName": "Senegal"}}, [fra, sen], False)["fifa_id"] == "43879"
    assert equipe_fifa_de_espn({"team": {"abbreviation": "XXX"}}, [fra, sen], False) is None
    # Club par les noms, un seul candidat
    psg = equipe_fifa({"IdTeam": "1", "IdCountry": "FRA", "TeamName": [{"Locale": "fr-FR", "Description": "Paris Saint-Germain"}],
                       "ShortClubName": "Paris Saint-Germain", "Abbreviation": "PSG"}, club=True)
    che = equipe_fifa({"IdTeam": "2", "IdCountry": "ENG", "TeamName": [{"Locale": "fr-FR", "Description": "Chelsea FC"}],
                       "ShortClubName": "Chelsea", "Abbreviation": "CHE"}, club=True)
    assert psg["country_name"] == "" and psg["is_french"]
    assert equipe_fifa_de_espn({"team": {"displayName": "Paris Saint-Germain", "abbreviation": "PSG"}}, [psg, che], True)["fifa_id"] == "1"
    assert equipe_fifa_de_espn({"team": {"displayName": "Chelsea", "abbreviation": "CHE"}}, [psg, che], True)["fifa_id"] == "2"
    assert equipe_fifa_de_espn({"team": {"displayName": "Real Madrid"}}, [psg, che], True) is None
    # Entrée FIFA : place à déterminer, programme
    e = entree_fifa("ci", {"IdMatch": "9", "Date": "2026-12-16T17:00:00Z", "MatchStatus": 1,
                           "StageName": [{"Locale": "fr-FR", "Description": "Finale"}], "GroupName": [],
                           "Home": {"IdTeam": "1", "IdCountry": "FRA", "Abbreviation": "PSG",
                                    "TeamName": [{"Locale": "fr-FR", "Description": "Paris Saint-Germain"}]},
                           "Away": None, "PlaceHolderA": "", "PlaceHolderB": "W4", "Stadium": {}})
    assert e["phase"] == "finale" and e["away_team"] is None and not e["fini"] and e["tour"] == "Finale"
    assert entree_fifa("cdm", {"StageName": [{"Locale": "fr-FR", "Description": "Bronze final"}]})["tour"] == "Match pour la 3e place"
    assert entree_fifa("cdm", {"StageName": [{"Locale": "fr-FR", "Description": "Quart de finale"}]})["tour"] == "Quarts de finale"
    assert entree_fifa("ci", {"StageName": [{"Locale": "fr-FR", "Description": "Derby des Amériques de la FIFA 2026™"}]})["tour"] \
        == "Derby des Amériques"
    p = programme("ci", [e], datetime(2026, 11, 26, tzinfo=timezone.utc))
    assert p[0]["away_team"] is None and p[0]["a_determiner"] == ["W4"] and "_noms" not in p[0]["home_team"]
    assert programme("ci", [e], datetime(2026, 12, 17, tzinfo=timezone.utc)) == []
    # Phase UEFA
    assert phase_uefa({"round": {"phase": "QUALIFYING", "mode": "GROUP"}})[0] == "qualification"
    assert phase_uefa({"round": {"phase": "TOURNAMENT", "mode": "GROUP"}})[0] == "groupes"
    assert phase_uefa({"round": {"phase": "TOURNAMENT", "mode": "KNOCK_OUT"}})[0] == "finale"
    assert tour_court("qualification", "Tour de qualification", 3) == "Éliminatoires · J3"
    assert tour_court("groupes", "Phase de ligue", 5) == "Phase de ligue · J5"
    assert tour_court("qualification", "Barrages", None) == "Barrages" and tour_court("finale", "Finale", None) == "Finale"
    eq = lambda i: {"fifa_id": str(i)}
    L = [{"source": "fifa", "phase": "groupes", "home_team": eq(a), "away_team": eq(b)} for a, b in
         ((1, 2), (3, 4), (1, 3), (2, 4), (4, 1), (2, 3), (5, 1))]
    journees_fifa(L)
    assert [e["num_journee"] for e in L] == [1, 1, 2, 2, 3, 3, None]
    # CAF / CONMEBOL (12/12/2026)
    assert mois_edition("cafcl", 2027)[0] == "202607" and mois_edition("cafcl", 2027)[-1] == "202706" and mois_edition("lib", 2026) == [f"2026{m:02d}" for m in range(1, 13)]
    tf = lambda d: {"StageName": [{"Locale": "fr-FR", "Description": d}], "GroupName": []}
    assert entree_fifa("cafcl", tf("1e Tour préliminaire"))["phase"] == "qualification" and entree_fifa("lib", tf("2ème tour"))["tour"] == "2e tour"
    assert entree_fifa("lib", tf("8èmes de finale"))["tour"] == "Huitièmes de finale" and entree_fifa("lib", tf("8èmes de finale"))["phase"] == "finale"
    ff = {**tf("Phase de poules"), "GroupName": [{"Locale": "fr-FR", "Description": "Groupe A"}], "MatchStatus": 9, "HomeTeamScore": 0, "AwayTeamScore": 3}
    e9 = entree_fifa("lib", ff)
    assert e9["statut"] == "Forfait" and not e9["fini"] and e9["score"] is None and e9["score_forfait"] == (0, 3)
    racine = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "continentales")
    evs = json.load(open(os.path.join(racine, "caf_champions_202612.json"), encoding="utf-8"))["events"]
    eq = lambda i, nom, pays: {"fifa_id": i, "name": nom, "short": "", "country": pays, "flag": "", "country_name": "", "official_name": nom,
                               "is_french": False, "_noms": [nom]}
    # Horoya - Pyramids connu de la FIFA (une seule équipe reconnue : « Pyramids »), Colombe - Simba inconnu : seule entrée ESPN
    fifa = [{"source": "fifa", "fifa_id": "F1", "jour": "2026-12-06", "debut": "2026-12-06T14:00:00Z", "fini": False, "statut": "À venir", "score": None,
             "phase": "groupes", "tour": "Phase de poules", "groupe": "Groupe D", "home_team": eq("1", "Horoya AC Conakry", "GUI"),
             "away_team": eq("2", "Pyramids", "EGY")}]
    es = entrees_espn("cafcl", 2027, fifa, lire=lambda mois: evs if mois == "202612" else [])
    assert len(es) == 1 and es[0]["source"] == "espn" and es[0]["groupe"] == "Groupe C" and es[0]["jour"] == "2026-12-06" and es[0]["fini"], es
    assert fifa[0]["fini"] and fifa[0]["score"] == (0, 3) and fifa[0]["score_source"] == "ESPN", fifa[0]   # liste FIFA figée complétée
    assert entrees_espn("cafcl", 2027, [], lire=lambda mois: None) is None   # mois illisible : liste illisible
    gr = [{"lignes": [{"played": 1, "gf": 3}, {"played": 1, "gf": 0}]}]
    assert classement_concorde(gr, [fifa[0]]) and not classement_concorde(gr, [])
    assert classement_concorde(gr, [{"phase": "groupes", "fini": False, "score_forfait": (0, 3)}])     # forfait sur tapis vert compté
    import fiches_internationales   # copie des slugs ESPN (ce module n'importe pas le collecteur)
    assert all(fiches_internationales.SLUGS_ESPN.get(k) == c["espn"] for k, c in COMPETITIONS.items() if c.get("espn")), "SLUGS_ESPN"
    print("[OK] internationales : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Compétitions internationales : collecte d'un jour d'une édition")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--comp", choices=list(COMPETITIONS))
    ap.add_argument("--edition", type=int)
    ap.add_argument("--date")
    ap.add_argument("--max-matchs", type=int)
    ap.add_argument("--sans-joueurs", action="store_true")
    ap.add_argument("--liste", action="store_true", help="affiche la liste de l'édition (jours joués, à venir)")
    ap.add_argument("--sortie", default="internationales_raw.json")
    a = ap.parse_args()
    if a.test:
        _test()
    elif a.comp and a.edition and a.liste:
        L = liste_edition(a.comp, a.edition) or []
        print(f"{len(L)} matchs, {len(jours_joues(L))} jours joués ; sources : "
              f"{ {s: sum(1 for e in L if e['source'] == s) for s in ('uefa', 'fifa')} }")
        for e in L[-5:]:
            print(" ", e["jour"], e["phase"], e["tour"], e.get("groupe"), (e["home_team"] or {}).get("name"),
                  e["score"], (e["away_team"] or {}).get("name"), e["statut"])
    elif a.comp and a.edition and a.date:
        res = collecter_jour(a.comp, a.edition, a.date, None, not a.sans_joueurs, a.max_matchs)
        with open(a.sortie, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print(f"[OK] -> {a.sortie}")
    else:
        ap.print_help()
