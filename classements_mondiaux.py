#!/usr/bin/env python3
"""Classements mondiaux de la page Équipes (onglet « Classements »).

- Classement mondial FIFA des sélections masculines : API FIFA (accord du 26/11/2026), `api.fifa.com/api/v3/fifarankings/`
  (`rankingschedules/all` -> dernière publication APPROUVÉE, puis `rankings/rankingsbyschedule`). L'ancienne route
  `api.fifa.com/api/v3/rankings` est figée (publication de juillet 2026) : jamais utilisée.
- Coefficients UEFA des CLUBS : `comp.uefa.com/v2/coefficients?coefficientType=MEN_CLUB` (même API que les coefficients des pays,
  écrits par `clubs.mettre_a_jour_coefficients`).

- AFC (accord total du 12/12/2026) : `api.the-afc.com/sportdb-connector/api/v1/rankings?type=menNation|menClub&season=AAAAAA` (saison
  « 202627 » ; lignes non triées). Associations = classement des compétitions de clubs (points pondérés sur plusieurs saisons) ;
  clubs = points de la saison (« Club Points (Single Season) »).
- CONCACAF (accord du 12/12/2026) : tableaux HTML du prestataire de la CONCACAF intégrés à concacaf.com/rankings
  (`hypercube.nl/CCR/ranking.php?type=Club|League`) : « Concacaf Club Ranking Index » (clubs) et classement des championnats.

- CONMEBOL (accord du 12/12/2026) : « Ranking de Clubes de la CONMEBOL », publié UNE fois par an (mi-décembre, avant les tirages) en PDF
  dans l'article `conmebol.com/noticias/ranking-de-clubes-conmebol-<année>/` ; lu par `pdftotext -layout` (poppler-utils, installé par
  classements.yml ; absent = classement CONMEBOL laissé tel quel). PDF relu seulement si son adresse change. Aucun classement des pays.

Fichiers (JSON compact, jamais édités à la main) dans `clubs/classements/` : `fifa.json`, `uefa_clubs.json`, `afc_pays.json`,
`afc_clubs.json`, `concacaf_clubs.json`, `concacaf_ligues.json`, `conmebol_clubs.json`.
Règle commune : une réponse illisible, incomplète ou incohérente (rangs ou identifiants en double) ne remplace JAMAIS le fichier
précédent ; un fichier n'est réécrit que si son contenu change (hors `maj`). Aucune valeur n'est recalculée : rangs, points et
évolutions sont ceux de la source.

Tests : python classements_mondiaux.py --test (sans réseau).
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import re
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

from netutil import FLAG_CODES, HEADERS, fetch_json


def fetch_text(url: str, timeout: int = 40) -> Optional[str]:
    """Page HTML (une tentative de plus en cas d'erreur réseau) ; None si illisible."""
    import urllib.request
    for _ in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={**HEADERS, "Accept": "text/html"}), timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            print(f"[WARN] {url} : {type(e).__name__} : {e}")
    return None

DOSSIER = os.path.join("clubs", "classements")
FIFA_API = "https://api.fifa.com/api/v3/fifarankings/"
FIFA_MIN = 150          # moins de sélections classées = réponse tronquée
UEFA_CLUBS_MIN = 200    # idem pour les clubs
# codes FIFA absents de FLAG_CODES / ISO_AFC / ISO_OFC (code flagcdn = ISO 3166-1 alpha-2 du territoire)
DRAPEAUX_SUPP = {"SGP": "sg", "VIN": "vc", "MSR": "ms", "DMA": "dm", "CAY": "ky", "TCA": "tc", "VIR": "vi", "BAH": "bs",
                 "VGB": "vg", "AIA": "ai", "SDN": "sd"}


def drapeau(code: str) -> str:
    if FLAG_CODES.get(code):
        return FLAG_CODES[code]
    try:
        from afc import ISO_AFC
        from internationales import ISO_OFC
    except Exception:
        ISO_AFC, ISO_OFC = {}, {}
    return ISO_AFC.get(code) or ISO_OFC.get(code) or DRAPEAUX_SUPP.get(code, "")


def _num(x: Any) -> Optional[float]:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _entier(x: Any) -> Optional[int]:
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def _lire(chemin: str) -> Optional[Dict[str, Any]]:
    import json
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _coherent(lignes: List[Dict[str, Any]], cle: str) -> bool:
    return len({x[cle] for x in lignes}) == len(lignes)


# ------------------------------------------------------------------------------
# FIFA
# ------------------------------------------------------------------------------
def derniere_publication(rep: Any) -> Optional[Dict[str, str]]:
    """{id, date} de la dernière publication APPROUVÉE (une publication en préparation n'a pas de date et n'est pas approuvée)."""
    pubs = [r for r in ((rep or {}).get("Results") or []) if isinstance(r, dict)
            and r.get("RankingApproved") is True and r.get("PublicationDateUTC") and r.get("IdRankingSchedule")]
    if not pubs:
        return None
    p = max(pubs, key=lambda r: r["PublicationDateUTC"])
    return {"id": p["IdRankingSchedule"], "date": p["PublicationDateUTC"][:10]}


def extraire_fifa(rep: Any) -> List[Dict[str, Any]]:
    """Classement FIFA -> [{rang, code, nom, conf, points, rang_prec, points_prec, drapeau}] trié par rang ; liste vide si
    illisible, tronquée ou incohérente."""
    out: List[Dict[str, Any]] = []
    for r in ((rep or {}).get("Results") or []) if isinstance(rep, dict) else []:
        rang, pts, code = _entier(r.get("Rank")), _num(r.get("TotalPoints")), r.get("IdCountry")
        nom = ((r.get("TeamName") or [{}])[0] or {}).get("Description")
        if rang is None or pts is None or not code or not nom:
            continue
        ligne = {"rang": rang, "code": code, "nom": nom, "conf": r.get("ConfederationName") or "", "points": round(pts, 2),
                 "drapeau": drapeau(code)}
        if _entier(r.get("PrevRank")):
            ligne["rang_prec"] = r["PrevRank"]
        if _num(r.get("PrevPoints")) is not None:
            ligne["points_prec"] = round(float(r["PrevPoints"]), 2)
        out.append(ligne)
    out.sort(key=lambda x: (x["rang"], x["nom"]))
    if len(out) < FIFA_MIN or not _coherent(out, "code"):
        return []
    return out


def lire_fifa(get: Callable[[str], Any] = fetch_json) -> Optional[Dict[str, Any]]:
    pub = derniere_publication(get(FIFA_API + "rankingschedules/all?type=0&gender=1&count=20&language=fr"))
    if not pub:
        print("[WARN] classement FIFA : aucune publication approuvée lisible")
        return None
    lignes = extraire_fifa(get(FIFA_API + f"rankings/rankingsbyschedule?rankingScheduleId={pub['id']}&count=300&language=fr"))
    if not lignes:
        print(f"[WARN] classement FIFA {pub['id']} illisible ou incomplet : fichier précédent conservé")
        return None
    return {"source": "FIFA", "publication": pub["date"], "id": pub["id"], "lignes": lignes}


# ------------------------------------------------------------------------------
# UEFA, clubs
# ------------------------------------------------------------------------------
def url_uefa_clubs(saison: int) -> str:
    return ("https://comp.uefa.com/v2/coefficients?coefficientRange=OVERALL&coefficientType=MEN_CLUB"
            f"&seasonYear={saison}&page=1&pagesize=500&language=FR")


def extraire_uefa_clubs(rep: Any, saison: int) -> List[Dict[str, Any]]:
    """Coefficients des clubs -> [{rang, id, nom, pays, drapeau, logo, points, saison_points, tendance}] ; liste vide si illisible."""
    data = ((rep or {}).get("data") or {}) if isinstance(rep, dict) else {}
    out: List[Dict[str, Any]] = []
    for m in data.get("members") or []:
        mb, cl = (m or {}).get("member") or {}, (m or {}).get("overallRanking") or {}
        rang, pts = _entier(cl.get("position")), _num(cl.get("totalValue"))
        if rang is None or pts is None or not mb.get("id") or not mb.get("displayName"):
            continue
        code = mb.get("countryCode") or ""
        ligne = {"rang": rang, "id": str(mb["id"]), "nom": mb["displayName"], "pays": code, "drapeau": drapeau(code),
                 "points": round(pts, 3)}
        if mb.get("mediumLogoUrl") or mb.get("logoUrl"):
            ligne["logo"] = mb.get("logoUrl") or mb.get("mediumLogoUrl")
        sp = [s for s in (m.get("seasonRankings") or []) if s.get("seasonYear") == saison and _num(s.get("totalValue")) is not None]
        if sp:
            ligne["saison_points"] = round(float(sp[0]["totalValue"]), 3)
        if cl.get("trend") in ("UP", "DOWN", "STABLE"):
            ligne["tendance"] = cl["trend"].lower()
        out.append(ligne)
    out.sort(key=lambda x: (x["rang"], x["nom"]))
    if len(out) < UEFA_CLUBS_MIN or not _coherent(out, "id"):
        return []
    return out


def lire_uefa_clubs(saison: int, get: Callable[[str], Any] = fetch_json) -> Optional[Dict[str, Any]]:
    rep = get(url_uefa_clubs(saison))
    lignes = extraire_uefa_clubs(rep, saison)
    if not lignes:
        print("[WARN] coefficients UEFA des clubs illisibles ou incomplets : fichier précédent conservé")
        return None
    maj = (((rep or {}).get("data") or {}).get("lastUpdateDate") or "")[:10]
    return {"source": "UEFA", "saison": saison, "publication": maj, "lignes": lignes}


# ------------------------------------------------------------------------------
# AFC
# ------------------------------------------------------------------------------
AFC_API = "https://api.the-afc.com/sportdb-connector/api/v1/rankings"
AFC_MIN = {"menNation": 30, "menClub": 30}


def saison_afc(saison: int) -> str:
    """Saison UEFA / européenne (année de fin, 2027) -> format AFC « 202627 »."""
    return f"{saison - 1}{saison % 100:02d}"


SIGLES_CLUBS = {"FC", "SC", "CF", "AC", "FK", "SK", "CD", "CS", "UD", "PSM", "CFC", "FFC"}


def nom_afc(brut: str) -> str:
    """« VISSEL KOBE (JPN) » -> « Vissel Kobe » (pays retiré, casse rétablie seulement pour un nom tout en capitales)."""
    n = re.sub(r"\s*\([A-Z]{3}\)\s*$", "", (brut or "").strip())
    if n.isupper() and len(n) > 4:
        n = " ".join(w if w in SIGLES_CLUBS else w.title() for w in n.split())
    return n


def extraire_afc(rep: Any, type_: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for l in ((rep or {}).get("lines") or []) if isinstance(rep, dict) else []:
        rang, pts, code = _entier(l.get("rank")), _num(l.get("overall")), (l.get("countryCode") or "").upper()
        if rang is None or pts is None or not code:
            continue
        if type_ == "menNation":
            try:
                from afc import PAYS_FR
            except Exception:
                PAYS_FR = {}
            ligne: Dict[str, Any] = {"rang": rang, "code": code, "nom": PAYS_FR.get(code) or (l.get("country") or code).title(), "drapeau": drapeau(code),
                                     "points": round(pts, 3)}
        else:
            nom = nom_afc(l.get("teamName") or "")
            if not nom:
                continue
            ligne = {"rang": rang, "nom": nom, "pays": code, "drapeau": drapeau(code), "points": round(pts, 3)}
            logo = ((l.get("logo") or {}).get("bigLogo") or "")
            m = re.search(r"/u(\d+)_\d+x\d+\.png$", logo)
            if m:   # identifiant Opta de l'équipe (même identifiant que les matchs AFC : `afc-<id>`) ; logo cassé = pas d'id
                ligne["id"] = f"afc-{m.group(1)}"
            # logo non repris : logo.the-afc.com est bloqué par les navigateurs (ORB) hors de the-afc.com
        out.append(ligne)
    out.sort(key=lambda x: (x["rang"], x["nom"]))
    return out if len(out) >= AFC_MIN[type_] else []


def lire_afc(type_: str, saison: int, get: Callable[[str], Any] = fetch_json) -> Optional[Dict[str, Any]]:
    rep = get(f"{AFC_API}?type={type_}&season={saison_afc(saison)}")
    lignes = extraire_afc(rep, type_)
    if not lignes:
        print(f"[WARN] classement AFC {type_} illisible ou incomplet : fichier précédent conservé")
        return None
    return {"source": "AFC", "saison": saison, "publication": ((rep or {}).get("lastUpdated") or "")[:10], "lignes": lignes}


# ------------------------------------------------------------------------------
# CONCACAF (tableaux Hypercube intégrés à concacaf.com/rankings)
# ------------------------------------------------------------------------------
CONCACAF_URL = "https://www.hypercube.nl/CCR/ranking.php?type="
# noms anglais des pays du tableau -> code FIFA (inconnu = pas de code, jamais deviné)
PAYS_CONCACAF = {"Antigua and Barbuda": "ATG", "Barbados": "BRB", "Belize": "BLZ", "Canada": "CAN", "Costa Rica": "CRC",
                 "Dominican Republic": "DOM", "El Salvador": "SLV", "Guatemala": "GUA", "Haiti": "HAI", "Honduras": "HON",
                 "Jamaica": "JAM", "Martinique": "MTQ", "Mexico": "MEX", "Nicaragua": "NCA", "Panama": "PAN", "Suriname": "SUR",
                 "Trinidad & Tobago": "TRI", "United States": "USA", "Guadeloupe": "GLP", "French Guiana": "GUF", "Curaçao": "CUW",
                 "Puerto Rico": "PUR", "Cuba": "CUB", "Grenada": "GRN", "Saint Lucia": "LCA", "Bermuda": "BER", "Guyana": "GUY"}
MOIS_EN = {m: i + 1 for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September",
                                           "October", "November", "December"])}
CONCACAF_MIN = {"Club": 100, "League": 10}


def _cellules(tr: str) -> List[str]:
    return [html.unescape(re.sub(r"<[^>]+>", " ", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]


def _nombre_en(t: str) -> Optional[float]:
    t = (t or "").replace(",", "").replace("\u2212", "-").strip()
    return float(t) if re.fullmatch(r"[+-]?\d+(\.\d+)?", t) else None


def extraire_concacaf(page: Optional[str], type_: str) -> Dict[str, Any]:
    """Tableau Hypercube -> {publication, lignes} ; lignes vides si illisible ou tronqué."""
    if not page:
        return {"lignes": []}
    try:
        from concacaf import PAYS_FR
    except Exception:
        PAYS_FR = {}
    m = re.search(r"As of ([A-Z][a-z]+) (\d{1,2}), (\d{4})", page)
    pub = f"{m.group(3)}-{MOIS_EN.get(m.group(1), 0):02d}-{int(m.group(2)):02d}" if m and m.group(1) in MOIS_EN else ""
    out: List[Dict[str, Any]] = []
    for tr in re.findall(r"<tr data-region[^>]*>(.*?)</tr>", page, re.S):
        c = _cellules(tr)
        noms = [html.unescape(x).strip() for x in re.findall(r'ranking-entry-title-name">([^<]+)<', tr)]
        rang = int(c[0]) if c and c[0].isdigit() else None
        if type_ == "Club" and len(c) >= 7 and len(noms) >= 2:
            pts, diff, pays_en = _nombre_en(c[5]), _nombre_en(c[6]), noms[1]
        elif type_ == "League" and len(c) >= 6 and noms:
            pts, diff, pays_en = _nombre_en(c[4]), _nombre_en(c[5]), noms[0]
        else:
            continue
        if rang is None or pts is None:
            continue
        code = PAYS_CONCACAF.get(pays_en, "")
        if type_ == "Club":
            ligne: Dict[str, Any] = {"rang": rang, "nom": noms[0], "pays": code, "drapeau": drapeau(code) if code else "",
                                     "ligue": c[3], "points": pts}
            lg = re.search(r'img/logos/(\d+)\.png', tr)
            if lg:
                ligne["logo"] = f"https://www.hypercube.nl/CCR/img/logos/{lg.group(1)}.png"
        else:
            ligne = {"rang": rang, "nom": PAYS_FR.get(code) or pays_en, "code": code, "drapeau": drapeau(code) if code else "",
                     "ligue": c[1], "points": pts}
        if not code:
            ligne["pays_nom"] = pays_en
        if diff is not None:
            ligne["points_diff"] = diff
        out.append(ligne)
    out.sort(key=lambda x: (x["rang"], x["nom"]))
    if len(out) < CONCACAF_MIN[type_] or len({x["rang"] for x in out}) < len(out) * 0.9:
        out = []
    return {"publication": pub, "lignes": out}


def lire_concacaf(type_: str, get_texte: Callable[[str], Optional[str]] = fetch_text) -> Optional[Dict[str, Any]]:
    d = extraire_concacaf(get_texte(CONCACAF_URL + type_), type_)
    if not d["lignes"]:
        print(f"[WARN] classement CONCACAF {type_} illisible ou incomplet : fichier précédent conservé")
        return None
    return {"source": "CONCACAF", "publication": d["publication"], "lignes": d["lignes"]}


# ------------------------------------------------------------------------------
# CONMEBOL (PDF annuel)
# ------------------------------------------------------------------------------
CONMEBOL_ARTICLE = "https://www.conmebol.com/noticias/ranking-de-clubes-conmebol-{annee}/"
PAYS_CONMEBOL = {"Argentina": "ARG", "Bolivia": "BOL", "Brasil": "BRA", "Brazil": "BRA", "Chile": "CHI", "Colombia": "COL", "Ecuador": "ECU",
                 "Paraguay": "PAR", "Perú": "PER", "Peru": "PER", "Uruguay": "URU", "Venezuela": "VEN", "Mexico": "MEX", "México": "MEX",
                 "Costa Rica": "CRC", "Honduras": "HON", "United States": "USA", "Estados Unidos": "USA"}
CONMEBOL_MIN = 150


def _nombre_es(t: str) -> Optional[float]:
    t = (t or "").replace(".", "").replace(",", ".").strip()   # « 9828,6 » ; séparateur de milliers « . » éventuel
    return float(t) if re.fullmatch(r"\d+(\.\d+)?", t) else None


def extraire_conmebol(texte: Optional[str]) -> Dict[str, Any]:
    """Texte `pdftotext -layout` -> {edition, emis, lignes, ecartees, sans_rang}. Ligne gardée seulement si ses 6 colonnes sont lisibles
    et si Total = Histórico + Performance (à 0,05 près) ; « S/R » (sans rang) comptés, jamais classés."""
    out: List[Dict[str, Any]] = []
    ecartees = sans_rang = 0
    texte = texte or ""
    m = re.search(r"RANKING DE CLUBES DE LA CONMEBOL (\d{4})", texte)
    e = re.search(r"Emitido el (\d{2})/(\d{2})/(\d{4})", texte)
    for brut in texte.splitlines():
        if not re.match(r"^\s*(\d+|S/R)\s", brut):
            continue
        t = re.split(r"\s{2,}", brut.strip())
        if t[0] == "S/R":
            sans_rang += 1
            continue
        if len(t) != 6:
            ecartees += 1
            continue
        h, p, tot = _nombre_es(t[3]), _nombre_es(t[4]), _nombre_es(t[5])
        if h is None or p is None or tot is None or abs(h + p - tot) > 0.05:
            ecartees += 1
            continue
        code = PAYS_CONMEBOL.get(t[2], "")
        ligne: Dict[str, Any] = {"rang": int(t[0]), "nom": t[1], "pays": code, "drapeau": drapeau(code) if code else "", "points": tot,
                                 "historique": h, "performance": p}
        if not code:
            ligne["pays_nom"] = t[2]
        out.append(ligne)
    out.sort(key=lambda x: (x["rang"], x["nom"]))
    return {"edition": int(m.group(1)) if m else None, "emis": f"{e.group(3)}-{e.group(2)}-{e.group(1)}" if e else "",
            "lignes": out if len(out) >= CONMEBOL_MIN else [], "ecartees": ecartees, "sans_rang": sans_rang}


def pdf_conmebol(page: Optional[str]) -> Optional[str]:
    """Adresse du PDF du classement dans l'article (le nom change à chaque édition)."""
    liens = re.findall(r"https://cdn\.conmebol\.com/wp-content/uploads/[^\"'\s<>]+\.pdf", page or "")
    liens = [l for l in dict.fromkeys(liens) if "anking" in l]
    return liens[0] if len(liens) == 1 else None


def pdf_vers_texte(url: str) -> Optional[str]:
    import shutil
    import subprocess
    import tempfile
    import urllib.request
    if not shutil.which("pdftotext"):
        print("[WARN] pdftotext absent (poppler-utils) : classement CONMEBOL non relu")
        return None
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "r.pdf")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r, open(f, "wb") as o:
                o.write(r.read())
            return subprocess.run(["pdftotext", "-layout", f, "-"], capture_output=True, text=True, timeout=60, check=True).stdout
        except Exception as e:
            print(f"[WARN] PDF CONMEBOL illisible : {type(e).__name__} : {e}")
            return None


def lire_conmebol(precedent: Optional[Dict[str, Any]], aujourdhui: dt.date, get_texte: Callable[[str], Optional[str]] = fetch_text,
                  vers_texte: Callable[[str], Optional[str]] = pdf_vers_texte) -> Optional[Dict[str, Any]]:
    """Dernière édition publiée (année suivante, puis année en cours, puis la précédente). None = rien de nouveau ou illisible
    (le fichier précédent reste)."""
    for annee in (aujourdhui.year + 1, aujourdhui.year, aujourdhui.year - 1):
        if precedent and (precedent.get("edition") or 0) > annee:
            return None   # une édition plus récente est déjà publiée
        page = get_texte(CONMEBOL_ARTICLE.format(annee=annee))
        url = pdf_conmebol(page)
        if not url:
            continue
        if precedent and precedent.get("pdf") == url:
            return None   # même PDF : rien à relire
        d = extraire_conmebol(vers_texte(url))
        if not d["lignes"] or d["edition"] != annee:
            print(f"[WARN] classement CONMEBOL {annee} illisible ou incomplet ({len(d['lignes'])} ligne(s), {d['ecartees']} écartée(s)) : fichier précédent conservé")
            return None
        print(f"[CLASSEMENTS] CONMEBOL {annee} : {len(d['lignes'])} club(s), {d['ecartees']} ligne(s) écartée(s), {d['sans_rang']} sans rang")
        return {"source": "CONMEBOL", "edition": annee, "publication": d["emis"], "pdf": url, "article": CONMEBOL_ARTICLE.format(annee=annee),
                "sans_rang": d["sans_rang"], "lignes": d["lignes"]}
    return None


# ------------------------------------------------------------------------------
# Rapprochement des clubs d'un classement sans identifiant (CONMEBOL) avec les fiches de club
# ------------------------------------------------------------------------------
FICHES_CLUBS_URL = "https://camelbaggy.github.io/donnees-football/internationales/fiches/clubs/index.json"
ALIAS_CLUBS = "alias_clubs_classements.json"
_TRANSLIT_NOMS = str.maketrans({"ø": "o", "æ": "ae", "ł": "l", "ß": "ss", "œ": "oe"})
MOTS_GENERIQUES = {"club", "clube", "ca", "cr", "fc", "sc", "ec", "cd", "cs", "se", "ac", "sd", "cf", "de", "da", "do", "del", "la", "el",
                   "los", "las", "y", "futbol", "football", "futebol", "deportivo", "dep", "deportes", "sociedad", "esporte", "esportivo",
                   "sport", "sports", "regatas", "associacao", "asociacion", "sociedade"}


ABREVIATIONS = {"atl", "ind", "univ", "inter"}   # écrites sans point dans les noms courts ESPN (« Alianza Atl »)


def mots_club(nom: str) -> List[Tuple[str, str]]:
    """Mots distinctifs d'un nom de club : [(mot normalisé, nature)] ; nature « abr » (mot suivi d'un point : « Ind. », ou
    `ABREVIATIONS`), « ini » (lettre seule : « N Potosí », « Racing (M) » ; sigle de 2-3 capitales : « LDU », « CI » = une initiale par
    lettre), « mot ». Mots courants des noms de clubs retirés."""
    from netutil import normalize
    out: List[Tuple[str, str]] = []
    for brut in re.split(r"[\s\-/()]+", (nom or "").translate(_TRANSLIT_NOMS)):
        w = re.sub(r"[^a-z0-9]", "", normalize(brut))
        if not w or w in MOTS_GENERIQUES:
            continue
        lettres = re.sub(r"[^A-Za-z]", "", brut)
        if 2 <= len(lettres) <= 3 and lettres.isupper() and w.isalpha():
            out.extend((c, "ini") for c in w)
        elif len(w) == 1:
            if w.isalpha():
                out.append((w, "ini"))
        else:
            out.append((w, "abr" if brut.endswith(".") or w in ABREVIATIONS else "mot"))
    return out


def _mot_concorde(a: Tuple[str, str], b: Tuple[str, str], plein: bool = False) -> bool:
    """`plein` : seulement deux vrais mots (égaux, ou l'un préfixe de l'autre sur 4 lettres au moins)."""
    (x, nx), (y, ny) = a, b
    if plein and (nx != "mot" or ny != "mot"):
        return False
    if x == y and nx == ny:
        return True
    if "ini" in (nx, ny):   # initiale : première lettre de l'autre mot (jamais deux initiales entre elles)
        return nx != ny and (y if nx == "ini" else x).startswith(x if nx == "ini" else y)
    if x == y:
        return True
    court, long_ = (x, y) if len(x) <= len(y) else (y, x)
    if len(court) >= 4 and long_.startswith(court):   # forme longue / nom tronqué (Argentinos / Argentinos Juniors)
        return True
    abr = (nx == "abr" and x == court) or (ny == "abr" and y == court)
    return abr and len(court) >= 3 and long_.startswith(court)   # abréviation : « Ind. » = Independiente


def noms_concordent(a: str, b: str) -> Tuple[int, bool]:
    """(score, identiques). Concordants (score > 0) si tous les mots du nom le plus court se retrouvent dans l'autre ET si au moins
    deux VRAIS mots concordent (une initiale ou une abréviation seule ne suffit jamais : « Ind. Rivadavia » n'est pas « Independiente ») ;
    score = mots des deux noms qui trouvent leur pendant ; identiques = dans les deux sens."""
    ma, mb = mots_club(a), mots_club(b)
    if not ma or not mb or not any(_mot_concorde(x, y, True) for x in ma for y in mb):
        return 0, False
    va = [any(_mot_concorde(x, y) for y in mb) for x in ma]
    vb = [any(_mot_concorde(y, x) for x in ma) for y in mb]
    if not (all(va) if len(ma) <= len(mb) else all(vb)):
        return 0, False
    return sum(va) + sum(vb), all(va) and all(vb)


def relier_clubs(lignes: List[Dict[str, Any]], fiches: List[Dict[str, Any]], alias: Optional[Dict[str, Any]] = None) -> Dict[str, int]:
    """Pose `id` (fiche de club) et `logo` sur les lignes d'un classement sans identifiant. Règle (« rapprochements logiques », demande
    du 13/12/2026) : MÊME pays ; noms concordants (`noms_concordent`, nom et nom officiel de la fiche) ; plusieurs lignes candidates =
    les identiques d'abord, puis celles qui retrouvent le plus de mots ; il faut UNE ligne pour la fiche ET une seule fiche pour la ligne (deux fiches du même club, ex.
    Toluca CONCACAF et ESPN : la fiche ESPN si elle est seule, sinon rien). Table manuelle `alias` {nom de la ligne|pays: {id, preuve}}
    prioritaire. Jamais deviné : sans rapprochement sûr, la ligne reste sans fiche."""
    alias = alias or {}
    par_id = {f["id"]: f for f in fiches if f.get("id")}
    for l in lignes:
        l.pop("id", None), l.pop("logo", None), l.pop("lien", None)
    pris: Dict[int, List[Tuple[str, bool]]] = {}
    for f in fiches:
        noms = [n for n in (f.get("nom"), f.get("nom_officiel")) if n]
        cands = []
        for i, l in enumerate(lignes):
            if not l.get("pays") or l["pays"] != f.get("code_pays"):
                continue
            res = [noms_concordent(n, l["nom"]) for n in noms]
            if any(sc for sc, _ in res):
                cands.append((i, any(e for _, e in res), max(sc for sc, _ in res)))
        if len(cands) > 1 and any(c[1] for c in cands):
            cands = [c for c in cands if c[1]]   # identiques d'abord
        if len(cands) > 1:   # puis le plus de mots retrouvés (CI Petrolero : Independiente Petrolero plutôt que Club Petrolero)
            m = max(c[2] for c in cands)
            cands = [c for c in cands if c[2] == m]
        if len(cands) == 1:
            pris.setdefault(cands[0][0], []).append((f["id"], cands[0][1]))
    n = {"nom": 0, "alias": 0, "ambigu": 0}
    for i, l in enumerate(lignes):
        a = alias.get(f"{l['nom']}|{l.get('pays', '')}")
        if a and a.get("id") in par_id:
            choix, lien = a["id"], "alias"
        else:
            fs = pris.get(i, [])
            if len(fs) > 1:
                ident = [x for x in fs if x[1]]
                fs = ident if len(ident) >= 1 else fs
                espn = [x for x in fs if x[0].startswith("espn-")]
                fs = espn if len(fs) > 1 and len(espn) == 1 else fs
            if len(fs) != 1:
                n["ambigu"] += len(fs) > 1
                continue
            choix, lien = fs[0][0], "nom"
        f = par_id[choix]
        l["id"], l["lien"] = choix, lien
        logos = f.get("logos") or {}
        logo = logos.get("70") or logos.get("240") or next(iter(logos.values()), None)
        if logo:
            l["logo"] = logo
        n[lien] += 1
    return n


def charger_alias_clubs() -> Dict[str, Any]:
    import json
    chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)), ALIAS_CLUBS)
    try:
        with open(chemin, encoding="utf-8") as f:
            return {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    except (OSError, ValueError):
        return {}


def conmebol_relie(precedent: Optional[Dict[str, Any]], aujourdhui: dt.date, get: Callable[[str], Any] = fetch_json,
                   get_texte: Callable[[str], Optional[str]] = fetch_text, vers_texte: Callable[[str], Optional[str]] = pdf_vers_texte,
                   alias: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Nouvelle édition du PDF, sinon le fichier précédent ; puis rapprochement des clubs avec les fiches publiées (refait à chaque
    passage : une fiche créée depuis est reliée). Index des fiches illisible = liens précédents gardés."""
    d = lire_conmebol(precedent, aujourdhui, get_texte, vers_texte) or precedent
    if not d or not d.get("lignes"):
        return None
    fiches = (get(FICHES_CLUBS_URL) or {}).get("clubs")
    if isinstance(fiches, list) and len(fiches) >= 50:
        n = relier_clubs(d["lignes"], fiches, charger_alias_clubs() if alias is None else alias)
        print(f"[CLASSEMENTS] CONMEBOL : {n['nom']} club(s) reliés par le nom, {n['alias']} par la table manuelle, {n['ambigu']} ambigu(s), "
              f"{len(d['lignes']) - n['nom'] - n['alias']} sans fiche")
    else:
        print("[WARN] index des fiches de club illisible : liens CONMEBOL précédents conservés")
    return d


# ------------------------------------------------------------------------------
# Écriture
# ------------------------------------------------------------------------------
def mettre_a_jour(saison: int, dossier: str = DOSSIER, maintenant: Optional[str] = None,
                  get: Callable[[str], Any] = fetch_json, ecrire: Optional[Callable[[str, Any], bool]] = None,
                  get_texte: Callable[[str], Optional[str]] = fetch_text, vers_texte: Callable[[str], Optional[str]] = pdf_vers_texte,
                  aujourdhui: Optional[dt.date] = None) -> Dict[str, bool]:
    """Écrit les classements lisibles ; jamais bloquant. {nom de fichier: réécrit ?}."""
    if ecrire is None:
        from clubs import ecrire as ecrire_clubs
        ecrire = ecrire_clubs
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    res: Dict[str, bool] = {}
    taches = (("fifa.json", lambda: lire_fifa(get)), ("uefa_clubs.json", lambda: lire_uefa_clubs(saison, get)),
              ("afc_pays.json", lambda: lire_afc("menNation", saison, get)), ("afc_clubs.json", lambda: lire_afc("menClub", saison, get)),
              ("concacaf_clubs.json", lambda: lire_concacaf("Club", get_texte)), ("concacaf_ligues.json", lambda: lire_concacaf("League", get_texte)),
              ("conmebol_clubs.json", lambda: conmebol_relie(_lire(os.path.join(dossier, "conmebol_clubs.json")), aujourdhui or dt.date.today(),
                                                             get, get_texte, vers_texte)))
    for nom, lire in taches:
        try:
            d = lire()
            if d is None:
                continue
            d["maj"] = maintenant
            res[nom] = ecrire(os.path.join(dossier, nom), d)
            print(f"[CLASSEMENTS] {nom} : {len(d['lignes'])} ligne(s), publication {d.get('publication')}, "
                  f"fichier {'réécrit' if res[nom] else 'inchangé'}")
        except Exception as e:   # jamais bloquant
            print(f"[WARN] classement {nom} non écrit : {type(e).__name__} : {e}")
    return res


# ------------------------------------------------------------------------------
# Tests (sans réseau)
# ------------------------------------------------------------------------------
def _test() -> None:
    sched = {"Results": [
        {"IdRankingSchedule": "FRS_Male_Football_20261125", "PublicationDateUTC": None, "RankingApproved": False},
        {"IdRankingSchedule": "FRS_Male_Football_20261118", "PublicationDateUTC": "2026-11-25T09:53:16.227Z", "RankingApproved": True},
        {"IdRankingSchedule": "FRS_Male_Football_20261007", "PublicationDateUTC": "2026-11-18T10:01:31.692Z", "RankingApproved": True}]}
    assert derniere_publication(sched) == {"id": "FRS_Male_Football_20261118", "date": "2026-11-25"}
    assert derniere_publication({"Results": []}) is None

    def eq(i: int, code: str, nom: str) -> Dict[str, Any]:
        return {"Rank": i, "IdCountry": code, "TeamName": [{"Description": nom}], "ConfederationName": "UEFA",
                "TotalPoints": 2000 - i + 0.484416, "PrevRank": i + 1, "PrevPoints": 1990 - i}
    rep = {"Results": [eq(1, "ESP", "Espagne"), eq(3, "FRA", "France")] + [eq(10 + i, f"X{i:02d}", f"Équipe {i}") for i in range(160)]}
    l = extraire_fifa(rep)
    assert l[0] == {"rang": 1, "code": "ESP", "nom": "Espagne", "conf": "UEFA", "points": 1999.48, "drapeau": "es",
                    "rang_prec": 2, "points_prec": 1989.0}, l[0]
    assert l[1]["code"] == "FRA" and l[1]["drapeau"] == "fr"
    assert extraire_fifa({"Results": rep["Results"][:100]}) == []                        # tronqué
    assert extraire_fifa({"Results": rep["Results"] + [eq(500, "ESP", "Espagne")]}) == []  # doublon
    pub_vu: List[str] = []

    def get(u: str) -> Any:
        pub_vu.append(u)
        return sched if "rankingschedules" in u else rep
    assert lire_fifa(get)["publication"] == "2026-11-25" and "rankingScheduleId=FRS_Male_Football_20261118" in pub_vu[1]

    def club(i: int, cid: str, nom: str, code: str) -> Dict[str, Any]:
        return {"member": {"id": cid, "displayName": nom, "countryCode": code, "logoUrl": f"https://img/{cid}.png"},
                "overallRanking": {"position": i, "totalValue": 140.25 - i, "trend": "UP"},
                "seasonRankings": [{"seasonYear": 2027, "totalValue": 12.0}, {"seasonYear": 2026, "totalValue": 30.0}]}
    urep = {"data": {"lastUpdateDate": "2026-12-10T22:06:16+0000",
                     "members": [club(1, "50037", "Bayern München", "GER"), club(4, "52747", "Paris", "FRA")]
                     + [club(10 + i, str(90000 + i), f"Club {i}", "ESP") for i in range(250)]}}
    u = extraire_uefa_clubs(urep, 2027)
    assert u[1] == {"rang": 4, "id": "52747", "nom": "Paris", "pays": "FRA", "drapeau": "fr", "points": 136.25,
                    "logo": "https://img/52747.png", "saison_points": 12.0, "tendance": "up"}, u[1]
    assert extraire_uefa_clubs({"data": {"members": urep["data"]["members"][:50]}}, 2027) == []
    d = lire_uefa_clubs(2027, lambda url: urep)
    assert d["publication"] == "2026-12-10" and d["saison"] == 2027

    # AFC
    assert saison_afc(2027) == "202627" and nom_afc("VISSEL KOBE (JPN)") == "Vissel Kobe" and nom_afc("AL QADSIAH CLUB (KSA)") == "Al Qadsiah Club"
    assert nom_afc("TAI PO FC (HKG)") == "Tai Po FC"
    def afc_l(i: int, code: str, nom: str, logo: str = "") -> Dict[str, Any]:
        return {"rank": i, "overall": 100.5 - i, "countryCode": code, "teamName": nom, "country": nom, "rankDiff": 0,
                "logo": {"bigLogo": logo} if logo else {}}
    rep_n = {"lastUpdated": "2026-12-10T05:10:30Z", "lines": [afc_l(2, "JPN", "JAPAN"), afc_l(1, "KSA", "SAUDI ARABIA")]
             + [afc_l(10 + i, f"Y{i:02d}", f"PAYS {i}") for i in range(40)]}
    n = extraire_afc(rep_n, "menNation")
    assert n[0] == {"rang": 1, "code": "KSA", "nom": "Arabie saoudite", "drapeau": "sa", "points": 99.5} and n[1]["nom"] == "Japon"
    rep_c = {"lines": [afc_l(1, "JPN", "VISSEL KOBE (JPN)", "https://logo.the-afc.com/u2738_200x200.png"),
                       afc_l(2, "KSA", "AL QADSIAH CLUB (KSA)", "https://logo.the-afc.com/uAL QADSIAH CLUB (KSA)_200x200.png")]
             + [afc_l(10 + i, "JPN", f"CLUB {i} (JPN)") for i in range(40)]}
    c = extraire_afc(rep_c, "menClub")
    assert c[0]["id"] == "afc-2738" and "logo" not in c[0] and "id" not in c[1]
    assert extraire_afc({"lines": rep_c["lines"][:5]}, "menClub") == []
    # CONCACAF (lignes réelles allégées du tableau Hypercube)
    tr_c = ('<tr data-region="North America" data-compid="2228"><td class="ranking-position">{r}</td><td><div class="ranking-entry-title"><div class="ranking-entry-logo">'
            '<img src="img/logos/103185.png?1684226190" alt=""></div><span class="ranking-entry-title-name">{n}</span></div></td><td><div class="ranking-entry-title">'
            '<div class="ranking-entry-logo"><img src="img/flags/3226.png" alt=""></div><span class="ranking-entry-title-name">{p}</span></div></td><td>Liga MX</td>'
            '<td class="ranking-value"><span class="position"></span></td><td class="ranking-value">1,279</td><td class="ranking-value" style="color: red;">-4</td></tr>')
    page = "<h2>CONCACAF CLUB RANKING INDEX — As of December 7, 2026</h2>" + "".join(
        tr_c.format(r=i + 1, n="Deportivo Toluca FC" if i == 0 else f"Club {i}", p="Mexico" if i == 0 else "Atlantis") for i in range(120))
    d = extraire_concacaf(page, "Club")
    assert d["publication"] == "2026-12-07" and d["lignes"][0] == {"rang": 1, "nom": "Deportivo Toluca FC", "pays": "MEX", "drapeau": "mx", "ligue": "Liga MX",
        "points": 1279.0, "logo": "https://www.hypercube.nl/CCR/img/logos/103185.png", "points_diff": -4.0}, d["lignes"][0]
    assert d["lignes"][1]["pays"] == "" and d["lignes"][1]["pays_nom"] == "Atlantis"   # pays inconnu : jamais deviné
    assert extraire_concacaf(page[:3000], "Club")["lignes"] == [] and extraire_concacaf(None, "League")["lignes"] == []
    tr_l = ('<tr data-region="North America"><td class="ranking-position">{r}</td><td>Liga MX</td><td class="ranking-entry-title"><div class="ranking-entry-logo">'
            '<img src="img/flags/3226.png" alt=""></div><span class="ranking-entry-title-name">Mexico</span></td><td class="ranking-value"><span class="position"></span></td>'
            '<td class="ranking-value">9,871</td><td class="ranking-value">0</td></tr>')
    l = extraire_concacaf("As of December 7, 2026" + "".join(tr_l.format(r=i + 1) for i in range(15)), "League")["lignes"]
    assert l[0] == {"rang": 1, "nom": "Mexique", "code": "MEX", "drapeau": "mx", "ligue": "Liga MX", "points": 9871.0, "points_diff": 0.0}, l[0]

    ecrits: Dict[str, Any] = {}
    r = mettre_a_jour(2027, "x", "2026-12-13T10:00:00Z", get=lambda url: urep if "uefa" in url else (sched if "schedules" in url else rep),
                      ecrire=lambda p, data: ecrits.setdefault(p, data) is data, get_texte=lambda url: None)
    assert r == {"fifa.json": True, "uefa_clubs.json": True} and ecrits[os.path.join("x", "fifa.json")]["maj"] == "2026-12-13T10:00:00Z"
    # source en panne : rien n'est écrit
    ecrits.clear()
    assert mettre_a_jour(2027, "x", get=lambda url: None, ecrire=lambda p, data: ecrits.setdefault(p, data) is data, get_texte=lambda url: None) == {} and not ecrits
    # CONMEBOL : PDF annuel (lignes réelles du classement 2026, `pdftotext -layout`)
    fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "classements", "conmebol_2026.txt")
    with open(fx, encoding="utf-8") as f:
        brut = f.read()
    lignes = [l for l in brut.splitlines() if re.match(r"^\s*\d+\s", l)]
    corps = "\n".join(lignes)
    tete = brut[:brut.index(lignes[0])]
    # ligne fabriquée : total incohérent (écartée) ; pays inconnu (sans code)
    fausse = "  999                Club Faux                Brasil                10,0             5         99,0"
    inconnu = "  998                Club Lointain                Atlantis                10,0             5         15,0"
    texte = tete + "\n".join([corps] * 20) + "\n" + fausse + "\n" + inconnu + "\nS/R      Club Sans Rang      Bolivia      0      0      0\n"
    d = extraire_conmebol(texte)
    assert d["edition"] == 2026 and d["emis"] == "2025-12-15", (d["edition"], d["emis"])
    assert d["lignes"][0]["rang"] == 1 and d["lignes"][0]["nom"] == "Palmeiras" and d["lignes"][0]["pays"] == "BRA" and d["lignes"][0]["drapeau"] == "br"
    assert d["lignes"][0]["points"] == 9828.6 and d["lignes"][0]["historique"] == 1157.6 and d["lignes"][0]["performance"] == 8671.0
    assert d["ecartees"] == 1 and d["sans_rang"] == 1 and not any(l["nom"] == "Club Faux" for l in d["lignes"])
    assert [l for l in d["lignes"] if l["nom"] == "Club Lointain"][0]["pays_nom"] == "Atlantis"
    assert extraire_conmebol(tete + corps)["lignes"] == []   # trop peu de lignes : rien
    page = '<a href="https://cdn.conmebol.com/wp-content/uploads/2025/12/Ranking-de-Clubes-CONMEBOL-2026-1.pdf">PDF</a>'
    url = "https://cdn.conmebol.com/wp-content/uploads/2025/12/Ranking-de-Clubes-CONMEBOL-2026-1.pdf"
    assert pdf_conmebol(page) == url and pdf_conmebol("rien") is None
    pages = {CONMEBOL_ARTICLE.format(annee=2026): page}
    r = lire_conmebol(None, dt.date(2026, 12, 13), get_texte=lambda u: pages.get(u), vers_texte=lambda u: texte)
    assert r and r["edition"] == 2026 and r["pdf"] == url and r["publication"] == "2025-12-15" and len(r["lignes"]) > 150
    assert lire_conmebol(r, dt.date(2026, 12, 13), get_texte=lambda u: pages.get(u), vers_texte=lambda u: 1 / 0) is None   # même PDF : pas relu
    assert lire_conmebol(None, dt.date(2026, 12, 13), get_texte=lambda u: pages.get(u), vers_texte=lambda u: None) is None   # illisible
    # rapprochement logique avec les fiches (noms réels des fiches ESPN / CONCACAF et du PDF)
    for x, y, ok in [("Ind. Medellín", "Independiente Medellín", True), ("Ind. Rivadavia", "Independiente", False), ("Racing (M)", "Racing Club (Montevideo)", True),
                     ("N Potosí", "Nacional Potosí", True), ("N Potosí", "Real Potosí", False), ("Alianza Atl", "Alianza Atlético", True),
                     ("Alianza Atl", "Carlos A. Mannucci", False), ("Vasco de Gama", "Vasco da Gama", True),
                     ("Tigres UANL", "Tigres", True), ("U. Católica", "Universidad Católica (Ecuador)", True), ("CIN", "Cincinnati", False)]:
        assert bool(noms_concordent(x, y)[0]) is ok, (x, y, noms_concordent(x, y))
    fiches = [{"id": "espn-16", "nom": "CA River Plate", "code_pays": "ARG", "logos": {"70": "r.png"}}, {"id": "espn-7764", "nom": "Platense", "code_pays": "ARG"},
              {"id": "espn-2022", "nom": "Cruzeiro", "code_pays": "BRA"}, {"id": "espn-20889", "nom": "CI Petrolero", "code_pays": "BOL"},
              {"id": "concacaf-x", "nom": "Toluca", "code_pays": "MEX"}, {"id": "espn-223", "nom": "Toluca FC", "code_pays": "MEX"},
              {"id": "espn-9744", "nom": "Ind. Rivadavia", "code_pays": "ARG"}, {"id": "espn-2", "nom": "River Plate", "code_pays": "URU"}]
    ls = [{"rang": 1, "nom": "River Plate", "pays": "ARG"}, {"rang": 2, "nom": "Platense", "pays": "ARG"}, {"rang": 3, "nom": "Cruzeiro", "pays": "BRA"},
          {"rang": 4, "nom": "Santa Cruz", "pays": "BRA"}, {"rang": 5, "nom": "Club Petrolero", "pays": "BOL"}, {"rang": 6, "nom": "Chaco Petrolero", "pays": "BOL"},
          {"rang": 7, "nom": "Independiente Petrolero", "pays": "BOL"}, {"rang": 8, "nom": "Toluca", "pays": "MEX"}, {"rang": 9, "nom": "Independiente", "pays": "ARG"}]
    n = relier_clubs(ls, fiches, {"Independiente Petrolero|BOL": {"id": "espn-20889"}})
    ids = {l["nom"]: l.get("id") for l in ls}
    assert ids == {"River Plate": "espn-16", "Platense": "espn-7764", "Cruzeiro": "espn-2022", "Santa Cruz": None, "Club Petrolero": None,
                   "Chaco Petrolero": None, "Independiente Petrolero": "espn-20889", "Toluca": "espn-223", "Independiente": None}, ids
    assert ls[0]["logo"] == "r.png" and "logo" not in ls[1] and n == {"nom": 4, "alias": 1, "ambigu": 0}, (ls[0], n)
    print("[OK] classements_mondiaux : tests passés")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--saison", type=int)
    ap.add_argument("--dossier", default=DOSSIER)
    ap.add_argument("--coefficients", action="store_true", help="met aussi à jour clubs/coefficients_pays.json")
    a = ap.parse_args()
    if a.test:
        _test()
        return 0
    import uefa
    saison = a.saison or uefa.season_year_for(dt.date.today())
    mettre_a_jour(saison, a.dossier)
    if a.coefficients:   # coefficients UEFA des pays (clubs/coefficients_pays.json), même cadence que les autres classements
        import clubs
        clubs.mettre_a_jour_coefficients(saison)
    return 0


if __name__ == "__main__":
    sys.exit(main())
