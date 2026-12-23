#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Distinctions individuelles des joueurs (onglet Joueurs -> Distinctions ; étape 3 du plan validé par le propriétaire le 13/12/2026).

Source : tableaux de palmarès des pages Wikipédia FR (CC BY-SA 4.0), lus en wikitexte brut (`?action=raw`, niveaux_coupes.lire_wikitexte) :
Ballon d'or (podium depuis 1956), The Best / Joueur mondial de la FIFA (podium depuis 1991), Joueur de l'année de l'UEFA (podium), Trophée Kopa,
Trophée Yachine, Trophée Gerd Müller, Golden Boy (podium), Joueur africain de l'année (CAF), Soulier d'or européen et Trophées UNFP de Ligue 1
(meilleur joueur, espoir, gardien). RIEN n'est deviné : une édition sans lauréat lisible n'est pas écrite (« Non attribué » = `non_attribue`).

Chaque lauréat est relié à son élément Wikidata par le lien d'article (`pageprops.wikibase_item`) ; la fiche d'un joueur suivi est trouvée par CE
SEUL élément (`wd.qid` des effectifs de championnat, `wd` des fiches internationales) puis par ses identifiants dans l'index de recherche
(`championnats/recherche_joueurs/`) : jamais par le nom.

Soulier d'or de la saison EN COURS = CALCULÉ (`soulier_calcule`) d'après le barème publié par l'ESM : buts de championnat (première division)
x 2 pour les championnats classés 1 à 5 au coefficient UEFA des pays (`clubs/coefficients_pays.json`), x 1,5 pour 6 à 21, x 1 au-delà ;
seulement les championnats suivis (une saison sur l'année civile, Norvège, n'est pas comptée : rattachement à la saison ESM non vérifié).

Sortie (donnees-football) : `championnats/distinctions/<id>.json` {id, nom, source, page, url, licence, maj, editions[{annee, saison?, laureats[{rang,
nom, titre?, qid?, cle?, d?, club?, valeur?}] | non_attribue}]} + `index.json` {maj, distinctions[{id, nom, groupe, editions, derniere}], par_qid {qid:
[[id, annee, rang]]}} + `soulier.json` (calcul de la saison). Relu tous les 7 jours ; une page illisible ou réduite de plus de 20 % garde le fichier précédent.

    python distinctions.py --test
    python distinctions.py --donnees DIR [--forcer] [--coupes DIR]
"""

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

DOSSIER = os.path.join("championnats", "distinctions")
RELIRE_JOURS = 7
REGLE = 1

# col = index de colonne (grille du tableau, colspan / rowspan dépliés) ; podium = colonnes successives rang 1, 2, 3 ;
# rang = colonne qui porte {{1er}} / {{2e}} / {{3e}} ; club = colonne du club ; valeur = colonne de la valeur (buts) ; table = n-ième tableau
# (« wikitable ») après le titre de section `apres`.
DISTINCTIONS = {
    "ballon-or": {"nom": "Ballon d'or", "titre": "Ballon d'or", "groupe": "Mondial", "joueur": 2, "rang": 1, "club": 4},
    "the-best": {"nom": "The Best, joueur de la FIFA", "titre": "Meilleur footballeur de l'année FIFA", "groupe": "Mondial",
                 "podium": [(1, 2), (3, 4), (5, 6)]},
    "kopa": {"nom": "Trophée Kopa", "titre": "Trophée Kopa", "groupe": "Mondial", "joueur": 1, "club": 3, "selection": 2, "info": "meilleur joueur de moins de 21 ans"},
    "yachine": {"nom": "Trophée Yachine", "titre": "Trophée Yachine", "groupe": "Mondial", "joueur": 1, "club": 2, "selection": 3, "info": "meilleur gardien"},
    "gerd-muller": {"nom": "Trophée Gerd Müller", "titre": "Trophée Gerd Müller", "groupe": "Mondial", "joueur": 1, "club": 2, "valeur": 3,
                    "unite": "buts", "info": "meilleur buteur de la saison"},
    "golden-boy": {"nom": "Golden Boy", "titre": "Golden Boy (football)", "groupe": "Mondial", "podium": [(1, None), (2, None), (3, None)],
                   "info": "meilleur joueur de moins de 21 ans évoluant en Europe"},
    "soulier-or": {"nom": "Soulier d'or européen", "titre": "Soulier d'or européen", "groupe": "Mondial", "joueur": 1, "club": 2, "valeur": 3,
                   "unite": "buts", "saison": True, "tables": [0, 1], "info": "meilleur buteur des championnats européens (barème de l'ESM)"},
    "uefa": {"nom": "Joueur de l'année UEFA", "titre": "Joueur de l'année de l'UEFA", "groupe": "Continents", "podium": [(1, 2), (3, 4), (5, 6)]},
    "asie": {"nom": "Joueur asiatique de l'année (AFC)", "titre": "Asian Footballer of the Year", "langue": "en", "groupe": "Continents",
             "classements_seuls": True},
    "amsud": {"nom": "Joueur sud-américain de l'année", "titre": "South American Footballer of the Year", "langue": "en", "groupe": "Continents",
              "classements_seuls": True, "info": "El Mundo (1971-1985) puis El País (depuis 1986)"},
    "caf": {"nom": "Joueur africain de l'année (CAF)", "titre": "Joueur africain de l'année", "groupe": "Continents", "joueur": 1, "club": 3, "selection": 2},
    "unfp-joueur": {"nom": "Meilleur joueur de Ligue 1 (UNFP)", "titre": "Trophées UNFP du football", "groupe": "France", "joueur": 1,
                    "apres": "Meilleurs joueur, espoir, gardien et entraîneur"},
    "unfp-espoir": {"nom": "Meilleur espoir de Ligue 1 (UNFP)", "titre": "Trophées UNFP du football", "groupe": "France", "joueur": 2,
                    "apres": "Meilleurs joueur, espoir, gardien et entraîneur"},
    "unfp-gardien": {"nom": "Meilleur gardien de Ligue 1 (UNFP)", "titre": "Trophées UNFP du football", "groupe": "France", "joueur": 3,
                     "apres": "Meilleurs joueur, espoir, gardien et entraîneur"},
}

# ------------------------------------------------------------------------------
# Wikitexte : tableau -> grille
# ------------------------------------------------------------------------------
def _decouper(texte: str, sep: str) -> List[str]:
    """Découpe sur `sep` hors des [[…]] et {{…}}."""
    out, cour, prof, i = [], [], 0, 0
    while i < len(texte):
        if texte.startswith("[[", i) or texte.startswith("{{", i):
            prof += 1; cour.append(texte[i:i + 2]); i += 2; continue
        if texte.startswith("]]", i) or texte.startswith("}}", i):
            prof = max(0, prof - 1); cour.append(texte[i:i + 2]); i += 2; continue
        if prof == 0 and texte.startswith(sep, i):
            out.append("".join(cour)); cour = []; i += len(sep); continue
        cour.append(texte[i]); i += 1
    out.append("".join(cour))
    return out


def _cellule(brut: str) -> Tuple[Dict[str, int], str]:
    """« rowspan=2 align=center | texte » -> ({rowspan: 2}, texte) ; l'attribut n'est reconnu que s'il précède un « | » simple hors liens."""
    parts = _decouper(brut, "|")
    attrs: Dict[str, int] = {}
    texte = brut
    if len(parts) >= 2 and re.fullmatch(r"\s*([a-z-]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s]+)\s*)+", parts[0], re.I):
        texte = "|".join(parts[1:])
        for k, v in re.findall(r"(rowspan|colspan)\s*=\s*\"?(\d+)", parts[0], re.I):
            attrs[k.lower()] = int(v)
    return attrs, texte.strip()


def tableaux(texte: str) -> List[str]:
    """Contenu de chaque tableau `{| … |}` de premier niveau (les tableaux imbriqués restent dans leur parent)."""
    out, prof, debut = [], 0, 0
    for m in re.finditer(r"^\s*(\{\||\|\})", texte, re.M):
        if m.group(1) == "{|":
            if prof == 0:
                debut = m.end()
            prof += 1
        elif prof:
            prof -= 1
            if prof == 0:
                out.append(texte[debut:m.start()])
    return out


def grille(table: str) -> List[List[Optional[str]]]:
    """Lignes du tableau en grille : colspan répété, rowspan reporté sur les lignes suivantes (même colonne)."""
    lignes: List[List[str]] = [[]]
    for ligne in table.split("\n"):
        s = ligne.strip()
        if s.startswith("|-"):
            lignes.append([]); continue
        if s.startswith("|+") or not s or not (s.startswith("|") or s.startswith("!")):
            if lignes[-1] and s and not s.startswith("|+"):
                lignes[-1][-1] += "\n" + s          # suite d'une cellule sur plusieurs lignes
            continue
        corps = s[1:]
        for c in _decouper(corps, "!!" if s.startswith("!") else "||"):
            if s.startswith("!"):
                for c2 in _decouper(c, "||"):
                    lignes[-1].append(c2)
            else:
                lignes[-1].append(c)
    res: List[List[Optional[str]]] = []
    report: Dict[int, Tuple[int, str]] = {}
    for brutes in lignes:
        if not brutes:
            continue
        row: List[Optional[str]] = []
        col = 0
        file = list(brutes)
        while file or col in report:
            if col in report:
                n, t = report[col]
                row.append(t)
                if n <= 1:
                    del report[col]
                else:
                    report[col] = (n - 1, t)
                col += 1
                continue
            attrs, t = _cellule(file.pop(0))
            for _ in range(attrs.get("colspan", 1)):
                if attrs.get("rowspan", 1) > 1:
                    report[col] = (attrs["rowspan"] - 1, t)
                row.append(t)
                col += 1
        res.append(row)
    return res


# ------------------------------------------------------------------------------
# Cellules : année, joueur(s), club
# ------------------------------------------------------------------------------
RE_LIEN = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
RE_TRINOM = re.compile(r"\{\{\s*TriNom\s*\|([^|}]*)\|([^|}]*)(?:\|[^}]*)?\}\}", re.I)
RE_DRAPEAU = re.compile(r"\{\{\s*([A-Z]{3})(?:\s*\([^)]*\))?(?:-d|\s+football)\s*\}\}")
RE_RANG = re.compile(r"\{\{\s*(1er|2e|3e)\s*\}\}")


def annee_cellule(t: Optional[str]) -> Optional[int]:
    if not t:
        return None
    m = re.search(r"\b(19[5-9]\d|20\d\d)\b", t)
    return int(m.group(1)) if m else None


def saison_cellule(t: Optional[str]) -> Optional[str]:
    if not t:
        return None
    a = list(dict.fromkeys(re.findall(r"\b(19[5-9]\d|20\d\d)\b", t)))
    return f"{a[0]}-{a[1][2:]}" if len(a) >= 2 and int(a[1]) == int(a[0]) + 1 else None


def nettoyer(t: str) -> str:
    t = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", t, flags=re.S)
    t = re.sub(r"\{\{\s*(note|,|refnec|réf\. nécessaire)[^}]*\}\}", "", t, flags=re.I)
    return t


def sans_parentheses(t: str) -> str:
    """Retire les parenthèses HORS des liens [[…]] / modèles {{…}} (« Joueur (poste - [[Club]]) ») ; celles d'un titre d'article restent."""
    out, prof_lien, prof_par, i = [], 0, 0, 0
    while i < len(t):
        d = t[i:i + 2]
        if d in ("[[", "{{"):
            prof_lien += 1
            if not prof_par: out.append(d)
            i += 2; continue
        if d in ("]]", "}}") and prof_lien:
            prof_lien -= 1
            if not prof_par: out.append(d)
            i += 2; continue
        c = t[i]
        if prof_lien == 0 and c == "(":
            prof_par += 1
        elif prof_lien == 0 and c == ")" and prof_par:
            prof_par -= 1
        elif not prof_par:
            out.append(c)
        i += 1
    return "".join(out)


def personnes(cellule: Optional[str]) -> List[Dict[str, str]]:
    """Joueur(s) d'une cellule : par segment (<br>, « et »), le premier lien d'article (ou {{TriNom}}) HORS parenthèses / <small> ;
    drapeau = modèle {{XXX-d}} qui le précède dans le segment."""
    if not cellule:
        return []
    out = []
    t = nettoyer(cellule)
    for seg in re.split(r"<br\s*/?>", t):
        seg_sans = re.sub(r"<small>.*?</small>", "", seg, flags=re.S)
        seg_sans = sans_parentheses(seg_sans)
        m_t = RE_TRINOM.search(seg_sans)
        m_l = RE_LIEN.search(seg_sans)
        cand = []
        if m_t:
            cand.append((m_t.start(), f"{m_t.group(1).strip()} {m_t.group(2).strip()}", None))
        if m_l and not m_l.group(1).strip().lower().startswith(("fichier:", "file:", "image:", "catégorie:")):
            cand.append((m_l.start(), m_l.group(1).strip(), (m_l.group(2) or m_l.group(1)).strip()))
        if not cand:
            continue
        pos, titre, lib = min(cand)
        d = RE_DRAPEAU.search(seg_sans[:pos])
        nom = re.sub(r"'{2,}", "", lib or titre).strip()
        x = {"titre": titre, "nom": nom}
        if d:
            x["code"] = d.group(1)
        out.append(x)
    return out


def club_cellule(cellule: Optional[str], segment: int = 0) -> Optional[str]:
    """Nom du ou des clubs (libellés des liens, « / » entre eux)."""
    if not cellule:
        return None
    segs = re.split(r"<br\s*/?>", nettoyer(cellule))
    seg = segs[segment] if segment < len(segs) else segs[0]
    noms = [(m.group(2) or m.group(1)).strip() for m in RE_LIEN.finditer(seg)]
    noms = [n for n in noms if n and not n.lower().startswith(("fichier:", "file:"))]
    return " / ".join(noms) or None


def club_entre_parentheses(cellule: Optional[str]) -> Optional[str]:
    """Golden Boy, UNFP : « Joueur (poste - [[Club]]) » / « Joueur <small>([[Club]])</small> » -> libellé(s) des liens entre parenthèses."""
    if not cellule:
        return None
    t, groupes, prof_lien, prof, cour, i = nettoyer(cellule), [], 0, 0, [], 0
    while i < len(t):
        d = t[i:i + 2]
        if d in ("[[", "{{") or (d in ("]]", "}}") and prof_lien):
            prof_lien += 1 if d in ("[[", "{{") else -1
            if prof: cour.append(d)
            i += 2; continue
        c = t[i]
        if prof_lien == 0 and c == "(":
            prof += 1
            if prof == 1: cour = []; i += 1; continue
        elif prof_lien == 0 and c == ")" and prof:
            prof -= 1
            if prof == 0: groupes.append("".join(cour)); i += 1; continue
        if prof: cour.append(c)
        i += 1
    g = next((x for x in groupes if "[[" in x), None)
    if not g:
        return None
    noms = [(x.group(2) or x.group(1)).strip() for x in RE_LIEN.finditer(g)]
    return " / ".join(n for n in noms if n) or None


def valeur_cellule(t: Optional[str]) -> Optional[float]:
    if not t:
        return None
    m = re.search(r"(\d+(?:[.,]\d+)?)", re.sub(r"<[^>]+>|'{2,}|align\s*=\s*\"?\w+\"?\s*\|", "", nettoyer(t)))
    return float(m.group(1).replace(",", ".")) if m else None


def drapeau(code: Optional[str]) -> Optional[str]:
    if not code:
        return None
    try:
        from netutil import FLAG_CODES
    except Exception:
        FLAG_CODES = {}
    c = {"ALL": "GER", "SUE": "SWE", "HOL": "NED", "SUI": "SUI"}.get(code, code)
    return FLAG_CODES.get(c)


# ------------------------------------------------------------------------------
# Une page -> éditions
# ------------------------------------------------------------------------------
def table_de(texte: str, cfg: Dict[str, Any]) -> Optional[str]:
    if cfg.get("apres"):
        i = texte.find(cfg["apres"])
        if i < 0:
            return None
        texte = texte[i:]
    tabs = [t for t in tableaux(texte) if "wikitable" in t.split("\n", 1)[0]]
    if cfg.get("tables"):
        return "\n|-\n".join(tabs[i] for i in cfg["tables"] if i < len(tabs)) or None
    n = cfg.get("table", 0)
    return tabs[n] if n < len(tabs) else None


def analyser(cle: str, texte: str) -> List[Dict[str, Any]]:
    cfg = DISTINCTIONS[cle]
    table = table_de(texte, cfg)
    if not table:
        return []
    eds: Dict[int, Dict[str, Any]] = {}
    ordre: List[int] = []
    for row in grille(table):
        if not row:
            continue
        an = annee_cellule(row[0])
        if not an or (row[0] or "").count("[[") > 3 or re.search(r"décern|attribu", row[0] or "", re.I):
            continue
        sais = saison_cellule(row[0]) if cfg.get("saison") else None
        if sais:
            an = int(sais[:4]) + 1
        ed = eds.get(an)
        if ed is None:
            ed = eds[an] = {"annee": an, "laureats": []}
            if sais:
                ed["saison"] = sais
            ordre.append(an)
        corps = " ".join(c or "" for c in row[1:])
        if re.search(r"non attribu|pas attribu|pas décern|non décern", corps, re.I) and not any(personnes(c) for c in row[1:3]):
            ed["non_attribue"] = True
            continue
        lus: List[Tuple[int, Dict[str, str], Optional[str], Optional[float]]] = []
        if cfg.get("podium"):
            for rang, (cj, cc) in enumerate(cfg["podium"], start=1):
                cel = row[cj] if cj < len(row) else None
                for p in personnes(cel)[:1]:
                    club = club_cellule(row[cc]) if cc is not None and cc < len(row) else club_entre_parentheses(cel)
                    lus.append((rang, p, club, None))
        else:
            cj = cfg["joueur"]
            cel = row[cj] if cj < len(row) else None
            ps = personnes(cel)
            rang = 1
            if cfg.get("rang") is not None:
                m = RE_RANG.search(row[cfg["rang"]] or "") if cfg["rang"] < len(row) else None
                if not m:
                    continue
                rang = {"1er": 1, "2e": 2, "3e": 3}[m.group(1)]
            val = valeur_cellule(row[cfg["valeur"]]) if cfg.get("valeur") is not None and cfg["valeur"] < len(row) else None
            sel = cfg.get("selection")
            dsel = RE_DRAPEAU.search(row[sel] or "") if sel is not None and sel < len(row) else None
            for i, p in enumerate(ps):
                if dsel and not p.get("code") and len(ps) == 1:
                    p["code"] = dsel.group(1)
                cc = cfg.get("club")
                club = club_cellule(row[cc], i) if cc is not None and cc < len(row) else club_entre_parentheses(cel)
                lus.append((rang, p, club, val))
        for rang, p, club, val in lus:
            if any(l["titre"] == p["titre"] and l["rang"] == rang for l in ed["laureats"]):
                continue
            x: Dict[str, Any] = {"rang": rang, "nom": re.sub(r"\s*\(\d+\)\s*$", "", p["nom"]), "titre": p["titre"]}
            if drapeau(p.get("code")):
                x["d"] = drapeau(p.get("code"))
            if club:
                x["club"] = club
            if val is not None:
                x["valeur"] = int(val) if float(val).is_integer() else val
            ed["laureats"].append(x)
    out = []
    for an in ordre:
        ed = eds[an]
        ed["laureats"].sort(key=lambda l: l["rang"])
        if ed["laureats"] or ed.get("non_attribue"):
            if ed["laureats"]:
                ed.pop("non_attribue", None)
            out.append(ed)
    return sorted(out, key=lambda e: e["annee"], reverse=True)


# ------------------------------------------------------------------------------
# Rapprochement avec les fiches (élément Wikidata seulement)
# ------------------------------------------------------------------------------
def _lire(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def qid_vers_cle(donnees: str) -> Dict[str, str]:
    """{QID: clé de l'index de recherche} : élément Wikidata des effectifs de championnat (wd.qid) et des fiches internationales (wd.qid),
    puis l'entrée de l'index qui porte l'identifiant du joueur. Un élément porté par deux entrées différentes = aucun lien."""
    import fil_joueurs
    index = fil_joueurs.charger_index(donnees)
    vus: Dict[str, set] = {}
    for f in glob.glob(os.path.join(donnees, "championnats", "clubs", "espn-*.json")):
        for j in (_lire(f) or {}).get("effectif") or []:
            q = ((j.get("wd") or {}).get("qid"))
            e = index.get(str(j.get("id")))
            if q and e:
                vus.setdefault(q, set()).add(fil_joueurs.cle_entree(e))
    for f in glob.glob(os.path.join(donnees, "internationales", "fiches", "joueurs", "*.json")):
        js = (_lire(f) or {}).get("joueurs") or {}
        for j in (js.values() if isinstance(js, dict) else js):
            if not isinstance(j, dict):
                continue
            q = (j.get("wd") or {}).get("qid") if isinstance(j.get("wd"), dict) else None
            ids = [str(x.get("id") if isinstance(x, dict) else x) for x in (j.get("ids") or [])] + [str(j.get("id"))]
            e = next((index[i] for i in ids if i in index), None)
            if q and e:
                vus.setdefault(q, set()).add(fil_joueurs.cle_entree(e))
    return {q: next(iter(s)) for q, s in vus.items() if len(s) == 1}


def relier(editions: List[Dict[str, Any]], qids: Dict[str, str], cles: Dict[str, str]) -> int:
    n = 0
    for ed in editions:
        for l in ed.get("laureats", []):
            q = qids.get(l.get("titre", ""))
            if q:
                l["qid"] = q
                if q in cles:
                    l["cle"] = cles[q]; n += 1
    return n


# ------------------------------------------------------------------------------
# Soulier d'or calculé (saison en cours)
# ------------------------------------------------------------------------------
PAYS_LIGUE = {"pl": "ENG", "liga": "ESP", "sa": "ITA", "bl": "GER", "fl1": "FRA", "por": "POR", "ned": "NED", "bel": "BEL", "tur": "TUR",
              "gre": "GRE", "aut": "AUT", "den": "DEN", "cze": "CZE", "pol": "POL", "cyp": "CYP", "sui": "SUI"}   # 5 derniers : 15/12/2026


def coefficient_esm(rang_pays: Optional[int]) -> Optional[float]:
    if not rang_pays:
        return None
    return 2.0 if rang_pays <= 5 else 1.5 if rang_pays <= 21 else 1.0


def soulier_calcule(donnees: str, coupes: Optional[str], index: Dict[str, Dict[str, Any]], maintenant: str) -> Optional[Dict[str, Any]]:
    import fil_joueurs
    saisons = _lire(os.path.join(donnees, "championnats", "saisons.json")) or {}
    coef = _lire(os.path.join(coupes or ".", "clubs", "coefficients_pays.json")) or _lire(os.path.join(donnees, "clubs", "coefficients_pays.json")) or {}
    rangs = {p.get("code"): p.get("rang") for p in coef.get("pays") or []}
    if not rangs:
        return None
    pts: Dict[str, Dict[str, Any]] = {}
    ligues = []
    for lig, pays in PAYS_LIGUE.items():
        s = saisons.get(lig)
        st = _lire(os.path.join(donnees, "championnats", lig, str(s), "stats.json")) if s else None
        k = coefficient_esm(rangs.get(pays))
        if not st or not k:
            continue
        ligues.append({"ligue": lig, "saison": s, "coefficient": k, "rang_pays": rangs.get(pays)})
        clubs = st.get("equipes") or {}
        for pid, j in (st.get("joueurs") or {}).items():
            b = j.get("buts") or 0
            if not b:
                continue
            e = index.get(str(pid))
            cle = fil_joueurs.cle_entree(e) if e else "x:" + str(pid)
            x = pts.setdefault(cle, {"cle": cle, "nom": (e or {}).get("n") or j.get("nom"), "buts": 0, "points": 0.0, "ligues": []})
            x["buts"] += b
            x["points"] += b * k
            x["ligues"].append([lig, b, k])
            club = (clubs.get(str(j.get("club"))) or {}).get("nom")
            if club:
                x["club"] = club
                x["cid"] = str(j["club"])        # fiche du club DE CETTE LIGNE (identifiant des statistiques) : logo prouvé, même après un transfert
            if e and e.get("d"):
                x["d"] = e["d"]
    lignes = sorted(pts.values(), key=lambda x: (-x["points"], -x["buts"], x["nom"] or ""))[:20]
    rang, prec = 0, None
    for i, x in enumerate(lignes):
        x["points"] = round(x["points"], 1)
        if x["points"] != prec:
            rang, prec = i + 1, x["points"]
        x["rang"] = rang
    return {"id": "soulier-or-calcule", "nom": "Soulier d'or européen (calculé)", "maj": maintenant, "ligues": ligues, "lignes": lignes,
            "regle": "buts de championnat x 2 (championnats classés 1 à 5 au coefficient UEFA des pays), x 1,5 (6 à 21), x 1 au-delà ; "
                     "championnats suivis seulement"}


# ------------------------------------------------------------------------------
# Mise à jour
# ------------------------------------------------------------------------------
def _ecrire(chemin: str, obj: Any) -> bool:
    ancien = _lire(chemin)
    if isinstance(ancien, dict) and {a: b for a, b in ancien.items() if a != "maj"} == {a: b for a, b in obj.items() if a != "maj"}:
        return False
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    return True


def relier_classements(editions: List[Dict[str, Any]], cache_qids: Dict[str, Optional[str]], cles: Dict[str, str]) -> int:
    """Lignes de classement (et lauréats ajoutés d'après une autre langue) -> élément Wikidata de l'article cité DANS LA LANGUE DE LA SOURCE
    (`cache_qids` {« langue:titre »: QID | None}) -> fiche (`cles`)."""
    n = 0
    for ed in editions:
        lang = (ed.get("classement_source") or {}).get("langue") or "fr"
        for l in (ed.get("classement") or []) + [x for x in ed.get("laureats", []) if x.get("source_rang")]:
            q = cache_qids.get((l.get("source_rang") or lang) + ":" + l.get("titre", "")) if l.get("titre") else None
            if q:
                l["qid"] = q
                if q in cles:
                    l["cle"] = cles[q]
                    n += 1
    return n


def qids_manquants(editions: List[Dict[str, Any]], cache_qids: Dict[str, Optional[str]], fin: float, qids_lang=None) -> int:
    """Complète `cache_qids` pour les titres cités par les classements (lots de 50, arrêt au premier lot illisible ou au budget)."""
    import time as _t
    import encyclo_ligues
    qids_lang = qids_lang or encyclo_ligues.qids_articles
    besoin: Dict[str, set] = {}
    for ed in editions:
        lang = (ed.get("classement_source") or {}).get("langue") or "fr"
        for l in (ed.get("classement") or []) + [x for x in ed.get("laureats", []) if x.get("source_rang")]:
            lg = l.get("source_rang") or lang
            if l.get("titre") and (lg + ":" + l["titre"]) not in cache_qids:
                besoin.setdefault(lg, set()).add(l["titre"])
    n = 0
    for lg, titres in besoin.items():
        t = sorted(titres)
        for k in range(0, len(t), 50):
            if _t.time() >= fin:
                return n
            rep = qids_lang(lg, t[k:k + 50])
            if rep is None:
                return n
            for x in t[k:k + 50]:
                cache_qids[lg + ":" + x] = rep.get(x)
                n += 1
    return n


def construire(donnees: str, coupes: Optional[str] = None, forcer: bool = False, maintenant: Optional[datetime] = None,
               lire=None, qids_de=None, lire_page=None, qids_lang=None, budget_s: float = 360) -> Dict[str, int]:
    import encyclo_ligues
    import fil_joueurs
    import niveaux_coupes
    lire = lire or niveaux_coupes.lire_wikitexte
    qids_de = qids_de or (lambda titres: encyclo_ligues.qids_articles("fr", titres))
    maintenant = maintenant or datetime.now(timezone.utc)
    horo = maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")
    base = os.path.join(donnees, DOSSIER)
    cles = qid_vers_cle(donnees)
    pages: Dict[str, Optional[str]] = {}
    import time as _t
    import classements_distinctions as CD
    fin = _t.time() + budget_s
    jour = maintenant.strftime("%Y-%m-%d")
    f_pages, f_qids = os.path.join(base, "cache", "pages.json"), os.path.join(base, "cache", "qids.json")
    cache_pages = _lire(f_pages) or {}
    cache_qids = _lire(f_qids) or {}
    textes: Dict[str, Optional[str]] = {}
    lire_page = lire_page or CD.lire_page
    n = {"relues": 0, "ecrites": 0, "lauréats": 0, "relies": 0, "classements": 0, "completes": 0, "pages": 0}

    def classer(cle: str, eds: List[Dict[str, Any]]) -> None:
        """Classements complets (toutes langues) + éléments Wikidata de leurs lignes ; jamais bloquant."""
        try:
            st = CD.completer(cle, eds, cache_pages, jour, fin, lire=lire_page, textes=textes)
            qids_manquants(eds, cache_qids, fin, qids_lang)
            n["relies"] += relier_classements(eds, cache_qids, cles)
            for k in ("classements", "completes", "pages"):
                n[k] += st.get(k, 0)
        except Exception as e:   # pragma: no cover
            print(f"[WARN] classements {cle} : {e}")

    for cle, cfg in DISTINCTIONS.items():
        chemin = os.path.join(base, cle + ".json")
        prec = _lire(chemin) or {}
        if cfg.get("classements_seuls"):
            try:
                cands = CD.candidats(cle, [], cache_pages, jour, fin, lire=lire_page, textes=textes, stats=n)
                eds = CD.editions_depuis(cands)
            except Exception as e:   # pragma: no cover
                print(f"[WARN] distinction {cle} : {e}")
                eds = []
            if not eds or (prec.get("editions") and len(eds) < 0.8 * len(prec["editions"])):
                if not prec.get("editions"):
                    print(f"[WARN] distinction {cle} : aucune édition lue")
                continue
            qids_manquants(eds, cache_qids, fin, qids_lang)
            for ed in eds:
                for l in ed["laureats"]:
                    l["source_rang"] = ed["classement_source"]["langue"]
            n["relies"] += relier_classements(eds, cache_qids, cles)
            for ed in eds:
                for l in ed["laureats"]:
                    l.pop("source_rang", None)
            src0 = eds[0]["classement_source"]
            doc = {"id": cle, "nom": cfg["nom"], "groupe": cfg["groupe"], "regle": REGLE, "source": "Wikipédia (anglais)", "page": cfg["titre"],
                   "url": "https://en.wikipedia.org/wiki/" + cfg["titre"].replace(" ", "_"), "licence": "CC BY-SA 4.0", "maj": horo, "editions": eds}
            if cfg.get("info"):
                doc["info"] = cfg["info"]
            if _ecrire(chemin, doc):
                n["ecrites"] += 1
            n["relues"] += 1
            continue
        try:
            age = (maintenant - datetime.fromisoformat(str(prec.get("maj", "")).replace("Z", "+00:00"))).days if prec.get("maj") else 999
        except ValueError:
            age = 999
        if not forcer and age < RELIRE_JOURS and prec.get("editions") and prec.get("regle") == REGLE:
            eds = prec["editions"]
            n["relies"] += relier(eds, {l["titre"]: l["qid"] for e in eds for l in e.get("laureats", []) if l.get("qid") and not l.get("source_rang")}, cles)
            classer(cle, eds)
            if _ecrire(chemin, prec):
                n["ecrites"] += 1
            continue
        if cfg["titre"] not in pages:
            pages[cfg["titre"]] = lire(cfg["titre"])
        texte = pages[cfg["titre"]]
        if not texte:
            continue
        eds = analyser(cle, texte)
        nb = sum(len(e.get("laureats", [])) for e in eds)
        if not eds or (prec.get("editions") and len(eds) < 0.8 * len(prec["editions"])):
            print(f"[WARN] distinction {cle} : {len(eds)} édition(s) lues, fichier précédent gardé")
            continue
        titres = sorted({l["titre"] for e in eds for l in e.get("laureats", [])})
        qids = qids_de(titres)
        if qids is None:
            print(f"[WARN] distinction {cle} : éléments Wikidata illisibles, fichier précédent gardé")
            continue
        n["relies"] += relier(eds, qids, cles)
        # classements déjà lus (fichier précédent) gardés pour les éditions passées, puis complétés
        anciens = {(e.get("saison") or e["annee"]): e for e in prec.get("editions") or []}
        for e in eds:
            a = anciens.get(e.get("saison") or e["annee"])
            if a and a.get("classement") and not e.get("classement"):
                e["classement"], e["classement_source"] = a["classement"], a["classement_source"]
        classer(cle, eds)
        n["relues"] += 1
        n["lauréats"] += nb
        doc = {"id": cle, "nom": cfg["nom"], "groupe": cfg["groupe"], "regle": REGLE, "source": "Wikipédia", "page": cfg["titre"],
               "url": "https://fr.wikipedia.org/wiki/" + cfg["titre"].replace(" ", "_"), "licence": "CC BY-SA 4.0", "maj": horo, "editions": eds}
        for k in ("info", "unite"):
            if cfg.get(k):
                doc[k] = cfg[k]
        if _ecrire(chemin, doc):
            n["ecrites"] += 1
    # Index + correspondances par élément Wikidata (palmarès de la fiche joueur)
    liste, par_qid = [], {}
    for cle, cfg in DISTINCTIONS.items():
        d = _lire(os.path.join(base, cle + ".json"))
        if not d or not d.get("editions"):
            continue
        der = next((e for e in d["editions"] if e.get("laureats")), None)
        liste.append({"id": cle, "nom": d["nom"], "groupe": d.get("groupe"), "editions": len(d["editions"]),
                      "derniere": {"annee": der["annee"], "nom": der["laureats"][0]["nom"], "d": der["laureats"][0].get("d")} if der else None})
        for e in d["editions"]:
            vus = set()
            for l in e.get("laureats", []) + (e.get("classement") or []):
                if l.get("qid") and l["qid"] not in vus:
                    vus.add(l["qid"])
                    par_qid.setdefault(l["qid"], []).append([cle, e.get("saison") or e["annee"], l["rang"]])
    _ecrire(f_pages, cache_pages)
    _ecrire(f_qids, cache_qids)
    index = fil_joueurs.charger_index(donnees)
    sc = soulier_calcule(donnees, coupes, index, horo)
    if sc and sc["lignes"]:
        _ecrire(os.path.join(base, "soulier.json"), sc)
    if liste:
        _ecrire(os.path.join(base, "index.json"), {"maj": horo, "distinctions": liste, "par_qid": par_qid,
                                                  "par_cle": {c: par_qid[q] for q, c in cles.items() if q in par_qid},
                                                  "soulier": bool(sc and sc["lignes"])})
    print(f"[DISTINCTIONS] {len(liste)} distinction(s), {n['relues']} relue(s), {n['lauréats']} lauréat(s) lus, {n['relies']} relié(s) à une fiche ; "
          f"{n['classements']} classement(s) complet(s), {n['completes']} place(s) d'honneur ajoutée(s), {n['pages']} page(s) lue(s) ; "
          f"Soulier d'or calculé : {len((sc or {}).get('lignes') or [])} ligne(s)")
    return n


# ------------------------------------------------------------------------------
# Tests (wikitexte réel allégé : tools/fixtures/distinctions/)
# ------------------------------------------------------------------------------
def _tests() -> None:
    fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "distinctions")
    lire = lambda nom: open(os.path.join(fx, nom), encoding="utf-8").read()

    # grille : rowspan / colspan
    g = grille("\n! A\n! B\n|-\n|rowspan=\"2\"|x||y\n|-\n|z\n|-\n|colspan=2|w\n")
    assert g == [["A", "B"], ["x", "y"], ["x", "z"], ["w", "w"]], g

    b = analyser("ballon-or", lire("ballon_or.wiki"))
    e56 = next(e for e in b if e["annee"] == 1956)
    assert [(l["rang"], l["nom"]) for l in e56["laureats"]] == [(1, "Stanley Matthews"), (2, "Alfredo Di Stéfano"), (3, "Raymond Kopa")], e56
    e57 = next(e for e in b if e["annee"] == 1957)
    assert [l["nom"] for l in e57["laureats"] if l["rang"] == 3] == ["Duncan Edwards", "Raymond Kopa"], e57   # 3e ex æquo (rowspan)
    assert next(e for e in b if e["annee"] == 2020).get("non_attribue")
    e25 = next(e for e in b if e["annee"] == 2025)
    assert e25["laureats"][0]["nom"] == "Ousmane Dembélé" and e25["laureats"][0]["d"] == "fr" and e25["laureats"][0]["club"] == "Paris Saint-Germain", e25
    assert e25["laureats"][2]["titre"] == "Vitinha (football, 13-02-2000)" and e25["laureats"][2]["nom"] == "Vitinha"
    e59 = next(e for e in b if e["annee"] == 1959)
    assert e59["laureats"][0]["nom"] == "Alfredo Di Stéfano", e59            # « (2) » retiré

    k = analyser("kopa", lire("kopa.wiki"))
    assert k[-1]["annee"] == 2018 and k[-1]["laureats"][0]["titre"] == "Kylian Mbappé" and k[-1]["laureats"][0]["club"] == "Paris Saint-Germain", k[-1]
    assert next(e for e in k if e["annee"] == 2021)["laureats"][0]["nom"] == "Pedri"

    gm = analyser("gerd-muller", lire("gerd_muller.wiki"))
    e24 = next(e for e in gm if e["annee"] == 2024)
    assert [(l["nom"], l.get("club"), l.get("valeur")) for l in e24["laureats"]] == [("Harry Kane", "Bayern Munich", 52), ("Kylian Mbappé", "Paris Saint Germain", 52)], e24

    gb = analyser("golden-boy", lire("golden_boy.wiki"))
    e03 = next(e for e in gb if e["annee"] == 2003)
    assert [(l["rang"], l["nom"], l.get("club")) for l in e03["laureats"]][:2] == [(1, "Rafael van der Vaart", "Ajax"), (2, "Wayne Rooney", "Everton")], e03

    fifa = analyser("the-best", lire("fifa.wiki"))
    e91 = next(e for e in fifa if e["annee"] == 1991)
    assert [(l["rang"], l["nom"], l.get("club")) for l in e91["laureats"]] == [(1, "Lothar Matthäus", "Inter Milan"), (2, "Jean-Pierre Papin", "Olympique de Marseille"), (3, "Gary Lineker", "Tottenham Hotspur")], e91

    u = analyser("unfp-joueur", lire("unfp.wiki"))
    e26 = next(e for e in u if e["annee"] == 2026)
    assert e26["laureats"][0]["nom"] == "Ousmane Dembélé" and e26["laureats"][0]["club"] == "Paris Saint-Germain", e26
    ug = analyser("unfp-gardien", lire("unfp.wiki"))
    assert next(e for e in ug if e["annee"] == 2026)["laureats"][0]["nom"] == "Robin Risser"
    assert not any(e["annee"] == 1987 and e.get("laureats") for e in ug)     # cellule vide (rowspan) : rien d'inventé

    so = analyser("soulier-or", lire("soulier.wiki"))
    e68 = next(e for e in so if e.get("saison") == "1967-68")
    assert e68["annee"] == 1968 and e68["laureats"][0]["nom"] == "Eusébio" and e68["laureats"][0]["valeur"] == 42, e68

    caf = analyser("caf", lire("caf.wiki"))
    assert next(e for e in caf if e["annee"] == 1992)["laureats"][0]["nom"] == "Abedi Pelé"

    # rapprochement : seulement par élément Wikidata
    eds = [{"annee": 2025, "laureats": [{"rang": 1, "nom": "Ousmane Dembélé", "titre": "Ousmane Dembélé"}, {"rang": 2, "nom": "X", "titre": "X"}]}]
    assert relier(eds, {"Ousmane Dembélé": "Q1"}, {"Q1": "c:52747:1"}) == 1 and eds[0]["laureats"][0]["cle"] == "c:52747:1" and "qid" not in eds[0]["laureats"][1]
    assert coefficient_esm(5) == 2.0 and coefficient_esm(6) == 1.5 and coefficient_esm(21) == 1.5 and coefficient_esm(22) == 1.0
    # Soulier d'or calculé : `cid` = club des statistiques (l'index du joueur peut déjà en donner un autre après un transfert)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _ecrire(os.path.join(d, "championnats", "saisons.json"), {"sa": "2026-27"})
        _ecrire(os.path.join(d, "clubs", "coefficients_pays.json"), {"pays": [{"code": PAYS_LIGUE["sa"], "rang": 2}]})
        _ecrire(os.path.join(d, "championnats", "sa", "2026-27", "stats.json"), {"equipes": {"espn-104": {"nom": "AS Roma"}}, "joueurs": {"espn-1": {"nom": "Donyell Malen", "club": "espn-104", "buts": 14}}})
        l = soulier_calcule(d, d, {"espn-1": {"n": "Donyell Malen", "c": "50124", "p": "9", "cn": "Dortmund"}}, "x")["lignes"][0]
        assert (l["club"], l["cid"], l["points"], l["cle"]) == ("AS Roma", "espn-104", 28.0, "c:50124:9"), l
    print("[OK] distinctions : tests passés")


def main() -> int:
    ap = argparse.ArgumentParser(description="Distinctions individuelles (Wikipédia FR) + Soulier d'or calculé")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--donnees")
    ap.add_argument("--coupes")
    ap.add_argument("--forcer", action="store_true")
    a = ap.parse_args()
    if a.test:
        _tests()
        return 0
    if not a.donnees:
        ap.error("--donnees obligatoire")
    construire(a.donnees, coupes=a.coupes, forcer=a.forcer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
