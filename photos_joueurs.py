#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Complément de portraits de joueurs (accords LFP, Premier League, LaLiga, Lega Serie A, Transfermarkt, FotMob + pont CC0 Reep v1).

Priorité d'affichage (gérée en aval dans `index.html`) :
1. Photo primaire des fiches (UEFA, CONCACAF, ESPN)
2. Wikimedia Commons (P18 Wikidata, auteur + licence)
3. API officielles des ligues : LFP (L1/L2), Premier League (FPL), LaLiga, Lega Serie A (SDP)
4. Transfermarkt (`championnats/transfermarkt/` + sauvetage Reep via `salimt/football-datasets`)
5. FotMob CDN (`images.fotmob.com/image_resources/playerimages/<id>.png`, vérifié HTTP 200) via pont CC0 Reep v1

Règles strictes :
- Aucune copie d'image dans les dépôts GitHub : liens HTTPS directs uniquement.
- Zéro contournement anti-bot / CAPTCHA ; `User-Agent` honnête mentionnant les accords.
- Rapprochement uniquement par preuve (identifiant prouvé sans conflit, `date de naissance exacte + nom` unique,
  ou pour Serie A `Opta UUID` / `club prouvé (>= 3 preuves, >= 50 %, sans ex aequo) + numéro + nom` unique).
- Jamais bloquant pour l'appelant ; cache disque 30 jours (`championnats/photos/cache.json`).

    python photos_joueurs.py --test
    python photos_joueurs.py --donnees ../donnees-football --coupes . [--budget-min 10] [--forcer]
"""

import argparse
import concurrent.futures
import gzip
import http.client
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

import encyclo_joueurs
import fotmob_effectifs
import transfermarkt

DOSSIER = os.path.join("championnats", "photos")
REGLE = 2
RELIRE_H = 24
JOURS_CACHE = 30
BUDGET_DEFAUT_S = 300
UA_FOTMOB = "coupes-europe/1.0 (dashboard personnel)"
UA = "coupes-europe/1.0 (accords LFP, Premier League, LaLiga, Lega Serie A, Transfermarkt, FotMob ; https://github.com/Camelbaggy/coupes-europe)"

SOURCES_CREDITS: Dict[str, str] = {
    "uefa": "UEFA",
    "espn": "ESPN",
    "concacaf": "CONCACAF",
    "primaire": "Source du match",
    "lfp": "LFP",
    "pl": "Premier League",
    "laliga": "LaLiga",
    "seriea": "Lega Serie A",
    "commons": "Wikimedia Commons",
    "tm": "Transfermarkt",
    "fotmob": "FotMob",
}
SOURCES_LIGUES = ("lfp", "pl", "laliga", "seriea")
ORDRE_REPLI = ("lfp", "pl", "laliga", "seriea", "tm", "fotmob")
# Ordre fixe = départage des égalités de couverture (ordre d'avant la règle 2 : primaire > Commons > ligues > TM > FotMob).
ORDRE_FIXE = ("uefa", "espn", "concacaf", "primaire", "commons") + ORDRE_REPLI
SOURCES_PRIMAIRES = ("uefa", "espn", "concacaf", "primaire")
LIGUES_ORDRE = (
    "fl1", "fl2", "pl", "liga", "sa", "bl", "por", "ned", "bel", "tur", "aut", "gre", "nor",
    "den", "cze", "pol", "sui", "cyp", "fl3",
    "eng2", "bl2", "sb", "ll2",
    "bra", "arg", "col", "ecu", "uru", "mex", "mls", "crc", "hon", "gua",
    "egy", "mar", "alg", "rsa", "tun", "ksa", "jpn", "kor", "uae", "qat", "ofcpl", "nzl",
)

LFP_BASE = "https://ma-api.ligue1.fr"
FPL_BOOTSTRAP = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_PHOTO_FMT = "https://resources.premierleague.com/premierleague/photos/players/250x250/p{code}.png"
LALIGA_BASE = "https://apim.laliga.com/public-service"
LALIGA_SUB_KEY_DEFAUT = "c13c3a8e2f6b46da9c5c425cf61fab3e"
SERIEA_BASE = "https://api-sdp.legaseriea.it/v1/serie-a/football"
SERIEA_MEDIA = "https://media-sdp.legaseriea.it/"
SERIEA_COMP_ID = "serie-a::Football_Competition::ec93b94f74294dc98ab5bcfd67fc0d88"
REEP_LATEST = "https://data.reep.football/releases/latest.json"
REEP_CSV = "https://reep.football/downloads/csv/"
FOTMOB_PHOTO_FMT = "https://images.fotmob.com/image_resources/playerimages/{fid}.png"

LFP_PAUSE_S = 0.15
SEUIL_CLUB_SA = 3
PART_CLUB_SA = 0.50


# ------------------------------------------------------------------------------
# Utilitaires E/S et réseau
# ------------------------------------------------------------------------------
def _lire_json(chemin: str) -> Dict[str, Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            doc = json.load(f)
            return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def _ecrire(chemin: str, obj: Any) -> bool:
    return transfermarkt._ecrire(chemin, obj)


def _fetch_bytes(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 20,
                 essais: int = 2) -> Optional[bytes]:
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    for k in range(essais):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
                if b[:2] == b"\x1f\x8b":
                    return gzip.decompress(b)
                return b
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404):
                raise
            if k < essais - 1:
                time.sleep(2 * (k + 1))
        except Exception:
            if k < essais - 1:
                time.sleep(2 * (k + 1))
    return None


def _fetch_json(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 20) -> Any:
    b = _fetch_bytes(url, headers=headers, timeout=timeout)
    if not b:
        return None
    return json.loads(b.decode("utf-8"))


def _cache_frais(entree: Any, auj: date, jours: int = JOURS_CACHE) -> bool:
    if not isinstance(entree, dict) or not entree.get("lu"):
        return False
    try:
        return (auj - date.fromisoformat(str(entree["lu"])[:10])).days <= jours
    except ValueError:
        return False


def _bib_norm(v: Any) -> str:
    s = re.sub(r"\D+", "", str(v or ""))
    if not s:
        return ""
    return str(int(s))


# ------------------------------------------------------------------------------
# Validations strictes d'URLs (anti-placeholders)
# ------------------------------------------------------------------------------
def photo_lfp_valide(url: Optional[str]) -> Optional[str]:
    """Portraits officiels LFP uniquement (`ligue1.image/players/` ; exclut les maillots `image.mpg/`)."""
    u = (url or "").strip()
    if not u.startswith("https://"):
        return None
    bas = u.lower().split("?", 1)[0]
    if "image.mpg/" in bas:
        return None
    if "ligue1.image/players/" not in bas:
        return None
    return u


def photo_laliga_valide(url: Optional[str]) -> Optional[str]:
    """Portraits LaLiga uniquement (`/p<chiffres>/` ; exclut `/default/` et `/gk/`)."""
    u = (url or "").strip()
    if not u.startswith("https://assets.laliga.com/squad/"):
        return None
    bas = u.split("?", 1)[0]
    if not re.search(r"/p\d+/", bas):
        return None
    return u


def photo_seriea_valide(url: Optional[str]) -> Optional[str]:
    """Portraits Serie A SDP : URL HTTPS sur `media-sdp.legaseriea.it/`, sans motif générique."""
    u = (url or "").strip()
    if not u:
        return None
    if not u.startswith("http"):
        u = SERIEA_MEDIA + u.lstrip("/")
    if not u.startswith(SERIEA_MEDIA):
        return None
    bas = u.lower().split("?", 1)[0]
    if any(m in bas for m in ("default", "placeholder", "silhouette", "generic")):
        return None
    return u


def photo_pl_url(code: str) -> str:
    return FPL_PHOTO_FMT.format(code=str(code).strip())


def photo_fotmob_url(fid: str) -> str:
    return FOTMOB_PHOTO_FMT.format(fid=str(fid).strip())


def source_primaire(url: Any) -> str:
    """Source d'une photo « primaire » d'après l'hôte (jamais d'URL inventée) ; '' si ce n'est pas une URL https."""
    if not isinstance(url, str) or not url.startswith("https://"):
        return ""
    h = url[8:].split("/", 1)[0].lower()
    if h == "img.uefa.com" or h.endswith(".uefa.com"):
        return "uefa"
    if h.endswith("espncdn.com"):
        return "espn"
    if h.endswith("concacaf.com"):
        return "concacaf"
    if h == "images.fotmob.com":
        return "fotmob"
    return "primaire"


# ------------------------------------------------------------------------------
# Collecte de l'inventaire local (3 sources + Transfermarkt existant)
# ------------------------------------------------------------------------------
def collecter_joueurs(donnees: str, coupes: Optional[str] = None) -> List[Dict[str, Any]]:
    """Inventaire dédoublonné des joueurs (championnats, coupes UEFA, internationales) + liens TM déjà publiés."""
    base_tm = os.path.join(donnees, transfermarkt.DOSSIER)
    liens = _lire_json(os.path.join(base_tm, "liens.json"))
    liens_q = liens.get("q") or {}
    liens_j = liens.get("j") or {}
    cache_wd = _lire_json(os.path.join(base_tm, "cache_wikidata.json"))
    p2446 = {q: str(v["tm"]) for q, v in cache_wd.items() if isinstance(v, dict) and v.get("tm")}

    shards_tm: Dict[int, Dict[str, Any]] = {}

    def _tm_photo_existante(tid: str) -> str:
        if not tid or not str(tid).isdigit():
            return ""
        part = int(tid) % transfermarkt.PARTS
        if part not in shards_tm:
            shards_tm[part] = _lire_json(os.path.join(base_tm, "joueurs", f"{part:02d}.json"))
        o = shards_tm[part].get(str(tid)) or {}
        return transfermarkt.photo_tm_valide(o.get("photo")) or ""

    vus: Dict[str, Dict[str, Any]] = {}

    def enregistrer(pid: str, nom: str, naissance: str, qid: str, a_photo_prim: bool, wd_photo: str,
                    source: str, ids_alt: Optional[List[Any]] = None, ligue: str = "",
                    club_id: str = "", numero: str = "", prim_url: str = "") -> None:
        if not pid:
            return
        wd_u = wd_photo if isinstance(wd_photo, str) and wd_photo.startswith("https://") else ""
        ps = source_primaire(prim_url)
        if ps == "fotmob":      # photo FotMob déclarée mais jamais vérifiée (HTTP 403 pour ~12 %) : candidate seulement après HEAD 200
            a_photo_prim = False
        a_photo = bool(a_photo_prim or wd_u)
        cur = vus.get(pid)
        if cur is None:
            cur = {
                "id": pid,
                "ids": [pid],
                "nom": nom,
                "naissance": (naissance or "")[:10],
                "qid": qid,
                "a_photo_prim": bool(a_photo_prim),
                "prim": {},
                "wd_photo": wd_u,
                "a_photo": a_photo,
                "sources": [source],
                "ligues": [],
                "clubs": [],
                "uefa_ids": set(),
                "fm_id": "",
            }
            if pid.startswith("fm-") and pid[3:].isdigit():
                cur["fm_id"] = pid[3:]      # l'identifiant FotMob EST l'identifiant du joueur (championnats lus sur FotMob, y compris joueurs partis)
            vus[pid] = cur
        else:
            if not cur["nom"] and nom:
                cur["nom"] = nom
            if not cur["naissance"] and naissance:
                cur["naissance"] = (naissance or "")[:10]
            if not cur["qid"] and qid:
                cur["qid"] = qid
            cur["a_photo_prim"] = cur["a_photo_prim"] or bool(a_photo_prim)
            if not cur["wd_photo"] and wd_u:
                cur["wd_photo"] = wd_u
            cur["a_photo"] = bool(cur["a_photo_prim"] or cur["wd_photo"])
            if source not in cur["sources"]:
                cur["sources"].append(source)
        if ps == "fotmob":
            m_fm = re.search(r"/playerimages/(\d+)\.png", prim_url)
            if m_fm and not cur.get("fm_url"):
                cur["fm_url"] = prim_url
                cur["fm_url_id"] = m_fm.group(1)
        elif ps and ps not in cur["prim"]:
            cur["prim"][ps] = prim_url
        for aid in ids_alt or []:
            sa = str(aid or "")
            if sa and sa not in cur["ids"]:
                cur["ids"].append(sa)
        if ligue and ligue not in cur["ligues"]:
            cur["ligues"].append(ligue)
        if club_id:
            ent = (club_id, _bib_norm(numero))
            if ent not in cur["clubs"]:
                cur["clubs"].append(ent)
        for cand_id in [pid] + [str(x or "") for x in (ids_alt or [])]:
            if cand_id.isdigit():
                cur["uefa_ids"].add(cand_id)

    dc = os.path.join(donnees, "championnats", "clubs")
    for fn in sorted(os.listdir(dc)) if os.path.isdir(dc) else []:
        if not fn.endswith(".json") or not fn.startswith(("espn-", "fm-")):
            continue
        doc = _lire_json(os.path.join(dc, fn))
        cid = str(doc.get("id") or fn[:-5])
        lg = str(doc.get("ligue") or "")
        for e in doc.get("effectif") or []:
            pid = str(e.get("id") or "")
            prim_ph = bool(e.get("photo"))
            wd_u = ((e.get("wd") or {}).get("photo") or {}).get("url") or ""
            enregistrer(pid, e.get("nom") or "", e.get("naissance") or "",
                        ((e.get("wd") or {}).get("qid") or ""), prim_ph, wd_u, "championnats",
                        ids_alt=e.get("ids"), ligue=lg, club_id=cid, numero=str(e.get("numero") or ""),
                        prim_url=e.get("photo") or "")

    if coupes:
        du = os.path.join(coupes, "clubs")
        for fn in sorted(os.listdir(du)) if os.path.isdir(du) else []:
            if not fn.endswith(".json") or not fn[:-5].isdigit():
                continue
            doc = _lire_json(os.path.join(du, fn))
            for e in doc.get("effectif") or []:
                prim_ph = bool(e.get("photo"))
                wd_u = ((e.get("wd") or {}).get("photo") or {}).get("url") or ""
                enregistrer(str(e.get("id") or ""), e.get("nom") or "", e.get("naissance") or "",
                            ((e.get("wd") or {}).get("qid") or ""), prim_ph, wd_u, "uefa",
                            ids_alt=e.get("ids"), prim_url=e.get("photo") or "")

    di = os.path.join(donnees, "internationales", "fiches", "joueurs")
    for fn in sorted(os.listdir(di)) if os.path.isdir(di) else []:
        if not fn.endswith(".json") or not fn[:-5].isdigit():
            continue
        doc = _lire_json(os.path.join(di, fn))
        for pid, e in (doc.get("joueurs") or {}).items():
            prim_ph = bool(e.get("photo"))
            wd_u = ((e.get("wd") or {}).get("photo") or {}).get("url") or ""
            enregistrer(str(pid), e.get("nom") or "", e.get("naissance") or "",
                        ((e.get("wd") or {}).get("qid") or ""), prim_ph, wd_u, "internationales",
                        ids_alt=e.get("ids"), prim_url=e.get("photo") or "")

    out: List[Dict[str, Any]] = []
    for cur in vus.values():
        qid = cur["qid"]
        tid = ""
        if qid and liens_q.get(qid):
            tid = str(liens_q[qid])
        if not tid:
            for alt in cur["ids"]:
                if liens_j.get(alt):
                    tid = str(liens_j[alt])
                    break
        if not tid and qid and p2446.get(qid):
            tid = p2446[qid]
        cur["tm_id"] = tid
        cur["tm_id_lien"] = bool((qid and liens_q.get(qid)) or any(liens_j.get(alt) for alt in cur["ids"]))
        cur["tm_photo"] = _tm_photo_existante(tid) if cur["tm_id_lien"] else ""
        cur["uefa_ids"] = sorted(cur["uefa_ids"])
        out.append(cur)
    return out


# ------------------------------------------------------------------------------
# Collecteurs API des ligues (LFP, PL/FPL, LaLiga, Serie A SDP)
# ------------------------------------------------------------------------------
def parse_lfp_player(doc: Dict[str, Any], cid: str) -> Dict[str, Any]:
    nom = f"{(doc.get('firstName') or '').strip()} {(doc.get('lastName') or '').strip()}".strip()
    dob = (doc.get("birthDate") or "")[:10]
    opta = str(doc.get("shortOptaId") or "")
    ch = (doc.get("championships") or {}).get(str(cid)) or {}
    if not ch and (doc.get("championships") or {}):
        ch = next(iter(doc["championships"].values()))
    fp = ((ch.get("assets") or {}).get("facePictures") or {})
    u = photo_lfp_valide(fp.get("medium") or fp.get("large") or fp.get("small"))
    return {"nom": nom, "dob": dob, "opta": opta if opta.isdigit() else "", "photo": u or ""}


def collecter_lfp(cache_lfp: Dict[str, Any], auj: date, fin: float,
                  get: Callable[[str], Any] = _fetch_json) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Collecte LFP Ligue 2 (`4`, prioritaire) et Ligue 1 (`1`) via `ma-api.ligue1.fr` avec keep-alive."""
    saisons: Dict[str, int] = {}
    par_cid_pids: Dict[str, List[str]] = {"4": [], "1": []}
    for cid in ("4", "1"):
        try:
            d = get(f"{LFP_BASE}/championship-clubs?championshipId={cid}")
        except Exception as e:
            print(f"[WARN] LFP championshipId={cid} illisible : {e}")
            continue
        clubs = (d or {}).get("championshipsClubs") or {}
        actives = []
        for c in clubs.values():
            ch = (c.get("championships") or {}).get(cid) or {}
            if ch.get("active"):
                actives.append(c)
        if not actives:
            continue
        max_s = max(int(c.get("season") or 0) for c in actives)
        saisons[cid] = max_s
        for c in actives:
            if int(c.get("season") or 0) != max_s:
                continue
            ch = (c.get("championships") or {}).get(cid) or {}
            for pid in ch.get("playersIds") or []:
                if pid not in par_cid_pids[cid]:
                    par_cid_pids[cid].append(pid)

    a_lire: List[Tuple[str, str]] = []
    vus_pids: Set[str] = set()
    for cid in ("4", "1"):
        for pid in par_cid_pids[cid]:
            if pid in vus_pids:
                continue
            vus_pids.add(pid)
            if not _cache_frais(cache_lfp.get(pid), auj, JOURS_CACHE):
                a_lire.append((cid, pid))

    maj_str = auj.isoformat()
    if a_lire:
        conn: Optional[http.client.HTTPSConnection] = None
        echecs = 0
        lus = 0
        for cid, pid in a_lire:
            if time.time() > fin:
                print(f"[WARN] LFP : budget de temps atteint ({lus}/{len(a_lire)} lus), suite au prochain passage")
                break
            if echecs >= 3:
                print(f"[WARN] LFP : trop d'erreurs consécutives, suite au prochain passage ({lus}/{len(a_lire)})")
                break
            ok = False
            for essai in range(2):
                try:
                    if conn is None:
                        conn = http.client.HTTPSConnection("ma-api.ligue1.fr", timeout=10)
                    conn.request("GET", f"/championship-player/{urllib.parse.quote(pid)}",
                                 headers={"User-Agent": UA, "Connection": "keep-alive"})
                    resp = conn.getresponse()
                    raw = resp.read()
                    if resp.status == 200:
                        doc = json.loads(raw.decode("utf-8"))
                        info = parse_lfp_player(doc, cid)
                        info["lu"] = maj_str
                        cache_lfp[pid] = info
                        ok = True
                        lus += 1
                        echecs = 0
                        break
                    if resp.status == 404:
                        ok = True
                        echecs = 0
                        break
                    raise RuntimeError(f"HTTP {resp.status}")
                except Exception:
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass
                        conn = None
                    if essai == 0:
                        time.sleep(3.0)
            if not ok:
                echecs += 1
            time.sleep(LFP_PAUSE_S)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    out: List[Dict[str, Any]] = []
    vus_sortie: Set[str] = set()
    for cid in ("4", "1"):
        for pid in par_cid_pids[cid]:
            if pid in vus_sortie:
                continue
            ent = cache_lfp.get(pid)
            if not isinstance(ent, dict) or not ent.get("nom"):
                continue
            vus_sortie.add(pid)
            out.append({
                "noms": [ent["nom"]],
                "dob": (ent.get("dob") or "")[:10],
                "opta": ent.get("opta") or "",
                "photo": ent.get("photo") or "",
                "src": "lfp",
            })
    meta = {"saisons": saisons, "demandes": len(a_lire), "total_cache": len(out)}
    return out, meta


def parse_pl_bootstrap(doc: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for el in (doc or {}).get("elements") or []:
        code = str(el.get("code") or "").strip()
        if not code or not code.isdigit():
            continue
        dob = (el.get("birth_date") or "")[:10]
        noms = [x for x in (
            f"{(el.get('first_name') or '').strip()} {(el.get('second_name') or '').strip()}".strip(),
            (el.get("web_name") or "").strip(),
            (el.get("known_name") or "").strip(),
        ) if x]
        if not noms:
            continue
        opta_raw = (el.get("opta_code") or "").strip().lstrip("p")
        opta = opta_raw if opta_raw.isdigit() else code
        out.append({
            "noms": list(dict.fromkeys(noms)),
            "dob": dob,
            "opta": opta,
            "code": code,
            "photo": photo_pl_url(code),
            "src": "pl",
        })
    return out, {"joueurs": len(out)}


def collecter_pl(get: Callable[[str], Any] = _fetch_json) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    doc = get(FPL_BOOTSTRAP)
    return parse_pl_bootstrap(doc or {})


def parse_laliga_squad(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in (doc or {}).get("squads") or []:
        pers = p.get("person") or {}
        dob = (pers.get("date_of_birth") or "")[:10]
        noms = [x for x in (
            (pers.get("name") or "").strip(),
            (pers.get("nickname") or "").strip(),
            f"{(pers.get('firstname') or '').strip()} {(pers.get('lastname') or '').strip()}".strip(),
        ) if x]
        if not noms:
            continue
        opta_raw = str(p.get("opta_id") or "").strip().lstrip("p")
        opta = opta_raw if opta_raw.isdigit() else ""
        ph001 = (p.get("photos") or {}).get("001") or {}
        u = ""
        if isinstance(ph001, dict):
            u = photo_laliga_valide(ph001.get("256x278") or ph001.get("512x556") or ph001.get("128x139")) or ""
        if not u and not opta:
            continue
        out.append({
            "noms": list(dict.fromkeys(noms)),
            "dob": dob,
            "opta": opta,
            "photo": u,
            "src": "laliga",
        })
    return out


def _decouvrir_cle_laliga(get_text: Callable[[str], Optional[bytes]]) -> Optional[str]:
    raw = get_text("https://www.laliga.com/en-GB/laliga-easports/standing")
    if not raw:
        return None
    m = re.search(r'"backendSubscription"\s*:\s*"([^"]+)"', raw.decode("utf-8", "replace"))
    return m.group(1) if m else None


def collecter_laliga(get: Callable[..., Any] = _fetch_json,
                     get_bytes: Callable[[str], Optional[bytes]] = _fetch_bytes) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    cle = LALIGA_SUB_KEY_DEFAUT

    def call(ep: str) -> Any:
        nonlocal cle
        try:
            return get(LALIGA_BASE + ep, headers={"Ocp-Apim-Subscription-Key": cle})
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                nouvelle = _decouvrir_cle_laliga(lambda u: get_bytes(u))
                if nouvelle and nouvelle != cle:
                    cle = nouvelle
                    return get(LALIGA_BASE + ep, headers={"Ocp-Apim-Subscription-Key": cle})
            raise

    subs_doc = call("/api/v1/subscriptions?limit=20&offset=0") or {}
    slug = ""
    for s in subs_doc.get("subscriptions") or []:
        sl = str(s.get("slug") or "")
        if sl.startswith("laliga-easports-"):
            slug = sl
            break
    if not slug:
        an = date.today().year
        slug = f"laliga-easports-{an}"
    st = call(f"/api/v1/subscriptions/{slug}/standing") or {}
    teams = [((r.get("team") or {}).get("slug") or "") for r in st.get("standings") or []]
    teams = [t for t in teams if t]
    out: List[Dict[str, Any]] = []
    for t in teams:
        sq = call(f"/api/v1/teams/{t}/squad?subscription={slug}&limit=100")
        out.extend(parse_laliga_squad(sq or {}))
    return out, {"subscription": slug, "clubs": len(teams), "joueurs": len(out)}


def parse_seriea_players(players: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in players or []:
        prov = str(p.get("providerId") or "")
        opta_uuid = prov.split("opta:Player:", 1)[1] if prov.startswith("opta:Player:") else ""
        im = p.get("imagery") or {}
        u = None
        for k in ("playerImage_home_middle", "playerImage_home", "playerImage_home_celeb", "playerImage_home_left"):
            u = photo_seriea_valide(im.get(k))
            if u:
                break
        if not u:
            continue
        noms = [x for x in (
            (p.get("displayName") or "").strip(),
            f"{(p.get('mediaFirstName') or '').strip()} {(p.get('mediaLastName') or '').strip()}".strip(),
            (p.get("shortName") or "").strip(),
            (p.get("shirtName") or "").strip(),
        ) if x]
        if not noms:
            continue
        team_id = str((p.get("team") or {}).get("teamId") or "")
        out.append({
            "playerId": str(p.get("playerId") or ""),
            "opta_uuid": opta_uuid,
            "team_id": team_id,
            "bib": _bib_norm(p.get("bibNumber")),
            "noms": list(dict.fromkeys(noms)),
            "photo": u,
            "src": "seriea",
        })
    return out


def collecter_seriea(get: Callable[[str], Any] = _fetch_json) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    comp_enc = urllib.parse.quote(SERIEA_COMP_ID, safe="")
    se = get(f"{SERIEA_BASE}/competitions/{comp_enc}/seasons?locale=en-GB") or {}
    saisons = se.get("seasons") or []
    if not saisons:
        return [], {}
    s0 = max(saisons, key=lambda s: str(s.get("seasonName") or ""))
    sid_enc = urllib.parse.quote(str(s0.get("seasonId") or ""), safe="")
    brut: List[Dict[str, Any]] = []
    page = 1
    while page <= 40:
        d = get(f"{SERIEA_BASE}/seasons/{sid_enc}/stats/players?locale=en-GB&page={page}") or {}
        brut.extend(d.get("players") or [])
        pag = d.get("pagination") or {}
        if pag.get("isLastPage", True):
            break
        page += 1
    out = parse_seriea_players(brut)
    return out, {"saison": s0.get("seasonName"), "pages": page, "joueurs": len(out)}


# ------------------------------------------------------------------------------
# Rapprochements par preuve (LFP, PL, LaLiga, Reep CC0, Serie A)
# ------------------------------------------------------------------------------
def dedupliquer_ligue(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Fusionne les doublons d'un même joueur transféré en cours de saison (même `opta` ou même `code`)."""
    par_cle: Dict[str, Dict[str, Any]] = {}
    sans_cle: List[Dict[str, Any]] = []
    for r in records:
        cle = r.get("opta") or r.get("code") or ""
        if not cle:
            sans_cle.append(r)
            continue
        cur = par_cle.get(cle)
        if cur is None:
            par_cle[cle] = dict(r, noms=list(r.get("noms") or []))
        else:
            if not cur.get("photo") and r.get("photo"):
                cur["photo"] = r["photo"]
            if not cur.get("dob") and r.get("dob"):
                cur["dob"] = r["dob"]
            for nm in r.get("noms") or []:
                if nm not in cur["noms"]:
                    cur["noms"].append(nm)
    return list(par_cle.values()) + sans_cle


def relier_par_dob(nos: List[Dict[str, Any]], records: List[Dict[str, Any]],
                   nom_concorde: Callable[[str, str], bool] = encyclo_joueurs.nom_concorde
                   ) -> Tuple[Dict[str, Dict[str, str]], Dict[str, str]]:
    """Rapprochement strict `date de naissance exacte + nom concordant` à candidat unique.
    Retourne `(photos: {pid: {url, src}}, optas: {pid: opta_num})`."""
    propres = dedupliquer_ligue(records)
    par_dob: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in propres:
        d = (r.get("dob") or "")[:10]
        if len(d) == 10:
            par_dob[d].append(r)
    photos: Dict[str, Dict[str, str]] = {}
    optas: Dict[str, str] = {}
    for x in nos:
        nais = (x.get("naissance") or "")[:10]
        if len(nais) != 10:
            continue
        cands = [r for r in par_dob.get(nais, [])
                 if any(nom_concorde(x.get("nom") or "", nm) for nm in (r.get("noms") or []))]
        if len(cands) != 1:
            continue
        r = cands[0]
        pid = x["id"]
        if r.get("opta"):
            optas[pid] = r["opta"]
        if r.get("photo"):
            photos[pid] = {"url": r["photo"], "src": r["src"], **({"code": r["code"]} if r.get("code") else {})}
    return photos, optas


def relier_lfp_sans_dob(nos: List[Dict[str, Any]], lfp_recs: List[Dict[str, Any]],
                        deja_relies: Set[str],
                        exclus_urls: Optional[Set[str]] = None,
                        exclus_optas: Optional[Set[str]] = None) -> Tuple[Dict[str, Dict[str, str]], Dict[str, str]]:
    """Repli L1/L2 sans date de naissance : nom complet (>= 2 mots) unique côté LFP et côté L1/L2."""
    propres = dedupliquer_ligue(lfp_recs)
    lfp_par_nom: Dict[Tuple[str, ...], List[Dict[str, Any]]] = defaultdict(list)
    for r in propres:
        cles = {tuple(encyclo_joueurs.mots(nm)) for nm in (r.get("noms") or [])}
        for cle in cles:
            if len(cle) >= 2:
                lfp_par_nom[cle].append(r)

    l12_par_nom: Dict[Tuple[str, ...], List[Dict[str, Any]]] = defaultdict(list)
    for x in nos:
        ligues = x.get("ligues") or []
        if "fl1" not in ligues and "fl2" not in ligues:
            continue
        if x["id"] in deja_relies:
            continue
        cle = tuple(encyclo_joueurs.mots(x.get("nom") or ""))
        if len(cle) >= 2:
            l12_par_nom[cle].append(x)

    photos: Dict[str, Dict[str, str]] = {}
    optas: Dict[str, str] = {}
    for cle, joueurs in l12_par_nom.items():
        if len(joueurs) != 1:
            continue
        x = joueurs[0]
        if (x.get("naissance") or "").strip():
            continue
        cands = lfp_par_nom.get(cle, [])
        if len(cands) != 1:
            continue
        r = cands[0]
        if exclus_optas and r.get("opta") and r["opta"] in exclus_optas:
            continue
        if exclus_urls and r.get("photo") and r["photo"] in exclus_urls:
            continue
        pid = x["id"]
        if r.get("opta"):
            optas[pid] = r["opta"]
        if r.get("photo"):
            photos[pid] = {"url": r["photo"], "src": r["src"], **({"code": r["code"]} if r.get("code") else {})}
    return photos, optas


def _canon(rid: str, redir: Dict[str, str]) -> str:
    vus = set()
    while rid in redir and rid not in vus:
        vus.add(rid)
        rid = redir[rid]
    return rid


def _flux_lignes(raw: bytes) -> io.BytesIO:
    return io.BytesIO(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def parser_reep_flux(redir_gz: bytes, overlay_gz: bytes, bridges_flux: Iterable[bytes],
                     needed_tms: Optional[Set[str]] = None) -> Dict[str, Any]:
    """Parse les fichiers CSV Reep v1 (compressés gzip ou déjà décompressés par `_fetch_bytes`)."""
    redir: Dict[str, str] = {}
    with _flux_lignes(redir_gz) as gz:
        next(gz, None)
        for ln in gz:
            p = ln.decode("utf-8", "replace").strip().split(",", 1)
            if len(p) == 2 and p[0] and p[1]:
                redir[p[0]] = p[1]

    qid_to_reep: Dict[str, str] = {}
    with _flux_lignes(overlay_gz) as gz:
        next(gz, None)
        for ln in gz:
            p = ln.decode("utf-8", "replace").strip().split(",")
            if len(p) >= 3 and p[2] == "player":
                qid_to_reep[p[1]] = _canon(p[0], redir)

    tm_to_reep: Dict[str, str] = {}
    reep_to_tm: Dict[str, str] = {}
    uefa_to_reep: Dict[str, str] = {}
    opta_num_to_reep: Dict[str, str] = {}
    reep_to_opta_num: Dict[str, str] = {}
    reep_to_opta_uuid: Dict[str, str] = {}
    reep_to_fotmob: Dict[str, str] = {}

    for raw_ln in bridges_flux:
        if raw_ln.endswith(b"\r\n"):
            raw_ln = raw_ln[:-2]
        elif raw_ln.endswith(b"\n"):
            raw_ln = raw_ln[:-1]
        if not raw_ln.endswith(b",player"):
            continue
        parts = raw_ln[:-7].split(b",")
        if len(parts) != 4:
            continue
        prov = parts[1]
        ns = parts[2]
        if prov == b"fotmob" and ns == b"person":
            rid = _canon(parts[0].decode("ascii", "ignore"), redir)
            fid = parts[3].decode("ascii", "ignore")
            if rid and fid.isdigit():
                reep_to_fotmob[rid] = fid
        elif prov == b"transfermarkt" and ns == b"spieler":
            rid = _canon(parts[0].decode("ascii", "ignore"), redir)
            tid = parts[3].decode("ascii", "ignore")
            if rid and tid.isdigit():
                if needed_tms is None or tid in needed_tms:
                    tm_to_reep[tid] = rid
                reep_to_tm[rid] = tid
        elif prov == b"uefa" and ns == b"player":
            rid = _canon(parts[0].decode("ascii", "ignore"), redir)
            uid = parts[3].decode("ascii", "ignore")
            if rid and uid:
                uefa_to_reep[uid] = rid
        elif prov == b"opta" or (prov == b"fifa" and ns == b"person"):
            # Reep ne publie plus de fournisseur `opta` (mesuré le 22/12/2026 : 0 ligne) : l'identifiant Opta « person » (UUID de 24-25 caractères,
            # = `providerId` « opta:Player:<uuid> » de la Lega Serie A) y figure sous `fifa / person` (ex. Francesco Pio Esposito : 1v6nfd46wx11jbfertslccbo4).
            # Égalité EXACTE de l'identifiant seulement ; un identifiant `opta` explicite garde la priorité.
            rid = _canon(parts[0].decode("ascii", "ignore"), redir)
            ext = parts[3].decode("ascii", "ignore")
            if rid and ext:
                if ns == b"person" and prov == b"fifa":
                    reep_to_opta_uuid.setdefault(rid, ext)
                elif ns == b"person":
                    reep_to_opta_uuid[rid] = ext
                elif ns == b"person_numeric":
                    opta_num_to_reep[ext] = rid
                    reep_to_opta_num[rid] = ext

    return {
        "redir": redir,
        "qid_to_reep": qid_to_reep,
        "tm_to_reep": tm_to_reep,
        "reep_to_tm": reep_to_tm,
        "uefa_to_reep": uefa_to_reep,
        "opta_num_to_reep": opta_num_to_reep,
        "reep_to_opta_num": reep_to_opta_num,
        "reep_to_opta_uuid": reep_to_opta_uuid,
        "reep_to_fotmob": reep_to_fotmob,
    }


def charger_reep(needed_tms: Optional[Set[str]] = None) -> Tuple[Optional[Dict[str, Any]], str]:
    """Télécharge et parse en streaming le registre CC0 Reep v1."""
    stamp = ""
    try:
        lj = _fetch_json(REEP_LATEST, timeout=15) or {}
        stamp = str(lj.get("stamp") or "")
    except Exception:
        pass
    redir_gz = _fetch_bytes(REEP_CSV + "redirects", timeout=30)
    overlay_gz = _fetch_bytes(REEP_CSV + "overlay_links", timeout=30)
    if not redir_gz or not overlay_gz:
        return None, stamp
    req = urllib.request.Request(REEP_CSV + "bridges", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as resp:
        with gzip.GzipFile(fileobj=resp) as gz:
            data = parser_reep_flux(redir_gz, overlay_gz, gz, needed_tms=needed_tms)
    return data, stamp


def resoudre_reep(nos: List[Dict[str, Any]], reep: Dict[str, Any],
                  optas_connus: Dict[str, str]) -> Dict[str, str]:
    """Associe chaque joueur à son `reep_id` unique par preuves concordantes (rejet si conflit)."""
    qid_to_reep = reep.get("qid_to_reep") or {}
    tm_to_reep = reep.get("tm_to_reep") or {}
    uefa_to_reep = reep.get("uefa_to_reep") or {}
    opta_num_to_reep = reep.get("opta_num_to_reep") or {}

    out: Dict[str, str] = {}
    for x in nos:
        pid = x["id"]
        cands: Set[str] = set()
        q = x.get("qid") or ""
        if q and q in qid_to_reep:
            cands.add(qid_to_reep[q])
        tid = x.get("tm_id") or ""
        if tid and tid in tm_to_reep:
            cands.add(tm_to_reep[tid])
        for uid in x.get("uefa_ids") or []:
            if uid in uefa_to_reep:
                cands.add(uefa_to_reep[uid])
        onum = optas_connus.get(pid) or ""
        if onum and onum in opta_num_to_reep:
            cands.add(opta_num_to_reep[onum])
        if len(cands) == 1:
            out[pid] = next(iter(cands))
    return out


def relier_par_reep_opta_num(nos: List[Dict[str, Any]], reep_de: Dict[str, str], reep: Dict[str, Any],
                              records: List[Dict[str, Any]],
                              deja_resolus: Optional[Dict[str, Dict[str, str]]] = None
                              ) -> Dict[str, Dict[str, str]]:
    """Complète LFP / PL / LaLiga par `opta/person_numeric` via Reep quand la date manquait (sauf contradiction)."""
    propres = dedupliquer_ligue(records)
    par_opta: Dict[str, Dict[str, Any]] = {r["opta"]: r for r in propres if r.get("opta")}
    r2opta = reep.get("reep_to_opta_num") or {}
    out: Dict[str, Dict[str, str]] = {}
    deja = deja_resolus or {}
    for x in nos:
        pid = x["id"]
        if pid in deja:
            continue
        rid = reep_de.get(pid)
        onum = r2opta.get(rid or "")
        r = par_opta.get(onum or "")
        if not r or not r.get("photo"):
            continue
        dob_r = (r.get("dob") or "")[:10]
        dob_x = (x.get("naissance") or "")[:10]
        if dob_r and dob_x and dob_r != dob_x:
            continue
        out[pid] = {"url": r["photo"], "src": r["src"], **({"code": r["code"]} if r.get("code") else {})}
    return out


def relier_seriea(nos: List[Dict[str, Any]], sa_records: List[Dict[str, Any]],
                  reep_de: Dict[str, str], reep: Dict[str, Any],
                  nom_concorde: Callable[[str, str], bool] = encyclo_joueurs.nom_concorde
                  ) -> Dict[str, Dict[str, str]]:
    """1. Preuve Reep `opta/person` UUID ; 2. Club prouvé (>= 3 preuves, >= 50 %, unique) + maillot + nom."""
    par_uuid: Dict[str, Dict[str, Any]] = {}
    par_team: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in sa_records:
        if r.get("opta_uuid"):
            par_uuid[r["opta_uuid"]] = r
        if r.get("team_id"):
            par_team[r["team_id"]].append(r)

    r2uuid = reep.get("reep_to_opta_uuid") or {}
    out: Dict[str, Dict[str, str]] = {}
    votes: Dict[str, Counter] = defaultdict(Counter)

    for x in nos:
        pid = x["id"]
        rid = reep_de.get(pid)
        uuid = r2uuid.get(rid or "")
        r = par_uuid.get(uuid or "")
        if r and r.get("photo"):
            out[pid] = {"url": r["photo"], "src": "seriea"}
            if "sa" in (x.get("ligues") or []) and r.get("team_id"):
                for cid, _num in x.get("clubs") or []:
                    votes[r["team_id"]][cid] += 1

    club_par_sdp: Dict[str, str] = {}
    claimers: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
    for sdp_tid, cnt in votes.items():
        tot = sum(cnt.values())
        if tot < SEUIL_CLUB_SA:
            continue
        top = cnt.most_common(2)
        cid, n_top = top[0]
        if n_top < SEUIL_CLUB_SA or (n_top / tot) < PART_CLUB_SA:
            continue
        if len(top) > 1 and top[1][1] == n_top:
            continue
        claimers[cid].append((sdp_tid, n_top))

    for cid, lst in claimers.items():
        lst.sort(key=lambda t: t[1], reverse=True)
        if len(lst) > 1 and lst[0][1] == lst[1][1]:
            continue
        club_par_sdp[lst[0][0]] = cid

    sdp_par_club = {v: k for k, v in club_par_sdp.items()}

    for x in nos:
        pid = x["id"]
        if pid in out or "sa" not in (x.get("ligues") or []):
            continue
        cands: List[Dict[str, Any]] = []
        for cid, num in x.get("clubs") or []:
            num_n = _bib_norm(num)
            if not num_n or cid not in sdp_par_club:
                continue
            tid = sdp_par_club[cid]
            for r in par_team.get(tid, []):
                if r.get("bib") == num_n and any(nom_concorde(x.get("nom") or "", nm) for nm in (r.get("noms") or [])):
                    cands.append(r)
        uniques = {r["photo"]: r for r in cands if r.get("photo")}
        if len(uniques) == 1:
            r = next(iter(uniques.values()))
            out[pid] = {"url": r["photo"], "src": "seriea"}
    return out


# ------------------------------------------------------------------------------
# Vérification HTTP HEAD == 200 (PL + FotMob, mise en cache 30 j hors erreurs réseau)
# ------------------------------------------------------------------------------
def verifier_head(cibles: Dict[str, str], cache_head: Dict[str, Any], auj: date, fin: float,
                  check_fn: Optional[Callable[[str], Optional[bool]]] = None) -> Dict[str, bool]:
    """Vérifie HTTP 200 sur `{cle: url}` avec cache 30 jours. Erreurs réseau/timeout non cachées."""
    a_tester: List[Tuple[str, str]] = []
    res: Dict[str, bool] = {}
    for cle, url in sorted(cibles.items()):
        c = cache_head.get(cle)
        if _cache_frais(c, auj, JOURS_CACHE):
            res[cle] = bool(c.get("ok"))
        else:
            a_tester.append((cle, url))

    def defaut_check(url: str) -> Optional[bool]:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA_FOTMOB if "fotmob.com" in url else UA})
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                return r.status == 200
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return False
            return None
        except Exception:
            return None

    fn = check_fn or defaut_check
    if a_tester:
        maj = auj.isoformat()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            # Par lots de 60 : le budget est revérifié entre deux lots (reprise au passage suivant, cache 30 jours).
            for i in range(0, len(a_tester), 60):
                if time.time() > fin:
                    break
                lots = [(cle, ex.submit(fn, url)) for cle, url in a_tester[i:i + 60]]
                for cle, fut in lots:
                    try:
                        ok = fut.result(timeout=12)
                    except Exception:
                        ok = None
                    if ok is not None:
                        cache_head[cle] = {"ok": 1 if ok else 0, "lu": maj}
                        res[cle] = ok
    return res


# ------------------------------------------------------------------------------
# Arbitrage de priorité, statistiques et écriture
# ------------------------------------------------------------------------------
def decompresser(doc: Dict[str, Any]) -> Dict[str, List[str]]:
    """Inverse de `compresser_prefixes` appliqué à un `photos.json` : {id: [url, source]}."""
    tb = doc.get("b") or []
    ts = doc.get("s") or []
    out: Dict[str, List[str]] = {}
    for pid, ent in (doc.get("p") or {}).items():
        if not (isinstance(ent, list) and len(ent) >= 2 and isinstance(ent[0], str)):
            continue
        val, tail = ent[0], ""
        m = re.match(r"^(.*)\|(\d+)$", val)
        if m and int(m.group(2)) < len(ts):
            val, tail = m.group(1), ts[int(m.group(2))]
        mt = re.match(r"^(\d+:[0-9a-f]/[0-9a-f]{2}/)([^/]+)/(\d+px-)\*$", val)
        if mt:
            val = mt.group(1) + mt.group(2) + "/" + mt.group(3) + mt.group(2)
        mb = re.match(r"^(\d+):(.*)$", val)
        if mb and int(mb.group(1)) < len(tb):
            val = tb[int(mb.group(1))] + mb.group(2)
        out[pid] = [val + tail, ent[1]]
    return out


def charger_photos(donnees: str) -> Dict[str, List[str]]:
    """Photos choisies publiées dans `donnees`/championnats/photos/photos.json ({} si absent ou d'une règle sans `ordre`)."""
    doc = _lire_json(os.path.join(donnees, DOSSIER, "photos.json"))
    if not isinstance(doc.get("ordre"), list):
        return {}
    return {k: v for k, v in decompresser(doc).items() if isinstance(v[0], str) and v[0].startswith("https://")}


def calculer_etat(nos: List[Dict[str, Any]], choix: Dict[str, Tuple[str, str]]) -> Dict[str, Any]:
    """Mesure globale, par pool et par ligue : avant (primaire ou Commons) / repli par source / sans après.

    `choix` = {id: (url, source)} : la photo FINALEMENT retenue (ordre de couverture) pour chaque joueur qui en a une.
    `par_source_repli` ne compte que les joueurs sans photo primaire ni Commons (sources de repli) ;
    `par_source_choisie` compte la source retenue pour tous les joueurs."""
    def nouveau_bloc() -> Dict[str, Any]:
        return {
            "total": 0,
            "avec_photo_avant": 0,
            "par_source_repli": {s: 0 for s in ORDRE_REPLI},
            "sans_photo_apres": 0,
            "pct_sans_photo_avant": 0.0,
            "pct_sans_photo_apres": 0.0,
        }

    g = nouveau_bloc()
    g["par_source_choisie"] = {}
    par_pool = {p: nouveau_bloc() for p in ("championnats", "internationales", "uefa")}
    par_ligue = {lg: nouveau_bloc() for lg in LIGUES_ORDRE}

    def ajouter(b: Dict[str, Any], avant: bool, src_repli: Optional[str], a_choix: bool) -> None:
        b["total"] += 1
        if avant:
            b["avec_photo_avant"] += 1
        elif src_repli in b["par_source_repli"]:
            b["par_source_repli"][src_repli] += 1
        elif not a_choix:
            b["sans_photo_apres"] += 1

    for x in nos:
        pid = x["id"]
        avant = bool(x.get("a_photo"))
        ch = choix.get(pid)
        src_repli = ch[1] if (ch and not avant) else None
        if ch:
            g["par_source_choisie"][ch[1]] = g["par_source_choisie"].get(ch[1], 0) + 1
        ajouter(g, avant, src_repli, bool(ch))
        for p in x.get("sources") or []:
            if p in par_pool:
                ajouter(par_pool[p], avant, src_repli, bool(ch))
        for lg in x.get("ligues") or []:
            if lg in par_ligue:
                ajouter(par_ligue[lg], avant, src_repli, bool(ch))

    def finaliser(b: Dict[str, Any]) -> None:
        tot = b["total"]
        b["pct_sans_photo_avant"] = round(100.0 * (tot - b["avec_photo_avant"]) / tot, 2) if tot else 0.0
        b["pct_sans_photo_apres"] = round(100.0 * b["sans_photo_apres"] / tot, 2) if tot else 0.0

    finaliser(g)
    for b in par_pool.values():
        finaliser(b)
    for b in par_ligue.values():
        finaliser(b)
    return {**g, "par_pool": par_pool, "par_ligue": par_ligue}


def choisir_photos(candidats: Dict[str, Dict[str, str]]) -> Tuple[List[str], Dict[str, int], Dict[str, Tuple[str, str]]]:
    """`candidats` = {id: {source: url}} (UNE entrée par joueur, uniquement des photos valides).

    Couverture d'une source = nombre de joueurs pour qui elle a une photo valide ; ordre = couverture décroissante,
    égalité départagée par `ORDRE_FIXE`. Chaque joueur reçoit la photo de la première source de cet ordre qui l'a.
    Retourne (ordre, couverture, {id: (url, source)})."""
    cov: Dict[str, int] = {}
    for c in candidats.values():
        for src in c:
            cov[src] = cov.get(src, 0) + 1
    rang_fixe = {s: i for i, s in enumerate(ORDRE_FIXE)}
    ordre = sorted(cov, key=lambda s: (-cov[s], rang_fixe.get(s, 99), s))
    choix: Dict[str, Tuple[str, str]] = {}
    for pid, c in candidats.items():
        for src in ordre:
            if c.get(src):
                choix[pid] = (c[src], src)
                break
    return ordre, {s: cov[s] for s in ordre}, choix


def compresser_prefixes(p_map: Dict[str, List[str]], min_occ: int = 5,
                        min_gain: int = 64) -> Tuple[List[str], List[str], Dict[str, List[str]]]:
    """Factorise les préfixes (`b`), suffixes de requête (`s`) et doublons de nom miniature Wikimedia sans perte."""
    urls_https = [v[0] for v in p_map.values() if isinstance(v, list) and v and isinstance(v[0], str) and v[0].startswith("https://")]
    restant = list(urls_https)
    choisis: List[Tuple[str, int]] = []
    while restant:
        comptes: Counter[str] = Counter()
        for u in restant:
            base = u.split("?", 1)[0]
            pos = 8
            while True:
                i = base.find("/", pos)
                if i < 0:
                    break
                comptes[base[: i + 1]] += 1
                pos = i + 1
        meilleur_pref, meilleur_gain, meilleur_cnt = "", 0, 0
        for pref, cnt in comptes.items():
            if cnt < min_occ:
                continue
            gain = cnt * (len(pref) - 4) - (len(pref) + 4)
            if gain > meilleur_gain or (gain == meilleur_gain and len(pref) > len(meilleur_pref)):
                meilleur_pref, meilleur_gain, meilleur_cnt = pref, gain, cnt
        if not meilleur_pref or meilleur_gain < min_gain:
            break
        choisis.append((meilleur_pref, meilleur_cnt))
        restant = [u for u in restant if not u.startswith(meilleur_pref)]

    choisis.sort(key=lambda t: (-t[1], -len(t[0]), t[0]))
    table_b = [p for p, _ in choisis]
    par_long = sorted(enumerate(table_b), key=lambda t: (-len(t[1]), t[0]))

    comptes_s: Counter[str] = Counter()
    for u in urls_https:
        if "?" in u and "|" not in u:
            comptes_s[u[u.index("?"):]] += 1
    choisis_s = [
        (q, cnt) for q, cnt in comptes_s.items()
        if cnt >= min_occ and (cnt * (len(q) - 3) - (len(q) + 4)) >= min_gain
    ]
    choisis_s.sort(key=lambda t: (-t[1], -len(t[0]), t[0]))
    table_s = [q for q, _ in choisis_s]

    out: Dict[str, List[str]] = {}
    for pid, ent in p_map.items():
        u, src = ent[0], ent[1]
        remp = u
        sfx = ""
        if isinstance(u, str) and u.startswith("https://"):
            for idx, pref in par_long:
                if u.startswith(pref):
                    remp = f"{idx}:{u[len(pref):]}"
                    break
            if "|" not in remp:
                for si, q in enumerate(table_s):
                    if remp.endswith(q):
                        remp = remp[:-len(q)]
                        sfx = f"|{si}"
                        break
            if "*" not in remp:
                m = re.match(r"^(\d+:[0-9a-f]/[0-9a-f]{2}/)([^/]+)/(\d+px-)\2$", remp)
                if m:
                    remp = f"{m.group(1)}{m.group(2)}/{m.group(3)}*"
        out[pid] = [remp + sfx, src]
    return table_b, table_s, out


def mettre_a_jour(donnees: str, maintenant: Optional[datetime] = None, forcer: bool = False,
                  coupes: Optional[str] = None, budget_s: float = BUDGET_DEFAUT_S,
                  avec_reep: bool = True, avec_lfp: bool = True, avec_ligues: bool = True,
                  avec_effectifs: bool = True, check_head: Optional[Callable[[str], Optional[bool]]] = None,
                  lire_fotmob: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
                  ligues_effectifs: Optional[List[str]] = None, max_equipes: Optional[int] = None) -> Dict[str, Any]:
    """Construit `championnats/photos/{photos,etat,cache}.json`. Jamais bloquant pour l'appelant."""
    maintenant = maintenant or datetime.now(timezone.utc)
    auj = maintenant.date()
    fin = time.time() + max(30.0, float(budget_s))
    base = os.path.join(donnees, DOSSIER)
    etat_prec = _lire_json(os.path.join(base, "etat.json"))

    if not forcer and etat_prec.get("regle") == REGLE and etat_prec.get("maj"):
        try:
            age_s = (maintenant - datetime.fromisoformat(str(etat_prec["maj"]).replace("Z", "+00:00"))).total_seconds()
            if age_s < RELIRE_H * 3600:
                return {"ecrit": False, "saute": True}
        except Exception:
            pass

    nos = collecter_joueurs(donnees, coupes=coupes)
    if not nos:
        print("[WARN] Photos : aucun joueur collecté, rien ne change")
        return {"ecrit": False}

    cache = _lire_json(os.path.join(base, "cache.json"))
    cache_lfp: Dict[str, Any] = cache.get("lfp") if isinstance(cache.get("lfp"), dict) else {}
    cache_head: Dict[str, Any] = cache.get("head") if isinstance(cache.get("head"), dict) else {}
    versions: Dict[str, Any] = {}

    lfp_recs: List[Dict[str, Any]] = []
    if avec_lfp:
        try:
            lfp_recs, versions["lfp"] = collecter_lfp(cache_lfp, auj, min(fin, time.time() + 0.65 * budget_s))
            print(f"[PHOTOS] LFP : {len(lfp_recs)} joueur(s) chargés (saisons={versions['lfp'].get('saisons')})")
        except Exception as e:
            print(f"[WARN] Photos LFP ignorées ({e})")

    pl_recs: List[Dict[str, Any]] = []
    if avec_ligues:
        try:
            pl_recs, versions["pl"] = collecter_pl()
            print(f"[PHOTOS] Premier League (FPL) : {len(pl_recs)} joueur(s)")
        except Exception as e:
            print(f"[WARN] Photos Premier League ignorées ({e})")

    laliga_recs: List[Dict[str, Any]] = []
    if avec_ligues:
        try:
            laliga_recs, versions["laliga"] = collecter_laliga()
            print(f"[PHOTOS] LaLiga : {len(laliga_recs)} joueur(s)")
        except Exception as e:
            print(f"[WARN] Photos LaLiga ignorées ({e})")

    sa_recs: List[Dict[str, Any]] = []
    if avec_ligues:
        try:
            sa_recs, versions["seriea"] = collecter_seriea()
            print(f"[PHOTOS] Lega Serie A : {len(sa_recs)} joueur(s)")
        except Exception as e:
            print(f"[WARN] Photos Lega Serie A ignorées ({e})")

    # 0. Effectifs FotMob (championnats lus sur ESPN) : identifiant FotMob de nos joueurs sans photo, rapprochement strict (fotmob_effectifs.py)
    fm_liens: Dict[str, Dict[str, str]] = {}
    bilan_effectifs: Dict[str, Any] = {}
    if avec_effectifs:
        try:
            sans = [x for x in nos if not x.get("a_photo") and not x.get("tm_photo") and not x.get("fm_id") and not x.get("fm_url_id")]
            fm_liens, bilan_effectifs = fotmob_effectifs.collecter(
                donnees, sans, auj, min(fin, time.time() + 0.4 * budget_s), ligues_demandees=ligues_effectifs,
                max_equipes=max_equipes, **({"lire": lire_fotmob} if lire_fotmob else {}))
            par_id = {x["id"]: x for x in nos}
            n_dob = 0
            for pid, c in fm_liens.items():
                x = par_id.get(pid)
                if x is not None and c.get("dob") and not (x.get("naissance") or "").strip():
                    x["naissance"] = c["dob"]          # comble une naissance absente, n'écrase jamais une naissance connue
                    n_dob += 1
            print(f"[PHOTOS] Effectifs FotMob : {len(fm_liens)} joueur(s) reliés, {n_dob} naissance(s) comblée(s), "
                  f"{bilan_effectifs.get('pages', 0)} page(s) lue(s)")
        except Exception as e:
            print(f"[WARN] Photos : effectifs FotMob ignorés ({e})")

    # 1. Rapprochements directs par date de naissance + nom concordant (LFP, PL, LaLiga)
    lfp_ph, lfp_op = relier_par_dob(nos, lfp_recs) if lfp_recs else ({}, {})
    if lfp_recs:
        lfp_ph2, lfp_op2 = relier_lfp_sans_dob(
            nos, lfp_recs, set(lfp_ph) | set(lfp_op),
            exclus_urls={v["url"] for v in lfp_ph.values() if v.get("url")},
            exclus_optas=set(lfp_op.values()),
        )
        lfp_ph.update(lfp_ph2)
        lfp_op.update(lfp_op2)
    pl_ph, pl_op = relier_par_dob(nos, pl_recs) if pl_recs else ({}, {})
    laliga_ph, laliga_op = relier_par_dob(nos, laliga_recs) if laliga_recs else ({}, {})

    optas_connus: Dict[str, str] = {}
    for d in (laliga_op, pl_op, lfp_op):
        for pid, op in d.items():
            if pid not in optas_connus:
                optas_connus[pid] = op

    # 2. Pont CC0 Reep v1 -> opta_num / Serie A / TM (salimt) / FotMob
    reep: Optional[Dict[str, Any]] = None
    reep_de: Dict[str, str] = {}
    if avec_reep:
        try:
            needed_tms = {x["tm_id"] for x in nos if x.get("tm_id")}
            reep, stamp = charger_reep(needed_tms=needed_tms)
            versions["reep"] = stamp
            if reep:
                reep_de = resoudre_reep(nos, reep, optas_connus)
                print(f"[PHOTOS] Reep ({stamp}) : {len(reep_de)}/{len(nos)} joueur(s) reliés")
        except Exception as e:
            print(f"[WARN] Photos Reep ignorées ({e})")

    if reep and reep_de:
        if lfp_recs:
            lfp_ph.update(relier_par_reep_opta_num(nos, reep_de, reep, lfp_recs, lfp_ph))
        if pl_recs:
            pl_ph.update(relier_par_reep_opta_num(nos, reep_de, reep, pl_recs, pl_ph))
        if laliga_recs:
            laliga_ph.update(relier_par_reep_opta_num(nos, reep_de, reep, laliga_recs, laliga_ph))

    sa_ph: Dict[str, Dict[str, str]] = {}
    if sa_recs:
        sa_ph = relier_seriea(nos, sa_recs, reep_de, reep or {})

    # 3. Vérification HTTP HEAD 200 pour Premier League (avant arbitrage final)
    if pl_ph:
        cibles_pl = {f"pl:{v['code']}": v["url"] for v in pl_ph.values() if v.get("code")}
        ok_pl = verifier_head(cibles_pl, cache_head, auj, fin)
        pl_ph = {pid: v for pid, v in pl_ph.items() if ok_pl.get(f"pl:{v.get('code')}")}

    # 4. Sources de ligues : photos valides de TOUS les joueurs (plus seulement des sans-photo)
    cands: Dict[str, Dict[str, str]] = {}
    for x in nos:
        c: Dict[str, str] = {}
        for src, u in (x.get("prim") or {}).items():
            c[src] = u
        if x.get("wd_photo"):
            c["commons"] = x["wd_photo"]
        if x.get("tm_photo"):
            c["tm"] = x["tm_photo"]
        cands[x["id"]] = c
    for src_nom, dico in (("lfp", lfp_ph), ("pl", pl_ph), ("laliga", laliga_ph), ("seriea", sa_ph)):
        for pid, v in dico.items():
            if pid in cands and v.get("url"):
                cands[pid].setdefault(src_nom, v["url"])

    # 5. Transfermarkt via Reep + `salimt` (un seul fichier, aucune requête par joueur)
    if reep and reep_de:
        r2tm = reep.get("reep_to_tm") or {}
        manquants_tm = [x for x in nos if "tm" not in cands[x["id"]] and r2tm.get(reep_de.get(x["id"], ""))]
        if manquants_tm:
            su = transfermarkt.salimt_url()
            sal_map: Dict[str, Dict[str, str]] = {}
            if su:
                try:
                    raw, _ = transfermarkt._ouvrir(su, essais=1, timeout=45, silencieux_404=True)
                    sal_map = transfermarkt.charger_salimt(raw)
                    versions["salimt"] = len(sal_map)
                except Exception as e:
                    print(f"[WARN] Photos salimt (repli Reep) ignoré ({e})")
            for x in manquants_tm:
                tid = r2tm[reep_de[x["id"]]]
                prof = sal_map.get(tid) or {}
                dob_tm = (prof.get("date_of_birth") or "")[:10]
                if x.get("naissance") and dob_tm and x["naissance"] != dob_tm:
                    continue
                u = transfermarkt.photo_tm_valide(prof.get("image_url"))
                if u:
                    cands[x["id"]]["tm"] = u

    # 6. FotMob : identifiant propre (joueurs de championnats FotMob, y compris partis, ou URL FotMob déclarée), sinon Reep, sinon effectifs FotMob ;
    #    HEAD == 200 obligatoire (cache 30 jours). Les joueurs sans AUCUNE autre photo d'abord, puis les autres tant que le budget le permet ;
    #    le reste est repris au passage suivant (`fotmob_non_verifies`). Une photo FotMob déclarée n'est JAMAIS comptée avant d'avoir répondu 200.
    fotmob_non_verifies = 0
    r2fm = (reep.get("reep_to_fotmob") or {}) if (reep and reep_de) else {}
    cands_fm: Dict[str, Tuple[str, str]] = {}
    conflits_fm = 0
    for x in nos:
        pid = x["id"]
        fid = x.get("fm_id") or x.get("fm_url_id") or ""
        if not fid:
            fid = r2fm.get(reep_de.get(pid) or "") or ""
            lien = fm_liens.get(pid)
            if lien and fid and lien["fid"] != fid:
                conflits_fm += 1                       # Reep et effectifs FotMob se contredisent : Reep seul est gardé
            elif lien and not fid:
                fid = lien["fid"]
        if fid:
            cands_fm[pid] = (fid, photo_fotmob_url(fid))
    prioritaires = {f"fotmob:{fid}": u for pid, (fid, u) in cands_fm.items() if not cands[pid]}
    autres = {f"fotmob:{fid}": u for pid, (fid, u) in cands_fm.items() if cands[pid]}
    ok_fm: Dict[str, bool] = {}
    for lot in (prioritaires, autres):
        if lot:
            ok_fm.update(verifier_head(lot, cache_head, auj, fin, check_fn=check_head))
    for pid, (fid, u) in cands_fm.items():
        r = ok_fm.get(f"fotmob:{fid}")
        if r:
            cands[pid]["fotmob"] = u
        elif r is None:
            fotmob_non_verifies += 1
    if fotmob_non_verifies:
        print(f"[PHOTOS] FotMob : {fotmob_non_verifies} photo(s) pas encore vérifiée(s) (reprise au prochain passage)")
    if conflits_fm:
        print(f"[PHOTOS] FotMob : {conflits_fm} rapprochement(s) par effectif écarté(s) (contredits par Reep)")

    # 7. Ordre par couverture décroissante, une photo par joueur (première source de l'ordre qui l'a)
    ordre, couverture, choix_etat = choisir_photos(cands)
    print(f"[PHOTOS] Couverture par source : {couverture} ; ordre {ordre}")
    par_pid: Dict[str, List[str]] = {pid: [u, src] for pid, (u, src) in choix_etat.items()}

    pids_prim = {x["id"] for x in nos}
    p_map: Dict[str, List[str]] = dict(par_pid)
    for x in nos:
        ent = par_pid.get(x["id"])
        if not ent:
            continue
        for aid in x.get("ids") or []:
            sa = str(aid or "")
            if sa and sa not in p_map and sa not in pids_prim:
                p_map[sa] = ent

    table_b, table_s, p_comp = compresser_prefixes(p_map)
    horo = maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")
    stats = calculer_etat(nos, choix_etat)
    photos_doc = {
        "regle": REGLE,
        "maj": horo,
        "ordre": ordre,
        "couverture": couverture,
        "sources": SOURCES_CREDITS,
        "b": table_b,
        "s": table_s,
        "p": dict(sorted(p_comp.items())),
    }
    etat_doc = {
        "regle": REGLE,
        "maj": horo,
        "ordre": ordre,
        "couverture": couverture,
        "fotmob_non_verifies": fotmob_non_verifies,
        "effectifs_fotmob": {"relies": len(fm_liens), "par_regle": {r: sum(1 for c in fm_liens.values() if c["regle"] == r) for r in ("A", "B")},
                             "conflits_reep": conflits_fm, **{k: v for k, v in bilan_effectifs.items() if k in ("ligues", "pages", "arret_budget")}},
        "versions": versions,
        **stats,
    }
    cache_doc = {"lfp": cache_lfp, "head": cache_head}

    ecrit = False
    ecrit |= _ecrire(os.path.join(base, "photos.json"), photos_doc)
    ecrit |= _ecrire(os.path.join(base, "etat.json"), etat_doc)
    ecrit |= _ecrire(os.path.join(base, "cache.json"), cache_doc)
    # Identifiants FotMob connus de nos joueurs (id propre `fm-<id>`, Reep, effectifs) : lus par transferts_fotmob.py (transferts, valeurs) ; un
    # identifiant déjà publié n'est jamais perdu si ce passage ne le retrouve pas (le rapprochement par effectif ne couvre que les joueurs sans photo)
    fm_ids_prec = _lire_json(os.path.join(base, "fm_ids.json")).get("ids") or {}
    fm_ids: Dict[str, str] = {k: v for k, v in fm_ids_prec.items() if isinstance(v, str)}
    par_id_nos = {x["id"]: x for x in nos}
    for pid, (fid, _u) in cands_fm.items():
        fm_ids[pid] = str(fid)
        for aid in (par_id_nos.get(pid) or {}).get("ids") or []:
            sa = str(aid or "")
            if sa and sa != pid and sa not in cands_fm:
                fm_ids[sa] = str(fid)
    ecrit |= _ecrire(os.path.join(base, "fm_ids.json"), {"regle": 1, "maj": horo, "ids": dict(sorted(fm_ids.items()))})
    print(f"[PHOTOS] Bilan : {stats['avec_photo_avant']}/{stats['total']} avant, repli {stats['par_source_repli']}, "
          f"reste {stats['sans_photo_apres']} sans photo ({stats['pct_sans_photo_apres']}%)")
    return {"ecrit": ecrit, "dans_photos_json": len(p_map), **stats}


# ------------------------------------------------------------------------------
# Tests sans réseau
# ------------------------------------------------------------------------------
def _test() -> None:
    import tempfile

    # 1. Validations d'URLs (rejet strict des placeholders)
    assert photo_lfp_valide("https://s3.eu-west-3.amazonaws.com/ligue1.image/players/2026/all/player_official_2026_152_216100-125x125.png")
    assert photo_lfp_valide("https://s3.eu-west-1.amazonaws.com/image.mpg/2026-149-125x125.png") is None
    assert photo_lfp_valide("http://s3.eu-west-3.amazonaws.com/ligue1.image/players/x.png") is None

    assert photo_laliga_valide("https://assets.laliga.com/squad/2026/t178/p449928/256x278/p449928_t178_2026_1_001_000.png")
    assert photo_laliga_valide("https://assets.laliga.com/squad/2026/t178/default/256x278/default_t178_2026_1_001_000.png") is None
    assert photo_laliga_valide("https://assets.laliga.com/squad/2026/t178/gk/256x278/gk_t178_2026_1_001_000.png") is None

    assert photo_seriea_valide("playerImages/c1/s1/t1/home/abc_middle.webp") == "https://media-sdp.legaseriea.it/playerImages/c1/s1/t1/home/abc_middle.webp"
    assert photo_seriea_valide("playerImages/default.webp") is None
    assert photo_seriea_valide("https://autre.exemple/x.webp") is None

    # 2. Parsing LFP, FPL, LaLiga, Serie A + rapprochement DOB + déduplication transfert
    lfp_r = parse_lfp_player({
        "firstName": "Gautier", "lastName": "Larsonneur", "birthDate": "1997-02-23", "shortOptaId": 216100,
        "championships": {"4": {"assets": {"facePictures": {"medium": "https://s3.eu-west-3.amazonaws.com/ligue1.image/players/2026/all/player_official_2026_152_216100-125x125.png"}}}},
    }, "4")
    assert lfp_r["nom"] == "Gautier Larsonneur" and lfp_r["opta"] == "216100" and lfp_r["photo"].startswith("https://")

    pl_recs, _ = parse_pl_bootstrap({"elements": [
        {"code": 154561, "opta_code": "p154561", "first_name": "David", "second_name": "Raya Martín",
         "web_name": "Raya", "birth_date": "1995-09-15"},
    ]})
    assert len(pl_recs) == 1 and pl_recs[0]["photo"].endswith("/p154561.png")

    ll_recs = parse_laliga_squad({"squads": [
        {"opta_id": "p449928", "person": {"name": "Joan García", "date_of_birth": "2001-05-04T00:00:00+00:00"},
         "photos": {"001": {"256x278": "https://assets.laliga.com/squad/2026/t178/p449928/256x278/p449928_t178_2026_1_001_000.png"}}},
        {"opta_id": "p999999", "person": {"name": "Jeune Sans Photo", "date_of_birth": "2006-01-01"},
         "photos": {"001": {"256x278": "https://assets.laliga.com/squad/2026/t178/default/256x278/default_t178_2026_1_001_000.png"}}},
    ]})
    assert len(ll_recs) == 2 and ll_recs[0]["opta"] == "449928" and ll_recs[1]["photo"] == ""

    # 3. Flux Reep avec redirects + rejet si conflit de reep_id
    def gz_bytes(txt: str) -> bytes:
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb") as f:
            f.write(txt.encode("utf-8"))
        return buf.getvalue()

    redir_gz = gz_bytes("from_id,to_id\nrpold1,rp1\n")
    ovl_gz = gz_bytes("reep_id,qid,entity_type\nrpold1,Q1,player\nrp2,Q2,player\nrp3,Q3,player\nrpclub,Q99,team\n")
    bridges = [
        b"reep_id,provider,namespace,external_id,entity_type\n",
        b"rpold1,fotmob,person,737066,player\n",
        b"rp2,opta,person,opta_sa_1,player\n",
        b"rp3,transfermarkt,spieler,300,player\n",
        b"rp_autre,transfermarkt,spieler,300,player\n",
        b"rp4,opta,person,opta_sa_2,player\n",
        b"rp4,transfermarkt,spieler,400,player\n",
        b"rp5,opta,person,opta_sa_3,player\n",
        b"rp5,transfermarkt,spieler,500,player\n",
        b"rpclub,fotmob,team,999,team\n",
        b"rp6,fifa,person,opta_sa_6,player\n",   # Opta person sous `fifa` (Reep actuel)
        b"rp2,fifa,person,autre_uuid,player\n",   # `opta` explicite prioritaire
    ]
    reep = parser_reep_flux(redir_gz, ovl_gz, bridges)
    reep_raw = parser_reep_flux(b"from_id,to_id\nrpold1,rp1\n", b"reep_id,qid,entity_type\nrpold1,Q1,player\n", bridges)
    assert reep["qid_to_reep"]["Q1"] == "rp1" and reep["reep_to_fotmob"]["rp1"] == "737066"
    assert reep_raw["qid_to_reep"]["Q1"] == "rp1" and reep_raw["reep_to_fotmob"]["rp1"] == "737066"
    assert "rpclub" not in reep["reep_to_fotmob"]
    assert reep["reep_to_opta_uuid"]["rp6"] == "opta_sa_6" and reep["reep_to_opta_uuid"]["rp2"] == "opta_sa_1", reep["reep_to_opta_uuid"]

    nos_sa = [
        {"id": "espn-10", "nom": "A", "naissance": "", "qid": "Q2", "tm_id": "", "uefa_ids": [], "ligues": ["sa"], "clubs": [("espn-inter", "95")], "a_photo": False, "sources": ["championnats"]},
        {"id": "espn-11", "nom": "B", "naissance": "", "qid": "", "tm_id": "400", "uefa_ids": [], "ligues": ["sa"], "clubs": [("espn-inter", "23")], "a_photo": False, "sources": ["championnats"]},
        {"id": "espn-12", "nom": "C", "naissance": "", "qid": "", "tm_id": "500", "uefa_ids": [], "ligues": ["sa"], "clubs": [("espn-inter", "10")], "a_photo": False, "sources": ["championnats"]},
        {"id": "espn-13", "nom": "Marco Rossi", "naissance": "", "qid": "", "tm_id": "", "uefa_ids": [], "ligues": ["sa"], "clubs": [("espn-inter", "07")], "a_photo": False, "sources": ["championnats"]},
        {"id": "espn-conflit", "nom": "X", "naissance": "", "qid": "Q3", "tm_id": "300", "uefa_ids": [], "ligues": ["fl1"], "clubs": [], "a_photo": False, "sources": ["championnats"]},
    ]
    reep_de = resoudre_reep(nos_sa, reep, {})
    assert reep_de["espn-10"] == "rp2" and "espn-conflit" not in reep_de, reep_de

    sa_recs = parse_seriea_players([
        {"playerId": "sa1", "providerId": "opta:Player:opta_sa_1", "bibNumber": "95", "displayName": "A", "team": {"teamId": "sdp-inter"}, "imagery": {"playerImage_home_middle": "playerImages/a.webp"}},
        {"playerId": "sa2", "providerId": "opta:Player:opta_sa_2", "bibNumber": "23", "displayName": "B", "team": {"teamId": "sdp-inter"}, "imagery": {"playerImage_home_middle": "playerImages/b.webp"}},
        {"playerId": "sa3", "providerId": "opta:Player:opta_sa_3", "bibNumber": "10", "displayName": "C", "team": {"teamId": "sdp-inter"}, "imagery": {"playerImage_home_middle": "playerImages/c.webp"}},
        {"playerId": "sa4", "providerId": "opta:Player:opta_inconnu", "bibNumber": "7", "displayName": "M. Rossi", "mediaFirstName": "Marco", "mediaLastName": "Rossi", "team": {"teamId": "sdp-inter"}, "imagery": {"playerImage_home_middle": "playerImages/d.webp"}},
    ])
    sa_ph = relier_seriea(nos_sa, sa_recs, reep_de, reep)
    assert sa_ph["espn-10"]["url"].endswith("/a.webp") and sa_ph["espn-13"]["url"].endswith("/d.webp"), sa_ph

    # 4. Priorité et calcul d'état + verifier_head sans cacher None
    cache_h: Dict[str, Any] = {}
    calls = {"n": 0}
    def fake_head(u: str) -> Optional[bool]:
        calls["n"] += 1
        return True if "200" in u else (False if "403" in u else None)

    rh = verifier_head({"a": "https://x/200.png", "b": "https://x/403.png", "c": "https://x/err.png"}, cache_h, date(2026, 12, 13), time.time() + 30, check_fn=fake_head)
    assert rh == {"a": True, "b": False} and "c" not in cache_h and cache_h["a"]["ok"] == 1 and cache_h["b"]["ok"] == 0, (rh, cache_h)

    nos_stat = [
        {"id": "1", "a_photo": True, "tm_photo": "", "sources": ["uefa"], "ligues": []},
        {"id": "2", "a_photo": False, "tm_photo": "https://tm/2.jpg", "sources": ["championnats"], "ligues": ["fl2"]},
        {"id": "3", "a_photo": False, "tm_photo": "https://tm/3.jpg", "sources": ["championnats"], "ligues": ["fl1"]},
        {"id": "4", "a_photo": False, "tm_photo": "", "sources": ["internationales"], "ligues": []},
        {"id": "5", "a_photo": False, "tm_photo": "", "sources": ["championnats"], "ligues": ["nor"]},
    ]
    st = calculer_etat(nos_stat, {"1": ("https://u/1.jpg", "uefa"), "2": ("https://lfp/2.png", "lfp"),
                                  "3": ("https://tm/3.jpg", "tm"), "4": ("https://fm/4.png", "fotmob")})
    assert st["total"] == 5 and st["avec_photo_avant"] == 1 and st["sans_photo_apres"] == 1
    assert st["par_source_repli"] == {"lfp": 1, "pl": 0, "laliga": 0, "seriea": 0, "tm": 1, "fotmob": 1}, st
    assert st["par_source_choisie"] == {"uefa": 1, "lfp": 1, "tm": 1, "fotmob": 1}, st
    assert st["pct_sans_photo_avant"] == 80.0 and st["pct_sans_photo_apres"] == 20.0, st

    # 4b. Source primaire par hôte, ordre par couverture (égalité : ordre fixe) et photo choisie par joueur
    assert source_primaire("https://img.uefa.com/imgml/TP/players/1/2026/324x324/1.jpg") == "uefa"
    assert source_primaire("https://a.espncdn.com/i/headshots/soccer/players/full/1.png") == "espn"
    assert source_primaire("https://media-sdp.concacaf.com/playerImages/x/y.png") == "concacaf"
    assert source_primaire("https://images.fotmob.com/image_resources/playerimages/1.png") == "fotmob"
    assert source_primaire("https://autre.exemple/x.png") == "primaire"
    assert source_primaire("http://img.uefa.com/x.jpg") == "" and source_primaire(None) == ""
    cands_t = {
        "a": {"uefa": "https://u/a", "commons": "https://c/a", "tm": "https://t/a"},
        "b": {"espn": "https://e/b", "commons": "https://c/b", "tm": "https://t/b", "lfp": "https://l/b"},
        "c": {"commons": "https://c/c", "tm": "https://t/c"},
        "d": {"lfp": "https://l/d"},
        "e": {},
    }
    ordre_t, cov_t, ch_t = choisir_photos(cands_t)
    # couvertures : commons 3, tm 3, uefa 1, espn 1, lfp 2 ; égalité commons / tm départagée par l'ordre fixe
    assert ordre_t == ["commons", "tm", "lfp", "uefa", "espn"], ordre_t
    assert cov_t == {"commons": 3, "tm": 3, "lfp": 2, "uefa": 1, "espn": 1}, cov_t
    assert ch_t == {"a": ("https://c/a", "commons"), "b": ("https://c/b", "commons"),
                    "c": ("https://c/c", "commons"), "d": ("https://l/d", "lfp")}, ch_t

    # 5. Inventaire collecter_joueurs sur dossier temporaire + unification photos.json + compresser_prefixes + relier_lfp_sans_dob
    with tempfile.TemporaryDirectory() as tmp:
        _ecrire(os.path.join(tmp, "championnats", "clubs", "espn-10.json"),
                {"id": "espn-10", "ligue": "fl2", "effectif": [
                    {"id": "espn-1", "ids": ["espn-1", "250001"], "nom": "A", "naissance": "2000-01-01", "numero": "9", "wd": {"qid": "Q1"}},
                    {"id": "espn-2", "nom": "B", "naissance": "2001-01-01", "wd": {"qid": "Q2", "photo": {"url": "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/B.jpg/400px-B.jpg"}}},
                    {"id": "espn-3", "nom": "C", "naissance": "2002-01-01", "photo": "https://a.espncdn.com/i/c.png"},
                ]})
        _ecrire(os.path.join(tmp, "championnats", "clubs", "fm-517894.json"),
                {"id": "fm-517894", "ligue": "egy", "effectif": [
                    {"id": "fm-297554", "nom": "Ahmed El Shenawy", "naissance": "1991-05-14",
                     "photo": "https://images.fotmob.com/image_resources/playerimages/297554.png"},
                ]})
        _ecrire(os.path.join(tmp, "championnats", "transfermarkt", "liens.json"), {"q": {"Q1": "77"}, "j": {}})
        _ecrire(os.path.join(tmp, "championnats", "transfermarkt", "joueurs", f"{77 % 64:02d}.json"), {"77": {"photo": "https://img.a.transfermarkt.technology/portrait/header/77.jpg"}})
        lus = collecter_joueurs(tmp)
        by_id = {x["id"]: x for x in lus}
        assert len(lus) == 4 and by_id["espn-1"]["tm_id"] == "77" and by_id["espn-1"]["tm_photo"].endswith("/77.jpg"), lus
        assert not by_id["fm-297554"]["a_photo_prim"] and by_id["fm-297554"]["fm_id"] == "297554" and by_id["fm-297554"]["ligues"] == ["egy"], by_id["fm-297554"]  # photo FotMob = candidate à vérifier, jamais comptée d'office
        assert not by_id["espn-1"]["a_photo"] and by_id["espn-2"]["a_photo"] and not by_id["espn-2"]["a_photo_prim"] and by_id["espn-3"]["a_photo_prim"]
        res_maj = mettre_a_jour(tmp, forcer=True, avec_reep=False, avec_lfp=False, avec_ligues=False, avec_effectifs=False, check_head=lambda u: u.endswith("/297554.png"))
        assert res_maj["ecrit"] and res_maj["dans_photos_json"] == 5, res_maj  # espn-1, 250001, espn-2, espn-3, fm-297554
        ph_doc = _lire_json(os.path.join(tmp, DOSSIER, "photos.json"))
        et_doc = _lire_json(os.path.join(tmp, DOSSIER, "etat.json"))
        assert ph_doc["p"]["espn-1"][1] == "tm" and ph_doc["p"]["250001"][1] == "tm"
        assert ph_doc["p"]["espn-2"][1] == "commons" and ph_doc["p"]["espn-3"][1] == "espn" and ph_doc["p"]["fm-297554"][1] == "fotmob"
        assert ph_doc["ordre"] == ["espn", "commons", "tm", "fotmob"] and ph_doc["couverture"] == {"espn": 1, "commons": 1, "tm": 1, "fotmob": 1}, ph_doc
        assert ph_doc["sources"]["espn"] == "ESPN" and et_doc["ordre"] == ph_doc["ordre"] and et_doc["couverture"] == ph_doc["couverture"]
        fm_ids = _lire_json(os.path.join(tmp, DOSSIER, "fm_ids.json"))   # pont publié pour transferts_fotmob : id de nos fiches -> id FotMob (candidats seulement)
        assert fm_ids["regle"] == 1 and fm_ids["ids"].get("fm-297554") == "297554" and not any(k.startswith("espn-") for k in fm_ids["ids"]), fm_ids
        assert et_doc["avec_photo_avant"] == 2 and et_doc["par_source_repli"]["fotmob"] == 1 and et_doc["par_source_repli"]["tm"] == 1 and et_doc["sans_photo_apres"] == 0, et_doc

    # 5 bis. Photo FotMob déclarée mais HEAD 403 : jamais comptée ; id fm- sans photo déclarée (joueur parti) : candidat vérifié
    with tempfile.TemporaryDirectory() as tmp:
        _ecrire(os.path.join(tmp, "championnats", "clubs", "fm-1.json"),
                {"id": "fm-1", "ligue": "egy", "effectif": [
                    {"id": "fm-11", "nom": "A B", "naissance": "1990-01-01", "photo": "https://images.fotmob.com/image_resources/playerimages/11.png"},
                    {"id": "fm-12", "nom": "C D", "naissance": "1991-01-01"},
                    {"id": "fm-13", "nom": "E F", "naissance": "1992-01-01"}]})
        mettre_a_jour(tmp, forcer=True, avec_reep=False, avec_lfp=False, avec_ligues=False, avec_effectifs=False,
                      check_head=lambda u: u.endswith("/12.png"))
        ph = _lire_json(os.path.join(tmp, DOSSIER, "photos.json"))
        p2 = {k: v for k, v in ph.get("p", {}).items()}
        assert "fm-11" not in p2 and "fm-13" not in p2 and p2["fm-12"][1] == "fotmob", p2

    # 6. Compression table de préfixes `b` + suffixes `s` + déduplication Wikimedia + repli LFP sans DOB
    utm_q = "?utm_source=commons.wikimedia.org&utm_campaign=imageinfo&utm_content=thumbnail"
    brut = {f"p{i}": [f"https://thumb.wikimedia.org/wikipedia/commons/thumb/{i % 10}/{i:02x}/Nom_{i}.jpg/250px-Nom_{i}.jpg{utm_q}", "commons"] for i in range(50)}
    for i in range(5):
        brut[f"p_plain_{i}"] = [f"https://upload.wikimedia.org/wikipedia/commons/z{i}/plain.jpg", "commons"]
    for i in range(6):
        brut[f"t{i}"] = [f"https://img.a.transfermarkt.technology/portrait/header/t{i}.jpg?lm=1", "tm"]
    tb, ts, comp = compresser_prefixes(brut)
    assert len(tb) == 3 and len(ts) >= 1 and utm_q in ts, (tb, ts)
    idx_thumb = tb.index("https://thumb.wikimedia.org/wikipedia/commons/thumb/")
    idx_plain = tb.index("https://upload.wikimedia.org/wikipedia/commons/")
    assert comp["p0"][0].startswith(f"{idx_thumb}:") and "/250px-*|" in comp["p0"][0], (tb, comp["p0"])
    assert comp["p_plain_0"][0].startswith(f"{idx_plain}:"), (tb, comp["p_plain_0"])
    dec = decompresser({"b": tb, "s": ts, "p": comp})
    for k, v in brut.items():
        assert dec[k] == v, (k, dec[k], v)

    nos_l2 = [
        {"id": "e1", "nom": "Hichem Abderrebi", "naissance": "", "ligues": ["fl2"]},
        {"id": "e2", "nom": "Gauthier", "naissance": "", "ligues": ["fl2"]},
        {"id": "e3", "nom": "Jean Dupont", "naissance": "2000-01-01", "ligues": ["fl2"]},
        {"id": "e4", "nom": "Ibrahima Baldé", "naissance": "", "ligues": ["fl1"]},
        {"id": "e5", "nom": "Ibrahima Baldé", "naissance": "2003-01-01", "ligues": ["fl2"]},
        {"id": "e6", "nom": "Pedro Silva", "naissance": "", "ligues": ["por"]},
        {"id": "e7", "nom": "Lucas Perrin", "naissance": "", "ligues": ["fl2"]},
        {"id": "e8", "nom": "Lucas Perrin", "naissance": "1998-11-19", "ligues": ["fl1"]},
    ]
    lfp_test = [
        {"noms": ["Hichem Abderrebi"], "dob": "2004-05-01", "opta": "111", "photo": "https://lfp/hichem.png", "src": "lfp"},
        {"noms": ["Gauthier"], "dob": "", "opta": "222", "photo": "https://lfp/gauthier.png", "src": "lfp"},
        {"noms": ["Jean Dupont"], "dob": "1999-01-01", "opta": "333", "photo": "https://lfp/dupont.png", "src": "lfp"},
        {"noms": ["Ibrahima Baldé"], "dob": "2001-02-02", "opta": "444", "photo": "https://lfp/balde.png", "src": "lfp"},
        {"noms": ["Pedro Silva"], "dob": "2000-03-03", "opta": "555", "photo": "https://lfp/pedro.png", "src": "lfp"},
        {"noms": ["Lucas Perrin"], "dob": "1998-11-19", "opta": "666", "photo": "https://lfp/perrin.png", "src": "lfp"},
    ]
    lph2, lop2 = relier_lfp_sans_dob(nos_l2, lfp_test, {"e8"}, exclus_urls={"https://lfp/perrin.png"}, exclus_optas={"666"})
    assert list(lph2.keys()) == ["e1"] and lop2 == {"e1": "111"}, (lph2, lop2)
    print("[OK] photos_joueurs : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Photos complémentaires des joueurs (ligues + Reep + FotMob)")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--donnees", help="dossier du dépôt de données")
    ap.add_argument("--coupes", help="dossier du dépôt coupes-europe")
    ap.add_argument("--budget-min", type=float, default=BUDGET_DEFAUT_S / 60.0)
    ap.add_argument("--forcer", action="store_true")
    ap.add_argument("--sans-reep", action="store_true")
    ap.add_argument("--sans-lfp", action="store_true")
    a = ap.parse_args()
    if a.test or not a.donnees:
        _test()
        sys.exit(0)
    print(mettre_a_jour(a.donnees, forcer=a.forcer, coupes=a.coupes,
                        budget_s=a.budget_min * 60.0, avec_reep=not a.sans_reep,
                        avec_lfp=not a.sans_lfp))
