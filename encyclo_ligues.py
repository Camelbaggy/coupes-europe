#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Encyclopédie des clubs de CHAMPIONNAT (fiches `championnats/clubs/espn-<id>.json`, appelé par `fiches_ligues.construire`) :
fondation, siège, site, surnom, stade (capacité, ouverture, ville), extrait Wikipédia FR, identifiant UEFA et historique européen,
pour les clubs qui n'ont pas de fiche UEFA (décision du propriétaire du 25/11/2026 : compléter les fiches des clubs de championnat).

Chaîne de PREUVE (jamais de rapprochement par le nom seul) :
1. club ESPN -> article Wikipédia : lien du tableau des résultats de la page de la saison (`journees.json` -> `correspondances`, clubs
   rapprochés puis vérifiés par les scores, voir journees_wiki.py) ; Serie A (calendrier IT sans liens) : le tableau « Squadre
   partecipanti » de la même page IT associe le nom du calendrier (`{{Calcio <nom>|N}}`) à l'article de la saison du club
   (`[[<article du club> 2026-2027|dettagli]]`), même ligne, égalité EXACTE du nom ;
2. article -> élément Wikidata : `pageprops.wikibase_item` de l'article (redirections suivies) ;
3. contrôle : l'élément doit être un club de football (P31/P279* Q476028), sinon rien n'est gardé ;
4. Wikidata -> P571 (année de fondation), P159 (siège), P856 (site), P1449 (surnom FR), P7361 (id UEFA, seulement s'il est unique),
   P115 (stade actuel : sans date de fin, seulement s'il est unique) -> P1083 (capacité, seulement si une seule valeur), P1619
   (ouverture), P131 (ville) ; article FR (lien de site Wikidata) -> extrait (lot MediaWiki, comme clubs.py).
Le stade ESPN (le plus fréquent à domicile) reste la référence : capacité / ouverture / ville Wikidata ne s'y ajoutent que si les noms
concordent (un mot distinctif commun) ; sans stade ESPN, le stade Wikidata est affiché avec `source: "Wikidata"`.
Cache : bloc `wikidata` / `wikipedia` relu après 30 jours (comme clubs.py) ; un échec ne remplace jamais une valeur obtenue.

Historique européen (onglet « Histoire ») d'un club SANS fiche UEFA cette saison mais avec un id UEFA Wikidata : `histoire.py` écrit
`championnats/clubs/historique/<id UEFA>.json` (même format que clubs/historique/ des coupes ; reprenable, budget ; refait après 180 jours).
Un club présent dans clubs/index.json des coupes garde le fichier des coupes.

    python encyclo_ligues.py --test
"""

import json
import os
import re
import sys
import time
import urllib.parse
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import clubs
import journees_wiki
from netutil import normalize

JOURS_HISTORIQUE = 180
CLUB_FOOTBALL = "Q476028"
_MOTS_STADE = {"stade", "stadium", "stadio", "estadio", "stadion", "arena", "de", "du", "des", "la", "le", "les", "del", "di", "the",
               "municipal", "comunale", "park", "parc", "campo", "football", "ground", "d", "l", "y", "e"}


# ------------------------------------------------------------------------------
# 1. Club ESPN -> article Wikipédia
# ------------------------------------------------------------------------------
def articles_serie_a(w: str) -> Dict[str, str]:
    """{nom du calendrier IT: article du club} d'après le tableau « Squadre partecipanti » (même ligne : `{{Calcio <nom>|…}}` et
    `[[<article> AAAA-AAAA|…]]`). Un nom présent deux fois ou une ligne incomplète : écarté."""
    i = w.find("quadre partecipanti")
    if i < 0:
        return {}
    fin = w.find("\n|}", i)
    out: Dict[str, str] = {}
    vus: Dict[str, int] = {}
    for ligne in w[i:fin if fin > 0 else len(w)].split("\n|-"):
        n = re.search(r"\{\{\s*Calcio\s+([^|}]+?)\s*(?:\||\}\})", ligne)
        a = re.search(r"\[\[([^\]|]+?)\s+\d{4}[-–]\d{4}\s*\|", ligne)
        if n and a:
            vus[n.group(1)] = vus.get(n.group(1), 0) + 1
            out[n.group(1)] = a.group(1).strip()
    return {k: v for k, v in out.items() if vus[k] == 1}


# Pages locales dont le calendrier nomme les clubs par un MODÈLE (Wikipédia NO : {{fk|Brann}}) et non par un lien d'article : le
# titre d'article est lu en développant le modèle (API MediaWiki `expandtemplates`, qui rend [[Sportsklubben Brann|Brann]]).
MODELE_NOMS = {"no": "fk"}
_LIEN_ART = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")


def developper_modele(lang: str, modele: str, noms: List[str], get=clubs.get_poli) -> Optional[Dict[str, str]]:
    """{nom: titre d'article} : chaque {{modele|nom}} développé par Wikipédia ; un nom qui ne rend pas UN lien est omis. None = API illisible."""
    out: Dict[str, str] = {}
    for i in range(0, len(noms), 40):
        lot = noms[i:i + 40]
        texte = "\n".join("{{%s|%s}}" % (modele, n) for n in lot)
        rep = get(f"https://{lang}.wikipedia.org/w/api.php?action=expandtemplates&prop=wikitext&format=json&text="
                  + urllib.parse.quote(texte))
        w = ((rep or {}).get("expandtemplates") or {}).get("wikitext")
        if w is None:
            return None
        lignes = w.split("\n")
        if len(lignes) != len(lot):
            return None
        for n, l in zip(lot, lignes):
            liens = _LIEN_ART.findall(l)
            if len(liens) == 1:
                out[n] = liens[0].strip()
    return out


def articles(ligue: str, saison: int, journees: Dict[str, Any],
             wikitexte: Callable[..., Any] = journees_wiki.wikitexte,
             developper: Callable[..., Any] = developper_modele) -> Dict[str, Dict[str, str]]:
    """{id ESPN: {lang, titre, preuve}} pour les clubs de la ligue."""
    corr = journees.get("correspondances") or {}
    if ligue not in journees_wiki.PAGES or not corr:
        return {}
    lang, modele = journees_wiki.PAGES[ligue]
    page = modele.format(a=saison, b=saison + 1, b2=str(saison + 1)[2:])
    if lang in MODELE_NOMS:
        titres = developper(lang, MODELE_NOMS[lang], sorted(corr)) or {}
        return {cid: {"lang": lang, "titre": titres[nom], "preuve": f"calendrier de « {page} » (Wikipédia {lang}, clubs vérifiés par les scores) : "
                      f"{{{{{MODELE_NOMS[lang]}|{nom}}}}} = [[{titres[nom]}]]"}
                for nom, cid in corr.items() if nom in titres}
    if ligue != "sa":
        return {cid: {"lang": lang, "titre": t, "preuve": f"lien du tableau des résultats de « {page} » (Wikipédia {lang}, clubs vérifiés par les scores)"}
                for t, cid in corr.items()}
    lu = wikitexte(lang, page)
    table = articles_serie_a(lu[0]) if lu else {}
    return {cid: {"lang": lang, "titre": table[nom], "preuve": f"tableau des clubs de « {page} » (Wikipédia {lang}) : nom du calendrier = « {nom} »"}
            for nom, cid in corr.items() if nom in table}


# ------------------------------------------------------------------------------
# 2. Article -> élément Wikidata ; 3-4. faits Wikidata
# ------------------------------------------------------------------------------
def parse_pageprops(rep: Any, titres: List[str]) -> Dict[str, str]:
    """Réponse MediaWiki `prop=pageprops&ppprop=wikibase_item` -> {titre demandé: QID} (redirections suivies)."""
    q = (rep or {}).get("query") or {}
    suite = {r.get("from"): r.get("to") for liste in (q.get("normalized") or [], q.get("redirects") or []) for r in liste}
    pages = {p.get("title"): p for p in q.get("pages") or [] if isinstance(p, dict)}
    out = {}
    for t in titres:
        c, n = t, 0
        while c in suite and n < 5:
            c, n = suite[c], n + 1
        qid = ((pages.get(c) or {}).get("pageprops") or {}).get("wikibase_item")
        if qid and re.fullmatch(r"Q\d+", qid):
            out[t] = qid
    return out


def qids_articles(lang: str, titres: List[str], get=clubs.get_poli) -> Optional[Dict[str, str]]:
    out: Dict[str, str] = {}
    for k in range(0, len(titres), 50):
        lot = titres[k:k + 50]
        time.sleep(clubs.PAUSE_WIKIPEDIA)
        rep = get(f"https://{lang}.wikipedia.org/w/api.php?action=query&prop=pageprops&ppprop=wikibase_item&redirects=1&format=json"
                  "&formatversion=2&titles=" + urllib.parse.quote("|".join(lot), safe=""))
        if rep is None:
            return None
        out.update(parse_pageprops(rep, lot))
    return out


def requete_sparql(qids: List[str]) -> str:
    return f"""SELECT ?item ?club ?uefa ?inc ?site ?nick ?hqLabel ?frtitle ?coachLabel ?stade ?stadeLabel ?cap ?ouv ?villeLabel ?alt WHERE {{
  VALUES ?item {{ {" ".join("wd:" + q for q in qids)} }}
  BIND(EXISTS {{ ?item wdt:P31/wdt:P279* wd:{CLUB_FOOTBALL} }} AS ?club)
  OPTIONAL {{ ?item wdt:P7361 ?uefa . }}
  OPTIONAL {{ ?item wdt:P571 ?inc . }}
  OPTIONAL {{ ?item wdt:P856 ?site . }}
  OPTIONAL {{ ?item wdt:P1449 ?nick . FILTER(LANG(?nick) IN ("fr", "")) }}
  OPTIONAL {{ ?item wdt:P159 ?hq . }}
  OPTIONAL {{ ?w schema:about ?item ; schema:isPartOf <https://fr.wikipedia.org/> ; schema:name ?frtitle . }}
  OPTIONAL {{ ?item p:P286 ?ec . ?ec ps:P286 ?coach . FILTER NOT EXISTS {{ ?ec pq:P582 ?ecfin }} }}
  OPTIONAL {{ ?item p:P115 ?s . ?s ps:P115 ?stade . FILTER NOT EXISTS {{ ?s pq:P582 ?fin }}
             OPTIONAL {{ ?stade wdt:P1083 ?cap . }} OPTIONAL {{ ?stade wdt:P1619 ?ouv . }} OPTIONAL {{ ?stade wdt:P131 ?ville . }}
             OPTIONAL {{ ?stade rdfs:label|skos:altLabel ?alt . FILTER(LANG(?alt) IN ("fr", "en", "it", "es", "de")) }} }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "fr,en". }}
}}"""


def _qid(uri: str) -> str:
    return (uri or "").rsplit("/", 1)[-1]


def parse_sparql(rep: Any) -> Dict[str, Dict[str, Any]]:
    """{QID: bloc wikidata} ; `club: False` si l'élément n'est pas un club de football. Valeurs multiples : fondation = la plus
    ancienne ; site / surnom / siège = la première par ordre alphabétique (comme clubs.py) ; id UEFA, entraîneur, stade et capacité : gardés
    seulement s'ils sont UNIQUES (sinon absents : jamais de choix arbitraire)."""
    g: Dict[str, Dict[str, set]] = {}
    stades: Dict[str, Dict[str, Dict[str, set]]] = {}
    for b in (((rep or {}).get("results") or {}).get("bindings")) or []:
        q = _qid((b.get("item") or {}).get("value"))
        if not q:
            continue
        d = g.setdefault(q, {})
        for k in ("club", "uefa", "inc", "site", "nick", "hqLabel", "frtitle", "coachLabel"):
            if (b.get(k) or {}).get("value"):
                d.setdefault(k, set()).add(b[k]["value"])
        if (b.get("stade") or {}).get("value"):
            s = stades.setdefault(q, {}).setdefault(_qid(b["stade"]["value"]), {})
            for k in ("stadeLabel", "cap", "ouv", "villeLabel", "alt"):
                if (b.get(k) or {}).get("value"):
                    s.setdefault(k, set()).add(b[k]["value"])
    out: Dict[str, Dict[str, Any]] = {}
    for q, d in g.items():
        f: Dict[str, Any] = {"qid": q, "club": "true" in (d.get("club") or set())}
        annees = [int(m.group(0).lstrip("+")) for m in (re.match(r"^\+?\d{1,4}", x) for x in sorted(d.get("inc") or [])) if m]
        if annees:
            f["fondation_annee"] = min(annees)
        for cle, champ in (("site", "site"), ("nick", "surnom"), ("frtitle", "titre_wikipedia")):
            if d.get(cle):
                f[champ] = sorted(d[cle])[0]
        if d.get("hqLabel") and not re.fullmatch(r"Q\d+", sorted(d["hqLabel"])[0]):
            f["ville_siege"] = sorted(d["hqLabel"])[0]
        coachs = [c for c in d.get("coachLabel") or () if not re.fullmatch(r"Q\d+", c)]
        if len(coachs) == 1:
            f["entraineur"] = coachs[0]
        if len(d.get("uefa") or ()) == 1:
            f["uefa_id"] = next(iter(d["uefa"]))
        st = stades.get(q) or {}
        if len(st) == 1:
            sq, s = next(iter(st.items()))
            nom = sorted(s.get("stadeLabel") or [""])[0]
            if nom and not re.fullmatch(r"Q\d+", nom):
                bloc: Dict[str, Any] = {"nom": nom, "qid": sq}
                caps = {int(float(c)) for c in s.get("cap") or () if re.fullmatch(r"[+]?\d+(\.0+)?", c)}
                if len(caps) == 1:
                    bloc["capacite"] = caps.pop()
                ouv = sorted(s.get("ouv") or [])
                if ouv and re.match(r"^\+?\d{4}", ouv[0]):
                    bloc["ouverture"] = ouv[0].lstrip("+")[:4]
                villes = sorted(v for v in s.get("villeLabel") or () if not re.fullmatch(r"Q\d+", v))
                if len(villes) == 1:
                    bloc["ville"] = villes[0]
                autres = sorted({x for x in s.get("alt") or () if normalize(x) != normalize(nom)})
                if autres:
                    bloc["autres_noms"] = autres[:15]   # noms de la même entité Wikidata (libellés, alias) : servent au rapprochement
                f["stade"] = bloc
        out[q] = f
    return out


def interroger_wikidata(qids: List[str], get=clubs.get_poli) -> Optional[Dict[str, Dict[str, Any]]]:
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(requete_sparql(qids))
    rep = get(url, accept="application/sparql-results+json")
    return None if rep is None else parse_sparql(rep)


# ------------------------------------------------------------------------------
# Fusion dans les fiches
# ------------------------------------------------------------------------------
def mots_stade(nom: str) -> set:
    return {m for m in re.split(r"[^a-z0-9]+", normalize(nom)) if m and m not in _MOTS_STADE and len(m) > 1}


def completer_stade(fiche: Dict[str, Any]) -> None:
    """Stade ESPN + capacité / ouverture / ville Wikidata si les noms concordent ; sans stade ESPN : stade Wikidata."""
    wst = (fiche.get("wikidata") or {}).get("stade")
    if not wst:
        return
    st = fiche.get("stade")
    if not st:
        fiche["stade"] = {**{k: wst[k] for k in ("nom", "capacite", "ouverture", "ville") if k in wst}, "source": "Wikidata"}
        return
    noms_wd = [wst["nom"]] + list(wst.get("autres_noms") or [])
    if any(mots_stade(st.get("nom", "")) & mots_stade(n) for n in noms_wd):
        for k in ("capacite", "ouverture", "ville"):
            if k in wst and k not in st:
                st[k] = wst[k]
        st["complement"] = "Wikidata"


def enrichir(fiches: Dict[str, Dict[str, Any]], anciens: Dict[str, Dict[str, Any]], ligue: str, saison: int,
             journees: Dict[str, Any], maintenant: str, get=clubs.get_poli, wikitexte=journees_wiki.wikitexte) -> Dict[str, int]:
    """Ajoute `wikidata` / `wikipedia` aux fiches (clé = id ESPN) ; jamais bloquant (toute erreur : valeurs précédentes)."""
    auj = date.fromisoformat(maintenant[:10])
    for cid, f in fiches.items():
        for k in ("wikidata", "wikipedia"):
            if (anciens.get(cid) or {}).get(k):
                f[k] = anciens[cid][k]
    besoin = [cid for cid, f in fiches.items() if clubs.a_rafraichir(f.get("wikidata"), auj)]
    n = {"wikidata": 0, "wikipedia": 0, "non_relies": 0}
    if besoin:
        arts = articles(ligue, saison, journees, wikitexte)
        par_lang: Dict[str, List[str]] = {}
        for cid in besoin:
            if cid in arts:
                par_lang.setdefault(arts[cid]["lang"], []).append(arts[cid]["titre"])
        qid_de: Dict[Tuple[str, str], str] = {}
        for lang, titres in par_lang.items():
            r = qids_articles(lang, sorted(set(titres)), get)
            if r is None:
                print(f"[WARN] Wikipédia {lang} : éléments Wikidata illisibles, valeurs précédentes conservées")
                continue
            qid_de.update({(lang, t): q for t, q in r.items()})
        blocs = interroger_wikidata(sorted(set(qid_de.values())), get) if qid_de else {}
        if blocs is None:
            print("[WARN] Wikidata injoignable : valeurs précédentes conservées")
            blocs = {}
        for cid in besoin:
            a = arts.get(cid)
            q = a and qid_de.get((a["lang"], a["titre"]))
            b = blocs.get(q) if q else None
            if not b:
                n["non_relies"] += 1
                if not a:
                    print(f"[WIKIDATA] {fiches[cid]['nom']} : aucun article Wikipédia relié au club (voir journees.json)")
                continue
            if not b.pop("club"):
                n["non_relies"] += 1
                print(f"[WARN] {fiches[cid]['nom']} : {q} (article « {a['titre']} ») n'est pas un club de football : écarté")
                continue
            fiches[cid]["wikidata"] = {**b, "preuve": "article", "article": {"lang": a["lang"], "titre": a["titre"], "preuve": a["preuve"]},
                                       "maj": maintenant}
            n["wikidata"] += 1
    voulus = [cid for cid, f in fiches.items() if (f.get("wikidata") or {}).get("titre_wikipedia") and clubs.a_rafraichir(f.get("wikipedia"), auj)]
    echecs = 0
    for k in range(0, len(voulus), 20):
        if echecs >= 3:
            print("[WARN] Wikipédia : échecs de suite, les clubs restants seront traités au prochain passage")
            break
        lot = voulus[k:k + 20]
        titres = [fiches[c]["wikidata"]["titre_wikipedia"] for c in lot]
        time.sleep(clubs.PAUSE_WIKIPEDIA)
        rep = get("https://fr.wikipedia.org/w/api.php?action=query&prop=extracts%7Cinfo%7Cpageprops&ppprop=disambiguation&inprop=url"
                  "&exintro=1&explaintext=1&exlimit=20&redirects=1&format=json&formatversion=2&titles="
                  + urllib.parse.quote("|".join(titres), safe=""))
        res = None if rep is None else clubs.parse_wikipedia_lot(rep, titres)
        if res is None:
            echecs += 1
            continue
        echecs = 0
        for c, t in zip(lot, titres):
            if t in res:
                fiches[c]["wikipedia"] = dict(res[t], maj=maintenant)
                n["wikipedia"] += 1
    for f in fiches.values():
        completer_stade(f)
    return n


LANG_SOURCES = {
    "Wikipédia FR": "fr", "Wikipédia EN": "en", "Wikipédia ES": "es", "Wikipédia IT": "it",
    "Wikipédia DE": "de", "Wikipédia PT": "pt", "Wikipédia NL": "nl", "Wikipédia TR": "tr",
    "Wikipédia NO": "no",
}


def _lignes_saison(sv: Dict[str, Any]) -> List[Tuple[Dict[str, Any], int]]:
    """Retourne `(ligne, nb_clubs)` depuis `rows`, ou depuis `poules` si `rows` est vide."""
    rows = sv.get("rows") or []
    if rows:
        return [(r, len(rows)) for r in rows]
    out: List[Tuple[Dict[str, Any], int]] = []
    for p in sv.get("poules") or []:
        p_rows = p.get("rows") or []
        for r in p_rows:
            out.append((r, len(p_rows)))
    return out


def _resoudre_cid_ligne(r: Dict[str, Any], source: Optional[str], fiches: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """Résout la clé de `fiches` (brute ou préfixée `espn-`/`fm-`) d'une ligne d'historique par son identifiant de SOURCE, quelle que soit la
    source de la saison : une ligne de Wikipédia qui porte un `espn_id` / `fm_id` (nom identique à un nom ESPN / FotMob du championnat,
    historique_classements.ecrire_saison) désigne la même fiche qu'une ligne ESPN / FotMob. Clé brute (`fiches` d'un seul championnat) : acceptée
    si la fiche ne dit pas le contraire (`id` préfixé d'une autre source = un autre club, ids ESPN et FotMob pouvant coïncider)."""
    for prefixe, cle_id in (("espn", "espn_id"), ("fm", "fm_id")):
        if not r.get(cle_id):
            continue
        ident = str(r[cle_id])
        if f"{prefixe}-{ident}" in fiches:
            return f"{prefixe}-{ident}"
        if ident in fiches:
            fid = str((fiches[ident] or {}).get("id") or "")
            if not fid or fid == f"{prefixe}-{ident}" or (source == ("ESPN" if prefixe == "espn" else "FotMob") and fid.startswith(f"{prefixe}-")):
                return ident
    pref, _, ident = str(r.get("cle") or "").partition("-")       # identité PROUVÉE de la ligne (historique_classements.identifier_fichier, alias validés compris)
    if pref in ("espn", "fm") and ident and str(r.get(f"{pref}_id") or "") != ident:
        return _resoudre_cid_ligne({f"{pref}_id": ident}, None, fiches)
    return None


def qids_prouves(hists: Dict[str, Dict[str, Any]], cache: Dict[str, Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Clubs de championnat SANS élément Wikidata dans leur fiche (ligues hors `journees_wiki.PAGES`) dont les historiques en PROUVENT un : une
    ligne qui porte à la fois l'identifiant de source (`espn_id` / `fm_id`) et l'article Wikipédia dont l'élément est dans `cache`
    (`wiki_qid.json`, redirections suivies). Un identifiant avec deux éléments, un élément avec deux identifiants, un élément porté par deux
    lignes d'un même tableau (page de ville…) ou un titre à ancre : aucune preuve (listés). Renvoie ({fiche: {qid, lignes, ligues}}, conflits)."""
    paires: Dict[str, Dict[str, set]] = {}
    inverse: Dict[str, set] = {}
    lignes: Dict[Tuple[str, str], int] = {}
    ligues: Dict[str, set] = {}
    doubles: set = set()
    for lg, hist in hists.items():
        for saison, sv in (hist.get("saisons") or {}).items():
            lang = LANG_SOURCES.get(sv.get("source"))
            if not lang or sv.get("statut") == "illisible":
                continue
            vus: Dict[str, int] = {}
            tableaux = [sv.get("rows") or []] + [p.get("rows") or [] for p in sv.get("poules") or []]
            for tab in tableaux:
                vus = {}
                for r in tab:
                    t = r.get("club_wiki")
                    q = (cache.get(f"{lang}|{t}") or {}).get("qid") if t and "#" not in t else None
                    if not q:
                        continue
                    vus[q] = vus.get(q, 0) + 1
                    for pref, k in (("espn", "espn_id"), ("fm", "fm_id")):
                        if r.get(k):
                            fid = f"{pref}-{r[k]}"
                            paires.setdefault(fid, {}).setdefault(q, set()).add(f"{lg}:{saison}")
                            inverse.setdefault(q, set()).add(fid)
                            ligues.setdefault(fid, set()).add(lg)
                doubles |= {q for q, n in vus.items() if n > 1}
    ok: Dict[str, Dict[str, Any]] = {}
    conflits: List[str] = []
    for fid, qs in sorted(paires.items()):
        if len(qs) > 1:
            conflits.append(f"{fid} : plusieurs éléments {sorted(qs)}")
            continue
        q = next(iter(qs))
        if len(inverse[q]) > 1:
            conflits.append(f"{q} : plusieurs fiches {sorted(inverse[q])}")
        elif q in doubles:
            conflits.append(f"{q} : porté par deux lignes d'un même tableau ({fid})")
        else:
            ok[fid] = {"qid": q, "lignes": len(qs[q]), "ligues": sorted(ligues[fid])}
    return ok, conflits


def requete_clubs(qids: List[str]) -> str:
    return (f"SELECT ?item ?club WHERE {{ VALUES ?item {{ {' '.join('wd:' + q for q in qids)} }} "
            f"BIND(EXISTS {{ ?item wdt:P31/wdt:P279* wd:{CLUB_FOOTBALL} }} AS ?club) }}")


def verifier_clubs(qids: List[str], get=clubs.get_poli) -> Optional[Dict[str, bool]]:
    """{QID: est un club de football (P31/P279* Q476028)} par lots de 150 ; None si une requête échoue."""
    out: Dict[str, bool] = {}
    for k in range(0, len(qids), 150):
        time.sleep(clubs.PAUSE_WIKIPEDIA)
        rep = get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(requete_clubs(qids[k:k + 150])),
                  accept="application/sparql-results+json")
        if rep is None:
            return None
        for b in (((rep or {}).get("results") or {}).get("bindings")) or []:
            out[_qid((b.get("item") or {}).get("value"))] = "true" in str((b.get("club") or {}).get("value")).lower()
    return out


FICHIER_QID_HIST = "qid_historique.json"


def mettre_a_jour_qid_historique(base: str, hists: Dict[str, Dict[str, Any]], cache: Dict[str, Dict[str, Any]], maintenant: str,
                                 get=clubs.get_poli) -> Dict[str, str]:
    """`championnats/clubs/qid_historique.json` {maj, clubs: {fiche: {qid, lignes, ligues}}, conflits[]} : élément Wikidata des clubs de
    championnat établi par les historiques (`qids_prouves`) ET vérifié comme club de football (les éléments déjà vérifiés ne sont pas
    redemandés ; requête en échec = vérifications précédentes gardées, rien de nouveau n'est admis). Renvoie {fiche: QID}."""
    chemin = os.path.join(base, FICHIER_QID_HIST)
    try:
        with open(chemin, encoding="utf-8") as f:
            prec = json.load(f)
    except (OSError, ValueError):
        prec = {}
    connus = {x["qid"]: True for x in (prec.get("clubs") or {}).values() if x.get("qid")}
    prouves, conflits = qids_prouves(hists, cache)
    inconnus = sorted({x["qid"] for x in prouves.values() if x["qid"] not in connus})
    verif = verifier_clubs(inconnus, get) if inconnus else {}
    if verif is None:
        print("[WARN] Historique des classements : éléments Wikidata des clubs non vérifiés, seuls les éléments déjà vérifiés sont gardés")
        verif = {}
    admis = {fid: x for fid, x in prouves.items() if connus.get(x["qid"]) or verif.get(x["qid"])}
    nouveau = {"clubs": admis, "conflits": conflits}
    if {k: v for k, v in prec.items() if k != "maj"} != nouveau:
        os.makedirs(base, exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump({"maj": maintenant, **nouveau}, f, ensure_ascii=False, separators=(",", ":"))
    return {fid: x["qid"] for fid, x in admis.items()}


def lire_qid_historique(base: str) -> Dict[str, str]:
    """{fiche: QID} d'après `qid_historique.json` (vide s'il manque)."""
    try:
        with open(os.path.join(base, FICHIER_QID_HIST), encoding="utf-8") as f:
            return {fid: x["qid"] for fid, x in ((json.load(f).get("clubs")) or {}).items() if x.get("qid")}
    except (OSError, ValueError):
        return {}


def champions_saisons(hist: Dict[str, Any]) -> Optional[Dict[str, Optional[Dict[str, int]]]]:
    """{saison: {cle du club: nombre de titres}} d'après `champions` de l'historique identifié (palmarès Wikipédia, départage ou tableau, voir
    historique_classements) ; une saison absente = champion INCONNU. None = fichier ancien sans `champions` (le rang 1 reste la seule indication)."""
    if not isinstance(hist.get("champions"), list):
        return None
    out: Dict[str, Optional[Dict[str, int]]] = {}
    for c in hist["champions"]:
        d = out.setdefault(c["s"], {})
        if c.get("cle") and not c.get("retire"):
            d[c["cle"]] = d.get(c["cle"], 0) + 1
    return out


def _ligne_parcours(saison: str, r: Dict[str, Any], nb_clubs: int, champs: Optional[Dict[str, Optional[Dict[str, int]]]]) -> List[Any]:
    """[saison, rang, clubs, pts, mention?] ; avec les champions connus : [.., mention | "", titres] où titres = 0, 1, 2 (deux tournois) ou None
    (champion de la saison inconnu : le 1er du tableau n'est pas présumé champion)."""
    base = [saison, r.get("rang"), nb_clubs, r.get("pts")]
    if champs is None:
        return base + ([r["mention"]] if r.get("mention") else [])
    d = champs.get(saison)
    n = None if d is None else d.get(r.get("cle"), 0)
    if n == 0 and r.get("titre_inconnu"):            # champion de la saison relié à aucune ligne, celle-ci pourrait être la sienne
        n = None
    return base + [r.get("mention") or "", n]


def parcours_championnat(fiches: Dict[str, Dict[str, Any]], hist: Dict[str, Any], cache: Dict[str, Dict[str, Any]], maintenant: str,
                         get=clubs.get_poli, prouves: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Classements finaux des saisons passées (`championnats/historique/<ligue>.json`) rattachés aux clubs actuels : ligne ESPN =
    `espn_id`, ligne FotMob = `fm_id`, ligne Wikipédia = lien `club_wiki` -> élément Wikidata (pageprops, redirections suivies) =
    élément de la fiche (jamais le nom). Pose `championnat_hist` = {ligue, saisons: [[saison, rang, clubs, pts, mention]]} ; une
    saison où deux lignes désignent le même club est ignorée pour ce club. `cache` = {"lang|titre": {qid, maj}} (mis à jour en place).
    `prouves` = {fiche « espn-<id> » / « fm-<id> »: QID} (`qid_historique.json`) : élément d'un club dont la fiche n'en a pas (ligues hors
    `journees_wiki.PAGES`), établi par une ligne portant l'identifiant de source ET l'article, vérifié club de football.
    Renvoie {club_wiki: "espn-<id>" | "fm-<id>"}."""
    auj = date.fromisoformat(maintenant[:10])
    besoin: Dict[str, set] = {}
    for sv in (hist.get("saisons") or {}).values():
        lang = LANG_SOURCES.get(sv.get("source"))
        for r, _ in _lignes_saison(sv):
            if lang and r.get("club_wiki"):
                c = cache.get(f"{lang}|{r['club_wiki']}")
                if not c or clubs.a_rafraichir(c, auj, 30 if c.get("qid") is None else JOURS_HISTORIQUE):
                    besoin.setdefault(lang, set()).add(r["club_wiki"])
    for lang, titres in besoin.items():
        res = qids_articles(lang, sorted(titres), get)
        if res is None:
            print(f"[WARN] Historique des classements : Wikipédia {lang} illisible, liens précédents conservés")
            continue
        for t in titres:
            cache[f"{lang}|{t}"] = {"qid": res.get(t), "maj": maintenant}
    par_qid = {f["wikidata"]["qid"]: cid for cid, f in fiches.items() if (f.get("wikidata") or {}).get("qid")}
    for cid, f in fiches.items():              # élément établi par l'historique : seulement pour une fiche sans élément et un élément libre
        q = (prouves or {}).get(str(f.get("id") or cid)) if not (f.get("wikidata") or {}).get("qid") else None
        if q and q not in par_qid:
            par_qid[q] = cid
    lignes: Dict[str, List[List[Any]]] = {}
    liens: Dict[str, str] = {}
    champs = champions_saisons(hist)
    for saison, sv in sorted((hist.get("saisons") or {}).items()):
        lignes_sv = _lignes_saison(sv)
        if sv.get("statut") == "illisible" or not lignes_sv:
            continue
        source = sv.get("source")
        lang = LANG_SOURCES.get(source)
        trouves: Dict[str, List[Tuple[Dict[str, Any], int]]] = {}
        for r, nb_clubs in lignes_sv:
            cid = _resoudre_cid_ligne(r, source, fiches)
            if not cid and lang and r.get("club_wiki"):
                q = (cache.get(f"{lang}|{r['club_wiki']}") or {}).get("qid")
                cid = par_qid.get(q) if q else None
            if cid and lang and r.get("club_wiki"):
                liens[r["club_wiki"]] = fiches[cid].get("id") or (cid if str(cid).startswith(("espn-", "fm-")) else f"espn-{cid}")
            if cid:
                trouves.setdefault(cid, []).append((r, nb_clubs))
        for cid, rs in trouves.items():
            if len(rs) == 1:
                r, nb_clubs = rs[0]
                lignes.setdefault(cid, []).append(_ligne_parcours(saison, r, nb_clubs, champs))
            else:
                print(f"[WARN] {saison} : {len(rs)} lignes pour {fiches[cid].get('nom')} : saison ignorée pour ce club")
    for cid, f in fiches.items():
        if lignes.get(cid):
            f["championnat_hist"] = {"ligue": hist.get("ligue"), "nom": hist.get("nom"), "saisons": lignes[cid]}
    return liens


def liens_toutes_ligues(hists: Dict[str, Dict[str, Any]], cache: Dict[str, Dict[str, Any]], par_qid: Dict[str, Optional[str]],
                        liens_hist: Dict[str, Dict[str, str]]) -> int:
    """Clubs des classements passés dont la fiche est dans un AUTRE championnat (club relégué, divisions inférieures) : ligne Wikipédia
    `club_wiki` -> élément Wikidata (`cache`, déjà rempli par `parcours_championnat`) -> fiche de n'importe quel championnat (`par_qid` :
    {qid: id ESPN ou FotMob}, None si deux fiches portent le même élément : jamais de lien). Un lien déjà posé n'est jamais remplacé.
    Renvoie le nombre de liens ajoutés (`liens_hist` modifié en place)."""
    n = 0
    for lg, hist in hists.items():
        liens = liens_hist.setdefault(lg, {})
        for sv in (hist.get("saisons") or {}).values():
            lang = LANG_SOURCES.get(sv.get("source"))
            if not lang:
                continue
            for r, _ in _lignes_saison(sv):
                t = r.get("club_wiki")
                if not t or t in liens:
                    continue
                q = (cache.get(f"{lang}|{t}") or {}).get("qid")
                cid = par_qid.get(q) if q else None
                if cid:
                    liens[t] = cid if str(cid).startswith(("espn-", "fm-")) else f"espn-{cid}"
                    n += 1
    return n


def _ajouter_titres_sans_tableau(lignes: Dict[str, List[List[Any]]], hist: Dict[str, Any], champs: Optional[Dict[str, Optional[Dict[str, int]]]],
                                 fiches: Dict[str, Dict[str, Any]], par_qid: Dict[str, Optional[str]]) -> None:
    """Saisons où le club est CHAMPION d'après le palmarès mais absent de ses lignes (tableau illisible, douteux ou sans lui) : ligne sans rang, ni nombre de
    clubs, ni points `[saison, None, None, None, "", titres]`. Club reconnu par `cle` puis par l'élément Wikidata de l'article du palmarès, jamais par le nom ;
    une saison déjà présente dans son parcours n'est pas touchée. Le total de titres de la fiche égale ainsi celui de la vue « Général »."""
    qids = {(c["s"], c.get("cle")): c.get("qid") for c in hist.get("champions") or []}
    for saison, par_cle in (champs or {}).items():
        for cle, n in (par_cle or {}).items():
            cid = _resoudre_cid_ligne({"cle": cle}, None, fiches) or par_qid.get(qids.get((saison, cle)) or "")
            if cid and not any(l[0] == saison for l in lignes.get(cid, [])):
                lignes.setdefault(cid, []).append([saison, None, None, None, "", n])
    for l in lignes.values():
        l.sort(key=lambda x: str(x[0]))


def parcours_toutes_ligues(fiches: Dict[str, Dict[str, Any]], hists: Dict[str, Dict[str, Any]], cache: Dict[str, Dict[str, Any]],
                           ordre: List[str], prouves: Optional[Dict[str, str]] = None) -> Dict[str, List[Dict[str, Any]]]:
    """Parcours d'un club dans TOUS les championnats dont on a l'historique (club relégué : ses saisons en Ligue 1 ET en Ligue 2).
    Mêmes règles que `parcours_championnat` : ligne ESPN = `espn_id`, ligne FotMob = `fm_id`, ligne Wikipédia = élément Wikidata (`cache`) =
    celui de la fiche ; deux lignes du même club dans une saison = saison ignorée. `fiches` = {id préfixé ou brut: fiche}. Renvoie
    {clé de fiches: [{ligue, nom, saisons}]} dans l'ordre `ordre` des championnats (inconnus à la fin)."""
    qid_de = {cid: (f.get("wikidata") or {}).get("qid") or (prouves or {}).get(str(f.get("id") or cid)) for cid, f in fiches.items()}
    par_qid: Dict[str, Optional[str]] = {}
    for cid, q in qid_de.items():
        if q:
            par_qid[q] = cid if par_qid.get(q, cid) == cid else None
    out: Dict[str, List[Dict[str, Any]]] = {}
    rang_lg = {lg: i for i, lg in enumerate(ordre)}
    for lg in sorted(hists, key=lambda x: (rang_lg.get(x, len(ordre)), x)):
        hist = hists[lg]
        champs = champions_saisons(hist)
        lignes: Dict[str, List[List[Any]]] = {}
        for saison, sv in sorted((hist.get("saisons") or {}).items()):
            lignes_sv = _lignes_saison(sv)
            if sv.get("statut") == "illisible" or not lignes_sv:
                continue
            source = sv.get("source")
            lang = LANG_SOURCES.get(source)
            trouves: Dict[str, List[Tuple[Dict[str, Any], int]]] = {}
            for r, nb_clubs in lignes_sv:
                cid = _resoudre_cid_ligne(r, source, fiches)
                if not cid and lang and r.get("club_wiki"):
                    q = (cache.get(f"{lang}|{r['club_wiki']}") or {}).get("qid")
                    cid = par_qid.get(q) if q else None
                if cid:
                    trouves.setdefault(cid, []).append((r, nb_clubs))
            for cid, rs in trouves.items():
                if len(rs) == 1:
                    r, nb_clubs = rs[0]
                    lignes.setdefault(cid, []).append(_ligne_parcours(saison, r, nb_clubs, champs))
        _ajouter_titres_sans_tableau(lignes, hist, champs, fiches, par_qid)
        for cid, l in lignes.items():
            out.setdefault(cid, []).append({"ligue": hist.get("ligue") or lg, "nom": hist.get("nom"), "saisons": l})
    return out


def historiques(fiches: List[Dict[str, Any]], base: str, ids_coupes: set, budget_s: float = 480,
                collecter: Optional[Callable[..., int]] = None, aujourdhui: Optional[date] = None) -> int:
    """Historique européen des clubs de championnat SANS fiche UEFA (id UEFA Wikidata) : `<base>/historique/<id>.json`. Pose
    `histoire` = {uefa_id, ou: coupes|donnees, fichier} sur chaque fiche qui a un fichier. Reprenable (budget). Renvoie le nombre de
    fichiers produits pendant ce passage."""
    import histoire
    collecter = collecter or histoire.collecter
    aujourdhui = aujourdhui or datetime.now(timezone.utc).date()
    dossier = os.path.join(base, "historique")
    debut, faits = time.time(), 0
    for f in fiches:
        uid = f.get("uefa_id") or (f.get("wikidata") or {}).get("uefa_id")
        if not uid:
            continue
        if uid in ids_coupes or f.get("uefa_id"):    # fiche UEFA (correspondance prouvée) : historique des coupes
            f["histoire"] = {"uefa_id": uid, "ou": "coupes", "fichier": f"clubs/historique/{uid}.json"}
            continue
        chemin = os.path.join(dossier, f"{uid}.json")
        doc = clubs.lire(chemin)
        vieux = True
        if doc and doc.get("maj"):
            try:
                vieux = (aujourdhui - date.fromisoformat(doc["maj"][:10])).days >= JOURS_HISTORIQUE
            except ValueError:
                vieux = True
        if vieux and time.time() - debut < budget_s:
            if collecter([uid], None, dossier, None, bool(doc)) == 0:
                faits += 1
                doc = clubs.lire(chemin)
        if doc:
            f["histoire"] = {"uefa_id": uid, "ou": "donnees", "fichier": f"championnats/clubs/historique/{uid}.json"}
    return faits


# ------------------------------------------------------------------------------
# Tests (sans réseau)
# ------------------------------------------------------------------------------
def _test() -> None:
    w = """== Squadre partecipanti ==
{| class="wikitable"
!Club
|-
| {{Calcio Atalanta|N}}
| ''[[Atalanta Bergamasca Calcio 2026-2027|dettagli]]''
| [[Bergamo]]
|-
| {{Calcio Inter|N}}
| ''[[Football Club Internazionale Milano 2026-2027|dettagli]]''
|-
| {{Calcio Pisa|N}}
| [[Pisa]]
|}
== Allenatori =="""
    t = articles_serie_a(w)
    assert t == {"Atalanta": "Atalanta Bergamasca Calcio", "Inter": "Football Club Internazionale Milano"}, t
    j = {"correspondances": {"Atalanta": "105", "Inter": "110", "Pisa": "1"}}
    a = articles("sa", 2026, j, wikitexte=lambda lang, p: (w, 1, ""))
    assert set(a) == {"105", "110"} and a["110"]["titre"] == "Football Club Internazionale Milano" and a["105"]["lang"] == "it", a
    a = articles("nor", 2026, {"correspondances": {"Brann": "620", "Ukjent": "9"}},
                 developper=lambda lang, m, noms: {"Brann": "Sportsklubben Brann"} if (lang, m) == ("no", "fk") else None)
    assert a == {"620": {"lang": "no", "titre": "Sportsklubben Brann", "preuve": a["620"]["preuve"]}} and "{{fk|Brann}}" in a["620"]["preuve"], a
    assert developper_modele("no", "fk", ["Brann", "X"], get=lambda u: {"expandtemplates": {"wikitext": "[[Sportsklubben Brann|Brann]]\nX"}}) == {"Brann": "Sportsklubben Brann"}
    assert "Süper Lig" in articles("tur", 2026, {"correspondances": {"Galatasaray (futbol takımı)": "432"}})["432"]["preuve"]
    a = articles("fl1", 2026, {"correspondances": {"Stade rennais football club": "169"}})
    assert a["169"]["titre"] == "Stade rennais football club" and a["169"]["lang"] == "fr"
    pp = {"query": {"redirects": [{"from": "Inter", "to": "Football Club Internazionale Milano"}],
                    "pages": [{"title": "Football Club Internazionale Milano", "pageprops": {"wikibase_item": "Q631"}}, {"title": "X", "missing": True}]}}
    assert parse_pageprops(pp, ["Inter", "X"]) == {"Inter": "Q631"}

    def v(x):
        return {"value": x}
    rep = {"results": {"bindings": [
        {"item": v("http://www.wikidata.org/entity/Q1"), "club": v("true"), "uefa": v("52747"), "inc": v("+1901-01-01T00:00:00Z"),
         "hqLabel": v("Rennes"), "frtitle": v("Stade rennais football club"), "coachLabel": v("Habib Beye"), "stade": v("http://www.wikidata.org/entity/Q9"),
         "stadeLabel": v("Roazhon Park"), "cap": v("29778"), "ouv": v("+1912-09-15T00:00:00Z"), "villeLabel": v("Rennes")},
        {"item": v("http://www.wikidata.org/entity/Q1"), "club": v("true"), "inc": v("+1904-01-01T00:00:00Z"), "cap": v("29778"),
         "stade": v("http://www.wikidata.org/entity/Q9"), "stadeLabel": v("Roazhon Park")},
        {"item": v("http://www.wikidata.org/entity/Q2"), "club": v("true"), "uefa": v("1"), "coachLabel": v("Coach A"), "stade": v("http://www.wikidata.org/entity/Q7"),
         "stadeLabel": v("A")},
        {"item": v("http://www.wikidata.org/entity/Q2"), "club": v("true"), "uefa": v("2"), "coachLabel": v("Coach B"), "stade": v("http://www.wikidata.org/entity/Q8"),
         "stadeLabel": v("B")},
        {"item": v("http://www.wikidata.org/entity/Q3"), "club": v("false")}]}}
    b = parse_sparql(rep)
    assert b["Q1"]["fondation_annee"] == 1901 and b["Q1"]["uefa_id"] == "52747" and b["Q1"]["club"], b["Q1"]
    assert b["Q1"]["entraineur"] == "Habib Beye" and "entraineur" not in b["Q2"], b
    assert b["Q1"]["stade"] == {"nom": "Roazhon Park", "qid": "Q9", "capacite": 29778, "ouverture": "1912", "ville": "Rennes"}, b["Q1"]
    assert "uefa_id" not in b["Q2"] and "stade" not in b["Q2"] and b["Q3"]["club"] is False   # valeurs multiples : absentes
    f = {"stade": {"nom": "Roazhon Park", "source": "ESPN"}, "wikidata": {"stade": b["Q1"]["stade"]}}
    completer_stade(f)
    assert f["stade"]["capacite"] == 29778 and f["stade"]["complement"] == "Wikidata" and f["stade"]["source"] == "ESPN"
    f = {"stade": {"nom": "Stade de la Mosson", "source": "ESPN"}, "wikidata": {"stade": {"nom": "Stade de la Beaujoire", "capacite": 1}}}
    completer_stade(f)
    assert "capacite" not in f["stade"], f      # noms discordants : rien n'est ajouté
    f = {"stade": {"nom": "Groupama Stadium", "source": "ESPN"},
         "wikidata": {"stade": {"nom": "Parc Olympique lyonnais", "autres_noms": ["Groupama Stadium", "OL Stadium"], "capacite": 59186}}}
    completer_stade(f)
    assert f["stade"]["capacite"] == 59186 and f["stade"]["nom"] == "Groupama Stadium"     # alias Wikidata de la même entité
    f = {"wikidata": {"stade": {"nom": "Roazhon Park", "qid": "Q9", "capacite": 3}}}
    completer_stade(f)
    assert f["stade"] == {"nom": "Roazhon Park", "capacite": 3, "source": "Wikidata"}

    # enrichir : bout à bout avec un faux réseau
    def get(url, accept=None):
        if url.startswith("https://fr.wikipedia.org/w/api.php?action=query&prop=pageprops"):
            return {"query": {"pages": [{"title": "Stade rennais football club", "pageprops": {"wikibase_item": "Q1"}},
                                        {"title": "Ville", "pageprops": {"wikibase_item": "Q3"}}]}}
        if "sparql" in url:
            return rep
        if "prop=extracts" in url:
            return {"query": {"pages": [{"title": "Stade rennais football club", "extract": "Le Stade rennais est un club. " * 12,
                                         "fullurl": "https://fr.wikipedia.org/wiki/Stade_rennais"}]}}
        raise AssertionError(url)
    clubs.PAUSE_WIKIPEDIA, pause = 0, clubs.PAUSE_WIKIPEDIA
    fiches = {"169": {"nom": "Rennes", "stade": {"nom": "Roazhon Park", "source": "ESPN"}}, "2": {"nom": "Ville FC"}, "3": {"nom": "Sans article"}}
    anciens = {"3": {"wikidata": {"qid": "Q5", "maj": "2026-11-20T00:00:00Z"}}}
    n = enrichir(fiches, anciens, "fl1", 2026, {"correspondances": {"Stade rennais football club": "169", "Ville": "2"}},
                 "2026-11-25T10:00:00Z", get=get)
    clubs.PAUSE_WIKIPEDIA = pause
    assert fiches["169"]["wikidata"]["qid"] == "Q1" and fiches["169"]["wikidata"]["preuve"] == "article", fiches["169"]
    assert "club" not in fiches["169"]["wikidata"] and fiches["169"]["wikipedia"]["extrait"].startswith("Le Stade rennais")
    assert fiches["169"]["stade"]["capacite"] == 29778 and "wikidata" not in fiches["2"]       # Q3 n'est pas un club
    assert fiches["3"]["wikidata"]["qid"] == "Q5"                                              # cache de moins de 30 jours gardé
    assert n == {"wikidata": 1, "wikipedia": 1, "non_relies": 1}, n

    # parcours en championnat
    hist = {"ligue": "fl1", "nom": "Ligue 1", "saisons": {
        "1992-93": {"source": "Wikipédia FR", "statut": "ok", "rows": [
            {"rang": 1, "club": "OM", "club_wiki": "OM (club)", "pts": 53, "mention": "déclassé"}, {"rang": 2, "club": "Rennes", "club_wiki": "SRFC", "pts": 50}]},
        "2010-11": {"source": "ESPN", "statut": "ok", "rows": [{"rang": 1, "club": "Lille", "espn_id": "166", "pts": 76},
                                                                  {"rang": 6, "club": "Rennes", "espn_id": "169", "pts": 57}]},
        "1960-61": {"source": "Wikipédia FR", "statut": "illisible", "rows": []}}}
    fx = {"169": {"nom": "Rennes", "wikidata": {"qid": "Q1"}}, "176": {"nom": "OM", "wikidata": {"qid": "Q9"}}}
    cache: Dict[str, Dict[str, Any]] = {}
    clubs.PAUSE_WIKIPEDIA, pause = 0, clubs.PAUSE_WIKIPEDIA
    liens = parcours_championnat(fx, hist, cache, "2026-11-25T00:00:00Z",
                                 get=lambda url, accept=None: {"query": {"pages": [{"title": "SRFC", "pageprops": {"wikibase_item": "Q1"}},
                                                                                     {"title": "OM (club)", "pageprops": {"wikibase_item": "Q9"}}]}})
    clubs.PAUSE_WIKIPEDIA = pause
    assert fx["169"]["championnat_hist"]["saisons"] == [["1992-93", 2, 2, 50], ["2010-11", 6, 2, 57]], fx["169"]
    assert fx["176"]["championnat_hist"]["saisons"] == [["1992-93", 1, 2, 53, "déclassé"]]
    h_ch = {"champions": [{"s": "2000-01", "cle": "a"}, {"s": "2001-02", "cle": "b", "retire": True}]}
    cs = champions_saisons(h_ch)
    assert champions_saisons({}) is None and cs == {"2000-01": {"a": 1}, "2001-02": {}}
    r_ = {"rang": 1, "pts": 9, "cle": "a"}
    assert _ligne_parcours("2000-01", r_, 18, cs)[4:] == ["", 1] and _ligne_parcours("2001-02", r_, 18, cs)[5] == 0
    assert _ligne_parcours("1999-00", r_, 18, cs)[5] is None and len(_ligne_parcours("1999-00", r_, 18, None)) == 4
    # champion de la saison relié à aucune ligne : la ligne qui pourrait être la sienne est « inconnue », jamais « 0 titre »
    assert _ligne_parcours("2001-02", {**r_, "titre_inconnu": True}, 18, cs)[5] is None and _ligne_parcours("2000-01", {**r_, "titre_inconnu": True}, 18, cs)[5] == 1
    assert liens == {"OM (club)": "espn-176", "SRFC": "espn-169"} and cache["fr|SRFC"]["qid"] == "Q1"
    # liens vers la fiche d'un club d'un AUTRE championnat (relégué) : élément Wikidata ; élément partagé par deux fiches = aucun lien
    lh = {"fl1": dict(liens)}
    cache["fr|ASSE"] = {"qid": "Q5"}; cache["fr|Double"] = {"qid": "Q6"}
    h2 = {"saisons": {"1975-76": {"source": hist["saisons"]["1992-93"]["source"], "rows": [{"rang": 1, "club": "ASSE", "club_wiki": "ASSE"},
                                                                                            {"rang": 2, "club": "X", "club_wiki": "Double"},
                                                                                            {"rang": 3, "club": "OM", "club_wiki": "OM (club)"}]}}}
    assert liens_toutes_ligues({"fl1": h2}, cache, {"Q5": "175", "Q6": None, "Q9": "999"}, lh) == 1
    assert lh["fl1"]["ASSE"] == "espn-175" and "Double" not in lh["fl1"] and lh["fl1"]["OM (club)"] == "espn-176"
    # parcours dans tous les championnats : ASSE (Q5) a une saison en fl1 (Wikipédia) ; ordre des championnats respecté
    pt = parcours_toutes_ligues({"175": {"wikidata": {"qid": "Q5"}}, "176": {"wikidata": {"qid": "Q9"}}},
                                {"fl2": {"ligue": "fl2", "nom": "Ligue 2", "saisons": {"2000-01": {"source": "ESPN", "rows": [{"rang": 3, "espn_id": "175", "pts": 60}]}}},
                                 "fl1": dict(h2, ligue="fl1", nom="Ligue 1")}, cache, ["fl1", "fl2"])
    assert [x["ligue"] for x in pt["175"]] == ["fl1", "fl2"] and pt["175"][0]["saisons"] == [["1975-76", 1, 3, None]], pt
    assert pt["176"][0]["saisons"] == [["1975-76", 3, 3, None]], pt

    # FotMob + poules + nouvelles langues + clés préfixées sans collision espn-/fm-
    assert all(LANG_SOURCES[k] == v for k, v in (("Wikipédia PT", "pt"), ("Wikipédia NL", "nl"), ("Wikipédia TR", "tr"), ("Wikipédia NO", "no")))
    hist_fm = {"ligue": "egy", "nom": "Premier League", "saisons": {
        "2025-26": {"source": "FotMob", "statut": "ok", "rows": [], "poules": [
            {"nom": "Poule A", "rows": [{"rang": 1, "club": "Pyramids", "fm_id": "517894", "pts": 55},
                                        {"rang": 2, "club": "Ahly", "fm_id": "100", "pts": 50}]},
            {"nom": "Poule B", "rows": [{"rang": 1, "club": "Zamalek", "fm_id": "200", "pts": 48}]},
        ]},
        "2020-21": {"source": "Wikipédia PT", "statut": "ok", "rows": [{"rang": 3, "club": "Pyramids", "club_wiki": "Pyramids_FC", "pts": 52}]},
    }}
    fx_fm = {"517894": {"id": "fm-517894", "nom": "Pyramids", "wikidata": {"qid": "Q517"}}}
    cache_fm: Dict[str, Dict[str, Any]] = {"pt|Pyramids_FC": {"qid": "Q517", "maj": "2026-11-25T00:00:00Z"}}
    liens_fm = parcours_championnat(fx_fm, hist_fm, cache_fm, "2026-11-25T00:00:00Z")
    assert liens_fm == {"Pyramids_FC": "fm-517894"}, liens_fm
    assert fx_fm["517894"]["championnat_hist"]["saisons"] == [["2020-21", 3, 1, 52], ["2025-26", 1, 2, 55]], fx_fm["517894"]
    lh_mix: Dict[str, Dict[str, str]] = {}
    assert liens_toutes_ligues({"egy": hist_fm}, cache_fm, {"Q517": "fm-517894"}, lh_mix) == 1
    assert lh_mix["egy"]["Pyramids_FC"] == "fm-517894"
    # champion d'une saison dont le tableau est illisible ou douteux : saison ajoutée sans rang ni points ; ligne existante, champion retiré ou inconnu : rien
    pt_ch = parcours_toutes_ligues({"espn-1": {"id": "espn-1"}, "fm-2": {"id": "fm-2", "wikidata": {"qid": "Q2"}}}, {"bel": {"ligue": "bel", "nom": "Pro League", "saisons": {
        "2005-06": {"source": "Wikipédia FR", "statut": "illisible", "rows": []}, "2016-17": {"source": "ESPN", "statut": "douteux", "rows": []},
        "2022-23": {"source": "ESPN", "statut": "ok", "rows": [{"rang": 2, "club": "A", "espn_id": "1", "cle": "espn-1", "pts": 60}]}},
        "champions": [{"s": "2005-06", "cle": "espn-1"}, {"s": "2016-17", "cle": "wd-Q2", "qid": "Q2"}, {"s": "2022-23", "cle": "espn-1"}, {"s": "2004-05", "cle": "espn-1", "retire": True},
                      {"s": "2003-04", "cle": "espn-99", "qid": "Q99"}]}}, {}, ["bel"])
    assert pt_ch["espn-1"][0]["saisons"] == [["2005-06", None, None, None, "", 1], ["2022-23", 2, 1, 60, "", 1]], pt_ch
    assert pt_ch["fm-2"][0]["saisons"] == [["2016-17", None, None, None, "", 1]] and set(pt_ch) == {"espn-1", "fm-2"}, pt_ch
    pt_mix = parcours_toutes_ligues(
        {"espn-100": {"id": "espn-100", "wikidata": {"qid": "Q100"}}, "fm-100": {"id": "fm-100", "wikidata": {"qid": "Q200"}},
         "fm-517894": {"id": "fm-517894", "wikidata": {"qid": "Q517"}}},
        {"fl1": {"ligue": "fl1", "nom": "Ligue 1", "saisons": {"2024-25": {"source": "ESPN", "rows": [{"rang": 4, "espn_id": "100", "pts": 61}]}}},
         "egy": hist_fm},
        cache_fm, ["fl1", "egy"],
    )
    assert pt_mix["espn-100"] == [{"ligue": "fl1", "nom": "Ligue 1", "saisons": [["2024-25", 4, 1, 61]]}], pt_mix
    assert pt_mix["fm-100"] == [{"ligue": "egy", "nom": "Premier League", "saisons": [["2025-26", 2, 2, 50]]}], pt_mix
    assert pt_mix["fm-517894"] == [{"ligue": "egy", "nom": "Premier League", "saisons": [["2020-21", 3, 1, 52], ["2025-26", 1, 2, 55]]}], pt_mix

    # identité : une ligne Wikipédia qui porte espn_id / fm_id se résout comme une ligne ESPN / FotMob (quelle que soit la source)
    fic = {"169": {"id": "espn-169", "nom": "Rennes"}, "fm-7": {"id": "fm-7"}, "espn-9": {"id": "espn-9"}, "9": {"id": "fm-9"}}
    assert _resoudre_cid_ligne({"espn_id": "169"}, "Wikipédia FR", fic) == "169" and _resoudre_cid_ligne({"espn_id": "169"}, "ESPN", fic) == "169"
    assert _resoudre_cid_ligne({"fm_id": "7"}, "Wikipédia EN", fic) == "fm-7" and _resoudre_cid_ligne({"espn_id": "9"}, "Wikipédia FR", fic) == "espn-9"
    assert _resoudre_cid_ligne({"espn_id": "999"}, "ESPN", fic) is None and _resoudre_cid_ligne({"club_wiki": "X"}, "Wikipédia FR", fic) is None
    assert _resoudre_cid_ligne({"fm_id": "9"}, "Wikipédia FR", {"9": {"id": "espn-9"}}) is None      # clé brute d'une AUTRE source : jamais confondue
    # ligne sans identifiant ni article : identité prouvée `cle` (alias validé, élément commun…) ; une clé Wikidata ou de nom ne désigne pas une fiche
    assert _resoudre_cid_ligne({"cle": "espn-169"}, "Wikipédia FR", fic) == "169" and _resoudre_cid_ligne({"cle": "fm-9"}, "Wikipédia FR", fic) == "9"
    assert _resoudre_cid_ligne({"cle": "Q169"}, "Wikipédia FR", fic) is None and _resoudre_cid_ligne({"cle": "nom:Rennes"}, "ESPN", fic) is None
    assert _resoudre_cid_ligne({"cle": "espn-9"}, "Wikipédia FR", {"9": {"id": "fm-9"}}) is None
    # éléments Wikidata PROUVÉS par les historiques (ligues hors journees_wiki.PAGES) : identifiant de source + article, élément unique des deux côtés
    cp = {"fr|Al-Hilal FC": {"qid": "Q1"}, "fr|Al Hilal SFC": {"qid": "Q1"}, "fr|Nasr": {"qid": "Q2"}, "fr|Ville": {"qid": "Q3"}, "fr|Deux": {"qid": "Q4"}}
    h_pr = {"ksa": {"saisons": {"2010-11": {"source": "Wikipédia FR", "rows": [
        {"rang": 1, "club": "Al Hilal", "club_wiki": "Al-Hilal FC", "espn_id": "929"}, {"rang": 2, "club": "Nasr", "club_wiki": "Nasr", "espn_id": "817"},
        {"rang": 3, "club": "V1", "club_wiki": "Ville", "espn_id": "1"}, {"rang": 4, "club": "V2", "club_wiki": "Ville", "espn_id": "2"},
        {"rang": 5, "club": "D", "club_wiki": "Deux", "espn_id": "5"}]},
        "2011-12": {"source": "Wikipédia FR", "rows": [{"rang": 1, "club": "Al Hilal", "club_wiki": "Al Hilal SFC", "espn_id": "929"},
                                                        {"rang": 2, "club": "D'", "club_wiki": "Deux", "espn_id": "6"}]}}}}
    ok, conflits = qids_prouves(h_pr, cp)
    assert ok["espn-929"]["qid"] == "Q1" and ok["espn-817"]["qid"] == "Q2" and "espn-1" not in ok and "espn-2" not in ok, ok     # élément porté par 2 lignes d'un tableau : aucune preuve
    assert "espn-5" not in ok and "espn-6" not in ok and any("Q4" in c for c in conflits), conflits                            # un élément, deux identifiants : aucune preuve
    prouves = {"espn-929": "Q1"}
    fx_ksa = {"929": {"id": "espn-929", "nom": "Al Hilal"}}
    lk = parcours_championnat(fx_ksa, h_pr["ksa"], dict(cp), "2026-12-22T00:00:00Z", prouves=prouves, get=lambda u: None)   # `get` simulé : le test ne doit JAMAIS appeler Wikipédia
    assert lk == {"Al-Hilal FC": "espn-929", "Al Hilal SFC": "espn-929"} and fx_ksa["929"]["championnat_hist"]["saisons"][0][0] == "2010-11", (lk, fx_ksa)
    assert parcours_championnat({"929": {"id": "espn-929"}}, h_pr["ksa"], dict(cp), "2026-12-22T00:00:00Z", get=lambda u: None) == {"Al-Hilal FC": "espn-929", "Al Hilal SFC": "espn-929"}   # l'identifiant seul relie les lignes qui le portent
    # historiques
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        appels = []

        def coll(ids, depuis, dossier, cache, refaire):
            appels.append(ids[0])
            os.makedirs(dossier, exist_ok=True)
            with open(os.path.join(dossier, ids[0] + ".json"), "w") as fh:
                json.dump({"maj": "2026-11-25T00:00:00Z", "ed": []}, fh)
            return 0
        fs = [{"wikidata": {"uefa_id": "9"}}, {"uefa_id": "52747"}, {"wikidata": {}}]
        assert historiques(fs, d, {"52747"}, collecter=coll, aujourdhui=date(2026, 11, 25)) == 1 and appels == ["9"]
        assert fs[0]["histoire"] == {"uefa_id": "9", "ou": "donnees", "fichier": "championnats/clubs/historique/9.json"}
        assert fs[1]["histoire"]["ou"] == "coupes" and "histoire" not in fs[2]
        assert historiques(fs, d, {"52747"}, collecter=coll, aujourdhui=date(2026, 12, 1)) == 0 and appels == ["9"]   # fichier récent
    print("[OK] encyclo_ligues : tests passés")


if __name__ == "__main__":
    if "--test" in sys.argv:
        _test()
