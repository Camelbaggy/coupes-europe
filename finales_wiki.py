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
from typing import Any, Dict, List, Optional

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
        out.extend(_cellule(x) for x in _decouper(ligne[1:], "||"))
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
CODES_WIKI = {"ESA": "SLV"}
try:
    from concacaf import PAYS_FR as NOMS_SELECTIONS
except ImportError:   # pragma: no cover
    NOMS_SELECTIONS = {}
SELECTION = re.compile(r"\{\{\s*([A-Z]{3})\s+football\b[^}]*\}\}")
GRAS = "'" * 3


def selection(c: str) -> Optional[Dict[str, str]]:
    """Sélection d'une cellule : premier modèle {{XXX football…}} (« {{MEX football (1934-1968)}} » -> MEX)."""
    m = SELECTION.search(c or "")
    if not m:
        return None
    code = CODES_WIKI.get(m.group(1), m.group(1))
    return {"code": code, **({"nom": NOMS_SELECTIONS[code]} if code in NOMS_SELECTIONS else {}),
            **({"drapeau": FLAG_CODES[code]} if FLAG_CODES.get(code) else {})}


def score_sel(c: str) -> Optional[str]:
    """Score d'une cellule de sélections (« 3 - 2 {{ap (sport)}} » avec le gras, tirs au but « <small>(5 − 4)</small> »)."""
    c = (c or "").replace(GRAS, "").replace("−", "-").replace("–", "-")
    if SELECTION.search(c):
        return None
    return score(c)


EPOQUE = re.compile(r"Palmar[eè]s d[eu]s?\s+(?:la\s+|l')?(.+?)\s*\(", re.I)


def analyser(texte: str, sous_sections: bool = False, titre: str = SECTION, selections: bool = False,
             tous_tableaux: bool = False) -> List[Dict[str, Any]]:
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
            m = re.search(r"\|\s*(\d{4})(?:\s*-\s*(\d{4}))?\s*\]\]", c)
            if m:
                annee, iy = int(m.group(2) or m.group(1)), i
                libelle = f"{m.group(1)}-{m.group(2)}" if m.group(2) else None
                break
            m = re.fullmatch(r"\s*(\d{4})\s*", c)
            if m:
                annee, iy = int(m.group(1)), i
                break
        if annee is None or annee in vues:
            continue
        if selections:
            iw = next((i for i in range(iy + 1, len(cs)) if selection(cs[i])), None)
        else:
            iw = next((i for i in range(iy + 1, len(cs)) if GRAS in cs[i] and club(cs[i])), None)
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
        vues.add(annee)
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


def construire(cle: str, texte: str, hist: Optional[Dict[str, Any]], qids: Dict[str, str], maj: str) -> Dict[str, Any]:
    p = PAGES[cle]
    eds = analyser(texte, p.get("sous_sections", False), p.get("section", SECTION), p.get("selections", False), p.get("tous_tableaux", False))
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
        p = PAGES[cle]
        eds = analyser(texte, p.get("sous_sections", False), p.get("section", SECTION), p.get("selections", False), p.get("tous_tableaux", False))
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
