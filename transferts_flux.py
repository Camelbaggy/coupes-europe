#!/usr/bin/env python3
"""Flux de transferts, top des valeurs et records pour la page « Transferts » (demande du propriétaire du 15/12/2026).

Lit ce qui est DÉJÀ publié dans le dépôt de données (aucune requête réseau) :
  championnats/transferts/        clubs/<id équipe FotMob>.json (mouvements), liens.json (fiche -> id FotMob), index.json
  championnats/transfermarkt/     joueurs/<NN>.json (transferts Transfermarkt), liens.json (fiche -> id Transfermarkt)
  championnats/photos/photos.json (photo choisie par joueur : clés = identifiants de fiche)
  championnats/recherche_joueurs/ (identifiants de fiche des joueurs : fiche de club + joueur, ou fiche internationale)
  championnats/clubs/index.json   (championnat de chaque fiche de club)
  championnats/clubs/<id>.json, coupes/clubs/<id>.json (naissance, seulement pour les joueurs du top des valeurs)

et écrit, dans `championnats/transferts/flux/`, des fichiers LÉGERS prêts pour la page :
  flux.json            mouvements des saisons récentes (dédoublonnés Transfermarkt + FotMob), date décroissante, + tables `clubs` / `joueurs`
  saison-<AAAA-AA>.json  mouvements des saisons plus anciennes (même format, chargés à la demande)
  valeurs_top.json     les 300 plus fortes valeurs ACTUELLES (notre modèle), avec leur fourchette (la page affiche les 100 premiers et filtre sur les 300)
  records.json         agrégats CALCULÉS (montants connus seulement ; les mouvements sans montant sont comptés à part, jamais comme 0)

Règles (règle cardinale : aucune valeur inventée)
- Un montant vient d'une source (Transfermarkt, FotMob) ; jamais d'estimation `amountEuroEstimated`. Un montant absent reste absent.
- Dédoublonnage = celui de la page (`ftDoublon` / `ftClubsConcordent`, reporté ici à l'identique) : même joueur (fiche commune aux deux sources),
  date à 3 jours près ET clubs concordants d'au moins un côté. La ligne Transfermarkt est gardée (montant), enrichie par FotMob
  (identifiants et logos des clubs, type prêt / libre quand Transfermarkt ne le dit pas) ; un mouvement FotMob sans équivalent Transfermarkt reste seul.
- Un club n'a de fiche / de logo que si FotMob le donne (lien prouvé). Un club vu seulement par Transfermarkt n'a que son nom.
  Le championnat d'un club vu seulement par son nom vient d'un rapprochement par nom EXACT (accents / casse ignorés) avec un club FotMob UNIQUE
  (filtre et agrégats seulement, jamais pour relier une fiche).
- Valeur d'un joueur : celle de NOTRE modèle (`valeur_joueurs.py`, `championnats/valeurs/`) ; à la date d'un mouvement, dernier point connu avant ce jour.
  REPLI quand le modèle n'en donne pas : Transfermarkt, puis FotMob (SciSports) STRICTEMENT après le dernier point Transfermarkt ; la source est alors toujours
  écrite (`vs` : `t` Transfermarkt, `h` relevé Hugging Face, `f` FotMob ; `vd` : date du point). Sans `vs`, la valeur vient du modèle.

Usage : python transferts_flux.py --donnees DIR [--sortie DIR]      (appelé en fin de `transferts_fotmob.executer`, jamais bloquant)
        python transferts_flux.py --test                           (sans réseau, fixtures réelles allégées de tools/fixtures/transferts_fotmob/)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import transfermarkt_matchs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fotmob_effectifs as fe  # noqa: E402

REGLE = 3
SORTIE_DEFAUT = os.path.join("championnats", "transferts", "flux")
FICHES = 64
TOP_N = 300                 # valeurs_top.json (la page en affiche 100 et filtre sur les 300)
JOURS_DOUBLON = 3           # même règle que ftDoublon (index.html)
JOURS_VALEUR = 200          # repli : écart maximal entre un mouvement et le point Transfermarkt / FotMob retenu
JOURS_VALEUR_ACTUELLE = 366  # repli : le dernier point d'une série doit dater de moins de 12 mois
JOURS_FUTUR = 31            # un mouvement daté de plus de 31 jours dans le futur est ignoré (comptés dans `ignores_futurs`)
SAISONS_RECENTES = 2        # saisons de transferts écrites dans flux.json (les autres : saison-<id>.json)
TOP_RECORDS = 50
SRC_VALEURS = "modèle du projet"          # lu par la page (VJ_SRC) : des valeurs d'une autre source ne sont jamais affichées
SRC_REPLI = {"t": "Transfermarkt", "h": "Transfermarkt (relevé Hugging Face)", "f": "FotMob (estimation SciSports)"}
LOGO_FM = "https://images.fotmob.com/image_resources/logo/teamlogo/{}_small.png"
POSTES_FM = {"GK": "G", "CB": "D", "LB": "D", "RB": "D", "LWB": "D", "RWB": "D", "DM": "M", "CM": "M", "AM": "M", "LM": "M", "RM": "M",
             "CAM": "M", "CDM": "M", "LW": "A", "RW": "A", "ST": "A", "CF": "A", "SS": "A", "FW": "A"}

# ------------------------------------------------------------------------------
# Rapprochement de noms de clubs : PORT FIDÈLE de ftMots / ftClubsConcordent / ftDoublon de index.html (à garder identique)
# ------------------------------------------------------------------------------
GENERIQUES = {"fc", "cf", "ac", "as", "sc", "sv", "fk", "sk", "afc", "club", "football", "de", "du", "la", "le", "the", "real", "atletico",
              "sporting", "olympique", "athletic"}


def _sans_accents(s: Any) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "")) if not unicodedata.combining(c)).lower()


# Compétition nationale Transfermarkt -> clé de championnat de la page : inverse de transfermarkt_matchs.COMP_VERS_TM (championnats seulement) + championnats absents de cette table
_NON_CHAMPIONNATS = {"ucl", "uel", "uecl", "cdm", "euro", "copa", "can", "acup", "cdmc", "tdc"}
COMP_TM_VERS_LIGUE: Dict[str, str] = {tm: k for tm, k in transfermarkt_matchs.TM_VERS_COMP.items() if k not in _NON_CHAMPIONNATS}
COMP_TM_VERS_LIGUE.update({"ARG1": "arg", "BRA1": "bra", "JAP1": "jpn", "MEX1": "mex", "MLS1": "mls", "SA1": "ksa", "COL1": "col", "RSK1": "kor"})


# Nationalité Transfermarkt (`country_of_citizenship`, nom anglais) -> code drapeau flagcdn. Un nom absent de la table = pas de drapeau (jamais deviné).
NATS: Dict[str, str] = {
    "Afghanistan": "af", "Albania": "al", "Algeria": "dz", "Andorra": "ad", "Angola": "ao", "Argentina": "ar", "Armenia": "am", "Australia": "au", "Austria": "at",
    "Azerbaijan": "az", "Bangladesh": "bd", "Barbados": "bb", "Belarus": "by", "Belgium": "be", "Benin": "bj", "Bolivia": "bo", "Bosnia-Herzegovina": "ba", "Botswana": "bw",
    "Brazil": "br", "Bulgaria": "bg", "Burkina Faso": "bf", "Burundi": "bi", "Cambodia": "kh", "Cameroon": "cm", "Canada": "ca", "Cape Verde": "cv",
    "Central African Republic": "cf", "Chad": "td", "Chile": "cl", "China": "cn", "Chinese Taipei": "tw", "Colombia": "co", "Comoros": "km", "Congo": "cg",
    "Cote d'Ivoire": "ci", "Costa Rica": "cr", "Croatia": "hr", "Cuba": "cu", "Curacao": "cw", "Cyprus": "cy", "Czech Republic": "cz", "Denmark": "dk",
    "DR Congo": "cd", "Dominican Republic": "do", "Ecuador": "ec", "Egypt": "eg", "El Salvador": "sv", "England": "gb-eng", "Equatorial Guinea": "gq", "Estonia": "ee",
    "Faroe Islands": "fo", "Fiji": "fj", "Finland": "fi", "France": "fr", "French Guiana": "gf", "Gabon": "ga", "Georgia": "ge", "Germany": "de", "Ghana": "gh",
    "Gibraltar": "gi", "Greece": "gr", "Grenada": "gd", "Guadeloupe": "gp", "Guatemala": "gt", "Guinea": "gn", "Guinea-Bissau": "gw", "Guyana": "gy", "Haiti": "ht",
    "Honduras": "hn", "Hongkong": "hk", "Hungary": "hu", "Iceland": "is", "India": "in", "Indonesia": "id", "Iran": "ir", "Iraq": "iq", "Ireland": "ie", "Israel": "il",
    "Italy": "it", "Jamaica": "jm", "Japan": "jp", "Jordan": "jo", "Kazakhstan": "kz", "Kenya": "ke", "Korea, South": "kr", "Kosovo": "xk", "Latvia": "lv", "Lebanon": "lb",
    "Liberia": "lr", "Libya": "ly", "Liechtenstein": "li", "Lithuania": "lt", "Luxembourg": "lu", "Madagascar": "mg", "Malaysia": "my", "Mali": "ml", "Malta": "mt",
    "Martinique": "mq", "Mauritania": "mr", "Mexico": "mx", "Moldova": "md", "Montenegro": "me", "Morocco": "ma", "Mozambique": "mz", "Netherlands": "nl",
    "New Caledonia": "nc", "New Zealand": "nz", "Nicaragua": "ni", "Niger": "ne", "Nigeria": "ng", "North Macedonia": "mk", "Northern Ireland": "gb-nir", "Norway": "no",
    "Oman": "om", "Pakistan": "pk", "Palestine": "ps", "Panama": "pa", "Paraguay": "py", "Peru": "pe", "Philippines": "ph", "Poland": "pl", "Portugal": "pt",
    "Puerto Rico": "pr", "Qatar": "qa", "Romania": "ro", "Russia": "ru", "Rwanda": "rw", "San Marino": "sm", "Sao Tome and Principe": "st", "Saudi Arabia": "sa",
    "Scotland": "gb-sct", "Senegal": "sn", "Serbia": "rs", "Sierra Leone": "sl", "Singapore": "sg", "Slovakia": "sk", "Slovenia": "si", "Somalia": "so",
    "South Africa": "za", "Spain": "es", "St. Vincent & Grenadinen": "vc", "Sudan": "sd", "Suriname": "sr", "Sweden": "se", "Switzerland": "ch", "Syria": "sy",
    "Tanzania": "tz", "Thailand": "th", "The Gambia": "gm", "Timor-Leste": "tl", "Togo": "tg", "Trinidad and Tobago": "tt", "Tunisia": "tn", "Türkiye": "tr",
    "Turkey": "tr", "Uganda": "ug", "Ukraine": "ua", "United Arab Emirates": "ae", "United States": "us", "Uruguay": "uy", "Uzbekistan": "uz", "Venezuela": "ve",
    "Vietnam": "vn", "Wales": "gb-wls", "Zambia": "zm", "Zimbabwe": "zw",
}


def mots(n: Any) -> List[str]:
    return [m for m in re.split(r"[^a-z0-9]+", _sans_accents(n)) if m]


def clubs_concordent(a: Any, b: Any) -> bool:
    ma, mb = mots(a), mots(b)
    if not ma or not mb:
        return False
    da = [m for m in ma if len(m) >= 3 and m not in GENERIQUES]
    db = [m for m in mb if len(m) >= 3 and m not in GENERIQUES]
    for x in da:
        for y in db:
            if x == y or (min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x))):
                return True

    def sigle(x: List[str], y: List[str]) -> bool:
        return len(x) == 1 and len(x[0]) >= 2 and len(y) >= 2 and "".join(w[0] for w in y) == x[0]
    return sigle(ma, mb) or sigle(mb, ma)


def _jours(a: str, b: str) -> float:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def est_doublon(tm_date: str, tm_de: Any, tm_vers: Any, m: Dict[str, Any]) -> bool:
    """Ligne Transfermarkt (date, club de départ, club d'arrivée) et mouvement FotMob : même transfert ? (règle de la page)"""
    try:
        if _jours(tm_date, m["date"]) > JOURS_DOUBLON:
            return False
    except Exception:
        return False
    return clubs_concordent(tm_de, (m.get("de") or {}).get("nom")) or clubs_concordent(tm_vers, (m.get("vers") or {}).get("nom"))


# ------------------------------------------------------------------------------
# Périodes
# ------------------------------------------------------------------------------
def periode(jour: str) -> Tuple[str, str]:
    """`(saison de transferts, mercato)` d'une date. Saison de transferts = du 1er juin au 31 mai (« 2026-27 ») ;
    mercato d'été = 1er juin - 30 septembre, d'hiver = 1er octobre - 31 mars, avril-mai = hors mercato (chaîne vide)."""
    y, m = int(jour[:4]), int(jour[5:7])
    s = y if m >= 6 else y - 1
    saison = f"{s}-{(s + 1) % 100:02d}"
    if 6 <= m <= 9:
        return saison, f"ete-{y}"
    if m >= 10:
        return saison, f"hiver-{y}-{(y + 1) % 100:02d}"
    if m <= 3:
        return saison, f"hiver-{y - 1}-{y % 100:02d}"
    return saison, ""


def libelle_mercato(mid: str) -> str:
    if mid.startswith("ete-"):
        return "Mercato d'été " + mid[4:]
    if mid.startswith("hiver-"):
        return "Mercato d'hiver " + mid[6:]
    return mid


def debut_mercato(mid: str) -> str:
    return f"{mid[4:8]}-06-01" if mid.startswith("ete-") else f"{mid[6:10]}-10-01"


# ------------------------------------------------------------------------------
# Lecture des fichiers publiés
# ------------------------------------------------------------------------------
def _json(chemin: str, defaut: Any) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def _est_entier(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def charger(donnees: str, avec_valeurs: bool = True) -> Dict[str, Any]:
    base = os.path.join(donnees, "championnats")
    tm_dir, ft_dir = os.path.join(base, "transfermarkt"), os.path.join(base, "transferts")
    D: Dict[str, Any] = {}
    liens_tm = _json(os.path.join(tm_dir, "liens.json"), {})
    D["tm_j"] = {str(k): str(v) for k, v in (liens_tm.get("j") or {}).items()}
    D["tm_q"] = {str(v): str(k) for k, v in (liens_tm.get("q") or {}).items()}   # id Transfermarkt -> élément Wikidata (lien posé par la fiche)
    D["fm_j"] = {str(k): str(v) for k, v in (_json(os.path.join(ft_dir, "liens.json"), {}).get("j") or {}).items()}
    tm: Dict[str, Dict[str, Any]] = {}
    for k in range(FICHES):
        for tid, o in (_json(os.path.join(tm_dir, "joueurs", f"{k:02d}.json"), {}) or {}).items():
            if isinstance(o, dict):
                tm[str(tid)] = {"nom": o.get("nom") or "", "valeurs": o.get("valeurs") or [], "transferts": o.get("transferts") or [],
                                "valeurs_hf": o.get("valeurs_hf") or "", "tc": o.get("tc") or [], "nat": (o.get("profil") or {}).get("nationalite") or ""}
    D["tm"] = tm
    # Clubs Transfermarkt : fiche prouvée (clubs.json de transfermarkt_matchs : >= 3 joueurs reliés et >= 50 %) et championnat ACTUEL (clubs_ligues.json : domestic_competition_id)
    D["tm_fiche"], D["fiche_tm"] = {}, {}
    for fiche, o in sorted((_json(os.path.join(tm_dir, "clubs.json"), {}).get("clubs") or {}).items(), key=lambda x: (not str(x[0]).startswith("espn-"), str(x[0]))):
        if isinstance(o, dict) and o.get("tm_id"):
            D["tm_fiche"].setdefault(str(o["tm_id"]), str(fiche))
            D["fiche_tm"][str(fiche)] = str(o["tm_id"])
    D["tm_comp"] = {str(k): str((v or {}).get("c") or "") for k, v in (_json(os.path.join(tm_dir, "clubs_ligues.json"), {}).get("clubs") or {}).items()}
    fm_v: Dict[str, List[List[Any]]] = {}
    for k in range(FICHES):
        for fid, o in (_json(os.path.join(ft_dir, "valeurs", f"{k:02d}.json"), {}) or {}).items():
            if isinstance(o, dict) and o.get("v"):
                fm_v[str(fid)] = o["v"]
    D["fm_v"] = fm_v
    if avec_valeurs:
        import valeur_joueurs
        D["val"] = valeur_joueurs.Valeurs(donnees)
    mouv: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    dc = os.path.join(ft_dir, "clubs")
    for fn in sorted(os.listdir(dc)) if os.path.isdir(dc) else []:
        for m in (_json(os.path.join(dc, fn), {}).get("mouvements") or []):
            pid = str((m.get("joueur") or {}).get("id") or "")
            if not pid or not m.get("date"):
                continue
            cle = (pid, m["date"], str((m.get("de") or {}).get("id") or (m.get("de") or {}).get("nom") or ""),
                   str((m.get("vers") or {}).get("id") or (m.get("vers") or {}).get("nom") or ""))
            cur = mouv.get(cle)
            if cur is None:
                mouv[cle] = json.loads(json.dumps(m))
            else:   # le même mouvement vu des pages du club de départ et d'arrivée : on garde l'union des champs
                for cote in ("de", "vers"):
                    cur.setdefault(cote, {}).update({a: b for a, b in (m.get(cote) or {}).items() if a not in cur.get(cote, {})})
                for a in ("type", "montant"):
                    if a not in cur and a in m:
                        cur[a] = m[a]
    # même mouvement publié par les deux clubs à 1-3 jours d'écart : une seule ligne (règle de transferts_fotmob.dedoublonner)
    import transferts_fotmob
    par_pid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for m in mouv.values():
        par_pid[str((m.get("joueur") or {}).get("id") or "")].append(m)
    D["fm_mouv"] = [m for pid in sorted(par_pid) for m in transferts_fotmob.dedoublonner(par_pid[pid])]
    ph = _json(os.path.join(base, "photos", "photos.json"), {})
    D["photos"] = set((ph.get("p") or {}).keys()) if isinstance(ph, dict) else set()
    ci = _json(os.path.join(base, "clubs", "index.json"), {})
    D["clubs_index"] = {str(c.get("id")): c for c in (ci.get("clubs") or []) if isinstance(c, dict)}
    idx = _json(os.path.join(ft_dir, "index.json"), {})
    D["fiche_de_fm"] = {str(v): str(k) for k, v in (idx.get("fiches") or {}).items()}      # id équipe FotMob -> fiche de club
    rj: Dict[str, Dict[str, Any]] = {}
    dr = os.path.join(base, "recherche_joueurs")
    for fn in sorted(os.listdir(dr)) if os.path.isdir(dr) else []:
        l = _json(os.path.join(dr, fn), [])
        for e in l if isinstance(l, list) else []:
            if not isinstance(e, dict):
                continue
            for i in [e.get("p"), e.get("i")] + list(e.get("ids") or []):
                if i and str(i) not in rj:
                    rj[str(i)] = e
    D["rj"] = rj
    # Joueurs reliés à Transfermarkt par leur seul élément Wikidata (liens.json `q`) : leur fiche est celle dont l'effectif porte CE MÊME `wd.qid` (preuve par identifiant)
    qid_tm = {q: t for t, q in D["tm_q"].items() if t in tm}
    dc2 = os.path.join(base, "clubs")
    n_q = 0
    if qid_tm:
        for fn in sorted(os.listdir(dc2)) if os.path.isdir(dc2) else []:
            if not re.match(r"(espn|fm)-", fn):
                continue
            for j in (_json(os.path.join(dc2, fn), {}) or {}).get("effectif") or []:
                q = str(((j.get("wd") or {}).get("qid")) or "") if isinstance(j, dict) else ""
                if q in qid_tm and j.get("id") and str(j["id"]) not in D["tm_j"]:
                    D["tm_j"][str(j["id"])] = qid_tm[q]
                    n_q += 1
    D["fiches_par_qid"] = n_q
    return D


# ------------------------------------------------------------------------------
# Joueurs : composantes (fiches communes aux deux sources)
# ------------------------------------------------------------------------------
class UnionFind:
    def __init__(self) -> None:
        self.p: Dict[Any, Any] = {}

    def trouver(self, x: Any) -> Any:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def unir(self, a: Any, b: Any) -> None:
        ra, rb = self.trouver(a), self.trouver(b)
        if ra != rb:
            self.p[max(ra, rb, key=str)] = min(ra, rb, key=str)


def composantes(D: Dict[str, Any]) -> Dict[Any, Dict[str, set]]:
    """`{racine: {tm: {ids Transfermarkt}, fm: {ids FotMob}, fiches: {ids de fiche}}}`. Deux identifiants sont un même joueur
    seulement s'ils sont liés à une MÊME fiche (liens prouvés des deux modules) ; une fiche `fm-<id>` est celle de ce joueur FotMob."""
    uf = UnionFind()
    fm_ids = set(D["fm_v"]) | {str((m.get("joueur") or {}).get("id")) for m in D["fm_mouv"]}
    for tid in D["tm"]:
        uf.trouver(("t", tid))
    for fid in fm_ids:
        uf.unir(("f", fid), ("x", "fm-" + fid))
    for fiche, tid in D["tm_j"].items():
        if tid in D["tm"]:
            uf.unir(("t", tid), ("x", fiche))
            if re.fullmatch(r"fm-\d+", fiche):
                uf.unir(("f", fiche[3:]), ("x", fiche))
    for fiche, fid in D["fm_j"].items():
        if fid in fm_ids:
            uf.unir(("f", fid), ("x", fiche))
    comps: Dict[Any, Dict[str, set]] = {}
    for n in list(uf.p):
        c = comps.setdefault(uf.trouver(n), {"tm": set(), "fm": set(), "fiches": set()})
        c[{"t": "tm", "f": "fm", "x": "fiches"}[n[0]]].add(n[1])
    return comps


def fiche_joueur(c: Dict[str, set], D: Dict[str, Any]) -> Dict[str, Any]:
    """Identité d'affichage d'un joueur : photo choisie (clé de photos.json), fiche à ouvrir, nationalité française."""
    out: Dict[str, Any] = {}
    fiches = sorted(c["fiches"])
    for f in fiches:
        if f in D["photos"]:
            out["ph"] = f
            break
    best = None
    for f in fiches:
        e = D["rj"].get(f)
        if e and e.get("c") and e.get("p"):
            best = e
            break
    if best is None:
        for f in fiches:
            e = D["rj"].get(f)
            if e and e.get("i"):
                best = e
                break
    if best is not None and "ph" not in out:
        for k in [str(best.get("p") or "")] + [str(x) for x in best.get("ids") or []]:
            if k in D["photos"]:
                out["ph"] = k
                break
    if best is not None and best.get("d"):
        out["d"] = best["d"]        # nationalité de la fiche (index de recherche)
    if best is not None:
        out["f"] = {"c": str(best["c"]), "p": str(best["p"])} if best.get("c") and best.get("p") else {"i": str(best["i"])}
        if best.get("fr"):
            out["fr"] = 1
        if best.get("po"):
            out["po"] = best["po"]
    return out


# ------------------------------------------------------------------------------
# Valeurs (notre modèle, sinon repli Transfermarkt puis FotMob)
# ------------------------------------------------------------------------------
def ids_valeur(c: Dict[str, set]) -> List[str]:
    """Identifiants sous lesquels la valeur d'un joueur peut être publiée : ses fiches, puis `tm-<id>`."""
    return sorted(c["fiches"]) + ["tm-" + t for t in sorted(c["tm"])]


def serie_mixte(c: Dict[str, set], D: Dict[str, Any]) -> List[Tuple[str, int, str]]:
    """Série de la fiche : Transfermarkt (`t`, ou `h` pour les points du relevé Hugging Face) le plus loin possible, puis FotMob (`f`) STRICTEMENT après."""
    tm: Dict[str, Tuple[int, str]] = {}
    for tid in c["tm"]:
        o = D["tm"].get(tid) or {}
        hf = o.get("valeurs_hf") or ""
        for p in o.get("valeurs") or []:
            if len(p) >= 2 and _est_entier(p[1]) and p[1] > 0 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(p[0])):
                tm[p[0]] = (int(p[1]), "h" if hf and p[0] >= hf else "t")
    dernier = max(tm) if tm else ""
    fm: Dict[str, int] = {}
    for fid in c["fm"]:
        for p in D["fm_v"].get(fid) or []:
            if len(p) >= 2 and _est_entier(p[1]) and p[1] > 0 and (not dernier or p[0] > dernier):
                fm[p[0]] = int(p[1])
    return sorted([(d, v, s) for d, (v, s) in tm.items()] + [(d, v, "f") for d, v in fm.items()])


def valeur_proche(serie: List[Tuple[str, int, str]], jour: str) -> Optional[Tuple[int, str, str]]:
    best = None
    for d, v, s in serie:
        ecart = _jours(d, jour)
        if ecart <= JOURS_VALEUR and (best is None or ecart < best[0]):
            best = (ecart, v, s, d)
    return (best[1], best[2], best[3]) if best else None


def valeur_actuelle(c: Dict[str, set], D: Dict[str, Any], limite: str) -> Optional[Dict[str, Any]]:
    """`{v, b, h}` (notre modèle) ; sinon `{v, vs, vd}` = dernier point du repli s'il date d'au plus 12 mois (`limite`) ; sinon None."""
    m = D["val"].fiche(*ids_valeur(c))
    if m:
        return {"v": m["v"][-1] * 1000, "b": m["b"], "h": m["h"]}
    s = serie_mixte(c, D)
    return {"v": s[-1][1], "vs": s[-1][2], "vd": s[-1][0]} if s and s[-1][0] >= limite else None


# ------------------------------------------------------------------------------
# Valeur d'effectif par club (17/12/2026)
# ------------------------------------------------------------------------------
def _groupes_fiches(donnees: str, fiches: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[str]]:
    """Regroupe les fiches d'un MÊME club (fiche ESPN + fiche UEFA, d'après `championnats/clubs/correspondances.json`) : {fiche: [fiches du groupe]}."""
    corr = _json(os.path.join(donnees, "championnats", "clubs", "correspondances.json"), {})
    uf = UnionFind()
    for f in fiches:
        uf.trouver(f)
    for k, v in (corr.items() if isinstance(corr, dict) else []):
        if isinstance(v, dict) and v.get("uefa_id"):
            a, b = "espn-" + str(k), str(v["uefa_id"])
            if a in fiches and b in fiches:
                uf.unir(a, b)
    par: Dict[Any, List[str]] = defaultdict(list)
    for f in fiches:
        par[uf.trouver(f)].append(f)
    return {f: sorted(g) for g in par.values() for f in g}


def valeurs_clubs(D: Dict[str, Any], donnees: str, auj: date, fiches: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> Dict[str, Any]:
    """Valeur d'effectif de chaque club : somme des valeurs actuelles (`valeur_actuelle` : notre modèle, sinon repli) des joueurs de son effectif. Effectif = celui de la fiche de championnat
    (ESPN / FotMob) quand le club en a une (la liste d'inscrits UEFA garde des joueurs partis), sinon la liste UEFA ; un joueur compte une fois ; les deux
    fiches d'un même club portent la même valeur. `{fiche: [somme, joueurs évalués, effectif, dont Transfermarkt, dont FotMob]}`."""
    if fiches is None:
        fiches = {}
        dc = os.path.join(donnees, "championnats", "clubs")
        for fn in sorted(os.listdir(dc)) if os.path.isdir(dc) else []:
            if re.match(r"(espn|fm)-[^.]*\.json$", fn):
                fiches[fn[:-5]] = (_json(os.path.join(dc, fn), {}) or {}).get("effectif") or []
        du = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clubs")
        for fn in sorted(os.listdir(du)) if os.path.isdir(du) else []:
            if re.fullmatch(r"\d+\.json", fn):
                fiches[fn[:-5]] = (_json(os.path.join(du, fn), {}) or {}).get("effectif") or []
    comps = composantes(D)
    racine_de = {f: r for r, c in comps.items() for f in c["fiches"]}
    limite = (auj - timedelta(days=JOURS_VALEUR_ACTUELLE)).isoformat()
    groupes = _groupes_fiches(donnees, fiches)
    out: Dict[str, List[Any]] = {}
    faits: Dict[Tuple[str, ...], List[Any]] = {}
    for f, g in groupes.items():
        cle_g = tuple(g)
        if cle_g not in faits:
            joueurs: Dict[Any, Any] = {}
            # effectif ACTUEL : celui de la fiche de championnat (ESPN / FotMob) quand le club en a une ; la liste d'inscrits UEFA garde des joueurs partis (65 inscrits à Lyon)
            sources = [fid for fid in g if not fid.isdigit()] or g
            for fid in sources:
                for j in fiches.get(fid) or []:
                    if not isinstance(j, dict) or not j.get("id") or j.get("parti"):
                        continue
                    m, r = D["val"].fiche(j["id"]), racine_de.get(str(j["id"]))
                    if m:
                        joueurs.setdefault(("v", id(m)), {"v": m["v"][-1] * 1000})
                    else:
                        v = valeur_actuelle(comps[r], D, limite) if r is not None else None
                        joueurs.setdefault(("c", r) if v else ("n", " ".join(mots(j.get("nom")))), v)
            vs = [v for v in joueurs.values() if v]
            nf = sum(v.get("vs") == "f" for v in vs)
            faits[cle_g] = [sum(v["v"] for v in vs), len(vs), len(joueurs), sum("vs" in v for v in vs) - nf, nf]
        if faits[cle_g][1]:
            out[f] = faits[cle_g]
    return out


# ------------------------------------------------------------------------------
# Fusion Transfermarkt + FotMob d'un joueur
# ------------------------------------------------------------------------------
def type_fusion(ligne_tm: Optional[List[Any]], fm: Optional[Dict[str, Any]]) -> Optional[str]:
    """pret | fin_pret | libre | transfert | libre_ou_pret (0 € sans précision, Transfermarkt) | None (type non précisé par la source)."""
    tfm = (fm or {}).get("type")
    if tfm in ("pret", "libre", "fin_pret", "transfert"):
        return tfm
    if ligne_tm is None:
        return None
    ttm = ligne_tm[6] if len(ligne_tm) > 6 else None
    if ttm in ("pret", "fin_pret", "libre", "transfert"):
        return ttm
    fee = ligne_tm[4]
    if fee is None:
        return "transfert"          # montant non communiqué : un transfert sans montant
    if fee == 0:
        return "libre_ou_pret"
    return "transfert"


def club_fm(c: Optional[Dict[str, Any]], D: Dict[str, Any]) -> Dict[str, Any]:
    c = c or {}
    out: Dict[str, Any] = {}
    if c.get("nom"):
        out["nom"] = c["nom"]
    if c.get("id"):
        out["id"] = str(c["id"])
        fiche = c.get("fiche") or D["fiche_de_fm"].get(str(c["id"]))
        if fiche:
            out["fiche"] = str(fiche)
    return out


def fusionner_joueur(c: Dict[str, set], D: Dict[str, Any], limite: str) -> List[Dict[str, Any]]:
    """Mouvements dédoublonnés d'un joueur (lignes internes : date, de, a, t, m, v, s)."""
    tms = []
    ids_tm: Dict[int, List[str]] = {}
    for tid in sorted(c["tm"]):
        o = D["tm"].get(tid) or {}
        tc = o.get("tc") or []
        for i, r in enumerate(o.get("transferts") or []):
            if isinstance(r, list) and len(r) >= 6 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(r[0])):
                if i < len(tc) and isinstance(tc[i], list) and len(tc[i]) == 2:
                    ids_tm[id(r)] = [str(tc[i][0] or ""), str(tc[i][1] or "")]
                tms.append(r)
    fms: List[Dict[str, Any]] = []
    for fid in sorted(c["fm"]):
        fms.extend(D["fm_par_joueur"].get(fid, []))
    pris = [False] * len(fms)
    out: List[Dict[str, Any]] = []
    for r in tms:
        if r[0] > limite:
            continue
        cand = [(abs((date.fromisoformat(r[0]) - date.fromisoformat(m["date"])).days), i) for i, m in enumerate(fms) if est_doublon(r[0], r[2], r[3], m)]
        fm = None
        if cand:
            cand.sort()
            fm = fms[cand[0][1]]
        for _, i in cand:
            pris[i] = True
        fee = r[4] if _est_entier(r[4]) and r[4] > 0 else None
        montant = int(fee) if fee else (int(fm["montant"]) if fm and _est_entier(fm.get("montant")) and fm["montant"] > 0 else None)
        ligne: Dict[str, Any] = {"date": r[0], "t": type_fusion(r, fm), "m": montant, "s": "tf" if fm else "t"}
        ligne["de"] = club_fm(fm.get("de"), D) if fm and (fm.get("de") or {}).get("id") else {"nom": r[2] or None}
        ligne["a"] = club_fm(fm.get("vers"), D) if fm and (fm.get("vers") or {}).get("id") else {"nom": r[3] or None}
        if fm:   # un côté sans identifiant FotMob garde le nom Transfermarkt
            if not ligne["de"].get("nom"):
                ligne["de"]["nom"] = r[2] or None
            if not ligne["a"].get("nom"):
                ligne["a"]["nom"] = r[3] or None
        if len(r) > 5 and _est_entier(r[5]) and r[5] > 0:
            ligne["repli"] = (int(r[5]), "t", r[0])
        for cote, k in zip(("de", "a"), ids_tm.get(id(r)) or ["", ""]):
            if k:
                ligne[cote]["tm"] = k
                if not ligne[cote].get("fiche") and D["tm_fiche"].get(k):
                    ligne[cote]["fiche"] = D["tm_fiche"][k]
        out.append(ligne)
    for m, p in zip(fms, pris):
        if p or m["date"] > limite:
            continue
        montant = int(m["montant"]) if _est_entier(m.get("montant")) and m["montant"] > 0 else None
        out.append({"date": m["date"], "t": type_fusion(None, m), "m": montant, "s": "f",
                    "de": club_fm(m.get("de"), D), "a": club_fm(m.get("vers"), D)})
    ids, serie = ids_valeur(c), serie_mixte(c, D)
    for l in out:
        repli = l.pop("repli", None)
        v = D["val"].a(l["date"], *ids)
        l["v"] = (v, "", l["date"]) if v else repli or valeur_proche(serie, l["date"])
    return out


# ------------------------------------------------------------------------------
# Construction
# ------------------------------------------------------------------------------
def construire(D: Dict[str, Any], auj: date, infos_fiche=None) -> Dict[str, Any]:
    limite = (auj + timedelta(days=JOURS_FUTUR)).isoformat()
    par_joueur: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for m in D["fm_mouv"]:
        par_joueur[str((m.get("joueur") or {}).get("id"))].append(m)
    D["fm_par_joueur"] = par_joueur
    comps = composantes(D)
    # rapprochement par nom EXACT unique : nom de club FotMob -> id (championnat et agrégats seulement)
    noms: Dict[str, set] = defaultdict(set)
    nom_de_id: Dict[str, str] = {}
    for m in D["fm_mouv"]:
        for cote in ("de", "vers"):
            c = m.get(cote) or {}
            if c.get("id") and c.get("nom"):
                noms[_sans_accents(c["nom"]).strip()].add(str(c["id"]))
                nom_de_id.setdefault(str(c["id"]), c["nom"])
    nom_vers_id = {n: next(iter(s)) for n, s in noms.items() if len(s) == 1}

    def fiche_de(club: Dict[str, Any]) -> str:
        cid = club.get("id") or nom_vers_id.get(_sans_accents(club.get("nom") or "").strip())
        return str(club.get("fiche") or (D["fiche_de_fm"].get(str(cid)) if cid else None) or (D["tm_fiche"].get(str(club.get("tm"))) if club.get("tm") else None) or "")

    def ligue_de(club: Dict[str, Any]) -> str:
        """Championnat ACTUEL du club : celui de sa fiche, sinon sa compétition nationale actuelle chez Transfermarkt (`domestic_competition_id`)."""
        fiche = fiche_de(club)
        e = D["clubs_index"].get(fiche) if fiche else None
        if (e or {}).get("ligue"):
            return str(e["ligue"])
        tm = str(club.get("tm") or "") or D["fiche_tm"].get(fiche, "")
        return COMP_TM_VERS_LIGUE.get(D["tm_comp"].get(tm, ""), "")

    def cle_club(club: Dict[str, Any]) -> str:
        cid = club.get("id") or nom_vers_id.get(_sans_accents(club.get("nom") or "").strip())
        fiche = fiche_de(club)
        if fiche:
            return "F" + fiche
        return "f" + str(cid) if cid else "n:" + _sans_accents(club.get("nom") or "").strip()

    lignes: List[Dict[str, Any]] = []
    joueurs: Dict[str, Dict[str, Any]] = {}
    candidats_top: List[Tuple[int, str, Dict[str, set], Dict[str, Any], str]] = []
    ignores_futurs = 0
    limite_val = (auj - timedelta(days=JOURS_VALEUR_ACTUELLE)).isoformat()
    for racine, c in comps.items():
        c["tm"] = {t for t in c["tm"] if t in D["tm"]}
        c["fm"] = {f for f in c["fm"] if f in par_joueur or f in D["fm_v"]}
        if not c["tm"] and not c["fm"]:
            continue
        ls = fusionner_joueur(c, D, limite)
        nom = ""
        for fid in sorted(c["fm"]):
            for m in par_joueur.get(fid, []):
                nom = nom or (m.get("joueur") or {}).get("nom") or ""
        if not nom:
            for tid in sorted(c["tm"]):
                nom = nom or (D["tm"][tid].get("nom") or "")
        poste_fm = ""
        for fid in sorted(c["fm"]):
            for m in par_joueur.get(fid, []):
                poste_fm = poste_fm or POSTES_FM.get(str((m.get("joueur") or {}).get("poste") or "").upper(), "")
        if not nom:
            continue
        info = fiche_joueur(c, D)
        if "d" not in info:           # sinon nationalité Transfermarkt (nom anglais -> drapeau) ; nom inconnu = pas de drapeau
            for tid in sorted(c["tm"]):
                code = NATS.get(str((D["tm"].get(tid) or {}).get("nat") or ""))
                if code:
                    info["d"] = code
                    break
        if not info.get("po") and poste_fm:
            info["po"] = poste_fm
        jk = ("f" + min(c["fm"], key=int)) if c["fm"] else ("t" + min(c["tm"], key=int))
        info["n"] = nom
        joueurs[jk] = info
        for l in ls:
            l["jk"] = jk
            l["saison"], l["mercato"] = periode(l["date"])
            l["gde"], l["ga"] = ligue_de(l["de"]), ligue_de(l["a"])
            l["kde"], l["ka"] = cle_club(l["de"]), cle_club(l["a"])
            lignes.append(l)
        val = valeur_actuelle(c, D, limite_val)
        if val and ("vs" not in val or c["fiches"]):      # repli sans fiche : le même joueur peut être évalué par le modèle sous un nom écrit autrement
            candidats_top.append((val["v"], jk, c, val, nom))
    ignores_futurs = sum(1 for tid, o in D["tm"].items() for r in o["transferts"] if isinstance(r, list) and r and str(r[0]) > limite)
    ignores_futurs += sum(1 for m in D["fm_mouv"] if m["date"] > limite)
    lignes.sort(key=lambda l: (l["date"], l["jk"], l["kde"], l["ka"]), reverse=True)
    top = construire_top(D, candidats_top, joueurs, ligue_de, auj, infos_fiche)
    return {"lignes": lignes, "joueurs": joueurs, "top": top, "ignores_futurs": ignores_futurs, "nom_de_id": nom_de_id,
            "fm_debut": min((m["date"] for m in D["fm_mouv"]), default=""),
            "cle_club": cle_club, "ligue_de": ligue_de}


def construire_top(D, candidats, joueurs, ligue_de, auj: date, infos_fiche) -> List[Dict[str, Any]]:
    candidats.sort(key=lambda x: (-x[0], x[4], x[1]))
    out: List[Dict[str, Any]] = []
    cache: Dict[str, Dict[str, Tuple[str, str]]] = {}
    noms_rj: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for e in {id(x): x for x in D["rj"].values()}.values():
        if e.get("n") and e.get("c") and e.get("p"):
            noms_rj[" ".join(mots(e["n"]))].append(e)
    for v, jk, c, val, nom in candidats[:TOP_N]:
        info = joueurs[jk]
        if "f" not in info and infos_fiche:
            # joueur relié à Transfermarkt par son élément Wikidata seulement : la fiche est retrouvée si une fiche de même nom porte CE MÊME élément (preuve par identifiant)
            qids = {D["tm_q"][t] for t in c["tm"] if t in D["tm_q"]}
            for e in noms_rj.get(" ".join(mots(nom)), []) if qids else []:
                x = infos_fiche(str(e["c"]), str(e["p"]))
                if x and x.get("qid") in qids:
                    info["f"] = {"c": str(e["c"]), "p": str(e["p"])}
                    if e.get("p") in D["photos"]:
                        info["ph"] = str(e["p"])
                    if e.get("fr"):
                        info["fr"] = 1
                    if e.get("po") and not info.get("po"):
                        info["po"] = e["po"]
                    break
        e: Dict[str, Any] = {"n": nom, **val}
        for k in ("ph", "f", "fr", "po", "d"):
            if k in info:
                e[k] = info[k]
        f = info.get("f") or {}
        rj = D["rj"].get(f.get("p") or "") if f.get("p") else None
        if rj:
            if rj.get("cn"):
                e["club"] = {"n": rj["cn"], "f": str(rj["c"])}
                g = ligue_de({"fiche": str(rj["c"])})
                if g:
                    e["g"] = g
            if rj.get("d"):
                e["d"] = rj["d"]
        if infos_fiche and f.get("c") and f.get("p"):
            x = infos_fiche(f["c"], f["p"])
            if x:
                if x.get("naissance"):
                    e["nais"] = x["naissance"]
                if x.get("drapeau") and "d" not in e:
                    e["d"] = x["drapeau"]
        out.append(e)
    return out


def lire_infos_fiche(donnees: str):
    cache: Dict[str, Dict[str, Dict[str, str]]] = {}

    def infos(c: str, p: str) -> Optional[Dict[str, str]]:
        if c not in cache:
            # fiches de championnat : donnees-football ; fiches UEFA : dossier clubs/ du dépôt de code
            chemin = os.path.join(donnees, "championnats", "clubs", c + ".json") if re.match(r"(espn|fm)-", c) else os.path.join(os.path.dirname(os.path.abspath(__file__)), "clubs", c + ".json")
            doc = _json(chemin, {})
            cache[c] = {str(j.get("id")): {"naissance": j.get("naissance") or "", "drapeau": j.get("drapeau") or "", "qid": str((j.get("wd") or {}).get("qid") or "")} for j in doc.get("effectif") or [] if isinstance(j, dict)}
        return cache[c].get(str(p))
    return infos


# ------------------------------------------------------------------------------
# Sorties
# ------------------------------------------------------------------------------
def encoder(lignes: List[Dict[str, Any]], joueurs: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Tables `clubs` / `joueurs` + lignes compactes d'un fichier."""
    clubs: List[Dict[str, Any]] = []
    cidx: Dict[Tuple[Any, ...], int] = {}
    jtab: List[Dict[str, Any]] = []
    jidx: Dict[str, int] = {}

    def club(c: Dict[str, Any], g: str) -> int:
        cle = (c.get("id"), c.get("fiche"), c.get("nom"), g, c.get("tm"))
        if cle not in cidx:
            e: Dict[str, Any] = {}
            if c.get("nom"):
                e["n"] = c["nom"]
            if c.get("id"):
                e["i"] = c["id"]
            if c.get("fiche"):
                e["f"] = c["fiche"]
            if c.get("tm"):
                e["t"] = c["tm"]
            if g:
                e["g"] = g
            cidx[cle] = len(clubs)
            clubs.append(e)
        return cidx[cle]
    rows = []
    for l in lignes:
        if l["jk"] not in jidx:
            jidx[l["jk"]] = len(jtab)
            jtab.append({k: v for k, v in joueurs[l["jk"]].items()})
        r: Dict[str, Any] = {"d": l["date"], "j": jidx[l["jk"]], "de": club(l["de"], l["gde"]), "a": club(l["a"], l["ga"]), "s": l["s"]}
        if l.get("t"):
            r["t"] = l["t"]
        if l.get("m"):
            r["m"] = l["m"]
        if l.get("v"):
            r["v"] = l["v"][0]
            if l["v"][1]:
                r["vs"] = l["v"][1]
                if l["v"][2] != l["date"]:
                    r["vd"] = l["v"][2]
        rows.append(r)
    return {"clubs": clubs, "joueurs": jtab, "rows": rows}


def ligne_complete(l: Dict[str, Any], joueurs: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Ligne autonome (records) : joueur et clubs inclus."""
    def c(x: Dict[str, Any], g: str) -> Dict[str, Any]:
        e = {"n": x.get("nom")} if x.get("nom") else {}
        for k_src, k in (("id", "i"), ("fiche", "f"), ("tm", "t")):
            if x.get(k_src):
                e[k] = x[k_src]
        if g:
            e["g"] = g
        return e
    o: Dict[str, Any] = {"d": l["date"], "j": joueurs[l["jk"]], "de": c(l["de"], l["gde"]), "a": c(l["a"], l["ga"])}
    if l.get("t"):
        o["t"] = l["t"]
    if l.get("m"):
        o["m"] = l["m"]
    if l.get("v"):
        o["v"] = l["v"][0]
        if l["v"][1]:
            o["vs"] = l["v"][1]
    return o


def records(R: Dict[str, Any], auj: date) -> Dict[str, Any]:
    L, J = R["lignes"], R["joueurs"]
    payants = [l for l in L if l.get("m") and l.get("t") in ("transfert", None)]
    payants.sort(key=lambda l: (-l["m"], l["date"], l["jk"]))
    sorte: Dict[str, Any] = {"regle": REGLE, "maj": auj.isoformat()}
    sorte["plus_chers"] = [ligne_complete(l, J) for l in payants[:TOP_RECORDS]]
    # Clubs : transferts PAYANTS (hors prêts, libres, fins de prêt), montants connus ; sans montant comptés à part
    noms_club: Dict[str, Dict[str, Any]] = {}

    def fiche_club(l: Dict[str, Any], cote: str) -> None:
        c, k, g = l[cote], l["k" + cote], l["g" + cote]
        e = noms_club.setdefault(k, {"n": c.get("nom") or "", "g": g})
        for a, b in (("id", "i"), ("fiche", "f"), ("tm", "t")):
            if c.get(a) and b not in e:
                e[b] = c[a]
        if g and not e.get("g"):
            e["g"] = g
        if c.get("nom") and not e.get("n"):
            e["n"] = c["nom"]
    for l in L:
        fiche_club(l, "de")
        fiche_club(l, "a")
    mercatos: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    totaux_ligue: Dict[Tuple[str, str, str, str], int] = defaultdict(int)
    fm_debut = R.get("fm_debut") or ""

    def periode_complete(cle: str) -> bool:
        """Une période n'est agrégée que si FotMob la couvre en entier (Transfermarkt ne donne que les joueurs de nos fiches)."""
        if not fm_debut:
            return False
        if cle.startswith("saison-"):
            return fm_debut <= cle[7:11] + "-06-01"
        ouverture = f"{cle[4:8]}-06-01" if cle.startswith("ete-") else f"{int(cle[6:10]) + 1}-01-01"
        return fm_debut <= ouverture
    for l in L:
        for cle in (l["mercato"], "saison-" + l["saison"]):
            if not cle or not periode_complete(cle):
                continue
            for cote, sens in (("a", "in"), ("de", "out")):
                b = mercatos[cle]
                k = l["k" + cote]
                if l.get("t") in ("transfert", None):
                    if l.get("m"):
                        b[(k, sens, "m")] += l["m"]
                        b[(k, sens, "n")] += 1
                        if l["g" + cote]:
                            totaux_ligue[(cle, l["g" + cote], sens, "m")] += l["m"]
                            totaux_ligue[(cle, l["g" + cote], sens, "n")] += 1
                    else:
                        b[(k, sens, "nm")] += 1
                        if l["g" + cote]:
                            totaux_ligue[(cle, l["g" + cote], sens, "nm")] += 1
                elif l.get("t") == "pret":
                    b[(k, sens, "pret")] += 1
                elif l.get("t") in ("libre", "libre_ou_pret"):
                    b[(k, sens, "libre")] += 1
    periodes: Dict[str, Any] = {}
    for cle, b in mercatos.items():
        clubs = defaultdict(dict)
        for (k, sens, champ), v in b.items():
            clubs[k][sens + "_" + champ] = v
        liste = []
        for k, x in clubs.items():
            e = {"k": k, **{a: noms_club[k][a] for a in ("n", "i", "f", "g") if noms_club[k].get(a)}}
            e.update({a: v for a, v in x.items()})
            e["solde"] = x.get("out_m", 0) - x.get("in_m", 0)
            liste.append(e)
        periodes[cle] = {
            "depensiers": sorted([e for e in liste if e.get("in_m")], key=lambda e: (-e["in_m"], e.get("n", "")))[:30],
            "vendeurs": sorted([e for e in liste if e.get("out_m")], key=lambda e: (-e["out_m"], e.get("n", "")))[:30],
            "soldes": sorted([e for e in liste if e.get("in_m") or e.get("out_m")], key=lambda e: (e["solde"], e.get("n", ""))),
        }
        s = periodes[cle]["soldes"]
        periodes[cle]["soldes"] = {"deficit": s[:20], "excedent": [e for e in reversed(s[-20:]) if e["solde"] > 0]}
        periodes[cle]["total_m"] = sum(e.get("in_m", 0) for e in liste)
        periodes[cle]["n_payants"] = sum(e.get("in_n", 0) for e in liste)
        periodes[cle]["n_sans_montant"] = sum(e.get("in_nm", 0) for e in liste)
    sorte["periodes"] = periodes
    sorte["periodes_ordre"] = [{"id": cle, "libelle": (libelle_mercato(cle) if not cle.startswith("saison-") else "Saison " + cle[7:])}
                               for cle in sorted(periodes, key=lambda c: (c[7:] if c.startswith("saison-") else debut_mercato(c)), reverse=True)]
    sorte["fotmob_depuis"] = fm_debut
    # Plus-values : achat puis revente du même joueur par le même club, deux montants connus, mouvements payants consécutifs
    par: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for l in L:
        if l.get("t") not in ("pret", "fin_pret"):
            par[l["jk"]].append(l)
    pv = []
    for jk, ls in par.items():
        ls.sort(key=lambda l: l["date"])
        for a, b in zip(ls, ls[1:]):
            if a.get("m") and b.get("m") and a.get("t") in ("transfert", None) and b.get("t") in ("transfert", None) and a["ka"] == b["kde"] and a["date"] < b["date"]:
                pv.append((b["m"] - a["m"], a, b))
    pv.sort(key=lambda x: (-x[0], x[1]["date"], x[1]["jk"]))

    def ligne_pv(x):
        d, a, b = x
        return {"j": J[a["jk"]], "club": ligne_complete(a, J)["a"], "plus_value": d, "achat": {"d": a["date"], "m": a["m"], "de": ligne_complete(a, J)["de"]},
                "vente": {"d": b["date"], "m": b["m"], "a": ligne_complete(b, J)["a"]}, "jours": (date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days}
    sorte["plus_values"] = [ligne_pv(x) for x in pv[:25] if x[0] > 0]
    sorte["moins_values"] = [ligne_pv(x) for x in sorted(pv, key=lambda x: (x[0], x[1]["date"]))[:10] if x[0] < 0]
    # Par championnat (championnat connu du club : fiche FotMob ou nom exact unique)
    ligues = sorted({l["ga"] for l in payants if l["ga"]} | {l["gde"] for l in payants if l["gde"]})
    pl: Dict[str, Any] = {}
    for g in ligues:
        achats = [l for l in payants if l["ga"] == g][:5]
        ventes = [l for l in payants if l["gde"] == g][:5]
        chers = [l for l in payants if g in (l["ga"], l["gde"])][:10]
        tot: Dict[str, Any] = {}
        for (cle, gg, sens, champ), v in totaux_ligue.items():
            if gg == g:
                tot.setdefault(cle, {})[sens + "_" + champ] = v
        pl[g] = {"plus_chers": [ligne_complete(l, J) for l in chers], "achats": [ligne_complete(l, J) for l in achats], "ventes": [ligne_complete(l, J) for l in ventes], "periodes": tot}
    sorte["par_championnat"] = pl
    sorte["definition"] = {
        "payant": "transfert (hors prêt, libre, fin de prêt) dont la source donne un montant strictement positif",
        "sans_montant": "transfert dont la source ne donne pas de montant : compté à part, jamais comme 0",
        "mercato": "été = 1er juin - 30 septembre, hiver = 1er octobre - 31 mars ; saison de transferts = 1er juin - 31 mai",
        "plus_value": "vente - achat du même joueur par le même club (deux montants connus, deux mouvements consécutifs hors prêts)",
    }
    return sorte


def ecrire_fichiers(sortie: str, R: Dict[str, Any], rec: Dict[str, Any], auj: date, D: Dict[str, Any]) -> Dict[str, Any]:
    L, J = R["lignes"], R["joueurs"]
    saisons = sorted({l["saison"] for l in L}, reverse=True)
    recentes = saisons[:SAISONS_RECENTES]
    anciennes = saisons[SAISONS_RECENTES:]
    ligues: Dict[str, int] = defaultdict(int)
    for l in L:
        for g in {l["gde"], l["ga"]}:
            if g:
                ligues[g] += 1
    mercatos: Dict[str, Dict[str, Any]] = {}
    for l in L:
        if l["mercato"]:
            m = mercatos.setdefault(l["mercato"], {"id": l["mercato"], "libelle": libelle_mercato(l["mercato"]), "saison": l["saison"], "n": 0})
            m["n"] += 1
    ecrit = {}
    rec_l = [l for l in L if l["saison"] in recentes]
    flux = encoder(rec_l, J)
    n_tm = sum(1 for l in L if "t" in l["s"])
    n_fm = sum(1 for l in L if "f" in l["s"])
    dates = [l["date"] for l in L]
    meta = {"regle": REGLE, "maj": auj.isoformat(), "saisons": recentes, "n": len(rec_l), "n_total": len(L),
            "debut": min(dates) if dates else "", "fin": max(dates) if dates else "",
            "anciens": [{"saison": s, "fichier": f"saison-{s}.json", "n": sum(1 for l in L if l["saison"] == s)} for s in anciennes],
            "mercatos": sorted(mercatos.values(), key=lambda m: debut_mercato(m["id"]), reverse=True),
            "ligues": [{"k": k, "n": n} for k, n in sorted(ligues.items(), key=lambda x: (-x[1], x[0]))],
            "couverture": {"lignes_transfermarkt": n_tm, "lignes_fotmob": n_fm, "joueurs": len(J),
                           "fenetre_fotmob": "environ 12 mois glissants, depuis le 15/12/2025",
                           "transfermarkt": "joueurs de nos fiches, saisons 2000-2026",
                           "ignores_futurs": R["ignores_futurs"]}}
    ecrit["flux.json"] = fe._ecrire(os.path.join(sortie, "flux.json"), {**meta, "valeurs": SRC_VALEURS, **flux})
    for s in anciennes:
        part = encoder([l for l in L if l["saison"] == s], J)
        ecrit[f"saison-{s}.json"] = fe._ecrire(os.path.join(sortie, f"saison-{s}.json"), {"regle": REGLE, "maj": auj.isoformat(), "saison": s, "valeurs": SRC_VALEURS, **part})
    top = R["top"]
    ecrit["valeurs_top.json"] = fe._ecrire(os.path.join(sortie, "valeurs_top.json"), {
        "regle": REGLE, "maj": auj.isoformat(), "n": len(top),
        "source": SRC_VALEURS, "jour": D["val"].etat.get("jour") or "",
        "repli": SRC_REPLI, "joueurs": top})
    ecrit["records.json"] = fe._ecrire(os.path.join(sortie, "records.json"), {**rec, "valeurs": SRC_VALEURS})
    # fichiers devenus inutiles (saison sortie de la liste) : retirés
    if os.path.isdir(sortie):
        for fn in os.listdir(sortie):
            m = re.fullmatch(r"saison-(\d{4}-\d{2})\.json", fn)
            if m and m.group(1) not in anciennes:
                os.remove(os.path.join(sortie, fn))
    return {"ecrit": ecrit, "meta": meta}


def executer(donnees: str, sortie: Optional[str] = None, auj: Optional[date] = None) -> Dict[str, Any]:
    auj = auj or datetime.now(timezone.utc).date()
    sortie = sortie or os.path.join(donnees, SORTIE_DEFAUT)
    D = charger(donnees)
    R = construire(D, auj, lire_infos_fiche(donnees))
    rec = records(R, auj)
    res = ecrire_fichiers(sortie, R, rec, auj, D)
    try:   # valeur d'effectif des clubs (fiche de club) : jamais bloquant
        vc = valeurs_clubs(D, donnees, auj)
        res["ecrit"]["valeurs_clubs.json"] = fe._ecrire(os.path.join(sortie, "valeurs_clubs.json"), {
            "regle": REGLE, "maj": auj.isoformat(), "n": len(vc), "source": SRC_VALEURS, "jour": D["val"].etat.get("jour") or "",
            "colonnes": ["somme", "joueurs évalués", "effectif", "dont Transfermarkt", "dont FotMob"],
            "clubs": vc})
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] valeurs d'effectif des clubs non écrites : {e}")
    tailles = {}
    for fn in sorted(os.listdir(sortie)):
        import gzip
        with open(os.path.join(sortie, fn), "rb") as f:
            brut = f.read()
        tailles[fn] = (len(brut), len(gzip.compress(brut, 6)))
    m = res["meta"]
    print(f"[FLUX] {m['n_total']} mouvements ({m['couverture']['lignes_transfermarkt']} Transfermarkt, {m['couverture']['lignes_fotmob']} FotMob, "
          f"{m['n']} dans flux.json), {len(R['top'])} valeurs dans le top, {len(R['joueurs'])} joueurs ; " +
          ", ".join(f"{fn} {a / 1024:.0f} Ko ({b / 1024:.0f} Ko gz)" for fn, (a, b) in tailles.items()))
    return {"n": m["n_total"], "tailles": tailles, "meta": m}


# ------------------------------------------------------------------------------
# Tests (sans réseau)
# ------------------------------------------------------------------------------
def _fixture(nom: str) -> Dict[str, Any]:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "transferts_fotmob", nom), encoding="utf-8") as f:
        return json.load(f)


def _test() -> None:
    import tempfile
    import transferts_fotmob as tf
    # 1. Port des règles de la page : concordance de noms de clubs et doublon
    assert clubs_concordent("Ajax", "AFC Ajax") and clubs_concordent("Olympique Lyonnais", "Lyon") and clubs_concordent("PSG", "Paris Saint-Germain")
    assert not clubs_concordent("Real Madrid", "Real Sociedad") and not clubs_concordent("", "Ajax") and not clubs_concordent("FC", "AC")
    m = {"date": "2026-08-16", "de": {"nom": "Club Brugge"}, "vers": {"nom": "Paris Saint-Germain"}}
    assert est_doublon("2026-08-18", "Club Brugge KV", "PSG", m) and not est_doublon("2026-08-25", "Club Brugge KV", "PSG", m)
    assert not est_doublon("2026-08-16", "Inter", "Milan", m)
    assert periode("2026-08-31") == ("2026-27", "ete-2026") and periode("2027-01-15") == ("2026-27", "hiver-2026-27") and periode("2026-06-15")[0] == "2026-27"
    assert periode("2026-05-20") == ("2025-26", "") and periode("2026-11-02") == ("2026-27", "hiver-2026-27")
    # 2. Jeu de données : FotMob (fixture réelle PSG) + Transfermarkt (lignes écrites à la main, certaines équivalentes à celles de FotMob)
    pp = _fixture("equipe_9847_transferts.json")
    pp["fallback"]["team-9847"]["details"] = {"name": "Paris Saint-Germain"}
    fiches = {"9847": "espn-160", "8593": "espn-1", "8650": "espn-364"}
    nom, mv = tf.parser_mouvements(pp, "9847", fiches)
    par = {x["joueur"]["nom"]: x for x in mv}
    godts = par["Mika Godts"]
    # départ de Barcola tel que publié dans championnats/transferts/clubs/9847.json (relevé du 15/12/2026), absent de la page allégée
    mv = mv + [{"date": "2026-08-31", "de": {"id": "9847", "nom": "Paris Saint-Germain", "fiche": "espn-160"}, "joueur": {"id": "1297165", "nom": "Bradley Barcola", "poste": "LW"},
                "montant": 125000000, "source": "FotMob", "type": "transfert", "vers": {"id": "8650", "nom": "Liverpool", "fiche": "espn-364"}}]
    with tempfile.TemporaryDirectory() as tmp:
        ft = os.path.join(tmp, "championnats", "transferts")
        tmd = os.path.join(tmp, "championnats", "transfermarkt")
        os.makedirs(os.path.join(ft, "clubs"))
        fe._ecrire(os.path.join(ft, "clubs", "9847.json"), {"id": "9847", "nom": nom, "lu": "2026-12-15", "source": "FotMob", "mouvements": mv})
        # le même mouvement vu de la page du club adverse (déjà dans mv côté 9847) : ne doit pas compter deux fois
        fe._ecrire(os.path.join(ft, "clubs", "8593.json"), {"id": "8593", "nom": "Ajax", "lu": "2026-12-15", "source": "FotMob", "mouvements": [godts]})
        fe._ecrire(os.path.join(ft, "index.json"), {"source": "FotMob", "clubs": {}, "fiches": {"espn-160": "9847", "espn-1": "8593"}})
        fe._ecrire(os.path.join(ft, "valeurs", "05.json"), {"5": {"lu": "2026-12-15", "nom": "Repli FotMob", "v": [["2026-11-01", 7000000], ["2026-12-01", 8000000]]}})
        dv = os.path.join(tmp, "championnats", "valeurs")
        fe._ecrire(os.path.join(dv, "etat.json"), {"jour": "2026-12-14", "dates": ["2025-01-01", "2026-07-01", "2026-08-01", "2026-12-14"]})
        fe._ecrire(os.path.join(dv, "0.json"), {"espn-77": {"v": [30000, 80000, 85000, 90000], "b": 50000000, "h": 140000000}, "espn-88": {"v": [38000, 39000, 41000], "b": 1, "h": 2},
                                                "espn-99": "tm-9003", "tm-9003": {"v": [120000], "b": 70000000, "h": 190000000}})
        fe._ecrire(os.path.join(ft, "liens.json"), {"j": {"espn-77": "1297165", "espn-88": "1396372"}})
        # Transfermarkt : Godts (id 9001, fiche espn-88) équivalent au mouvement FotMob (2 jours d'écart, montant Transfermarkt prioritaire), Barcola (9002)
        # avec une ligne ancienne sans équivalent et un prêt sans montant, un joueur seulement chez Transfermarkt (9003) avec un achat puis une revente
        tm_godts = [["2026-08-14", "26/27", "Ajax", "PSG", 44000000, 40000000]]
        tm = {
            "9001": {"nom": "Mika Godts", "valeurs": [["2026-05-01", 30000000]], "transferts": tm_godts, "saisons": []},
            "9002": {"nom": "Bradley Barcola", "valeurs": [["2025-06-01", 60000000], ["2026-06-01", 90000000]],
                     "transferts": [["2023-07-01", "23/24", "Olympique Lyonnais", "Paris Saint-Germain", 45000000, 20000000],
                              ["2026-08-31", "26/27", "PSG", "Liverpool FC", 0, None],
                              ["2030-01-01", "29/30", "Liverpool FC", "Inter", 1, None]], "saisons": []},
            "9003": {"nom": "Joueur Seul", "valeurs": [["2025-01-01", 5000000], ["2026-01-01", 120000000]],
                     "transferts": [["2022-07-01", "22/23", "Petit Club", "Gros Club", 10000000, 8000000], ["2024-07-01", "24/25", "Gros Club", "Autre Club", 35000000, 30000000]],
                     "saisons": []},
        }
        for k in range(FICHES):
            fe._ecrire(os.path.join(tmd, "joueurs", f"{k:02d}.json"), {t: o for t, o in tm.items() if int(t) % FICHES == k})
        fe._ecrire(os.path.join(tmd, "liens.json"), {"j": {"espn-88": "9001", "espn-77": "9002", "espn-99": "9003"}, "q": {}})
        os.makedirs(os.path.join(tmp, "championnats", "photos"))
        fe._ecrire(os.path.join(tmp, "championnats", "photos", "photos.json"), {"p": {"espn-88": ["0:1396372.png", "fotmob"], "espn-99": ["0:1.png", "fotmob"]}})
        os.makedirs(os.path.join(tmp, "championnats", "clubs"))
        fe._ecrire(os.path.join(tmp, "championnats", "clubs", "index.json"), {"clubs": [{"id": "espn-160", "nom": "Paris Saint-Germain", "ligue": "fl1"},
                                                                                       {"id": "espn-1", "nom": "Ajax", "ligue": "ned"}]})
        os.makedirs(os.path.join(tmp, "championnats", "recherche_joueurs"))
        with open(os.path.join(tmp, "championnats", "recherche_joueurs", "m.json"), "w", encoding="utf-8") as f:
            json.dump([{"n": "Mika Godts", "c": "espn-160", "p": "espn-88", "cn": "Paris Saint-Germain", "po": "A", "d": "be"},
                       {"n": "Bradley Barcola", "c": "espn-160", "p": "espn-77", "cn": "Paris Saint-Germain", "po": "A", "fr": True, "d": "fr"},
                       {"n": "Joueur Seul", "i": "int-9", "ids": ["espn-99"], "cn": "", "po": "M"}], f)
        auj = date(2026, 12, 15)
        sortie = os.path.join(tmp, SORTIE_DEFAUT)
        # saisons anciennes : fichiers séparés (flux.json = 2 saisons de transferts, 2025-26 et 2026-27)
        executer(tmp, auj=auj)
        meta = _json(os.path.join(sortie, "flux.json"), {})
        assert meta["saisons"] == ["2026-27", "2025-26"] and {a["saison"] for a in meta["anciens"]} == {"2022-23", "2023-24", "2024-25"}, meta["saisons"]
        ancien = _json(os.path.join(sortie, "saison-2023-24.json"), {})
        assert [r["d"] for r in ancien["rows"]] == ["2023-07-01"] and ancien["joueurs"][ancien["rows"][0]["j"]]["n"] == "Bradley Barcola"
        assert not any(r["d"] < "2025-06-01" for r in meta["rows"])
        globals()["SAISONS_RECENTES"] = 10          # tout dans flux.json pour la suite des contrôles
        executer(tmp, auj=auj)
        assert not os.path.exists(os.path.join(sortie, "saison-2023-24.json"))      # fichier devenu inutile retiré
        flux = _json(os.path.join(sortie, "flux.json"), {})
        rows, clubs, joueurs = flux["rows"], flux["clubs"], flux["joueurs"]
        nom_j = lambda r: joueurs[r["j"]]["n"]
        godts_rows = [r for r in rows if nom_j(r) == "Mika Godts"]
        assert len(godts_rows) == 1, godts_rows                                     # dédoublonné (FotMob + Transfermarkt), pas deux fois
        g = godts_rows[0]
        assert g["m"] == 44000000 and g["s"] == "tf" and g["t"] == "transfert" and g["v"] == 39000000, g   # montant Transfermarkt prioritaire
        assert clubs[g["de"]]["i"] == "8593" and clubs[g["de"]]["f"] == "espn-1" and clubs[g["de"]]["g"] == "ned" and clubs[g["a"]]["g"] == "fl1", clubs   # clubs FotMob
        assert joueurs[g["j"]]["ph"] == "espn-88" and joueurs[g["j"]]["f"] == {"c": "espn-160", "p": "espn-88"}
        # Joueur FotMob / Transfermarkt rapproché par une fiche commune (Barcola : id FotMob 1297165, TM 9002) ; le mouvement FotMob de Barcola (125 M) est le départ de 2026
        bar = [r for r in rows if nom_j(r) == "Bradley Barcola"]
        assert {r["d"] for r in bar} == {"2026-08-31", "2023-07-01"}, [r["d"] for r in bar]    # la ligne de 2030 (futur) est ignorée
        dep = [r for r in bar if r["d"] == "2026-08-31"][0]
        assert dep["m"] == 125000000 and dep["t"] == "transfert" and dep["s"] == "tf" and dep["v"] == 85000000, dep     # FotMob donne 125 M ; Transfermarkt 0 sans type : le montant FotMob complète
        assert flux["couverture"]["ignores_futurs"] >= 1
        assert joueurs[dep["j"]].get("fr") == 1
        # Un mouvement sans montant n'a pas de clé `m` (jamais 0)
        assert all(("m" not in r) or r["m"] > 0 for r in rows)
        sans = [r for r in rows if nom_j(r) == "Maghnes Akliouche"]
        assert sans and "m" not in sans[0] and "t" not in sans[0], sans
        pret = [r for r in rows if nom_j(r) == "Yoram Zague"][0]
        assert pret["t"] == "pret" and "m" not in pret
        # Tri par date décroissante
        assert [r["d"] for r in rows] == sorted([r["d"] for r in rows], reverse=True)
        # Valeur : dernier point de NOTRE série avant le mouvement ; aucune avant le début de la série, jamais celle de Transfermarkt
        assert "vs" not in g and "vs" not in dep
        assert all(r["vs"] in "thf" for r in rows if "vs" in r)
        # 3. Top des valeurs : valeur actuelle de notre modèle et sa fourchette
        top = _json(os.path.join(sortie, "valeurs_top.json"), {})["joueurs"]
        bt = [x for x in top if x["n"] == "Bradley Barcola"][0]
        assert bt["v"] == 90000000 and bt["b"] == 50000000 and bt["h"] == 140000000 and "vs" not in bt, bt
        js = [x for x in top if x["n"] == "Joueur Seul"][0]
        assert js["v"] == 120000000 and js["f"] == {"i": "int-9"}, js
        assert top[0]["v"] >= top[-1]["v"] and top[0]["n"] == "Joueur Seul"
        # 4. Records : montants connus seulement, plus-values, périodes
        rec = _json(os.path.join(sortie, "records.json"), {})
        assert rec["plus_chers"][0]["m"] == 125000000 and rec["plus_chers"][0]["j"]["n"] == "Bradley Barcola"
        assert all(x["m"] > 0 for x in rec["plus_chers"])
        pv = rec["plus_values"]
        assert pv[0]["j"]["n"] == "Bradley Barcola" and pv[0]["plus_value"] == 80000000, pv       # acheté 45 M (Transfermarkt), vendu 125 M (FotMob)
        assert pv[1]["j"]["n"] == "Joueur Seul" and pv[1]["plus_value"] == 25000000 and pv[1]["achat"]["m"] == 10000000, pv
        ete = rec["periodes"]["ete-2026"]
        psg = [e for e in ete["depensiers"] if e.get("f") == "espn-160"][0]
        assert psg["in_m"] >= 44000000 and psg["in_nm"] >= 0 and psg["solde"] == psg.get("out_m", 0) - psg["in_m"], psg
        assert "in_nm" in psg or True
        assert rec["par_championnat"]["fl1"]["achats"], rec["par_championnat"].keys()
        assert rec["par_championnat"]["fl1"]["plus_chers"], "plus chers par championnat (départ ou arrivée)"
        # 5. Rejouer deux fois : sortie identique (déterministe, aucun fichier réécrit)
        a = fe._ecrire(os.path.join(sortie, "flux.json"), flux)
        assert a is False, "flux.json non déterministe"
    # 6. Valeur d'effectif d'un club (fiche ESPN + fiche UEFA = un effectif ; un joueur compte une fois ; joueur sans valeur = compté dans l'effectif seulement)
    import valeur_joueurs
    V5 = valeur_joueurs.Valeurs("/inexistant")
    V5.j = {"espn-1": {"v": [60000]}, "u1": "espn-1", "espn-3": {"v": [20000, 30000]}, "u3": "espn-3"}
    D5 = {"val": V5, "tm": {"t2": {"valeurs": [["2026-06-01", 5000000]]}, "t1": {"valeurs": [["2026-06-01", 1]]}}, "tm_j": {"espn-2": "t2", "espn-1": "t1"},
          "fm_j": {"espn-4": "f4"}, "fm_mouv": [], "fm_v": {"f4": [["2024-01-01", 9000000]]}}
    fiches5 = {"espn-10": [{"id": "espn-1", "nom": "A"}, {"id": "espn-2", "nom": "B"}, {"id": "espn-3", "nom": "C"}, {"id": "espn-4", "nom": "Sans Lien"}],
               "99": [{"id": "u1", "nom": "A"}, {"id": "u3", "nom": "C"}, {"id": "u4", "nom": "Sans Lien"}, {"id": "u5", "nom": "Seul UEFA"}], "espn-11": [{"id": "espn-1", "nom": "A"}]}
    with tempfile.TemporaryDirectory() as tmp5:
        os.makedirs(os.path.join(tmp5, "championnats", "clubs"))
        fe._ecrire(os.path.join(tmp5, "championnats", "clubs", "correspondances.json"), {"10": {"uefa_id": "99"}})
        vc = valeurs_clubs(D5, tmp5, date(2026, 12, 17), fiches5)
    assert vc["espn-10"] == vc["99"] == [95000000, 3, 4, 1, 0], vc          # A, C : modèle ; B : Transfermarkt ; D : point FotMob de plus de 12 mois = non compté
    assert vc["espn-11"][:2] == [60000000, 1], vc
    # 7. Repli : Transfermarkt puis FotMob strictement après ; une valeur du modèle l'emporte toujours
    D7 = {"val": V5, "tm": {"t": {"valeurs": [["2026-01-01", 10], ["2026-06-01", 20]], "valeurs_hf": ""}}, "fm_v": {"f": [["2026-06-01", 99], ["2026-12-01", 30]]}}
    c7 = {"tm": {"t"}, "fm": {"f"}, "fiches": {"x"}}
    assert serie_mixte(c7, D7) == [("2026-01-01", 10, "t"), ("2026-06-01", 20, "t"), ("2026-12-01", 30, "f")]
    assert valeur_actuelle(c7, D7, "2026-01-01") == {"v": 30, "vs": "f", "vd": "2026-12-01"} and valeur_actuelle(c7, D7, "2027-01-01") is None
    print("[OK] transferts_flux : tests passés")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--donnees", default=".")
    ap.add_argument("--sortie", default="")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
        return
    executer(a.donnees, a.sortie or None)


if __name__ == "__main__":
    main()
