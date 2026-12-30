#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Enrichissement rétroactif et en collecte des matchs sans notes joueurs, sans momentum,
sans stats par mi-temps et/ou sans buts attendus (xG).

Sources autorisées (accords écrits) :
  - FotMob SSR (`www.fotmob.com/leagues/<id>/fixtures/x`, `/match/<id>`) + CDN brut Opta
    `data.fotmob.com/webcl/ltc/gsm/<id>_en_gen.json.gz` (JAMAIS `/api/*`).
  - LFP (`ma-api.ligue1.fr`) : Ligue 2 (`4`) et Trophée des champions (`15`), repli stats Opta.
  - 365Scores (`webws.365scores.com`) : xG pour `sud`, `acle`, `cafcl`, `ci` + stats complètes
    pour `cafcc` + repli général.

Contrainte absolue du projet :
  Les notes des joueurs et la courbe de momentum sont TOUJOURS calculées en interne à partir
  des statistiques individuelles brutes (`ratings.rate_matches`) et des actions horodatées brutes
  (`uefa.compute_momentum`). Aucune note externe (`rating_title`, `rating`, `ranking`) ni aucun
  momentum externe (`content.momentum`) n'est jamais copié.
"""

import argparse
import datetime as dt
import gzip
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

import encyclo_joueurs
import espn
import ligues
import netutil
import ratings
import uefa

try:
    from zoneinfo import ZoneInfo
    _PARIS = ZoneInfo("Europe/Paris")
except Exception:  # pragma: no cover
    _PARIS = ligues._PARIS

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

PAUSE_FM_S = 0.35
PAUSE_LFP_S = 0.15
PAUSE_365_S = 0.25
MAX_ERREURS_SUITES = 6
DELAI_REESSAI_JOURS = 4
MIN_ACTIONS_MOMENTUM = 25

SOURCE_FOTMOB = "FotMob (Opta)"
SOURCE_LFP = "LFP (Opta)"
SOURCE_365 = "365Scores"

STATS_LIBELLES: Dict[str, str] = {cle: lib for _, cle, lib, _ in ligues.STATS_EQUIPE}
STATS_LIBELLES.setdefault("passes_attempted", "Passes tentées")
STATS_LIBELLES.setdefault("tackles", "Tacles")
XG_CLES_SET = set(ligues.XG_CLES)

# Compétitions éligibles par famille.
# Nota : `cdf` n'exige pas `momentum` car le ticker GSM n'est souvent pas publié avant les quarts/finales ;
# s'il l'est (>= 25 actions, >= 2 familles), le momentum interne est tout de même calculé.
COMPETITIONS: Dict[str, Dict[str, Dict[str, Any]]] = {
    "championnats": {
        "fl2": {"fm": [110], "lfp": 4, "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "bel": {"fm": [40], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "tur": {"fm": [71], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "aut": {"fm": [38], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "den": {"fm": [46], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "gre": {"fm": [135], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "nor": {"fm": [59], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "por": {"fm": [61], "besoins": {"xg"}},
        "ned": {"fm": [57], "besoins": {"xg"}},
        "bl2": {"fm": [146], "s365": [26], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "sb": {"fm": [86], "s365": [18], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "ll2": {"fm": [140], "s365": [12], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "col": {"fm": [274], "besoins": {"xg"}},
        "ecu": {"fm": [246], "s365": [5062], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "uru": {"fm": [161], "s365": [617], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "crc": {"fm": [121], "s365": [5056], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "hon": {"fm": [337], "s365": [5071], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "gua": {"fm": [336], "s365": [6211], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "rsa": {"fm": [537], "s365": [414], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "ksa": {"fm": [536], "s365": [649], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "jpn": {"fm": [223], "s365": [147], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "mar": {"s365": [557], "besoins": {"notes", "mi_temps", "xg"}},
        "alg": {"s365": [560], "besoins": {"notes", "mi_temps", "xg"}},
        "tun": {"s365": [554], "besoins": {"notes", "mi_temps", "xg"}},
        "nzl": {"s365": [5830], "besoins": {"notes", "mi_temps", "xg"}},
        "uae": {"s365": [549], "besoins": {"xg"}},
        "qat": {"s365": [408], "besoins": {"xg"}},
    },
    "coupes": {
        "tdc": {"fm": [207], "lfp": 15, "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "cdf": {"fm": [134], "besoins": {"notes", "mi_temps", "xg"}},
        "fac": {"fm": [132], "besoins": {"xg"}},
        "dfb": {"fm": [209], "s365": [28], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "cit": {"fm": [141], "s365": [20], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
        "cdr": {"fm": [138], "s365": [13], "besoins": {"notes", "momentum", "mi_temps", "xg"}},
    },
    "soirees": {
        "ucl": {"fm": [42, 10611], "besoins": {"xg"}},
        "uel": {"fm": [73, 10613], "besoins": {"xg"}},
        "uecl": {"fm": [10216, 10615], "besoins": {"xg"}},
    },
    "internationales": {
        "euro": {"fm": [50], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "ldn": {"fm": [9806], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "cdm": {"fm": [10195, 77], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "cdmc": {"fm": [78], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "ci": {"fm": [10703], "s365": [8268], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "can": {"fm": [289], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "copa": {"fm": [44], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "lib": {"fm": [45], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "sud": {"fm": [299], "s365": [389], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "acle": {"fm": [525], "s365": [623], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "acl2": {"fm": [9469], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "cafcl": {"fm": [526], "s365": [624], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
        "cafcc": {"s365": [627], "besoins": {"xg", "notes", "momentum", "mi_temps"}},
    },
}

# Alias bilingues courants pour sélections / clubs entre données FR et sources EN (FotMob, 365Scores)
EQUIPES_ALIAS: Dict[str, Tuple[str, ...]] = {
    "espagne": ("spain",),
    "allemagne": ("germany",),
    "angleterre": ("england",),
    "ecosse": ("scotland",),
    "pays de galles": ("wales",),
    "irlande du nord": ("northern ireland",),
    "irlande": ("ireland", "republic of ireland"),
    "pays bas": ("netherlands", "holland"),
    "belgique": ("belgium",),
    "suisse": ("switzerland",),
    "autriche": ("austria",),
    "italie": ("italy",),
    "pologne": ("poland",),
    "tchequie": ("czechia", "czech republic"),
    "republique tcheque": ("czechia", "czech republic"),
    "slovaquie": ("slovakia",),
    "slovenie": ("slovenia",),
    "croatie": ("croatia",),
    "serbie": ("serbia",),
    "bosnie herzegovine": ("bosnia", "bosnia and herzegovina"),
    "macedoine du nord": ("north macedonia",),
    "grece": ("greece",),
    "turquie": ("turkey", "turkiye"),
    "hongrie": ("hungary",),
    "roumanie": ("romania",),
    "bulgarie": ("bulgaria",),
    "albanie": ("albania",),
    "georgie": ("georgia",),
    "armenie": ("armenia",),
    "azerbaidjan": ("azerbaijan",),
    "norvege": ("norway",),
    "suede": ("sweden",),
    "danemark": ("denmark",),
    "finlande": ("finland",),
    "islande": ("iceland",),
    "lituanie": ("lithuania",),
    "lettonie": ("latvia",),
    "estonie": ("estonia",),
    "bielorussie": ("belarus",),
    "russie": ("russia",),
    "chypre": ("cyprus",),
    "maroc": ("morocco",),
    "algerie": ("algeria",),
    "tunisie": ("tunisia",),
    "egypte": ("egypt",),
    "senegal": ("senegal",),
    "cote d ivoire": ("ivory coast",),
    "afrique du sud": ("south africa",),
    "cameroun": ("cameroon",),
    "nigeria": ("nigeria",),
    "rd congo": ("dr congo",),
    "republique democratique du congo": ("dr congo",),
    "cap vert": ("cape verde",),
    "guinee equatoriale": ("equatorial guinea",),
    "guinee": ("guinea",),
    "guinee bissau": ("guinea-bissau",),
    "comores": ("comoros",),
    "benin": ("benin",),
    "mozambique": ("mozambique",),
    "zambie": ("zambia",),
    "ouganda": ("uganda",),
    "tanzanie": ("tanzania",),
    "mauritanie": ("mauritania",),
    "libye": ("libya",),
    "soudan": ("sudan",),
    "bresil": ("brazil",),
    "argentine": ("argentina",),
    "colombie": ("colombia",),
    "equateur": ("ecuador",),
    "bolivie": ("bolivia",),
    "perou": ("peru",),
    "chili": ("chile",),
    "etats unis": ("usa", "united states"),
    "mexique": ("mexico",),
    "jamaique": ("jamaica",),
    "arabie saoudite": ("saudi arabia",),
    "coree du sud": ("south korea", "korea republic"),
    "japon": ("japan",),
    "emirats arabes unis": ("uae", "united arab emirates"),
    "nouvelle zelande": ("new zealand",),
    "australie": ("australia",),
    "ouzbekistan": ("uzbekistan",),
    "jordanie": ("jordan",),
}
CODES_PAYS_EN: Dict[str, str] = {
    "ESP": "Spain", "GER": "Germany", "ENG": "England", "SCO": "Scotland", "WAL": "Wales",
    "NIR": "Northern Ireland", "IRL": "Ireland", "NED": "Netherlands", "BEL": "Belgium",
    "SUI": "Switzerland", "AUT": "Austria", "ITA": "Italy", "POL": "Poland", "CZE": "Czechia",
    "SVK": "Slovakia", "SVN": "Slovenia", "CRO": "Croatia", "SRB": "Serbia", "GRE": "Greece",
    "TUR": "Turkey", "HUN": "Hungary", "ROU": "Romania", "NOR": "Norway", "SWE": "Sweden",
    "DEN": "Denmark", "FIN": "Finland", "ISL": "Iceland", "MAR": "Morocco", "ALG": "Algeria",
    "TUN": "Tunisia", "EGY": "Egypt", "SEN": "Senegal", "CIV": "Ivory Coast", "RSA": "South Africa",
    "CMR": "Cameroon", "NGA": "Nigeria", "COD": "DR Congo", "BRA": "Brazil", "ARG": "Argentina",
    "COL": "Colombia", "ECU": "Ecuador", "BOL": "Bolivia", "PER": "Peru", "CHI": "Chile",
    "USA": "USA", "MEX": "Mexico", "KSA": "Saudi Arabia", "KOR": "South Korea", "JPN": "Japan",
    "NZL": "New Zealand", "AUS": "Australia",
}

REQUETES = {"fm": 0, "ltc": 0, "lfp": 0, "s365": 0, "erreurs": 0}
_ERREURS_SUITES = {"fm": 0, "lfp": 0, "s365": 0}
_FM_FIXTURES_MEM: Dict[Tuple[int, str], Tuple[List[Dict[str, Any]], List[str]]] = {}
_FM_MATCH_MEM: Dict[str, Optional[Dict[str, Any]]] = {}
_LFP_FIXTURES_MEM: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}
_S365_FIXTURES_MEM: Dict[int, List[Dict[str, Any]]] = {}
_LFP_CONN: Optional[http.client.HTTPSConnection] = None

# Flag / abréviation pour un joueur créé depuis une source externe
def _norm_base(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", netutil.normalize(s or "")).strip()


def _expand_saint(s: str) -> str:
    return re.sub(r"\bst\.?\s+", "saint ", s or "", flags=re.I)


def _noms_equipe(t: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for k in ("name", "official_name", "short", "country_name"):
        v = (t or {}).get(k)
        if v:
            out.append(str(v))
            es = _expand_saint(str(v))
            if es != str(v):
                out.append(es)
            n = _norm_base(str(v))
            if n in EQUIPES_ALIAS:
                out.extend(EQUIPES_ALIAS[n])
    code = str((t or {}).get("country") or "").upper()
    if code in CODES_PAYS_EN:
        out.append(CODES_PAYS_EN[code])
    return [x for x in out if x]


def _paris_date(utc_str: str) -> str:
    if not utc_str:
        return ""
    s = str(utc_str).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(_PARIS).date().isoformat()
    except ValueError:
        return s[:10] if len(s) >= 10 else ""


def _dates_proches(d1: str, d2: str, max_jours: int = 1) -> bool:
    if not d1 or not d2:
        return False
    try:
        return abs((dt.date.fromisoformat(d1[:10]) - dt.date.fromisoformat(d2[:10])).days) <= max_jours
    except ValueError:
        return False


def _parse_score_str(s: str) -> Optional[Tuple[int, int]]:
    m = re.search(r"(\d+)\s*[-–:]\s*(\d+)", str(s or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


# ------------------------------------------------------------------------------
# Clients HTTP (FotMob SSR + CDN ltc, LFP keep-alive, 365Scores)
# ------------------------------------------------------------------------------
def _http_get_bytes(url: str, timeout: int = 20, accept: str = "*/*") -> Tuple[Optional[bytes], int, str]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept": accept, "Accept-Encoding": "gzip"},
    )
    for essai in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip" or url.endswith(".gz"):
                    raw = gzip.decompress(raw)
                return raw, r.status, "ok"
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return None, e.code, "absent"
            if essai == 0:
                time.sleep(0.8)
                continue
            return None, e.code, "erreur"
        except Exception:
            if essai == 0:
                time.sleep(0.8)
                continue
            return None, 0, "erreur"
    return None, 0, "erreur"


def _fm_page_props(url: str) -> Tuple[Optional[Dict[str, Any]], str]:
    assert "/api/" not in url, f"Interdit : appel /api/* FotMob ({url})"
    if _ERREURS_SUITES["fm"] >= MAX_ERREURS_SUITES:
        return None, "erreur"
    time.sleep(PAUSE_FM_S)
    REQUETES["fm"] += 1
    raw, code, st = _http_get_bytes(url, accept="text/html,application/xhtml+xml")
    if st == "absent":
        _ERREURS_SUITES["fm"] = 0
        return None, "absent"
    if st != "ok" or not raw:
        _ERREURS_SUITES["fm"] += 1
        REQUETES["erreurs"] += 1
        return None, "erreur"
    html = raw.decode("utf-8", errors="replace")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        _ERREURS_SUITES["fm"] += 1
        REQUETES["erreurs"] += 1
        return None, "erreur"
    try:
        nd = json.loads(m.group(1))
        pp = (nd.get("props") or {}).get("pageProps")
    except ValueError:
        _ERREURS_SUITES["fm"] += 1
        return None, "erreur"
    _ERREURS_SUITES["fm"] = 0
    return (pp, "ok") if isinstance(pp, dict) else (None, "absent")


def _fm_ltc_events(mid: str) -> List[Dict[str, Any]]:
    time.sleep(0.12)
    REQUETES["ltc"] += 1
    raw, _, st = _http_get_bytes(
        f"https://data.fotmob.com/webcl/ltc/gsm/{mid}_en_gen.json.gz",
        timeout=15,
        accept="application/json,*/*",
    )
    if st != "ok" or not raw:
        return []
    try:
        doc = json.loads(raw.decode("utf-8", errors="replace"))
        return doc.get("Events") or []
    except ValueError:
        return []


def _fm_parse_fixtures(pp: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    seasons = [str(s) for s in (pp.get("allAvailableSeasons") or [])]
    out: List[Dict[str, Any]] = []
    for fm in ((pp.get("fixtures") or {}).get("allMatches") or []):
        st = fm.get("status") or {}
        if not st.get("finished"):
            continue
        sc = _parse_score_str(st.get("scoreStr") or "")
        if sc is None:
            hs = (fm.get("home") or {}).get("score")
            as_ = (fm.get("away") or {}).get("score")
            if hs is not None and as_ is not None:
                sc = (int(hs), int(as_))
        if sc is None:
            continue
        mid = str(fm.get("id") or "")
        if not mid:
            continue
        out.append({
            "id": mid,
            "date": _paris_date(st.get("utcTime") or ""),
            "h": str((fm.get("home") or {}).get("name") or ""),
            "h_short": str((fm.get("home") or {}).get("shortName") or ""),
            "a": str((fm.get("away") or {}).get("name") or ""),
            "a_short": str((fm.get("away") or {}).get("shortName") or ""),
            "hs": sc[0],
            "as": sc[1],
        })
    return out, seasons


def _fm_saisons_candidates(dates: Set[str], avail: List[str]) -> List[str]:
    annees = {int(d[:4]) for d in dates if len(d) >= 4 and d[:4].isdigit()}
    if not annees or not avail:
        return avail[:1]
    choisies = []
    for s in avail:
        nums = [int(x) for x in re.findall(r"\d{4}", s)]
        if any(a in nums or (len(nums) == 2 and nums[0] <= a <= nums[1]) for a in annees):
            choisies.append(s)
    return choisies or avail[:2]


def _liste_fraiche(entree: Optional[Dict[str, Any]], dates: Set[str], auj: str) -> bool:
    """Liste de matchs gardée en cache encore utilisable : lue aujourd'hui, et aucun match cherché n'est d'aujourd'hui (il a pu finir
    après la lecture : le 29/12/2026, la liste lue à 15 h a privé d'xG les matchs du soir)."""
    return bool(entree and entree.get("lu") == auj and entree.get("items")) and not any(str(d)[:10] >= auj for d in dates)


def _fm_fixtures(league_ids: List[int], dates: Set[str], cache: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    tous: List[Dict[str, Any]] = []
    vus: Set[str] = set()
    auj = dt.datetime.now(dt.timezone.utc).date().isoformat()
    cfix = (cache or {}).setdefault("fixtures", {}) if cache is not None else {}
    for lid in league_ids:
        cle_def = f"fm:{lid}:default"
        if (lid, "") not in _FM_FIXTURES_MEM:
            if _liste_fraiche(cfix.get(cle_def), dates, auj):
                _FM_FIXTURES_MEM[(lid, "")] = (cfix[cle_def]["items"], cfix[cle_def].get("seasons") or [])
            else:
                pp, st = _fm_page_props(f"https://www.fotmob.com/leagues/{lid}/fixtures/x")
                if st == "ok" and pp:
                    items, seasons = _fm_parse_fixtures(pp)
                    _FM_FIXTURES_MEM[(lid, "")] = (items, seasons)
                    cfix[cle_def] = {"lu": auj, "items": items, "seasons": seasons}
                else:
                    _FM_FIXTURES_MEM[(lid, "")] = ([], [])
        items_def, seasons = _FM_FIXTURES_MEM[(lid, "")]
        for it in items_def:
            if it["id"] not in vus:
                vus.add(it["id"])
                tous.append(it)
        def_dates = {it["date"] for it in items_def if it.get("date")}
        min_def = min(def_dates) if def_dates else ""
        # Charger les saisons précédentes uniquement si nos dates précèdent la saison par défaut
        if dates and (not min_def or min(dates) < min_def):
            for s_name in _fm_saisons_candidates(dates, seasons):
                if seasons and s_name == seasons[0]:
                    continue
                cle_s = f"fm:{lid}:{s_name}"
                if (lid, s_name) not in _FM_FIXTURES_MEM:
                    if cle_s in cfix and cfix[cle_s].get("items"):
                        _FM_FIXTURES_MEM[(lid, s_name)] = (cfix[cle_s]["items"], seasons)
                    else:
                        q = urllib.parse.quote(s_name, safe="")
                        pp, st = _fm_page_props(f"https://www.fotmob.com/leagues/{lid}/fixtures/x?season={q}")
                        if st == "ok" and pp:
                            its, _ = _fm_parse_fixtures(pp)
                            _FM_FIXTURES_MEM[(lid, s_name)] = (its, seasons)
                            cfix[cle_s] = {"lu": auj, "items": its, "seasons": seasons}
                        else:
                            _FM_FIXTURES_MEM[(lid, s_name)] = ([], seasons)
                for it in _FM_FIXTURES_MEM[(lid, s_name)][0]:
                    if it["id"] not in vus:
                        vus.add(it["id"])
                        tous.append(it)
    return tous


def _fm_match_detail(mid: str) -> Optional[Dict[str, Any]]:
    if mid in _FM_MATCH_MEM:
        return _FM_MATCH_MEM[mid]
    pp, st = _fm_page_props(f"https://www.fotmob.com/match/{mid}")
    if st != "ok" or not pp:
        _FM_MATCH_MEM[mid] = None
        return None
    ltc = _fm_ltc_events(mid)
    res = {"pageProps": pp, "ltc": ltc}
    _FM_MATCH_MEM[mid] = res
    return res


def _lfp_get(path: str) -> Optional[Dict[str, Any]]:
    global _LFP_CONN
    if _ERREURS_SUITES["lfp"] >= MAX_ERREURS_SUITES:
        return None
    time.sleep(PAUSE_LFP_S)
    REQUETES["lfp"] += 1
    for essai in range(2):
        try:
            if _LFP_CONN is None:
                _LFP_CONN = http.client.HTTPSConnection("ma-api.ligue1.fr", timeout=12)
            _LFP_CONN.request(
                "GET",
                path,
                headers={"User-Agent": UA, "Accept": "application/json", "Connection": "keep-alive"},
            )
            resp = _LFP_CONN.getresponse()
            raw = resp.read()
            if resp.status == 200:
                _ERREURS_SUITES["lfp"] = 0
                return json.loads(raw.decode("utf-8"))
            if resp.status in (403, 404):
                _ERREURS_SUITES["lfp"] = 0
                return None
        except Exception:
            try:
                if _LFP_CONN is not None:
                    _LFP_CONN.close()
            except Exception:
                pass
            _LFP_CONN = None
            if essai == 0:
                time.sleep(0.4)
                continue
    _ERREURS_SUITES["lfp"] += 1
    REQUETES["erreurs"] += 1
    return None


def _lfp_fixtures(cid: int, annee: int, cache: Optional[Dict[str, Any]] = None, dates: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    if (cid, annee) in _LFP_FIXTURES_MEM:
        return _LFP_FIXTURES_MEM[(cid, annee)]
    auj = dt.datetime.now(dt.timezone.utc).date().isoformat()
    cfix = (cache or {}).setdefault("fixtures", {}) if cache is not None else {}
    cle = f"lfp:{cid}:{annee}"
    if _liste_fraiche(cfix.get(cle), dates or set(), auj):
        _LFP_FIXTURES_MEM[(cid, annee)] = cfix[cle]["items"]
        return _LFP_FIXTURES_MEM[(cid, annee)]
    out: List[Dict[str, Any]] = []
    max_gw = 2 if cid == 15 else 38
    vides = 0
    for gw in range(1, max_gw + 1):
        d = _lfp_get(f"/championship-matches/championship/{cid}/game-week/{gw}?season={annee}")
        ms = (d or {}).get("matches") or []
        if not ms:
            vides += 1
            if vides >= 2:
                break
            continue
        vides = 0
        for m in ms:
            h = m.get("home") or {}
            a = m.get("away") or {}
            if h.get("score") is None or a.get("score") is None:
                continue
            hi = h.get("clubIdentity") or {}
            ai = a.get("clubIdentity") or {}
            mid = str(m.get("matchId") or m.get("id") or "")
            if not mid:
                continue
            out.append({
                "id": mid,
                "date": _paris_date(str(m.get("date") or "")),
                "h": str(hi.get("name") or hi.get("shortName") or ""),
                "h_short": str(hi.get("shortName") or ""),
                "a": str(ai.get("name") or ai.get("shortName") or ""),
                "a_short": str(ai.get("shortName") or ""),
                "hs": int(h["score"]),
                "as": int(a["score"]),
            })
    _LFP_FIXTURES_MEM[(cid, annee)] = out
    if out:
        cfix[cle] = {"lu": auj, "items": out}
    return out


def _s365_get(url: str) -> Optional[Dict[str, Any]]:
    if _ERREURS_SUITES["s365"] >= MAX_ERREURS_SUITES:
        return None
    time.sleep(PAUSE_365_S)
    REQUETES["s365"] += 1
    raw, _, st = _http_get_bytes(url, timeout=18, accept="application/json")
    if st != "ok" or not raw:
        if st == "erreur":
            _ERREURS_SUITES["s365"] += 1
            REQUETES["erreurs"] += 1
        return None
    try:
        doc = json.loads(raw.decode("utf-8", errors="replace"))
        _ERREURS_SUITES["s365"] = 0
        return doc
    except ValueError:
        _ERREURS_SUITES["s365"] += 1
        return None


def _s365_fixtures(cid: int, min_date: str = "2020-01-01", cache: Optional[Dict[str, Any]] = None, dates: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    if cid in _S365_FIXTURES_MEM:
        return _S365_FIXTURES_MEM[cid]
    auj = dt.datetime.now(dt.timezone.utc).date().isoformat()
    cfix = (cache or {}).setdefault("fixtures", {}) if cache is not None else {}
    cle = f"s365:{cid}"
    if _liste_fraiche(cfix.get(cle), dates or set(), auj):
        _S365_FIXTURES_MEM[cid] = cfix[cle]["items"]
        return _S365_FIXTURES_MEM[cid]
    url = f"https://webws.365scores.com/web/games/results/?appTypeId=5&langId=1&competitions={cid}"
    out: List[Dict[str, Any]] = []
    vus: Set[str] = set()
    for _ in range(12):
        doc = _s365_get(url)
        if not doc:
            break
        games = doc.get("games") or []
        if not games:
            break
        trop_vieux = False
        for g in games:
            hc = g.get("homeCompetitor") or {}
            ac = g.get("awayCompetitor") or {}
            hs = hc.get("score")
            as_ = ac.get("score")
            if hs is None or as_ is None or hs < 0 or as_ < 0:
                continue
            d_par = _paris_date(str(g.get("startTime") or ""))
            if d_par and d_par < min_date:
                trop_vieux = True
            gid = str(g.get("id") or "")
            if not gid or gid in vus:
                continue
            vus.add(gid)
            out.append({
                "id": gid,
                "date": d_par,
                "h": str(hc.get("name") or ""),
                "h_short": str(hc.get("symbolicName") or ""),
                "a": str(ac.get("name") or ""),
                "a_short": str(ac.get("symbolicName") or ""),
                "hs": int(round(float(hs))),
                "as": int(round(float(as_))),
            })
        nxt = ((doc.get("paging") or {}).get("previousPage") or "").strip()
        if not nxt or trop_vieux:
            break
        url = urllib.parse.urljoin("https://webws.365scores.com", nxt)
    _S365_FIXTURES_MEM[cid] = out
    if out:
        cfix[cle] = {"lu": auj, "items": out}
    return out


# ------------------------------------------------------------------------------
# Rapprochement strict (match & joueurs)
# ------------------------------------------------------------------------------
def _trouver_match(match: Dict[str, Any], catalogue: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    ht = match.get("home_team") or {}
    at = match.get("away_team") or {}
    hs, as_ = ht.get("score"), at.get("score")
    if hs is None or as_ is None:
        return None
    hs, as_ = int(hs), int(as_)
    dm = str(match.get("date") or "")
    hn = _noms_equipe(ht)
    an = _noms_equipe(at)
    cands = []
    for item in catalogue:
        if item.get("hs") != hs or item.get("as") != as_:
            continue
        if not _dates_proches(dm, item.get("date", ""), 1):
            continue
        ih = [x for x in (item.get("h"), item.get("h_short"), _expand_saint(item.get("h", ""))) if x]
        ia = [x for x in (item.get("a"), item.get("a_short"), _expand_saint(item.get("a", ""))) if x]
        if espn._noms_concordent(hn, ih) and espn._noms_concordent(an, ia):
            cands.append(item)
    return cands[0] if len(cands) == 1 else None


def _bib_norm(v: Any) -> str:
    s = str(v or "").strip()
    if s.isdigit():
        return str(int(s))
    return s


def _initiale_nom_concorde(a: str, b: str) -> bool:
    ma = encyclo_joueurs.mots(a)
    mb = encyclo_joueurs.mots(b)
    if not ma or not mb:
        return False
    return ma[-1] == mb[-1] and len(ma) >= 1 and len(mb) >= 1 and ma[0][:1] == mb[0][:1]


def _associer_joueurs(
    players: Dict[str, Dict[str, Any]],
    exts: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Associe chaque entrée externe (name, number, side) à un pid existant de `players`.
    Passe 1 : même camp + même numéro + concordance nom (ou initiale + nom).
    Passe 2 : même camp + `nom_concorde` unique parmi les restants."""
    par_camp: Dict[str, List[str]] = {"home": [], "away": []}
    for pid, p in players.items():
        if p.get("team") in par_camp:
            par_camp[p["team"]].append(pid)

    mapping: Dict[str, Dict[str, Any]] = {}
    pris_ext: Set[int] = set()
    pris_pid: Set[str] = set()

    # Passe 1 : numéro + nom
    for idx, ex in enumerate(exts):
        side = ex.get("side")
        num = _bib_norm(ex.get("number"))
        nom = ex.get("name") or ""
        if side not in par_camp or not num or not nom:
            continue
        cands = [
            pid for pid in par_camp[side]
            if pid not in pris_pid and _bib_norm(players[pid].get("number")) == num
            and (encyclo_joueurs.nom_concorde(players[pid].get("name", ""), nom)
                 or _initiale_nom_concorde(players[pid].get("name", ""), nom))
        ]
        if len(cands) == 1:
            pid = cands[0]
            mapping[pid] = ex
            pris_pid.add(pid)
            pris_ext.add(idx)

    # Passe 2 : nom unique par camp
    for idx, ex in enumerate(exts):
        if idx in pris_ext:
            continue
        side = ex.get("side")
        nom = ex.get("name") or ""
        if side not in par_camp or not nom:
            continue
        cands = [
            pid for pid in par_camp[side]
            if pid not in pris_pid and encyclo_joueurs.nom_concorde(players[pid].get("name", ""), nom)
        ]
        if len(cands) == 1:
            pid = cands[0]
            mapping[pid] = ex
            pris_pid.add(pid)
            pris_ext.add(idx)

    return mapping


# ------------------------------------------------------------------------------
# xG & stats d'équipes (règle : xG UNIQUEMENT dans stats["all"], jamais 1st/2nd)
# ------------------------------------------------------------------------------
def _to_float(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    m = re.match(r"^(-?\d+(?:[.,]\d+)?)", s.replace("'", ""))
    if not m:
        return None
    return float(m.group(1).replace(",", "."))


def _to_fraction_pct(v: Any) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Extrait (valeur, total, pct) depuis `'267 (74%)'`, `'11/20 (55%)'`, `[val, total]`, etc."""
    if v is None:
        return None, None, None
    s = str(v).strip()
    m = re.match(r"^(-?\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)(?:\s*\((\d+(?:\.\d+)?)%?\))?", s)
    if m:
        val, tot = float(m.group(1)), float(m.group(2))
        pct = float(m.group(3)) if m.group(3) else (round(100 * val / tot) if tot > 0 else 0.0)
        return val, tot, pct
    m2 = re.match(r"^(-?\d+(?:\.\d+)?)\s*\((\d+(?:\.\d+)?)%\)", s)
    if m2:
        return float(m2.group(1)), None, float(m2.group(2))
    num = _to_float(s)
    return num, None, None


def _fmt_stat_num(v: float, is_xg: bool) -> Any:
    r = round(v, 3 if is_xg else 1)
    if not is_xg and abs(r - int(r)) < 1e-9:
        return int(r)
    return r


def _stat_row(key: str, hv: float, av: float) -> Dict[str, Any]:
    is_xg = key in XG_CLES_SET
    return {
        "key": key,
        "label": STATS_LIBELLES.get(key, key),
        "home": _fmt_stat_num(hv, is_xg),
        "away": _fmt_stat_num(av, is_xg),
    }


def _a_vrai_xg(match: Dict[str, Any]) -> bool:
    for s in (match.get("stats") or {}).get("all") or []:
        if s.get("key") == "xg":
            hv = float(s.get("home") or 0)
            av = float(s.get("away") or 0)
            return (hv + av) > 0.0
    return False


def _injecter_xg(match: Dict[str, Any], rows_xg: List[Dict[str, Any]], source: str, note: str = "") -> bool:
    xg_row = next((r for r in rows_xg if r.get("key") == "xg"), None)
    if not xg_row or (float(xg_row["home"] or 0) + float(xg_row["away"] or 0)) <= 0.0:
        return False
    stats = match.setdefault("stats", {"all": [], "1st": [], "2nd": []})
    # Supprimer d'abord tout faux xG (0.0 / 0.0) ou ancienne valeur avant d'insérer
    stats["all"] = [s for s in stats.get("all", []) if s.get("key") not in XG_CLES_SET]
    stats["all"].extend(rows_xg)
    # Filet de sécurité : jamais de clé xG dans 1st / 2nd
    for p in ("1st", "2nd"):
        if stats.get(p):
            stats[p] = [s for s in stats[p] if s.get("key") not in XG_CLES_SET]
    match["xg_source"] = source
    if note:
        match["xg_note"] = note
    else:
        match.pop("xg_note", None)
    match.pop("xg_statut", None)
    return True


def _fusionner_stats_equipe(
    match: Dict[str, Any],
    nouvelles: Dict[str, List[Dict[str, Any]]],
    xg_source: str,
) -> bool:
    """Complète `stats["all"]` (sans écraser les stats non-xG existantes), remplace un faux xG 0.0/0.0,
    et remplit `1st` / `2nd` s'ils sont vides (JAMAIS avec `xg*`)."""
    stats = match.setdefault("stats", {"all": [], "1st": [], "2nd": []})
    modifie = False
    all_rows = nouvelles.get("all") or []
    xg_rows = [r for r in all_rows if r.get("key") in XG_CLES_SET]
    non_xg_rows = [r for r in all_rows if r.get("key") not in XG_CLES_SET]

    if not stats.get("all") and non_xg_rows:
        stats["all"] = list(non_xg_rows)
        modifie = True
    elif non_xg_rows:
        connues = {s.get("key") for s in stats.get("all") or []}
        for r in non_xg_rows:
            if r.get("key") not in connues:
                stats["all"].append(r)
                connues.add(r.get("key"))
                modifie = True

    if xg_rows and not _a_vrai_xg(match):
        if _injecter_xg(match, xg_rows, xg_source):
            modifie = True

    for per in ("1st", "2nd"):
        propres = [r for r in (nouvelles.get(per) or []) if r.get("key") not in XG_CLES_SET]
        if not stats.get(per) and propres:
            stats[per] = propres
            modifie = True
    return modifie


# ------------------------------------------------------------------------------
# Extraction FotMob
# ------------------------------------------------------------------------------
_FM_TEAM_MAP: Dict[str, str] = {
    "BallPossesion": "ball_possession",
    "total_shots": "attempts",
    "ShotsOnTarget": "attempts_on_target",
    "ShotsOffTarget": "attempts_off_target",
    "blocked_shots": "attempts_blocked",
    "shots_inside_box": "shot_in_penalty_area",
    "shots_woodwork": "woodwork",
    "big_chance": "big_chances",
    "expected_goals": "xg",
    "expected_goals_on_target": "xgot",
    "expected_goals_non_penalty": "xg_sans_penalty",
    "passes": "passes_attempted",
    "touches_opp_box": "touches_opp_box",
    "corners": "corners",
    "offsides": "offsides",
    "fouls": "fouls_committed",
    "yellow_cards": "yellow_cards",
    "red_cards": "red_cards",
    "interceptions": "interceptions",
    "clearances": "clearances",
    "tackles": "tackles",
    "duel_won": "duels_won",
    "aerials_won": "aerials_won",
    "keeper_saves": "saves",
}


def _fm_extraire_stats_equipe(content: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    periods = ((content.get("stats") or {}).get("Periods") or {})
    out: Dict[str, List[Dict[str, Any]]] = {"all": [], "1st": [], "2nd": []}
    for fm_per, cle_per in (("All", "all"), ("FirstHalf", "1st"), ("SecondHalf", "2nd")):
        groups = (periods.get(fm_per) or {}).get("stats") or []
        vus: Set[str] = set()
        xg_vals: Dict[str, Tuple[float, float]] = {}
        rows: List[Dict[str, Any]] = []
        for g in groups:
            for s in g.get("stats") or []:
                if s.get("type") == "title":
                    continue
                fk = str(s.get("key") or "")
                vals = s.get("stats")
                if not isinstance(vals, list) or len(vals) != 2 or vals[0] is None or vals[1] is None:
                    continue
                if fk in ("accurate_passes", "long_balls_accurate", "tackles_succeeded"):
                    hv, _, hpct = _to_fraction_pct(vals[0])
                    av, _, apct = _to_fraction_pct(vals[1])
                    if fk == "accurate_passes" and hv is not None and av is not None:
                        if "passes_completed" not in vus:
                            rows.append(_stat_row("passes_completed", hv, av))
                            vus.add("passes_completed")
                        if hpct is not None and apct is not None and "passes_accuracy" not in vus:
                            rows.append(_stat_row("passes_accuracy", hpct, apct))
                            vus.add("passes_accuracy")
                    elif fk == "long_balls_accurate" and hv is not None and av is not None:
                        if "long_balls" not in vus:
                            rows.append(_stat_row("long_balls", hv, av))
                            vus.add("long_balls")
                    elif fk == "tackles_succeeded" and hv is not None and av is not None:
                        if "tackles_won" not in vus:
                            rows.append(_stat_row("tackles_won", hv, av))
                            vus.add("tackles_won")
                    continue
                cle = _FM_TEAM_MAP.get(fk)
                if not cle or cle in vus:
                    continue
                if cle in XG_CLES_SET and cle_per != "all":
                    continue
                hv, av = _to_float(vals[0]), _to_float(vals[1])
                if hv is None or av is None:
                    continue
                if cle == "red_cards" and hv == 0 and av == 0:
                    continue
                if cle == "xg_sans_penalty":
                    xg_vals["np"] = (hv, av)
                    continue
                if cle == "xg":
                    xg_vals["xg"] = (hv, av)
                rows.append(_stat_row(cle, hv, av))
                vus.add(cle)
        if cle_per == "all" and "np" in xg_vals:
            hv, av = xg_vals["np"]
            xg_tot = xg_vals.get("xg")
            if not xg_tot or abs(hv - xg_tot[0]) > 1e-6 or abs(av - xg_tot[1]) > 1e-6:
                rows.append(_stat_row("xg_sans_penalty", hv, av))
        out[cle_per] = rows
    return out


def _fm_parse_player_stats(pv: Dict[str, Any]) -> Dict[str, Any]:
    """Convertit `playerStats[pid]` FotMob vers les clés UEFA attendues par `ratings.py` et `index.html`.
    `rating_title` (note FotMob) est systématiquement ignoré."""
    brut: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    for g in pv.get("stats") or []:
        for label, sv in (g.get("stats") or {}).items():
            if not isinstance(sv, dict):
                continue
            k = str(sv.get("key") or label or "")
            if k == "rating_title":
                continue   # RÈGLE : jamais de copie de note externe
            st = sv.get("stat") or {}
            if not isinstance(st, dict):
                continue
            val = _to_float(st.get("value"))
            tot = _to_float(st.get("total"))
            if val is not None:
                brut[k] = (val, tot)

    def val(k: str) -> Optional[float]:
        return brut[k][0] if k in brut else None

    def tot(k: str) -> Optional[float]:
        return brut[k][1] if k in brut else None

    s: Dict[str, Any] = {}
    mp = val("minutes_played")
    if mp is not None:
        s["minutes_played_official"] = int(round(mp))

    entiers = (
        ("goals", "goals"),
        ("assists", "assists"),
        ("total_shots", "attempts"),
        ("ShotsOnTarget", "attempts_on_target"),
        ("ShotsOffTarget", "attempts_off_target"),
        ("blocked_shots", "attempts_blocked"),
        ("chances_created", "key_passes"),
        ("big_chance_created_team_title", "big_chances_created"),
        ("recoveries", "recovered_ball"),
        ("clearances", "clearance_completed"),
        ("shot_blocks", "saves_and_blocks"),
        ("interceptions", "interceptions"),
        ("passes_into_final_third", "passes_completed_forward"),
        ("touches_opp_box", "touches_opp_box"),
        ("was_fouled", "fouls_suffered"),
        ("fouls", "fouls_committed"),
        ("dispossessed", "lost_balls"),
        ("Offsides", "offsides"),
        ("touches", "touches"),
        ("saves", "saves"),
        ("goals_conceded", "goals_conceded"),
    )
    for fk, uk in entiers:
        v = val(fk)
        if v is not None:
            s[uk] = int(round(v))

    if "touches_opp_box" in s:
        s["delivery_into_penalty_area"] = s["touches_opp_box"]

    # Passes & longs ballons -> passes_short_completed
    pc, pa = val("accurate_passes"), tot("accurate_passes")
    if pc is not None:
        s["passes_completed"] = int(round(pc))
        if pa is not None:
            s["passes_attempted"] = int(round(pa))
            s["passes_accuracy"] = int(round(100 * pc / pa)) if pa > 0 else 0
        lb_c = val("long_balls_accurate") or 0.0
        s["passes_short_completed"] = max(0, int(round(pc - lb_c)))

    # Dribbles & centres
    dc, da = val("dribbles_succeeded"), tot("dribbles_succeeded")
    if dc is not None:
        s["dribbling_successful"] = int(round(dc))
        if da is not None:
            s["dribbling_attempted"] = int(round(da))

    cc, ca = val("accurate_crosses"), tot("accurate_crosses")
    if cc is not None:
        s["cross_completed"] = int(round(cc))
        if ca is not None:
            s["cross_attempted"] = int(round(ca))

    # Duels (gagnés + disputés)
    dw = val("duel_won")
    dl = val("duel_lost")
    if dw is not None:
        s["tackles_won"] = int(round(dw))
        if dl is not None:
            s["tackles"] = int(round(dw + dl))
    else:
        gw, gt = val("ground_duels_won"), tot("ground_duels_won")
        aw, at = val("aerials_won"), tot("aerials_won")
        if gw is not None or aw is not None:
            s["tackles_won"] = int(round((gw or 0) + (aw or 0)))
            if gt is not None or at is not None:
                s["tackles"] = int(round((gt or 0) + (at or 0)))
        elif val("matchstats.headers.tackles") is not None:
            s["tackles_won"] = int(round(val("matchstats.headers.tackles") or 0))
            s["tackles"] = s["tackles_won"] + int(round(val("dribbled_past") or 0))

    # xG / xA individuels (décimaux)
    for fk, uk in (
        ("expected_goals", "xg"),
        ("expected_assists", "xa"),
        ("expected_goals_on_target_variant", "xgot"),
        ("expected_goals_on_target_faced", "xgot_faced"),
        ("goals_prevented", "goals_prevented"),
    ):
        v = val(fk)
        if v is not None:
            s[uk] = round(v, 3)
    return s


def _actions_momentum_fm(
    match: Dict[str, Any],
    content: Dict[str, Any],
    ltc_events: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Construit la liste d'actions brutes pour `uefa.compute_momentum` depuis `shotmap` + `ltc`.
    Règle critique : `ltc` `corner` a `HometeamEvent` inversé (équipe qui CONCÈDE le corner) ;
    on résout donc d'abord l'équipe citée dans `Corner, <Équipe>. Conceded by ...`, sinon on inverse."""
    ht_id = ((content.get("lineup") or {}).get("homeTeam") or {}).get("id")
    at_id = ((content.get("lineup") or {}).get("awayTeam") or {}).get("id")
    hn = _noms_equipe(match.get("home_team") or {})
    an = _noms_equipe(match.get("away_team") or {})
    actions: List[Dict[str, Any]] = []

    def phase_et_min(m_base: int, m_add: Optional[int]) -> Tuple[str, str]:
        if m_add is not None and m_add > 0:
            lbl = f"{m_base}'+{m_add}"
        else:
            lbl = f"{m_base}'"
        if m_base <= 45:
            ph = "FIRST_HALF"
        elif m_base <= 90:
            ph = "SECOND_HALF"
        elif m_base <= 105:
            ph = "FIRST_EXTRA_TIME"
        else:
            ph = "SECOND_EXTRA_TIME"
        return lbl, ph

    def team_from_ltc_corner(ev: Dict[str, Any]) -> str:
        desc = str(ev.get("Description") or "")
        m_c = re.search(r"Corner,\s*([^.]+)\.", desc)
        if m_c:
            nom = m_c.group(1).strip()
            ch = espn._noms_concordent(hn, [nom])
            ca = espn._noms_concordent(an, [nom])
            if ch and not ca:
                return "home"
            if ca and not ch:
                return "away"
        # Repli strict : dans `ltc`, `HometeamEvent=True` signifie domicile concède le corner
        return "away" if ev.get("HometeamEvent") else "home"

    # 1. Tirs : depuis `shotmap.shots` en priorité, sinon depuis `ltc`
    shots = (content.get("shotmap") or {}).get("shots") or []
    a_tirs_shotmap = False
    for sh in shots:
        if sh.get("period") == "PenaltyShootout":
            continue
        tid = sh.get("teamId")
        side = "home" if ht_id and tid == ht_id else "away" if at_id and tid == at_id else ""
        if not side:
            continue
        a_tirs_shotmap = True
        mb = int(sh.get("min") or 0)
        ma = sh.get("minAdded")
        lbl, ph = phase_et_min(mb, int(ma) if ma else None)
        per_str = str(sh.get("period") or "")
        if per_str == "FirstHalf":
            ph = "FIRST_HALF"
        elif per_str == "SecondHalf":
            ph = "SECOND_HALF"
        ev_t = str(sh.get("eventType") or "")
        if ev_t == "Goal":
            t = "GOAL"
        elif ev_t == "AttemptSaved":
            t = "SHOT_ON_GOAL"
            actions.append({"minute": lbl, "phase": ph, "type": "SAVE", "team": "away" if side == "home" else "home"})
        elif sh.get("isBlocked"):
            t = "SHOT_BLOCKED"
        else:
            t = "SHOT_WIDE"
        actions.append({"minute": lbl, "phase": ph, "type": t, "team": side})

    # 2. Actions de pression du ticker `ltc`
    for ev in ltc_events:
        code = str(ev.get("IncidentCode") or "")
        el = int(ev.get("Elapsed") or 0)
        if el <= 0:
            continue
        ep = int(ev.get("ElapsedPlus") or 0)
        lbl, ph = phase_et_min(el, ep if ep > 0 else None)
        side = "home" if ev.get("HometeamEvent") else "away"

        if code == "corner":
            actions.append({"minute": lbl, "phase": ph, "type": "CORNER", "team": team_from_ltc_corner(ev)})
        elif code == "offside":
            actions.append({"minute": lbl, "phase": ph, "type": "OFFSIDE", "team": side})
        elif code == "free kick won":
            actions.append({"minute": lbl, "phase": ph, "type": "FREE_KICK", "team": side})
        elif code == "penalty won":
            actions.append({"minute": lbl, "phase": ph, "type": "DANGEROUS_ATTACK", "team": side})
        elif not a_tirs_shotmap:
            if code in ("G", "GOAL"):
                actions.append({"minute": lbl, "phase": ph, "type": "GOAL", "team": side})
            elif code == "attempt saved":
                actions.append({"minute": lbl, "phase": ph, "type": "SHOT_ON_GOAL", "team": side})
                actions.append({"minute": lbl, "phase": ph, "type": "SAVE", "team": "away" if side == "home" else "home"})
            elif code == "attempt blocked":
                actions.append({"minute": lbl, "phase": ph, "type": "SHOT_BLOCKED", "team": side})
            elif code in ("miss", "post", "PM"):
                actions.append({"minute": lbl, "phase": ph, "type": "SHOT_WIDE", "team": side})
    return actions


def _familles_actions(actions: List[Dict[str, Any]]) -> Set[str]:
    fams: Set[str] = set()
    for a in actions:
        t = a.get("type") or ""
        if t in ("GOAL", "SHOT_ON_GOAL", "SHOT_WIDE", "SHOT_BLOCKED"):
            fams.add("TIR")
        elif t in ("CORNER", "OFFSIDE", "FREE_KICK", "DANGEROUS_ATTACK"):
            fams.add(t)
    return fams


def _momentum_valide(actions: List[Dict[str, Any]]) -> bool:
    return len(actions) >= MIN_ACTIONS_MOMENTUM and len(_familles_actions(actions)) >= 2


# ------------------------------------------------------------------------------
# Construction d'un match sans `players` (ex. `cdf` 32es+, `cafcl`, `cafcc`)
# ------------------------------------------------------------------------------
def _pos_depuis_id(pos_id: Any, is_gk: bool, usuel: Any = None) -> str:
    """Poste FotMob. `usuel` = `usualPlayingPositionId` (0 gardien, 1 défenseur, 2 milieu, 3 attaquant), prioritaire ;
    `pos_id` = `positionId`, la place dans la formation (11 gardien, 3x défense, 8x et plus attaque)."""
    if is_gk:
        return "GOALKEEPER"
    if isinstance(usuel, int) and not isinstance(usuel, bool) and 0 <= usuel <= 3:
        return ("GOALKEEPER", "DEFENDER", "MIDFIELDER", "FORWARD")[usuel]
    try:
        v = int(pos_id or 0)
    except (ValueError, TypeError):
        return "MIDFIELDER"
    if v == 11:
        return "GOALKEEPER"
    if 30 <= v <= 39:
        return "DEFENDER"
    if 80 <= v <= 119:
        return "FORWARD"
    return "MIDFIELDER"


def _poste_opta(pos: str) -> str:
    return {"GOALKEEPER": "G", "DEFENDER": "D", "MIDFIELDER": "M", "FORWARD": "F"}.get(pos, "M")


def _placer_formation(n: int, formation: str, side: str) -> Optional[List[Tuple[float, float]]]:
    """Positions des titulaires FotMob, listés dans l'ordre de la formation (gardien, puis chaque ligne de droite à gauche) :
    même échelle que `ligues.placer`. None si la formation publiée ne correspond pas aux titulaires."""
    try:
        lignes = [int(v) for v in str(formation or "").split("-")]
    except ValueError:
        return None
    if len(lignes) < 2 or min(lignes) < 1 or sum(lignes) != n - 1:
        return None
    pos = [(50.0, 6.2)]
    for r, k in enumerate(lignes):
        y = 15.0 + 30.0 * r / (len(lignes) - 1)
        pos += [(15 + 70 * i / (k - 1) if k > 1 else 50.0, y) for i in range(k)]
    return [(round(x if side == "home" else 100 - x, 1), round(y if side == "home" else 100 - y, 1)) for x, y in pos]


def _nom_court(nom: str) -> str:
    parts = (nom or "").strip().split()
    return parts[-1] if parts else ""


def _phase_de(min_base: int) -> str:
    if min_base <= 45:
        return "FIRST_HALF"
    if min_base <= 90:
        return "SECOND_HALF"
    if min_base <= 105:
        return "FIRST_EXTRA_TIME"
    return "SECOND_EXTRA_TIME"


def _minute_label(mb: int, add: Optional[int]) -> str:
    return f"{mb}'+{add}" if add and add > 0 else f"{mb}'"


def _construire_compos_fotmob(match: Dict[str, Any], content: Dict[str, Any]) -> bool:
    """Remplit `lineups`, `players`, `events`, `goals` sur un match vide depuis FotMob (`content`)."""
    lu_fm = content.get("lineup") or {}
    ps_fm = content.get("playerStats") or {}
    if not ps_fm and not (lu_fm.get("homeTeam") or {}).get("starters"):
        return False

    events_raw = ((content.get("matchFacts") or {}).get("events") or {}).get("events") or []
    cartons: Dict[str, Tuple[int, int]] = {}
    subs_in: Dict[str, str] = {}
    subs_in_min: Dict[str, int] = {}
    subs_out: Dict[str, str] = {}
    subs_out_min: Dict[str, int] = {}
    goals_list: List[Dict[str, Any]] = []
    evs_list: List[Dict[str, Any]] = []
    sh_sc = sa_sc = 0

    for ev in events_raw:
        et = str(ev.get("type") or "")
        mb = int(ev.get("time") or 0)
        ma = ev.get("overloadTime")
        lbl = _minute_label(mb, int(ma) if ma else None)
        side = "home" if ev.get("isHome") else "away"
        if et == "Goal":
            if side == "home":
                sh_sc += 1
            else:
                sa_sc += 1
            pl = ev.get("player") or {}
            pid = f"fm-{pl.get('id')}" if pl.get("id") else ""
            sc_name = str(pl.get("name") or ev.get("nameStr") or "")
            ast_obj = ev.get("assistStr") or ""
            ap = ev.get("assistPlayer") or {}
            aid = f"fm-{ap.get('id')}" if ap.get("id") else ""
            kind = "og" if ev.get("ownGoal") else "pen" if ev.get("isPenalty") else ""
            goals_list.append({
                "minute": lbl, "scorer": sc_name, "assist": str(ast_obj) or None,
                "team": side, "kind": kind, "scorer_id": pid, "assist_id": aid,
                "base_minute": mb, "phase": _phase_de(mb), "score_after": f"{sh_sc}-{sa_sc}",
            })
            evs_list.append({
                "minute": mb, "minute_label": lbl, "type": "goal", "team": side,
                "player": sc_name, "player_id": pid, "detail": "Penalty" if kind == "pen" else "CSC" if kind == "og" else "But",
                "other_id": aid,
            })
        elif et == "Card":
            pl = ev.get("player") or {}
            pid = f"fm-{pl.get('id')}" if pl.get("id") else ""
            c_txt = str(ev.get("card") or "").lower()
            is_red = "red" in c_txt
            y, r = cartons.get(pid, (0, 0))
            if is_red:
                r += 1
            else:
                y += 1
            cartons[pid] = (y, r)
            evs_list.append({
                "minute": mb, "minute_label": lbl, "type": "red_card" if is_red else "yellow_card",
                "team": side, "player": str(pl.get("name") or ev.get("nameStr") or ""),
                "player_id": pid, "detail": "Carton rouge" if is_red else "Carton jaune",
            })
        elif et == "Substitution":
            swap = ev.get("swap") or []
            if len(swap) >= 2:
                pin, pout = swap[0] or {}, swap[1] or {}
                pid_in = f"fm-{pin.get('id')}" if pin.get("id") else ""
                pid_out = f"fm-{pout.get('id')}" if pout.get("id") else ""
                if pid_in:
                    subs_in[pid_in] = lbl
                    subs_in_min[pid_in] = mb
                if pid_out:
                    subs_out[pid_out] = lbl
                    subs_out_min[pid_out] = mb
                evs_list.append({
                    "minute": mb, "minute_label": lbl, "type": "sub", "team": side,
                    "player": str(pin.get("name") or ""), "player_id": pid_in,
                    "other_id": pid_out, "detail": f"Remplace {pout.get('name') or ''}",
                })

    players: Dict[str, Dict[str, Any]] = {}
    out: Dict[str, Any] = {
        "home": [], "away": [], "home_subs": [], "away_subs": [],
        "home_formation": "", "away_formation": "", "home_coach": "", "away_coach": "",
    }
    for side, tk in (("home", "homeTeam"), ("away", "awayTeam")):
        tm = lu_fm.get(tk) or {}
        out[f"{side}_formation"] = str(tm.get("formation") or "")
        coach = tm.get("coach") or {}
        if isinstance(coach, dict) and coach.get("name"):
            out[f"{side}_coach"] = str(coach["name"])
        tits = []
        for idx_s, pl in enumerate(tm.get("starters") or []):
            raw_id = str(pl.get("id") or "")
            if not raw_id:
                continue
            pid = f"fm-{raw_id}"
            pv = ps_fm.get(raw_id) or {}
            st = _fm_parse_player_stats(pv) if pv else {}
            y, r = cartons.get(pid, (0, 0))
            if y and not st.get("yellow_cards"):
                st["yellow_cards"] = y
            if r and not st.get("red_cards"):
                st["red_cards"] = r
            pos = _pos_depuis_id(pl.get("positionId"), bool(pv.get("isGoalkeeper") or idx_s == 0), pl.get("usualPlayingPositionId"))
            mins = st.get("minutes_played_official")
            if mins is None:
                mins = max(0, (subs_out_min.get(pid, 90)))
            nom = str(pl.get("name") or pv.get("name") or "")
            p_obj = {
                "id": pid, "name": nom, "short": _nom_court(nom),
                "number": str(pl.get("shirtNumber") or pv.get("shirtNumber") or ""),
                "team": side, "pos": pos, "pos_fr": uefa.POSITION_FR.get(pos, ""),
                "poste_opta": _poste_opta(pos), "nationality": "", "flag": "", "age": None,
                "photo": "", "captain": bool(pl.get("isCaptain")), "potm": False, "starter": True,
                "subbed_in": None, "subbed_in_minute": None,
                "subbed_out": subs_out.get(pid), "subbed_out_minute": subs_out_min.get(pid),
                "minutes": int(mins or 0), "stats": st, "rating": None, "factors": [],
            }
            players[pid] = p_obj
            tits.append({"_abbr": _poste_opta(pos), "pid": pid})
        for pl in tm.get("subs") or []:
            raw_id = str(pl.get("id") or "")
            if not raw_id:
                continue
            pid = f"fm-{raw_id}"
            pv = ps_fm.get(raw_id) or {}
            st = _fm_parse_player_stats(pv) if pv else {}
            mins = st.get("minutes_played_official") or 0
            if pid not in subs_in and not mins:
                continue
            y, r = cartons.get(pid, (0, 0))
            if y and not st.get("yellow_cards"):
                st["yellow_cards"] = y
            if r and not st.get("red_cards"):
                st["red_cards"] = r
            pos = _pos_depuis_id(pl.get("positionId"), bool(pv.get("isGoalkeeper")), pl.get("usualPlayingPositionId"))
            nom = str(pl.get("name") or pv.get("name") or "")
            if not mins and pid in subs_in_min:
                mins = max(1, (subs_out_min.get(pid, 90)) - subs_in_min[pid])
            p_obj = {
                "id": pid, "name": nom, "short": _nom_court(nom),
                "number": str(pl.get("shirtNumber") or pv.get("shirtNumber") or ""),
                "team": side, "pos": pos, "pos_fr": uefa.POSITION_FR.get(pos, ""),
                "poste_opta": _poste_opta(pos), "nationality": "", "flag": "", "age": None,
                "photo": "", "captain": False, "potm": False, "starter": False,
                "subbed_in": subs_in.get(pid), "subbed_in_minute": subs_in_min.get(pid),
                "subbed_out": subs_out.get(pid), "subbed_out_minute": subs_out_min.get(pid),
                "minutes": int(mins or 0), "stats": st, "rating": None, "factors": [],
            }
            players[pid] = p_obj
            out[f"{side}_subs"].append({
                "id": pid, "number": p_obj["number"], "name": p_obj["short"],
                "minute": p_obj["subbed_in"], "potm": False, "rating": None,
            })
        if tits:
            for t, (x, y) in zip(tits, _placer_formation(len(tits), out[f"{side}_formation"], side) or ligues.placer(tits, side)):
                c = players[t["pid"]]
                out[side].append({
                    "id": c["id"], "number": c["number"], "name": c["short"], "pos": c["pos"],
                    "captain": c["captain"], "potm": False, "x": x, "y": y, "rating": None,
                    "subbed_out": c["subbed_out"],
                })
    if not players:
        return False
    match["players"] = players
    match["lineups"] = out
    match["postes_v"] = POSTES_V
    if not match.get("goals") and goals_list:
        match["goals"] = goals_list
    if not match.get("events") and evs_list:
        match["events"] = evs_list
    return True


def _appliquer_fotmob(match: Dict[str, Any], detail: Dict[str, Any], comp: str) -> Tuple[bool, bool]:
    """Applique les données FotMob sur `match` :
    - stats joueur mappées vers clés UEFA (sans `rating_title`)
    - xG + stats mi-temps (`1st`/`2nd` sans xG)
    - momentum interne via `uefa.compute_momentum` depuis `shotmap` + `ltc`
    Retourne `(modifie, a_eu_stats_joueurs)`."""
    pp = detail["pageProps"]
    content = pp.get("content") or {}
    ltc = detail.get("ltc") or []
    modifie = False
    eu_joueurs = False

    # 1. Stats équipe & mi-temps & xG
    st_eq = _fm_extraire_stats_equipe(content)
    if _fusionner_stats_equipe(match, st_eq, SOURCE_FOTMOB):
        modifie = True

    # 2. Joueurs (construction si vide, sinon fusion sur IDs existants)
    ps_fm = content.get("playerStats") or {}
    lu_fm = content.get("lineup") or {}
    ht_id = (lu_fm.get("homeTeam") or {}).get("id")
    at_id = (lu_fm.get("awayTeam") or {}).get("id")

    if not match.get("players") and ps_fm:
        if _construire_compos_fotmob(match, content):
            modifie = True
            eu_joueurs = True
            match["notes_source"] = SOURCE_FOTMOB
    elif match.get("players") and ps_fm:
        exts = []
        for pv in ps_fm.values():
            tid = pv.get("teamId")
            side = "home" if ht_id and tid == ht_id else "away" if at_id and tid == at_id else ""
            if not side:
                continue
            exts.append({
                "name": str(pv.get("name") or ""),
                "number": str(pv.get("shirtNumber") or ""),
                "side": side,
                "stats": _fm_parse_player_stats(pv),
            })
        assoc = _associer_joueurs(match["players"], exts)
        if len(assoc) >= 10:
            for pid, ex in assoc.items():
                cur = match["players"][pid].setdefault("stats", {})
                nv = dict(ex["stats"])
                # Préserver buts / passes / cartons déjà établis par ESPN si absents
                for k_pres in ("goals", "assists", "yellow_cards", "red_cards"):
                    if cur.get(k_pres) and not nv.get(k_pres):
                        nv[k_pres] = cur[k_pres]
                for k_n, v_n in nv.items():
                    if k_n not in cur or cur[k_n] in (None, 0, 0.0) or k_n in ("xg", "xgot", "xa", "passes_short_completed", "recovered_ball", "dribbling_successful", "clearance_completed", "key_passes", "tackles_won", "tackles", "delivery_into_penalty_area"):
                        cur[k_n] = v_n
                if not match["players"][pid].get("minutes") and nv.get("minutes_played_official"):
                    match["players"][pid]["minutes"] = nv["minutes_played_official"]
            match["notes_source"] = SOURCE_FOTMOB
            modifie = True
            eu_joueurs = True

    # 3. Momentum interne (si manquant et suffisamment d'actions)
    if not match.get("momentum"):
        actions = _actions_momentum_fm(match, content, ltc)
        if _momentum_valide(actions):
            mom = uefa.compute_momentum(actions)
            if mom:
                match["momentum"] = mom
                match["momentum_source"] = SOURCE_FOTMOB
                modifie = True

    return modifie, eu_joueurs


# ------------------------------------------------------------------------------
# Extraction LFP (repli `fl2`, `tdc`)
# ------------------------------------------------------------------------------
def _lfp_parse_player_stats(p: Dict[str, Any]) -> Dict[str, Any]:
    """Convertit `home.players[pid]` LFP Opta vers clés UEFA (sans jamais copier `p['rating']`)."""
    brut = p.get("stats") or {}

    def num(k: str, defaut: Any = None) -> Optional[float]:
        v = brut.get(k, defaut)
        return _to_float(v)

    s: Dict[str, Any] = {}
    mp = _to_float(p.get("minutesPlayed")) or num("mins_played") or num("minutes_played")
    if mp is not None:
        s["minutes_played_official"] = int(round(mp))

    paires = (
        ("goals", "goals"),
        ("goal_assist", "assists"),
        ("total_scoring_att", "attempts"),
        ("ontarget_scoring_att", "attempts_on_target"),
        ("shot_off_target", "attempts_off_target"),
        ("blocked_scoring_att", "attempts_blocked"),
        ("ontarget_att_assist", "key_passes"),
        ("won_contest", "dribbling_successful"),
        ("total_contest", "dribbling_attempted"),
        ("effective_clearance", "clearance_completed"),
        ("won_tackle", "tackles_won"),
        ("total_tackle", "tackles"),
        ("accurate_pass", "passes_completed"),
        ("total_pass", "passes_attempted"),
        ("was_fouled", "fouls_suffered"),
        ("fouls", "fouls_committed"),
        ("outfielder_block", "saves_and_blocks"),
        ("accurate_cross_nocorner", "cross_completed"),
        ("total_cross_nocorner", "cross_attempted"),
        ("saves", "saves"),
        ("goals_conceded", "goals_conceded"),
        ("clean_sheet", "clean_sheet"),
        ("yellow_card", "yellow_cards"),
        ("red_card", "red_cards"),
    )
    for lk, uk in paires:
        v = num(lk)
        if v is not None:
            s[uk] = int(round(v))

    if "goals" not in s and p.get("goals"):
        s["goals"] = int(p["goals"])
    if "assists" not in s and p.get("goalsAssists"):
        s["assists"] = int(p["goalsAssists"])
    if "yellow_cards" not in s and p.get("booking") == "yellow":
        s["yellow_cards"] = 1
    if "red_cards" not in s and p.get("booking") in ("red", "second_yellow"):
        s["red_cards"] = 1
    if num("ball_recovery") is not None:
        s["recovered_ball"] = int(round(num("ball_recovery") or 0))
    else:
        s["recovered_ball"] = s.get("tackles_won", 0) + s.get("clearance_completed", 0)
    if num("poss_lost_ctrl") is not None:
        s["lost_balls"] = int(round(num("poss_lost_ctrl") or 0))
    if s.get("passes_completed") is not None:
        s["passes_short_completed"] = s["passes_completed"]
        pa = s.get("passes_attempted") or 0
        s["passes_accuracy"] = int(round(100 * s["passes_completed"] / pa)) if pa > 0 else 0
    return s


def _appliquer_lfp(match: Dict[str, Any], lfp_doc: Dict[str, Any]) -> Tuple[bool, bool]:
    modifie = False
    eu_joueurs = False
    if not lfp_doc:
        return False, False

    if match.get("players"):
        exts = []
        for side in ("home", "away"):
            pls = ((lfp_doc.get(side) or {}).get("players") or {})
            for p in pls.values():
                if not p.get("playedMatch") and not p.get("minutesPlayed"):
                    continue
                ident = p.get("playerIdentity") or {}
                nom = f"{ident.get('firstName') or ''} {ident.get('lastName') or ''}".strip()
                exts.append({
                    "name": nom,
                    "number": str(p.get("shirtNumber") or ident.get("jerseyNumber") or ""),
                    "side": side,
                    "stats": _lfp_parse_player_stats(p),
                })
        assoc = _associer_joueurs(match["players"], exts)
        if len(assoc) >= 10:
            for pid, ex in assoc.items():
                cur = match["players"][pid].setdefault("stats", {})
                for k_n, v_n in ex["stats"].items():
                    if k_n not in cur or cur[k_n] in (None, 0, 0.0):
                        cur[k_n] = v_n
            match["notes_source"] = SOURCE_LFP
            modifie = True
            eu_joueurs = True
    return modifie, eu_joueurs


# ------------------------------------------------------------------------------
# Extraction 365Scores (`sud`, `acle`, `cafcl`, `ci` xG + `cafcc` complet)
# ------------------------------------------------------------------------------
_S365_TEAM_MAP: Dict[int, str] = {
    10: "ball_possession",
    76: "xg",
    79: "xgot",
    78: "xa",
    3: "attempts",
    4: "attempts_on_target",
    5: "attempts_off_target",
    6: "attempts_blocked",
    146: "shot_in_penalty_area",
    24: "big_chances",
    25: "woodwork",
    8: "corners",
    9: "offsides",
    54: "dribbles",
    23: "saves",
    86: "recovered_ball",
    51: "tackles_won",
    41: "interceptions",
    40: "clearances",
    150: "duels_won",
    56: "aerials_won",
    80: "final_third_entries",
    53: "long_balls",
    12: "fouls_committed",
    1: "yellow_cards",
    2: "red_cards",
    46: "key_passes",
}


def _s365_parse_team_stats(game: Dict[str, Any], st_doc: Optional[Dict[str, Any]], period: str) -> List[Dict[str, Any]]:
    if not st_doc:
        return []
    hid = (game.get("homeCompetitor") or {}).get("id")
    aid = (game.get("awayCompetitor") or {}).get("id")
    par_type: Dict[int, Dict[str, Any]] = {}
    for s in st_doc.get("statistics") or []:
        tid = s.get("id")
        cid = s.get("competitorId")
        if tid is None or cid not in (hid, aid):
            continue
        side = "home" if cid == hid else "away"
        par_type.setdefault(int(tid), {})[side] = s.get("value")

    rows: List[Dict[str, Any]] = []
    vus: Set[str] = set()
    for tid, vals in par_type.items():
        if "home" not in vals or "away" not in vals:
            continue
        if tid == 19:   # Passes Completed `'271/310'` ou `'271'`
            hv, ht, hp = _to_fraction_pct(vals["home"])
            av, at, ap = _to_fraction_pct(vals["away"])
            if hv is not None and av is not None:
                rows.append(_stat_row("passes_completed", hv, av))
                vus.add("passes_completed")
                t_pair = par_type.get(21) or {}
                if ht is None and t_pair.get("home") is not None:
                    ht = _to_float(t_pair["home"])
                    at = _to_float(t_pair["away"])
                if ht is not None and at is not None and ht > 0 and at > 0:
                    rows.append(_stat_row("passes_attempted", ht, at))
                    rows.append(_stat_row("passes_accuracy", round(100 * hv / ht), round(100 * av / at)))
                    vus.update({"passes_attempted", "passes_accuracy"})
                elif hp is not None and ap is not None:
                    rows.append(_stat_row("passes_accuracy", hp, ap))
                    vus.add("passes_accuracy")
            continue
        cle = _S365_TEAM_MAP.get(tid)
        if not cle or cle in vus:
            continue
        if cle in XG_CLES_SET and period != "all":
            continue
        hv, _, _ = _to_fraction_pct(vals["home"])
        av, _, _ = _to_fraction_pct(vals["away"])
        if hv is None or av is None:
            continue
        if cle == "red_cards" and hv == 0 and av == 0:
            continue
        rows.append(_stat_row(cle, hv, av))
        vus.add(cle)
    return rows


def _s365_parse_player_stats(mem: Dict[str, Any]) -> Dict[str, Any]:
    s: Dict[str, Any] = {}
    par_t: Dict[int, Any] = {int(x.get("type")): x.get("value") for x in (mem.get("stats") or []) if x.get("type") is not None}

    def f(t: int) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        return _to_fraction_pct(par_t.get(t)) if t in par_t else (None, None, None)

    mp = f(30)[0]
    if mp is not None:
        s["minutes_played_official"] = int(round(mp))
    for t, uk in (
        (27, "goals"), (26, "assists"), (3, "attempts"), (4, "attempts_on_target"),
        (5, "attempts_off_target"), (6, "attempts_blocked"), (46, "key_passes"),
        (24, "big_chances_created"), (86, "recovered_ball"), (41, "interceptions"),
        (40, "clearance_completed"), (37, "fouls_suffered"), (42, "fouls_committed"),
        (59, "saves_and_blocks"), (73, "lost_balls"), (45, "touches"), (9, "offsides"),
        (80, "passes_completed_forward"), (23, "saves"), (35, "goals_conceded"),
    ):
        v = f(t)[0]
        if v is not None:
            s[uk] = int(round(v))

    pc, pa, pct = f(19)
    if pc is not None:
        s["passes_completed"] = int(round(pc))
        if pa is not None:
            s["passes_attempted"] = int(round(pa))
        if pct is not None:
            s["passes_accuracy"] = int(round(pct))
        lb = f(53)[0] or 0.0
        s["passes_short_completed"] = max(0, int(round(pc - lb)))

    dc, da, _ = f(54)
    if dc is not None:
        s["dribbling_successful"] = int(round(dc))
        if da is not None:
            s["dribbling_attempted"] = int(round(da))

    cc, ca, _ = f(52)
    if cc is not None:
        s["cross_completed"] = int(round(cc))
        if ca is not None:
            s["cross_attempted"] = int(round(ca))

    gw, gt, _ = f(55)
    aw, at, _ = f(56)
    if gw is not None or aw is not None:
        s["tackles_won"] = int(round((gw or 0) + (aw or 0)))
        if gt is not None or at is not None:
            s["tackles"] = int(round((gt or 0) + (at or 0)))
    elif f(39)[0] is not None:
        tw = int(round(f(39)[0] or 0))
        s["tackles_won"] = tw
        s["tackles"] = tw + int(round(f(60)[0] or 0))

    for t, uk in ((76, "xg"), (78, "xa"), (79, "xgot"), (82, "xgot_faced"), (83, "goals_prevented")):
        v = f(t)[0]
        if v is not None:
            s[uk] = round(v, 3)
    return s


def _appliquer_365scores(match: Dict[str, Any], gid: str, avec_mi_temps: bool = True) -> Tuple[bool, bool]:
    gdoc = _s365_get(f"https://webws.365scores.com/web/game/?appTypeId=5&langId=1&gameId={gid}")
    game = (gdoc or {}).get("game")
    if not game:
        return False, False
    modifie = False
    eu_joueurs = False

    st_all = _s365_get(f"https://webws.365scores.com/web/game/stats/?appTypeId=5&langId=1&games={gid}")
    st_1 = _s365_get(f"https://webws.365scores.com/web/game/stats/?appTypeId=5&langId=1&games={gid}&filterId=6") if avec_mi_temps else None
    st_2 = _s365_get(f"https://webws.365scores.com/web/game/stats/?appTypeId=5&langId=1&games={gid}&filterId=8") if avec_mi_temps else None

    nouvelles = {
        "all": _s365_parse_team_stats(game, st_all, "all"),
        "1st": _s365_parse_team_stats(game, st_1, "1st"),
        "2nd": _s365_parse_team_stats(game, st_2, "2nd"),
    }
    if _fusionner_stats_equipe(match, nouvelles, SOURCE_365):
        modifie = True

    # Noms des membres indexés par id
    noms = {m.get("id"): str(m.get("name") or "") for m in (game.get("members") or []) if m.get("id") is not None}
    if match.get("players"):
        exts = []
        for side, ck in (("home", "homeCompetitor"), ("away", "awayCompetitor")):
            for mem in ((game.get(ck) or {}).get("lineups") or {}).get("members") or []:
                st_p = _s365_parse_player_stats(mem)
                if not st_p or not st_p.get("minutes_played_official"):
                    continue
                exts.append({
                    "name": noms.get(mem.get("id")) or str(mem.get("name") or ""),
                    "number": str(mem.get("jerseyNumber") or ""),
                    "side": side,
                    "stats": st_p,
                })
        # Compléter seulement si le match n'avait pas encore de notes / notes_source
        besoin_j = not match.get("notes_source") and (
            not any(p.get("rating") is not None for p in match["players"].values())
            or match.get("flux") == "reduit"
        )
        if besoin_j and exts:
            assoc = _associer_joueurs(match["players"], exts)
            if len(assoc) >= 10:
                for pid, ex in assoc.items():
                    cur = match["players"][pid].setdefault("stats", {})
                    for k_n, v_n in ex["stats"].items():
                        if k_n not in cur or cur[k_n] in (None, 0, 0.0) or k_n in ("xg", "xgot", "xa", "passes_short_completed", "recovered_ball", "key_passes", "tackles_won", "tackles"):
                            cur[k_n] = v_n
                    if not match["players"][pid].get("minutes") and ex["stats"].get("minutes_played_official"):
                        match["players"][pid]["minutes"] = ex["stats"]["minutes_played_official"]
                match["notes_source"] = SOURCE_365
                modifie = True
                eu_joueurs = True
    return modifie, eu_joueurs


# ------------------------------------------------------------------------------
# Besoins, recalcul interne des notes, et point d'entrée collecteurs / backfill
# ------------------------------------------------------------------------------
def _cfg_comp(famille: str, comp: str) -> Optional[Dict[str, Any]]:
    return (COMPETITIONS.get(famille) or {}).get(comp)


def besoins_match(famille: str, comp: str, match: Dict[str, Any]) -> Set[str]:
    cfg = _cfg_comp(famille, comp)
    if not cfg or not match.get("finished") or match.get("en_attente"):
        return set()
    if match.get("status") in ("POSTPONED", "CANCELLED", "ABANDONED", "SUSPENDED"):
        return set()
    ht = match.get("home_team") or {}
    at = match.get("away_team") or {}
    if ht.get("score") is None or at.get("score") is None:
        return set()

    b: Set[str] = set()
    bes = cfg["besoins"]
    players = match.get("players") or {}
    if "notes" in bes:
        a_notes = any(p.get("rating") is not None for p in players.values())
        if not a_notes or (match.get("flux") == "reduit" and not match.get("notes_source")):
            b.add("notes")
    if "momentum" in bes and not match.get("momentum"):
        b.add("momentum")
    if "mi_temps" in bes:
        st = match.get("stats") or {}
        if not st.get("1st") or not st.get("2nd"):
            b.add("mi_temps")
    if "xg" in bes and not _a_vrai_xg(match):
        b.add("xg")
    return b


def _doit_tenter_selon_cache(
    cache: Dict[str, Any], cle: str, besoins: Set[str], date_match: str, aujourdhui: str, forcer: bool
) -> bool:
    if not besoins:
        return False
    if forcer:
        return True
    e = (cache.get("essais") or {}).get(cle)
    if not e:
        return True
    if e.get("date_essai") == aujourdhui:
        return False
    # Si de nouveaux besoins apparaissent (ex. ancien essai sans xG), réessayer
    anciens = set(e.get("besoins_vus") or [])
    if besoins - anciens:
        return True
    if not e.get("trouve", True):
        try:
            ecart = (dt.date.fromisoformat(aujourdhui) - dt.date.fromisoformat(date_match[:10])).days
        except ValueError:
            ecart = 999
        return ecart <= DELAI_REESSAI_JOURS
    # Match déjà enrichi précédemment mais encore partiel (ex. xG non publiés à l'époque)
    try:
        ecart = (dt.date.fromisoformat(aujourdhui) - dt.date.fromisoformat(date_match[:10])).days
    except ValueError:
        ecart = 999
    return ecart <= DELAI_REESSAI_JOURS


def _finaliser_match_enrichi(m: Dict[str, Any]) -> None:
    """Supprime `flux: reduit` si et seulement si le match possède des notes internes ET un momentum interne."""
    players = m.get("players") or {}
    notes_ok = sum(1 for p in players.values() if p.get("rating") is not None) >= 14
    mom_ok = bool(m.get("momentum"))
    if notes_ok and mom_ok and m.get("flux") == "reduit":
        m.pop("flux", None)
    if players and ((m.get("stats") or {}).get("all")):
        m.pop("detail_manquant", None)


def _source_notes_intl(m: Dict[str, Any]) -> str:
    ns = str(m.get("notes_source") or "")
    if ns == SOURCE_FOTMOB:
        return "fotmob"
    if ns == SOURCE_LFP:
        return "lfp"
    if ns == SOURCE_365:
        return "365scores"
    return "espn" if m.get("espn_id") else "fotmob" if m.get("fm_id") else "sdp" if m.get("sdp_id") else "uefa"


def _recalculer_notes_liste(famille: str, matchs: List[Dict[str, Any]], comp_notes_ref: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Recalcule les notes internes via `ratings.rate_matches(...)` en respectant la granularité de la famille."""
    eligibles = [
        m for m in matchs
        if m.get("players") and (m.get("flux") != "reduit" or m.get("notes_source"))
    ]
    if not eligibles:
        return comp_notes_ref or {}
    if famille == "internationales":
        out = dict(comp_notes_ref or {})
        par_src: Dict[str, List[Dict[str, Any]]] = {}
        for m in eligibles:
            par_src.setdefault(_source_notes_intl(m), []).append(m)
        for src, lot in par_src.items():
            # Ne recalculer que les lots contenant au moins un match enrichi ou sans note calculée
            if any(m.get("notes_source") or any(p.get("rating") is None for p in m["players"].values()) for m in lot):
                out[src] = ratings.rate_matches(lot)
        for m in eligibles:
            _finaliser_match_enrichi(m)
        return out
    res = ratings.rate_matches(eligibles)
    for m in eligibles:
        _finaliser_match_enrichi(m)
    return res


def _enrichir_un_match(
    famille: str,
    comp: str,
    m: Dict[str, Any],
    saison: str = "",
    cache: Optional[Dict[str, Any]] = None,
    dates_cibles: Optional[Set[str]] = None,
) -> Tuple[bool, bool, bool]:
    """Enrichit `m` depuis les sources autorisées de `comp`.
    Retourne `(modifie, a_trouve_externe, notes_ajoutees)`."""
    cfg = _cfg_comp(famille, comp)
    if not cfg:
        return False, False, False
    bes = besoins_match(famille, comp, m)
    if not bes:
        return False, False, False

    modifie = False
    trouve = False
    notes_ajoutees = False
    dates = dates_cibles or {str(m.get("date") or "")}

    # 1. FotMob SSR + CDN ltc
    if cfg.get("fm"):
        cat_fm = _fm_fixtures(cfg["fm"], dates, cache=cache)
        cand = _trouver_match(m, cat_fm)
        if cand:
            trouve = True
            det = _fm_match_detail(cand["id"])
            if det:
                mod, nj = _appliquer_fotmob(m, det, comp)
                modifie |= mod
                notes_ajoutees |= nj

    # 2. LFP en repli pour fl2 / tdc si notes ou stats joueurs manquantes
    if cfg.get("lfp") and not match_a_stats_joueurs_externes(m):
        an_str = re.findall(r"\d{4}", saison or str(m.get("date") or ""))
        annee = int(an_str[0]) if an_str else dt.date.today().year
        cat_lfp = _lfp_fixtures(cfg["lfp"], annee, cache=cache, dates=dates)
        cand_l = _trouver_match(m, cat_lfp)
        if cand_l:
            trouve = True
            lfp_doc = _lfp_get(f"/championship-match/{urllib.parse.quote(cand_l['id'])}")
            if lfp_doc:
                mod_l, nj_l = _appliquer_lfp(m, lfp_doc)
                modifie |= mod_l
                notes_ajoutees |= nj_l

    # 3. 365Scores : xG pour `sud`, `acle`, `cafcl`, `ci`, ou enrichissement complet `cafcc` / repli
    bes_365 = besoins_match(famille, comp, m)
    if cfg.get("s365") and ((bes_365 & {"xg", "mi_temps"}) or (not match_a_stats_joueurs_externes(m) and "notes" in cfg["besoins"])):
        min_d = min(dates) if dates else "2020-01-01"
        min_d_safe = (dt.date.fromisoformat(min_d[:10]) - dt.timedelta(days=2)).isoformat() if re.match(r"\d{4}-\d{2}-\d{2}", min_d) else "2020-01-01"
        for cid_365 in cfg["s365"]:
            cat_365 = _s365_fixtures(cid_365, min_date=min_d_safe, cache=cache, dates=dates)
            cand_3 = _trouver_match(m, cat_365)
            if cand_3:
                trouve = True
                mod_3, nj_3 = _appliquer_365scores(m, cand_3["id"], avec_mi_temps=bool("mi_temps" in cfg["besoins"]))
                modifie |= mod_3
                notes_ajoutees |= nj_3
                break

    return modifie, trouve, notes_ajoutees


def match_a_stats_joueurs_externes(m: Dict[str, Any]) -> bool:
    return bool(m.get("notes_source")) or any(
        p.get("rating") is not None for p in (m.get("players") or {}).values()
    )


def enrichir_matchs_jour(
    famille: str,
    comp: str,
    matchs: List[Dict[str, Any]],
    saison: Optional[str] = None,
    donnees: Optional[str] = None,
    bloc: Optional[Dict[str, Any]] = None,
    forcer: bool = False,
    cache: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Point d'entrée non bloquant pour `run_ligues.py`, `coupes_nationales.py` et `internationales.py`.
    `famille` ∈ (`"championnat"`/`"championnats"`, `"coupe"`/`"coupes"`, `"internationale"`/`"internationales"`)."""
    fam = {"championnat": "championnats", "coupe": "coupes", "internationale": "internationales"}.get(famille, famille)
    if not _cfg_comp(fam, comp):
        return {"traites": 0, "modifies": 0}
    cibles = [m for m in matchs if besoins_match(fam, comp, m)]
    if not cibles:
        return {"traites": 0, "modifies": 0}

    cache_fourni = cache is not None
    chemin_cache = os.path.join(donnees, "championnats", "enrichissement", "cache.json") if donnees else ""
    if cache is None:
        cache = (_lire_json(chemin_cache) or {"fixtures": {}, "essais": {}}) if chemin_cache else {"fixtures": {}, "essais": {}}
    auj = dt.datetime.now(dt.timezone.utc).date().isoformat()
    dates = {str(m.get("date") or "") for m in cibles if m.get("date")}
    traites = 0
    modifies = 0
    recalc_notes = False

    for m in cibles:
        bes = besoins_match(fam, comp, m)
        cle = f"{comp}|{m.get('match_id') or m.get('espn_id') or m.get('date') + '_' + (m.get('home_team') or {}).get('name', '')}"
        if not _doit_tenter_selon_cache(cache, cle, bes, str(m.get("date") or ""), auj, forcer):
            continue
        traites += 1
        try:
            mod, trouve, nj = _enrichir_un_match(fam, comp, m, saison=saison or "", cache=cache, dates_cibles=dates)
        except Exception as e:
            print(f"[WARN] enrichir_matchs {comp} {m.get('match_id')} : {type(e).__name__} : {e}")
            continue
        if mod:
            modifies += 1
        a_noter = nj or (
            m.get("players")
            and (m.get("flux") != "reduit" or m.get("notes_source"))
            and not any(p.get("rating") is not None for p in m["players"].values())
        )
        if a_noter:
            recalc_notes = True
        panne_reseau = not trouve and not mod and any(v >= MAX_ERREURS_SUITES for v in _ERREURS_SUITES.values())
        if not panne_reseau:
            cache.setdefault("essais", {})[cle] = {
                "date_essai": auj,
                "date_match": str(m.get("date") or ""),
                "trouve": bool(trouve),
                "besoins_vus": sorted(bes),
            }

    if recalc_notes and bloc is not None:
        bloc["notes"] = _recalculer_notes_liste(fam, matchs, bloc.get("notes") if isinstance(bloc.get("notes"), dict) else None)
    elif recalc_notes:
        _recalculer_notes_liste(fam, matchs)

    if chemin_cache and not cache_fourni:
        cache["maj"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        _ecrire_json(chemin_cache, cache)
    return {"traites": traites, "modifies": modifies}


def ajouter_xg_soiree(comp_key: str, match: Dict[str, Any], aujourdhui: Optional[dt.date] = None) -> str:
    """Repli xG pour `reconstitution.py` (`soirees/*.json`, compétitions `ucl`, `uel`, `uecl`)
    via FotMob (notamment tours préliminaires absents d'ESPN). Retourne `'ok'|'non_trouve'|'absent'|'erreur'|'non_termine'`."""
    if not match.get("finished"):
        return "non_termine"
    cfg = _cfg_comp("soirees", comp_key)
    if not cfg:
        return "absent"
    if _ERREURS_SUITES["fm"] >= MAX_ERREURS_SUITES:
        return "erreur"
    d_m = str(match.get("date") or "")
    cat = _fm_fixtures(cfg["fm"], {d_m} if d_m else set())
    cand = _trouver_match(match, cat)
    if not cand:
        if _ERREURS_SUITES["fm"] >= MAX_ERREURS_SUITES:
            return "erreur"
        return "non_trouve"
    det = _fm_match_detail(cand["id"])
    if not det:
        return "erreur" if _ERREURS_SUITES["fm"] > 0 else "absent"
    st_eq = _fm_extraire_stats_equipe(det["pageProps"].get("content") or {})
    xg_rows = [r for r in (st_eq.get("all") or []) if r.get("key") in XG_CLES_SET]
    if xg_rows and _injecter_xg(match, xg_rows, SOURCE_FOTMOB):
        match.pop("xg_essai", None)
        return "ok"
    match["xg_statut"] = "absent"
    match["xg_essai"] = (aujourdhui or dt.datetime.now(dt.timezone.utc).date()).isoformat()
    return "absent"


# ------------------------------------------------------------------------------
# Utilitaires E/S et traitements en lot (--donnees / --soirees)
# ------------------------------------------------------------------------------
def _lire_json(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _ecrire_json(chemin: str, data: Any) -> bool:
    txt = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if os.path.exists(chemin):
        try:
            with open(chemin, encoding="utf-8") as f:
                if f.read() == txt:
                    return False
        except OSError:
            pass
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(txt)
    os.replace(tmp, chemin)
    return True


def _fichiers_famille(donnees: str, fam: str, cibles: Optional[Set[str]]) -> List[Tuple[str, str, str, str]]:
    """Retourne la liste des `(famille, comp, edition_ou_saison, chemin_dossier)`."""
    racine = os.path.join(donnees, fam)
    if not os.path.isdir(racine):
        return []
    confs = COMPETITIONS.get(fam) or {}
    out: List[Tuple[str, str, str, str]] = []
    for comp in sorted(confs):
        if cibles and comp not in cibles:
            continue
        comp_dir = os.path.join(racine, comp)
        if not os.path.isdir(comp_dir):
            continue
        for ed in sorted(os.listdir(comp_dir), reverse=True):
            ed_dir = os.path.join(comp_dir, ed)
            if os.path.isdir(ed_dir) and any(re.match(r"^\d{4}-\d{2}-\d{2}\.json$", fn) for fn in os.listdir(ed_dir)):
                out.append((fam, comp, ed, ed_dir))
    return out


def nettoyer_xg_donnees(donnees: str, famille: str = "tous", cibles: Optional[Set[str]] = None) -> Dict[str, Any]:
    """Retire de tous les fichiers de jour publiés (championnats / coupes / internationales, toutes compétitions) tout xG 0 / 0
    (Opta ne couvrait pas le match : absence de donnée, jamais une valeur ; `netutil.retirer_faux_xg`). Sans réseau, déterministe,
    idempotent, ne touche à rien d'autre ; recalcule ensuite `stats.json` des dossiers modifiés. Les matchs nettoyés repassent par
    `besoins_match` (« xg ») et peuvent recevoir un vrai xG d'une autre source. Lancé au début de `enrichir_donnees`."""
    fams = ["championnats", "coupes", "internationales"] if famille == "tous" else [
        {"championnat": "championnats", "coupe": "coupes", "internationale": "internationales"}.get(famille, famille)]
    matchs = fichiers = 0
    dossiers: Dict[Tuple[str, str, str, str], bool] = {}
    for fam in fams:
        racine = os.path.join(donnees, fam)
        if not os.path.isdir(racine):
            continue
        for comp in sorted(os.listdir(racine)):
            if cibles and comp not in cibles:
                continue
            for ed in sorted(os.listdir(os.path.join(racine, comp))) if os.path.isdir(os.path.join(racine, comp)) else []:
                ed_dir = os.path.join(racine, comp, ed)
                if not os.path.isdir(ed_dir):
                    continue
                for fn in sorted(os.listdir(ed_dir)):
                    if not re.match(r"^\d{4}-\d{2}-\d{2}\.json$", fn):
                        continue
                    chemin = os.path.join(ed_dir, fn)
                    doc = _lire_json(chemin)
                    if not isinstance(doc, dict):
                        continue
                    n = sum(1 for c in (doc.get("competitions") or {}).values() if isinstance(c, dict)
                            for m in c.get("matches") or [] if netutil.retirer_faux_xg(m))
                    if n and _ecrire_json(chemin, doc):
                        matchs += n
                        fichiers += 1
                        dossiers[(fam, comp, ed, ed_dir)] = True
    if dossiers:
        import stats_competition
        for (fam, comp, ed, ed_dir) in sorted(dossiers):
            ancienne = (_lire_json(os.path.join(ed_dir, "stats.json")) or {}).get("source") or "ESPN"
            stats_competition.mettre_a_jour_dossier(
                ed_dir, comp, "ligue" if fam == "championnats" else "nat" if fam == "coupes" else "intl", ed,
                avec_journees=(fam == "championnats"), source=ancienne)
    print(f"[xG] nettoyage : {matchs} match(s) avec un xG 0 / 0 retiré(s) dans {fichiers} fichier(s) jour, "
          f"{len(dossiers)} dossier(s) de stats recalculé(s)")
    return {"matchs": matchs, "fichiers": fichiers, "dossiers": sorted(dossiers), "championnats_modifies": any(d[0] == "championnats" for d in dossiers),
            "coupes_modifiees": any(d[0] == "coupes" for d in dossiers)}


# Postes FotMob publiés avant la correction du 30/12/2026 (PR 208) : `usualPlayingPositionId` était lu avec un cran de décalage
# (défenseur -> « gardien », milieu -> « défenseur », attaquant -> « milieu »). `postes_v` = 2 sur les matchs construits ou réparés depuis.
POSTES_V = 2
POSTES_CORRIGES_LE = "2026-12-30T17:36:00Z"   # mise en ligne : avant cette heure, un fichier n'a pu être écrit qu'avec l'ancienne lecture
POSTE_REEL = {"GOALKEEPER": "DEFENDER", "DEFENDER": "MIDFIELDER", "MIDFIELDER": "FORWARD", "FORWARD": "FORWARD"}


def _compo_fotmob(m: Dict[str, Any]) -> bool:
    """Compos construites par `_construire_compos_fotmob` (la Ligue 3 a ensuite les postes de la LFP : `compos_note`)."""
    j = m.get("players") or {}
    return bool(j) and "compos_note" not in m and all(str(i).startswith("fm-") for i in j)


def _postes_decales(m: Dict[str, Any], ecrit_le: str) -> bool:
    """Vrai si le match porte encore les postes décalés : fichier écrit avant la correction, ou plusieurs « gardiens » titulaires d'un côté."""
    if not _compo_fotmob(m) or m.get("postes_v") == POSTES_V:
        return False
    lu = m.get("lineups") or {}
    return ("" < ecrit_le < POSTES_CORRIGES_LE
            or any(sum(1 for t in lu.get(c) or [] if t.get("pos") == "GOALKEEPER") > 1 for c in ("home", "away")))


def _gardiens_surs(matchs: List[Dict[str, Any]], effectifs: Iterable[str] = ()) -> Set[str]:
    """Gardiens PROUVÉS : premier titulaire d'un onze complet, arrêts dans ses statistiques, ou poste de l'effectif FotMob du club."""
    out = set(effectifs)
    for m in matchs:
        if not _compo_fotmob(m):
            continue
        for c in ("home", "away"):
            tit = (m.get("lineups") or {}).get(c) or []
            if len(tit) == 11:
                out.add(tit[0].get("id"))
        out.update(i for i, p in m["players"].items() if (p.get("stats") or {}).get("saves"))
    return out


def reparer_postes_match(m: Dict[str, Any], gardiens: Set[str]) -> None:
    """Rend à chaque joueur son poste, et aux titulaires leur place dans la formation. Ne change ni statistique, ni ordre, ni identité."""
    for i, p in m["players"].items():
        pos = "GOALKEEPER" if i in gardiens else POSTE_REEL.get(p.get("pos") or "", p.get("pos") or "")
        p.update(pos=pos, pos_fr=uefa.POSITION_FR.get(pos, ""), poste_opta=_poste_opta(pos))
    lu = m.get("lineups") or {}
    for c in ("home", "away"):
        tit = lu.get(c) or []
        place = _placer_formation(len(tit), lu.get(f"{c}_formation") or "", c) or ligues.placer(
            [{"_abbr": m["players"][t["id"]]["poste_opta"]} for t in tit], c)
        for t, (x, y) in zip(tit, place):
            t.update(pos=m["players"][t["id"]]["pos"], x=x, y=y)
    m["postes_v"] = POSTES_V


def reparer_postes_donnees(donnees: str, famille: str = "tous", cibles: Optional[Set[str]] = None) -> Dict[str, Any]:
    """Répare les postes décalés des matchs FotMob déjà publiés, recalcule les notes internes des jours touchés (elles dépendent du poste)
    puis `stats.json`. Sans réseau, idempotent. Lancé au début de `enrichir_donnees`."""
    fams = ["championnats", "coupes", "internationales"] if famille == "tous" else [
        {"championnat": "championnats", "coupe": "coupes", "internationale": "internationales"}.get(famille, famille)]
    a_faire: List[Tuple[str, str, str, str, Dict[str, Any]]] = []
    tous: List[Dict[str, Any]] = []
    for fam in fams:
        racine = os.path.join(donnees, fam)
        for comp in sorted(os.listdir(racine)) if os.path.isdir(racine) else []:
            if (cibles and comp not in cibles) or not os.path.isdir(os.path.join(racine, comp)):
                continue
            for ed in sorted(os.listdir(os.path.join(racine, comp))):
                ed_dir = os.path.join(racine, comp, ed)
                for fn in sorted(os.listdir(ed_dir)) if os.path.isdir(ed_dir) else []:
                    if not re.match(r"^\d{4}-\d{2}-\d{2}\.json$", fn):
                        continue
                    doc = _lire_json(os.path.join(ed_dir, fn))
                    if not isinstance(doc, dict):
                        continue
                    ms = [m for c in (doc.get("competitions") or {}).values() if isinstance(c, dict) for m in c.get("matches") or []]
                    tous += [m for m in ms if _compo_fotmob(m)]
                    if any(_postes_decales(m, str(doc.get("last_updated") or "")) for m in ms):
                        a_faire.append((fam, comp, ed, os.path.join(ed_dir, fn), doc))
    matchs = 0
    dossiers: Set[Tuple[str, str, str]] = set()
    if a_faire:
        effectifs: Set[str] = set()
        rep = os.path.join(donnees, "championnats", "clubs")
        for fn in os.listdir(rep) if os.path.isdir(rep) else []:
            if fn.startswith("fm-") and fn.endswith(".json"):
                # `naissance` : joueur lu dans l'effectif FotMob (un joueur vu seulement en match a le poste, faux, de ce match)
                effectifs.update(j["id"] for j in (_lire_json(os.path.join(rep, fn)) or {}).get("effectif") or []
                                 if j.get("poste") == "GOALKEEPER" and j.get("naissance"))
        gardiens = _gardiens_surs(tous, effectifs)
        for fam, comp, ed, chemin, doc in a_faire:
            for c in (doc.get("competitions") or {}).values():
                ms = (c.get("matches") or []) if isinstance(c, dict) else []
                lot = [m for m in ms if _postes_decales(m, str(doc.get("last_updated") or ""))]
                for m in lot:
                    reparer_postes_match(m, gardiens)
                matchs += len(lot)
                if any(p.get("rating") is not None for m in lot for p in m["players"].values()):
                    c["notes"] = _recalculer_notes_liste(fam, ms, c.get("notes") if isinstance(c.get("notes"), dict) else None)
            _ecrire_json(chemin, doc)
            dossiers.add((fam, comp, ed))
        import stats_competition
        for fam, comp, ed in sorted(dossiers):
            ed_dir = os.path.join(donnees, fam, comp, ed)
            stats_competition.mettre_a_jour_dossier(
                ed_dir, comp, "ligue" if fam == "championnats" else "nat" if fam == "coupes" else "intl", ed, avec_journees=(fam == "championnats"),
                source=(_lire_json(os.path.join(ed_dir, "stats.json")) or {}).get("source") or "FotMob")
    print(f"[POSTES] {matchs} match(s) FotMob réparé(s) dans {len(a_faire)} fichier(s) jour, {len(dossiers)} dossier(s) de stats recalculé(s)")
    return {"matchs": matchs, "fichiers": len(a_faire), "championnats_modifies": any(d[0] == "championnats" for d in dossiers),
            "coupes_modifiees": any(d[0] == "coupes" for d in dossiers)}


def enrichir_donnees(
    donnees: str,
    famille: str = "tous",
    cibles_str: str = "",
    budget_min: float = 25.0,
    forcer: bool = False,
) -> Dict[str, Any]:
    debut = time.time()
    fin = debut + budget_min * 60.0
    fams = ["championnats", "coupes", "internationales"] if famille == "tous" else [
        {"championnat": "championnats", "coupe": "coupes", "internationale": "internationales"}.get(famille, famille)
    ]
    cibles = {c.strip() for c in cibles_str.split(",") if c.strip()} if cibles_str else None
    chemin_cache = os.path.join(donnees, "championnats", "enrichissement", "cache.json")
    cache = _lire_json(chemin_cache) or {"fixtures": {}, "essais": {}}
    auj = dt.datetime.now(dt.timezone.utc).date().isoformat()

    # xG 0 / 0 déjà publiés : retirés d'abord (sans réseau) ; ces matchs sont ensuite retentés comme les autres (besoin « xg »)
    nett = nettoyer_xg_donnees(donnees, famille, cibles)
    rep = reparer_postes_donnees(donnees, famille, cibles)

    dossiers: List[Tuple[str, str, str, str]] = []
    for f in fams:
        dossiers.extend(_fichiers_famille(donnees, f, cibles))

    # Recenser tous les fichiers contenant des matchs à traiter (priorité fl2 puis coupes, championnats, internationales)
    taches: List[Tuple[str, str, str, str, str]] = []
    for fam, comp, ed, ed_dir in dossiers:
        for fn in sorted(os.listdir(ed_dir), reverse=True):
            if not re.match(r"^\d{4}-\d{2}-\d{2}\.json$", fn):
                continue
            chemin = os.path.join(ed_dir, fn)
            doc = _lire_json(chemin)
            if not isinstance(doc, dict):
                continue
            bloc = (doc.get("competitions") or {}).get(comp)
            if not isinstance(bloc, dict):
                continue
            ms = bloc.get("matches") or []
            a_tenter = False
            for m in ms:
                bes = besoins_match(fam, comp, m)
                if not bes:
                    continue
                cle = f"{comp}|{m.get('match_id') or m.get('espn_id') or m.get('date') + '_' + (m.get('home_team') or {}).get('name', '')}"
                if _doit_tenter_selon_cache(cache, cle, bes, str(m.get("date") or ""), auj, forcer):
                    a_tenter = True
                    break
            if a_tenter:
                taches.append((fam, comp, ed, ed_dir, fn))

    taches.sort(key=lambda x: (0 if x[1] == "fl2" else 1 if x[0] == "coupes" else 2 if x[0] == "championnats" else 3, -int(x[4][:10].replace("-", ""))))

    print(f"[ENRICHIR] {len(taches)} fichier(s) jour à traiter (budget {budget_min} min)")
    traites = 0
    matchs_modifies = 0
    dossiers_modifies: Dict[Tuple[str, str, str, str], bool] = {}
    champ_mod = bool(nett["championnats_modifies"] or rep["championnats_modifies"])   # déclenche aussi la mise à jour des fiches (cumuls d'xG)
    coupes_mod = bool(nett["coupes_modifiees"] or rep["coupes_modifiees"])
    arret_sources = False

    for idx_t, (fam, comp, ed, ed_dir, fn) in enumerate(taches):
        if time.time() > fin:
            print(f"[ENRICHIR] Budget de {budget_min} min atteint ({traites}/{len(taches)} fichiers)")
            break
        if all(v >= MAX_ERREURS_SUITES for v in _ERREURS_SUITES.values()):
            print("[ENRICHIR] Toutes les sources en erreur ; arrêt propre")
            arret_sources = True
            break
        chemin = os.path.join(ed_dir, fn)
        doc = _lire_json(chemin)
        if not isinstance(doc, dict):
            continue
        bloc = (doc.get("competitions") or {}).get(comp)
        if not isinstance(bloc, dict):
            continue
        ms = bloc.get("matches") or []
        bilan = enrichir_matchs_jour(fam, comp, ms, saison=ed, donnees=donnees, bloc=bloc, forcer=forcer, cache=cache)
        traites += 1
        matchs_modifies += bilan["modifies"]
        avant_ecrit = _ecrire_json(chemin, doc)
        if bilan["modifies"] or avant_ecrit:
            dossiers_modifies[(fam, comp, ed, ed_dir)] = True
            if fam == "championnats":
                champ_mod = True
            elif fam == "coupes":
                coupes_mod = True
        if traites % 20 == 0:
            cache["maj"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            _ecrire_json(chemin_cache, cache)
        print(f"[ENRICHIR] ({idx_t + 1}/{len(taches)}) {fam}/{comp}/{ed}/{fn} : "
              f"{bilan['modifies']}/{bilan['traites']} match(s) enrichi(s)")

    # Mettre à jour stats.json des dossiers modifiés
    if dossiers_modifies:
        import stats_competition
        for (fam, comp, ed, ed_dir) in sorted(dossiers_modifies):
            fam_sc = "ligue" if fam == "championnats" else "nat" if fam == "coupes" else "intl"
            stats_competition.mettre_a_jour_dossier(
                ed_dir, comp, fam_sc, ed,
                avec_journees=(fam == "championnats"),
                source="ESPN / FotMob / LFP / 365Scores",
            )
    if coupes_mod:
        try:
            import coupes_nationales
            coupes_nationales.ecrire_index_racine(donnees)
        except Exception:
            pass

    cache["maj"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _ecrire_json(chemin_cache, cache)
    restants = 0 if arret_sources else max(0, len(taches) - traites)
    print(f"[ENRICHIR] Bilan : {traites} fichier(s), {matchs_modifies} match(s) modifiés, {restants} restant(s)")

    sortie = os.environ.get("GITHUB_OUTPUT")
    if sortie:
        with open(sortie, "a", encoding="utf-8") as f:
            f.write(f"traites={traites}\nrestants={restants}\nchampionnats_modifies={'true' if champ_mod else 'false'}\n")
    return {"traites": traites, "matchs_modifies": matchs_modifies, "restants": restants, "championnats_modifies": champ_mod}


def enrichir_soirees(
    dossier_soirees: str,
    du: str = "",
    au: str = "",
    cibles_str: str = "ucl,uel,uecl",
    budget_min: float = 10.0,
) -> Dict[str, Any]:
    debut = time.time()
    fin = debut + budget_min * 60.0
    cibles = {c.strip() for c in cibles_str.split(",") if c.strip()}
    fichiers = sorted(
        (fn for fn in os.listdir(dossier_soirees) if re.match(r"^\d{4}-\d{2}-\d{2}\.json$", fn)),
        reverse=True,
    ) if os.path.isdir(dossier_soirees) else []
    mod_s = 0
    traites = 0
    for fn in fichiers:
        d_s = fn[:10]
        if (du and d_s < du) or (au and d_s > au):
            continue
        if time.time() > fin:
            break
        chemin = os.path.join(dossier_soirees, fn)
        doc = _lire_json(chemin)
        if not isinstance(doc, dict):
            continue
        mod = False
        for k, comp in (doc.get("competitions") or {}).items():
            if k not in cibles:
                continue
            for m in comp.get("matches") or []:
                if not m.get("finished") or _a_vrai_xg(m):
                    continue
                if time.time() > fin:
                    break
                r = ajouter_xg_soiree(k, m)
                traites += 1
                if r == "ok":
                    mod = True
        if mod and _ecrire_json(chemin, doc):
            mod_s += 1
    print(f"[SOIREES] {traites} match(s) vérifiés, {mod_s} soirée(s) modifiée(s)")
    return {"traites": traites, "soirees_modifiees": mod_s}


# ------------------------------------------------------------------------------
# Suite de tests unitaires hors ligne (--test)
# ------------------------------------------------------------------------------
def _test() -> None:
    import tempfile

    # 1. Rapprochement équipes bilingue + Saint/St. + score strict
    m_test = {
        "date": "2026-12-12",
        "home_team": {"name": "Pau", "score": 3},
        "away_team": {"name": "St. Étienne", "score": 3},
    }
    cat = [
        {"id": "1", "date": "2026-12-12", "h": "Pau", "a": "Saint-Étienne", "hs": 3, "as": 3},
        {"id": "2", "date": "2026-12-12", "h": "Pau", "a": "Saint-Étienne", "hs": 1, "as": 0},
    ]
    assert (_trouver_match(m_test, cat) or {}).get("id") == "1"
    # Ambiguïté rejetée
    cat_amb = [
        {"id": "1", "date": "2026-12-12", "h": "Pau", "a": "Saint-Étienne", "hs": 3, "as": 3},
        {"id": "2", "date": "2026-12-12", "h": "Pau FC", "a": "AS Saint-Étienne", "hs": 3, "as": 3},
    ]
    assert _trouver_match(m_test, cat_amb) is None

    # Bilingue sélection (Espagne / Argentine)
    m_intl = {
        "date": "2026-07-19",
        "home_team": {"name": "Espagne", "country": "ESP", "score": 1},
        "away_team": {"name": "Argentine", "country": "ARG", "score": 0},
    }
    cat_intl = [{"id": "99", "date": "2026-07-19", "h": "Spain", "a": "Argentina", "hs": 1, "as": 0}]
    assert (_trouver_match(m_intl, cat_intl) or {}).get("id") == "99"

    # 2. Polarité inversée corner FotMob ltc + exclusion free kick lost
    m_c = {"home_team": {"name": "Pau"}, "away_team": {"name": "Saint-Étienne"}}
    content_c = {"lineup": {"homeTeam": {"id": 6355}, "awayTeam": {"id": 9853}}, "shotmap": {"shots": []}}
    ltc_c = [
        {"IncidentCode": "corner", "Elapsed": 10, "ElapsedPlus": -1, "HometeamEvent": True,
         "Description": "Corner, Saint-Etienne. Conceded by Brice Maubleu."},
        {"IncidentCode": "corner", "Elapsed": 15, "ElapsedPlus": -1, "HometeamEvent": False,
         "Description": "Corner, Pau. Conceded by player."},
        {"IncidentCode": "free kick lost", "Elapsed": 20, "ElapsedPlus": -1, "HometeamEvent": True, "Description": ""},
        {"IncidentCode": "free kick won", "Elapsed": 22, "ElapsedPlus": -1, "HometeamEvent": True, "Description": ""},
        {"IncidentCode": "offside", "Elapsed": 25, "ElapsedPlus": -1, "HometeamEvent": False, "Description": ""},
    ]
    acts_c = _actions_momentum_fm(m_c, content_c, ltc_c)
    corners = [a for a in acts_c if a["type"] == "CORNER"]
    assert len(corners) == 2 and corners[0]["team"] == "away" and corners[1]["team"] == "home", corners
    assert len([a for a in acts_c if a["type"] == "FREE_KICK"]) == 1   # free kick lost ignoré !
    assert not _momentum_valide(acts_c)   # < 25 actions -> aucun faux momentum (ex. cdf)

    # 3. FotMob complet -> notes 100% internes (JAMAIS copie de rating_title), momentum interne (JAMAIS copie de content.momentum)
    def make_player_entry(pid, name, num, side, pos, mins=90):
        return {
            "id": pid, "name": name, "short": name.split()[-1], "number": str(num), "team": side,
            "pos": pos, "pos_fr": uefa.POSITION_FR[pos], "poste_opta": _poste_opta(pos),
            "nationality": "France", "flag": "fr", "age": 25, "photo": "", "captain": False, "potm": False,
            "starter": True, "subbed_in": None, "subbed_in_minute": None, "subbed_out": None, "subbed_out_minute": None,
            "minutes": mins, "stats": {"minutes_played_official": mins}, "rating": None, "factors": [],
        }

    players = {}
    fm_ps = {}
    for i in range(11):
        side = "home"
        pos = "GOALKEEPER" if i == 0 else "DEFENDER" if i < 5 else "MIDFIELDER" if i < 8 else "FORWARD"
        pid = f"espn-h{i}"
        players[pid] = make_player_entry(pid, f"Joueur H{i}", i + 1, side, pos)
        fm_ps[str(100 + i)] = {
            "id": 100 + i, "name": f"Joueur H{i}", "teamId": 1, "shirtNumber": str(i + 1),
            "isGoalkeeper": (i == 0), "positionId": 11 if i == 0 else 50,
            "stats": [{"stats": {
                "rating_title": {"key": "rating_title", "stat": {"value": 9.9}},   # piège : ne doit PAS être copié
                "minutes_played": {"key": "minutes_played", "stat": {"value": 90}},
                "saves": {"key": "saves", "stat": {"value": 4 if i == 0 else 0}},
                "goals_conceded": {"key": "goals_conceded", "stat": {"value": 0}},
                "total_shots": {"key": "total_shots", "stat": {"value": i % 3}},
                "ShotsOnTarget": {"key": "ShotsOnTarget", "stat": {"value": 1 if i == 10 else 0}},
                "chances_created": {"key": "chances_created", "stat": {"value": 2 if i > 5 else 0}},
                "accurate_passes": {"key": "accurate_passes", "stat": {"value": 30 + i, "total": 35 + i}},
                "long_balls_accurate": {"key": "long_balls_accurate", "stat": {"value": 4, "total": 6}},
                "recoveries": {"key": "recoveries", "stat": {"value": 5}},
                "dribbles_succeeded": {"key": "dribbles_succeeded", "stat": {"value": 2, "total": 3}},
                "duel_won": {"key": "duel_won", "stat": {"value": 4}},
                "duel_lost": {"key": "duel_lost", "stat": {"value": 2}},
                "goals": {"key": "goals", "stat": {"value": 1 if i == 10 else 0}},
            }}],
        }
    for i in range(11):
        side = "away"
        pos = "GOALKEEPER" if i == 0 else "DEFENDER" if i < 5 else "MIDFIELDER" if i < 8 else "FORWARD"
        pid = f"espn-a{i}"
        players[pid] = make_player_entry(pid, f"Joueur A{i}", i + 1, side, pos)
        fm_ps[str(200 + i)] = {
            "id": 200 + i, "name": f"Joueur A{i}", "teamId": 2, "shirtNumber": str(i + 1),
            "isGoalkeeper": (i == 0), "positionId": 11 if i == 0 else 50,
            "stats": [{"stats": {
                "rating_title": {"key": "rating_title", "stat": {"value": 3.1}},   # piège !
                "minutes_played": {"key": "minutes_played", "stat": {"value": 90}},
                "saves": {"key": "saves", "stat": {"value": 2 if i == 0 else 0}},
                "goals_conceded": {"key": "goals_conceded", "stat": {"value": 1}},
                "accurate_passes": {"key": "accurate_passes", "stat": {"value": 20 + i, "total": 28 + i}},
                "recoveries": {"key": "recoveries", "stat": {"value": 3}},
            }}],
        }

    shots_fake = [{"min": k * 3 + 1, "teamId": 1 if k % 2 == 0 else 2, "eventType": "AttemptSaved", "period": "FirstHalf"} for k in range(15)]
    ltc_fake = [{"IncidentCode": "corner" if k % 3 == 0 else "free kick won", "Elapsed": k * 3 + 2, "ElapsedPlus": -1,
                 "HometeamEvent": (k % 2 == 0), "Description": "Corner, Pau. Conceded by X."} for k in range(20)]
    m_fm = {
        "match_id": "espn-t1", "date": "2026-12-12", "finished": True, "flux": "reduit",
        "home_team": {"name": "Pau", "score": 1}, "away_team": {"name": "Saint-Étienne", "score": 0},
        "goals": [{"minute": "30'", "scorer": "Joueur H10", "team": "home", "base_minute": 30, "phase": "FIRST_HALF"}],
        "lineups": {"home": [{"id": f"espn-h{i}", "rating": None} for i in range(11)],
                    "away": [{"id": f"espn-a{i}", "rating": None} for i in range(11)],
                    "home_subs": [], "away_subs": []},
        "players": players,
        # Faux xG 0.0 / 0.0 ESPN à écraser
        "stats": {"all": [{"key": "xg", "label": "Buts attendus (xG)", "home": 0.0, "away": 0.0}], "1st": [], "2nd": []},
        "momentum": [],
    }
    detail_fm = {
        "pageProps": {"content": {
            "lineup": {"homeTeam": {"id": 1}, "awayTeam": {"id": 2}},
            "playerStats": fm_ps,
            "shotmap": {"shots": shots_fake},
            "momentum": {"main": {"data": [{"minute": 1, "value": 99}]}},   # piège : ignoré !
            "stats": {"Periods": {
                "All": {"stats": [{"key": "top", "stats": [
                    {"key": "expected_goals", "stats": ["1.45", "0.62"]},
                    {"key": "expected_goals_on_target", "stats": ["1.80", "0.40"]},
                ]}]},
                "FirstHalf": {"stats": [{"key": "top", "stats": [
                    {"key": "BallPossesion", "stats": [55, 45]},
                    {"key": "expected_goals", "stats": ["0.90", "0.20"]},   # piège : JAMAIS dans 1st
                    {"key": "total_shots", "stats": [8, 4]},
                ]}]},
                "SecondHalf": {"stats": [{"key": "top", "stats": [
                    {"key": "total_shots", "stats": [7, 5]},
                ]}]},
            }},
        }},
        "ltc": ltc_fake,
    }
    mod, nj = _appliquer_fotmob(m_fm, detail_fm, "fl2")
    assert mod and nj
    _recalculer_notes_liste("championnats", [m_fm])
    assert all(p["rating"] is not None for p in m_fm["players"].values())
    assert all(p["rating"] != 9.9 and p["rating"] != 3.1 for p in m_fm["players"].values()), "Pas de copie des notes FotMob !"
    assert m_fm["players"]["espn-h10"]["factors"], "Facteurs explicatifs générés"
    assert m_fm["momentum"] and m_fm["momentum"][0]["value"] != 99, "Momentum interne calculé (non copié)"
    assert m_fm.get("flux") is None, "flux: reduit supprimé après notes + momentum internes"
    assert m_fm["xg_source"] == SOURCE_FOTMOB
    xg_all = [s for s in m_fm["stats"]["all"] if s["key"] == "xg"]
    assert len(xg_all) == 1 and xg_all[0]["home"] == 1.45 and xg_all[0]["away"] == 0.62
    assert all(s["key"] not in XG_CLES_SET for s in m_fm["stats"]["1st"]), "Aucun xG en 1re mi-temps !"
    assert all(s["key"] not in XG_CLES_SET for s in m_fm["stats"]["2nd"]), "Aucun xG en 2e mi-temps !"

    # 4. Construction d'un match sans `players` (type cdf 32es) + exclusion momentum si ltc vide
    m_cdf = {
        "match_id": "espn-cdf1", "date": "2026-03-01", "finished": True, "flux": "reduit",
        "home_team": {"name": "Lens", "score": 3}, "away_team": {"name": "Nice", "score": 1},
        "players": {}, "lineups": {}, "stats": {"all": [], "1st": [], "2nd": []}, "momentum": [],
    }
    det_cdf = {
        "pageProps": {"content": {
            "lineup": {
                "homeTeam": {"id": 10, "formation": "3-4-2-1", "coach": {"name": "Will Still"},
                             "starters": [{"id": 500 + i, "name": f"Lens {i}", "shirtNumber": i + 1, "positionId": 11 if i == 0 else 50} for i in range(11)],
                             "subs": []},
                "awayTeam": {"id": 20, "formation": "4-3-3",
                             "starters": [{"id": 600 + i, "name": f"Nice {i}", "shirtNumber": i + 1, "positionId": 11 if i == 0 else 50} for i in range(11)],
                             "subs": []},
            },
            "playerStats": {
                str(500 + i): {"id": 500 + i, "name": f"Lens {i}", "teamId": 10, "shirtNumber": i + 1, "isGoalkeeper": i == 0,
                               "stats": [{"stats": {"minutes_played": {"key": "minutes_played", "stat": {"value": 90}}}}]}
                for i in range(11)
            } | {
                str(600 + i): {"id": 600 + i, "name": f"Nice {i}", "teamId": 20, "shirtNumber": i + 1, "isGoalkeeper": i == 0,
                               "stats": [{"stats": {"minutes_played": {"key": "minutes_played", "stat": {"value": 90}}}}]}
                for i in range(11)
            },
            "matchFacts": {"events": {"events": [
                {"type": "Goal", "time": 25, "isHome": True, "player": {"id": 510, "name": "Lens 10"}},
            ]}},
            "shotmap": {"shots": []},
            "stats": {"Periods": {"All": {"stats": [{"key": "top", "stats": [{"key": "BallPossesion", "stats": [52, 48]}]}]},
                                  "FirstHalf": {"stats": []}, "SecondHalf": {"stats": []}}},
        }},
        "ltc": [{"IncidentCode": "lineup", "Elapsed": 0}],
    }
    mod_cdf, nj_cdf = _appliquer_fotmob(m_cdf, det_cdf, "cdf")
    assert mod_cdf and nj_cdf and len(m_cdf["players"]) == 22
    assert len(m_cdf["lineups"]["home"]) == 11 and m_cdf["lineups"]["home_coach"] == "Will Still"
    assert not m_cdf["momentum"] and m_cdf["flux"] == "reduit"   # pas de momentum -> flux reduit gardé

    # 5. LFP mapping + 365Scores stats parsing
    lfp_st = _lfp_parse_player_stats({
        "minutesPlayed": 90, "playedMatch": True, "rating": 8.7,
        "stats": {"ontarget_scoring_att": 2, "total_scoring_att": 4, "ontarget_att_assist": 3, "accurate_pass": 40, "total_pass": 48},
    })
    assert lfp_st["attempts"] == 4 and lfp_st["key_passes"] == 3 and lfp_st["passes_accuracy"] == 83
    s365_p = _s365_parse_player_stats({
        "stats": [
            {"type": 30, "value": "82'"},
            {"type": 19, "value": "34/40 (85%)"},
            {"type": 53, "value": "4/6 (67%)"},
            {"type": 76, "value": "0.42"},
            {"type": 46, "value": "3"},
        ]
    })
    assert s365_p["minutes_played_official"] == 82 and s365_p["passes_completed"] == 34
    assert s365_p["passes_short_completed"] == 30 and s365_p["xg"] == 0.42 and s365_p["key_passes"] == 3

    # 6. Cache cooldown : récent réessayé lendemain, vieux sauté
    c = {"essais": {"fl2|x": {"date_essai": "2026-12-12", "trouve": False, "besoins_vus": ["xg"]}}}
    assert _doit_tenter_selon_cache(c, "fl2|x", {"xg"}, "2026-12-11", "2026-12-13", False)
    assert not _doit_tenter_selon_cache(c, "fl2|x", {"xg"}, "2026-11-01", "2026-12-13", False)
    assert _doit_tenter_selon_cache(c, "fl2|x", {"xg", "notes"}, "2026-11-01", "2026-12-13", False)

    # 7. $GITHUB_OUTPUT & enrichir_donnees sans réseau (cache vide sur dossier vide)
    with tempfile.TemporaryDirectory() as d:
        out_f = os.path.join(d, "gh_out.txt")
        ancien = os.environ.get("GITHUB_OUTPUT")
        os.environ["GITHUB_OUTPUT"] = out_f
        try:
            r = enrichir_donnees(d, "tous", "", 1.0, False)
            assert r == {"traites": 0, "matchs_modifies": 0, "restants": 0, "championnats_modifies": False}
            txt = open(out_f, encoding="utf-8").read()
            assert "traites=0" in txt and "restants=0" in txt and "championnats_modifies=false" in txt
        finally:
            if ancien is None:
                os.environ.pop("GITHUB_OUTPUT", None)
            else:
                os.environ["GITHUB_OUTPUT"] = ancien

    # 8. Nouvelles compétitions + flux FotMob primaire (`mar`, `fm-123` sans `espn_id`) -> 365Scores -> notes internes
    for k_ch in ("bl2", "sb", "ll2", "col", "ecu", "uru", "crc", "hon", "gua", "rsa", "ksa", "jpn", "mar", "alg", "tun", "nzl", "uae", "qat"):
        assert k_ch in COMPETITIONS["championnats"], k_ch
    for k_cp in ("fac", "dfb", "cit", "cdr"):
        assert k_cp in COMPETITIONS["coupes"], k_cp

    m_mar = {
        "match_id": "fm-123", "fm_id": "123", "date": "2026-12-12", "finished": True, "flux": "reduit",
        "home_team": {"name": "Wydad", "score": 2}, "away_team": {"name": "Raja", "score": 1},
        "players": {}, "lineups": {}, "stats": {"all": [], "1st": [], "2nd": []}, "momentum": [],
    }
    cont_mar = {
        "lineup": {
            "homeTeam": {"id": 101, "starters": [{"id": 700 + i, "name": f"Wydad {i}", "shirtNumber": i + 1, "positionId": 11 if i == 0 else 50} for i in range(11)], "subs": []},
            "awayTeam": {"id": 202, "starters": [{"id": 800 + i, "name": f"Raja {i}", "shirtNumber": i + 1, "positionId": 11 if i == 0 else 50} for i in range(11)], "subs": []},
        },
        "playerStats": {},
        "matchFacts": {"events": {"events": [
            {"type": "Goal", "time": 20, "isHome": True, "player": {"id": 710, "name": "Wydad 10"}},
            {"type": "Goal", "time": 55, "isHome": False, "player": {"id": 810, "name": "Raja 10"}},
            {"type": "Goal", "time": 75, "isHome": True, "player": {"id": 709, "name": "Wydad 9"}},
        ]}},
    }
    assert _construire_compos_fotmob(m_mar, cont_mar)
    assert len(m_mar["players"]) == 22 and "fm-700" in m_mar["players"]
    # Postes FotMob : `usualPlayingPositionId` va de 0 (gardien) à 3 (attaquant), un défenseur (1) n'est pas un gardien
    assert [_pos_depuis_id(35, False, u) for u in range(4)] == ["GOALKEEPER", "DEFENDER", "MIDFIELDER", "FORWARD"]
    assert [_pos_depuis_id(v, False) for v in (11, 35, 64, 105)] == ["GOALKEEPER", "DEFENDER", "MIDFIELDER", "FORWARD"]
    pl_dom, pl_ext = _placer_formation(11, "4-2-3-1", "home"), _placer_formation(11, "4-2-3-1", "away")
    assert pl_dom[0] == (50.0, 6.2) and pl_dom[1] == (15.0, 15.0) and pl_dom[4] == (85.0, 15.0) and pl_dom[10] == (50.0, 45.0)
    assert pl_ext == [(round(100 - x, 1), round(100 - y, 1)) for x, y in pl_dom]
    assert _placer_formation(11, "", "home") is None and _placer_formation(11, "4-4-3", "home") is None
    assert besoins_match("championnats", "mar", m_mar) == {"notes", "mi_temps", "xg"}
    assert _source_notes_intl(m_mar) == "fotmob"

    fake_members = [{"id": 7000 + i, "name": f"Wydad {i}"} for i in range(11)] + [{"id": 8000 + i, "name": f"Raja {i}"} for i in range(11)]
    fake_game = {
        "game": {
            "homeCompetitor": {
                "id": 1,
                "lineups": {"members": [
                    {"id": 7000 + i, "jerseyNumber": i + 1, "stats": [
                        {"type": 30, "value": "90"}, {"type": 19, "value": "25/30 (83%)"},
                        {"type": 27, "value": "1" if i in (9, 10) else "0"}, {"type": 46, "value": "2"},
                    ]} for i in range(11)
                ]},
            },
            "awayCompetitor": {
                "id": 2,
                "lineups": {"members": [
                    {"id": 8000 + i, "jerseyNumber": i + 1, "stats": [
                        {"type": 30, "value": "90"}, {"type": 19, "value": "20/28 (71%)"},
                        {"type": 27, "value": "1" if i == 10 else "0"},
                    ]} for i in range(11)
                ]},
            },
            "members": fake_members,
        }
    }
    fake_stats_all = {"statistics": [
        {"id": 10, "competitorId": 1, "value": "56%"}, {"id": 10, "competitorId": 2, "value": "44%"},
        {"id": 76, "competitorId": 1, "value": "1.65"}, {"id": 76, "competitorId": 2, "value": "0.85"},
    ]}
    fake_stats_ht = {"statistics": [{"id": 3, "competitorId": 1, "value": "6"}, {"id": 3, "competitorId": 2, "value": "3"}]}

    global _s365_get
    ancien_s365_get = _s365_get

    def _fake_s365_get(url: str) -> Optional[Dict[str, Any]]:
        if "/web/games/results/" in url:
            return {"games": [{
                "id": 999123, "startTime": "2026-12-12T18:00:00Z",
                "homeCompetitor": {"id": 1, "name": "Wydad", "symbolicName": "WAC", "score": 2},
                "awayCompetitor": {"id": 2, "name": "Raja", "symbolicName": "RCA", "score": 1},
            }]}
        if "/web/game/?" in url:
            return fake_game
        if "/web/game/stats/" in url and "filterId=" in url:
            return fake_stats_ht
        if "/web/game/stats/" in url:
            return fake_stats_all
        return None

    _S365_FIXTURES_MEM.pop(557, None)
    _s365_get = _fake_s365_get
    try:
        bloc_mar: Dict[str, Any] = {"matches": [m_mar]}
        cache_mar: Dict[str, Any] = {"fixtures": {}, "essais": {}}
        bilan_mar = enrichir_matchs_jour("championnat", "mar", [m_mar], saison="2026-2027", bloc=bloc_mar, cache=cache_mar)
        assert bilan_mar == {"traites": 1, "modifies": 1}, bilan_mar
        assert m_mar["notes_source"] == SOURCE_365
        assert m_mar["xg_source"] == SOURCE_365
        assert m_mar["flux"] == "reduit"   # pas de momentum -> flux reduit conservé
        assert m_mar["stats"]["1st"] and m_mar["stats"]["2nd"]
        assert all(p["rating"] is not None for p in m_mar["players"].values())
        assert bloc_mar.get("notes")
        assert besoins_match("championnats", "mar", m_mar) == set()
        assert "mar|fm-123" in cache_mar["essais"]

        # Préservation d'une notes_source FotMob existante lors d'un passage 365Scores pour xG
        m_bl2 = {
            "match_id": "espn-bl2", "date": "2026-12-12", "finished": True, "flux": "reduit",
            "notes_source": SOURCE_FOTMOB,
            "home_team": {"name": "Wydad", "score": 2}, "away_team": {"name": "Raja", "score": 1},
            "players": {"p1": {"id": "p1", "name": "Wydad 0", "number": "1", "team": "home", "minutes": 90, "stats": {}, "rating": None}},
            "stats": {"all": [], "1st": [], "2nd": []}, "momentum": [],
        }
        _appliquer_365scores(m_bl2, "999123", avec_mi_temps=True)
        assert m_bl2["notes_source"] == SOURCE_FOTMOB
        assert _a_vrai_xg(m_bl2)
    finally:
        _s365_get = ancien_s365_get
        _S365_FIXTURES_MEM.pop(557, None)

    # --- xG 0 / 0 = absent (ESPN : Opta ne couvre pas le match) : jamais une valeur, un seul côté à 0 reste valide
    nuls = {"expectedGoals": 0.0, "expectedGoalsOnTarget": 0.0, "expectedAssists": 0.0, "totalShots": 9.0}
    cles = lambda lignes: {r["key"] for r in lignes}
    assert not (cles(ligues.construire_stats(nuls, dict(nuls))) & ligues.XG_CLES) and "attempts" in cles(ligues.construire_stats(nuls, dict(nuls)))
    assert {"xg", "xgot"} <= cles(ligues.construire_stats(dict(nuls, expectedGoals=0.8, expectedGoalsOnTarget=0.3), nuls))   # un seul côté nul
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        ed = os.path.join(tmp, "championnats", "ecu", "2026")
        os.makedirs(ed)

        def mxg(i, h, a):
            return {"match_id": i, "date": "2026-11-29", "finished": True, "home_team": {"name": "A", "score": 1}, "away_team": {"name": "B", "score": 0},
                    "stats": {"all": [{"key": "attempts", "home": 9, "away": 4}, {"key": "xg", "home": h, "away": a}, {"key": "xgot", "home": h, "away": a}],
                              "1st": [], "2nd": []}, "xg_source": "ESPN (Opta)", "xg_note": "x"}
        _ecrire_json(os.path.join(ed, "2026-11-29.json"), {"competitions": {"ecu": {"matches": [mxg("a", 0.0, 0.0), mxg("b", 0.0, 0.6), mxg("c", 1.1, 0.2)]}}})
        r = nettoyer_xg_donnees(tmp)
        assert r["matchs"] == 1 and r["fichiers"] == 1 and r["championnats_modifies"]
        ms_ = {m["match_id"]: m for m in _lire_json(os.path.join(ed, "2026-11-29.json"))["competitions"]["ecu"]["matches"]}
        assert not (cles(ms_["a"]["stats"]["all"]) & ligues.XG_CLES) and ms_["a"]["xg_statut"] == "absent" and "xg_source" not in ms_["a"] and "xg_note" not in ms_["a"]
        assert ms_["b"] == mxg("b", 0.0, 0.6) and ms_["c"] == mxg("c", 1.1, 0.2)
        assert "xg" in besoins_match("championnats", "ecu", ms_["a"]) and not _a_vrai_xg(ms_["a"])    # un vrai xG d'une autre source peut le remplacer
        assert _injecter_xg(ms_["a"], [{"key": "xg", "home": 0.9, "away": 0.1}], SOURCE_FOTMOB) and ms_["a"]["xg_source"] == SOURCE_FOTMOB and "xg_statut" not in ms_["a"]
        assert nettoyer_xg_donnees(tmp)["matchs"] == 0 and os.path.exists(os.path.join(ed, "stats.json"))   # idempotent ; stats.json recalculé

    # Réparation des postes FotMob décalés : onze complet, remplaçants (gardien connu / attaquant), idempotence, match récent intact
    def _faux(mid: str) -> Dict[str, Any]:
        pos = ["GOALKEEPER"] * 5 + ["DEFENDER"] * 3 + ["MIDFIELDER"] * 3
        j = {f"fm-{i}": {"id": f"fm-{i}", "pos": pos[i], "team": "home", "starter": True, "stats": {}, "minutes": 90, "rating": None} for i in range(11)}
        j["fm-50"] = {"id": "fm-50", "pos": "MIDFIELDER", "team": "home", "starter": False, "stats": {}, "minutes": 5, "rating": None}
        j["fm-51"] = {"id": "fm-51", "pos": "MIDFIELDER", "team": "home", "starter": False, "stats": {"saves": 2}, "minutes": 30, "rating": None}
        return {"match_id": mid, "players": j, "lineups": {"home": [{"id": f"fm-{i}", "pos": pos[i], "x": 0, "y": 0} for i in range(11)], "away": [],
                                                           "home_formation": "4-3-3", "away_formation": ""}}
    with tempfile.TemporaryDirectory() as tmp:
        ed = os.path.join(tmp, "championnats", "uae", "2026-27")
        ch = os.path.join(ed, "2026-12-29.json")
        _ecrire_json(ch, {"last_updated": "2026-12-29T22:00:00Z", "competitions": {"uae": {"matches": [_faux("a")]}}})
        assert reparer_postes_donnees(tmp)["matchs"] == 1
        m_r = _lire_json(ch)["competitions"]["uae"]["matches"][0]
        assert [t["pos"][0] for t in m_r["lineups"]["home"]] == list("GDDDDMMMFFF"), m_r["lineups"]["home"]
        assert [m_r["players"][i]["pos"] for i in ("fm-50", "fm-51")] == ["FORWARD", "GOALKEEPER"]
        assert m_r["lineups"]["home"][0]["x"] == 50.0 and m_r["players"]["fm-1"]["pos_fr"] == uefa.POSITION_FR["DEFENDER"]
        assert reparer_postes_donnees(tmp)["matchs"] == 0
        sain = {"match_id": "b", "players": {"fm-1": {"pos": "DEFENDER"}}, "lineups": {"home": [{"id": "fm-1", "pos": "DEFENDER"}], "away": []}}
        assert not _postes_decales(sain, "2026-12-30T20:00:00Z") and _postes_decales(sain, "2026-12-29T20:00:00Z")
        assert not _postes_decales({**sain, "compos_note": "LFP"}, "2026-12-29T20:00:00Z")
    # Liste en cache : jamais réutilisée pour un match du jour même (fini après la lecture)
    lue = {"lu": "2026-12-29", "items": [{"id": "1"}]}
    assert _liste_fraiche(lue, {"2026-12-28"}, "2026-12-29") and not _liste_fraiche(lue, {"2026-12-28", "2026-12-29"}, "2026-12-29")
    assert not _liste_fraiche(lue, {"2026-12-28"}, "2026-12-30") and not _liste_fraiche(None, set(), "2026-12-29")
    print("[OK] enrichir_matchs : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Complète notes internes, momentum interne, mi-temps et xG")
    ap.add_argument("--test", action="store_true", help="tests unitaires hors ligne")
    ap.add_argument("--donnees", help="racine du dépôt donnees-football")
    ap.add_argument("--soirees", help="dossier soirees/ de coupes-europe")
    ap.add_argument("--famille", default="tous", choices=("tous", "championnats", "coupes", "internationales"))
    ap.add_argument("--cibles", default="", help="clés séparées par des virgules (ex. fl2,tdc,por)")
    ap.add_argument("--du", default="")
    ap.add_argument("--au", default="")
    ap.add_argument("--budget-min", type=float, default=25.0)
    ap.add_argument("--forcer", action="store_true")
    ap.add_argument("--nettoyer-xg", action="store_true",
                    help="sans réseau : retire seulement les xG 0 / 0 (= absents) de --donnees, recalcule stats.json, rien d'autre")
    ap.add_argument("--reparer-postes", action="store_true", help="sans réseau : répare seulement les postes décalés des compos FotMob de --donnees")
    args = ap.parse_args()
    if args.test:
        _test()
    elif args.reparer_postes and args.donnees:
        reparer_postes_donnees(args.donnees, args.famille, {c.strip() for c in args.cibles.split(",") if c.strip()} or None)
    elif args.nettoyer_xg and args.donnees:
        nettoyer_xg_donnees(args.donnees, args.famille, {c.strip() for c in args.cibles.split(",") if c.strip()} or None)
    elif args.donnees:
        enrichir_donnees(args.donnees, args.famille, args.cibles, args.budget_min, args.forcer)
        import interet
        interet.ecrire(args.donnees)   # un xG arrivé après coup donne sa note au match : jamais bloquant
    elif args.soirees:
        enrichir_soirees(args.soirees, args.du, args.au, args.cibles or "ucl,uel,uecl", args.budget_min)
    else:
        ap.print_help()
