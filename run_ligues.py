#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Championnats nationaux : collecte d'un jour et publication dans le dépôt de données (Camelbaggy/donnees-football).

    python run_ligues.py --date 2026-11-22 --donnees ../donnees-football [--ligues fl1,pl] [--sans-journees]

Disposition (dossier `--donnees`, servi par GitHub Pages) :
    championnats/<ligue>/<saison>/<AAAA-MM-JJ>.json   matchs du jour (même schéma que soirees/<date>.json : une seule
                                                       compétition), classement, notes
    championnats/<ligue>/<saison>/journees.json        journées lues sur Wikipédia (journees_wiki.py), cache
    championnats/<ligue>/<saison>/index.json           [{date, journees, matchs, termines, maj, fichier}], date décroissante
`<saison>` = « 2026-27 ». Un match terminé déjà collecté en entier n'est jamais recollecté (plusieurs passages par jour :
seuls les nouveaux matchs terminés coûtent des requêtes). Un fichier n'est réécrit que si son contenu change (hors
horodatage `maj` / `last_updated`).
"""

import argparse
import glob
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import classement_ligue
import journees_ordre
import journees_wiki
import ligues
import ratings
import agrege_matchs
import interet

_SAISONS: Dict[str, Any] = {}      # ligue -> matchs de la saison (ligues.saison), lus une fois par processus
_SAISONS_ANNEE: Dict[str, int] = {}
_CLUBS: Dict[str, Any] = {}        # ligue -> {id brut (ESPN/FotMob): ligne du classement actuel} (noms, logos)
_JOURNEES_FAITES: Dict[Tuple[str, str, int], Dict[str, Any]] = {}


def _mid(m: Dict[str, Any]) -> str:
    """Extrait l'identifiant brut (sans préfixe `espn-` / `fm-`) d'un match ESPN ou FotMob."""
    brut = str(m.get("espn_id") or m.get("fm_id") or "").strip()
    if brut:
        return brut
    return str(m.get("id") or m.get("match_id") or "").strip().split("-", 1)[-1]


def matchs_saison(lg: str, annee: int) -> Optional[List[Dict[str, Any]]]:
    if lg in _SAISONS and _SAISONS_ANNEE.get(lg) == annee and _SAISONS[lg] and lg not in _CLUBS:
        # calendrier déjà lu par `journees_saison` (FotMob) sans le classement actuel : seuls les clubs manquent (15/12/2026 : KeyError sinon)
        rows, poules, _ = ligues.classement_complet(lg)
        clubs0: Dict[str, Dict[str, Any]] = {}
        for r in list(rows or []) + [x for p in (poules or []) for x in (p.get("rows") or [])]:
            cid = str(r.get("team_id") or "").split("-", 1)[-1]
            if cid and cid not in clubs0:
                clubs0[cid] = r
        _CLUBS[lg] = clubs0
        if not clubs0:
            _SAISONS[lg] = None
    if lg not in _SAISONS or _SAISONS_ANNEE.get(lg) != annee:
        rows, poules, _ = ligues.classement_complet(lg)
        clubs: Dict[str, Dict[str, Any]] = {}
        for r in list(rows or []) + [x for p in (poules or []) for x in (p.get("rows") or [])]:
            cid = str(r.get("team_id") or "").split("-", 1)[-1]
            if cid and cid not in clubs:
                clubs[cid] = r
        _CLUBS[lg] = clubs
        _SAISONS[lg] = ligues.saison(lg, annee, {c: [] for c in _CLUBS[lg]}) if _CLUBS[lg] else None
        _SAISONS_ANNEE[lg] = annee
    return _SAISONS[lg]


def corriger_score_wiki(m: Dict[str, Any], ecart: Optional[Dict[str, Any]]) -> bool:
    """Score final ESPN faux (Norvège : 0-0 publié pour un 2-2) : remplacé SEULEMENT si les buts du déroulé (contre son camp compris)
    redonnent exactement le score de Wikipédia pour ce match (`journees.json` -> `ecarts`, clubs rapprochés, même journée) et que ce
    score diffère de celui d'ESPN. Sans déroulé : rien. Marque `score_source` / `score_espn`, `buts_incomplets` recalculé. Idempotent."""
    if not ecart or not m.get("finished"):
        return False
    if ecart.get("journee") and m.get("journee") and ecart["journee"] != m["journee"]:
        return False
    h, a = ecart["wiki"]
    ht, at, buts = m.get("home_team") or {}, m.get("away_team") or {}, m.get("goals") or []
    if (ht.get("score"), at.get("score")) == (h, a) or not buts or buts[-1].get("score_after") != f"{h}-{a}":
        return False
    ancien = f"{ht.get('score')}-{at.get('score')}"
    ht["score"], at["score"] = h, a
    m["score_source"] = "Wikipédia"
    m.setdefault("score_espn", ancien)
    m.pop("buts_incomplets", None)
    print(f"[SCORE] {ht.get('name')} {h}-{a} {at.get('name')} : score corrigé d'après Wikipédia et le déroulé (ESPN : {ancien})")
    return True


def _ecarts(jr: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {str(e["espn_id"]): e for e in jr.get("ecarts") or []}


def fichiers_jour(dossier: str) -> List[str]:
    if not os.path.isdir(dossier):
        return []
    return [os.path.join(dossier, n) for n in sorted(os.listdir(dossier)) if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", n)]


def scores_corriges(dossier: str, lg: str, matchs: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Tuple[int, int]]:
    """{id du match: score corrigé} des fichiers de jour (et de `matchs`), pour le classement recalculé."""
    tous = list(matchs or [])
    for chemin in fichiers_jour(dossier):
        tous += (((_lire(chemin) or {}).get("competitions") or {}).get(lg) or {}).get("matches") or []
    return {_mid(m): (m["home_team"]["score"], m["away_team"]["score"]) for m in tous if m.get("score_source")}


def appliquer_scores_wiki(dossier: str, lg: str, annee: int, ecarts: Dict[str, Dict[str, Any]]) -> int:
    """Corrige les fichiers de jour déjà écrits, puis refait le classement RECALCULÉ des jours à partir du premier match corrigé
    (le classement officiel ESPN n'est jamais touché). Retourne le nombre de matchs corrigés."""
    n, depuis = 0, ""
    for chemin in fichiers_jour(dossier) if ecarts else []:
        doc = _lire(chemin)
        ms = (((doc or {}).get("competitions") or {}).get(lg) or {}).get("matches") or []
        k = sum(corriger_score_wiki(m, ecarts.get(_mid(m))) for m in ms)
        if k:
            n, depuis = n + k, depuis or os.path.basename(chemin)[:-5]
            ecrire_si_change(chemin, doc)
    if n:
        corr = scores_corriges(dossier, lg)
        for chemin in fichiers_jour(dossier):
            jour = os.path.basename(chemin)[:-5]
            doc = _lire(chemin) or {}
            comp = (doc.get("competitions") or {}).get(lg) or {}
            if jour >= depuis and comp.get("standings_source") == "calcule":
                rows = classement_calcule(lg, annee, jour, corr)
                if rows:
                    comp["standings"] = rows
                    ecrire_si_change(chemin, doc)
    return n


def classement_calcule(lg: str, annee: int, jour: str,
                       corriges: Optional[Dict[str, Tuple[int, int]]] = None) -> List[Dict[str, Any]]:
    """Classement recalculé à l'issue du jour (classement_ligue.py) ; [] si la liste de la saison est illisible (jamais de
    classement calculé sur une liste tronquée)."""
    ms = matchs_saison(lg, annee)
    if not ms:
        return []
    if corriges:
        ms = [{**m, "score": corriges[_mid(m)]} if m.get("score") is not None and _mid(m) in corriges else m for m in ms]
    return classement_ligue.calculer(lg, ms, _CLUBS[lg], jour)


DELAI_APRES_COUP_MIN = 120   # un match terminé n'est collecté que 2 h après son coup d'envoi (stats Opta finalisées)
ETAT = "etat_championnats.json"   # racine du dépôt de données ; lu par la veille et par notification_jour.py (dépôt de code)
GARDE_JOURS = 60


def statut_jour(bilan: Dict[str, Any]) -> str:
    st = [b.get("statut") for b in bilan.values()]
    if any(s == "partiel" for s in st):
        return "partiel"
    return "complet" if any(s == "complet" for s in st) else "aucun_match"


def fichier_etat(lgs: List[str]) -> str:
    """Retourne le fichier d'état de la famille commune à `lgs` (etat_championnats.json, etat_secondaires.json,
    etat_ameriques.json, etat_monde.json) ; `ETAT` par défaut si vide ou multi-familles."""
    if lgs:
        fams = {ligues.famille(l) for l in lgs}
        if len(fams) == 1:
            return ligues.FAMILLES[next(iter(fams))]["etat"]
    return ETAT


def ecrire_saisons(donnees: str, lgs: List[str], jour: str) -> None:
    """championnats/saisons.json {ligue: libellé de la saison en cours} : la page y lit le dossier de chaque championnat (saisons
    sur deux années ou sur l'année civile)."""
    chemin = os.path.join(donnees, "championnats", "saisons.json")
    d = _lire(chemin) or {}
    for lg in lgs:
        d[lg] = libelle_saison(saison_de(jour, lg), lg)
    ecrire_si_change(chemin, dict(sorted(d.items())))


def ecrire_etat(donnees: str, jour: str, bilan: Dict[str, Any], maintenant: datetime) -> Dict[str, Any]:
    """etat_championnats.json : {jour: {statut, ligues: {clé: {statut, matchs, termines}}, maj, alertes?}} (60 jours gardés).
    `matchs` exclut les reportés / annulés ; `termines` = terminés ET collectés en entier."""
    chemin = os.path.join(donnees, fichier_etat(list(bilan)))
    etat = _lire(chemin) or {}
    ancien = etat.get(jour) or {}
    ligues_etat = dict(ancien.get("ligues") or {})
    for lg, b in bilan.items():
        ligues_etat[lg] = {"statut": b.get("statut"), "matchs": b.get("matchs", 0), "termines": b.get("termines", 0)}
    etat[jour] = entree = {"statut": statut_jour(ligues_etat), "ligues": ligues_etat,
                  "maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  **({"alertes": ancien["alertes"]} if ancien.get("alertes") else {})}
    limite = (maintenant.date() - timedelta(days=GARDE_JOURS)).isoformat()
    etat = {j: v for j, v in sorted(etat.items()) if j >= limite}
    os.makedirs(donnees, exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(etat, f, ensure_ascii=False, indent=1)
    # un jour de plus de GARDE_JOURS (collecte d'une plage ancienne) vient d'être retiré de l'état : seul le journal en parle
    print(f"[ÉTAT] {jour} : {entree['statut']}{'' if jour in etat else ' (hors des ' + str(GARDE_JOURS) + ' jours gardés)'} " +
          ", ".join(f"{lg} {v['termines']}/{v['matchs']}" for lg, v in ligues_etat.items() if v.get("matchs")))
    return etat


def alerter(jour: str, cause: str, donnees: str, url_run: str = "") -> int:
    """Alerte ntfy d'échec de la collecte des championnats (une par jour et par cause, mémorisée dans etat_championnats.json ;
    sans NTFY_TOPIC : simulation). Retourne toujours 0."""
    import notify
    chemin = os.path.join(donnees, ETAT)
    etat = _lire(chemin) or {}
    e = etat.setdefault(jour, {"statut": "partiel", "ligues": {}})
    if cause in (e.get("alertes") or {}):
        print(f"[ALERTE] {jour}, cause « {cause} » : déjà alertée")
        return 0
    if notify.send_ntfy_alert("Échec de mise à jour des championnats", f"Jour : {jour}\nÉtape en cause : {cause}\n"
                              f"Lien du run : {url_run or '(inconnu)'}", url_run):
        e.setdefault("alertes", {})[cause] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(etat, f, ensure_ascii=False, indent=1)
    return 0


def saison_de(jour: str, ligue: Optional[str] = None) -> int:
    """Année de début de la saison (1er juillet -> 30 juin ; année civile pour les championnats `annee_civile`)."""
    return ligues.saison_de(jour, ligue)


def libelle_saison(annee: int, ligue: Optional[str] = None) -> str:
    return ligues.libelle_saison(annee, ligue)


def _lire(chemin: str) -> Optional[Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _sans_horodatage(o: Any) -> Any:
    if isinstance(o, dict):
        return {k: _sans_horodatage(v) for k, v in o.items() if k not in ("maj", "last_updated")}
    if isinstance(o, list):
        return [_sans_horodatage(x) for x in o]
    return o


def ecrire_si_change(chemin: str, obj: Any) -> bool:
    ancien = _lire(chemin)
    if ancien is not None and _sans_horodatage(ancien) == _sans_horodatage(obj):
        return False
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, chemin)
    return True


# Championnats sans source de journées (pas de page Wikipédia exploitable, décision du propriétaire du 26/11/2026) : numéro
# déduit du calendrier ESPN (journees_ordre.py ; mesuré : 0 erreur sur 850 matchs joués, 2 sur 1 634 à venir, matchs reportés)
JOURNEES_DEDUITES = {
    "por", "ned", "bel", "gre", "den",
    "eng2", "bl2", "sb", "ll2",
    "bra", "arg", "col", "ecu", "uru",
    "mex", "mls", "crc", "hon", "gua",
    "rsa", "ksa", "jpn",
}


def appliquer_journees_existantes(dossier: str, lg: str, journees: Dict[str, int]) -> int:
    """Complète hors ligne `journee`/`matchday`/`matchday_short`/`round` dans les fichiers de jour déjà écrits et met à jour `index.json`."""
    if not journees or not os.path.isdir(dossier):
        return 0
    maj_idx: Dict[str, List[Dict[str, Any]]] = {}
    for nom in sorted(os.listdir(dossier)):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", nom):
            continue
        chemin = os.path.join(dossier, nom)
        doc = _lire(chemin)
        ms_j = (((doc or {}).get("competitions") or {}).get(lg) or {}).get("matches")
        if not isinstance(ms_j, list):
            continue
        modif = False
        for m in ms_j:
            if not m.get("journee"):
                n = journees.get(_mid(m))
                if n:
                    m.update({"journee": n, "matchday": f"Journée {n}", "matchday_short": f"J{n}",
                              "round": {"name": f"Journée {n}", "type": "LEAGUE"}})
                    modif = True
        if modif:
            ecrire_si_change(chemin, doc)
            maj_idx[nom[:-5]] = ms_j
    if maj_idx:
        chemin_idx = os.path.join(dossier, "index.json")
        idx = _lire(chemin_idx)
        if isinstance(idx, list):
            for e in idx:
                ms_j = maj_idx.get(e.get("date"))
                if ms_j is not None:
                    js = sorted({m["journee"] for m in ms_j if m.get("journee")})
                    e["journees"] = js
                    e["par_journee"] = {str(n): sum(1 for m in ms_j if m.get("journee") == n) for n in js}
                    e["sans_journee"] = sum(1 for m in ms_j if not m.get("journee"))
            ecrire_si_change(chemin_idx, idx)
        print(f"[JOURNÉES] {lg} : {len(maj_idx)} fichier(s) de jour complété(s) hors ligne")
    return len(maj_idx)


def journees_saison(lg: str, annee: int, dossier: str, avec_wiki: bool) -> Dict[str, Any]:
    """Journées de la saison (cache relu ; Wikipédia ou FotMob relu une fois par jour au plus) et programme des matchs à venir
    (`programme.json`, une fois par jour au plus, indépendamment des journées). Jamais bloquant."""
    cle_proc = (os.path.abspath(dossier), lg, annee)
    if avec_wiki and cle_proc in _JOURNEES_FAITES:
        return _JOURNEES_FAITES[cle_proc]
    chemin = os.path.join(dossier, "journees.json")
    cache = _lire(chemin) or {}
    auj = datetime.now(timezone.utc).date().isoformat()
    besoin_jr = (cache.get("maj") or "")[:10] != auj or (lg in JOURNEES_DEDUITES and "deduites" not in cache)
    besoin_prog = ((_lire(os.path.join(dossier, "programme.json")) or {}).get("maj") or "")[:10] != auj
    if not avec_wiki or not (besoin_jr or besoin_prog):
        if avec_wiki:
            _JOURNEES_FAITES[cle_proc] = cache
        return cache
    try:
        clubs = ligues.equipes(lg) if (not ligues.est_fotmob(lg) and besoin_jr and lg in journees_wiki.PAGES) else None
        if lg in _SAISONS and _SAISONS_ANNEE.get(lg) == annee and _SAISONS[lg] is not None:
            ms = _SAISONS[lg]
        else:
            clubs_ms = clubs if clubs is not None else ligues.equipes(lg)
            ms = ligues.saison(lg, annee, clubs_ms)
            if ms:
                _SAISONS[lg] = ms
                _SAISONS_ANNEE[lg] = annee
        if not ms:
            src_nom = "FotMob" if ligues.est_fotmob(lg) else "ESPN"
            print(f"[WARN] {lg} : calendrier {src_nom} de la saison illisible ; journées et programme inchangés")
            return cache
        if ligues.est_fotmob(lg):
            now = datetime.now(timezone.utc)
            maj = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            jr = {_mid(m): int(m["journee"]) for m in ms if m.get("journee")}
            if any(type(m.get("journee")) is not int for m in ms):
                ded, _ = journees_ordre.calculer(ms)
                jr = {**ded, **jr}
            prog = ligues.programme(lg, ms, jr, now)
            prog["maj"] = maj
            ecrire_si_change(os.path.join(dossier, "programme.json"), prog)
            print(f"[PROGRAMME] {lg} : {len(prog['matchs'])} match(s) à venir, "
                  f"{sum(1 for x in prog['matchs'] if x.get('journee'))} avec journée")
            res = {
                "journees": jr,
                "anomalies": [],
                "source": "FotMob",
                "maj": maj,
                "calendrier": {_mid(m): m["date_utc"] for m in ms},
            }
            ecrit_jr = ecrire_si_change(chemin, res)
            print(f"[JOURNÉES] {lg} : {len(res['journees'])}/{len(ms)} match(s) avec journée (FotMob)")
            if ecrit_jr and res.get("journees"):
                appliquer_journees_existantes(dossier, lg, res["journees"])
            _JOURNEES_FAITES[cle_proc] = res
            return res
        if not besoin_jr:
            res = {"erreur": True, "deja_lues": True}
        elif lg in journees_wiki.PAGES:
            res = journees_wiki.calculer(lg, annee, ms, clubs, cache)
        else:
            res = {"erreur": True, "anomalies": []}
        if lg in JOURNEES_DEDUITES and res.get("erreur") and not res.get("deja_lues"):
            # page Wikipédia illisible ou incohérente (Pays-Bas) : la déduction ne dépend pas d'elle. Journées Wikipédia du cache gardées
            # seulement si le cache n'est pas déjà une déduction (sinon une ancienne déduction primerait sur la nouvelle)
            wiki_cache = {} if "deduites" in cache else (cache.get("journees") or {})
            res = {**cache, "journees": wiki_cache, "anomalies": list(res.get("anomalies") or []),
                   "maj": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            res.pop("erreur", None)
        if lg in JOURNEES_DEDUITES and not res.get("erreur"):
            # pas de source de journées : numéro déduit du calendrier (journees_ordre.py) ; Wikipédia garde la priorité
            ded, an_d = journees_ordre.calculer(ms)
            wiki_n = len(res.get("journees") or {})
            res["journees"] = {**ded, **(res.get("journees") or {})}
            res["deduites"] = len(res["journees"]) - wiki_n
            suffixe = " ; journées déduites du calendrier ESPN (journees_ordre.py)"
            base_src = (res.get("source") or "").replace(suffixe, "").strip(" ;")
            res["source"] = f"{base_src}{suffixe}" if base_src else "Journées déduites du calendrier ESPN (journees_ordre.py)"
            res["anomalies"] = list(res.get("anomalies") or []) + [f"déduction : {a}" for a in an_d]
            print(f"[JOURNÉES] {lg} : {res['deduites']} journée(s) déduite(s) du calendrier")
        jr = cache.get("journees") or {} if res.get("erreur") else res.get("journees") or {}
        prog = ligues.programme(lg, ms, jr, datetime.now(timezone.utc))
        prog["maj"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ecrire_si_change(os.path.join(dossier, "programme.json"), prog)
        print(f"[PROGRAMME] {lg} : {len(prog['matchs'])} match(s) à venir, "
              f"{sum(1 for x in prog['matchs'] if x.get('journee'))} avec journée")
        if res.get("deja_lues"):
            _JOURNEES_FAITES[cle_proc] = cache
            return cache
        if res.get("erreur"):
            print(f"[WARN] {lg} : journées Wikipédia non mises à jour : {res.get('anomalies', [])[:3]}")
            _JOURNEES_FAITES[cle_proc] = cache
            return cache
        res["calendrier"] = {_mid(m): m["date_utc"] for m in ms}
        ecrit_jr = ecrire_si_change(chemin, res)
        print(f"[JOURNÉES] {lg} : {len(res['journees'])}/{len(ms)} match(s) avec journée ; "
              f"{len(res['anomalies'])} anomalie(s) : {res['anomalies'][:2]}")
        if ecrit_jr and res.get("journees"):
            appliquer_journees_existantes(dossier, lg, res["journees"])
        appliquer_scores_wiki(dossier, lg, annee, _ecarts(res))
        _JOURNEES_FAITES[cle_proc] = res
        return res
    except Exception as e:   # la journée est un complément : rien ne doit arrêter la collecte
        print(f"[WARN] {lg} : journées en erreur : {e}")
        return cache


def classement_valable(jour: str, calendrier: Dict[str, str], maintenant: datetime) -> bool:
    """Le classement actuel décrit-il l'état à l'issue du jour `jour` ? Oui tant qu'aucun match du championnat
    postérieur à ce jour n'a commencé (calendrier de la saison) ; sans calendrier : avant 10 h UTC le lendemain."""
    fin = datetime.fromisoformat(jour + "T00:00:00+00:00") + timedelta(days=1)
    suivants = sorted(d for d in calendrier.values() if d and d >= fin.strftime("%Y-%m-%dT%H:%M"))
    if suivants:
        return maintenant < datetime.fromisoformat(suivants[0].replace("Z", "+00:00"))
    return maintenant < fin + timedelta(hours=10)


def collecter(jour: str, donnees: str, ligues_demandees: List[str], avec_wiki: bool = True,
              maintenant: Optional[datetime] = None, reconstituee: bool = False,
              forcer_calcul: bool = False, avec_stats: bool = True) -> Dict[str, Any]:
    maintenant = maintenant or datetime.now(timezone.utc)
    bilan: Dict[str, Any] = {}
    for lg in ligues_demandees:
        annee = saison_de(jour, lg)
        dossier = os.path.join(donnees, "championnats", lg, libelle_saison(annee, lg))
        chemin = os.path.join(dossier, f"{jour}.json")
        precedent = _lire(chemin) or {}
        deja = {
            _mid(m): m
            for m in ((precedent.get("competitions") or {}).get(lg) or {}).get("matches", [])
            if m.get("finished") and not m.get("detail_manquant") and not m.get("en_attente")
            and (bool(m.get("players")) or (ligues.est_fotmob(lg) and bool(m.get("source"))))
        }
        jr = journees_saison(lg, annee, dossier, avec_wiki)
        journees = jr.get("journees") or {}

        # Matchs du jour (heure de Paris) : jours de la veille et du jour
        veille = (date.fromisoformat(jour) - timedelta(days=1)).isoformat()
        vus, matchs, incomplet, nouveaux = set(), [], False, 0
        for j in (veille, jour):
            evs, st = ligues.scoreboard(lg, j)
            incomplet |= st != "ok"
            for ev in evs:
                m = ligues.match_de_base(lg, ev)
                mid = _mid(m)
                if m["date"] != jour or not mid or mid in vus:
                    continue
                vus.add(mid)
                coup = ligues._dt(m.get("date_utc", ""))
                if mid in deja:
                    m = deja[mid]
                elif m["finished"] and coup and maintenant < coup + timedelta(minutes=DELAI_APRES_COUP_MIN):
                    # Fini depuis trop peu : Opta complète encore ses statistiques ; collecté au passage suivant
                    m["en_attente"] = True
                elif m["finished"]:
                    r = ligues.completer_match(lg, m)
                    nouveaux += 1
                    print(f"[INFO] {ligues.LIGUES[lg]['short_name']} {m['home_team']['name']} {m['home_team']['score']}-"
                          f"{m['away_team']['score']} {m['away_team']['name']} : {r}")
                    if r != "ok":
                        m["detail_manquant"] = True
                        incomplet = True
                n = journees.get(_mid(m)) or m.get("journee")
                m.pop("matchday", None)
                m.update({"matchday": f"Journée {n}" if n else "", "matchday_short": f"J{n}" if n else "",
                          "journee": n, "round": {"name": f"Journée {n}" if n else "", "type": "LEAGUE"}})
                corriger_score_wiki(m, _ecarts(jr).get(_mid(m)))
                matchs.append(m)
        if incomplet and not matchs and precedent:
            src_nom = "FotMob" if ligues.est_fotmob(lg) else "ESPN"
            print(f"[WARN] {lg} {jour} : {src_nom} illisible ; fichier précédent conservé")
            ancien = next((l for l in (_lire(os.path.join(dossier, "index.json")) or []) if l.get("date") == jour), {})
            bilan[lg] = {"statut": "partiel", "matchs": ancien.get("matchs", 0), "termines": ancien.get("termines", 0)}
            continue
        if not matchs and not precedent:
            bilan[lg] = {"statut": "partiel" if incomplet else "aucun_match", "matchs": 0, "termines": 0}
            continue
        try:   # Complément non bloquant (FotMob / LFP / 365Scores) : notes internes, momentum interne, mi-temps, xG
            import enrichir_matchs
            enrichir_matchs.enrichir_matchs_jour("championnat", lg, matchs, saison=libelle_saison(annee, lg), donnees=donnees)
        except Exception as e:
            print(f"[ENRICHIR] {lg} {jour} : ignoré ({type(e).__name__}: {e})")
        # Notes : recalculées sur TOUS les matchs notés du jour (standardisation par championnat et par jour, comme les
        # coupes par soirée) ; un match déjà noté peut donc voir ses notes bouger légèrement quand un autre s'ajoute
        lot_notes = [m for m in matchs if m.get("players") and (m.get("flux") != "reduit" or m.get("notes_source"))]
        notes = ratings.rate_matches(lot_notes) if lot_notes else {}
        for m in lot_notes:
            if sum(1 for p in (m.get("players") or {}).values() if p.get("rating") is not None) >= 14 and m.get("momentum") and m.get("flux") == "reduit":
                m.pop("flux", None)
        rows, poules, source, calc_at = [], [], "absent", None
        if not reconstituee and not forcer_calcul and classement_valable(jour, jr.get("calendrier") or {}, maintenant):
            rows, poules, st = ligues.classement_complet(lg)
            source = "officiel" if rows else "absent"
        else:
            ancien = (precedent.get("competitions") or {}).get(lg) or {}
            if ancien.get("standings_source") == "officiel" and not reconstituee and not forcer_calcul:
                rows, poules, source = ancien["standings"], ancien.get("standings_poules") or [], "officiel"     # relevé à temps lors d'un passage précédent : gardé
            else:
                rows = classement_calcule(lg, annee, jour, scores_corriges(dossier, lg, matchs))
                source, calc_at = ("calcule", jour) if rows else ("absent", None)
        # Matchs comptés pour l'état : les reportés / annulés ne bloquent pas un jour ; un match « prêt » = terminé ET collecté
        comptes = [m for m in matchs if m.get("status") not in ("Reporté", "Annulé")]
        termines = sum(1 for m in comptes if m["finished"] and not m.get("en_attente") and not m.get("detail_manquant"))
        comp = {
            "id": lg, "name": ligues.LIGUES[lg]["name"], "short_name": ligues.LIGUES[lg]["short_name"],
            "stage_type": "league", "type": "championnat", "pays": ligues.LIGUES[lg]["country"],
            "matches": sorted(matchs, key=lambda x: (x.get("date_utc", ""), x["home_team"]["name"])),
            "standings": rows, "standings_source": source, "french_clubs_focus": [], "notes": notes,
            "incomplet": incomplet, **({"standings_poules": poules} if poules else {}),
            **({"standings_at": calc_at} if calc_at else {}),
        }
        if ligues.est_fotmob(lg):
            sortie_source = "FotMob (Opta)" if (any(m.get("source") == "FotMob (Opta)" for m in matchs) or not ligues.flux_reduit(lg)) else "FotMob"
        else:
            sortie_source = ligues.SOURCE + " ; journées : Wikipédia"
        sortie = {"last_updated": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), "target_dates": [jour],
                  "source": sortie_source, "saison": libelle_saison(annee, lg),
                  "competitions": {lg: comp}}
        if reconstituee or precedent.get("reconstituee"):
            sortie["reconstituee"] = True
            sortie["reconstituee_le"] = precedent.get("reconstituee_le") or maintenant.date().isoformat()
        ecrit = ecrire_si_change(chemin, sortie)
        # Index de la saison
        chemin_idx = os.path.join(dossier, "index.json")
        idx = [l for l in (_lire(chemin_idx) or []) if l.get("date") != jour]
        idx.append({"date": jour, "journees": sorted({m["journee"] for m in matchs if m.get("journee")}),
                    "matchs": len(matchs), "termines": termines, "incomplet": incomplet,
                    "par_journee": {str(n): sum(1 for m in matchs if m.get("journee") == n)
                                    for n in sorted({m["journee"] for m in matchs if m.get("journee")})},
                    "sans_journee": sum(1 for m in matchs if not m.get("journee")),
                    "maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), "fichier": f"{jour}.json",
                    **({"reconstituee": True} if sortie.get("reconstituee") else {})})
        idx.sort(key=lambda l: l["date"], reverse=True)
        ecrire_si_change(chemin_idx, idx)
        statut = "aucun_match" if not comptes else "complet" if termines == len(comptes) and not incomplet else "partiel"
        bilan[lg] = {"statut": statut, "matchs": len(comptes), "termines": termines, "nouveaux": nouveaux, "ecrit": ecrit}
        print(f"[OK] {ligues.LIGUES[lg]['name']} {jour} : {statut}, {termines}/{len(comptes)} prêt(s), "
              f"{nouveaux} nouveau(x), classement {source}, fichier {'écrit' if ecrit else 'inchangé'}")
        if avec_stats:
            stats_saison(lg, dossier)
            stats_saisons_passees(donnees, lg, dossier)
    try:
        import enrichir_matchs
        fm_n = enrichir_matchs.REQUETES["fm"] + enrichir_matchs.REQUETES["ltc"]
        print(f"[INFO] {ligues.REQUETES['n']} requête(s) ESPN ({ligues.REQUETES['erreurs']} en erreur), "
              f"{fm_n} requête(s) FotMob ({enrichir_matchs.REQUETES['erreurs']} en erreur)")
    except Exception:
        print(f"[INFO] {ligues.REQUETES['n']} requête(s) ESPN, {ligues.REQUETES['erreurs']} en erreur")
    return bilan


def stats_saison(lg: str, dossier: str) -> None:
    """Statistiques de la saison + équipes types (`stats.json`, voir stats_competition.py). Jamais bloquant."""
    try:
        import stats_competition
        stats_competition.mettre_a_jour_dossier(dossier, lg, "ligue", os.path.basename(os.path.normpath(dossier)), avec_journees=True)
    except Exception as e:
        print(f"[STATS] {lg} : erreur {type(e).__name__} : {e}")


def saisons_sans_stats(donnees: str, lg: str, courant: str) -> List[str]:
    """Dossiers de saisons d'un championnat qui ont des fichiers de jour mais PAS de `stats.json`, hors saison courante (la collecte du jour
    ne s'occupe que de celle-ci : jpn 2025-26, jouée avant le changement de saison, n'avait jamais reçu de statistiques)."""
    base = os.path.join(donnees, "championnats", lg)
    out = []
    for d in sorted(glob.glob(os.path.join(base, "*", ""))):
        d = d.rstrip("/").rstrip(os.sep)
        if os.path.normpath(d) == os.path.normpath(courant) or os.path.exists(os.path.join(d, "stats.json")):
            continue
        if any(re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", os.path.basename(f)) for f in glob.glob(os.path.join(d, "*.json"))):
            out.append(d)
    return out


def stats_saisons_passees(donnees: str, lg: str, courant: str, maximum: int = 2) -> int:
    """Calcule le `stats.json` des saisons passées qui n'en ont pas (au plus `maximum` par passage ; jamais bloquant)."""
    n = 0
    for d in saisons_sans_stats(donnees, lg, courant)[:maximum]:
        stats_saison(lg, d)
        n += 1
    return n


def a_reconstituer(donnees: str, ligues_demandees: List[str], maintenant: datetime) -> List[tuple]:
    """(jour, ligue) à reconstituer : jours (heure de Paris) avec au moins un match terminé, antérieurs à aujourd'hui, sans
    fichier publié ; du plus récent au plus ancien."""
    auj = maintenant.astimezone(ligues._PARIS).date().isoformat()
    out = []
    for lg in ligues_demandees:
        annee = saison_de(auj, lg)
        ms = matchs_saison(lg, annee)
        if ms is None:
            print(f"[WARN] {lg} : calendrier de la saison illisible ; rien à reconstituer ce passage")
            continue
        dossier = os.path.join(donnees, "championnats", lg, libelle_saison(annee, lg))
        jours = {classement_ligue.jour_paris(m["date_utc"]) for m in ms if m.get("score") is not None}
        for j in jours:
            if not j or j >= auj:
                continue
            chemin = os.path.join(dossier, f"{j}.json")
            if not os.path.exists(chemin):
                out.append((j, lg, True))
            elif ((_lire(chemin) or {}).get("competitions") or {}).get(lg, {}).get("standings_source") == "absent":
                out.append((j, lg, False))   # jour collecté en direct sans classement valable : classement recalculé seul
    return sorted(out, reverse=True)


def reconstituer(donnees: str, ligues_demandees: List[str], budget_min: float) -> Dict[str, int]:
    """Rejoue les jours passés de la saison (même collecte, classement RECALCULÉ, `reconstituee: true`) dans la limite du
    budget ; jamais d'état du jour ni de notification. Reprenable : un jour déjà écrit n'est plus demandé."""
    debut = datetime.now(timezone.utc)
    todo = a_reconstituer(donnees, ligues_demandees, debut)
    print(f"[RECONSTITUTION] {len(todo)} jour(s) x championnat à reconstituer")
    faits = 0
    for jour, lg, nouveau in todo:
        if (datetime.now(timezone.utc) - debut).total_seconds() > budget_min * 60:
            print(f"[RECONSTITUTION] budget de {budget_min} min atteint")
            break
        collecter(jour, donnees, [lg], True, reconstituee=nouveau, forcer_calcul=not nouveau, avec_stats=False)
        faits += 1
    if faits:   # une seule passe de statistiques par championnat (pas une par jour reconstitué)
        for lg in ligues_demandees:
            annee = saison_de(debut.astimezone(ligues._PARIS).date().isoformat(), lg)
            dossier = os.path.join(donnees, "championnats", lg, libelle_saison(annee, lg))
            journees_saison(lg, annee, dossier, True)
            stats_saison(lg, dossier)
    restants = len(todo) - faits
    ecrire_saisons(donnees, ligues_demandees, debut.astimezone(ligues._PARIS).date().isoformat())
    print(f"[RECONSTITUTION] {faits} fait(s), {restants} restant(s)")
    sortie = os.environ.get("GITHUB_OUTPUT")
    if sortie:
        with open(sortie, "a", encoding="utf-8") as f:
            f.write(f"traites={faits}\nrestants={restants}\n")
    return {"traites": faits, "restants": restants}


def _test_scores() -> None:
    """Cas réel norvégien (espn-401843358) : ESPN 0-0, déroulé et Wikipédia 2-2."""
    import tempfile
    def match(mid, buts):
        return {"espn_id": mid, "finished": True, "journee": 11, "buts_incomplets": True, "home_team": {"name": "A", "score": 0},
                "away_team": {"name": "B", "score": 0}, "goals": [{"score_after": x} for x in buts]}
    ec = {"wiki": [2, 2], "espn": [0, 0], "journee": 11}
    m = match("1", ["1-0", "1-1", "1-2", "2-2"])
    assert corriger_score_wiki(m, ec) and (m["home_team"]["score"], m["away_team"]["score"]) == (2, 2)
    assert m["score_espn"] == "0-0" and m["score_source"] == "Wikipédia" and "buts_incomplets" not in m
    assert not corriger_score_wiki(m, ec), "idempotent"
    for autre, e in ((match("2", ["1-0"]), ec), (match("3", []), {"wiki": [0, 0]}), (match("4", ["1-0", "1-1", "1-2", "2-2"]), None),
                     (match("5", ["1-0", "1-1", "1-2", "2-2"]), {**ec, "journee": 12})):
        assert not corriger_score_wiki(autre, e) and autre["home_team"]["score"] == 0 and autre["buts_incomplets"], autre
    with tempfile.TemporaryDirectory() as t:
        ms = [{**match("1", ["1-0", "1-1", "1-2", "2-2"]), "finished": True}]
        doc = {"competitions": {"nor": {"matches": ms, "standings": [{"rank": 1}], "standings_source": "officiel"}}}
        ecrire_si_change(os.path.join(t, "2026-05-29.json"), doc)
        assert appliquer_scores_wiki(t, "nor", 2026, {"1": ec}) == 1
        ecrit = _lire(os.path.join(t, "2026-05-29.json"))["competitions"]["nor"]
        assert ecrit["matches"][0]["home_team"]["score"] == 2 and ecrit["standings"] == [{"rank": 1}], "officiel intact"
        assert scores_corriges(t, "nor") == {"1": (2, 2)} and appliquer_scores_wiki(t, "nor", 2026, {"1": ec}) == 0


def _test() -> None:
    import tempfile
    _test_scores()
    with tempfile.TemporaryDirectory() as t:   # saisons passées sans stats.json (jpn 2025-26)
        for sai, fichiers in (("2025-26", ["2026-02-06.json", "index.json"]), ("2026-27", ["2026-08-01.json"]), ("2024-25", ["2025-03-01.json", "stats.json"]), ("vide", ["index.json"])):
            os.makedirs(os.path.join(t, "championnats", "jpn", sai))
            for f in fichiers:
                open(os.path.join(t, "championnats", "jpn", sai, f), "w").write("{}")
        cour = os.path.join(t, "championnats", "jpn", "2026-27")
        assert [os.path.basename(d) for d in saisons_sans_stats(t, "jpn", cour)] == ["2025-26"], saisons_sans_stats(t, "jpn", cour)
        assert saisons_sans_stats(t, "inconnu", cour) == []
    anc_saisons = dict(_SAISONS)
    anc_annees = dict(_SAISONS_ANNEE)
    anc_jf = dict(_JOURNEES_FAITES)
    anc_eq, anc_sai = ligues.equipes, ligues.saison
    try:
        def _interdit(*_a, **_kw):
            raise AssertionError("appel réseau interdit pendant le test hors ligne")
        ligues.equipes = _interdit
        ligues.saison = _interdit
        ms = [
            {"espn_id": "m1", "home": "1", "away": "2", "date_utc": "2026-08-08T14:00:00Z", "score": (1, 0),
             "statut": "STATUS_FULL_TIME", "equipes": [{"id": "espn-1", "name": "C1"}, {"id": "espn-2", "name": "C2"}], "stade": "S1"},
            {"espn_id": "m2", "home": "3", "away": "4", "date_utc": "2026-08-08T16:00:00Z", "score": (2, 1),
             "statut": "STATUS_FULL_TIME", "equipes": [{"id": "espn-3", "name": "C3"}, {"id": "espn-4", "name": "C4"}], "stade": "S2"},
            {"espn_id": "m3", "home": "1", "away": "3", "date_utc": "2099-08-15T14:00:00Z", "score": None,
             "statut": "STATUS_SCHEDULED", "equipes": [{"id": "espn-1", "name": "C1"}, {"id": "espn-3", "name": "C3"}], "stade": "S1"},
            {"espn_id": "m4", "home": "2", "away": "4", "date_utc": "2099-08-15T16:00:00Z", "score": None,
             "statut": "STATUS_SCHEDULED", "equipes": [{"id": "espn-2", "name": "C2"}, {"id": "espn-4", "name": "C4"}], "stade": "S3"},
        ]
        _SAISONS.clear()
        _SAISONS["eng2"] = ms
        _SAISONS_ANNEE.clear()
        _SAISONS_ANNEE["eng2"] = 2026
        _JOURNEES_FAITES.clear()
        with tempfile.TemporaryDirectory() as tmp:
            dossier = os.path.join(tmp, "championnats", "eng2", "2026-27")
            os.makedirs(dossier, exist_ok=True)
            jour_doc = {
                "last_updated": "2026-08-08T20:00:00Z", "target_dates": ["2026-08-08"],
                "source": "ESPN (Opta)", "saison": "2026-27",
                "competitions": {"eng2": {
                    "id": "eng2", "name": "Championship", "short_name": "CH",
                    "matches": [
                        {"id": "espn-m1", "date": "2026-08-08", "journee": None, "matchday": "", "matchday_short": "",
                         "round": {"name": "", "type": "LEAGUE"}},
                        {"id": "espn-m2", "date": "2026-08-08", "journee": None, "matchday": "", "matchday_short": "",
                         "round": {"name": "", "type": "LEAGUE"}},
                    ],
                }},
            }
            ecrire_si_change(os.path.join(dossier, "2026-08-08.json"), jour_doc)
            ecrire_si_change(os.path.join(dossier, "index.json"), [{
                "date": "2026-08-08", "journees": [], "matchs": 2, "termines": 2, "incomplet": False,
                "par_journee": {}, "sans_journee": 2, "maj": "2026-08-08T20:00:00Z", "fichier": "2026-08-08.json",
            }])
            res = journees_saison("eng2", 2026, dossier, True)
            assert res["deduites"] == 4 and res["journees"] == {"m1": 1, "m2": 1, "m3": 2, "m4": 2}, res
            assert res["source"] == "Journées déduites du calendrier ESPN (journees_ordre.py)", res["source"]
            prog = _lire(os.path.join(dossier, "programme.json"))
            assert prog and len(prog["matchs"]) == 2 and all(x.get("journee") == 2 for x in prog["matchs"]), prog
            jr_disque = _lire(os.path.join(dossier, "journees.json"))
            assert jr_disque and jr_disque["journees"] == res["journees"], jr_disque
            maj_jour = _lire(os.path.join(dossier, "2026-08-08.json"))
            ms_maj = maj_jour["competitions"]["eng2"]["matches"]
            assert all(m["journee"] == 1 and m["matchday"] == "Journée 1" and m["matchday_short"] == "J1"
                       and m["round"] == {"name": "Journée 1", "type": "LEAGUE"} for m in ms_maj), ms_maj
            idx_maj = _lire(os.path.join(dossier, "index.json"))
            assert idx_maj[0]["journees"] == [1] and idx_maj[0]["par_journee"] == {"1": 2} and idx_maj[0]["sans_journee"] == 0, idx_maj
            # Vieillissement du maj disque : le second appel dans le même processus utilise _JOURNEES_FAITES
            jr_disque["maj"] = "2026-08-08T00:00:00Z"
            ecrire_si_change(os.path.join(dossier, "journees.json"), jr_disque)
            res2 = journees_saison("eng2", 2026, dossier, True)
            assert res2 is res, "le second appel doit renvoyer le cache mémoire _JOURNEES_FAITES"
        print("[OK] run_ligues : tests passés")
    finally:
        _SAISONS.clear(); _SAISONS.update(anc_saisons)
        _SAISONS_ANNEE.clear(); _SAISONS_ANNEE.update(anc_annees)
        _JOURNEES_FAITES.clear(); _JOURNEES_FAITES.update(anc_jf)
        ligues.equipes = anc_eq
        ligues.saison = anc_sai


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Championnats : collecte d'un jour -> dépôt de données")
    ap.add_argument("--date", help="AAAA-MM-JJ (défaut : aujourd'hui, heure UTC)")
    ap.add_argument("--du", help="première date d'une plage (avec --au)")
    ap.add_argument("--au")
    ap.add_argument("--donnees", default="../donnees-football")
    ap.add_argument("--ligues", default=",".join(ligues.LIGUES))
    ap.add_argument("--sans-journees", action="store_true", help="ne pas relire Wikipédia (cache seul)")
    ap.add_argument("--etat", action="store_true", help="écrire etat_championnats.json (collecte quotidienne)")
    ap.add_argument("--alerte", metavar="JOUR", help="alerte ntfy d'échec pour ce jour (avec --cause), sans collecte")
    ap.add_argument("--cause", default="workflow")
    ap.add_argument("--reconstituer", action="store_true", help="rejouer les jours passés de la saison sans fichier")
    ap.add_argument("--budget-min", type=float, default=40)
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
        sys.exit(0)
    if a.reconstituer:
        reconstituer(a.donnees, a.ligues.split(","), a.budget_min)
        agrege_matchs.ecrire(a.donnees)
        interet.ecrire(a.donnees)   # notes d'intérêt des matchs : jamais bloquant
        raise SystemExit(0)
    if a.alerte:
        e = os.environ
        url = f"{e.get('GITHUB_SERVER_URL', '')}/{e.get('GITHUB_REPOSITORY', '')}/actions/runs/{e.get('GITHUB_RUN_ID', '')}" \
            if e.get("GITHUB_RUN_ID") else ""
        raise SystemExit(alerter(a.alerte, a.cause, a.donnees, url))
    if a.du:
        d, fin = date.fromisoformat(a.du), date.fromisoformat(a.au or a.du)
        jours = []
        while d <= fin:
            jours.append(d.isoformat())
            d += timedelta(days=1)
    else:
        jours = [a.date or datetime.now(timezone.utc).date().isoformat()]
    for j in jours:
        b = collecter(j, a.donnees, a.ligues.split(","), not a.sans_journees)
        ecrire_saisons(a.donnees, a.ligues.split(","), j)
        if a.etat:
            ecrire_etat(a.donnees, j, b, datetime.now(timezone.utc))
    agrege_matchs.ecrire(a.donnees)   # fichier de l'onglet Matchs : jamais bloquant
    interet.ecrire(a.donnees)   # notes d'intérêt des matchs : jamais bloquant
