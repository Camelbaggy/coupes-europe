#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Résumés des matchs des clubs français et de l'équipe de France dans les compétitions INTERNATIONALES (Coupe intercontinentale,
Coupe du monde des clubs, Coupe du monde, Euro, Ligue des nations, éliminatoires, compétitions continentales…).

Même chaîne que les coupes d'Europe (`agents_flash` : dossier factuel -> Gemini rédacteur -> Gemini contrôleur, repli déterministe) ;
seul le dossier change : compétition + tour + groupe, déroulé publié quand les actions détaillées manquent (matchs ESPN), tirs au but
orientés, aucun classement (les groupes de sélections ne sont pas un classement de phase de ligue : rang et zone absents).

Cartes `french_clubs_focus` du bloc de compétition d'un fichier de jour (internationales/<comp>/<édition>/<jour>.json), au schéma des
coupes d'Europe : match_id, club_name, club_id, home_team, away_team, status, goals, ai_summary, ai_verified, summary_source
(gemini | deterministe), ia_tentatives. Règles :
- seuls les matchs TERMINÉS, complets (ni `en_attente` ni `detail_manquant`), dont une équipe est française (`is_french`) ;
- une carte Gemini n'est JAMAIS régénérée ; une carte déterministe est retentée tant que `ia_tentatives` < MAX_TENTATIVES_IA
  (3 rejets du contrôleur = +1) et qu'un résumé IA est possible (clé, budget) ; sans matière (ni déroulé ni statistiques) : déterministe définitif ;
- jamais bloquant : sans GEMINI_API_KEY, budget épuisé, quota 429 ou erreur, le résumé déterministe est écrit et la collecte continue.

Usage (rattrapage, fichiers déjà publiés, reprenable) :
  python run_internationales.py --rattraper-ia --donnees DIR [--comp ci --edition 2026] [--max-cartes 10] [--depuis 2025-06-01]
"""

import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import agents_flash
import espn
import historique
import internationales as I
import uefa

MAX_TENTATIVES_IA = historique.MAX_TENTATIVES_IA
EXCLUS = ("Reporté", "Annulé", "Arrêté", "Abandonné", "Forfait")
# Éditions rattrapées par défaut (de la plus récente à la plus ancienne) : clubs français du monde et équipe de France récents
EDITIONS_IA: List[Tuple[str, int]] = [("ci", 2026), ("ldn", 2027), ("cdm", 2026), ("cdmc", 2025), ("ldn", 2025)]
DEPUIS_DEFAUT = "2025-06-01"


def eligible(m: Dict[str, Any]) -> bool:
    """Match terminé, collecté en entier, dont une équipe est française (club ou sélection)."""
    return bool(m.get("finished") and m.get("is_french_match") and not m.get("en_attente") and not m.get("detail_manquant")
                and m.get("status") not in EXCLUS
                and (m["home_team"].get("score") is not None and m["away_team"].get("score") is not None))


def matiere(m: Dict[str, Any]) -> bool:
    """Le match a un déroulé ou des statistiques : sinon Gemini n'aurait rien de factuel à raconter (résultat seul)."""
    return bool(m.get("events") or (m.get("stats") or {}).get("all") or m.get("goals"))


def nouvelle_carte(m: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    return {"match_id": m["match_id"], "club_name": t["name"], "club_id": t.get("id"),
            "home_team": m["home_team"], "away_team": m["away_team"], "status": m.get("status"), "goals": m.get("goals") or [],
            "ai_summary": "", "ai_verified": False}


def contexte_ia(comp: str, edition: int, m: Dict[str, Any], liste: Optional[List[Dict[str, Any]]] = None
                ) -> Tuple[Dict[str, Any], List[str]]:
    """Ce que le fichier publié ne garde pas : actions UEFA détaillées (relues à l'UEFA, ou gardées en mémoire par la collecte du
    jour) et fil de commentaires ESPN. Jamais bloquant : une lecture qui échoue donne un dossier plus court, pas une erreur."""
    ctx = dict(m)
    cfg = I.COMPETITIONS[comp]
    actions = I.ACTIONS_GARDEES.get(m["match_id"])
    if actions is None and m.get("source") == I.SOURCE_UEFA:
        try:
            liste = liste if liste is not None else I.liste_edition(comp, edition) or []
            e = next((x for x in liste if x.get("uefa_id") == str(m["match_id"])), None)
            if e:
                events = uefa.fetch_events(m["match_id"])
                _, _, actions = uefa.build_events(events, e["_brut"], m["home_team"]["id"], m["away_team"]["id"])
                actions = [{k: v for k, v in a.items() if k != "sort"} for a in actions]
        except Exception as ex:
            print(f"[RÉSUMÉS INTL] actions UEFA illisibles pour {m['match_id']} : {ex}")
    if actions:
        ctx["actions"] = actions
    comments: List[str] = []
    slug = cfg.get("espn")
    try:
        eid = m.get("espn_id")
        if not eid and slug:   # match UEFA : même rapprochement strict que pour les xG (jour, score, deux équipes, un seul candidat)
            h, a = m["home_team"], m["away_team"]
            ev, _ = espn._trouver_dans(slug, m["date"], [h["name"], h.get("official_name") or ""],
                                       [a["name"], a.get("official_name") or ""], h["score"], a["score"])
            eid = (ev or {}).get("event_id")
        if eid and slug:
            comments = espn.fetch_commentary("", str(eid), slug=slug)
    except Exception as ex:
        print(f"[RÉSUMÉS INTL] fil ESPN illisible pour {m['match_id']} : {ex}")
    return ctx, comments


class Passage:
    """État d'un passage : IA encore possible (clé, budget, quota), nombre de résumés Gemini produits, plafond."""

    def __init__(self, max_ia: Optional[int] = None, avec_ia: bool = True):
        self.avec_ia = avec_ia and bool(agents_flash.GEMINI_API_KEY) and agents_flash.AI_BUDGET_SECONDS > 0
        self.max_ia = max_ia
        self.gemini = 0
        if self.avec_ia and agents_flash._DEADLINE is None:
            agents_flash._DEADLINE = time.monotonic() + agents_flash.AI_BUDGET_SECONDS

    def peut(self) -> bool:
        return self.avec_ia and (self.max_ia is None or self.gemini < self.max_ia)


def _resumer(comp: str, edition: int, nom_comp: str, carte: Dict[str, Any], m: Dict[str, Any], p: Passage,
             liste: Optional[List[Dict[str, Any]]]) -> None:
    """Remplit `ai_summary` / `summary_source` / `ia_tentatives` d'une carte (Gemini si possible, sinon déterministe)."""
    texte = None
    if p.peut() and matiere(m) and int(carte.get("ia_tentatives") or 0) < MAX_TENTATIVES_IA:
        try:
            ctx, comments = contexte_ia(comp, edition, m, liste)
            texte = agents_flash.summarize_card(nom_comp, dict(carte, raw_comments_for_llm=comments), ctx, {})
            if texte:
                p.gemini += 1
            else:   # trois rejets du contrôleur : on retentera deux fois au plus
                carte["ia_tentatives"] = int(carte.get("ia_tentatives") or 0) + 1
        except Exception as e:
            print(f"[WARN] Résumé IA indisponible pour {carte['club_name']} : {e}")
            if "429" in str(e) or "budget de temps IA épuisé" in str(e):
                print("[RÉSUMÉS INTL] quota ou budget Gemini épuisé : suite en résumés déterministes, reprise au prochain passage.")
                p.avec_ia = False
    if texte:
        carte.update(summary_source="gemini", ai_verified=True)
        carte.pop("ia_tentatives", None)
    else:
        print(f"[REPLI] Résumé déterministe pour {carte['club_name']} ({m['home_team']['name']}-{m['away_team']['name']}).")
        texte = agents_flash.build_deterministic_fallback_summary(carte, m, {})
        carte.update(summary_source="deterministe", ai_verified=True)
        if not matiere(m):
            carte["ia_tentatives"] = MAX_TENTATIVES_IA   # résultat seul : rien à confier à Gemini, définitif
    carte["ai_summary"] = " ".join(texte.split())


def appliquer(comp: str, edition: int, bloc: Dict[str, Any], precedent: Optional[Dict[str, Any]] = None,
              passage: Optional[Passage] = None, liste: Optional[List[Dict[str, Any]]] = None) -> Dict[str, int]:
    """Crée / complète `bloc["french_clubs_focus"]` pour les matchs français terminés du bloc d'un jour. `precedent` : bloc du
    même jour déjà publié (ses cartes sont reprises, une carte Gemini n'est jamais refaite). Retourne {gemini, deterministe}."""
    p = passage or Passage()
    anciennes = {(c.get("match_id"), c.get("club_name")): c
                 for c in list((precedent or {}).get("french_clubs_focus") or []) + list(bloc.get("french_clubs_focus") or [])}
    cartes: List[Dict[str, Any]] = []
    bilan = {"gemini": 0, "deterministe": 0}
    for m in bloc.get("matches") or []:
        if not eligible(m):
            continue
        for t in (m["home_team"], m["away_team"]):
            if not t.get("is_french"):
                continue
            carte = anciennes.get((m["match_id"], t["name"]))
            if carte and carte.get("summary_source") == "gemini":
                bilan["gemini"] += 1
                cartes.append(carte)
                continue
            neuve = nouvelle_carte(m, t)
            if carte and carte.get("ia_tentatives"):
                neuve["ia_tentatives"] = carte["ia_tentatives"]
            nom = f"{bloc.get('name') or I.COMPETITIONS[comp]['nom']} {bloc.get('edition_libelle') or edition}"
            _resumer(comp, edition, nom, neuve, m, p, liste)
            bilan[neuve["summary_source"]] += 1
            cartes.append(neuve)
    if cartes:
        bloc["french_clubs_focus"] = cartes
    else:
        bloc.pop("french_clubs_focus", None)
    if cartes:
        print(f"[RÉSUMÉS INTL] {comp} {edition} : {bilan['gemini']} résumé(s) Gemini, {bilan['deterministe']} déterministe(s)")
    return bilan


def a_rattraper(carte: Dict[str, Any]) -> bool:
    return carte.get("summary_source") != "gemini" and int(carte.get("ia_tentatives") or 0) < MAX_TENTATIVES_IA


def rattraper_ia(donnees: str, editions: Optional[List[Tuple[str, int]]] = None, max_cartes: int = 10,
                 depuis: str = DEPUIS_DEFAUT, avec_ia: bool = True) -> Dict[str, int]:
    """Crée / complète les cartes des fichiers de jour déjà publiés (du plus récent au plus ancien, `depuis` inclus). Reprenable :
    chaque fichier est écrit dès qu'il change ; ne touche à rien d'autre que `french_clubs_focus`. Sans clé Gemini, crée les cartes
    déterministes manquantes. Imprime et exporte `restantes` (cartes encore à confier à Gemini) et `traitees` (Gemini produits)."""
    from run_internationales import dossier_edition, _lire, ecrire_si_change   # import tardif : run_internationales importe ce module
    p = Passage(max_ia=max_cartes, avec_ia=avec_ia)
    traitees = restantes = 0
    for comp, ed in editions or EDITIONS_IA:
        dossier = dossier_edition(donnees, comp, ed)
        jours = sorted((l["date"] for l in (_lire(os.path.join(dossier, "index.json")) or [])
                        if l.get("francais") and l["date"] >= depuis), reverse=True)
        liste = None
        for j in jours:
            chemin = os.path.join(dossier, f"{j}.json")
            doc = _lire(chemin)
            bloc = ((doc or {}).get("competitions") or {}).get(comp)
            if not bloc or not any(eligible(m) for m in bloc.get("matches") or []):
                continue
            avant = json.dumps(bloc.get("french_clubs_focus"), sort_keys=True)
            cartes = bloc.get("french_clubs_focus") or []
            presentes = {(c.get("match_id"), c.get("club_name")) for c in cartes}
            manquantes = [1 for m in bloc["matches"] if eligible(m) for t in (m["home_team"], m["away_team"])
                          if t.get("is_french") and (m["match_id"], t["name"]) not in presentes]
            if manquantes or (p.peut() and any(a_rattraper(c) for c in cartes)):
                if liste is None and p.peut():
                    liste = I.liste_edition(comp, ed) or []
                g0 = p.gemini
                appliquer(comp, ed, bloc, None, p, liste)
                traitees += p.gemini - g0
                if json.dumps(bloc.get("french_clubs_focus"), sort_keys=True) != avant:
                    ecrire_si_change(chemin, doc)
                    print(f"[RÉSUMÉS INTL] {comp} {ed} {j} : fichier mis à jour")
            restantes += sum(1 for c in bloc.get("french_clubs_focus") or [] if a_rattraper(c))
    print(f"[RATTRAPAGE IA INTL] restantes={restantes} traitees={traitees}")
    sortie = os.environ.get("GITHUB_OUTPUT")
    if sortie:
        with open(sortie, "a", encoding="utf-8") as f:
            f.write(f"restantes={restantes}\ntraitees={traitees}\n")
    return {"restantes": restantes, "traitees": traitees}


# ------------------------------------------------------------------------------
# Tests (sans réseau : Gemini remplacé par une doublure)
# ------------------------------------------------------------------------------
def _test() -> None:
    import tempfile

    def eq(nom, code, score, fr):
        return {"name": nom, "official_name": nom, "id": f"id-{code}", "short": code, "score": score, "is_french": fr}

    def match(mid, h, a, hs, as_, **extra):
        m = {"match_id": mid, "date": "2026-12-16", "status": "Terminé", "finished": True, "is_french_match": h[2] or a[2],
             "home_team": eq(h[0], h[1], hs, h[2]), "away_team": eq(a[0], a[1], as_, a[2]), "phase": "finale",
             "round": {"name": "Finale de la Coupe intercontinentale"}, "tour_court": "Finale", "penalties": "",
             "events": [{"minute": 44, "minute_label": "44'", "type": "goal", "team": "home", "player": "X", "detail": "But"}],
             "goals": [{"minute": "44'", "scorer": "X", "assist": None, "team": "home", "kind": "", "score_after": "1-0"}],
             "stats": {"all": [], "1st": [], "2nd": []}, "momentum": []}
        m.update(extra)
        return m

    psg, sun, fra, tur = ("PSG", "PSG", True), ("Sundowns", "SUN", False), ("France", "FRA", True), ("Turquie", "TUR", False)
    bloc = {"name": "Coupe intercontinentale", "edition_libelle": "2026", "matches": [
        match("1", psg, sun, 1, 0), match("2", sun, tur, 1, 0, is_french_match=False),
        match("3", psg, sun, 1, 0, finished=False), match("4", psg, sun, 1, 0, en_attente=True),
        match("5", fra, tur, 1, 1, penalties="4-2", events=[], goals=[]),
        match("6", fra, psg, 2, 1, events=[{"minute": 1, "minute_label": "1'", "type": "goal", "team": "home", "player": "Y", "detail": "But"}] * 2)]}
    bloc["matches"][5]["goals"] = [{"minute": "1'", "scorer": "Y", "assist": None, "team": "home", "kind": "", "score_after": s}
                                    for s in ("1-0", "2-0")]
    assert [m["match_id"] for m in bloc["matches"] if eligible(m)] == ["1", "5", "6"]
    # dossier : tour, déroulé publié, tirs au but orientés
    names = {"home": "France", "away": "Turquie"}
    d = agents_flash.build_match_dossier("Ligue des nations 2026-27", dict(nouvelle_carte(bloc["matches"][4], bloc["matches"][4]["home_team"])),
                                         bloc["matches"][4], {})
    assert d["tour"] == "Finale de la Coupe intercontinentale" and d["tirs_au_but"] == "France 4 - 2 Turquie" and d["classement_apres_match"] is None
    assert agents_flash.deroule_publie(bloc["matches"][0], names) == ["44' — But (France) : X"]
    # repli déterministe avec tirs au but (égalité, domicile vainqueur / extérieur vainqueur)
    t = agents_flash.build_deterministic_fallback_summary(nouvelle_carte(bloc["matches"][4], bloc["matches"][4]["home_team"]), bloc["matches"][4], {})
    assert "match nul" in t and "l'emporte aux tirs au but (4-2)" in t, t
    # 1. sans Gemini : cartes déterministes, une par club français (le match 6 en a deux), rien pour les autres
    cle, ia, dl = agents_flash.GEMINI_API_KEY, agents_flash.AI_BUDGET_SECONDS, agents_flash._DEADLINE
    agents_flash.GEMINI_API_KEY = ""
    b = appliquer("ci", 2026, bloc, None, Passage())
    cartes = bloc["french_clubs_focus"]
    assert b == {"gemini": 0, "deterministe": 4} and [(c["match_id"], c["club_name"]) for c in cartes] == \
        [("1", "PSG"), ("5", "France"), ("6", "France"), ("6", "PSG")], cartes
    assert all(c["summary_source"] == "deterministe" and c["ai_summary"] and "club_rank" not in c and "club_zone" not in c for c in cartes)
    assert next(c for c in cartes if c["match_id"] == "5")["ia_tentatives"] == I_MAX_RESULTAT_SEUL
    # 2. avec Gemini (doublure) : retente les déterministes ; la carte « résultat seul » reste déterministe ; 429 = arrêt propre
    agents_flash.GEMINI_API_KEY, agents_flash.AI_BUDGET_SECONDS, agents_flash._DEADLINE = "cle", 600, None
    appels: List[str] = []
    reponses: Dict[str, Any] = {}

    def faux_resume(nom_comp, carte, match_, row, max_attempts=3):
        appels.append(carte["club_name"] + match_["match_id"])
        assert nom_comp == "Coupe intercontinentale 2026" and "raw_comments_for_llm" in carte
        r = reponses.get(carte["club_name"] + match_["match_id"], "Résumé Gemini.")
        if isinstance(r, Exception):
            raise r
        return r
    vrai = agents_flash.summarize_card
    vrai_ctx = globals()["contexte_ia"]
    agents_flash.summarize_card = faux_resume
    globals()["contexte_ia"] = lambda comp, ed, m, liste=None: (dict(m), ["[1'] commentaire"])
    try:
        reponses["France6"] = None   # trois rejets du contrôleur
        reponses["PSG6"] = RuntimeError("HTTP 429 quota")
        b = appliquer("ci", 2026, bloc, None, Passage())
        src = {(c["match_id"], c["club_name"]): c for c in bloc["french_clubs_focus"]}
        assert src[("1", "PSG")]["summary_source"] == "gemini" and src[("1", "PSG")]["ai_summary"] == "Résumé Gemini."
        assert "5France" not in appels   # résultat seul (aucun déroulé ni statistique) : jamais confié à Gemini
        assert src[("6", "France")]["summary_source"] == "deterministe" and src[("6", "France")]["ia_tentatives"] == 1
        assert src[("6", "PSG")]["summary_source"] == "deterministe" and "ia_tentatives" not in src[("6", "PSG")]   # 429 : pas un rejet
        # 3. une carte Gemini n'est jamais refaite ; une déterministe est retentée ; 3 rejets = définitif
        appels.clear()
        reponses.clear()
        reponses["France6"] = None
        for _ in range(3):
            appliquer("ci", 2026, bloc, None, Passage())
        assert "PSG1" not in appels and appels.count("France6") == 2   # 1 rejet déjà compté : deux essais encore, puis définitif
        src = {(c["match_id"], c["club_name"]): c for c in bloc["french_clubs_focus"]}
        assert src[("6", "France")]["ia_tentatives"] == 3 and src[("6", "PSG")]["summary_source"] == "gemini", src
        # plafond de résumés Gemini par passage
        for c in bloc["french_clubs_focus"]:
            c.update(summary_source="deterministe", ia_tentatives=0)
        appels.clear()
        reponses.clear()
        appliquer("ci", 2026, bloc, None, Passage(max_ia=1))
        assert len(appels) == 1
        # rattrapage de fichiers publiés : cartes créées, fichier réécrit, reprenable
        with tempfile.TemporaryDirectory() as d_:
            from run_internationales import dossier_edition, _lire, ecrire_si_change
            doc = {"last_updated": "x", "competitions": {"ci": {k: v for k, v in bloc.items() if k != "french_clubs_focus"}}}
            ch = os.path.join(dossier_edition(d_, "ci", 2026), "2026-12-16.json")
            ecrire_si_change(ch, doc)
            ecrire_si_change(os.path.join(dossier_edition(d_, "ci", 2026), "index.json"), [{"date": "2026-12-16", "francais": [{"match_id": "1"}]}])
            agents_flash.GEMINI_API_KEY = ""
            r = rattraper_ia(d_, [("ci", 2026)], 10, "2026-01-01")
            assert r["traitees"] == 0 and len(_lire(ch)["competitions"]["ci"]["french_clubs_focus"]) == 4
            agents_flash.GEMINI_API_KEY, agents_flash._DEADLINE = "cle", None
            appels.clear()
            r = rattraper_ia(d_, [("ci", 2026)], 10, "2026-01-01")
            assert r["traitees"] >= 1 and _lire(ch)["competitions"]["ci"]["french_clubs_focus"][0]["summary_source"] == "gemini"
            n = len(appels)
            rattraper_ia(d_, [("ci", 2026)], 10, "2026-01-01")
            assert len(appels) <= n + 1   # seules les cartes encore déterministes sont retentées, jamais les Gemini
    finally:
        agents_flash.summarize_card = vrai
        globals()["contexte_ia"] = vrai_ctx
        agents_flash.GEMINI_API_KEY, agents_flash.AI_BUDGET_SECONDS, agents_flash._DEADLINE = cle, ia, dl
    print("[OK] resumes_intl : tests passés")


I_MAX_RESULTAT_SEUL = MAX_TENTATIVES_IA

if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        _test()
