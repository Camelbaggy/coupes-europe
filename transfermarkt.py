#!/usr/bin/env python3
"""
Transfermarkt : valeur marchande, transferts, profil joueur, portraits de repli, palmarès optionnel et saisons passées
(décision du propriétaire du 12/12/2026).

Accord de Transfermarkt obtenu par le propriétaire le 12/12/2026 (crédit « Transfermarkt » obligatoire à l'affichage).
Source par défaut : jeu de données CC0 `transfermarkt-datasets` (arrêté en juin 2026) ; surcharge possible via la variable
d'environnement `TRANSFERMARKT_BASE` (et `TRANSFERMARKT_SOURCE`), avec lecture prioritaire de `version.json` ou repli `Last-Modified`.

Rapprochement d'un joueur de nos fiches (championnats ESPN, clubs UEFA hors championnats suivis, fiches internationales) :
1. identifiant Transfermarkt P2446 de son élément Wikidata (`wd.qid`), refusé si la date de naissance le contredit ;
2. sinon : MÊME date de naissance + nom concordant (`encyclo_joueurs.nom_concorde`), UN SEUL candidat.
Jamais de rapprochement par le nom seul.

Sortie (dépôt de données) : `championnats/transfermarkt/liens.json`, `championnats/transfermarkt/joueurs/<NN>.json`,
`championnats/transfermarkt/etat.json` (incluant la couverture photo avant/après repli Transfermarkt).
"""
import argparse
import csv
import gzip
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

BASE_DEFAUT = "https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/data/"
BASE = BASE_DEFAUT
HF_DEFAUT = "https://huggingface.co/datasets/minmaxxxer/transfermarkt-player-market-values-2026-11/resolve/main/transfermarkt_player_market_values_2026_11.csv"
HF_SOURCE = "Hugging Face « minmaxxxer/transfermarkt-player-market-values-2026-11 » (CC BY 4.0, relevé Transfermarkt du 19/11/2026)"
SALIMT_DEFAUT = "https://raw.githubusercontent.com/salimt/football-datasets/main/datalake/transfermarkt/player_profiles/player_profiles.csv"
UA = "coupes-europe/1.0 (accord Transfermarkt ; https://github.com/Camelbaggy/coupes-europe)"
SOURCE_DEFAUT = "Transfermarkt (jeu de données transfermarkt-datasets, CC0)"
SOURCE = SOURCE_DEFAUT
DOSSIER = os.path.join("championnats", "transfermarkt")   # publié avec championnats/ (publier.sh de donnees-football)
PARTS = 64
REGLE = 5          # 5 : nationalité (profil.nationalite), identifiants de club des transferts (tc) et clubs_ligues.json ; 4 : points de valeur du jeu Hugging Face (relevé du 19/11/2026)
LOT_SPARQL = 200
RELIRE_LIENS_H = 20

# Compétitions : noms français des ~65 codes du format transfermarkt-datasets ; sinon nom en casse de titre
COMPS_FR = {
    "FR1": "Ligue 1", "FR2": "Ligue 2", "GB1": "Premier League", "ES1": "Liga", "IT1": "Serie A", "L1": "Bundesliga",
    "PO1": "Liga Portugal", "NL1": "Eredivisie", "BE1": "Jupiler Pro League",
    "EJPL": "Jupiler Pro League (Play-offs I)", "POBE": "Jupiler Pro League (Play-offs II)", "BPO4": "Jupiler Pro League (Barrages)",
    "TR1": "Süper Lig", "GR1": "Super League (Grèce)", "A1": "Bundesliga (Autriche)", "NO1": "Eliteserien",
    "SC1": "Premiership (Écosse)", "RU1": "Premier-Liga (Russie)", "UKR1": "Premier-Liha (Ukraine)",
    "DK1": "Superligaen (Danemark)", "C1": "Super League (Suisse)", "PL1": "Ekstraklasa (Pologne)",
    "SE1": "Allsvenskan (Suède)", "TS1": "Chance Liga (Tchéquie)", "KR1": "HNL (Croatie)",
    "SER1": "Super liga (Serbie)", "RO1": "SuperLiga (Roumanie)",
    "BRA1": "Brasileirão Série A", "ARG1": "Primera División (Argentine)", "MLS1": "MLS",
    "MEX1": "Liga MX", "COL1": "Categoría Primera A", "SA1": "Saudi Pro League", "JAP1": "J1 League",
    "RSK1": "K League 1", "AUS1": "A-League",
    "CL": "Ligue des champions", "CLQ": "Ligue des champions (qualifications)",
    "EL": "Ligue Europa", "ELQ": "Ligue Europa (qualifications)",
    "UCOL": "Ligue Conférence", "ECLQ": "Ligue Conférence (qualifications)",
    "USC": "Supercoupe de l'UEFA", "KLUB": "Coupe du monde des clubs",
    "FRCH": "Trophée des champions", "FAC": "FA Cup", "CGB": "EFL Cup", "CDR": "Coupe du Roi", "CIT": "Coupe d'Italie",
    "DFB": "Coupe d'Allemagne", "NLP": "Coupe des Pays-Bas", "POCP": "Coupe de la Ligue (Portugal)",
    "RUP": "Coupe de Russie", "UKRP": "Coupe d'Ukraine", "SFA": "Coupe d'Écosse", "GRP": "Coupe de Grèce",
    "DKP": "Coupe du Danemark", "SUC": "Supercoupe d'Espagne", "SCI": "Supercoupe d'Italie",
    "DFL": "Supercoupe d'Allemagne", "GBCS": "Community Shield", "NLSC": "Supercoupe des Pays-Bas",
    "POSU": "Supercoupe du Portugal", "BESC": "Supercoupe de Belgique", "RUSS": "Supercoupe de Russie",
    "UKRS": "Supercoupe d'Ukraine",
    "FIWC": "Coupe du monde", "EURO": "Euro", "COPA": "Copa América", "AFCN": "Coupe d'Afrique des nations", "AFAC": "Coupe d'Asie",
}

SOUS_POSTES_FR = {
    "Goalkeeper": "Gardien",
    "Centre-Back": "Défenseur central",
    "Left-Back": "Arrière gauche",
    "Right-Back": "Arrière droit",
    "Defensive Midfield": "Milieu défensif",
    "Central Midfield": "Milieu central",
    "Attacking Midfield": "Milieu offensif",
    "Left Midfield": "Milieu gauche",
    "Right Midfield": "Milieu droit",
    "Left Winger": "Ailier gauche",
    "Right Winger": "Ailier droit",
    "Second Striker": "Deuxième attaquant",
    "Centre-Forward": "Avant-centre",
}

PIED_FR = {"right": "Droit", "left": "Gauche", "both": "Ambidextre"}


def base_url() -> str:
    env = (os.environ.get("TRANSFERMARKT_BASE") or "").strip()
    b = env or BASE
    return b.rstrip("/") + "/"


def source_libelle(meta: Optional[Dict[str, Any]] = None) -> str:
    env = (os.environ.get("TRANSFERMARKT_SOURCE") or "").strip()
    if env:
        return env
    if meta and meta.get("source"):
        return str(meta["source"])
    if base_url() == BASE_DEFAUT:
        return SOURCE_DEFAUT
    return "Transfermarkt"


# ------------------------------------------------------------------------------
# Lecture du jeu de données
# ------------------------------------------------------------------------------
def _ouvrir(url: str, tete: bool = False, essais: int = 3, silencieux_404: bool = False,
            timeout: int = 180) -> Tuple[Optional[bytes], Dict[str, str]]:
    for k in range(essais):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA}, method="HEAD" if tete else "GET")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return (b"" if tete else r.read()), {k2.lower(): v for k2, v in r.headers.items()}
        except urllib.error.HTTPError as e:
            if e.code == 404 and silencieux_404:
                return None, {}
            print(f"[WARN] Transfermarkt : {url} : {e}")
            if e.code in (400, 404):
                return None, {}
            time.sleep(3 * (k + 1))
        except Exception as e:
            print(f"[WARN] Transfermarkt : {url} : {e}")
            time.sleep(3 * (k + 1))
    return None, {}


def salimt_url() -> Optional[str]:
    env = os.environ.get("TRANSFERMARKT_SALIMT_URL")
    if env is not None:
        v = env.strip()
        return None if v.lower() in ("", "0", "off", "non", "false") else v
    return SALIMT_DEFAUT


def version_distante(lire: Optional[Callable[[str], Optional[bytes]]] = None) -> Tuple[Optional[str], Dict[str, Any]]:
    """Version distante : lit `version.json` en priorité (Release GitHub / collecte fraîche), sinon repli `Last-Modified`."""
    b = None
    if lire is not None:
        b = lire("version.json")
    else:
        b, _ = _ouvrir(base_url() + "version.json", tete=False, essais=1, silencieux_404=True)
    if b:
        try:
            doc = json.loads(b.decode("utf-8"))
            if isinstance(doc, dict) and doc.get("version"):
                return str(doc["version"]), doc
        except Exception:
            pass
    if lire is not None:
        return "essai", {}
    hb, h = _ouvrir(base_url() + "players.csv.gz", tete=True)
    if hb is None:
        return None, {}
    meta: Dict[str, Any] = {}
    if base_url() == BASE_DEFAUT:
        meta["fige"] = "2026-06"
    return h.get("last-modified"), meta


def table(nom: str, lire: Optional[Callable[[str], Optional[bytes]]] = None, optionnelle: bool = False) -> Optional[Iterable[Dict[str, str]]]:
    brut = lire(nom) if lire else _ouvrir(base_url() + nom + ".csv.gz", silencieux_404=optionnelle, essais=1 if optionnelle else 3)[0]
    if brut is None:
        return None
    if brut[:2] == b"\x1f\x8b":
        stream: Any = gzip.GzipFile(fileobj=io.BytesIO(brut))
    else:
        stream = io.BytesIO(brut)
    return csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8"))


def charger_salimt(raw: Optional[bytes]) -> Dict[str, Dict[str, str]]:
    """Normalise le CSV `salimt/football-datasets` (`player_profiles.csv`) au schéma `players.csv.gz`."""
    if not raw:
        return {}
    stream: Any = gzip.GzipFile(fileobj=io.BytesIO(raw)) if raw[:2] == b"\x1f\x8b" else io.BytesIO(raw)
    rdr = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8", errors="replace"))
    out: Dict[str, Dict[str, str]] = {}
    for row in rdr:
        pid = (row.get("player_id") or "").strip()
        if not pid or not pid.isdigit():
            continue
        nom = re.sub(r"\s*\(\d+\)\s*$", "", (row.get("player_name") or "").strip())
        alt = (row.get("name_in_home_country") or "").strip()
        dob = (row.get("date_of_birth") or "").strip()[:10]
        pos_raw = (row.get("position") or "").strip()
        sub_pos = pos_raw.split(" - ", 1)[1].strip() if " - " in pos_raw else pos_raw
        foot = (row.get("foot") or "").strip()
        if foot.upper() == "N/A":
            foot = ""
        h_raw = (row.get("height") or "").strip()
        height = ""
        if h_raw:
            try:
                hv = int(round(float(h_raw)))
                if hv > 0:
                    height = str(hv)
            except ValueError:
                pass
        slug = (row.get("player_slug") or "").strip()
        cid = (row.get("current_club_id") or "").strip()
        out[pid] = {
            "player_id": pid,
            "name": nom,
            "alt_name": alt if alt and alt != nom else "",
            "date_of_birth": dob,
            "url": f"https://www.transfermarkt.com/{slug}/profil/spieler/{pid}" if slug else "",
            "image_url": (row.get("player_image_url") or "").strip(),
            "position": (row.get("main_position") or "").strip(),
            "sub_position": sub_pos,
            "foot": foot,
            "height_in_cm": height,
            "contract_expiration_date": (row.get("contract_expires") or row.get("contract_expiration_date") or "").strip()[:10],
            "city_of_birth": (row.get("place_of_birth") or "").strip(),
            "country_of_birth": (row.get("country_of_birth") or "").strip(),
            "current_club_id": cid if cid.isdigit() else "",
            "current_club_name": (row.get("current_club_name") or "").strip(),
        }
    return out


def fusionner_salimt(tm_joueurs: Dict[str, Dict[str, str]],
                     salimt: Dict[str, Dict[str, str]]) -> Tuple[int, int]:
    """Ajoute les profils `salimt` absents de `dcaribou` et complète les portraits / noms locaux manquants."""
    ajoutes = 0
    photos_remplacees = 0
    for tid, s in salimt.items():
        cur = tm_joueurs.get(tid)
        if cur is None:
            tm_joueurs[tid] = s
            ajoutes += 1
            continue
        if not photo_tm_valide(cur.get("image_url")) and photo_tm_valide(s.get("image_url")):
            cur["image_url"] = s["image_url"]
            photos_remplacees += 1
        if not cur.get("alt_name") and s.get("alt_name"):
            cur["alt_name"] = s["alt_name"]
    return ajoutes, photos_remplacees


# ------------------------------------------------------------------------------
# Règles pures
# ------------------------------------------------------------------------------
def _num(v: str) -> Optional[float]:
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def _entier(v: Any) -> Optional[int]:
    x = _num(v) if isinstance(v, str) else v
    return int(round(x)) if x is not None else None


def saison_de(jour: str) -> str:
    """« 2025-08-17 » -> « 2025-26 » (saison juillet -> juin)."""
    a, m = int(jour[:4]), int(jour[5:7])
    d = a if m >= 7 else a - 1
    return f"{d}-{(d + 1) % 100:02d}"


def nom_comp(cid: str, slug: str) -> str:
    return COMPS_FR.get(cid) or " ".join(w.capitalize() for w in (slug or cid).split("-"))


def photo_tm_valide(url: Optional[str]) -> Optional[str]:
    """Portrait Transfermarkt en dernier repli : exclut les silhouettes génériques `default.jpg`."""
    u = (url or "").strip()
    if not u.startswith("https://"):
        return None
    bas = u.lower().split("?", 1)[0]
    if "/default." in bas or bas.endswith("default.jpg") or bas.endswith("default.png"):
        return None
    if "transfermarkt" not in bas and "tmssl" not in bas:
        return None
    return u


def normaliser_type_transfert(v: Optional[str]) -> Optional[str]:
    s = (v or "").strip().lower()
    if not s:
        return None
    if s in ("pret", "loan"):
        return "pret"
    if s in ("fin_pret", "end_of_loan", "loan_return", "return_from_loan"):
        return "fin_pret"
    if s in ("libre", "free", "free_transfer", "free transfer"):
        return "libre"
    if s in ("transfert", "disclosed", "transfer", "fee"):
        return "transfert"
    return None


def profil_joueur(p: Dict[str, str]) -> Dict[str, Any]:
    """Extrait le bloc compact `profil` depuis `players.csv.gz` ; aucun champ vide ni deviné."""
    out: Dict[str, Any] = {}
    sp = (p.get("sub_position") or "").strip()
    if sp in SOUS_POSTES_FR:
        out["poste"] = SOUS_POSTES_FR[sp]
    pied = PIED_FR.get((p.get("foot") or "").strip().lower())
    if pied:
        out["pied"] = pied
    taille = _entier(p.get("height_in_cm") or "")
    if taille is not None and 140 <= taille <= 230:
        out["taille"] = taille
    contrat = (p.get("contract_expiration_date") or "").strip()[:10]
    if len(contrat) == 10 and contrat[4] == "-" and contrat[7] == "-":
        out["contrat"] = contrat
    sel_m = _entier(p.get("international_caps") or "")
    if sel_m is not None and sel_m > 0:
        out["sel_m"] = sel_m
        sel_b = _entier(p.get("international_goals") or "")
        if sel_b is not None and sel_b >= 0:
            out["sel_b"] = sel_b
    ville = (p.get("city_of_birth") or "").strip()
    if ville:
        out["naissance_ville"] = ville
    pays = (p.get("country_of_birth") or "").strip()
    if pays:
        out["naissance_pays"] = pays
    nat = (p.get("country_of_citizenship") or "").strip()
    if nat:
        out["nationalite"] = nat      # nom anglais de Transfermarkt (la page Transferts le convertit en drapeau, jamais deviné)
    return out


def relier(nos: List[Dict[str, Any]], tm_joueurs: Dict[str, Dict[str, str]], p2446: Dict[str, str],
           nom_concorde: Callable[[str, str], bool]) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, Any]]:
    """(par QID, par id de fiche, compteurs). `nos` = [{id, nom, naissance, qid, sources?}] ; `tm_joueurs` = {id TM: ligne de players.csv}."""
    par_date: Dict[str, List[str]] = defaultdict(list)
    for tid, p in tm_joueurs.items():
        d = (p.get("date_of_birth") or "")[:10]
        if d:
            par_date[d].append(tid)
    q, j = {}, {}
    n: Dict[str, Any] = {"wikidata": 0, "naissance_nom": 0, "contredit": 0, "ambigu": 0, "absent": 0}
    par_src: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "relies": 0})
    for x in nos:
        nais = (x.get("naissance") or "")[:10]
        srcs = x.get("sources") or ["championnats"]
        for s in srcs:
            par_src[s]["total"] += 1
        relie = False
        tid = p2446.get(x.get("qid") or "")
        if tid and tid in tm_joueurs:
            dtm = (tm_joueurs[tid].get("date_of_birth") or "")[:10]
            if nais and dtm and dtm != nais:
                n["contredit"] += 1
                tid = None
            else:
                q[x["qid"]] = tid
                n["wikidata"] += 1
                relie = True
        if not relie:
            if not nais:
                n["absent"] += 1
            else:
                cand = [t for t in par_date.get(nais, [])
                        if nom_concorde(x.get("nom") or "", tm_joueurs[t].get("name") or "")
                        or (bool(tm_joueurs[t].get("alt_name")) and nom_concorde(x.get("nom") or "", tm_joueurs[t]["alt_name"]))]
                if len(cand) == 1:
                    j[x["id"]] = cand[0]
                    n["naissance_nom"] += 1
                    relie = True
                else:
                    n["ambigu" if cand else "absent"] += 1
        if relie:
            for s in srcs:
                par_src[s]["relies"] += 1
    n["par_source"] = dict(sorted(par_src.items()))
    return q, j, n


def statistiques_photos(nos: List[Dict[str, Any]], q: Dict[str, str], j: Dict[str, str],
                        donnees_tm: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Mesure exacte des joueurs ayant une photo avant et après repli Transfermarkt."""
    tot = len(nos)
    avant = 0
    ajoutees = 0
    par_src: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "avant": 0, "ajoutees_tm": 0, "sans_apres": 0})
    for x in nos:
        srcs = x.get("sources") or ["championnats"]
        a_av = bool(x.get("a_photo"))
        tid = q.get(x.get("qid") or "") or j.get(x.get("id") or "")
        a_tm = bool(tid and (donnees_tm.get(tid) or {}).get("photo"))
        if a_av:
            avant += 1
        elif a_tm:
            ajoutees += 1
        for s in srcs:
            par_src[s]["total"] += 1
            if a_av:
                par_src[s]["avant"] += 1
            elif a_tm:
                par_src[s]["ajoutees_tm"] += 1
            else:
                par_src[s]["sans_apres"] += 1
    sans_apres = max(0, tot - avant - ajoutees)
    pct_av = round(100.0 * (tot - avant) / tot, 2) if tot else 0.0
    pct_ap = round(100.0 * sans_apres / tot, 2) if tot else 0.0
    return {
        "total": tot,
        "avec_photo_avant": avant,
        "ajoutees_tm": ajoutees,
        "sans_photo_apres": sans_apres,
        "pct_sans_photo_avant": pct_av,
        "pct_sans_photo_apres": pct_ap,
        "par_source": dict(sorted(par_src.items())),
    }


def clubs_ligues(clubs: Iterable[Dict[str, str]], source: str) -> Dict[str, Any]:
    """`{club_id Transfermarkt: {n: nom, c: domestic_competition_id}}` : championnat ACTUEL du club (colonne `domestic_competition_id`), pour la page Transferts."""
    out = {c["club_id"]: {"n": c.get("name") or "", "c": c["domestic_competition_id"]} for c in clubs
           if c.get("club_id") and c.get("domestic_competition_id")}
    return {"source": source, "clubs": dict(sorted(out.items(), key=lambda x: int(x[0])))}


def construire_donnees(ids: set, valuations, transfers, appearances, clubs_noms: Dict[str, str], comps: Dict[str, str],
                       tm_joueurs: Dict[str, Dict[str, str]], titles: Optional[Iterable[Dict[str, str]]] = None) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for t in ids:
        if t not in tm_joueurs:
            continue
        p = tm_joueurs[t]
        obj: Dict[str, Any] = {"nom": p.get("name") or "", "url": p.get("url") or "",
                               "valeurs": [], "transferts": [], "saisons": []}
        ph = photo_tm_valide(p.get("image_url"))
        if ph:
            obj["photo"] = ph
        prof = profil_joueur(p)
        if prof:
            obj["profil"] = prof
        out[t] = obj
    for v in valuations:
        o = out.get(v["player_id"])
        e = _entier(v.get("market_value_in_eur"))
        if o is not None and e is not None and v.get("date"):
            o["valeurs"].append([v["date"][:10], e])
    for t in transfers:
        o = out.get(t["player_id"])
        if o is None or not t.get("transfer_date"):
            continue
        # indemnité : nombre (0 = libre OU prêt sans transfer_type) ; vide = non communiquée (null)
        row = [t["transfer_date"][:10], t.get("transfer_season") or "", t.get("from_club_name") or "",
               t.get("to_club_name") or "", _entier(t.get("transfer_fee")), _entier(t.get("market_value_in_eur"))]
        ttype = normaliser_type_transfert(t.get("transfer_type"))
        if ttype:
            row.append(ttype)
        o["transferts"].append(row)
        o.setdefault("_tc", []).append((row, [str(t.get("from_club_id") or ""), str(t.get("to_club_id") or "")]))
    agg: Dict[Tuple[str, str, str, str], List[int]] = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for a in appearances:
        if a["player_id"] not in out or not a.get("date"):
            continue
        k = (a["player_id"], saison_de(a["date"]), a.get("competition_id") or "", a.get("player_club_id") or "")
        s = agg[k]
        s[0] += 1
        for i, c in enumerate(("minutes_played", "goals", "assists", "yellow_cards", "red_cards"), 1):
            s[i] += _entier(a.get(c)) or 0
    for (pid, sa, cid, club), s in agg.items():
        out[pid]["saisons"].append([sa, nom_comp(cid, comps.get(cid, "")), clubs_noms.get(club, ""), *s])
    if titles is not None:
        for ti in titles:
            o = out.get(ti.get("player_id") or "")
            if o is None or not ti.get("title"):
                continue
            o.setdefault("titres", []).append([ti.get("season") or "", ti["title"], ti.get("club_name") or ""])
    for o in out.values():
        o["valeurs"].sort()
        tc = sorted(o.pop("_tc", []), key=lambda x: x[0])
        o["transferts"] = [x[0] for x in tc]
        if any(a or b for _, (a, b) in tc):      # identifiants de club Transfermarkt [départ, arrivée], parallèles à `transferts`
            o["tc"] = [x[1] for x in tc]
        o["saisons"].sort(key=lambda r: (r[0], r[1]), reverse=True)
        if o.get("titres"):
            o["titres"].sort(key=lambda r: (r[0], r[1]), reverse=True)
    return out



# ------------------------------------------------------------------------------
# Jeu Hugging Face « transfermarkt-player-market-values-2026-11 » (demande du propriétaire du 15/12/2026)
# ------------------------------------------------------------------------------
def hf_url() -> Optional[str]:
    env = os.environ.get("TRANSFERMARKT_HF_URL")
    if env is not None:
        v = env.strip()
        return None if v.lower() in ("", "0", "off", "non", "false") else v
    return HF_DEFAUT


def charger_hf(raw: Optional[bytes]) -> Dict[str, Dict[str, Any]]:
    """CSV du jeu Hugging Face (un joueur par ligne, identifiant Transfermarkt `player_id`) -> `{id TM: {nom, naissance, club, v: [[date, EUR], ...]}}`.
    Points retenus : valeur actuelle et valeur précédente avec LEUR date (jamais une valeur vide, jamais une date illisible)."""
    out: Dict[str, Dict[str, Any]] = {}
    if not raw:
        return out
    for r in csv.DictReader(io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig")):
        tid = (r.get("player_id") or "").strip()
        if not tid.isdigit():
            continue
        pts: Dict[str, int] = {}
        for cv, cd in (("previous_market_value_eur", "previous_market_value_date"), ("market_value_eur", "market_value_date")):
            e = _entier(r.get(cv) or "")
            d = (r.get(cd) or "").strip()[:10]
            if e is not None and e >= 0 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
                pts[d] = e
        if pts:
            out[tid] = {"nom": (r.get("name") or "").strip(), "naissance": (r.get("date_of_birth") or "").strip()[:10],
                        "club": (r.get("club") or "").strip(), "url": (r.get("url") or "").strip(), "v": sorted([d, e] for d, e in pts.items())}
    return out


def hf_en_cache(base: str, maintenant: datetime, lire: Optional[Callable[[str], Optional[bytes]]] = None) -> Optional[Dict[str, Any]]:
    """Jeu HF figé : lu UNE fois puis gardé dans `hf_valeurs.json` (jamais relu tant que le fichier existe). Panne = None (réessayé au passage suivant)."""
    chemin = os.path.join(base, "hf_valeurs.json")
    doc = _lire_json(chemin)
    if doc.get("joueurs"):
        return doc
    raw = lire("hf") if lire is not None else None
    if lire is None:
        u = hf_url()
        if not u:
            return None
        raw, _ = _ouvrir(u, essais=2, timeout=60, silencieux_404=True)
    hf = charger_hf(raw)
    if len(hf) < 100:
        print("[WARN] Transfermarkt : jeu Hugging Face illisible ou trop court, ignoré")
        return None
    doc = {"source": HF_SOURCE, "releve": "2026-11-19", "lu": maintenant.strftime("%Y-%m-%d"), "n": len(hf),
           "joueurs": {t: [o["nom"], o["naissance"], o["club"], o["v"], o["url"]] for t, o in sorted(hf.items(), key=lambda a: int(a[0]))}}
    _ecrire(chemin, doc)
    return doc


def relier_hf(nos: List[Dict[str, Any]], deja: Dict[str, str], hf: Dict[str, Any], nom_concorde: Callable[[str, str], bool]
              ) -> Dict[str, str]:
    """Joueurs de nos fiches pas encore reliés (`deja` = {id de fiche: id TM}) -> id TM du jeu HF : MÊME date de naissance (au jour) + nom concordant,
    UN SEUL candidat (deux candidats, ou un même profil HF réclamé par deux de nos joueurs = rien). Le club n'est pas connu de `nos` : jamais utilisé."""
    par_dob: Dict[str, List[str]] = defaultdict(list)
    for tid, row in hf.items():
        if row[1]:
            par_dob[row[1]].append(tid)
    pris = set(deja.values())
    prop: Dict[str, str] = {}
    for x in nos:
        if x["id"] in deja or not x.get("naissance") or len(x["naissance"]) < 10:
            continue
        cands = [t for t in par_dob.get(x["naissance"][:10], []) if t not in pris and nom_concorde(x.get("nom") or "", hf[t][0])]
        if len(cands) == 1:
            prop[x["id"]] = cands[0]
    comptes: Dict[str, int] = defaultdict(int)
    for t in prop.values():
        comptes[t] += 1
    return {pid: t for pid, t in prop.items() if comptes[t] == 1}


def ajouter_points_hf(donnees_tm: Dict[str, Dict[str, Any]], hf: Dict[str, Any]) -> int:
    """Ajoute à la série `valeurs` (Transfermarkt) les points du jeu HF STRICTEMENT plus récents que le dernier point existant. Retourne le nombre de joueurs touchés."""
    n = 0
    for tid, o in donnees_tm.items():
        row = hf.get(tid)
        if not row:
            continue
        der = o["valeurs"][-1][0] if o["valeurs"] else ""
        nouveaux = [[d, e] for d, e in row[3] if d > der]
        if nouveaux:
            o["valeurs"].extend(nouveaux)
            o["valeurs"].sort()
            o["valeurs_hf"] = nouveaux[0][0]     # première date issue du jeu HF (la page peut la signaler)
            n += 1
    return n

# ------------------------------------------------------------------------------
# Mise à jour du dépôt de données
# ------------------------------------------------------------------------------
def _lire_json(chemin: str) -> Dict[str, Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _ecrire(chemin: str, obj: Any) -> bool:
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    t = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    try:
        with open(chemin, encoding="utf-8") as f:
            if f.read() == t:
                return False
    except FileNotFoundError:
        pass
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(t)
    return True


def nos_joueurs(donnees: str, coupes: Optional[str] = None) -> List[Dict[str, Any]]:
    """Collecte les joueurs suivis depuis les championnats ESPN, les fiches UEFA (`coupes/clubs/`) et les fiches internationales."""
    vus: Dict[str, Dict[str, Any]] = {}

    def enregistrer(pid: str, nom: str, naissance: str, qid: str, a_photo: bool, source: str) -> None:
        if not pid:
            return
        cur = vus.get(pid)
        if cur is None:
            vus[pid] = {"id": pid, "nom": nom, "naissance": naissance, "qid": qid,
                        "a_photo": a_photo, "sources": [source]}
            return
        if not cur["nom"] and nom:
            cur["nom"] = nom
        if not cur["naissance"] and naissance:
            cur["naissance"] = naissance
        if not cur["qid"] and qid:
            cur["qid"] = qid
        cur["a_photo"] = cur["a_photo"] or a_photo
        if source not in cur["sources"]:
            cur["sources"].append(source)

    d = os.path.join(donnees, "championnats", "clubs")
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not f.endswith(".json") or f in ("index.json", "correspondances.json") or not f.startswith(("espn-", "fm-")):   # fm- : championnats FotMob (15/12/2026)
            continue
        for e in (_lire_json(os.path.join(d, f)).get("effectif") or []):
            ph = bool(e.get("photo") or ((e.get("wd") or {}).get("photo") or {}).get("url"))
            enregistrer(str(e.get("id") or ""), e.get("nom") or "", e.get("naissance") or "",
                        ((e.get("wd") or {}).get("qid") or ""), ph, "championnats")

    if coupes:
        du = os.path.join(coupes, "clubs")
        for f in sorted(os.listdir(du)) if os.path.isdir(du) else []:
            if not f.endswith(".json") or not f[:-5].isdigit():
                continue
            for e in (_lire_json(os.path.join(du, f)).get("effectif") or []):
                enregistrer(str(e.get("id") or ""), e.get("nom") or "", e.get("naissance") or "",
                            ((e.get("wd") or {}).get("qid") or ""), bool(e.get("photo")), "uefa")

    di = os.path.join(donnees, "internationales", "fiches", "joueurs")
    for f in sorted(os.listdir(di)) if os.path.isdir(di) else []:
        if not f.endswith(".json") or not f[:-5].isdigit():
            continue
        doc = _lire_json(os.path.join(di, f))
        for pid, e in (doc.get("joueurs") or {}).items():
            ph = bool(e.get("photo") or ((e.get("wd") or {}).get("photo") or {}).get("url"))
            enregistrer(str(pid), e.get("nom") or "", e.get("naissance") or "",
                        ((e.get("wd") or {}).get("qid") or ""), ph, "internationales")

    return list(vus.values())


def p2446_wikidata(qids: List[str], cache: Dict[str, Any], maintenant: datetime, sparql) -> Dict[str, str]:
    """{QID: id Transfermarkt} (P2446 UNIQUE) ; cache 30 jours par QID (`null` = aucun ou plusieurs)."""
    jour = maintenant.date().isoformat()

    def perime(q: str) -> bool:
        c = cache.get(q)
        if not c or not c.get("lu"):
            return True
        return (maintenant.date() - datetime.fromisoformat(c["lu"]).date()).days > 30

    a_lire = [q for q in qids if q and perime(q)]
    for i in range(0, len(a_lire), LOT_SPARQL):
        lot = a_lire[i:i + LOT_SPARQL]
        r = sparql("SELECT ?j ?tm WHERE { VALUES ?j { " + " ".join(f"wd:{q}" for q in lot) + " } ?j wdt:P2446 ?tm . }")
        if r is None:
            print("[WARN] Transfermarkt : SPARQL illisible, reste au passage suivant")
            break
        vals: Dict[str, set] = defaultdict(set)
        for b in r:
            vals[b["j"]["value"].rsplit("/", 1)[-1]].add(b["tm"]["value"])
        for q in lot:
            v = vals.get(q, set())
            cache[q] = {"tm": next(iter(v)) if len(v) == 1 else None, "lu": jour}
        time.sleep(1.0)
    return {q: c["tm"] for q, c in cache.items() if c.get("tm")}


def mettre_a_jour(donnees: str, maintenant: Optional[datetime] = None, forcer: bool = False, sparql=None,
                  lire: Optional[Callable[[str], Optional[bytes]]] = None, version: Optional[str] = None,
                  coupes: Optional[str] = None) -> Dict[str, Any]:
    """Liens joueurs -> Transfermarkt et fichiers de données. Jamais bloquant pour l'appelant (il attrape les exceptions)."""
    maintenant = maintenant or datetime.now(timezone.utc)
    base = os.path.join(donnees, DOSSIER)
    etat = _lire_json(os.path.join(base, "etat.json"))
    if version is not None:
        meta: Dict[str, Any] = {}
    else:
        version, meta = version_distante(lire)
    if not version:
        print("[WARN] Transfermarkt : jeu de données injoignable, rien ne change")
        return {"ecrit": False}
    if not forcer and etat.get("version") == version and etat.get("regle") == REGLE and etat.get("liens_le") and \
            (maintenant - datetime.fromisoformat(etat["liens_le"].replace("Z", "+00:00"))).total_seconds() < RELIRE_LIENS_H * 3600:
        return {"ecrit": False, "saute": True}
    if sparql is None:
        import encyclo_joueurs
        sparql = encyclo_joueurs.sparql
    from encyclo_joueurs import nom_concorde
    nos = nos_joueurs(donnees, coupes=coupes)
    tp = table("players", lire)
    if tp is None:
        return {"ecrit": False}
    tm_joueurs = {p["player_id"]: p for p in tp}
    sal_ajoutes = 0
    s_raw = None
    if lire is not None:
        s_raw = lire("salimt")
    else:
        su = salimt_url()
        if su:
            s_raw, _ = _ouvrir(su, essais=1, timeout=45, silencieux_404=True)
    if s_raw:
        try:
            sal = charger_salimt(s_raw)
            sal_ajoutes, sal_photos = fusionner_salimt(tm_joueurs, sal)
            print(f"[TM] salimt : +{sal_ajoutes} profils, +{sal_photos} photos remplacées")
        except Exception as e:
            print(f"[WARN] Transfermarkt salimt ignoré ({e})")
    cache = _lire_json(os.path.join(base, "cache_wikidata.json"))
    p2446 = p2446_wikidata(sorted({x["qid"] for x in nos if x["qid"]}), cache, maintenant, sparql)
    _ecrire(os.path.join(base, "cache_wikidata.json"), cache)
    q, j, n = relier(nos, tm_joueurs, p2446, nom_concorde)
    # Jeu Hugging Face (valeurs récentes, relevé du 19/11/2026) : lu une fois, gardé en cache ; joueurs pas encore reliés rapprochés par naissance + nom (candidat unique)
    hf_doc = None
    try:
        hf_doc = hf_en_cache(base, maintenant, lire)
    except Exception as e:
        print(f"[WARN] Transfermarkt : jeu Hugging Face ignoré ({e})")
    n["hf"] = 0
    if hf_doc:
        lies = {x["id"]: (q.get(x.get("qid") or "") or j.get(x["id"])) for x in nos if q.get(x.get("qid") or "") or j.get(x["id"])}
        extra = relier_hf(nos, lies, hf_doc["joueurs"], nom_concorde)
        for pid, t in extra.items():
            j[pid] = t
            if t not in tm_joueurs:
                row = hf_doc["joueurs"][t]
                tm_joueurs[t] = {"player_id": t, "name": row[0], "date_of_birth": row[1], "url": row[4] if len(row) > 4 else ""}
        n["hf"] = len(extra)
    ids = set(q.values()) | set(j.values())
    print(f"[TM] {len(nos)} joueurs : {n['wikidata']} par Wikidata, {n['naissance_nom']} par naissance + nom, {n['ambigu']} ambigus, "
          f"{n['contredit']} contredits par la naissance, {n['absent']} sans correspondant")
    deja = set(etat.get("ids") or [])
    horo = maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")
    src = source_libelle(meta)
    liens_obj: Dict[str, Any] = {"source": src, "version": version, "regle": REGLE,
                                 "q": dict(sorted(q.items())), "j": dict(sorted(j.items()))}
    if meta.get("fige"):
        liens_obj["fige"] = meta["fige"]
    if hf_doc:
        liens_obj["hf"] = {"source": hf_doc.get("source"), "releve": hf_doc.get("releve")}
    ecrit = _ecrire(os.path.join(base, "liens.json"), liens_obj)
    photos = etat.get("photos")
    hf_lu = (hf_doc or {}).get("lu")
    if forcer or etat.get("version") != version or etat.get("regle") != REGLE or not ids <= deja or etat.get("hf_lu") != hf_lu:
        comps = {c["competition_id"]: c.get("name") or "" for c in (table("competitions", lire) or [])}
        clubs_noms = {c["club_id"]: c.get("name") or "" for c in (table("clubs", lire) or [])}
        tv = table("player_valuations", lire)
        tt = table("transfers", lire)
        ta = table("appearances", lire)
        if tv is None or tt is None or ta is None:
            print("[WARN] Transfermarkt : une table est illisible, données précédentes gardées")
            return {"ecrit": ecrit}
        t_titles = table("player_titles", lire, optionnelle=True)
        donnees_tm = construire_donnees(ids, tv, tt, ta, clubs_noms, comps, tm_joueurs, titles=t_titles)
        ecrit |= _ecrire(os.path.join(base, "clubs_ligues.json"), clubs_ligues(table("clubs", lire) or [], src))
        n["hf_series"] = ajouter_points_hf(donnees_tm, hf_doc["joueurs"]) if hf_doc else 0
        if hf_doc:
            print(f"[TM] jeu Hugging Face : {n['hf']} joueur(s) reliés en plus, point(s) ajouté(s) à la série de {n['hf_series']} joueur(s)")
        photos = statistiques_photos(nos, q, j, donnees_tm)
        print(f"[TM] photos : {photos['avec_photo_avant']}/{photos['total']} avant, +{photos['ajoutees_tm']} Transfermarkt, "
              f"reste {photos['sans_photo_apres']} sans photo ({photos['pct_sans_photo_apres']}%)")
        parts: Dict[int, Dict[str, Any]] = defaultdict(dict)
        for t, o in donnees_tm.items():
            parts[int(t) % PARTS][t] = o
        for k in range(PARTS):
            ecrit |= _ecrire(os.path.join(base, "joueurs", f"{k:02d}.json"), dict(sorted(parts.get(k, {}).items())))
        deja = ids
    etat_obj: Dict[str, Any] = {"version": version, "regle": REGLE, "liens_le": horo, "ids": sorted(deja, key=int),
                                "joueurs": len(nos), "relies": len(ids), "salimt_ajoutes": sal_ajoutes, "detail": n, "hf_lu": hf_lu}
    if photos is not None:
        etat_obj["photos"] = photos
    _ecrire(os.path.join(base, "etat.json"), etat_obj)
    try:
        import transfermarkt_matchs
        transfermarkt_matchs.mettre_a_jour(donnees, lire=lire, version=version, source=src,
                                           fige=meta.get("fige"), coupes=coupes, forcer=forcer,
                                           liens_joueurs={"q": q, "j": j}, tm_joueurs=tm_joueurs)
    except Exception as e:
        print(f"[WARN] Transfermarkt (matchs/compétitions) non mis à jour : {e}")
    return {"ecrit": ecrit, "relies": len(ids), **n, **({"photos": photos} if photos else {})}


def _test() -> None:
    import tempfile
    from encyclo_joueurs import nom_concorde
    tm = {
        "342229": {
            "player_id": "342229", "name": "Kylian Mbappé", "date_of_birth": "1998-12-20 00:00:00", "url": "u",
            "image_url": "https://img.a.transfermarkt.technology/portrait/header/342229.jpg?lm=1",
            "sub_position": "Centre-Forward", "foot": "right", "height_in_cm": "178",
            "contract_expiration_date": "2029-06-30 00:00:00", "international_caps": "86", "international_goals": "48",
            "city_of_birth": "Paris", "country_of_birth": "France", "country_of_citizenship": "France",
        },
        "1": {"player_id": "1", "name": "Jean Dupont", "date_of_birth": "1990-01-01 00:00:00",
              "image_url": "https://img.a.transfermarkt.technology/portrait/header/default.jpg?lm=1"},
        "2": {"player_id": "2", "name": "Jean Dupont", "date_of_birth": "1990-01-01 00:00:00"},
        "3": {"player_id": "3", "name": "Paul Martin", "date_of_birth": "1995-05-05 00:00:00"},
    }
    nos = [
        {"id": "espn-1", "nom": "Kylian Mbappé", "naissance": "1998-12-20", "qid": "Q1", "a_photo": False, "sources": ["championnats"]},
        {"id": "espn-2", "nom": "Jean Dupont", "naissance": "1990-01-01", "qid": "", "a_photo": False, "sources": ["championnats"]},
        {"id": "espn-3", "nom": "Paul Martin", "naissance": "1995-05-05", "qid": "", "a_photo": True, "sources": ["championnats", "uefa"]},
        {"id": "espn-4", "nom": "Paul Martin", "naissance": "1995-05-06", "qid": "Q4", "a_photo": False, "sources": ["uefa"]},
        {"id": "espn-5", "nom": "Pierre Durand", "naissance": "1995-05-05", "qid": "", "a_photo": False, "sources": ["internationales"]},
    ]
    q, j, n = relier(nos, tm, {"Q1": "342229", "Q4": "3"}, nom_concorde)
    assert q == {"Q1": "342229"} and j == {"espn-3": "3"} and n["ambigu"] == 1 and n["contredit"] == 1, (q, j, n)
    assert n["par_source"]["championnats"] == {"total": 3, "relies": 2}, n["par_source"]
    assert saison_de("2025-08-17") == "2025-26" and saison_de("2026-05-30") == "2025-26" and nom_comp("XX9", "liga-portugal-2") == "Liga Portugal 2"
    assert nom_comp("FR2", "ligue-2") == "Ligue 2" and nom_comp("TS1", "chance-liga") == "Chance Liga (Tchéquie)"
    assert photo_tm_valide(tm["342229"]["image_url"]) == tm["342229"]["image_url"]
    assert photo_tm_valide(tm["1"]["image_url"]) is None and photo_tm_valide("http://x/1.jpg") is None
    d = construire_donnees(
        {"342229"},
        [{"player_id": "342229", "date": "2018-06-01", "market_value_in_eur": "120000000"},
         {"player_id": "342229", "date": "2015-12-02", "market_value_in_eur": "50000"}],
        [{"player_id": "342229", "transfer_date": "2024-07-01", "transfer_season": "24/25", "from_club_id": "583", "to_club_id": "418", "from_club_name": "PSG",
          "to_club_name": "Real Madrid", "transfer_fee": "0.000", "market_value_in_eur": "180000000.000", "transfer_type": "free"},
         {"player_id": "342229", "transfer_date": "2016-01-01", "transfer_season": "15/16", "from_club_name": "Monaco U19",
          "to_club_name": "Monaco", "transfer_fee": "", "market_value_in_eur": ""}],
        [{"player_id": "342229", "date": "2025-08-19", "competition_id": "ES1", "player_club_id": "418", "minutes_played": "90",
          "goals": "1", "assists": "0", "yellow_cards": "0", "red_cards": "0"},
         {"player_id": "342229", "date": "2025-08-24", "competition_id": "ES1", "player_club_id": "418", "minutes_played": "80",
          "goals": "2", "assists": "1", "yellow_cards": "1", "red_cards": "0"}],
        {"418": "Real Madrid"}, {"ES1": "laliga"}, tm,
        titles=[{"player_id": "342229", "season": "2023-24", "title": "Ligue 1", "club_name": "PSG"}],
    )["342229"]
    assert d["valeurs"] == [["2015-12-02", 50000], ["2018-06-01", 120000000]]
    assert d["transferts"][0] == ["2016-01-01", "15/16", "Monaco U19", "Monaco", None, None]
    assert d["transferts"][1] == ["2024-07-01", "24/25", "PSG", "Real Madrid", 0, 180000000, "libre"]
    assert d["saisons"] == [["2025-26", "Liga", "Real Madrid", 2, 170, 3, 1, 1, 0]]
    assert d["profil"] == {"poste": "Avant-centre", "pied": "Droit", "taille": 178, "contrat": "2029-06-30",
                           "sel_m": 86, "sel_b": 48, "naissance_ville": "Paris", "naissance_pays": "France", "nationalite": "France"}, d["profil"]
    assert d["titres"] == [["2023-24", "Ligue 1", "PSG"]]
    assert d["tc"] == [["", ""], ["583", "418"]], d.get("tc")        # identifiants de club Transfermarkt, parallèles aux transferts triés
    cl = clubs_ligues([{"club_id": "418", "name": "Real Madrid", "domestic_competition_id": "ES1"}, {"club_id": "9", "name": "X", "domestic_competition_id": ""}], "s")
    assert cl["clubs"] == {"418": {"n": "Real Madrid", "c": "ES1"}}, cl
    ph = statistiques_photos(nos, q, j, {"342229": d})
    assert ph["total"] == 5 and ph["avec_photo_avant"] == 1 and ph["ajoutees_tm"] == 1 and ph["sans_photo_apres"] == 3, ph
    assert ph["pct_sans_photo_avant"] == 80.0 and ph["pct_sans_photo_apres"] == 60.0, ph
    # salimt : normalisation, fusion sans écraser dcaribou (sauf portrait/alt_name) et lien par alt_name
    sal_csv = (
        "player_id,player_slug,player_name,player_image_url,name_in_home_country,date_of_birth,"
        "place_of_birth,country_of_birth,height,position,main_position,foot,current_club_id,current_club_name,contract_expires\n"
        "1,jean-dupont,Jean Dupont (1),https://img.a.transfermarkt.technology/portrait/header/1-1.jpg?lm=1,,1990-01-01,"
        "Lyon,France,0.0,Defender - Centre-Back,Defender,N/A,10,Club X,\n"
        "999,everton-silva,Everton (999),https://img.a.transfermarkt.technology/portrait/header/999.jpg,Éverton José Modesto da Silva,1988-08-04,"
        "São João,Brazil,171.0,Defender - Right-Back,Defender,right,515,Without Club,2027-06-30\n"
    ).encode("utf-8")
    sal = charger_salimt(sal_csv)
    assert sal["1"]["name"] == "Jean Dupont" and sal["1"]["sub_position"] == "Centre-Back" and sal["1"]["height_in_cm"] == ""
    assert sal["999"]["alt_name"] == "Éverton José Modesto da Silva" and sal["999"]["height_in_cm"] == "171"
    assert sal["999"]["url"] == "https://www.transfermarkt.com/everton-silva/profil/spieler/999"
    tm_mix = {"1": dict(tm["1"]), "342229": dict(tm["342229"])}
    aj, ph_rep = fusionner_salimt(tm_mix, sal)
    assert aj == 1 and ph_rep == 1 and tm_mix["1"]["image_url"].endswith("1-1.jpg?lm=1"), (aj, ph_rep, tm_mix["1"])
    _, j_alt, n_alt = relier([{"id": "espn-999", "nom": "Éverton Modesto", "naissance": "1988-08-04", "qid": ""}], tm_mix, {}, nom_concorde)
    assert j_alt == {"espn-999": "999"} and n_alt["naissance_nom"] == 1, (j_alt, n_alt)
    # multi-sources nos_joueurs + version.json
    with tempfile.TemporaryDirectory() as tmp:
        _ecrire(os.path.join(tmp, "championnats", "clubs", "espn-1.json"),
                {"effectif": [{"id": "espn-1", "nom": "A", "naissance": "2000-01-01", "photo": "https://x/a.png"}]})
        _ecrire(os.path.join(tmp, "coupes", "clubs", "52747.json"),
                {"effectif": [{"id": "250", "nom": "B", "naissance": "2001-02-03"}]})
        _ecrire(os.path.join(tmp, "internationales", "fiches", "joueurs", "00.json"),
                {"joueurs": {"fifa-9": {"nom": "C", "naissance": "1999-03-04", "wd": {"qid": "Q9"}}}})
        lus = {x["id"]: x for x in nos_joueurs(tmp, coupes=os.path.join(tmp, "coupes"))}
        assert set(lus) == {"espn-1", "250", "fifa-9"} and lus["espn-1"]["a_photo"] and not lus["250"]["a_photo"] and lus["fifa-9"]["qid"] == "Q9"
    # Jeu Hugging Face (lignes réelles : tools/fixtures/transfermarkt/hf_extrait.csv)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "transfermarkt", "hf_extrait.csv"), "rb") as f:
        hf = charger_hf(f.read())
    assert hf["708265"]["v"] == [["2026-07-22", 90000000], ["2026-10-07", 100000000]] and hf["708265"]["naissance"] == "2002-09-02", hf["708265"]
    assert hf["487969"]["v"][-1] == ["2026-09-22", 30000000] and "708265" in hf
    ligne = {t: [o["nom"], o["naissance"], o["club"], o["v"], o["url"]] for t, o in hf.items()}
    # série existante arrêtée en juin 2026 : seuls les points STRICTEMENT plus récents sont ajoutés (jamais deux points à la même date)
    d_tm = {"708265": {"valeurs": [["2026-05-01", 80000000], ["2026-07-22", 85000000]]}, "487969": {"valeurs": []}, "1": {"valeurs": [["2026-01-01", 5]]}}
    assert ajouter_points_hf(d_tm, ligne) == 2
    assert d_tm["708265"]["valeurs"] == [["2026-05-01", 80000000], ["2026-07-22", 85000000], ["2026-10-07", 100000000]], d_tm["708265"]
    assert d_tm["487969"]["valeurs"][0][0] == "2026-06-03" and d_tm["1"]["valeurs"] == [["2026-01-01", 5]]
    # joueurs non reliés : naissance + nom, candidat unique ; deux de nos joueurs sur le même profil HF = aucun
    nos_hf = [{"id": "espn-9", "nom": "Mika Godts", "naissance": "2005-06-07"}, {"id": "espn-10", "nom": "Mika Godts", "naissance": "2005-06-08"},
              {"id": "espn-11", "nom": "Bradley Barcola", "naissance": "2002-09-02"}, {"id": "espn-12", "nom": "B. Barcola", "naissance": "2002-09-02"},
              {"id": "espn-13", "nom": "Déjà Relié", "naissance": "1998-12-05"}]
    rel = relier_hf(nos_hf, {"espn-13": "487969"}, ligne, nom_concorde)
    assert rel == {"espn-9": "748804", "espn-11": "708265"}, rel
    import tempfile as _tf
    with _tf.TemporaryDirectory() as tmp2:
        d1 = hf_en_cache(tmp2, datetime(2026, 12, 15, tzinfo=timezone.utc), lire=lambda nom: b"x" if nom == "hf" else None)
        assert d1 is None                                           # illisible / trop court : rien n'est écrit, réessayé plus tard
        import shutil as _sh
        big = "player_id,name,date_of_birth,club,market_value_eur,market_value_date,previous_market_value_eur,previous_market_value_date,url\n" + \
            "".join(f"{i},J{i},1990-01-01,C,{i * 1000},2026-10-01,,,u\n" for i in range(1, 150))
        d2 = hf_en_cache(tmp2, datetime(2026, 12, 15, tzinfo=timezone.utc), lire=lambda nom: big.encode() if nom == "hf" else None)
        assert d2 and d2["n"] == 149 and d2["lu"] == "2026-12-15"
        d3 = hf_en_cache(tmp2, datetime(2026, 12, 20, tzinfo=timezone.utc), lire=lambda nom: (_ for _ in ()).throw(AssertionError("relu")))
        assert d3["lu"] == "2026-12-15", "fichier figé : lu une seule fois"
    v, m = version_distante(lire=lambda nom: json.dumps({"version": "2026-12-12", "source": "TM", "fige": None}).encode() if nom == "version.json" else None)
    assert v == "2026-12-12" and m.get("source") == "TM"
    print("[OK] transfermarkt : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Transfermarkt : liens et données des joueurs")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--donnees", help="dossier du dépôt de données")
    ap.add_argument("--coupes", help="dossier du dépôt coupes-europe (pour inclure clubs/<id>.json)")
    ap.add_argument("--forcer", action="store_true")
    a = ap.parse_args()
    if a.test or not a.donnees:
        _test()
    else:
        print(mettre_a_jour(a.donnees, forcer=a.forcer, coupes=a.coupes))
