#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Outil offline de préparation, fusion incrémentale, validation et publication sur Release GitHub des tables Transfermarkt
au format exact attendu par `transfermarkt.py` et `transfermarkt_matchs.py`.

Sources acceptées en entrée (toutes optionnelles hors `--base-cc0` ou au moins une source) :
- `--base-cc0 DIR` : tables CSV compressées existantes (`players.csv.gz`, `player_valuations.csv.gz`, `transfers.csv.gz`,
  `appearances.csv.gz`, `clubs.csv.gz`, `competitions.csv.gz`, `games.csv.gz`, `game_events.csv.gz`, `game_lineups.csv.gz`,
  optionnellement `player_titles.csv.gz`) ;
- `--dcaribou DIR` : sorties JSON lines (`.json` / `.jsonl` / `.json.gz`) des crawlers `dcaribou/transfermarkt-scraper`
  (`competitions`, `clubs`, `players`, `games`, `game_lineups`, `appearances`, `transfers`, `market_values`) ;
- `--twoscraper DIR` : sorties JSON/CSV de `2scraper/transfermarkt-scraper` (`player`, `club-squad`, `transfers`,
  avec mapping strict de `fee_type` -> `transfer_type`).

Règle absolue : cet outil ne fait AUCUN scraping et ne contient AUCUN contournement anti-robot ou solveur CAPTCHA.
Il se borne à fusionner, dédoublonner par clé primaire, valider contre les régressions (> 10 % de perte), générer
`version.json`, et téléverser éventuellement les assets vers une Release GitHub (`gh release upload --clobber`).

    python tools/preparer_transfermarkt.py --test
    python tools/preparer_transfermarkt.py --base-cc0 /tmp/tm_cc0 --twoscraper /tmp/2s --sortie /tmp/tm_out
"""

import argparse
import csv
import gzip
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

TABLES_COLONNES: Dict[str, List[str]] = {
    "competitions": ["competition_id", "name", "country_name", "type"],
    "clubs": ["club_id", "name", "domestic_competition_id", "coach_name", "squad_size", "url"],
    "players": [
        "player_id", "name", "date_of_birth", "url", "image_url", "sub_position", "position", "foot",
        "height_in_cm", "contract_expiration_date", "current_club_id", "current_club_name",
        "city_of_birth", "country_of_birth", "international_caps", "international_goals",
        "market_value_in_eur", "highest_market_value_in_eur", "last_season",
    ],
    "player_valuations": ["player_id", "date", "market_value_in_eur"],
    "transfers": [
        "player_id", "transfer_date", "transfer_season", "from_club_id", "to_club_id",
        "from_club_name", "to_club_name", "transfer_fee", "market_value_in_eur", "transfer_type",
    ],
    "appearances": [
        "appearance_id", "game_id", "player_id", "player_club_id", "date", "competition_id",
        "player_name", "yellow_cards", "red_cards", "goals", "assists", "minutes_played",
    ],
    "games": [
        "game_id", "competition_id", "season", "round", "date", "home_club_id", "away_club_id",
        "home_club_goals", "away_club_goals", "home_club_name", "away_club_name",
        "home_club_formation", "away_club_formation", "stadium", "attendance", "referee", "url",
    ],
    "game_events": [
        "game_event_id", "date", "game_id", "player_id", "club_id", "type", "minute",
        "description", "player_in_id", "player_assist_id",
    ],
    "game_lineups": [
        "game_lineups_id", "game_id", "player_id", "club_id", "type", "player_name",
        "team_captain", "number", "position", "date",
    ],
    "player_titles": ["player_id", "season", "title", "club_name"],
}

CLES_PRIMAIRES: Dict[str, Tuple[str, ...]] = {
    "competitions": ("competition_id",),
    "clubs": ("club_id",),
    "players": ("player_id",),
    "player_valuations": ("player_id", "date"),
    "transfers": ("player_id", "transfer_date", "from_club_name", "to_club_name"),
    "appearances": ("game_id", "player_id"),
    "games": ("game_id",),
    "game_events": ("game_id", "player_id", "type", "minute", "description"),
    "game_lineups": ("game_id", "player_id", "club_id"),
    "player_titles": ("player_id", "season", "title", "club_name"),
}

TABLES_REQUISES = ("competitions", "clubs", "players", "player_valuations", "transfers", "appearances")

FEE_TYPE_MAP = {
    "loan": "pret",
    "return_from_loan": "fin_pret",
    "end_of_loan": "fin_pret",
    "free": "libre",
    "disclosed": "transfert",
}


def _id_depuis_href(href: Optional[str]) -> str:
    s = (href or "").strip().rstrip("/")
    if not s:
        return ""
    part = s.rsplit("/", 1)[-1].split("?", 1)[0]
    return part if part.isdigit() else ""


def _date_iso(v: Any) -> str:
    s = str(v or "").strip()
    if not s:
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    for fmt in ("%b %d, %Y", "%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def _saison_depuis_date(jour: str) -> str:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", jour):
        return ""
    a, m = int(jour[:4]), int(jour[5:7])
    d = a if m >= 7 else a - 1
    return f"{str(d)[2:]}/{str(d + 1)[2:]}"


def _int_str(v: Any) -> str:
    if v in (None, "", "-"):
        return ""
    try:
        return str(int(round(float(v))))
    except (TypeError, ValueError):
        m = re.search(r"\d+", str(v))
        return m.group(0) if m else ""


def lire_csv_gz(chemin: str) -> Tuple[List[str], List[Dict[str, str]]]:
    if not os.path.isfile(chemin):
        return [], []
    with gzip.open(chemin, "rb") as f:
        reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
        cols = list(reader.fieldnames or [])
        rows = [dict(r) for r in reader]
    return cols, rows


def ecrire_csv_gz(chemin: str, colonnes: List[str], lignes: Sequence[Dict[str, Any]]) -> int:
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=colonnes, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in lignes:
        w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in colonnes})
    raw = buf.getvalue().encode("utf-8")
    with gzip.open(chemin, "wb", compresslevel=6) as gz:
        gz.write(raw)
    return len(lignes)


def _lire_entrees_json(chemin: str) -> List[Dict[str, Any]]:
    """Lit un fichier `.json`, `.jsonl` ou `.json.gz` (liste JSON ou JSON lines)."""
    if not os.path.isfile(chemin):
        return []
    opener = gzip.open if chemin.endswith(".gz") else open
    with opener(chemin, "rt", encoding="utf-8") as f:
        contenu = f.read().strip()
    if not contenu:
        return []
    if contenu.startswith("["):
        data = json.loads(contenu)
        return [x for x in data if isinstance(x, dict)]
    out = []
    for lig in contenu.splitlines():
        lig = lig.strip()
        if lig:
            obj = json.loads(lig)
            if isinstance(obj, dict):
                out.append(obj)
    return out


def _trouver_fichiers(dossier: str, nom_base: str) -> List[str]:
    if not dossier or not os.path.isdir(dossier):
        return []
    cands = []
    for ext in (".json", ".jsonl", ".json.gz", ".jsonl.gz", ".csv", ".csv.gz"):
        p = os.path.join(dossier, nom_base + ext)
        if os.path.isfile(p):
            cands.append(p)
    return cands


def _fusionner_ligne(ancien: Dict[str, str], nouveau: Dict[str, Any]) -> Dict[str, str]:
    res = dict(ancien)
    for k, v in nouveau.items():
        if v not in (None, ""):
            res[k] = str(v)
    return res


def fusionner_table(nom: str, existantes: List[Dict[str, str]], nouvelles: Iterable[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Fusionne et dédoublonne les lignes par clé primaire (les valeurs non vides les plus récentes l'emportent)."""
    pk = CLES_PRIMAIRES[nom]
    par_cle: Dict[Tuple[str, ...], Dict[str, str]] = {}
    ordre: List[Tuple[str, ...]] = []
    for r in existantes:
        cle = tuple(str(r.get(c) or "") for c in pk)
        if cle not in par_cle:
            ordre.append(cle)
        par_cle[cle] = dict(r)
    for r in nouvelles:
        cle = tuple(str(r.get(c) or "") for c in pk)
        if not any(cle):
            continue
        if cle not in par_cle:
            ordre.append(cle)
            par_cle[cle] = {k: ("" if v is None else str(v)) for k, v in r.items()}
        else:
            par_cle[cle] = _fusionner_ligne(par_cle[cle], r)
    return [par_cle[c] for c in ordre]


# ------------------------------------------------------------------------------
# Conversion dcaribou/transfermarkt-scraper -> tables CSV
# ------------------------------------------------------------------------------
def convertir_dcaribou(dossier: str) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in TABLES_COLONNES}

    for p in _trouver_fichiers(dossier, "competitions"):
        for r in _lire_entrees_json(p):
            cid = _id_depuis_href(r.get("href")) or (r.get("href") or "").rstrip("/").rsplit("/", 1)[-1]
            if cid:
                out["competitions"].append({
                    "competition_id": cid,
                    "name": r.get("competition_name") or r.get("name") or cid,
                    "country_name": r.get("country_name") or "",
                    "type": r.get("competition_type") or "",
                })

    for p in _trouver_fichiers(dossier, "clubs"):
        for r in _lire_entrees_json(p):
            cid = _id_depuis_href(r.get("href"))
            if cid:
                out["clubs"].append({
                    "club_id": cid,
                    "name": r.get("name") or r.get("club_name") or "",
                    "domestic_competition_id": (r.get("parent") or {}).get("href", "").rstrip("/").rsplit("/", 1)[-1],
                    "coach_name": (r.get("coach") or {}).get("name") if isinstance(r.get("coach"), dict) else (r.get("coach_name") or ""),
                    "squad_size": _int_str(r.get("squad_size")),
                    "url": r.get("href") or "",
                })

    for p in _trouver_fichiers(dossier, "players"):
        for r in _lire_entrees_json(p):
            pid = _id_depuis_href(r.get("href"))
            if not pid:
                continue
            pob = r.get("place_of_birth") if isinstance(r.get("place_of_birth"), dict) else {}
            club_href = ((r.get("current_club") or {}).get("href") if isinstance(r.get("current_club"), dict) else None) or (r.get("parent") or {}).get("href")
            h_txt = str(r.get("height") or "")
            h_cm = ""
            m_cm = re.search(r"(\d)[,.](\d{2})", h_txt)
            if m_cm:
                h_cm = str(int(m_cm.group(1)) * 100 + int(m_cm.group(2)))
            out["players"].append({
                "player_id": pid,
                "name": r.get("name") or "",
                "date_of_birth": _date_iso(r.get("date_of_birth")),
                "url": r.get("href") or "",
                "image_url": r.get("image_url") or "",
                "sub_position": r.get("position") or "",
                "foot": (r.get("foot") or "").lower(),
                "height_in_cm": h_cm,
                "contract_expiration_date": _date_iso(r.get("contract_expires")),
                "current_club_id": _id_depuis_href(club_href),
                "city_of_birth": pob.get("city") or "",
                "country_of_birth": pob.get("country") or "",
                "international_caps": _int_str(r.get("international_caps")),
                "international_goals": _int_str(r.get("international_goals")),
            })
            for mv in r.get("market_value_history") or []:
                d_mv = _date_iso(mv.get("datum_mw") or mv.get("date"))
                v_mv = _int_str(mv.get("y") or mv.get("market_value_in_eur"))
                if d_mv and v_mv:
                    out["player_valuations"].append({"player_id": pid, "date": d_mv, "market_value_in_eur": v_mv})

    for p in _trouver_fichiers(dossier, "appearances"):
        for r in _lire_entrees_json(p):
            pid = str(r.get("player_id") or _id_depuis_href((r.get("parent") or {}).get("href")))
            gid = str(r.get("game_id") or _id_depuis_href(r.get("game_href")))
            d = _date_iso(r.get("date"))
            if pid and gid and d:
                out["appearances"].append({
                    "appearance_id": f"{gid}_{pid}",
                    "game_id": gid,
                    "player_id": pid,
                    "player_club_id": str(r.get("player_club_id") or _id_depuis_href(r.get("club_href"))),
                    "date": d,
                    "competition_id": str(r.get("competition_id") or ""),
                    "player_name": r.get("player_name") or "",
                    "yellow_cards": _int_str(r.get("yellow_cards")) or "0",
                    "red_cards": _int_str(r.get("red_cards")) or "0",
                    "goals": _int_str(r.get("goals")) or "0",
                    "assists": _int_str(r.get("assists")) or "0",
                    "minutes_played": _int_str(r.get("minutes_played")) or "0",
                })

    for p in _trouver_fichiers(dossier, "games"):
        for r in _lire_entrees_json(p):
            gid = str(r.get("game_id") or _id_depuis_href(r.get("href")))
            d = _date_iso(r.get("date"))
            if gid and d:
                hc = r.get("home_club") or {}
                ac = r.get("away_club") or {}
                out["games"].append({
                    "game_id": gid,
                    "competition_id": str(r.get("competition_id") or (r.get("parent") or {}).get("href", "").rstrip("/").rsplit("/", 1)[-1]),
                    "season": str(r.get("season") or ""),
                    "round": r.get("round") or "",
                    "date": d,
                    "home_club_id": _id_depuis_href(hc.get("href")) or str(r.get("home_club_id") or ""),
                    "away_club_id": _id_depuis_href(ac.get("href")) or str(r.get("away_club_id") or ""),
                    "home_club_goals": _int_str(r.get("home_club_goals") if "home_club_goals" in r else hc.get("goals")),
                    "away_club_goals": _int_str(r.get("away_club_goals") if "away_club_goals" in r else ac.get("goals")),
                    "home_club_name": hc.get("name") or r.get("home_club_name") or "",
                    "away_club_name": ac.get("name") or r.get("away_club_name") or "",
                    "stadium": r.get("stadium") or "",
                    "attendance": _int_str(r.get("attendance")),
                    "referee": r.get("referee") or "",
                    "url": r.get("href") or "",
                })
    return out


# ------------------------------------------------------------------------------
# Conversion 2scraper/transfermarkt-scraper -> tables CSV
# ------------------------------------------------------------------------------
def _lire_2scraper(chemin: str) -> List[Dict[str, Any]]:
    if chemin.endswith(".csv") or chemin.endswith(".csv.gz"):
        opener = gzip.open if chemin.endswith(".gz") else open
        with opener(chemin, "rt", encoding="utf-8") as f:
            return [dict(r) for r in csv.DictReader(f)]
    return _lire_entrees_json(chemin)


def convertir_twoscraper(dossier: str) -> Dict[str, List[Dict[str, Any]]]:
    """Convertit les JSON/CSV de `2scraper/transfermarkt-scraper` (`player`, `club-squad`, `market-values`, `transfers`)."""
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in TABLES_COLONNES}
    if not dossier or not os.path.isdir(dossier):
        return out
    for fn in sorted(os.listdir(dossier)):
        if not fn.endswith((".json", ".jsonl", ".json.gz", ".csv", ".csv.gz")):
            continue
        for r in _lire_2scraper(os.path.join(dossier, fn)):
            cat = (r.get("category") or "").strip().lower()
            scraped_day = _date_iso(r.get("scraped_at"))
            if cat in ("latest-transfers", "transfers") or ("from_club" in r and "to_club" in r):
                pid = str(r.get("player_id") or "")
                if not pid or not scraped_day:
                    continue
                ft = FEE_TYPE_MAP.get((r.get("fee_type") or "").strip().lower(), "")
                fee = _int_str(r.get("price"))
                if ft in ("libre", "fin_pret", "pret") and not fee:
                    fee = "0"
                out["transfers"].append({
                    "player_id": pid,
                    "transfer_date": scraped_day,
                    "transfer_season": _saison_depuis_date(scraped_day),
                    "from_club_id": str(r.get("from_club_id") or ""),
                    "to_club_id": str(r.get("to_club_id") or ""),
                    "from_club_name": r.get("from_club") or "",
                    "to_club_name": r.get("to_club") or "",
                    "transfer_fee": fee,
                    "market_value_in_eur": "",
                    "transfer_type": ft,
                })
                continue
            pid = str(r.get("sku") or "")
            if not pid:
                continue
            hm = _int_str(float(r["height_m"]) * 100) if r.get("height_m") not in (None, "") else ""
            out["players"].append({
                "player_id": pid,
                "name": r.get("title") or "",
                "date_of_birth": _date_iso(r.get("birth_date")),
                "url": r.get("url") or "",
                "image_url": r.get("image_url") or "",
                "sub_position": r.get("position") or "",
                "height_in_cm": hm,
                "contract_expiration_date": _date_iso(r.get("contract_until")),
                "current_club_id": str(r.get("club_id") or ""),
                "current_club_name": r.get("club") or "",
                "international_caps": _int_str(r.get("caps")),
                "international_goals": _int_str(r.get("international_goals")),
                "market_value_in_eur": _int_str(r.get("price")),
            })
            mv_date = _date_iso(r.get("market_value_last_update")) or scraped_day
            mv_eur = _int_str(r.get("price"))
            if mv_date and mv_eur:
                out["player_valuations"].append({"player_id": pid, "date": mv_date, "market_value_in_eur": mv_eur})
            if r.get("club_id") and r.get("club"):
                out["clubs"].append({
                    "club_id": str(r["club_id"]),
                    "name": r["club"],
                    "domestic_competition_id": str(r.get("league_id") or ""),
                })
    return out


# ------------------------------------------------------------------------------
# Validation et sortie
# ------------------------------------------------------------------------------
def valider_tables(nouvelles: Dict[str, List[Dict[str, str]]], base_comptes: Dict[str, int], forcer: bool = False) -> List[str]:
    """Vérifie la présence des tables obligatoires, des colonnes attendues et l'absence de régression > 10 %."""
    erreurs: List[str] = []
    for t in TABLES_REQUISES:
        rows = nouvelles.get(t) or []
        if not rows:
            erreurs.append(f"table obligatoire vide : {t}")
            continue
        prev = base_comptes.get(t, 0)
        if not forcer and prev > 0 and len(rows) < int(prev * 0.90):
            erreurs.append(f"régression > 10 % sur {t} : {len(rows)} < {prev}")
    for nom, rows in nouvelles.items():
        if not rows:
            continue
        req = CLES_PRIMAIRES[nom]
        manquantes = [c for c in req if c not in rows[0]]
        if manquantes:
            erreurs.append(f"{nom} : colonnes clés manquantes {manquantes}")
    return erreurs


def preparer(sortie: str, base_cc0: Optional[str] = None, dcaribou: Optional[str] = None,
             twoscraper: Optional[str] = None, version: Optional[str] = None,
             source: str = "Transfermarkt", forcer: bool = False) -> Dict[str, Any]:
    tables: Dict[str, List[Dict[str, str]]] = {}
    base_comptes: Dict[str, int] = {}
    for nom in TABLES_COLONNES:
        if base_cc0:
            _, rows = lire_csv_gz(os.path.join(base_cc0, nom + ".csv.gz"))
            tables[nom] = rows
            base_comptes[nom] = len(rows)
        else:
            tables[nom] = []
            base_comptes[nom] = 0

    for ajout in (convertir_dcaribou(dcaribou) if dcaribou else {}, convertir_twoscraper(twoscraper) if twoscraper else {}):
        for nom, rows in ajout.items():
            if rows:
                tables[nom] = fusionner_table(nom, tables[nom], rows)

    erreurs = valider_tables(tables, base_comptes, forcer=forcer)
    if erreurs:
        raise ValueError("Validation Transfermarkt échouée : " + " ; ".join(erreurs))

    os.makedirs(sortie, exist_ok=True)
    comptes: Dict[str, int] = {}
    for nom, cols in TABLES_COLONNES.items():
        if not tables[nom]:
            continue
        comptes[nom] = ecrire_csv_gz(os.path.join(sortie, nom + ".csv.gz"), cols, tables[nom])

    ver = version or datetime.now(timezone.utc).date().isoformat()
    fige = None if (dcaribou or twoscraper) else "2026-06"
    ver_doc = {"version": ver, "source": source, "fige": fige, "comptes": comptes,
               "maj": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with open(os.path.join(sortie, "version.json"), "w", encoding="utf-8") as f:
        json.dump(ver_doc, f, ensure_ascii=False, separators=(",", ":"))
    return ver_doc


def publier_release(dossier: str, repo: str, tag: str = "transfermarkt-donnees") -> None:
    """Publie tous les `.csv.gz` et `version.json` sur une Release GitHub fixe via `gh`."""
    fichiers = [os.path.join(dossier, fn) for fn in sorted(os.listdir(dossier))
                if fn.endswith(".csv.gz") or fn == "version.json"]
    if not fichiers:
        raise ValueError(f"Aucun fichier à publier dans {dossier}")
    chk = subprocess.run(["gh", "release", "view", tag, "--repo", repo], capture_output=True, text=True)
    if chk.returncode != 0:
        subprocess.run(["gh", "release", "create", tag, "--repo", repo, "--title", "Données Transfermarkt",
                        "--notes", "Tables CSV compressées pour Coupes d'Europe (générées par preparer_transfermarkt.py)."],
                       check=True)
    subprocess.run(["gh", "release", "upload", tag, "--repo", repo, "--clobber", *fichiers], check=True)


def _test() -> None:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        b = os.path.join(tmp, "cc0")
        d2 = os.path.join(tmp, "2s")
        out = os.path.join(tmp, "out")
        os.makedirs(b); os.makedirs(d2)
        ecrire_csv_gz(os.path.join(b, "competitions.csv.gz"), TABLES_COLONNES["competitions"],
                      [{"competition_id": "FR1", "name": "Ligue 1"}])
        ecrire_csv_gz(os.path.join(b, "clubs.csv.gz"), TABLES_COLONNES["clubs"],
                      [{"club_id": "583", "name": "Paris SG", "domestic_competition_id": "FR1", "coach_name": "Luis Enrique"}])
        ecrire_csv_gz(os.path.join(b, "players.csv.gz"), TABLES_COLONNES["players"],
                      [{"player_id": "10", "name": "Joueur Test", "date_of_birth": "2000-01-01"}])
        ecrire_csv_gz(os.path.join(b, "player_valuations.csv.gz"), TABLES_COLONNES["player_valuations"],
                      [{"player_id": "10", "date": "2026-06-01", "market_value_in_eur": "1000000"}])
        ecrire_csv_gz(os.path.join(b, "transfers.csv.gz"), TABLES_COLONNES["transfers"],
                      [{"player_id": "10", "transfer_date": "2025-07-01", "transfer_season": "25/26",
                        "from_club_name": "A", "to_club_name": "B", "transfer_fee": "500000"}])
        ecrire_csv_gz(os.path.join(b, "appearances.csv.gz"), TABLES_COLONNES["appearances"],
                      [{"game_id": "1", "player_id": "10", "player_club_id": "583", "date": "2026-05-01", "competition_id": "FR1"}])
        with open(os.path.join(d2, "transfers.json"), "w", encoding="utf-8") as f:
            json.dump([
                {"category": "latest-transfers", "scraped_at": "2026-09-01T10:00:00Z", "player_id": "10",
                 "from_club": "B", "from_club_id": "2", "to_club": "Paris SG", "to_club_id": "583",
                 "price": None, "fee_type": "loan"},
                {"category": "player", "scraped_at": "2026-09-01T10:00:00Z", "sku": "10", "title": "Joueur Test",
                 "price": 2500000.0, "market_value_last_update": "2026-08-30", "contract_until": "2029-06-30",
                 "height_m": 1.82, "caps": 5, "international_goals": 1, "club": "Paris SG", "club_id": "583"},
            ], f)
        ver = preparer(out, base_cc0=b, twoscraper=d2, version="2026-09-01")
        assert ver["version"] == "2026-09-01" and ver["fige"] is None, ver
        _, tr = lire_csv_gz(os.path.join(out, "transfers.csv.gz"))
        assert len(tr) == 2 and tr[1]["transfer_type"] == "pret" and tr[1]["transfer_fee"] == "0", tr
        _, pl = lire_csv_gz(os.path.join(out, "players.csv.gz"))
        assert pl[0]["height_in_cm"] == "182" and pl[0]["contract_expiration_date"] == "2029-06-30", pl
        _, mv = lire_csv_gz(os.path.join(out, "player_valuations.csv.gz"))
        assert len(mv) == 2 and mv[1]["date"] == "2026-08-30" and mv[1]["market_value_in_eur"] == "2500000", mv
        # garde-fou anti-régression
        errs = valider_tables({"competitions": [{}], "clubs": [{}], "players": [{}], "player_valuations": [{}],
                               "transfers": [{}], "appearances": [{}]}, {"players": 100})
        assert errs and "régression" in errs[0], errs
    print("[OK] preparer_transfermarkt : tests passés")


def main() -> None:
    ap = argparse.ArgumentParser(description="Préparation offline et validation des tables Transfermarkt")
    ap.add_argument("--base-cc0", help="dossier des *.csv.gz de référence")
    ap.add_argument("--dcaribou", help="dossier JSONL dcaribou/transfermarkt-scraper")
    ap.add_argument("--twoscraper", help="dossier JSON/CSV 2scraper/transfermarkt-scraper")
    ap.add_argument("--sortie", help="dossier de sortie (*.csv.gz + version.json)")
    ap.add_argument("--version", help="libellé de version explicite")
    ap.add_argument("--source", default="Transfermarkt")
    ap.add_argument("--forcer", action="store_true", help="ignore l'alerte de régression > 10 %")
    ap.add_argument("--publier-release", help="dépôt GitHub (ex. Camelbaggy/donnees-football) pour téléverser les assets")
    ap.add_argument("--tag", default="transfermarkt-donnees")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
        return
    if not a.sortie:
        ap.error("--sortie requis")
    res = preparer(a.sortie, base_cc0=a.base_cc0, dcaribou=a.dcaribou, twoscraper=a.twoscraper,
                   version=a.version, source=a.source, forcer=a.forcer)
    print(json.dumps(res, ensure_ascii=False))
    if a.publier_release:
        publier_release(a.sortie, a.publier_release, a.tag)


if __name__ == "__main__":
    main()
