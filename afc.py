#!/usr/bin/env python3
"""
AFC : API du site officiel de la Confédération asiatique (`api.the-afc.com/sportdb-connector/api/v1/`, celle que le site
the-afc.com déclare dans sa configuration publique `widgetApiUrl`). Accord TOTAL de l'AFC obtenu par le propriétaire le 12/12/2026
(l'AFC a confirmé avoir le pouvoir de l'accorder) : lecture par programme et affichage, crédit « AFC ». Sans clé ; User-Agent qui
mentionne l'accord, 1 requête par seconde au plus. Données d'origine Opta.

Ce que donne l'API (mesuré le 12/12/2026) : `fixtures?competitionCodes=<code>&season=<saison>&locale=en` = tous les matchs d'une
saison (statut, date et heure UTC, stade, équipes avec pays, score, buts avec buteur, cartons, remplacements, tirs au but par
`scoreByPeriods.penalty`) ; `standings?competitionCode=<code>&season=<saison>&locale=en` = classements OFFICIELS des groupes /
zones ; `teams?competitionCodes=<code>&season=<saison>`. Le détail complet d'un match (actions, statistiques, compositions) n'y a
pas été trouvé : il vient d'ESPN (`ligues.completer_match`, Ligue des champions Élite = flux Opta complet), comme pour la CAF et la
CONMEBOL. Ce module ne fait que LIRE l'API et convertir au schéma des entrées de liste d'`internationales.py` (source « fifa » :
même rapprochement avec ESPN que les listes FIFA, `origine: "AFC"`).

Compétitions : Ligue des champions Élite (`acle`), Ligue des champions Two (`acl2`), Coupe d'Asie (`acup`). Saison AFC : « 20262027 »
pour une saison à cheval, « 2027 » pour la Coupe d'Asie. La Challenge League (absente d'ESPN) n'est pas intégrée.

Pièges : `locale=fr` n'existe pas (noms anglais ; pays traduits par `PAYS_FR`) ; la Coupe d'Asie 2027 est publiée en statut
« postponed » alors que ses dates sont fixées (match d'ouverture le 7 janvier 2027) : un match `postponed` dont la date est À VENIR est
affiché « À venir » (jamais « Reporté » sur cette seule foi), un match `postponed` passé reste « Reporté ».
"""
import gzip
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from netutil import FLAG_CODES

BASE = "https://api.the-afc.com/sportdb-connector/api/v1/"
UA = "coupes-europe/1.0 (accord AFC ; https://github.com/Camelbaggy/coupes-europe)"
PAUSE_S = 1.0
SOURCE = "AFC (Opta)"
_dernier = [0.0]

CODES = {"acle": "afc-champions-league-elite", "acl2": "afc-champions-league-two", "acup": "afc-asian-cup"}

# Codes FIFA absents de netutil.FLAG_CODES (drapeaux flagcdn) : membres de l'AFC
ISO_AFC = {"PRK": "kp", "MAS": "my", "HKG": "hk", "TPE": "tw", "OMA": "om", "BHR": "bh", "KUW": "kw", "YEM": "ye", "SIN": "sg",
           "MYA": "mm", "LAO": "la", "CAM": "kh", "BAN": "bd", "NEP": "np", "SRI": "lk", "MDV": "mv", "BHU": "bt", "AFG": "af",
           "MNG": "mn", "MAC": "mo", "BRU": "bn", "GUM": "gu", "TLS": "tl"}

PAYS_FR = {"AUS": "Australie", "BHR": "Bahreïn", "BAN": "Bangladesh", "BHU": "Bhoutan", "BRU": "Brunei", "CAM": "Cambodge",
           "CHN": "Chine", "TPE": "Taipei chinois", "GUM": "Guam", "HKG": "Hong Kong", "IND": "Inde", "IDN": "Indonésie",
           "IRN": "Iran", "IRQ": "Irak", "JPN": "Japon", "JOR": "Jordanie", "KOR": "Corée du Sud", "PRK": "Corée du Nord",
           "KUW": "Koweït", "KGZ": "Kirghizistan", "LAO": "Laos", "LBN": "Liban", "MAC": "Macao", "MAS": "Malaisie",
           "MDV": "Maldives", "MNG": "Mongolie", "MYA": "Birmanie", "NEP": "Népal", "OMA": "Oman", "PAK": "Pakistan",
           "PLE": "Palestine", "PHI": "Philippines", "QAT": "Qatar", "KSA": "Arabie saoudite", "SIN": "Singapour",
           "SRI": "Sri Lanka", "SYR": "Syrie", "TJK": "Tadjikistan", "THA": "Thaïlande", "TLS": "Timor oriental",
           "TKM": "Turkménistan", "UAE": "Émirats arabes unis", "UZB": "Ouzbékistan", "VIE": "Viêt Nam", "YEM": "Yémen",
           "AFG": "Afghanistan"}

STAGES = {"PRELIMINARY STAGE": ("qualification", "Tours préliminaires"), "PLAY-OFF STAGE": ("qualification", "Barrages"),
          "PLAYOFF STAGE": ("qualification", "Barrages"), "LEAGUE STAGE": ("groupes", "Phase de ligue"),
          "GROUP STAGE": ("groupes", "Phase de groupes"), "ROUND OF 32": ("finale", "Seizièmes de finale"),
          "ROUND OF 16": ("finale", "Huitièmes de finale"), "QUARTER-FINALS": ("finale", "Quarts de finale"),
          "SEMI-FINALS": ("finale", "Demi-finales"), "FINAL": ("finale", "Finale"), "3RD PLACE": ("finale", "Match pour la 3e place")}
GROUPES = {"East": "Est", "West": "Ouest"}
STATUTS = {"played": "Terminé", "scheduled": "À venir", "fixture": "À venir", "playing": "En cours", "live": "En cours",
           "cancelled": "Annulé", "abandoned": "Abandonné", "suspended": "Arrêté", "awarded": "Forfait"}


def _get(chemin: str, essais: int = 3) -> Tuple[Optional[Any], str]:
    """(données, statut) : « ok », « absent » (HTTP 404 / 422) ou « erreur ». Une requête par seconde au plus."""
    url = chemin if chemin.startswith("http") else BASE + chemin
    for k in range(essais):
        attente = PAUSE_S - (time.time() - _dernier[0])
        if attente > 0:
            time.sleep(attente)
        _dernier[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                brut = r.read()
                if brut[:2] == b"\x1f\x8b":   # l'API répond compressé même sans Accept-Encoding
                    brut = gzip.decompress(brut)
                return json.loads(brut.decode("utf-8")), "ok"
        except urllib.error.HTTPError as e:
            if e.code in (404, 422):
                return None, "absent"
            if e.code in (401, 403, 429):
                print(f"[WARN] AFC : HTTP {e.code} sur {url}, arrêt de la lecture")
                return None, "erreur"
        except Exception:
            pass
        time.sleep(2 * (k + 1))
    return None, "erreur"


def saison(comp: str, edition: int, edition_saison: bool) -> str:
    return f"{edition - 1}{edition}" if edition_saison else str(edition)


def matchs(comp: str, edition: int, edition_saison: bool) -> Optional[List[Dict[str, Any]]]:
    """Tous les matchs de la saison ; [] si l'AFC n'a pas cette saison ; None si illisible."""
    d, st = _get(f"fixtures?competitionCodes={CODES[comp]}&season={saison(comp, edition, edition_saison)}&locale=en")
    if st == "absent":
        return []
    if st != "ok" or not isinstance(d, dict) or not isinstance(d.get("data"), list):
        return None
    return d["data"]


def drapeau(code: str) -> str:
    return FLAG_CODES.get(code, "") or ISO_AFC.get(code, "")


def equipe(t: Optional[Dict[str, Any]], club: bool) -> Optional[Dict[str, Any]]:
    """Équipe au schéma des équipes FIFA d'`internationales.equipe_fifa` (identifiant `afc-<id Opta>`)."""
    if not t or not t.get("id"):
        return None
    pays = (t.get("teamCountryCode") or "").upper()
    brut = (t.get("name") or "").strip()
    if brut.isupper() and len(brut) > 4:   # quelques noms en capitales dans la source (« GAMBA OSAKA ») : casse rétablie, rien d'autre
        brut = " ".join(w if len(w) <= 2 else w.title() for w in brut.split())   # « SC », « FC » gardés
    nom = brut if club else PAYS_FR.get(pays, (t.get("name") or "").strip())
    noms = [x for x in {nom, t.get("name") or "", t.get("officialName") or "", t.get("abbreviation") or ""} if x]
    return {"flag": drapeau(pays), "country": pays, "country_name": "" if club else nom,
            "id": f"afc-{t['id']}", "fifa_id": f"afc-{t['id']}", "name": nom, "official_name": t.get("officialName") or nom,
            "short": t.get("abbreviation") or "", "is_french": pays == "FRA", "logo": "", "_noms": noms}


def _debut(m: Dict[str, Any]) -> str:
    j, h = m.get("dateVenue") or "", (m.get("timeVenueUTC") or "")[:5]
    return f"{j}T{h}:00Z" if j and h and not m.get("noTime") else (f"{j}T00:00:00Z" if j else "")


def statut(m: Dict[str, Any], maintenant: datetime) -> str:
    s = (m.get("status") or "").lower()
    if s == "postponed":
        return "Reporté" if _debut(m) and _debut(m) < maintenant.strftime("%Y-%m-%dT%H:%M") else "À venir"
    return STATUTS.get(s, "À venir")


def score_final(m: Dict[str, Any]) -> Tuple[int, int]:
    """Score à la fin du match. `homeGoals` / `awayGoals` = score après 90 minutes ; après une prolongation, `scoreByPeriods.extraTime`
    (vu sur la finale de la LdC Élite 2026 : 0-0 puis 1-0 a.p., but à la 96e). Cumulé ou non ? La liste des buts (`result.goals`, équipe
    `teamId`, périodes 1 à 4 : les tirs au but portent « Penalty Shootout ») départage ; si elle ne départage pas, la lecture cumulée (le score de la prolongation n'est jamais
    inférieur au score réglementaire) est gardée quand elle est cohérente."""
    r = m.get("result") or {}
    base = (int(r["homeGoals"]), int(r["awayGoals"]))
    et = ((r.get("scoreByPeriods") or {}).get("extraTime") or {})
    if et.get("home") is None or et.get("away") is None:
        return base
    cumul, ajout = (int(et["home"]), int(et["away"])), (base[0] + int(et["home"]), base[1] + int(et["away"]))
    hid, aid = (m.get("homeTeam") or {}).get("id"), (m.get("awayTeam") or {}).get("id")
    buts = [g for g in r.get("goals") or [] if str(g.get("periodId")) in ("1", "2", "3", "4")]   # tirs au but : « Penalty Shootout »
    compte = (sum(1 for g in buts if g.get("teamId") == hid), sum(1 for g in buts if g.get("teamId") == aid))
    if compte == ajout and compte != cumul:
        return ajout
    if cumul[0] >= base[0] and cumul[1] >= base[1]:
        return cumul
    return ajout


def entree(comp: str, m: Dict[str, Any], club: bool, jour_paris, maintenant: Optional[datetime] = None) -> Dict[str, Any]:
    """Entrée de liste (schéma d'`internationales.entree_fifa`, source « fifa », origine AFC)."""
    maintenant = maintenant or datetime.now(timezone.utc)
    stage = ((m.get("stage") or {}).get("name") or "").strip().upper()
    phase, tour = STAGES.get(stage, ("finale" if stage else "groupes", stage.title() if stage else ""))
    g = ((m.get("group") or {}).get("name") or "").strip()
    groupe = GROUPES.get(g, re.sub(r"^Group\b", "Groupe", g)) or None
    if phase == "groupes" and not groupe and comp == "acle":
        groupe = None
    r = m.get("result") or {}
    st = statut(m, maintenant)
    fini = st == "Terminé" and r.get("homeGoals") is not None and r.get("awayGoals") is not None
    pen = ((r.get("scoreByPeriods") or {}).get("penalty") or {})
    score = score_final(m) if fini else None
    tab = (int(pen["home"]), int(pen["away"])) if fini and pen.get("home") is not None and pen.get("away") is not None else None
    stade = m.get("stadium") or {}
    d = _debut(m)
    return {"source": "fifa", "origine": "AFC", "fifa_id": f"afc-{m.get('matchId')}", "debut": d, "jour": jour_paris(d) if d else "",
            "phase": phase, "tour": tour, "groupe": groupe,
            "home_team": equipe(m.get("homeTeam"), club), "away_team": equipe(m.get("awayTeam"), club), "attente": ["", ""],
            "score": score, "tab": tab, **({"prolongation": True} if fini and score != (int(r["homeGoals"]), int(r["awayGoals"])) else {}), "fini": fini, "statut": st,
            "stade": re.sub(r"\s*\([^)]*\)\s*$", "", stade.get("name") or ""), "ville": ""}


def classements(comp: str, edition: int, edition_saison: bool, liste: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    """Classements OFFICIELS de l'AFC (groupes ou zones Est / Ouest), au schéma des groupes publiés ; None si illisible."""
    d, st = _get(f"standings?competitionCode={CODES[comp]}&season={saison(comp, edition, edition_saison)}&locale=en")
    if st == "absent":
        return []
    if st != "ok" or not isinstance(d, dict) or not isinstance(d.get("data"), list):
        return None
    club = comp != "acup"
    equipes = {t["fifa_id"]: t for e in liste for t in (e.get("home_team"), e.get("away_team")) if t}
    out = []
    for g in sorted(d["data"], key=lambda x: (x.get("stageOrdering") or 0, x.get("groupName") or "")):
        lignes = []
        for x in g.get("standings") or []:
            if x.get("rank") is None:
                continue
            t = equipes.get(f"afc-{x.get('teamId')}")
            pays = (x.get("teamCountryCode") or "").upper()
            nom = t["name"] if t else (x.get("name") if club else PAYS_FR.get(pays, x.get("name") or ""))
            gd = int(x.get("scoreDifference") or 0)
            lignes.append({"rank": int(x["rank"]), "team_id": f"afc-{x.get('teamId')}", "team": nom or "",
                           "short_name": x.get("abbreviation") or "", "country": pays, "flag": drapeau(pays), "is_french": pays == "FRA",
                           "played": int(x.get("played") or 0), "won": int(x.get("won") or 0), "drawn": int(x.get("drawn") or 0),
                           "lost": int(x.get("lost") or 0), "gf": int(x.get("goalsFor") or 0), "ga": int(x.get("goalsAgainst") or 0),
                           "gd": f"+{gd}" if gd > 0 else str(gd), "points": int(x.get("points") or 0)})
        if not lignes:
            continue
        lignes.sort(key=lambda r: r["rank"])
        nom = (g.get("groupName") or "").strip()
        out.append({"id": g.get("groupId") or nom, "nom": GROUPES.get(nom, re.sub(r"^Group\b", "Groupe", nom)) or
                    STAGES.get((g.get("stageName") or "").upper(), ("", ""))[1], "phase": "groupes", "lignes": lignes})
    return out


def _test() -> None:
    jp = lambda iso: iso[:10]
    m = {"matchId": "x1", "status": "played", "dateVenue": "2026-08-11", "timeVenueUTC": "16:00:00", "noTime": False,
         "stage": {"name": "LEAGUE STAGE"}, "group": {"name": "West"}, "stadium": {"name": "Mohammed Bin Zayed Stadium (Abu Dhabi)"},
         "homeTeam": {"id": "h", "name": "Al Jazira", "officialName": "Al Jazira Club", "abbreviation": "JAZ", "teamCountryCode": "UAE"},
         "awayTeam": {"id": "a", "name": "Al Ittihad", "abbreviation": "ITH", "teamCountryCode": "KSA"},
         "result": {"homeGoals": 1, "awayGoals": 4, "scoreByPeriods": {"penalty": {"home": None, "away": None}}}}
    e = entree("acle", m, True, jp)
    assert e["phase"] == "groupes" and e["tour"] == "Phase de ligue" and e["groupe"] == "Ouest" and e["score"] == (1, 4) and e["tab"] is None
    assert e["stade"] == "Mohammed Bin Zayed Stadium" and e["home_team"]["flag"] and e["home_team"]["fifa_id"] == "afc-h" and e["debut"] == "2026-08-11T16:00:00Z"
    m2 = dict(m, stage={"name": "FINAL"}, group=None, result={"homeGoals": 1, "awayGoals": 1, "scoreByPeriods": {"penalty": {"home": 4, "away": 3}}})
    assert entree("acle", m2, True, jp)["tab"] == (4, 3) and entree("acle", m2, True, jp)["tour"] == "Finale"
    # Coupe d'Asie : « postponed » à date future = « À venir » ; nom français et drapeau d'un code absent de FLAG_CODES
    m3 = dict(m, status="postponed", dateVenue="2027-01-07", stage={"name": "GROUP STAGE"}, group={"name": "Group A"},
              homeTeam={"id": "k", "name": "Saudi Arabia", "abbreviation": "KSA", "teamCountryCode": "KSA"},
              awayTeam={"id": "o", "name": "Oman", "abbreviation": "OMA", "teamCountryCode": "OMA"}, result={})
    e3 = entree("acup", m3, False, jp, datetime(2026, 12, 12, tzinfo=timezone.utc))
    assert e3["statut"] == "À venir" and not e3["fini"] and e3["groupe"] == "Groupe A" and e3["home_team"]["name"] == "Arabie saoudite"
    assert e3["away_team"]["flag"] == "om" and e3["away_team"]["name"] == "Oman"
    assert entree("acup", m3, False, jp, datetime(2027, 2, 1, tzinfo=timezone.utc))["statut"] == "Reporté"
    # prolongation : score après 90 min 0-0, extraTime 1-0 (cumulé, confirmé par la liste des buts)
    m4 = dict(m, stage={"name": "FINAL"}, result={"homeGoals": 0, "awayGoals": 0, "goals": [{"teamId": "h", "periodId": "3"}],
                                                  "scoreByPeriods": {"extraTime": {"home": 1, "away": 0}, "penalty": {"home": None, "away": None}}})
    e4 = entree("acle", m4, True, jp)
    assert e4["score"] == (1, 0) and e4["prolongation"] and "prolongation" not in e
    m5 = dict(m4, result={"homeGoals": 1, "awayGoals": 1, "goals": [{"teamId": "h", "periodId": "1"}, {"teamId": "a", "periodId": "2"},
                                                                      {"teamId": "h", "periodId": "4"}],
                          "scoreByPeriods": {"extraTime": {"home": 1, "away": 0}, "penalty": {"home": None, "away": None}}})
    assert entree("acle", m5, True, jp)["score"] == (2, 1)   # extraTime NON cumulé : la liste des buts tranche
    print("[OK] afc : tests passés")


if __name__ == "__main__":
    _test()
