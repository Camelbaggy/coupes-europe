#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Effectifs FotMob pour retrouver la photo des joueurs de championnats lus sur ESPN (`photos_joueurs.py`, étape « effectifs FotMob »).

Principe : un joueur d'un championnat ESPN n'a pas d'identifiant FotMob. Pour les championnats qui ont une page FotMob (`ligues.LIGUES[..]["fm_id"]`
ou `FM_SUPPL`, contrôlée sur la page elle-même) on lit, sans jamais appeler `/api/*` :
  1. `www.fotmob.com/leagues/<id>/table/x` (UNE page par championnat) : équipes, résultats ;
  2. `www.fotmob.com/teams/<id>/squad/x` (une page par équipe, ~1,6 Mo) : membres (id, nom, naissance, numéro).
Aucune valeur n'est devinée : un joueur n'est relié que si UN SEUL candidat satisfait l'une des règles ci-dessous et si rien ne se contredit.

Rapprochement des CLUBS (ESPN -> FotMob) : par les RÉSULTATS (mêmes matchs : même jour de Paris, même lieu, même score, au moins 3 matchs et au moins
80 % des matchs joués de l'un des deux, une seule équipe candidate, deux clubs n'obtiennent jamais la même équipe) ; à défaut seulement, par des
noms concordants (`espn._noms_concordent`) avec une seule équipe FotMob non réclamée possible.

Rapprochement des JOUEURS (deux règles, JAMAIS une seule du numéro + un mot) :
  A. date de naissance EXACTE (les deux connues) + au moins un mot distinctif commun du nom, candidat unique dans les effectifs lus du championnat ;
  B. même club (club relié ci-dessus) + même numéro + au moins DEUX mots distinctifs communs, candidat unique dans l'effectif ; naissances connues
     des deux côtés et différentes = refus.
Refus aussi si A et B désignent deux membres différents, ou si deux de nos joueurs réclament le même membre FotMob.
La naissance FotMob d'une règle B peut combler une naissance absente (jamais écraser une naissance connue).

Cache `championnats/photos/fm_effectifs.json` : effectifs relus au plus tous les 30 jours, reprise au passage suivant (budget en secondes).
Politesse : User-Agent « coupes-europe/1.0 (dashboard personnel) », une requête par seconde au plus sur www.fotmob.com, redirections suivies.
"""

import argparse
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import encyclo_joueurs
import espn

try:
    from zoneinfo import ZoneInfo
    _PARIS = ZoneInfo("Europe/Paris")
except Exception:  # pragma: no cover
    _PARIS = timezone(timedelta(hours=1))

UA = "coupes-europe/1.0 (dashboard personnel)"
FICHIER = "fm_effectifs.json"
JOURS_CACHE = 30
PAUSE_PAGE_S = 1.0
MAX_ERREURS_SUITES = 5
MIN_MATCHS_CLUB = 3
PART_MATCHS_CLUB = 0.8

# Championnats lus sur ESPN SANS `fm_id` dans `ligues.LIGUES` (ajouter un `fm_id` là-bas changerait d'autres traitements) : identifiants FotMob
# de `enrichir_matchs.COMPETITIONS` (déjà utilisés pour les stats) et des grands championnats. Chaque identifiant est CONTRÔLÉ sur la page de la
# ligue au moment de la lecture : `details.id` identique et `details.country` = pays attendu, sinon le championnat est ignoré.
FM_SUPPL: Dict[str, int] = {
    "fl2": 110, "nor": 59, "bel": 40, "tur": 71, "aut": 38, "gre": 135, "por": 61, "ned": 57,
    "fl1": 53, "pl": 47, "liga": 87, "sa": 55, "bl": 54,
}
# Particules : jamais un mot « distinctif ».
PARTICULES = {"de", "da", "do", "dos", "das", "del", "della", "di", "van", "von", "der", "den", "al", "el", "bin", "jr", "la", "le"}

REQUETES = {"pages": 0, "erreurs": 0}
_DERNIERE = [0.0]
_ERREURS = [0]


# ------------------------------------------------------------------------------
# E/S
# ------------------------------------------------------------------------------
def _lire_json(chemin: str) -> Dict[str, Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _ecrire(chemin: str, obj: Any) -> bool:
    texte = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    try:
        with open(chemin, encoding="utf-8") as f:
            if f.read() == texte:
                return False
    except Exception:
        pass
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    return True


def lire_page(url: str) -> Optional[Dict[str, Any]]:
    """`pageProps` d'une page SSR FotMob (`__NEXT_DATA__`), ou None. Jamais `/api/*`. Une requête par seconde au plus."""
    assert "/api/" not in url and url.startswith("https://www.fotmob.com/"), url
    if _ERREURS[0] >= MAX_ERREURS_SUITES:
        return None
    attente = PAUSE_PAGE_S - (time.monotonic() - _DERNIERE[0])
    if attente > 0:
        time.sleep(attente)
    _DERNIERE[0] = time.monotonic()
    REQUETES["pages"] += 1
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:   # urllib suit les redirections 301 / 302 / 307 / 308
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', raw.decode("utf-8", errors="replace"), re.S)
        pp = ((json.loads(m.group(1)) if m else {}).get("props") or {}).get("pageProps")
        if not isinstance(pp, dict):
            raise ValueError("pageProps absent")
    except urllib.error.HTTPError as e:
        REQUETES["erreurs"] += 1
        if e.code != 404:
            _ERREURS[0] += 1
        return None
    except Exception:
        REQUETES["erreurs"] += 1
        _ERREURS[0] += 1
        return None
    _ERREURS[0] = 0
    return pp


# ------------------------------------------------------------------------------
# Extraction (pures, testées sur des pages réelles allégées)
# ------------------------------------------------------------------------------
def _jour_paris(utc: str) -> str:
    s = (utc or "").strip()
    if not s:
        return ""
    try:
        d = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(_PARIS).date().isoformat()
    except ValueError:
        return ""


def _score(ev: Dict[str, Any]) -> Optional[Tuple[int, int]]:
    st = ev.get("status") or {}
    if not st.get("finished") or st.get("cancelled"):
        return None
    m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(st.get("scoreStr") or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def parser_ligue(pp: Dict[str, Any]) -> Dict[str, Any]:
    """`{details: {id, name, country}, equipes: {tid: nom}, resultats: {tid: [[date, dom (1/0), pour, contre], ...]}}`
    d'après la page `/leagues/<id>/table/x` (résultats terminés seulement, jour de Paris)."""
    det = pp.get("details") or {}
    equipes: Dict[str, str] = {}
    resultats: Dict[str, List[List[Any]]] = {}
    for ev in ((pp.get("fixtures") or {}).get("allMatches") or []):
        h, a = ev.get("home") or {}, ev.get("away") or {}
        hid, aid = str(h.get("id") or ""), str(a.get("id") or "")
        if not hid or not aid:
            continue
        equipes.setdefault(hid, str(h.get("name") or ""))
        equipes.setdefault(aid, str(a.get("name") or ""))
        sc = _score(ev)
        jour = _jour_paris(str((ev.get("status") or {}).get("utcTime") or ""))
        if sc is None or not jour:
            continue
        resultats.setdefault(hid, []).append([jour, 1, sc[0], sc[1]])
        resultats.setdefault(aid, []).append([jour, 0, sc[1], sc[0]])
    return {"details": {"id": det.get("id"), "name": str(det.get("name") or ""), "country": str(det.get("country") or "")},
            "equipes": equipes, "resultats": resultats}


def parser_effectif(pp: Dict[str, Any], tid: str) -> Optional[List[List[Any]]]:
    """Membres joueurs d'une page `/teams/<id>/squad/x` : `[[id, nom, naissance AAAA-MM-JJ ou '', numéro ou ''], ...]` (entraîneur exclu)."""
    fb = pp.get("fallback") or {}
    td = fb.get(f"team-{tid}")
    if not isinstance(td, dict):
        td = next((v for k, v in fb.items() if k.startswith("team-") and isinstance(v, dict)), None)
    if not isinstance(td, dict):
        td = pp
    groupes = (td.get("squad") or {}).get("squad")
    if not isinstance(groupes, list) or not groupes:
        return None
    out: List[List[Any]] = []
    for g in groupes:
        if str(g.get("title") or "").lower() not in ("keepers", "defenders", "midfielders", "attackers"):
            continue
        for m in g.get("members") or []:
            pid = str(m.get("id") or "").strip()
            nom = str(m.get("name") or "").strip()
            if not pid or not nom:
                continue
            dob = str(m.get("dateOfBirth") or "").strip()[:10]
            num = m.get("shirtNumber")
            out.append([pid, nom, dob if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dob) else "", str(num) if num not in (None, "") else ""])
    return out or None


# ------------------------------------------------------------------------------
# Rapprochements (purs)
# ------------------------------------------------------------------------------
def _num(v: Any) -> str:
    s = re.sub(r"\D+", "", str(v or ""))
    return str(int(s)) if s else ""


def distinctifs(a: str, b: str) -> Set[str]:
    """Mots communs aux deux noms, hors particules et mots de moins de 3 caractères."""
    return {m for m in set(encyclo_joueurs.mots(a)) & set(encyclo_joueurs.mots(b)) if len(m) >= 3 and m not in PARTICULES}


def relier_clubs(clubs: Dict[str, Dict[str, Any]], equipes: Dict[str, str], resultats: Dict[str, List[List[Any]]]
                 ) -> Tuple[Dict[str, str], Dict[str, str]]:
    """`clubs` = {id club: {nom, matchs: [[date, dom, pour, contre], ...]}} (nos matchs terminés). Retourne `({id club: id équipe FotMob}, {id club: preuve})`,
    preuve = `resultats` ou `noms`. Aucun rapprochement ambigu."""
    res: Dict[str, str] = {}
    preuve: Dict[str, str] = {}
    fm_sets = {tid: {tuple(r) for r in rs} for tid, rs in resultats.items()}
    meilleurs: Dict[str, Tuple[str, int]] = {}
    for cid, c in clubs.items():
        ours = {tuple(r) for r in c.get("matchs") or []}
        if not ours:
            continue
        sc = sorted(((len(ours & fs), tid) for tid, fs in fm_sets.items()), reverse=True)
        if not sc or sc[0][0] < MIN_MATCHS_CLUB:
            continue
        n, tid = sc[0]
        if n < PART_MATCHS_CLUB * min(len(ours), len(fm_sets[tid])):
            continue
        if len(sc) > 1 and sc[1][0] >= max(MIN_MATCHS_CLUB, 0.5 * n):
            continue                                             # deux équipes presque aussi concordantes : ambigu
        meilleurs[cid] = (tid, n)
    par_equipe: Dict[str, List[str]] = {}
    for cid, (tid, _) in meilleurs.items():
        par_equipe.setdefault(tid, []).append(cid)
    for tid, cids in par_equipe.items():
        if len(cids) == 1:
            res[cids[0]] = tid
            preuve[cids[0]] = "resultats"
    # Repli par les noms : seulement pour un club sans aucun résultat concordant, une seule équipe FotMob non réclamée possible
    reclamees = set(res.values())
    for cid, c in sorted(clubs.items()):
        if cid in res or cid in meilleurs:
            continue
        noms = [n for n in (c.get("nom"), c.get("nom_court")) if n]
        cand = [tid for tid, nom in equipes.items() if tid not in reclamees and nom and espn._noms_concordent(noms, [nom])]
        if len(cand) == 1:
            res[cid] = cand[0]
            preuve[cid] = "noms"
            reclamees.add(cand[0])
    return res, preuve


def relier_joueurs(nos: List[Dict[str, Any]], club_equipe: Dict[str, str], effectifs: Dict[str, List[List[Any]]]
                   ) -> Dict[str, Dict[str, str]]:
    """`nos` = nos joueurs SANS photo d'un championnat (`id`, `nom`, `naissance`, `clubs` [(id club, numéro)]) ; `effectifs` = {id équipe: membres}.
    Retourne `{id joueur: {fid, regle (A|B), dob}}` ; `dob` = naissance FotMob (vide si absente)."""
    tous: List[Tuple[str, List[Any]]] = [(tid, m) for tid, ms in effectifs.items() for m in ms]
    par_dob: Dict[str, List[Tuple[str, List[Any]]]] = {}
    for tid, m in tous:
        if m[2]:
            par_dob.setdefault(m[2], []).append((tid, m))
    choix: Dict[str, Dict[str, str]] = {}
    for x in nos:
        nom = x.get("nom") or ""
        nais = (x.get("naissance") or "")[:10]
        cand_a: Dict[str, List[Any]] = {}
        if len(nais) == 10:
            for tid, m in par_dob.get(nais, []):
                if distinctifs(nom, m[1]):
                    cand_a[m[0]] = m
        cand_b: Dict[str, List[Any]] = {}
        for cid, num in x.get("clubs") or []:
            tid = club_equipe.get(cid)
            n = _num(num)
            if not tid or not n:
                continue
            for m in effectifs.get(tid, []):
                if _num(m[3]) != n or len(distinctifs(nom, m[1])) < 2:
                    continue
                if len(nais) == 10 and m[2] and m[2] != nais:
                    continue                                       # naissances connues et différentes : refus
                cand_b[m[0]] = m
        a = list(cand_a.values()) if len(cand_a) == 1 else None
        b = list(cand_b.values()) if len(cand_b) == 1 else None
        if len(cand_a) > 1 or len(cand_b) > 1:
            continue                                               # plusieurs candidats : ambigu
        if a and b and a[0][0] != b[0][0]:
            continue                                               # les deux règles se contredisent
        m = a[0] if a else (b[0] if b else None)
        if m is None:
            continue
        choix[x["id"]] = {"fid": m[0], "regle": "A" if a else "B", "dob": m[2]}
    # Un même membre FotMob réclamé par deux de nos joueurs : aucun des deux
    par_membre: Dict[str, List[str]] = {}
    for pid, c in choix.items():
        par_membre.setdefault(c["fid"], []).append(pid)
    for fid, pids in par_membre.items():
        if len(pids) > 1:
            for pid in pids:
                choix.pop(pid, None)
    return choix


# ------------------------------------------------------------------------------
# Lecture (cache + budget) et orchestration
# ------------------------------------------------------------------------------
def ligues_fotmob() -> Dict[str, int]:
    """{ligue: id FotMob} des championnats lus sur ESPN (sans `source: fotmob`, dont les joueurs ont déjà leur identifiant FotMob)."""
    import ligues
    out: Dict[str, int] = {}
    for lg, cfg in ligues.LIGUES.items():
        if cfg.get("source") == "fotmob" or cfg.get("confederation", "UEFA") == "FIFA":
            continue
        fid = cfg.get("fm_id") or FM_SUPPL.get(lg)
        if fid:
            out[lg] = int(fid)
    for lg, fid in FM_SUPPL.items():
        if lg in ligues.LIGUES and lg not in out and ligues.LIGUES[lg].get("source") != "fotmob":
            out[lg] = fid
    return out


def lire_clubs(donnees: str) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """{ligue: {id club ESPN: {nom, nom_court, matchs: [[date, dom, pour, contre], ...]}}} d'après `championnats/clubs/espn-*.json`."""
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    dc = os.path.join(donnees, "championnats", "clubs")
    for fn in sorted(os.listdir(dc)) if os.path.isdir(dc) else []:
        if not fn.startswith("espn-") or not fn.endswith(".json"):
            continue
        doc = _lire_json(os.path.join(dc, fn))
        lg = str(doc.get("ligue") or "")
        if not lg:
            continue
        ms = [[x["date"], 1 if x.get("domicile") else 0, x["pour"], x["contre"]]
              for x in ((doc.get("saison") or {}).get("matchs") or [])
              if x.get("pour") is not None and x.get("contre") is not None and x.get("date")]
        out.setdefault(lg, {})[str(doc.get("id") or fn[:-5])] = {"nom": doc.get("nom") or "", "nom_court": doc.get("nom_court") or "", "matchs": ms}
    return out


def _frais(lu: Any, auj: date) -> bool:
    try:
        return (auj - date.fromisoformat(str(lu)[:10])).days < JOURS_CACHE
    except ValueError:
        return False


def collecter(donnees: str, nos: List[Dict[str, Any]], auj: date, fin: float,
              ligues_demandees: Optional[List[str]] = None, max_equipes: Optional[int] = None,
              lire: Callable[[str], Optional[Dict[str, Any]]] = lire_page) -> Tuple[Dict[str, Dict[str, str]], Dict[str, Any]]:
    """Relie nos joueurs sans photo (`nos`, déjà filtrés) aux membres des effectifs FotMob. Retourne `({id joueur: {fid, regle, dob}}, bilan)`.
    Cache écrit au fur et à mesure ; budget `fin` (time.time()) ; `max_equipes` borne un essai."""
    chemin = os.path.join(donnees, "championnats", "photos", FICHIER)
    cache = _lire_json(chemin)
    cache.setdefault("v", 1)
    cache_l = cache.setdefault("ligues", {})
    idm = ligues_fotmob()
    clubs_all = lire_clubs(donnees)
    par_ligue: Dict[str, List[Dict[str, Any]]] = {}
    for x in nos:
        for lg in x.get("ligues") or []:
            if lg in idm:
                par_ligue.setdefault(lg, []).append(x)
    ordre = sorted(par_ligue, key=lambda lg: -len(par_ligue[lg]))
    if ligues_demandees:
        ordre = [lg for lg in ordre if lg in ligues_demandees]
    bilan: Dict[str, Any] = {"ligues": {}, "pages": 0, "arret_budget": False}
    liens: Dict[str, Dict[str, str]] = {}
    n_equipes = 0
    for lg in ordre:
        if time.time() > fin:
            bilan["arret_budget"] = True
            break
        e = cache_l.setdefault(lg, {"fm": idm[lg], "clubs": {}, "preuve": {}, "equipes": {}})
        clubs = clubs_all.get(lg) or {}
        b = {"joueurs_sans_photo": len(par_ligue[lg]), "clubs_relies": 0, "clubs": len(clubs), "equipes_lues": 0, "relies": 0}
        bilan["ligues"][lg] = b
        # 1. Page du championnat (une requête) tant que des clubs ne sont pas reliés ou que l'équipe n'est pas connue
        if e.get("fm") != idm[lg]:
            e.update({"fm": idm[lg], "clubs": {}, "preuve": {}, "equipes": {}})
        a_relier = [cid for cid in clubs if cid not in e["clubs"]]
        if a_relier and not (e.get("liste_lue") and _frais(e["liste_lue"], auj)):
            pp = lire(f"https://www.fotmob.com/leagues/{idm[lg]}/table/x")
            if pp is None:
                continue
            lg_doc = parser_ligue(pp)
            attendu = _pays_attendu(lg)
            if str(lg_doc["details"]["id"]) != str(idm[lg]) or (attendu and lg_doc["details"]["country"] != attendu):
                print(f"[WARN] FotMob {lg} : page {idm[lg]} = {lg_doc['details']} ne correspond pas (pays attendu {attendu}), championnat ignoré")
                continue
            e["liste_lue"] = auj.isoformat()
            e["nom_ligue"] = lg_doc["details"]["name"]
            e["noms_equipes"] = lg_doc["equipes"]
            res, pr = relier_clubs({c: v for c, v in clubs.items() if c not in e["clubs"]}, lg_doc["equipes"], lg_doc["resultats"])
            e["clubs"].update(res)
            e["preuve"].update(pr)
        b["clubs_relies"] = sum(1 for c in clubs if c in e["clubs"])
        # 2. Effectifs des équipes reliées (les clubs qui ont des joueurs sans photo d'abord), cache 30 jours, budget
        besoin = {cid for x in par_ligue[lg] for cid, _ in (x.get("clubs") or []) if cid in e["clubs"]}
        tids = [e["clubs"][c] for c in sorted(besoin)] + [t for c, t in sorted(e["clubs"].items()) if c not in besoin]
        tids = list(dict.fromkeys(tids))
        for tid in tids:
            ent = e["equipes"].get(tid)
            if ent and _frais(ent.get("lu"), auj):
                continue
            if time.time() > fin or (max_equipes is not None and n_equipes >= max_equipes):
                bilan["arret_budget"] = True
                break
            pp = lire(f"https://www.fotmob.com/teams/{tid}/squad/x")
            n_equipes += 1
            if pp is None:
                continue
            membres = parser_effectif(pp, tid)
            if membres:
                e["equipes"][tid] = {"lu": auj.isoformat(), "m": membres}
                b["equipes_lues"] += 1
            _ecrire(chemin, cache)
        # 3. Rapprochement des joueurs sur les effectifs en cache (même périmés : mieux que rien)
        effectifs = {t: v["m"] for t, v in e["equipes"].items() if v.get("m")}
        club_eq = dict(e["clubs"])
        ch = relier_joueurs(par_ligue[lg], club_eq, effectifs)
        b["relies"] = len(ch)
        liens.update(ch)
    bilan["pages"] = REQUETES["pages"]
    _ecrire(chemin, cache)
    return liens, bilan


def _pays_attendu(lg: str) -> str:
    import ligues
    return str((ligues.LIGUES.get(lg) or {}).get("country") or "")


# ------------------------------------------------------------------------------
# Tests (fixtures réelles allégées : tools/fixtures/fotmob_effectifs/)
# ------------------------------------------------------------------------------
def _fixture(nom: str) -> Dict[str, Any]:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "fotmob_effectifs", nom), encoding="utf-8") as f:
        return json.load(f)


def _test() -> None:
    import tempfile
    # 1. Extraction sur des pages réelles allégées (Ligue 2 : championnat 110, équipe Boulogne 4170)
    lig = parser_ligue(_fixture("ligue_110.json"))
    assert lig["details"] == {"id": 110, "name": "Ligue 2", "country": "FRA"}, lig["details"]
    assert lig["equipes"]["4170"] == "Boulogne" and len(lig["equipes"]) >= 5
    assert lig["resultats"]["4170"] and all(len(r) == 4 for r in lig["resultats"]["4170"])
    eff = parser_effectif(_fixture("equipe_4170.json"), "4170")
    assert eff and ["561045", "Xavier Lenogue", "1996-12-27", "1"] in eff, eff[:3]
    assert all(m[1] != "Fabien Dagneaux" for m in eff), "l'entraîneur n'est jamais un joueur"

    # 2. Club relié par les RÉSULTATS (ESPN -> FotMob) : mêmes matchs, mêmes scores, même jour ; ambigu / insuffisant = rien
    mes = [list(r) for r in lig["resultats"]["4170"]][:8]
    clubs = {"espn-1": {"nom": "Nom ESPN Différent", "matchs": mes},
             "espn-2": {"nom": "Boulogne", "matchs": []}}           # aucun résultat : repli par les noms
    res, pr = relier_clubs(clubs, lig["equipes"], lig["resultats"])
    assert res.get("espn-1") == "4170" and pr["espn-1"] == "resultats", (res, pr)
    assert res.get("espn-2") is None or res["espn-2"] != "4170"      # 4170 est déjà réclamé : jamais deux clubs sur la même équipe
    res2, _ = relier_clubs({"espn-3": {"nom": "Inconnu", "matchs": mes[:2]}}, {}, lig["resultats"])
    assert res2 == {}, res2                                           # 2 matchs < minimum
    res3, pr3 = relier_clubs({"espn-4": {"nom": "Boulogne", "matchs": []}}, lig["equipes"], {})
    assert res3 == {"espn-4": "4170"} and pr3["espn-4"] == "noms", (res3, pr3)

    # 3. Joueurs : règle A (naissance exacte + un mot), règle B (club + numéro + deux mots), refus
    effs = {"4170": [["10", "Jonas Martin", "1990-04-09", "8"], ["11", "Aymane Nassiri", "2005-01-17", "7"],
                     ["12", "Lucas Da Silva Pereira", "2000-05-05", "9"], ["13", "Lucas Da Silva Pereira", "2000-05-06", "19"],
                     ["14", "Mamadou Diallo", "1999-03-03", "20"], ["15", "Ibrahima Diallo", "1998-02-02", "21"],
                     ["16", "Paul Durand", "", "22"]],
            "9999": [["20", "Jonas Martin", "1990-04-09", "5"]]}
    club_eq = {"espn-1": "4170"}
    nos = [
        {"id": "e1", "nom": "J. Martin", "naissance": "1990-04-09", "clubs": []},                       # A : mais deux membres (4170 et 9999) -> ambigu
        {"id": "e2", "nom": "Aymane Nassiri", "naissance": "2005-01-17", "clubs": [("espn-1", "7")]},   # A + B concordants
        {"id": "e3", "nom": "Lucas Pereira", "naissance": "", "clubs": [("espn-1", "9")]},              # B : deux mots (lucas, pereira), n° 9
        {"id": "e4", "nom": "Lucas Pereira", "naissance": "2001-01-01", "clubs": [("espn-1", "19")]},   # B refusé : naissances différentes
        {"id": "e5", "nom": "Mamadou", "naissance": "", "clubs": [("espn-1", "20")]},                   # numéro + UN seul mot : refusé
        {"id": "e6", "nom": "Diallo", "naissance": "1999-03-03", "clubs": []},                          # A : un mot, naissance exacte, unique
        {"id": "e7", "nom": "Paul Durand", "naissance": "", "clubs": [("espn-1", "22")]},               # B, naissance FotMob absente
        {"id": "e8", "nom": "Paul Durand", "naissance": "", "clubs": [("espn-1", "22")]},               # même membre réclamé deux fois : aucun des deux
    ]
    ch = relier_joueurs(nos, club_eq, effs)
    assert "e1" not in ch, ch
    assert ch["e2"] == {"fid": "11", "regle": "A", "dob": "2005-01-17"}, ch.get("e2")
    assert ch["e3"] == {"fid": "12", "regle": "B", "dob": "2000-05-05"}, ch.get("e3")
    assert "e4" not in ch and "e5" not in ch, ch
    assert ch["e6"]["fid"] == "14" and ch["e6"]["regle"] == "A", ch.get("e6")
    assert "e7" not in ch and "e8" not in ch, ch

    # 4. Collecte complète hors ligne (pages simulées), cache réutilisé au second passage
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "championnats", "clubs"))
        with open(os.path.join(tmp, "championnats", "clubs", "espn-1.json"), "w", encoding="utf-8") as f:
            json.dump({"id": "espn-1", "ligue": "fl2", "nom": "Boulogne",
                       "saison": {"matchs": [{"date": r[0], "domicile": bool(r[1]), "pour": r[2], "contre": r[3]} for r in mes]}}, f)
        appels: List[str] = []

        def faux(url: str) -> Optional[Dict[str, Any]]:
            appels.append(url)
            if "/leagues/110/" in url:
                return _fixture("ligue_110.json")
            if "/teams/4170/" in url:
                return _fixture("equipe_4170.json")
            return None
        auj = date(2026, 12, 15)
        nos_c = [{"id": "e1", "nom": "Xavier Lenogue", "naissance": "1996-12-27", "ligues": ["fl2"], "clubs": [("espn-1", "1")]}]
        liens, bil = collecter(tmp, nos_c, auj, time.time() + 60, lire=faux)
        assert liens == {"e1": {"fid": "561045", "regle": "A", "dob": "1996-12-27"}}, (liens, bil)
        n1 = len(appels)
        liens2, _ = collecter(tmp, nos_c, auj + timedelta(days=3), time.time() + 60, lire=faux)
        assert liens2 == liens and len(appels) == n1, "second passage : tout vient du cache, aucune page relue"
        liens3, _ = collecter(tmp, nos_c, auj + timedelta(days=40), time.time() + 60, lire=faux)
        assert liens3 == liens and len(appels) == n1 + 1, appels          # effectif périmé (30 j) : une seule page d'équipe relue
    print("[OK] fotmob_effectifs : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Effectifs FotMob -> identifiants de joueurs de championnats ESPN")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    _test()
    sys.exit(0)
