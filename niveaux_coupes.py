#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Niveau (ligue) de chaque équipe des coupes nationales : « N2 », « R3 », « L2 »… sans la région. Demande du propriétaire du 11/12/2026.

ESPN ne donne pas le niveau. Source : la page Wikipédia FR de l'édition (« Coupe de France de football 2026-2027 »), lue en wikitexte brut
(`?action=raw` ; l'API `w/api.php` répond souvent HTTP 429). Chaque rencontre est un modèle `{{Feuille de match | date = … | équipe 1 =
[[Article|Nom]] <small>(N2)</small> | équipe 2 = … | score = 0 - 1 …}}` ; seul le code du niveau est gardé (motif strict `CODE_NIVEAU`) :
« R1 La Réunion » -> R1, « Tahiti » / « Super Ligue » / « Mayotte » / un nombre -> aucun niveau (jamais deviné).

Rapprochement avec les matchs ESPN des fichiers de jour ET du `programme.json` de l'édition : même jour (heure de Paris, à un jour près :
matchs ultramarins) ET (les deux noms concordent OU un nom concorde + score identique), UN SEUL candidat. Sinon aucun niveau. Les clubs de
Ligue 1 / Ligue 2 reconnus par leur identifiant ESPN (`coupes/clubs_pro.json`) gardent « L1 » / « L2 » d'ESPN (`niveau_source: "ESPN"`) ;
les autres portent `niveau_source: "Wikipédia"` (CC BY-SA). Un niveau déjà écrit n'est jamais effacé (échec de lecture = rien ne change).

    python coupes_nationales.py --niveaux --donnees DIR [--coupes cdf]    # complète les fichiers déjà publiés, sans appeler ESPN
    python niveaux_coupes.py --test        # aussi appelé par `python coupes_nationales.py --test`
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import espn

UA = "coupes-europe/1.0 (dashboard personnel ; https://github.com/Camelbaggy/coupes-europe)"
PAUSE_S = 2.0
CODE_NIVEAU = re.compile(r"^(L[1-3]|N[1-3]|R[1-9]|D[1-9])\b")
SOURCE_WIKI = "Wikipédia"
SOURCE_ESPN = "ESPN"
PAGES_NIVEAUX: Dict[str, Callable[[str], str]] = {
    "cdf": lambda ed: "Coupe de France de football {}-{}".format(ed[:4], int(ed[:4]) + 1),
}
# mots courants des noms de clubs français : jamais une preuve de concordance (« Football Club de Nantes » / « Football Club de Metz »)
GENERIQUES = {"football", "association", "sportive", "sportif", "sportifs", "union", "olympique", "athletic", "athletique", "racing",
              "etoile", "jeunesse", "avenir", "entente", "stade", "saint", "sainte", "saints", "des", "les", "sud", "nord", "ouest",
              "est", "omnisports", "culturelle", "municipale", "amicale", "americaine", "section", "foot", "ball"}
FICHIER_LU = os.path.join("coupes", "niveaux_lu.json")


# ------------------------------------------------------------------------------
# Lecture de la page (wikitexte brut)
# ------------------------------------------------------------------------------
def lire_wikitexte(titre: str, essais: int = 3) -> Optional[str]:
    """Wikitexte brut de la page FR (`?action=raw`) ; None en cas d'échec (journal [WARN]). Politesse : pause, Retry-After respecté."""
    url = "https://fr.wikipedia.org/wiki/" + urllib.parse.quote(titre.replace(" ", "_"), safe="_") + "?action=raw"
    for i in range(essais):
        time.sleep(PAUSE_S)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                print(f"[WARN] Wikipédia : page « {titre} » introuvable")
                return None
            attente = int(e.headers.get("Retry-After") or 0) if e.code == 429 else 0
            print(f"[WARN] Wikipédia HTTP {e.code} (« {titre} ») ; nouvel essai dans {max(attente, 5 * (i + 1))} s")
            time.sleep(min(max(attente, 5 * (i + 1)), 60))
        except Exception as e:
            print(f"[WARN] Wikipédia injoignable (« {titre} ») : {e}")
            time.sleep(5 * (i + 1))
    return None


# ------------------------------------------------------------------------------
# Analyse du wikitexte
# ------------------------------------------------------------------------------
def blocs_feuilles(texte: str) -> List[str]:
    """Contenus (entre les accolades) de chaque `{{Feuille de match …}}`, en suivant l'imbrication des modèles."""
    out, i = [], 0
    while True:
        i = texte.find("{{Feuille de match", i)
        if i < 0:
            return out
        prof, j = 0, i
        while j < len(texte):
            if texte.startswith("{{", j):
                prof += 1
                j += 2
            elif texte.startswith("}}", j):
                prof -= 1
                j += 2
                if prof == 0:
                    break
            else:
                j += 1
        if prof != 0:
            return out          # modèle jamais refermé : on s'arrête, rien n'est deviné
        out.append(texte[i + 2:j - 2])
        i = j


def champs(bloc: str) -> Dict[str, str]:
    """{nom: valeur} des paramètres du modèle (séparateur « | » de premier niveau : ni dans [[ ]] ni dans un modèle imbriqué)."""
    morceaux, cur, pm, pl, i = [], [], 0, 0, 0
    while i < len(bloc):
        c2 = bloc[i:i + 2]
        if c2 == "{{":
            pm += 1
            cur.append(c2)
            i += 2
        elif c2 == "}}":
            pm -= 1
            cur.append(c2)
            i += 2
        elif c2 == "[[":
            pl += 1
            cur.append(c2)
            i += 2
        elif c2 == "]]":
            pl -= 1
            cur.append(c2)
            i += 2
        elif bloc[i] == "|" and pm == 0 and pl == 0:
            morceaux.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(bloc[i])
            i += 1
    morceaux.append("".join(cur))
    out: Dict[str, str] = {}
    for p in morceaux[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def code_niveau(texte: str) -> Optional[str]:
    """Code d'un libellé de niveau (« R1 La Réunion » -> R1) ; None si ce n'est pas un niveau (Tahiti, Super Ligue, un nombre…)."""
    m = CODE_NIVEAU.match((texte or "").strip())
    return m.group(1) if m else None


def lire_equipe(valeur: str) -> Optional[Dict[str, Any]]:
    """`'''[[Article|Nom]] <small>(N2)</small>'''` -> {noms: [libellé affiché, titre d'article], niveau}. None sans nom lisible."""
    v = (valeur or "").replace("'''", "").replace("''", "")
    niveau = None
    m = re.search(r"<small>\((.*?)\)</small>", v, re.S)
    if m:
        niveau = code_niveau(re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", m.group(1)))
        v = v[:m.start()] + v[m.end():]
    noms: List[str] = []
    for lien in re.finditer(r"\[\[([^\]|#]+)(?:\|([^\]]*))?\]\]", v):
        for n in (lien.group(2), lien.group(1)):
            n = (n or "").strip()
            if n and n not in noms:
                noms.append(n)
    if not noms:
        brut = re.sub(r"<[^>]+>|\{\{.*?\}\}", "", v).strip()
        if brut:
            noms = [brut]
    return {"noms": noms, "niveau": niveau} if noms else None


def lire_date(valeur: str) -> Optional[str]:
    m = re.search(r"\{\{[Dd]ate\|(\d{1,2})\|(\d{1,2})\|(\d{4})", valeur or "")
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    except ValueError:
        return None


def lire_score(valeur: str) -> Optional[List[int]]:
    m = re.match(r"^\s*(\d+)\s*[-–]\s*(\d+)\s*$", valeur or "")
    return [int(m.group(1)), int(m.group(2))] if m else None


def analyser(texte: str) -> List[Dict[str, Any]]:
    """[{date, eq1: [noms], niv1, eq2: [noms], niv2, score}] de chaque rencontre lisible (date ET deux équipes)."""
    out = []
    for b in blocs_feuilles(texte):
        c = champs(b)
        d, e1, e2 = lire_date(c.get("date", "")), lire_equipe(c.get("équipe 1", "")), lire_equipe(c.get("équipe 2", ""))
        if not d or not e1 or not e2:
            continue
        out.append({"date": d, "eq1": e1["noms"], "niv1": e1["niveau"], "eq2": e2["noms"], "niv2": e2["niveau"],
                    "score": lire_score(c.get("score", ""))})
    return out


# ------------------------------------------------------------------------------
# Rapprochement
# ------------------------------------------------------------------------------
def _mots(noms: List[str]) -> set:
    return espn._words(*noms) - GENERIQUES


def concordent(noms_a: List[str], noms_b: List[str]) -> bool:
    """Un mot distinctif commun (normalisation d'espn.py, moins les mots courants des noms de clubs), ou noms normalisés identiques."""
    if _mots(noms_a) & _mots(noms_b):
        return True
    return bool({espn._norm(n) for n in noms_a if n} & {espn._norm(n) for n in noms_b if n})


def _noms_espn(t: Dict[str, Any]) -> List[str]:
    return [n for n in (t.get("name"), t.get("official_name")) if n]


def _ecart_jours(a: str, b: str) -> int:
    try:
        return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
    except ValueError:
        return 99


def rapprocher(m: Dict[str, Any], rencontres: List[Dict[str, Any]]) -> Optional[Tuple[Dict[str, Any], bool]]:
    """(rencontre Wikipédia, inversée) pour un match ESPN {date, home_team, away_team, [score]} ; None si aucun candidat OU plusieurs.
    Niveau fort : les deux noms concordent. Niveau faible (seulement si aucun fort) : un nom concorde ET score identique."""
    jour = m.get("date") or ""
    h, a = _noms_espn(m["home_team"]), _noms_espn(m["away_team"])
    sh, sa = (m["home_team"] or {}).get("score"), (m["away_team"] or {}).get("score")
    score = [sh, sa] if isinstance(sh, int) and isinstance(sa, int) else None
    forts, faibles = [], []
    for r in rencontres:
        if _ecart_jours(jour, r["date"]) > 1:
            continue
        for inv in (False, True):
            r1, r2 = (r["eq2"], r["eq1"]) if inv else (r["eq1"], r["eq2"])
            s = (r["score"][::-1] if inv else r["score"]) if r.get("score") else None
            c1, c2 = concordent(h, r1), concordent(a, r2)
            if c1 and c2:
                forts.append((r, inv))
            elif (c1 or c2) and score and s and score == s:
                faibles.append((r, inv))
    for liste in (forts, faibles):
        if len(liste) == 1:
            return liste[0]
        if liste:
            return None      # ambigu : plusieurs candidats (ou un même match rapproché dans les deux sens) = rien
    return None


# ------------------------------------------------------------------------------
# Écriture dans les fichiers publiés
# ------------------------------------------------------------------------------
def _poser(equipe: Dict[str, Any], niveau: Optional[str], source: str, pro: Dict[str, str]) -> bool:
    """Pose niveau + niveau_source sur une équipe ; renvoie vrai si l'équipe en porte un après l'appel. L1 / L2 d'ESPN (identifiant) priment."""
    n_pro = pro.get(str(equipe.get("espn_id") or ""))
    if n_pro:
        if niveau and niveau != n_pro:
            print(f"[WARN] niveaux : {equipe.get('name')} est {n_pro} pour ESPN et {niveau} pour Wikipédia ; ESPN gardé")
        niveau, source = n_pro, SOURCE_ESPN
    if niveau:
        equipe["niveau"], equipe["niveau_source"] = niveau, source
        return True
    if equipe.get("niveau"):                      # déjà écrit : jamais effacé
        equipe.setdefault("niveau_source", SOURCE_ESPN if equipe["niveau"] in ("L1", "L2") else SOURCE_WIKI)
        return True
    return False


def enrichir_matchs(matchs: List[Dict[str, Any]], rencontres: List[Dict[str, Any]], pro: Dict[str, str],
                    non_rapproches: Optional[List[str]] = None, jour: str = "") -> bool:
    """Ajoute `niveau` / `niveau_source` aux équipes des matchs (format fichier de jour ou programme). Renvoie vrai si quelque chose a changé."""
    avant = json.dumps(matchs, sort_keys=True, ensure_ascii=False)
    for m in matchs:
        ht, at = m["home_team"], m["away_team"]
        mm = {"date": m.get("date") or jour, "home_team": ht, "away_team": at}
        r = rapprocher(mm, rencontres) if rencontres else None
        if r:
            rencontre, inv = r
            n1, n2 = (rencontre["niv2"], rencontre["niv1"]) if inv else (rencontre["niv1"], rencontre["niv2"])
            _poser(ht, n1, SOURCE_WIKI, pro)
            _poser(at, n2, SOURCE_WIKI, pro)
        else:
            _poser(ht, None, SOURCE_WIKI, pro)
            _poser(at, None, SOURCE_WIKI, pro)
            if non_rapproches is not None:
                non_rapproches.append(f"{m.get('date') or jour} {ht.get('name')} - {at.get('name')} (ESPN)")
    return json.dumps(matchs, sort_keys=True, ensure_ascii=False) != avant


def _lire_json(chemin: str) -> Optional[Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _ecrire(chemin: str, obj: Any) -> bool:
    ancien = _lire_json(chemin)
    if ancien == obj:
        return False
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, chemin)
    return True


def rencontres_edition(donnees: str, cle: str, edition: str, aujourdhui: str, derniere: bool,
                       lecture: Optional[Callable[[str], Optional[str]]] = None) -> Optional[List[Dict[str, Any]]]:
    """Rencontres de l'édition d'après Wikipédia : une lecture par jour (marqueur `coupes/niveaux_lu.json`), l'édition la plus récente
    seulement (une édition passée n'est relue que si elle n'a aucune copie). Échec de lecture : copie précédente (`niveaux.json`) ou None."""
    dossier = os.path.join(donnees, "coupes", cle, edition)
    chemin = os.path.join(dossier, "niveaux.json")
    copie = _lire_json(chemin)
    lu = _lire_json(os.path.join(donnees, FICHIER_LU)) or {}
    cle_lu = f"{cle}/{edition}"
    if copie and (lu.get(cle_lu) == aujourdhui or not derniere):
        return copie.get("rencontres") or []
    titre = PAGES_NIVEAUX[cle](edition)
    texte = (lecture or lire_wikitexte)(titre)
    if not texte:
        print(f"[WARN] niveaux {cle} {edition} : page « {titre} » illisible ; " + ("copie précédente utilisée" if copie else "aucun niveau ajouté"))
        return (copie or {}).get("rencontres") if copie else None
    rencontres = analyser(texte)
    if not rencontres:
        print(f"[WARN] niveaux {cle} {edition} : aucune rencontre lisible dans « {titre} » ; copie précédente conservée")
        return (copie or {}).get("rencontres") if copie else None
    _ecrire(chemin, {"source": SOURCE_WIKI, "licence": "CC BY-SA 4.0", "titre": titre, "edition": edition, "rencontres": rencontres})
    lu[cle_lu] = aujourdhui
    _ecrire(os.path.join(donnees, FICHIER_LU), lu)
    return rencontres


def completer(donnees: str, cles: Optional[List[str]] = None, maintenant: Optional[datetime] = None,
              lecture: Optional[Callable[[str], Optional[str]]] = None, pro: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Complète les fichiers de jour et le programme de chaque édition présente dans `donnees` ; idempotent, jamais bloquant.
    Retourne {cle: {edition: {equipes, renseignees, matchs, non_rapproches[]}}}."""
    maintenant = maintenant or datetime.now(timezone.utc)
    bilan: Dict[str, Any] = {}
    for cle in [c for c in (cles or list(PAGES_NIVEAUX)) if c in PAGES_NIVEAUX]:
        try:
            base = os.path.join(donnees, "coupes", cle)
            eds = sorted((d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d))), reverse=True) if os.path.isdir(base) else []
            for k, ed in enumerate(eds):
                bilan.setdefault(cle, {})[ed] = _completer_edition(donnees, cle, ed, maintenant, k == 0, lecture, pro)
        except Exception as e:     # complément : rien ne doit arrêter la collecte
            print(f"[WARN] niveaux {cle} en erreur : {e}")
    return bilan


def _pro_publie(donnees: str) -> Dict[str, str]:
    c = _lire_json(os.path.join(donnees, "coupes", "clubs_pro.json")) or {}
    return {i: n for n, ids in (("L1", c.get("fl1") or []), ("L2", c.get("fl2") or [])) for i in ids}


def _completer_edition(donnees: str, cle: str, ed: str, maintenant: datetime, derniere: bool,
                       lecture: Optional[Callable[[str], Optional[str]]], pro: Optional[Dict[str, str]]) -> Dict[str, Any]:
    dossier = os.path.join(donnees, "coupes", cle, ed)
    pro = _pro_publie(donnees) if pro is None else pro
    rencontres = rencontres_edition(donnees, cle, ed, maintenant.date().isoformat(), derniere, lecture)
    non: List[str] = []
    equipes: Dict[str, bool] = {}
    nb_matchs = 0
    fichiers = [f for f in sorted(os.listdir(dossier)) if re.match(r"^\d{4}-\d{2}-\d{2}\.json$", f)] if os.path.isdir(dossier) else []
    for f in fichiers + ["programme.json"]:
        chemin = os.path.join(dossier, f)
        data = _lire_json(chemin)
        if not data:
            continue
        if f == "programme.json":
            matchs = data.get("matchs") or []
            jour = ""
        else:
            matchs = ((data.get("competitions") or {}).get(cle) or {}).get("matches") or []
            jour = f[:10]
        if not matchs:
            continue
        # sans lecture de la page : seuls L1 / L2 d'ESPN (identifiant) et les niveaux déjà écrits comptent
        enrichir_matchs(matchs, rencontres or [], pro, non if rencontres else None, jour)
        nb_matchs += len(matchs)
        for m in matchs:
            for t in (m["home_team"], m["away_team"]):
                equipes[str(t.get("espn_id") or t.get("name"))] = equipes.get(str(t.get("espn_id") or t.get("name")), False) or bool(t.get("niveau"))
        _ecrire(chemin, data)
    renseignees = sum(1 for v in equipes.values() if v)
    print(f"[NIVEAUX] {cle} {ed} : {renseignees}/{len(equipes)} équipes renseignées, {len(non)} matchs non rapprochés")
    for x in non:
        print(f"[NIVEAUX]   non rapproché : {x}")
    return {"equipes": len(equipes), "renseignees": renseignees, "matchs": nb_matchs, "non_rapproches": non,
            "rencontres": len(rencontres or [])}


# ------------------------------------------------------------------------------
# Tests (sans réseau ; wikitexte réel allégé et matchs ESPN réels : tools/fixtures/coupes_nationales/niveaux_*)
# ------------------------------------------------------------------------------
def _test() -> None:
    import copy
    import tempfile
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "coupes_nationales")
    with open(os.path.join(base, "niveaux_wiki.wiki"), encoding="utf-8") as f:
        wiki = f.read()
    with open(os.path.join(base, "niveaux_espn.json"), encoding="utf-8") as f:
        esp = json.load(f)
    # --- codes de niveau : motif strict, le reste n'est pas un niveau
    for brut, att in [("R1 La Réunion", "R1"), ("R1 Mayotte", "R1"), ("N2", "N2"), ("L3", "L3"), ("D2", "D2"), ("R4", "R4"),
                      ("Tahiti", None), ("Super Ligue", None), ("Mayotte", None), ("Ligue 1 Tahiti", None), ("9", None),
                      ("voir tableau ci-dessous", None), ("", None), ("R0", None)]:
        assert code_niveau(brut) == att, (brut, code_niveau(brut))
    assert code_niveau("L4") is None and code_niveau("NR1") is None
    # --- analyse du wikitexte
    r = analyser(wiki)
    assert len(r) == 10, len(r)           # la rencontre « samedi 15 mai 2027 » (date illisible) est ignorée, jamais devinée
    par = {(x["date"], x["eq1"][0]): x for x in r}
    b = par[("2026-11-04", "SC Baie-Mahault")]
    assert (b["niv1"], b["niv2"], b["score"]) == ("R1", "R1", [0, 1])               # lien [[Championnat de Guadeloupe|R1]], vainqueur en gras
    assert b["eq2"] == ["Siroco Les Abymes", "Association sportive et culturelle Siroco Les Abymes"]
    t = par[("2026-11-14", "AS Tefana")]
    assert t["niv1"] is None and t["niv2"] == "L3"                                  # « Tahiti » n'est pas un niveau
    assert par[("2026-11-14", "Le Puy-en-Velay FC")]["niv2"] is None               # « Mayotte »
    assert par[("2026-12-19", "Montpellier HSC")]["niv2"] == "R1" and par[("2026-12-19", "Montpellier HSC")]["score"] is None   # « R1 La Réunion », score vide
    assert lire_date("{{Date|18|12|2026}}") == "2026-12-18" and lire_date("samedi 15 mai 2027") is None and lire_date("{{Date|31|2|2026}}") is None
    assert champs("Feuille de match | a = [[X|Y]] <small>(N2)</small> | b = {{Date|1|2|2026}}") == {"a": "[[X|Y]] <small>(N2)</small>", "b": "{{Date|1|2|2026}}"}
    # --- concordance de noms : mots courants écartés, les deux formes (libellé, article) comparées
    assert concordent(["Sag Cestas"], ["SAG Cestas", "Sport athlétique Gazinet-Cestas"])
    assert concordent(["Siroco Les Abymes"], ["Siroco Les Abymes", "Association sportive et culturelle Siroco Les Abymes"])
    assert not concordent(["FC Nantes"], ["Football Club de Metz"]) and not concordent(["Stade Pontivy"], ["Stade plabennécois"])
    assert not concordent(["Bayonne"], ["Aviron bayonnais FC"])     # gentilé : douteux = pas de rapprochement
    # --- rapprochement et écriture dans des copies des fichiers
    pro = esp["pro"]
    jours = copy.deepcopy(esp["jours"])
    non: List[str] = []
    for j, ms in jours.items():
        enrichir_matchs(ms, r, pro, non, j)
    niv = lambda m_, c: (m_[c].get("niveau"), m_[c].get("niveau_source"))
    assert niv(jours["2026-11-04"][0], "home_team") == ("R1", "Wikipédia") and niv(jours["2026-11-04"][0], "away_team") == ("R1", "Wikipédia")
    assert niv(jours["2026-11-14"][0], "home_team") == ("N2", "Wikipédia") and niv(jours["2026-11-14"][0], "away_team") == ("N1", "Wikipédia")
    assert niv(jours["2026-11-14"][1], "home_team") == ("L3", "Wikipédia") and "niveau" not in jours["2026-11-14"][1]["away_team"]   # Mayotte : rien
    assert niv(jours["2026-11-15"][0], "away_team") == ("L3", "Wikipédia") and "niveau" not in jours["2026-11-15"][0]["home_team"]   # date wiki à -1 jour ; Tahiti : rien
    assert niv(jours["2026-11-28"][0], "away_team") == ("L2", "ESPN") and niv(jours["2026-11-28"][0], "home_team") == ("N1", "Wikipédia")   # L2 : identifiant ESPN
    assert all("niveau" not in x for x in (jours["2026-11-15"][1]["home_team"], jours["2026-11-15"][1]["away_team"]))
    assert non == ["2026-11-15 Stade Pontivy - Plabennec (ESPN)"], non
    prog = copy.deepcopy(esp["programme"])
    non = []
    assert enrichir_matchs(prog, r, pro, non)
    assert niv(prog[0], "away_team") == ("R1", "Wikipédia") and niv(prog[0], "home_team") == ("L2", "Wikipédia")
    assert niv(prog[1], "away_team") == ("L1", "ESPN") and "niveau" not in prog[1]["home_team"] and len(non) == 1   # Bayonne / « bayonnais » : non rapproché
    assert not enrichir_matchs(prog, r, pro)                          # idempotent
    # un niveau déjà écrit n'est jamais effacé (page illisible, match non rapproché)
    enrichir_matchs(prog, [], {}, None)
    assert niv(prog[0], "away_team") == ("R1", "Wikipédia")
    # un nom concordant + score identique suffit (l'autre nom diffère) ; sans score, un seul nom ne suffit pas
    faible = {"date": "2026-11-14", "home_team": {"name": "Cestas", "official_name": "Sag Cestas", "score": 0},
              "away_team": {"name": "Bayonne", "official_name": "Bayonne", "score": 1}}
    assert rapprocher(faible, r) is not None
    faible["away_team"]["score"] = 3
    assert rapprocher(faible, r) is None
    # ambiguïté : deux rencontres candidates = rien ; domicile / extérieur inversé géré ; jour à plus d'un jour d'écart = rien
    doublon = r + [dict(r[0], date="2026-11-05")]
    m0 = jours["2026-11-04"][0]
    assert rapprocher(m0, doublon) is None and rapprocher(m0, r)[1] is False
    inv = dict(m0, home_team=m0["away_team"], away_team=m0["home_team"])
    assert rapprocher(inv, r)[1] is True
    assert rapprocher(dict(m0, date="2026-11-07"), r) is None
    # --- bout en bout sur un dossier temporaire : lecture simulée, cache d'un jour, panne = rien ne change
    d = tempfile.mkdtemp()
    ed = os.path.join(d, "coupes", "cdf", "2026-27")
    os.makedirs(ed)
    ecrit = {"competitions": {"cdf": {"matches": copy.deepcopy(esp["jours"]["2026-11-14"])}}}
    _ecrire(os.path.join(ed, "2026-11-14.json"), ecrit)
    _ecrire(os.path.join(ed, "programme.json"), {"matchs": copy.deepcopy(esp["programme"])})
    _ecrire(os.path.join(d, "coupes", "clubs_pro.json"), {"fl1": ["7868"], "fl2": ["3267"]})
    lectures = []
    def lecture(titre):
        lectures.append(titre)
        return wiki
    u = timezone.utc
    b1 = completer(d, ["cdf"], datetime(2026, 12, 11, 8, tzinfo=u), lecture)["cdf"]["2026-27"]
    assert lectures == ["Coupe de France de football 2026-2027"]
    assert (b1["equipes"], b1["renseignees"], len(b1["non_rapproches"])) == (7, 6, 1), b1   # Diables Noirs (Mayotte) : aucun niveau
    j = _lire_json(os.path.join(ed, "2026-11-14.json"))["competitions"]["cdf"]["matches"][0]
    assert j["home_team"]["niveau"] == "N2" and j["away_team"]["niveau_source"] == "Wikipédia"
    mtime = os.path.getmtime(os.path.join(ed, "2026-11-14.json"))
    completer(d, ["cdf"], datetime(2026, 12, 11, 20, tzinfo=u), lambda t_: 1 / 0)   # même jour : relu depuis la copie, aucune requête
    assert len(lectures) == 1 and os.path.getmtime(os.path.join(ed, "2026-11-14.json")) == mtime
    completer(d, ["cdf"], datetime(2026, 12, 12, 8, tzinfo=u), lambda t_: None)       # lendemain, Wikipédia en panne : copie gardée, rien d'effacé
    j = _lire_json(os.path.join(ed, "2026-11-14.json"))["competitions"]["cdf"]["matches"][0]
    assert j["home_team"]["niveau"] == "N2"
    # carry-forward d'une collecte qui refait un match
    import coupes_nationales as cn
    nouveau = [{"espn_id": "134082", "home_team": {"espn_id": "134082"}, "away_team": {"espn_id": "7733"}}]
    cn.reporter_niveaux([{"espn_id": "134082", "home_team": {"espn_id": "134082", "niveau": "N2"},
                          "away_team": {"espn_id": "7733", "niveau": "N1", "niveau_source": "Wikipédia"}}], nouveau)
    assert nouveau[0]["home_team"] == {"espn_id": "134082", "niveau": "N2", "niveau_source": "Wikipédia"} and nouveau[0]["away_team"]["niveau"] == "N1"
    print("[OK] niveaux_coupes : analyse, codes ignorés, rapprochement, ambiguïté, cache, panne : tous les tests passent")


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        _test()
