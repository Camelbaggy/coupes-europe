#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Palmarès (vainqueur, finaliste, score de la finale) de coupes sans historique chez ESPN / UEFA, lu dans le tableau « Palmarès par édition »
des pages Wikipédia FR (CC BY-SA 4.0), demande du propriétaire du 12/12/2026 :
- Coupe de France (`cdf`) : Wikipédia est la seule source (la FFF refuse les robots) ; saison = édition AAAA -> saison (AAAA-1)-(AA) ;
- Coupe du monde des clubs (`cdmc`) et Coupe intercontinentale de la FIFA (`ci`) : chaque édition est CONTRÔLÉE par l'historique FIFA
  (`internationales/historique/<comp>.json`, histoire_internationale.py) : le vainqueur (et le finaliste) de Wikipédia doit concorder avec celui
  de la FIFA (noms, `niveaux_coupes.concordent`), sinon il est écarté ; la saison vient de la DATE de la finale FIFA (août ou plus tard = saison
  qui commence cette année-là ; avant = saison qui s'achève : 2000-01-14 -> 1999-00, 2025-07-13 -> 2024-25).
Chaque club est relié à son élément Wikidata par le lien d'article (`pageprops.wikibase_item`, redirections suivies) : c'est la seule clé de
rapprochement avec les fiches (jamais le nom). Sortie : `coupes/palmares/<cle>.json` {comp, nom, source, page, url, licence, maj, editions[{annee,
saison, vainqueur{nom, titre, qid?}, finaliste?, score?}]} ; relu tous les 7 jours ; une lecture en échec ne remplace rien.

    python finales_wiki.py --test
    python finales_wiki.py --donnees DIR
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Tuple, Any, Dict, List, Optional

import encyclo_ligues
from netutil import FLAG_CODES
import niveaux_coupes

PAGES = {
    "cdf": {"titre": "Coupe de France de football", "nom": "Coupe de France", "controle": None},
    "cdmc": {"titre": "Coupe du monde des clubs de la FIFA", "nom": "Coupe du monde des clubs", "controle": "cdmc"},
    "ci": {"titre": "Coupe intercontinentale de la FIFA", "nom": "Coupe intercontinentale", "controle": "ci"},
    # Trophée des champions (et Challenge des champions 1955-1973) : un tableau par sous-section ; édition AAAA = saison AAAA-(AA+1) (même jouée en janvier)
    "tdc": {"titre": "Trophée des champions (football)", "nom": "Trophée des champions", "controle": None, "sous_sections": True, "saison": "debut"},
    # CONCACAF (12/12/2026) : Coupe des champions (clubs, depuis 1962, un tableau avec intertitres d'époque ; édition AAAA = saison (AAAA-1)-AA) ;
    # Gold Cup (sélections : Championnat de la CONCACAF 1963-1989 puis Gold Cup, deux tableaux) et Ligue des nations (sélections, « 2024-2025 » = 2025) :
    # équipes = modèle {{XXX football}} -> code FIFA (`selections` : aucun article, pas d'élément Wikidata), saison = année du tournoi.
    "ccc": {"titre": "Coupe des champions de la CONCACAF", "nom": "Coupe des champions de la CONCACAF", "controle": None},
    "gold": {"titre": "Gold Cup (CONCACAF)", "nom": "Gold Cup", "controle": None, "section": "Par édition", "selections": True,
             "tous_tableaux": True, "saison": "annee"},
    "cnl": {"titre": "Ligue des nations de la CONCACAF", "nom": "Ligue des nations de la CONCACAF", "controle": None, "section": "Palmarès",
            "selections": True, "saison": "annee"},
    # CAF et CONMEBOL (12/12/2026) : clubs sans gras dans les tableaux de la CAF (`gras: False` : vainqueur = premier club après l'année) ;
    # sélections : CAN = drapeau {{XXX-d}} + lien « Équipe de … » (nom = libellé du lien, code d'ÉPOQUE tel quel : UAR), Copa América = {{XXX football}} ;
    # score en italique = match décisif d'une poule finale (« tournoi toutes rondes ») : pas de finale, `poule_finale` ; `epoques` = nom d'époque par
    # année de fin (la légende du tableau de la Copa América nomme deux époques à la fois).
    "cafcl": {"titre": "Ligue des champions de la CAF", "nom": "Ligue des champions de la CAF", "controle": None, "section": "Palmarès par édition",
              "gras": False, "saison": "annee"},
    "cafcc": {"titre": "Coupe de la confédération", "nom": "Coupe de la Confédération de la CAF", "controle": None, "section": "Par édition",
              "gras": False, "saison": "annee"},
    "can": {"titre": "Coupe d'Afrique des nations de football", "nom": "Coupe d'Afrique des nations", "controle": None, "section": "Résultats",
            "selections": True, "saison": "annee", "gras_obligatoire": True},
    "lib": {"titre": "Copa Libertadores", "nom": "Copa Libertadores", "controle": None, "section": "Palmarès", "saison": "annee"},
    "sud": {"titre": "Copa Sudamericana", "nom": "Copa Sudamericana", "controle": None, "section": "Palmarès", "saison": "annee"},
    "copa": {"titre": "Copa América", "nom": "Copa América", "controle": None, "section": "Palmarès", "selections": True, "saison": "annee", "gras_obligatoire": True,
             "epoques": [(1967, "Championnat sud-américain de football"), (9999, "Copa América")]},
    # AFC (12/12/2026) : Ligue des champions Élite (clubs, intertitres d'époque comme la Coupe des champions de la CONCACAF ; « 2023-2024 » = 2024),
    # Coupe d'Asie des nations (sélections {{XXX football}}, colonne « Année » comme la Gold Cup ; « TTR » = poule finale : vainqueur et 2e).
    "acle": {"titre": "Ligue des champions Élite de l'AFC", "nom": "Ligue des champions Élite de l'AFC", "controle": None,
             "section": "Palmarès par édition", "saison": "annee"},
    # OFC (12/12/2026) : clubs sans gras (vainqueur = premier club après l'année, gras dans le score seulement) ; Coupe d'Océanie : sélections
    # en drapeau {{XXX-d}} + lien « Équipe de … », vainqueur en gras, petite finale à droite (ignorée).
    "ofccl": {"titre": "Ligue des champions de l'OFC", "nom": "Ligue des champions de l'OFC", "controle": None, "section": "Palmarès par édition",
              "gras": False, "saison": "annee"},
    "ofcn": {"titre": "Coupe d'Océanie de football", "nom": "Coupe d'Océanie des nations", "controle": None, "section": "Résultats",
             "selections": True, "saison": "annee", "gras_obligatoire": True},
    "acup": {"titre": "Coupe d'Asie des nations de football", "nom": "Coupe d'Asie des nations", "controle": None, "section": "Bilan par édition",
             "selections": True, "saison": "annee", "gras_obligatoire": True},
    # Coupes nationales Big 4 (13/12/2026)
    "fac": {"titre": "Liste des finales de la Coupe d'Angleterre de football", "nom": "FA Cup", "controle": None, "section": "Résultats",
            "gras": False},
    "dfb": {"titre": "Coupe d'Allemagne de football", "nom": "DFB-Pokal", "controle": None, "section": "Palmarès", "gras": True},
    "cit": {"titre": "Coupe d'Italie de football", "nom": "Coppa Italia", "controle": None, "section": "Palmarès par édition", "gras": True},
    "cdr": {"titre": "Coupe d'Espagne de football", "nom": "Copa del Rey", "controle": None, "section": "Palmarès", "sous_sections": True,
            "tous_tableaux": True, "gras": False},
}
SECTION = "Palmarès par édition"
RELIRE_JOURS = 7
LICENCE = "CC BY-SA 4.0"


def section(texte: str, titre: str = SECTION, sous_sections: bool = False) -> Optional[str]:
    """Texte de la section (sans ses sous-sections ; avec `sous_sections`, jusqu'au prochain titre de niveau supérieur ou égal à celui du PARENT)."""
    m = re.search(r"^(=+)\s*" + re.escape(titre) + r"\s*\1\s*$", texte, re.M)
    if not m:
        return None
    n = len(m.group(1)) - (1 if sous_sections else 0)
    fin = re.search(r"^={1,%d}[^=]" % n, texte[m.end():], re.M) if sous_sections else re.search(r"^==", texte[m.end():], re.M)
    return texte[m.end(): m.end() + fin.start()] if fin else texte[m.end():]


def _tableaux(t: str) -> List[str]:
    out, i = [], t.find("{|")
    while i >= 0:
        j = t.find("\n|}", i)
        out.append(t[i: j] if j > 0 else t[i:])
        if j < 0:
            break
        i = t.find("{|", j)
    return out


def _decouper(ligne: str, sep: str) -> List[str]:
    """Découpe au niveau supérieur (hors [[ ]] et {{ }})."""
    out, cur, n, i = [], "", 0, 0
    while i < len(ligne):
        d = ligne[i:i + 2]
        if d in ("[[", "{{"):
            n += 1; cur += d; i += 2; continue
        if d in ("]]", "}}"):
            n = max(0, n - 1); cur += d; i += 2; continue
        if n == 0 and ligne.startswith(sep, i):
            out.append(cur); cur = ""; i += len(sep); continue
        cur += ligne[i]; i += 1
    out.append(cur)
    return out


def _cellule(c: str) -> str:
    """Retire les attributs d'une cellule (`align="center" |contenu`)."""
    p = _decouper(c, "|")
    return p[-1].strip() if len(p) > 1 and "=" in p[0] and "[[" not in p[0] else c.strip()


def cellules(ligne_tableau: str) -> List[str]:
    out = []
    for ligne in ligne_tableau.split("\n"):
        if not ligne.startswith("|") or ligne.startswith(("|-", "|+", "|}")):
            continue
        out.extend(_cellule(x).lstrip("|").strip() for x in _decouper(ligne[1:], "||"))   # « ||1 - 1 », « |||2-0 » : barres en trop
    return out


LIEN = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
SCORE = re.compile(r"^\s*(?:'''|<small>)?\s*(\d+)\s*[-–]\s*(\d+)")


def club(c: str) -> Optional[Dict[str, str]]:
    for m in LIEN.finditer(c):
        t = m.group(1).strip()
        if t.lower().startswith(("fichier:", "file:", "image:")) or re.fullmatch(r"\d{4}", (m.group(2) or "").strip()):
            continue
        return {"nom": re.sub(r"\s+", " ", (m.group(2) or t)).strip(), "titre": t}
    return None


def score(c: str) -> Optional[str]:
    c = re.sub(r"'''(\d+)'''", r"\1", c)   # vainqueur en gras DANS le score (« 1-1 » en gras partiel, Ligue des champions de l'OFC)
    if c.lstrip().startswith("[["):   # « [[Finale … 1998|0-0, puis 4-2]] »
        c = LIEN.sub(lambda m: m.group(2) or m.group(1), c)
    if not SCORE.match(c):
        return None
    s = re.sub(r"<br\s*/?>", " ", c)
    s = re.sub(r"<small>\s*\((\d+)\s*-\s*(\d+)\)\s*</small>", r"(\1-\2 t.a.b.)", s)   # Trophée : « 2 - 2 <small>(6-5)</small> »
    s = re.sub(r"\{\{\s*tab[^}]*\}\}", "t.a.b.", s, flags=re.I)
    s = re.sub(r"\{\{\s*ap[^}]*\}\}", "a.p.", s, flags=re.I)
    s = re.sub(r"\{\{[^}]*\}\}|<ref[^>]*/>|<ref.*?</ref>|</?small>|'''", "", s, flags=re.S)
    s = LIEN.sub(lambda m: m.group(2) or m.group(1), s)
    return re.sub(r"\s+", " ", s).strip() or None


# Codes des modèles Wikipédia FR différents du code FIFA : Salvador {{ESA}} = SLV.
CODES_WIKI = {"ESA": "SLV", "NGR": "NGA", "BUR": "BFA", "LBA": "LBY", "IRI": "IRN"}   # + Nigeria, Burkina Faso, Libye, Iran (modèles FR ≠ codes FIFA)
try:
    from concacaf import PAYS_FR as NOMS_SELECTIONS
except ImportError:   # pragma: no cover
    NOMS_SELECTIONS = {}
NOMS_SELECTIONS = {**NOMS_SELECTIONS, "ARG": "Argentine", "BOL": "Bolivie", "BRA": "Brésil", "CHI": "Chili", "COL": "Colombie",
                   "ECU": "Équateur", "PAR": "Paraguay", "PER": "Pérou", "URU": "Uruguay", "VEN": "Venezuela", "JPN": "Japon", "QAT": "Qatar"}
try:   # AFC (Coupe d'Asie) : noms français des membres + Israël (membre de l'AFC jusqu'en 1974)
    from afc import PAYS_FR as _PAYS_AFC
    NOMS_SELECTIONS = {**_PAYS_AFC, **NOMS_SELECTIONS, "ISR": "Israël"}
except ImportError:   # pragma: no cover
    pass
SELECTION = re.compile(r"\{\{\s*([A-Z]{3})\s+football\b[^}]*\}\}")
SELECTION_D = re.compile(r"\{\{\s*([A-Z]{3})(?:\s*\([^)}]*\))?-d\b")   # drapeau {{EGY-d|30px}}, {{SUD (1956-1970)-d}} + lien « Équipe de … »
GRAS = "'" * 3


def selection(c: str) -> Optional[Dict[str, str]]:
    """Sélection d'une cellule : premier modèle {{XXX football…}} (« {{MEX football (1934-1968)}} » -> MEX)."""
    m = SELECTION.search(c or "")
    nom, code = None, None
    if m:
        code = m.group(1)
    else:
        lien = next((x for x in LIEN.finditer(c or "") if x.group(1).strip().lower().startswith("équipe ")), None)
        if not lien:
            return None
        m = SELECTION_D.search(c or "")
        art = ARTICLES_SEL.get(lien.group(1).strip())
        if art:   # territoire au drapeau de la France sur la page (Tahiti, Nouvelle-Calédonie) : code FIFA de l'équipe, jamais FRA
            m = None
            _CODES_PAGE[lien.group(1).strip()] = art
        # sans modèle de drapeau (fichier d'image : Ghana 1965) : code lu sur les AUTRES rangées de la page pour le même article, s'il est unique
        code = m.group(1) if m else _CODES_PAGE.get(lien.group(1).strip())
        if not code:
            return None
        nom = re.sub(r"\s+", " ", lien.group(2) or lien.group(1)).strip()
    code = CODES_WIKI.get(code, code)
    nom = NOMS_SELECTIONS.get(code) or nom
    return {"code": code, **({"nom": nom} if nom else {}),
            **({"drapeau": _drapeau(code)} if _drapeau(code) else {})}


def _drapeau(code: str) -> str:
    """flagcdn d'un pays actuel ; « h-<code> » d'un pays disparu (règle d'histoire_internationale : jamais le drapeau d'un successeur)."""
    try:
        import histoire_internationale
        from internationales import ISO_OFC
        return histoire_internationale.drapeau(code) or ISO_OFC.get(code, "")
    except ImportError:   # pragma: no cover
        return FLAG_CODES.get(code, "")


# Équipes dont le modèle de drapeau de la page n'est pas celui de l'équipe (drapeau français pour Tahiti et la Nouvelle-Calédonie, Coupe d'Océanie)
ARTICLES_SEL = {"Équipe de Tahiti de football": "TAH", "Équipe de Nouvelle-Calédonie de football": "NCL"}
_CODES_PAGE: Dict[str, str] = {}   # article « Équipe de … » -> code du modèle de drapeau, lu sur la page en cours d'analyse


def codes_page(texte: str) -> Dict[str, str]:
    vus: Dict[str, set] = {}
    for m in re.finditer(r"\{\{\s*([A-Z]{3})(?:\s*\([^)}]*\))?-d[^}]*\}\}\s*(?:<br\s*/?>)?\s*\[\[(Équipe[^\]|#]+)", texte):
        vus.setdefault(m.group(2).strip(), set()).add(m.group(1))
    return {t: next(iter(c)) for t, c in vus.items() if len(c) == 1}


def score_sel(c: str) -> Optional[str]:
    """Score d'une cellule de sélections (« 3 - 2 {{ap (sport)}} » avec le gras, tirs au but « <small>(5 − 4)</small> »)."""
    c = (c or "").replace(GRAS, "").replace("−", "-").replace("–", "-")
    if SELECTION.search(c) or SELECTION_D.search(c) or re.match(r"\s*''\s*\d", c):   # italique = poule finale, pas un score de finale
        return None
    c = LIEN.sub(lambda m: m.group(2) or m.group(1), c)
    return score(c)


EPOQUE = re.compile(r"Palmar[eè]s d[eu]s?\s+(?:la\s+|l')?(.+?)\s*\(", re.I)


def analyser(texte: str, sous_sections: bool = False, titre: str = SECTION, selections: bool = False,
             tous_tableaux: bool = False, gras: bool = True, gras_obligatoire: bool = False) -> List[Dict[str, Any]]:
    """Éditions du tableau « Palmarès par édition » (tous les tableaux des sous-sections avec `sous_sections`, ou de la section avec
    `tous_tableaux`) : [{annee, edition?, epoque?, vainqueur{nom, titre} | {code}, finaliste?, score?}] (rangées sans vainqueur ignorées).
    `epoque` = nom de la compétition à l'époque, lu dans la légende du tableau (« Palmarès du Championnat de la CONCACAF (1963-1989) ») ou
    dans un intertitre en gras d'une rangée sans année (« Coupe des clubs champions de la CONCACAF »). Sélections : équipes = modèle
    {{XXX football}}, score dans la cellule qui suit le vainqueur ; sans score (poule finale), la cellule suivante est le deuxième."""
    tabs = _tableaux(section(texte, titre, sous_sections=sous_sections) or "")
    tabs = tabs if (sous_sections or tous_tableaux) else tabs[:1]
    equipe = selection if selections else club
    sc_de = score_sel if selections else score
    rangees: List[Any] = []
    for tab in tabs:
        m = re.search(r"^\|\+(.*)$", tab, re.M)
        ep = EPOQUE.search(m.group(1)) if m else None
        rangees.append(("epoque", ep.group(1).strip() if ep else None))
        rangees += [("r", x) for x in re.split(r"\n\|-[^\n]*", tab)]
    out, vues, epoque = [], set(), None
    for genre, rangee in rangees:
        if genre == "epoque":
            epoque = rangee
            continue
        cs = cellules(rangee)
        if not cs or "annul" in rangee.lower():
            continue
        if len(cs) == 1 and "colspan" in rangee and cs[0].startswith(GRAS) and cs[0].endswith(GRAS) and "[[" not in cs[0]:
            epoque = cs[0].strip("'").strip()   # intertitre d'époque dans le tableau
            continue
        annee, iy, libelle = None, None, None
        for i, c in enumerate(cs):
            lien_ed = LIEN.search(c)
            m = re.search(r"\|\s*(\d{4})(?:\s*-\s*(\d{4}|\d{2}))?\s*\]\]", c)
            if m:
                fin = m.group(2)
                if fin and len(fin) == 2:   # « 1964-65 »
                    fin = str(int(m.group(1)) // 100 * 100 + int(fin) + (100 if int(fin) < int(m.group(1)) % 100 else 0))
                annee, iy = int(fin or m.group(1)), i
                libelle = f"{m.group(1)}-{fin}" if fin else None
                break
            m = re.fullmatch(r"\s*(\d{4})\s*", c)
            if m:
                annee, iy = int(m.group(1)), i
                break
        cle_ed = (annee, lien_ed.group(1).strip() if lien_ed and iy is not None and LIEN.search(cs[iy]) else "")
        if annee is None or cle_ed in vues or (annee, "") in vues:   # deux éditions la même année (Copa América 1959) : articles distincts
            continue
        if selections:
            iw = next((i for i in range(iy + 1, len(cs)) if GRAS in cs[i] and selection(cs[i])), None)   # vainqueur en gras (le pays hôte peut précéder)
            if iw is None and not gras_obligatoire:   # CAN / Copa América : sans vainqueur en gras = édition pas encore jouée
                iw = next((i for i in range(iy + 1, len(cs)) if selection(cs[i])), None)
        else:
            iw = next((i for i in range(iy + 1, len(cs)) if (GRAS in cs[i] or not gras) and club(cs[i])), None)
        if iw is None:
            continue
        e: Dict[str, Any] = {"annee": annee, "vainqueur": equipe(cs[iw])}
        if libelle:
            e["edition"] = libelle
        if epoque:
            e["epoque"] = epoque
        fin_sc = min(iw + 2, len(cs)) if selections else len(cs)
        isc = next((i for i in range(iw + 1, fin_sc) if sc_de(cs[i])), None)
        if isc is not None:
            e["score"] = sc_de(cs[isc])
            if isc + 1 < len(cs) and equipe(cs[isc + 1]) and not sc_de(cs[isc + 1]):
                e["finaliste"] = equipe(cs[isc + 1])
        elif selections and iw + 1 < len(cs) and selection(cs[iw + 1]):
            e["finaliste"] = selection(cs[iw + 1])
            e["poule_finale"] = True   # Championnat de la CONCACAF : deuxième de la poule finale, sans finale
        elif selections and iw + 2 < len(cs) and re.match(r"\s*''\s*\d", cs[iw + 1].replace(GRAS, "")) and selection(cs[iw + 2]):
            e["finaliste"] = selection(cs[iw + 2])
            e["poule_finale"] = True   # score en italique (match décisif d'une poule finale) : deuxième de la poule, sans finale
        elif selections and iw + 2 < len(cs) and re.search(r"\bTTR\b|toutes rondes", cs[iw + 1]) and selection(cs[iw + 2]):
            e["finaliste"] = selection(cs[iw + 2])
            e["poule_finale"] = True   # Coupe d'Asie 1956-1968 : « TTR » (tournoi toutes rondes) à la place du score : deuxième de la poule
        vues.add(cle_ed)
        out.append(e)
    return out


def saison_de_date(iso: str) -> Optional[str]:
    if not re.match(r"\d{4}-\d{2}", iso or ""):
        return None
    a, m = int(iso[:4]), int(iso[5:7])
    d = a if m >= 8 else a - 1   # finale de juillet (CdM des clubs 2025) = effectif de la saison qui s'achève
    return f"{d}-{(d + 1) % 100:02d}"


def controler(editions: List[Dict[str, Any]], hist: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Garde le vainqueur / finaliste Wikipédia seulement s'ils concordent avec l'historique FIFA de la même année ; saison = date de la finale."""
    par = {}
    for e in (hist or {}).get("editions") or []:
        try:
            par[int(e.get("edition"))] = e
        except (TypeError, ValueError):
            pass
    out = []
    for e in editions:
        h = par.get(e["annee"])
        if not h or not h.get("vainqueur") or h.get("vainqueur") == "?":
            continue
        eq = h.get("equipes") or {}
        fin = [m for m in h.get("matchs") or [] if len(m) > 4 and m[1] == "f" and {m[4], m[5]} == {h.get("vainqueur"), h.get("finaliste")}]
        saison = saison_de_date(fin[-1][0]) if fin else None
        if not saison:
            continue
        nom_v = (eq.get(h["vainqueur"]) or [None])[0]
        if not nom_v or not niveaux_coupes.concordent([e["vainqueur"]["nom"], e["vainqueur"]["titre"]], [nom_v]):
            print(f"[WARN] palmarès {e['annee']} : vainqueur Wikipédia « {e['vainqueur']['nom']} » ≠ FIFA « {nom_v} » : écarté")
            continue
        x = {**e, "saison": saison, "fifa": {"vainqueur": h["vainqueur"]}}
        nom_f = (eq.get(h.get("finaliste")) or [None])[0]
        if e.get("finaliste") and not (nom_f and niveaux_coupes.concordent([e["finaliste"]["nom"], e["finaliste"]["titre"]], [nom_f])):
            print(f"[WARN] palmarès {e['annee']} : finaliste Wikipédia « {e['finaliste']['nom']} » ≠ FIFA « {nom_f} » : finaliste écarté")
            x.pop("finaliste")
        if x.get("finaliste"):
            x["fifa"]["finaliste"] = h.get("finaliste")
        out.append(x)
    return out


def _lire(chemin: str) -> Optional[Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def analyser_page(cle: str, texte: str) -> List[Dict[str, Any]]:
    p = PAGES[cle]
    _CODES_PAGE.clear()
    if p.get("selections"):
        _CODES_PAGE.update(codes_page(texte))
    eds = analyser(texte, p.get("sous_sections", False), p.get("section", SECTION), p.get("selections", False), p.get("tous_tableaux", False),
                   p.get("gras", True), p.get("gras_obligatoire", False))
    if p.get("epoques"):
        for e in eds:
            e["epoque"] = next(n for fin, n in p["epoques"] if e["annee"] <= fin)
    return eds


def unifier_titres(editions: List[Dict[str, Any]]) -> int:
    """Un seul titre d'article par élément Wikidata : les vainqueurs / finalistes dont l'élément est le même (redirections Wikipédia résolues
    par `encyclo_ligues.qids_articles`, ex. « Valence Club de Fútbol » et « Valencia Club de Fútbol ») prennent le titre de leur édition la
    PLUS RÉCENTE (`titre_source` garde l'ancien s'il change) et reçoivent `cle` = élément Wikidata (clé de regroupement stable pour la page).
    Un titre IDENTIQUE à celui d'un club dont l'élément est connu désigne le même article : il reçoit le même élément (jamais par ressemblance de
    nom). Renvoie le nombre de titres modifiés."""
    recent: Dict[str, Tuple[int, str]] = {}
    par_titre: Dict[str, set] = {}
    for e in editions:
        for r in ("vainqueur", "finaliste"):
            x = e.get(r) or {}
            if x.get("qid") and x.get("titre"):
                recent[x["qid"]] = max(recent.get(x["qid"], (-1, "")), (int(e.get("annee") or 0), x["titre"]))
                par_titre.setdefault(x["titre"], set()).add(x["qid"])
    n = 0
    for e in editions:
        for r in ("vainqueur", "finaliste"):
            x = e.get(r)
            if not x:
                continue
            if not x.get("qid") and x.get("titre") and len(par_titre.get(x["titre"], ())) == 1:
                x["qid"] = next(iter(par_titre[x["titre"]]))
            if x.get("qid"):
                x["cle"] = x["qid"]
                t = recent.get(x["qid"], (0, ""))[1]
                if t and x.get("titre") and t != x["titre"]:
                    x["titre_source"] = x["titre"]
                    x["titre"] = t
                    n += 1
    return n


def construire(cle: str, texte: str, hist: Optional[Dict[str, Any]], qids: Dict[str, str], maj: str) -> Dict[str, Any]:
    p = PAGES[cle]
    eds = analyser_page(cle, texte)
    if p["controle"]:
        eds = controler(eds, hist)
    elif p.get("saison") == "annee":   # sélections : saison = année du tournoi (ou « 2024-2025 » de la Ligue des nations)
        eds = [{**e, "saison": e.get("edition") or str(e["annee"])} for e in eds]
    elif p.get("saison") == "debut":
        eds = [{**e, "saison": f"{e['annee']}-{(e['annee'] + 1) % 100:02d}"} for e in eds]
    else:
        eds = [{**e, "saison": f"{e['annee'] - 1}-{e['annee'] % 100:02d}"} for e in eds]
    for e in eds:
        for r in ("vainqueur", "finaliste"):
            if e.get(r) and qids.get(e[r].get("titre") or ""):
                e[r]["qid"] = qids[e[r]["titre"]]
    unifier_titres(eds)
    return {"comp": cle, "nom": p["nom"], "source": "Wikipédia", "page": p["titre"],
            "url": "https://fr.wikipedia.org/wiki/" + p["titre"].replace(" ", "_"), "licence": LICENCE,
            **({"controle": "Historique FIFA (vainqueur et finaliste concordants, saison d'après la date de la finale)"} if p["controle"] else {}),
            "maj": maj, "editions": sorted(eds, key=lambda e: -e["annee"])}


def mettre_a_jour(donnees: str, maintenant: Optional[datetime] = None, cles: Optional[List[str]] = None) -> Dict[str, int]:
    """Relit les pages dont le fichier a plus de RELIRE_JOURS jours (ou manque) ; jamais bloquant : un échec garde le fichier précédent."""
    maintenant = maintenant or datetime.now(timezone.utc)
    n = {}
    for cle in cles or list(PAGES):
        chemin = os.path.join(donnees, "coupes", "palmares", f"{cle}.json")
        prec = _lire(chemin) or {}
        try:
            age = (maintenant - datetime.fromisoformat(str(prec.get("maj", "")).replace("Z", "+00:00"))).days if prec.get("maj") else 999
        except ValueError:
            age = 999
        if age < RELIRE_JOURS and prec.get("editions"):
            continue
        texte = niveaux_coupes.lire_wikitexte(PAGES[cle]["titre"])
        if not texte:
            continue
        hist = _lire(os.path.join(donnees, "internationales", "historique", f"{PAGES[cle]['controle']}.json")) if PAGES[cle]["controle"] else None
        eds = analyser_page(cle, texte)
        titres = sorted({e[r]["titre"] for e in eds for r in ("vainqueur", "finaliste") if e.get(r) and e[r].get("titre")})
        qids = encyclo_ligues.qids_articles("fr", titres) if titres else {}
        if qids is None:
            print(f"[WARN] palmarès {cle} : éléments Wikidata illisibles, fichier précédent gardé")
            continue
        res = construire(cle, texte, hist, qids, maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"))
        if not res["editions"] or (prec.get("editions") and len(res["editions"]) < 0.8 * len(prec["editions"])):
            print(f"[WARN] palmarès {cle} : {len(res['editions'])} édition(s) lues, fichier précédent gardé")
            continue
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
        sans = sum(1 for e in res["editions"] if not e["vainqueur"].get("qid") and not e["vainqueur"].get("code"))
        print(f"[PALMARES] {cle} : {len(res['editions'])} édition(s), {sans} vainqueur(s) sans élément Wikidata")
        n[cle] = len(res["editions"])
    return n


def relier_fiches(donnees: str, fiche_de_qid: Dict[str, str]) -> int:
    """Ajoute `fiche` (id de la fiche de club dont l'élément Wikidata est celui de l'article) à chaque vainqueur / finaliste ; fichier réécrit
    seulement s'il change (le `maj` reste celui de la lecture Wikipédia). Renvoie le nombre de fichiers réécrits."""
    n = 0
    for cle in PAGES:
        chemin = os.path.join(donnees, "coupes", "palmares", f"{cle}.json")
        d = _lire(chemin)
        if not d:
            continue
        change = False
        for e in d.get("editions") or []:
            for r in ("vainqueur", "finaliste"):
                x = e.get(r)
                if not x:
                    continue
                f = fiche_de_qid.get(x.get("qid") or "")
                if f != x.get("fiche"):
                    change = True
                    if f:
                        x["fiche"] = f
                    else:
                        x.pop("fiche", None)
        if change:
            with open(chemin, "w", encoding="utf-8") as fh:
                json.dump(d, fh, ensure_ascii=False, separators=(",", ":"))
            n += 1
    return n


def par_qid(donnees: str) -> Dict[str, List[Dict[str, Any]]]:
    """{élément Wikidata du club: [{s (saison), comp, nom, lib, classe}]} pour palmares_joueurs (finales gagnées = titre, perdues = honneur)."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for cle in PAGES:
        d = _lire(os.path.join(donnees, "coupes", "palmares", f"{cle}.json")) or {}
        for e in d.get("editions") or []:
            for r, lib, classe in (("vainqueur", "Vainqueur", "titre"), ("finaliste", "Finaliste", "honneur")):
                q = (e.get(r) or {}).get("qid")
                if q and e.get("saison"):
                    out.setdefault(q, []).append({"s": e["saison"], "comp": cle, "nom": d.get("nom") or cle, "lib": lib, "classe": classe})
    return out


def _test() -> None:
    racine = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "finales_wiki")
    cdf = analyser(open(os.path.join(racine, "cdf.wiki"), encoding="utf-8").read())
    a = {e["annee"]: e for e in cdf}
    assert a[1918]["vainqueur"]["nom"] == "Olympique" and a[1918]["finaliste"]["nom"] == "FC Lyon" and a[1918]["score"] == "3 - 0", a[1918]
    assert a[1919]["score"] == "3 - 2 a.p." and a[2026]["vainqueur"]["titre"] == "Racing Club de Lens" and a[2026]["finaliste"]["nom"] == "OGC Nice", a[2026]
    assert a[2024]["vainqueur"]["titre"] == "Paris Saint-Germain Football Club" and a[2024]["finaliste"]["titre"] == "Olympique lyonnais"
    c = construire("cdf", open(os.path.join(racine, "cdf.wiki"), encoding="utf-8").read(), None, {"Racing Club de Lens": "Q1"}, "x")
    e26 = [e for e in c["editions"] if e["annee"] == 2026][0]
    assert e26["saison"] == "2025-26" and e26["vainqueur"]["qid"] == "Q1" and "qid" not in e26["finaliste"]
    # un seul titre par élément Wikidata (redirections résolues) ; cle = élément ; titre identique sans élément = même article
    eds = [{"annee": 2000, "vainqueur": {"nom": "Valence CF", "titre": "Valence Club de Fútbol", "qid": "Q10333"}, "finaliste": {"nom": "X", "titre": "Seul"}},
           {"annee": 2010, "vainqueur": {"nom": "Valence CF", "titre": "Valencia Club de Fútbol", "qid": "Q10333"}, "finaliste": {"nom": "Y", "titre": "Seul"}},
           {"annee": 2011, "vainqueur": {"nom": "Valence", "titre": "Valencia Club de Fútbol"}, "finaliste": {"nom": "Z", "titre": "Autre", "qid": "Q9"}}]
    assert unifier_titres(eds) == 1 and eds[0]["vainqueur"]["titre"] == "Valencia Club de Fútbol" and eds[0]["vainqueur"]["titre_source"] == "Valence Club de Fútbol"
    assert eds[2]["vainqueur"]["qid"] == "Q10333" and eds[2]["vainqueur"]["cle"] == "Q10333" and "cle" not in eds[0]["finaliste"] and eds[2]["finaliste"]["cle"] == "Q9"
    w = open(os.path.join(racine, "cdmc.wiki"), encoding="utf-8").read()
    ed = {e["annee"]: e for e in analyser(w)}
    assert 2001 not in ed and ed[2000]["score"] == "0 - 0 (4-3 t.a.b.)" and ed[2025]["finaliste"]["nom"] == "Paris Saint-Germain", ed.get(2000)
    assert ed[2008]["finaliste"]["nom"] == "LDU Quito" and 2029 not in ed and len(ed) == 21, ed[2008]   # édition future sans vainqueur ignorée
    hist = {"editions": [
        {"edition": 2000, "vainqueur": "fifa-1", "finaliste": "fifa-2", "equipes": {"fifa-1": ["Corinthians", "br"], "fifa-2": ["Vasco da Gama", "br"]},
         "matchs": [["2000-01-14", "f", "Finale", "", "fifa-1", "fifa-2"]]},
        {"edition": 2025, "vainqueur": "fifa-3", "finaliste": "fifa-4", "equipes": {"fifa-3": ["Chelsea", "en"], "fifa-4": ["Paris Saint-Germain", "fr"]},
         "matchs": [["2025-07-13", "f", "Finale", "", "fifa-3", "fifa-4"]]},
        {"edition": 2005, "vainqueur": "fifa-9", "finaliste": "fifa-8", "equipes": {"fifa-9": ["Liverpool", "en"], "fifa-8": ["São Paulo", "br"]},
         "matchs": [["2005-12-18", "f", "Finale", "", "fifa-9", "fifa-8"]]}]}
    k = {e["annee"]: e for e in controler(analyser(w), hist)}
    assert k[2000]["saison"] == "1999-00" and k[2025]["saison"] == "2024-25" and k[2025]["finaliste"]["nom"] == "Paris Saint-Germain", k
    assert saison_de_date("2025-07-13") == "2024-25" and 2005 not in k                                    # vainqueur discordant avec la FIFA : écarté
    assert saison_de_date("2026-12-16") == "2026-27"
    t = open(os.path.join(racine, "ci.wiki"), encoding="utf-8").read()
    ci = {e["annee"]: e for e in analyser(t)}
    assert ci[2025]["vainqueur"]["nom"] == "Paris Saint-Germain" and ci[2025]["finaliste"]["nom"] == "CR Flamengo" and "t.a.b." in ci[2025]["score"], ci
    assert 2026 not in ci
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "coupes", "palmares"))
        with open(os.path.join(t, "coupes", "palmares", "cdf.json"), "w", encoding="utf-8") as fh:
            json.dump(c, fh)
        assert relier_fiches(t, {"Q1": "espn-175"}) == 1 and relier_fiches(t, {"Q1": "espn-175"}) == 0
        assert {"s": "2025-26", "comp": "cdf", "nom": "Coupe de France", "lib": "Vainqueur", "classe": "titre"} in par_qid(t)["Q1"]
        assert {"s": "1997-98", "comp": "cdf", "nom": "Coupe de France", "lib": "Finaliste", "classe": "honneur"} in par_qid(t)["Q1"]
        d2 = _lire(os.path.join(t, "coupes", "palmares", "cdf.json"))
        assert [e for e in d2["editions"] if e["annee"] == 2026][0]["vainqueur"]["fiche"] == "espn-175"
    td = construire("tdc", open(os.path.join(racine, "tdc.wiki"), encoding="utf-8").read(), None, {}, "x")
    t = {e["annee"]: e for e in td["editions"]}
    assert len(t) == 50 and 1996 not in t and t[1955]["vainqueur"]["nom"] == "Stade de Reims" and t[1955]["saison"] == "1955-56", len(t)
    assert t[2025]["score"] == "2 - 2 (4-1 t.a.b.)" and t[2025]["saison"] == "2025-26" and t[2026]["finaliste"]["nom"] == "Paris Saint-Germain"
    assert t[1985]["vainqueur"]["nom"] == "AS Monaco"                          # tableau 1985-1986 lu aussi
    # CONCACAF : clubs (intertitres d'époque), sélections (modèles {{XXX football}}, poule finale 1963-1989, édition « 2024-2025 »)
    lw = lambda n: open(os.path.join(racine, n), encoding="utf-8").read()
    cc = {e["annee"]: e for e in construire("ccc", lw("ccc.wiki"), None, {}, "t")["editions"]}
    assert cc[1962]["epoque"] == "Coupe des clubs champions de la CONCACAF" and cc[1962]["finaliste"]["nom"] == "CSD Comunicaciones", cc[1962]
    assert "score" not in cc[1963] and cc[2026]["saison"] == "2025-26" and cc[2026]["score"] == "1 - 1 a.p. (6 - 5 t.a.b.)", cc[2026]
    go = {e["annee"]: e for e in construire("gold", lw("gold.wiki"), None, {}, "t")["editions"]}
    assert len(go) == 28 and go[1963]["poule_finale"] and go[1963]["finaliste"]["code"] == "SLV" and go[1963]["epoque"] == "Championnat de la CONCACAF"
    assert go[1991]["score"] == "0 - 0 a.p. (4 - 3) t.a.b." and go[2025]["vainqueur"] == {"code": "MEX", "nom": "Mexique", "drapeau": "mx"} and go[2025]["saison"] == "2025", go[1991]
    nl = construire("cnl", lw("cnl.wiki"), None, {}, "t")["editions"]
    assert [(e["saison"], e["vainqueur"]["code"], e["finaliste"]["code"]) for e in nl] == [("2024-2025", "MEX", "PAN"), ("2023-2024", "USA", "MEX"),
                                                                                       ("2022-2023", "USA", "CAN"), ("2019-2020", "USA", "MEX")], nl
    # CAF / CONMEBOL (12/12/2026)
    ed = lambda k: {(e["annee"], e["vainqueur"].get("nom")): e for e in construire(k, lw(k + ".wiki"), None, {}, "t")["editions"]}
    cl = construire("cafcl", lw("cafcl.wiki"), None, {}, "t")["editions"]
    assert len(cl) == 62 and cl[-1]["edition"] == "1964-1965" and cl[-1]["vainqueur"]["nom"] == "Oryx Douala" and cl[-1]["score"] == "2-1", cl[-1]
    c98 = [e for e in cl if e["annee"] == 1998][0]
    assert c98["score"] == "0-0, puis 4-2" and c98["finaliste"]["nom"] == "Dynamos FC", c98     # score dans un lien
    cc = construire("cafcc", lw("cafcc.wiki"), None, {}, "t")["editions"]
    assert len(cc) == 23 and cc[-1]["vainqueur"]["nom"] == "Hearts of Oak" and "8-7" in cc[-1]["score"], cc[-1]
    can = {e["annee"]: e for e in construire("can", lw("can.wiki"), None, {}, "t")["editions"]}
    assert len(can) == 35 and 2027 not in can, sorted(can)                                      # édition pas encore jouée : absente
    assert can[1965]["vainqueur"] == {"code": "GHA", "nom": "Ghana", "drapeau": "gh"}, can[1965]   # drapeau en image : code lu ailleurs sur la page
    assert can[1959]["poule_finale"] and can[1959]["vainqueur"]["code"] == "UAR" and can[1959]["finaliste"]["code"] == "SUD" and "score" not in can[1959]
    assert can[1974]["vainqueur"]["drapeau"] == "h-zai" and can[2025]["vainqueur"]["code"] == "SEN" and can[2025]["finaliste"]["code"] == "MAR"
    assert sum(1 for e in can.values() if e["vainqueur"]["code"] == "NGA") == 3                    # {{NGR}} = NGA
    lib = construire("lib", lw("lib.wiki"), None, {}, "t")["editions"]
    assert len(lib) == 67 and all(e.get("finaliste") for e in lib), [e["annee"] for e in lib if not e.get("finaliste")]
    sud = {e["annee"]: e for e in construire("sud", lw("sud.wiki"), None, {}, "t")["editions"]}
    assert sud[2014]["score"] == "1 - 1 2 - 0" and "finaliste" not in sud[2016] and sud[2025]["vainqueur"]["nom"] == "Lanús", (sud[2014], sud[2016])
    co = construire("copa", lw("copa.wiki"), None, {}, "t")["editions"]
    assert len(co) == 48 and sum(e["vainqueur"]["code"] == "URU" for e in co) == 15 and sum(e["vainqueur"]["code"] == "ARG" for e in co) == 16
    assert len([e for e in co if e["annee"] == 1959]) == 2                                          # deux éditions en 1959
    c16 = [e for e in co if e["annee"] == 1916][0]
    assert c16["poule_finale"] and c16["finaliste"]["code"] == "ARG" and c16["epoque"] == "Championnat sud-américain de football", c16
    assert [e for e in co if e["annee"] == 2024][0]["epoque"] == "Copa América"
    assert ed("copa")[(2024, "Argentine")]["finaliste"]["nom"] == "Colombie"
    # AFC : Ligue des champions Élite (« 2023-2024 » = 2024, finale aller-retour), Coupe d'Asie (TTR = poule finale, {{IRI football}} = IRN)
    acl = construire("acle", lw("acle.wiki"), None, {}, "t")["editions"]
    assert len(acl) == 43 and len([e for e in acl if e["annee"] == 1986]) == 2    # « 1985-1986 » et « 1986 » : deux éditions
    ac = {e["annee"]: e for e in acl if e.get("edition") or e["annee"] not in (1986, 1991, 1995)}
    assert ac[1967]["vainqueur"]["nom"] == "Hapoël Tel-Aviv" and ac[2024]["edition"] == "2023-2024" and ac[2024]["saison"] == "2023-2024"
    assert sum(e["vainqueur"]["nom"] == "Al-Hilal FC" for e in acl) == 4 and ac[2026]["finaliste"]["nom"] == "FC Machida Zelvia"
    oc = {e["annee"]: e for e in construire("ofccl", lw("ofccl.wiki"), None, {}, "t")["editions"]}
    assert len(oc) == 23 and oc[1987]["vainqueur"]["nom"] == "Adélaïde City" and oc[2026]["vainqueur"]["nom"] == "Auckland City"
    assert oc[2026]["score"] == "2-0" and oc[2026]["finaliste"]["nom"] == "Central Coast" and oc[2015]["score"] == "1-1 (4-3 tab)"
    on = {e["annee"]: e for e in construire("ofcn", lw("ofcn.wiki"), None, {}, "t")["editions"]}
    assert len(on) == 11 and on[2024]["vainqueur"]["code"] == "NZL" and on[2024]["finaliste"]["code"] == "VAN" and on[2012]["vainqueur"]["code"] == "TAH" and on[2012]["vainqueur"]["drapeau"] == "pf"
    assert on[2008]["finaliste"]["code"] == "NCL" and on[2008]["poule_finale"]
    au = {e["annee"]: e for e in construire("acup", lw("acup.wiki"), None, {}, "t")["editions"]}
    assert len(au) == 18 and au[1956]["poule_finale"] and au[1956]["finaliste"]["code"] == "ISR" and au[1968]["vainqueur"]["code"] == "IRN"
    assert sum(e["vainqueur"]["code"] == "JPN" for e in au.values()) == 4 and au[2023]["finaliste"]["nom"] == "Jordanie" and au[1988]["score"]
    print("[OK] finales_wiki : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Palmarès Wikipédia : Coupe de France, Coupe du monde des clubs, Coupe intercontinentale")
    ap.add_argument("--donnees", default="../donnees-football")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--cles", default="")
    ap.add_argument("--forcer", action="store_true", help="relit même si le fichier a moins de 7 jours")
    a = ap.parse_args()
    if a.test:
        _test()
        sys.exit(0)
    if a.forcer:
        RELIRE_JOURS = -1
    print(mettre_a_jour(a.donnees, cles=[c for c in a.cles.split(",") if c] or None))
