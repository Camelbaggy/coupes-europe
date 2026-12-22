#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Accès HTTP commun (requêtes JSON ordinaires, avec reprises) et petits utilitaires."""

import gzip
import json
import os
import time
import unicodedata
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

HEADERS = {
    "User-Agent": "coupes-europe-dashboard/1.0 (+https://github.com/Camelbaggy/coupes-europe)",
    "Accept": "application/json",
}

_RAW_DIR: Optional[str] = None


def set_raw_dir(path: Optional[str]) -> None:
    """Si défini, chaque réponse JSON est aussi sauvegardée dans ce dossier (debug)."""
    global _RAW_DIR
    if path:
        os.makedirs(path, exist_ok=True)
    _RAW_DIR = path


def fetch_json_ex(url: str, retries: int = 3, raw_name: str = "") -> Tuple[Optional[Any], str]:
    """Comme `fetch_json`, mais distingue l'absence définitive de la panne : retourne (données, statut) avec
    statut = "ok" | "absent" (HTTP 400 / 404 : la ressource n'existe pas) | "erreur" (réseau, 5xx, JSON illisible)."""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
                if body[:2] == b"\x1f\x8b":
                    body = gzip.decompress(body)
                data = json.loads(body.decode("utf-8"))
            if _RAW_DIR and raw_name:
                with open(os.path.join(_RAW_DIR, raw_name), "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
            return data, "ok"
        except urllib.error.HTTPError as e:
            print(f"[WARN] HTTP {e.code} sur {url}")
            if e.code in (400, 404):
                return None, "absent"
        except Exception as e:
            print(f"[WARN] Erreur réseau sur {url} : {e}")
        time.sleep(2 ** attempt)
    return None, "erreur"


def fetch_json(url: str, retries: int = 3, raw_name: str = "") -> Optional[Any]:
    return fetch_json_ex(url, retries, raw_name)[0]


def normalize(name: str) -> str:
    txt = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return " ".join(txt.lower().replace(".", " ").split())


def fr(translations: Any, key: str, default: str = "") -> str:
    """Valeur française d'un champ `translations` UEFA ({"name": {"FR": ..., "EN": ...}})."""
    val = ((translations or {}).get(key) or {})
    if isinstance(val, dict):
        return val.get("FR") or val.get("EN") or default
    return val or default


def to_number(val: Any) -> Any:
    try:
        f = float(str(val).replace("%", "").strip())
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else round(f, 1)


# Code pays FIFA/UEFA -> code drapeau flagcdn.com (ISO 3166-1 ; sous-divisions pour le Royaume-Uni).
# Les 55 fédérations UEFA + les nationalités les plus fréquentes hors d'Europe.
FLAG_CODES = {
    "ALB": "al", "AND": "ad", "ARM": "am", "AUT": "at", "AZE": "az", "BLR": "by", "BEL": "be", "BIH": "ba",
    "BUL": "bg", "CRO": "hr", "CYP": "cy", "CZE": "cz", "DEN": "dk", "ENG": "gb-eng", "EST": "ee", "FRO": "fo",
    "FIN": "fi", "FRA": "fr", "GEO": "ge", "GER": "de", "GIB": "gi", "GRE": "gr", "HUN": "hu", "ISL": "is",
    "IRL": "ie", "ISR": "il", "ITA": "it", "KAZ": "kz", "KOS": "xk", "LVA": "lv", "LIE": "li", "LTU": "lt",
    "LUX": "lu", "MLT": "mt", "MDA": "md", "MNE": "me", "NED": "nl", "MKD": "mk", "NIR": "gb-nir", "NOR": "no",
    "POL": "pl", "POR": "pt", "ROU": "ro", "RUS": "ru", "SMR": "sm", "SCO": "gb-sct", "SRB": "rs", "SVK": "sk",
    "SVN": "si", "ESP": "es", "SWE": "se", "SUI": "ch", "TUR": "tr", "UKR": "ua", "WAL": "gb-wls", "MON": "mc",
    # Amériques
    "ARG": "ar", "BRA": "br", "URU": "uy", "PAR": "py", "CHI": "cl", "COL": "co", "ECU": "ec", "PER": "pe",
    "VEN": "ve", "BOL": "bo", "MEX": "mx", "USA": "us", "CAN": "ca", "JAM": "jm", "CRC": "cr", "HON": "hn",
    "PAN": "pa", "HAI": "ht", "SUR": "sr", "CUW": "cw", "GUA": "gt", "SLV": "sv", "TRI": "tt", "DOM": "do",
    "CUB": "cu", "GRN": "gd", "MTQ": "mq", "GLP": "gp", "GUF": "gf",
    # Afrique
    "MAR": "ma", "ALG": "dz", "TUN": "tn", "EGY": "eg", "LBY": "ly", "SEN": "sn", "CIV": "ci", "CMR": "cm",
    "NGA": "ng", "GHA": "gh", "MLI": "ml", "BFA": "bf", "GUI": "gn", "COD": "cd", "CGO": "cg", "GAB": "ga",
    "GAM": "gm", "CPV": "cv", "ZAM": "zm", "ZIM": "zw", "RSA": "za", "ANG": "ao", "MOZ": "mz", "KEN": "ke",
    "TOG": "tg", "BEN": "bj", "NIG": "ne", "GNB": "gw", "SLE": "sl", "LBR": "lr", "MTN": "mr", "MAD": "mg",
    "COM": "km", "CTA": "cf", "EQG": "gq", "BDI": "bi", "RWA": "rw", "TAN": "tz", "UGA": "ug", "ETH": "et",
    "SUD": "sd", "MWI": "mw", "NAM": "na", "BOT": "bw",
    # Asie / Océanie
    "JPN": "jp", "KOR": "kr", "CHN": "cn", "AUS": "au", "NZL": "nz", "IRN": "ir", "IRQ": "iq", "KSA": "sa",
    "QAT": "qa", "UAE": "ae", "UZB": "uz", "JOR": "jo", "SYR": "sy", "LBN": "lb", "PLE": "ps", "IND": "in",
    "IDN": "id", "THA": "th", "VIE": "vn", "PHI": "ph", "KGZ": "kg", "TJK": "tj", "TKM": "tm", "PAK": "pk",
    # Variantes de codes rencontrées
    "TGO": "tg", "NCL": "nc", "REU": "re", "MYT": "yt", "MRI": "mu", "CHA": "td", "DJI": "dj", "ERI": "er",
    "SSD": "ss", "SOM": "so", "LES": "ls", "SWZ": "sz", "SEY": "sc", "STP": "st", "GUY": "gy", "BRB": "bb",
    "LCA": "lc", "SKN": "kn", "ATG": "ag", "BLZ": "bz", "NCA": "ni", "ARU": "aw", "BER": "bm", "PUR": "pr",
    "FIJ": "fj", "PNG": "pg", "SOL": "sb", "TAH": "pf", "VAN": "vu",
}


# ------------------------------------------------------------------------------
# xG : un xG de 0,0 pour les DEUX équipes n'est jamais une valeur (décision du 22/12/2026)
# ------------------------------------------------------------------------------
# ESPN publie expectedGoals = 0.0 pour les deux équipes quand Opta ne couvre pas le match (même avec des tirs) : c'est
# l'ABSENCE de donnée, pas un résultat. Un seul côté à 0 reste une valeur valide. Règle partagée par la collecte (espn.py,
# ligues.py), les rattrapages et le nettoyage des données déjà publiées.
XG_CLES = ("xg", "xgot", "xg_sans_penalty", "xa")


def _valeur_nulle(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0


def xg_est_nul(lignes: Any) -> bool:
    """Vrai si la liste de stats d'équipe porte une ligne `xg` dont les DEUX valeurs sont nulles (= xG absent, pas une valeur)."""
    for s in lignes or []:
        if isinstance(s, dict) and s.get("key") == "xg":
            return _valeur_nulle(s.get("home")) and _valeur_nulle(s.get("away"))
    return False


def sans_faux_xg(lignes: Any) -> List[Dict[str, Any]]:
    """Lignes de stats d'équipe sans les clés xG si l'xG est 0 / 0 ; liste inchangée sinon (pour les agrégats lisant d'anciens fichiers)."""
    lignes = list(lignes or [])
    if not xg_est_nul(lignes):
        return lignes
    return [s for s in lignes if not (isinstance(s, dict) and s.get("key") in XG_CLES)]


def retirer_faux_xg(match: Dict[str, Any]) -> bool:
    """Retire d'un match publié l'xG 0 / 0 (clés xg / xgot / xg_sans_penalty / xa de `stats`, `xg_source`, `xg_note`) et pose
    `xg_statut: "absent"` ; `xg_essai` est conservé, à défaut posé à la date du match (le rattrapage retente alors UNE fois, puis
    l'essai du jour rend l'absence définitive). `xg_espn_id` / `xg_espn_ligue` (preuve du rapprochement ESPN) sont gardés. Ne touche à
    rien d'autre (les xG des joueurs sont gardés : une valeur nulle n'y est jamais stockée). Déterministe, sans réseau, idempotent :
    renvoie vrai seulement si le match a été modifié."""
    stats = match.get("stats")
    if not isinstance(stats, dict) or not xg_est_nul(stats.get("all")):
        return False
    for periode in ("all", "1st", "2nd"):
        if isinstance(stats.get(periode), list):
            stats[periode] = [s for s in stats[periode] if not (isinstance(s, dict) and s.get("key") in XG_CLES)]
    for cle in ("xg_source", "xg_note"):
        match.pop(cle, None)
    match["xg_statut"] = "absent"
    if not match.get("xg_essai") and match.get("date"):
        match["xg_essai"] = match["date"]
    return True
