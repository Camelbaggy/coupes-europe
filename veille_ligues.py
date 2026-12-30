#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Veille de la collecte QUOTIDIENNE des championnats (étape 3, décision du 25/11/2026 : tous les jours, pas seulement le week-end).
Tourne dans le dépôt de données Camelbaggy/donnees-football (battement.yml : toutes les 10 min pendant ~330 min, puis se
relance ; veille_secours.yml : un passage par heure + relance du battement), avec le code de ce dépôt.

Décision (`a_lancer`, pure) pour un jour J (heure de Paris) :
  - J n'a encore aucun état publié (etat_championnats.json) et il est >= 9 h UTC : on lance (le passage enregistre les matchs
    du jour ou `aucun_match` ; la notification commune sait alors s'il faut attendre les championnats) ;
  - ESPN compte plus de matchs « prêts » (terminés, coup d'envoi il y a au moins DELAI_APRES_COUP_MIN) que l'état publié : on
    lance (un nouveau match à collecter) ;
  - sinon rien. Garde-fous : aucun passage de collecte en file ou en cours, le dernier a démarré il y a au moins SEUIL_MIN.
Jours examinés : aujourd'hui (Paris) ; hier jusqu'à 12 h UTC (matchs du soir, rattrapage d'une panne).
Coût : 2 requêtes ESPN (scoreboard) par championnat et par jour examiné, toutes les 10 min.

    python veille_ligues.py --une-fois     # un passage (veille_secours.yml)
    python veille_ligues.py --boucle 330   # battement (relance battement.yml à la fin)
    python veille_ligues.py --test
Quatrième famille, les COUPES NATIONALES (Coupe de France `cdf`, Trophée des champions `tdc`, décision du 11/12/2026) :
etat_coupes_nationales.json -> collecte_coupes_nationales.yml (env WF_COUPES) ; mêmes règles que les championnats (premier relevé du jour
>= 9 h UTC, même sans match : il rafraîchit aussi le programme ; puis prêts > termines connus, sous-dictionnaire `coupes`), sans alerte d'échec.
Environnement : GH_TOKEN (jeton du dépôt de données, actions: write), REPO (Camelbaggy/donnees-football), WF (collecte_championnats.yml).
Deux familles (ligues.FAMILLES, 26/11/2026) : principaux (etat_championnats.json -> WF) et secondaires (etat_secondaires.json ->
collecte_secondaires.yml, sans alerte d'échec) ; mêmes règles, passages indépendants.
Troisième famille, les compétitions INTERNATIONALES (étape 3 des internationales, 26/11/2026) : etat_internationales.json ->
collecte_internationales.yml (env WF_INTER). Même règle `a_lancer`, mais les matchs « prêts » viennent des listes UEFA / FIFA
(`run_internationales.editions_du_jour`, `internationales.liste_edition`) et un jour SANS match n'est jamais lancé (la plupart des
jours n'ont aucun match international). Une erreur dans une famille n'empêche jamais les autres.
Cinquième passage, l'AGENDA DES WIDGETS ANDROID (15/12/2026, `agenda_widgets.py`) : agenda/agenda.json -> agenda_widgets.yml (env WF_AGENDA),
sans état ni alerte : relancé quand le dernier passage date d'au moins `agenda_widgets.delai_min` minutes (20 min si un match commence
dans l'heure, est en cours ou vient de finir ; 3 h sinon), aucun passage en file ou en cours.
"""

import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

DELAI_APRES_COUP_MIN = 120      # identique à run_ligues.DELAI_APRES_COUP_MIN
SEUIL_MIN = 15                  # au moins 15 min entre deux passages de collecte lancés par la veille
HEURE_PREMIER_RELEVE = 9        # UTC : premier relevé d'un jour sans état
PAUSE_S = 600
WF_INTERNATIONALES = "collecte_internationales.yml"
ETAT_INTERNATIONALES = "etat_internationales.json"
WF_COUPES_NATIONALES = "collecte_coupes_nationales.yml"
ETAT_COUPES_NATIONALES = "etat_coupes_nationales.json"
COUPES_NATIONALES = ["cdf", "tdc", "fac", "dfb", "cit", "cdr"]
WF_AGENDA = "agenda_widgets.yml"
WF_VIDEOS = "videos.yml"                   # résumés vidéo officiels (videos_matchs.py)
WF_TRANSFERTS = "transferts_recents.yml"   # alertes de transferts (alertes_transferts.py)
FICHIER_AGENDA = "agenda/agenda.json"
API = "https://api.github.com"

try:
    from zoneinfo import ZoneInfo
    PARIS = ZoneInfo("Europe/Paris")
except Exception:  # pragma: no cover
    PARIS = dt.timezone(dt.timedelta(hours=1))


def jours_a_examiner(maintenant: dt.datetime) -> List[str]:
    auj = maintenant.astimezone(PARIS).date()
    jours = [auj.isoformat()]
    if maintenant.hour < 12:
        jours.insert(0, (auj - dt.timedelta(days=1)).isoformat())
    return jours


def prets_espn(matchs: List[Dict[str, Any]], maintenant: dt.datetime) -> int:
    """Matchs terminés dont le coup d'envoi date d'au moins DELAI_APRES_COUP_MIN (reportés / annulés exclus)."""
    n = 0
    for m in matchs:
        if not m.get("finished") or m.get("status") in ("Reporté", "Annulé"):
            continue
        try:
            coup = dt.datetime.fromisoformat((m.get("date_utc") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if maintenant >= coup + dt.timedelta(minutes=DELAI_APRES_COUP_MIN):
            n += 1
    return n


def a_lancer(jour: str, maintenant: dt.datetime, etat: Dict[str, Any], prets: Optional[int],
             cle: str = "ligues") -> Tuple[bool, str]:
    """(lancer ?, raison). `prets` = matchs prêts selon ESPN (None = source illisible). `cle` : sous-dictionnaire de l'état du
    jour qui porte les `termines` par compétition (« ligues » pour les championnats, « comps » pour les internationales)."""
    e = etat.get(jour)
    if e is None:
        if maintenant.hour >= HEURE_PREMIER_RELEVE or jour < maintenant.astimezone(PARIS).date().isoformat():
            return True, f"{jour} : aucun état publié, premier relevé"
        return False, f"{jour} : aucun état, premier relevé après {HEURE_PREMIER_RELEVE} h UTC"
    connus = sum((l.get("termines") or 0) for l in (e.get(cle) or {}).values())
    if prets is None:
        return False, f"{jour} : source illisible, rien à faire"
    if prets > connus:
        return True, f"{jour} : {prets} match(s) prêt(s) selon ESPN, {connus} collecté(s)"
    return False, f"{jour} : à jour ({connus} collecté(s), {e.get('statut')})"


# ------------------------------------------------------------------------------
# GitHub (API REST, jeton du dépôt) et ESPN
# ------------------------------------------------------------------------------
def gh(methode: str, chemin: str, corps: Optional[Dict[str, Any]] = None, brut: bool = False) -> Any:
    req = urllib.request.Request(API + chemin, method=methode, data=json.dumps(corps).encode() if corps else None,
                                 headers={"Authorization": f"Bearer {os.environ.get('GH_TOKEN', '')}",
                                          "Accept": "application/vnd.github.raw" if brut else "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "veille-championnats"})
    with urllib.request.urlopen(req, timeout=30) as r:
        txt = r.read().decode("utf-8")
        return json.loads(txt) if txt else None


def etat_publie(repo: str, fichier: str = "etat_championnats.json") -> Optional[Dict[str, Any]]:
    try:
        return gh("GET", f"/repos/{repo}/contents/{fichier}?ref=main", brut=True) or {}
    except urllib.error.HTTPError as e:
        return {} if e.code == 404 else None
    except Exception:
        return None


def passages(repo: str, wf: str) -> Optional[List[Dict[str, Any]]]:
    try:
        return (gh("GET", f"/repos/{repo}/actions/workflows/{wf}/runs?per_page=10") or {}).get("workflow_runs") or []
    except Exception:
        return None


def lancer(repo: str, wf: str, inputs: Dict[str, str]) -> bool:
    try:
        gh("POST", f"/repos/{repo}/actions/workflows/{wf}/dispatches", {"ref": "main", "inputs": inputs})
        return True
    except Exception as e:
        print(f"[VEILLE-LIGUES] relance impossible : {e}")
        return False


def matchs_espn(jour: str, lgs: Optional[List[str]] = None) -> Optional[List[Dict[str, Any]]]:
    import ligues
    cibles = lgs or ligues.PRINCIPAUX
    if any(k in COUPES_NATIONALES for k in lgs or []):
        import coupes_nationales
        coupes_nationales.enregistrer([k for k in (lgs or []) if k in COUPES_NATIONALES])
    out, vus, nb_ok = [], set(), 0
    veille = (dt.date.fromisoformat(jour) - dt.timedelta(days=1)).isoformat()
    for lg in cibles:
        evs_lg: List[Dict[str, Any]] = []
        lg_ok = True
        for j in (veille, jour):
            evs, st = ligues.scoreboard(lg, j)
            if st != "ok":
                if len(cibles) == 1:
                    return None
                print(f"[WARN] veille : {lg} {j} illisible")
                lg_ok = False
                break
            evs_lg.extend(evs)
        if not lg_ok:
            continue
        nb_ok += 1
        if lg in COUPES_NATIONALES:   # tours absents d'ESPN (Coupe de France : 6e tour, FotMob) ; lecture illisible = rien d'ajouté
            try:
                evs_lg_jour = [e for e in evs_lg if ligues._jour_paris(e.get("date", "")) == jour]
                fm, _ = coupes_nationales.fotmob_du_jour(lg, jour, evs_lg_jour)
            except Exception as e:
                print(f"[WARN] veille : FotMob {lg} {jour} illisible ({type(e).__name__})")
                fm = []
            for m in fm:
                mid = m.get("match_id")
                if mid and mid not in vus:
                    vus.add(mid)
                    out.append(m)
        for ev in evs_lg:
            if lg in COUPES_NATIONALES and not coupes_nationales.tour_inclus(lg, coupes_nationales.slug_tour(ev)):
                continue
            m = ligues.match_de_base(lg, ev)
            mid = m.get("espn_id") or m.get("fm_id") or m.get("match_id")
            if m["date"] == jour and mid and mid not in vus:
                vus.add(mid)
                out.append(m)
    if nb_ok == 0:
        return None
    return out


def lancer_collecte(repo: str, wf: str, jour: str, maintenant: dt.datetime) -> bool:
    """Lance `wf` pour `jour` si aucun passage n'est en file ou en cours et si le dernier date d'au moins SEUIL_MIN."""
    runs = passages(repo, wf)
    if runs is None:
        print("[VEILLE-LIGUES] liste des passages illisible : rien à faire")
        return False
    if any(r.get("status") != "completed" for r in runs):
        print("[VEILLE-LIGUES] un passage de collecte est en file ou en cours : rien à faire")
        return False
    if runs:
        age = (maintenant - dt.datetime.fromisoformat(runs[0]["created_at"].replace("Z", "+00:00"))).total_seconds() / 60
        if age < SEUIL_MIN:
            print(f"[VEILLE-LIGUES] dernier passage il y a {age:.0f} min (< {SEUIL_MIN}) : rien à faire")
            return False
    if lancer(repo, wf, {"date": jour}):
        print(f"[VEILLE-LIGUES] collecte lancée pour {jour}")
        return True
    return False


def agenda_a_lancer(agenda: Optional[Dict[str, Any]], runs: Optional[List[Dict[str, Any]]], maintenant: dt.datetime) -> Tuple[bool, str]:
    """Décision pure : relancer le workflow de l'agenda des widgets ? `runs` = derniers passages (le plus récent d'abord) ou None si illisibles."""
    import agenda_widgets
    if runs is None:
        return False, "agenda : liste des passages illisible"
    if any(r.get("status") != "completed" for r in runs):
        return False, "agenda : un passage est en file ou en cours"
    delai = agenda_widgets.delai_min(agenda or None, maintenant)
    if runs:
        age = (maintenant - dt.datetime.fromisoformat(runs[0]["created_at"].replace("Z", "+00:00"))).total_seconds() / 60
        if age < delai:
            return False, f"agenda : dernier passage il y a {age:.0f} min (< {delai})"
    return True, f"agenda : passage nécessaire (délai {delai} min)"


def passage_agenda(repo: str, wf: str, maintenant: Optional[dt.datetime] = None) -> None:
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    agenda = etat_publie(repo, FICHIER_AGENDA)
    if agenda is None:
        print("[VEILLE-LIGUES] agenda illisible : rien à faire")
        return
    ok, raison = agenda_a_lancer(agenda, passages(repo, wf), maintenant)
    print(f"[VEILLE-LIGUES] {raison}")
    if ok and lancer(repo, wf, {}):
        print("[VEILLE-LIGUES] agenda des widgets lancé")


def transferts_a_lancer(runs: Optional[List[Dict[str, Any]]], maintenant: dt.datetime) -> Tuple[bool, str]:
    """Décision pure : relancer le relevé des transferts récents (alertes de l'appli) ? Cadence : `alertes_transferts.delai_min`."""
    import alertes_transferts
    if runs is None:
        return False, "transferts : liste des passages illisible"
    if any(r.get("status") != "completed" for r in runs):
        return False, "transferts : un passage est en file ou en cours"
    delai = alertes_transferts.delai_min(maintenant)
    if runs:
        age = (maintenant - dt.datetime.fromisoformat(runs[0]["created_at"].replace("Z", "+00:00"))).total_seconds() / 60
        if age < delai - 5:   # la veille passe toutes les 10 min : sans marge, 60 min deviendraient 70
            return False, f"transferts : dernier relevé il y a {age:.0f} min (< {delai})"
    return True, f"transferts : relevé nécessaire (délai {delai} min)"


def passage_transferts(repo: str, wf: str, maintenant: Optional[dt.datetime] = None) -> None:
    ok, raison = transferts_a_lancer(passages(repo, wf), maintenant or dt.datetime.now(dt.timezone.utc))
    print(f"[VEILLE-LIGUES] {raison}")
    if ok and lancer(repo, wf, {}):
        print("[VEILLE-LIGUES] relevé des transferts lancé")


def videos_a_lancer(runs: Optional[List[Dict[str, Any]]], maintenant: dt.datetime) -> Tuple[bool, str]:
    """Décision pure : relancer le relevé des résumés vidéo ? Toutes les heures (les résumés paraissent dans les heures qui suivent un match), 3 h la nuit (1 h - 7 h UTC)."""
    if runs is None:
        return False, "vidéos : liste des passages illisible"
    if any(r.get("status") != "completed" for r in runs):
        return False, "vidéos : un passage est en file ou en cours"
    delai = 180 if 1 <= maintenant.hour < 7 else 60
    if runs:
        age = (maintenant - dt.datetime.fromisoformat(runs[0]["created_at"].replace("Z", "+00:00"))).total_seconds() / 60
        if age < delai - 5:
            return False, f"vidéos : dernier relevé il y a {age:.0f} min (< {delai})"
    return True, f"vidéos : relevé nécessaire (délai {delai} min)"


def passage_videos(repo: str, wf: str, maintenant: Optional[dt.datetime] = None) -> None:
    ok, raison = videos_a_lancer(passages(repo, wf), maintenant or dt.datetime.now(dt.timezone.utc))
    print(f"[VEILLE-LIGUES] {raison}")
    if ok and lancer(repo, wf, {}):
        print("[VEILLE-LIGUES] relevé des résumés vidéo lancé")


def un_passage(repo: str, wf: str, maintenant: Optional[dt.datetime] = None) -> None:
    """Un passage pour chaque famille (principaux : `wf`, alerte d'échec ; secondaires : collecte_secondaires.yml, sans alerte)."""
    import ligues
    for nom, fam in ligues.FAMILLES.items():
        print(f"[VEILLE-LIGUES] — {nom} —")
        try:
            passage_famille(repo, wf if nom == "principaux" else fam["workflow"], fam["etat"], fam["ligues"], maintenant)
        except Exception as e:
            print(f"[VEILLE-LIGUES] {nom} : passage en erreur ({e})")
    print("[VEILLE-LIGUES] — coupes nationales —")
    try:
        passage_famille(repo, os.environ.get("WF_COUPES", WF_COUPES_NATIONALES), ETAT_COUPES_NATIONALES, COUPES_NATIONALES,
                        maintenant, cle="coupes")
    except Exception as e:
        print(f"[VEILLE-LIGUES] coupes nationales : passage en erreur ({e})")
    print("[VEILLE-LIGUES] — internationales —")
    try:
        passage_internationales(repo, os.environ.get("WF_INTER", WF_INTERNATIONALES), maintenant)
    except Exception as e:
        print(f"[VEILLE-LIGUES] internationales : passage en erreur ({e})")
    print("[VEILLE-LIGUES] — agenda des widgets —")
    try:
        passage_agenda(repo, os.environ.get("WF_AGENDA", WF_AGENDA), maintenant)
    except Exception as e:
        print(f"[VEILLE-LIGUES] agenda : passage en erreur ({e})")
    print("[VEILLE-LIGUES] — transferts récents —")
    try:
        passage_transferts(repo, os.environ.get("WF_TRANSFERTS", WF_TRANSFERTS), maintenant)
    except Exception as e:
        print(f"[VEILLE-LIGUES] transferts : passage en erreur ({e})")
    print("[VEILLE-LIGUES] — résumés vidéo —")
    try:
        passage_videos(repo, os.environ.get("WF_VIDEOS", WF_VIDEOS), maintenant)
    except Exception as e:
        print(f"[VEILLE-LIGUES] vidéos : passage en erreur ({e})")


def prets_internationaux(entrees: List[Dict[str, Any]], maintenant: dt.datetime) -> int:
    """Matchs terminés (listes UEFA / FIFA) dont le coup d'envoi date d'au moins DELAI_APRES_COUP_MIN ; reportés / annulés exclus."""
    n = 0
    for e in entrees:
        if not e.get("fini") or e.get("statut") in ("Reporté", "Annulé"):
            continue
        try:
            coup = dt.datetime.fromisoformat((e.get("debut") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if maintenant >= coup + dt.timedelta(minutes=DELAI_APRES_COUP_MIN):
            n += 1
    return n


def a_lancer_internationales(jour: str, maintenant: dt.datetime, etat: Dict[str, Any],
                             entrees: Optional[List[Dict[str, Any]]]) -> Tuple[bool, str]:
    """(lancer ?, raison) pour les compétitions internationales. `entrees` = matchs du jour d'après les listes UEFA / FIFA
    (reportés / annulés exclus ; None = listes illisibles). Un jour SANS match n'est jamais lancé, même sans état publié (la plupart
    des jours n'ont aucun match international) ; sinon mêmes règles que les championnats (`a_lancer`, état = `comps`)."""
    if entrees is None:
        return False, f"{jour} : listes UEFA / FIFA illisibles, rien à faire"
    if not entrees:
        return False, f"{jour} : aucun match international"
    return a_lancer(jour, maintenant, etat, prets_internationaux(entrees, maintenant), "comps")


def passage_internationales(repo: str, wf: str, maintenant: Optional[dt.datetime] = None,
                            liste_fn: Optional[Callable[[str, int], Optional[List[Dict[str, Any]]]]] = None,
                            etat: Optional[Dict[str, Any]] = None) -> None:
    """Un passage de la famille « internationales » (etat_internationales.json -> collecte_internationales.yml). Éditions
    candidates : `run_internationales.editions_candidates` ; une édition sans match le jour est retenue 1 h comme telle (cache)."""
    import internationales
    import run_internationales
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    if etat is None:
        etat = etat_publie(repo, ETAT_INTERNATIONALES)
    if etat is None:
        print(f"[VEILLE-LIGUES] {ETAT_INTERNATIONALES} illisible : rien à faire")
        return
    internationales._UEFA.clear()   # listes UEFA relues à chaque passage (statuts et scores changent ; le battement dure 330 min)
    for jour in jours_a_examiner(maintenant):
        trouvees, illisibles = run_internationales.editions_du_jour(jour, liste_fn, cache_negatif=True)
        entrees = None if illisibles and not trouvees else \
            [e for _, _, liste in trouvees for e in run_internationales.entrees_du_jour(liste, jour)]
        ok, raison = a_lancer_internationales(jour, maintenant, etat, entrees)
        print(f"[VEILLE-LIGUES] {raison}")
        if not ok:
            continue
        lancer_collecte(repo, wf, jour, maintenant)
        return


def passage_famille(repo: str, wf: str, fichier_etat: str, lgs: List[str], maintenant: Optional[dt.datetime] = None,
                    cle: str = "ligues", matchs_fn: Optional[Callable[[str, Optional[List[str]]], Optional[List[Dict[str, Any]]]]] = None,
                    etat: Optional[Dict[str, Any]] = None) -> None:
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    if etat is None:
        etat = etat_publie(repo, fichier_etat)
    if etat is None:
        print(f"[VEILLE-LIGUES] {fichier_etat} illisible : rien à faire")
        return
    for jour in jours_a_examiner(maintenant):
        ms = (matchs_fn or matchs_espn)(jour, lgs)
        ok, raison = a_lancer(jour, maintenant, etat, None if ms is None else prets_espn(ms, maintenant), cle)
        print(f"[VEILLE-LIGUES] {raison}")
        if not ok:
            continue
        lancer_collecte(repo, wf, jour, maintenant)
        return   # un jour par passage (la concurrence du workflow sérialise de toute façon)


def boucle(repo: str, wf: str, duree_min: int) -> None:
    debut = time.monotonic()
    n = 0
    while True:
        n += 1
        print(f"[BATTEMENT] passage {n}, {int((time.monotonic() - debut) / 60)} min, {dt.datetime.now(dt.timezone.utc):%H:%M} UTC")
        try:
            un_passage(repo, wf)
        except Exception as e:
            print(f"[BATTEMENT] passage en erreur : {e}")
        if time.monotonic() - debut + PAUSE_S >= duree_min * 60:
            break
        time.sleep(PAUSE_S)
    runs = passages(repo, "battement.yml") or []
    autres = [r for r in runs if r.get("status") != "completed" and str(r.get("id")) != os.environ.get("GITHUB_RUN_ID")]
    if autres:
        print("[BATTEMENT] un autre battement est en file ou en cours : pas de relance")
    elif lancer(repo, "battement.yml", {}):
        print("[BATTEMENT] durée atteinte : battement.yml relancé")


def _test() -> None:
    u = dt.timezone.utc
    t = dt.datetime(2026, 11, 22, 21, 0, tzinfo=u)
    assert jours_a_examiner(t) == ["2026-11-22"]
    assert jours_a_examiner(dt.datetime(2026, 11, 23, 8, 0, tzinfo=u)) == ["2026-11-22", "2026-11-23"]
    ms = [{"finished": True, "date_utc": "2026-11-22T18:00Z", "status": "Terminé"},
          {"finished": True, "date_utc": "2026-11-22T19:30Z", "status": "Terminé"},   # moins de 2 h : pas prêt
          {"finished": False, "date_utc": "2026-11-22T20:00Z", "status": "En cours"},
          {"finished": True, "date_utc": "2026-11-22T14:00Z", "status": "Reporté"}]
    assert prets_espn(ms, t) == 1
    assert a_lancer("2026-11-22", t, {}, 1)[0] is True
    assert a_lancer("2026-11-22", dt.datetime(2026, 11, 22, 6, 0, tzinfo=u), {}, 0)[0] is False
    e = {"2026-11-22": {"statut": "partiel", "ligues": {"fl1": {"termines": 1, "matchs": 3}}}}
    assert a_lancer("2026-11-22", t, e, 1)[0] is False
    assert a_lancer("2026-11-22", t, e, 2)[0] is True
    assert a_lancer("2026-11-22", t, e, None)[0] is False
    # --- internationales ---
    def ent(debut, fini, statut="Terminé"):
        return {"debut": debut, "fini": fini, "statut": statut}
    J = "2026-11-15"
    soir = dt.datetime(2026, 11, 15, 21, 0, tzinfo=u)
    M = [ent("2026-11-15T17:00:00Z", True), ent("2026-11-15T19:45:00Z", True),   # le 2e n'est pas prêt (< 2 h)
         ent("2026-11-15T20:00:00Z", False, "En cours"), ent("2026-11-15T14:00:00Z", True, "Reporté")]
    assert prets_internationaux(M, soir) == 1
    assert prets_internationaux(M, dt.datetime(2026, 11, 15, 22, 0, tzinfo=u)) == 2
    assert prets_internationaux([ent("", True)], soir) == 0
    # jour sans match international : jamais lancé, même sans état publié et tard dans la journée
    assert a_lancer_internationales(J, soir, {}, [])[0] is False
    assert a_lancer_internationales(J, soir, {}, None)[0] is False                       # listes illisibles
    # jour avec match, aucun état publié : premier relevé (>= 9 h UTC) ; avant 9 h, le jour même : attendre
    assert a_lancer_internationales(J, soir, {}, M)[0] is True
    assert a_lancer_internationales(J, dt.datetime(2026, 11, 15, 6, 0, tzinfo=u), {}, M)[0] is False
    assert a_lancer_internationales(J, dt.datetime(2026, 11, 16, 6, 0, tzinfo=u), {}, M)[0] is True     # jour passé sans état
    # état publié : nouveau match prêt > termines connus
    etat_i = {J: {"statut": "partiel", "comps": {"ldn": {"termines": 1, "matchs": 3}}}}
    assert a_lancer_internationales(J, soir, etat_i, M)[0] is False                      # 1 prêt, 1 connu
    assert a_lancer_internationales(J, dt.datetime(2026, 11, 15, 22, 0, tzinfo=u), etat_i, M)[0] is True
    etat_2 = {J: {"statut": "partiel", "comps": {"ldn": {"termines": 1, "matchs": 2}, "cdm": {"termines": 1, "matchs": 1}}}}
    assert a_lancer_internationales(J, dt.datetime(2026, 11, 15, 22, 0, tzinfo=u), etat_2, M)[0] is False   # 2 prêts, 2 connus
    # `a_lancer` des championnats inchangé par le paramètre `cle`
    assert a_lancer("2026-11-22", t, {"2026-11-22": {"ligues": {"fl1": {"termines": 1}}}}, 2)[0] is True
    # passage complet sans réseau : listes injectées, `lancer_collecte` simulé
    import run_internationales as R
    lance: List[str] = []
    global lancer_collecte
    reel = lancer_collecte
    lancer_collecte = lambda repo, wf, jour, maint: lance.append(f"{wf}:{jour}") or True   # noqa: E731
    try:
        listes = {("ldn", 2027): [{"jour": J, "statut": "Terminé", "fini": True, "debut": "2026-11-15T17:00:00Z", "phase": "groupes"}]}
        R._SANS_MATCH.clear()
        passage_internationales("r", "collecte_internationales.yml", soir, lambda c, e: listes.get((c, e), []), {})
        assert lance == [f"collecte_internationales.yml:{J}"], lance
        lance.clear()
        passage_internationales("r", "collecte_internationales.yml", soir, lambda c, e: listes.get((c, e), []),
                                {J: {"comps": {"ldn": {"termines": 1, "matchs": 1}}}})
        assert lance == []                                                                 # à jour
        R._SANS_MATCH.clear()
        passage_internationales("r", "collecte_internationales.yml", soir, lambda c, e: None, {})
        assert lance == []                                                                 # tout illisible : rien
    finally:
        lancer_collecte = reel
        R._SANS_MATCH.clear()
    # --- coupes nationales : même règle, sous-dictionnaire `coupes` de l'état ---
    J2 = "2026-12-19"
    soir2 = dt.datetime(2026, 12, 19, 22, 30, tzinfo=u)
    prets = [{"finished": True, "date_utc": "2026-12-19T19:45Z", "status": "Terminé"},
             {"finished": True, "date_utc": "2026-12-19T20:00Z", "status": "Terminé"}]
    e_cn = {J2: {"statut": "partiel", "coupes": {"cdf": {"termines": 1, "matchs": 3}}}}
    assert a_lancer(J2, soir2, e_cn, prets_espn(prets, soir2), "coupes")[0] is True      # 2 prêts, 1 connu
    assert a_lancer(J2, soir2, e_cn, prets_espn(prets[:1], soir2), "coupes")[0] is False
    # un jour sans état : premier relevé dès 9 h UTC même sans match (il rafraîchit le programme)
    assert a_lancer("2026-12-20", dt.datetime(2026, 12, 20, 10, tzinfo=u), e_cn, 0, "coupes")[0] is True
    lance2: List[str] = []
    reel2 = lancer_collecte
    lancer_collecte = lambda repo, wf, jour, maint: lance2.append(f"{wf}:{jour}") or True   # noqa: E731
    try:
        passage_famille("r", WF_COUPES_NATIONALES, ETAT_COUPES_NATIONALES, COUPES_NATIONALES, soir2, "coupes",
                        lambda j, l: prets if j == J2 else [], e_cn)
        assert lance2 == [f"{WF_COUPES_NATIONALES}:{J2}"], lance2
        lance2.clear()
        passage_famille("r", WF_COUPES_NATIONALES, ETAT_COUPES_NATIONALES, COUPES_NATIONALES, soir2, "coupes",
                        lambda j, l: prets, {J2: {"statut": "complet", "coupes": {"cdf": {"termines": 2, "matchs": 2}}}})
        assert lance2 == []
        passage_famille("r", WF_COUPES_NATIONALES, ETAT_COUPES_NATIONALES, COUPES_NATIONALES, soir2, "coupes", lambda j, l: None, e_cn)
        assert lance2 == []                                                                # ESPN illisible : rien
    finally:
        lancer_collecte = reel2
    import coupes_nationales
    coupes_nationales.enregistrer()
    import ligues
    assert "cdf" not in ligues.PRINCIPAUX and "cdf" not in ligues.SECONDAIRES
    assert WF_COUPES_NATIONALES == "collecte_coupes_nationales.yml" and ETAT_COUPES_NATIONALES == coupes_nationales.ETAT
    # --- agenda des widgets ---
    ag = {"matchs": [{"d": "2026-12-15T20:00Z", "s": "A"}]}
    run = lambda h, m, st="completed": {"status": st, "created_at": f"2026-12-15T{h:02d}:{m:02d}:00Z"}
    t0 = dt.datetime(2026, 12, 15, 20, 30, tzinfo=u)
    assert agenda_a_lancer(ag, [run(20, 5)], t0)[0] is True                       # match en cours, dernier passage il y a 25 min
    assert agenda_a_lancer(ag, [run(20, 15)], t0)[0] is False                     # il y a 15 min seulement
    assert agenda_a_lancer(ag, [run(20, 5, "in_progress")], t0)[0] is False       # passage en cours
    assert agenda_a_lancer(ag, [run(20, 5)], dt.datetime(2026, 12, 15, 8, 30, tzinfo=u))[0] is False   # hors fenêtre : toutes les 3 h
    assert agenda_a_lancer(ag, [run(5, 0)], dt.datetime(2026, 12, 15, 8, 30, tzinfo=u))[0] is True
    assert agenda_a_lancer({}, [], t0)[0] is True and agenda_a_lancer(ag, None, t0)[0] is False   # premier passage ; liste illisible
    assert WF_AGENDA == "agenda_widgets.yml"
    # transferts récents : 60 min en mercato (marge de 5), 6 h hors mercato, jamais deux passages à la fois
    assert transferts_a_lancer([run(20, 5)], dt.datetime(2026, 12, 15, 21, 0, tzinfo=u))[0] is True
    assert transferts_a_lancer([run(20, 5)], dt.datetime(2026, 12, 15, 20, 55, tzinfo=u))[0] is False
    assert transferts_a_lancer([run(20, 5, "in_progress")], dt.datetime(2026, 12, 15, 23, 0, tzinfo=u))[0] is False
    assert transferts_a_lancer([], t0)[0] is True and transferts_a_lancer(None, t0)[0] is False
    # résumés vidéo : toutes les heures, 3 h la nuit
    assert videos_a_lancer([run(20, 5)], dt.datetime(2026, 12, 15, 21, 0, tzinfo=u))[0] is True and videos_a_lancer([run(20, 5)], t0)[0] is False
    assert videos_a_lancer([run(1, 0)], dt.datetime(2026, 12, 15, 3, 0, tzinfo=u))[0] is False and videos_a_lancer([run(1, 0)], dt.datetime(2026, 12, 15, 4, 0, tzinfo=u))[0] is True
    assert videos_a_lancer([run(20, 5, "queued")], dt.datetime(2026, 12, 15, 23, 0, tzinfo=u))[0] is False and videos_a_lancer(None, t0)[0] is False and videos_a_lancer([], t0)[0] is True
    print("[OK] veille_ligues : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Veille de la collecte quotidienne des championnats")
    ap.add_argument("--une-fois", action="store_true")
    ap.add_argument("--boucle", type=int, metavar="MIN")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    repo = os.environ.get("REPO", "Camelbaggy/donnees-football")
    wf = os.environ.get("WF", "collecte_championnats.yml")
    if a.test:
        _test()
    elif a.boucle:
        boucle(repo, wf, a.boucle)
    elif a.une_fois:
        un_passage(repo, wf)
    else:
        ap.print_help()
        sys.exit(1)
