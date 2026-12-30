#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Coupes nationales françaises : Coupe de France (`cdf`) et Trophée des champions (`tdc`). Décisions du propriétaire du 11/12/2026 :
Coupe de France à partir du 7e tour (ce qu'ESPN `fra.coupe_de_france` publie ; rien avant), Trophée des champions (`fra.super_cup`) ;
flux RÉDUIT (`flux: "reduit"`, `source: "ESPN"` : ni momentum, ni stats par mi-temps, ni notes, ni xG).

Mesures ESPN du 11/12/2026 : 7e / 8e tours 2026-27 = score, statut, tirs au but, stade et heure seulement (aucun événement, aucune compo,
aucune stat sur 136 matchs sur 137) ; à partir des 32es : buts, cartons, remplacements (`plays` clés), compos, stats d'équipe sur ~10 %
des matchs (télévisés). Un match sans détail porte `buts_incomplets` quand ses buts reconstitués ne retrouvent pas le score : jamais de
valeur inventée.

Disposition (dossier `--donnees`, dépôt Camelbaggy/donnees-football, servi par GitHub Pages) :
    coupes/<cle>/<édition>/<AAAA-MM-JJ>.json   matchs du jour (schéma des coupes : une seule compétition `cle`), jour = heure de Paris
    coupes/<cle>/<édition>/index.json          [{date, matchs, termines, par_tour, tours, pro, maj, fichier}], date décroissante
    coupes/<cle>/<édition>/programme.json      matchs À VENIR connus d'ESPN (scoreboard jour par jour, PROGRAMME_JOURS jours)
    coupes/index.json                          {cle: {nom, editions[], defaut}}
    coupes/clubs_pro.json                      clubs de Ligue 1 / Ligue 2 de la saison (ids ESPN, cache quotidien)
    etat_coupes_nationales.json                {jour: {statut, coupes: {cle: {edition, statut, matchs, termines, tours, pro}}, maj}}
`<édition>` = libellé de la SOURCE : `season.year` ESPN (Coupe de France 2026 -> « 2026-27 » ; Trophée des champions : « 2025 » pour le
match joué le 8 janvier 2026, édition 2025 d'ESPN, et « 2026 » pour celui du 16 août 2026). Tour = `season.slug` ESPN traduit (`TOURS`) ;
un slug inconnu ne donne aucun libellé (jamais deviné). Les tours futurs ne sont connus qu'après le tirage : jamais devinés.

    python coupes_nationales.py --date 2026-11-15 --donnees ../donnees-football [--coupes cdf,tdc] [--etat]
    python coupes_nationales.py --reconstituer --donnees DIR [--budget-min 40] [--du AAAA-MM-JJ]   # jours passés sans fichier
    python coupes_nationales.py --test                                                                # sans réseau (fixtures réelles allégées)

`cdf` et `tdc` sont enregistrés dans `ligues.LIGUES` À LA DEMANDE (`enregistrer`, dans CE processus seulement, comme les clés
`int-<comp>` des internationales) : `completer_match` est réutilisé tel quel, et les championnats (`ligues.LIGUES` itéré par
`run_ligues`, `fiches_ligues`, `classement_ligue`) ne voient jamais ces deux coupes.
"""

import argparse
import json
import os
import re
import tempfile
import time
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import ligues
import agrege_matchs
import interet

SOURCE = "ESPN"
COUPES_FR = ["cdf", "tdc"]
COUPES: Dict[str, Dict[str, Any]] = {
    "cdf": {"slug": "fra.coupe_de_france", "nom": "Coupe de France", "court": "CdF", "country": "FRA", "country_name": "France",
            "flux": "reduit", "ligues_pro": ("fl1", "fl2"), "labels_pro": ("L1", "L2")},
    "tdc": {"slug": "fra.super_cup", "nom": "Trophée des champions", "court": "TdC", "country": "FRA", "country_name": "France",
            "flux": "reduit", "ligues_pro": ("fl1", "fl2"), "labels_pro": ("L1", "L2")},
    "fac": {"slug": "eng.fa", "nom": "FA Cup", "court": "FAC", "country": "ENG", "country_name": "Angleterre",
            "flux": "complet", "tours_inclus": {"third-round", "fourth-round", "fifth-round", "quarterfinals", "semifinals", "final"},
            "ligues_pro": ("pl", "eng2"), "labels_pro": ("PL", "CH")},
    "dfb": {"slug": "ger.dfb_pokal", "nom": "DFB-Pokal", "court": "DFB", "country": "GER", "country_name": "Allemagne",
            "flux": "reduit", "tours_exclus": set(), "ligues_pro": ("bl", "bl2"), "labels_pro": ("BL", "BL2")},
    "cit": {"slug": "ita.coppa_italia", "nom": "Coppa Italia", "court": "CI", "country": "ITA", "country_name": "Italie",
            "flux": "reduit", "tours_exclus": set(), "ligues_pro": ("sa", "sb"), "labels_pro": ("SA", "SB")},
    "cdr": {"slug": "esp.copa_del_rey", "nom": "Copa del Rey", "court": "CdR", "country": "ESP", "country_name": "Espagne",
            "flux": "reduit", "tours_exclus": {"qualifying-round"}, "ligues_pro": ("liga", "ll2"), "labels_pro": ("Liga", "LL2")},
}
ORDINAUX = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"]
# season.slug ESPN -> libellé français. Les 32es de finale (64 équipes) sont « round-of-64 » chez ESPN (mesuré sur 2025-26 : 32 matchs).
TOURS: Dict[str, str] = {"qualifying-round": "Tour de qualification", "preliminary-round": "Tour préliminaire"}
TOURS.update({f"{o}-round": ("1er tour" if i == 0 else f"{i + 1}e tour") for i, o in enumerate(ORDINAUX)})
TOURS.update({"round-of-128": "64es de finale", "round-of-64": "32es de finale", "round-of-32": "16es de finale",
              "round-of-16": "8es de finale", "quarterfinals": "Quarts de finale", "semifinals": "Demi-finales", "final": "Finale"})
TOURS_ORDRE = list(TOURS)                               # ordre chronologique des tours
TOURS_REGIONAUX = {f"{o}-round" for o in ORDINAUX}      # tours 1 à 8 : une majorité de clubs amateurs (règles de notification)
TOURS_DIRECT = {"quarterfinals", "semifinals", "final"}  # alertes en direct de la Coupe de France : quarts de finale et au-delà
PROGRAMME_JOURS = 21                                    # horizon du programme (un scoreboard ESPN par jour)
DELAI_APRES_COUP_MIN = 120                              # un match terminé n'est collecté que 2 h après son coup d'envoi
GARDE_JOURS = 60
EXCLUS_COMPTE = ("Reporté", "Annulé", "Arrêté", "Abandonné")
ETAT = "etat_coupes_nationales.json"
FORMAT = 1
# Tours ABSENTS d'ESPN que FotMob publie (15/12/2026) : {coupe: {id FotMob, tours: {`round` FotMob: slug ESPN du même tour}}}. Résultats SEULS
# (score, tirs au but, aucun événement / compo / stat). Un jour dont ESPN publie déjà ce tour n'est JAMAIS repris de FotMob (`fotmob_du_jour`).
FOTMOB_COUPES = {"cdf": {"fm_id": 134, "tours": {"6": "sixth-round"}}}
FOTMOB_LIGUES_PRO = (("L1", 53), ("L2", 110), ("L3", 8970))   # niveau d'un club d'après les classements FotMob, par IDENTIFIANT seulement
SOURCE_FM = "FotMob"
DEBUT_RECONSTITUTION = {"tdc": "2025-08-01"}            # le Trophée 2025 s'est joué en janvier 2026 (saison 2025-26)
FICHIER_PRO = os.path.join("coupes", "clubs_pro.json")
FICHIER_INDEX = os.path.join("coupes", "index.json")
FICHIER_PROGRAMME_LU = os.path.join("coupes", "programme_lu.json")

_PARIS = ligues._PARIS


def enregistrer(cles: Optional[List[str]] = None) -> None:
    """Enregistre les coupes demandées dans `ligues.LIGUES`, dans ce processus seulement."""
    for k in cles or list(COUPES):
        cfg = COUPES[k]
        ligues.LIGUES.setdefault(k, {
            "slug": cfg["slug"], "name": cfg["nom"], "short_name": cfg["court"],
            "country": cfg["country"], "country_name": cfg["country_name"],
            **({"flux": "reduit"} if cfg.get("flux") == "reduit" else {}),
        })


def slug_tour(ev: Dict[str, Any]) -> str:
    return ((ev.get("season") or {}).get("slug") or "")


def tour_inclus(cle: str, slug: str) -> bool:
    """Indique si le tour `slug` doit être collecté pour la coupe `cle` (`tours_inclus` / `tours_exclus`)."""
    cfg = COUPES.get(cle) or {}
    if cfg.get("tours_inclus") is not None:
        return slug in cfg["tours_inclus"]
    if cfg.get("tours_exclus") is not None:
        return slug not in cfg["tours_exclus"]
    return True


def tour_de(cle: str, slug: str) -> str:
    """Libellé français du tour. Trophée des champions : toujours « Finale » (un seul match, slug `<année>-french-super-cup`) ;
    slug inconnu d'une coupe : vide (jamais deviné)."""
    if cle == "tdc":
        return "Finale"
    return TOURS.get(slug, "")


def rang_tour(slug: str) -> int:
    return TOURS_ORDRE.index(slug) if slug in TOURS_ORDRE else len(TOURS_ORDRE)


def edition_de(cle: str, ev: Dict[str, Any], jour: str) -> str:
    """Édition d'après la source (`season.year` ESPN) : « 2025 » pour le Trophée des champions, « 2026-27 » pour les autres
    coupes ; à défaut, la saison du jour (1er juillet -> 30 juin)."""
    an = (ev.get("season") or {}).get("year")
    an = int(an) if isinstance(an, int) or str(an or "").isdigit() else ligues.saison_de(jour)
    return str(an) if cle == "tdc" else ligues.libelle_saison(an)


def _horo(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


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


# ------------------------------------------------------------------------------
# Clubs professionnels par pays (ids ESPN des deux premières divisions, cache quotidien)
# ------------------------------------------------------------------------------
def clubs_pro(donnees: str, maintenant: datetime, lecture: Optional[Callable[[str], Dict[str, List[str]]]] = None,
              cle: Optional[str] = None) -> Optional[Dict[str, str]]:
    """{id ESPN: niveau} de la saison pour la coupe `cle`, d'après les classements ESPN des deux premières divisions
    (une requête chacune, relues une fois par jour) ; en cas de panne, le fichier publié `coupes/clubs_pro.json` ;
    None si ni l'un ni l'autre. Jamais par nom."""
    cfg = COUPES.get(cle or "") or {}
    lg1, lg2 = cfg.get("ligues_pro") or ("fl1", "fl2")
    lb1, lb2 = cfg.get("labels_pro") or ("L1", "L2")
    cle_maj = "maj" if lg1 == "fl1" else f"maj_{lg1}"
    chemin = os.path.join(donnees, FICHIER_PRO)
    cache = _lire(chemin) or {}
    auj = maintenant.date().isoformat()
    if cache and (cache.get(cle_maj) or "")[:10] == auj:
        return {i: n for n, ids in ((lb1, cache.get(lg1) or []), (lb2, cache.get(lg2) or [])) for i in ids}
    lecture = lecture or ligues.equipes
    try:
        l1, l2 = lecture(lg1), lecture(lg2)
    except Exception as e:
        print(f"[WARN] clubs de {lb1} / {lb2} illisibles ({e})")
        l1 = l2 = {}
    if len(l1) >= 10 and len(l2) >= 10:
        nouveau = dict(cache)
        nouveau.update({
            "saison": ligues.libelle_saison(ligues.saison_de(maintenant.astimezone(_PARIS).date().isoformat())),
            cle_maj: _horo(maintenant),
            lg1: sorted(l1),
            lg2: sorted(l2),
        })
        ecrire_si_change(chemin, nouveau)
        return {i: n for n, ids in ((lb1, nouveau[lg1]), (lb2, nouveau[lg2])) for i in ids}
    if cache and (lg1 in cache or lg2 in cache):
        print(f"[WARN] clubs de {lb1} / {lb2} : classements ESPN illisibles, fichier du jour précédent utilisé")
        return {i: n for n, ids in ((lb1, cache.get(lg1) or []), (lb2, cache.get(lg2) or [])) for i in ids}
    return None


# ------------------------------------------------------------------------------
# Tours absents d'ESPN : FotMob (résultats seuls)
# ------------------------------------------------------------------------------
_FM_BRUT: Dict[int, Tuple[list, str]] = {}


def _lire_fixtures_fotmob(fm_id: int) -> Tuple[list, str]:
    """`fixtures.allMatches` de la page SSR FotMob de la compétition (saison par défaut = la courante) ; jamais d'API privée."""
    import enrichir_matchs
    pp, st = enrichir_matchs._fm_page_props(f"https://www.fotmob.com/leagues/{fm_id}/fixtures/x")
    if st != "ok" or not isinstance(pp, dict):
        return [], "erreur"
    return list((pp.get("fixtures") or {}).get("allMatches") or []), "ok"


def fixtures_fotmob(cle: str, lecture: Optional[Callable[[int], Tuple[list, str]]] = None) -> Tuple[List[Dict[str, Any]], str]:
    """Matchs FotMob des tours de `FOTMOB_COUPES[cle]` (liste brute, `round` retenus), lus une fois par processus."""
    cfg = FOTMOB_COUPES.get(cle)
    if not cfg:
        return [], "ok"
    if lecture is None and cfg["fm_id"] in _FM_BRUT:
        brut, st = _FM_BRUT[cfg["fm_id"]]
    else:
        brut, st = (lecture or _lire_fixtures_fotmob)(cfg["fm_id"])
        if lecture is None:
            _FM_BRUT[cfg["fm_id"]] = (brut, st)
    return [m for m in brut if str(m.get("round")) in cfg["tours"]], st


def match_fotmob(cle: str, raw: Dict[str, Any], niveaux: Optional[Dict[str, str]] = None) -> Optional[Dict[str, Any]]:
    """Fixture FotMob d'un tour absent d'ESPN -> match RÉSULTAT SEUL au schéma des coupes ; None si la date, une équipe ou (match terminé) le
    score n'est pas lisible, ou si le match n'est ni terminé ni annulé (reporté / à venir : jamais écrits ici)."""
    import fotmob_ligues
    enregistrer([cle])
    st = raw.get("status") or {}
    h, a = raw.get("home") or {}, raw.get("away") or {}
    if not (st.get("utcTime") and h.get("id") and a.get("id") and (h.get("name") or h.get("shortName")) and (a.get("name") or a.get("shortName"))):
        return None
    m = fotmob_ligues.match_de_base(cle, raw)
    if not m["date"]:
        return None
    if m["status"] not in ("Terminé", "Annulé"):
        return None
    if m["status"] == "Terminé" and fotmob_ligues.enrichir_matchs._parse_score_str(str(st.get("scoreStr") or "")) is None:
        return None
    slug = FOTMOB_COUPES[cle]["tours"][str(raw.get("round"))]
    tour = tour_de(cle, slug)
    m.pop("ligue", None)
    m.update({"stage": "knockout", "phase": "finale", "matchday": "", "journee": None, "tour_court": tour, "tour_slug": slug,
              "round": {"name": tour, "type": "KNOCKOUT"}, "edition": ligues.libelle_saison(ligues.saison_de(m["date"])),
              "source": SOURCE_FM, "flux": "reduit", "detail": "resultat", "is_french_match": COUPES[cle]["country"] == "FRA"})
    if m["status"] == "Annulé":
        m["home_team"]["score"] = m["away_team"]["score"] = None      # annulé : aucun score (jamais un 0-0 inventé), jamais compté comme joué
        m["finished"] = False
    if m["status"] == "Terminé" and str((st.get("reason") or {}).get("short") or "") == "Pen":
        # FotMob ne donne PAS le score des tirs au but, seulement l'équipe éliminée : le vainqueur est connu, jamais le score.
        elim = str(raw.get("eliminatedTeamId") or "")
        if elim and elim == str(h.get("id")):
            m["tab_vainqueur"] = "away"
        elif elim and elim == str(a.get("id")):
            m["tab_vainqueur"] = "home"
        m["aux_tirs_au_but"] = True
    if niveaux:
        for cote in ("home_team", "away_team"):
            n = niveaux.get(str(m[cote]["fm_id"]))
            if n:
                m[cote]["niveau"] = n
                m[cote]["niveau_source"] = SOURCE_FM
    return m


def niveaux_fotmob(donnees: str, maintenant: datetime,
                   lecture: Optional[Callable[[int], List[str]]] = None) -> Optional[Dict[str, str]]:
    """{id FotMob: L1 / L2 / L3} d'après les classements FotMob (53, 110, 8970), relus une fois par jour (cache `coupes/clubs_pro.json`,
    clés `fm_L1`…). Jamais par nom ; None si ni lecture ni cache."""
    chemin = os.path.join(donnees, FICHIER_PRO)
    cache = _lire(chemin) or {}
    auj = maintenant.date().isoformat()
    if cache and (cache.get("maj_fm") or "")[:10] == auj and all(f"fm_{n}" in cache for n, _ in FOTMOB_LIGUES_PRO):
        return {i: n for n, _ in FOTMOB_LIGUES_PRO for i in cache[f"fm_{n}"]}
    lecture = lecture or _ids_table_fotmob
    listes: Dict[str, List[str]] = {}
    for n, fid in FOTMOB_LIGUES_PRO:
        try:
            ids = lecture(fid)
        except Exception as e:
            print(f"[WARN] classement FotMob {fid} illisible ({e})")
            ids = []
        if len(ids) >= 10:
            listes[n] = sorted(ids)
    if len(listes) == len(FOTMOB_LIGUES_PRO):
        nouveau = dict(cache)
        nouveau.update({f"fm_{n}": v for n, v in listes.items()})
        nouveau["maj_fm"] = _horo(maintenant)
        ecrire_si_change(chemin, nouveau)
        return {i: n for n, v in listes.items() for i in v}
    if all(f"fm_{n}" in cache for n, _ in FOTMOB_LIGUES_PRO):
        print("[WARN] niveaux FotMob : classements illisibles, fichier précédent utilisé")
        return {i: n for n, _ in FOTMOB_LIGUES_PRO for i in cache[f"fm_{n}"]}
    return None


def _ids_table_fotmob(fm_id: int) -> List[str]:
    import enrichir_matchs
    import fotmob_ligues
    enregistrer(["cdf"])
    pp, st = enrichir_matchs._fm_page_props(f"https://www.fotmob.com/leagues/{fm_id}/table/x")
    if st != "ok" or not isinstance(pp, dict):
        return []
    rows, poules = fotmob_ligues._parser_bloc_table(pp, "cdf")
    toutes = list(rows) + [r for p in poules for r in (p.get("rows") or [])]
    return sorted({str(r.get("team_id") or "").removeprefix("fm-") for r in toutes if r.get("team_id")} - {""})


def fotmob_du_jour(cle: str, jour: str, evs_espn: Optional[List[Dict[str, Any]]] = None, niveaux: Optional[Dict[str, str]] = None,
                   lecture: Optional[Callable[[int], Tuple[list, str]]] = None) -> Tuple[List[Dict[str, Any]], str]:
    """Matchs FotMob (tours absents d'ESPN) du jour `jour` (heure de Paris) : terminés ou annulés seulement. Si ESPN publie ce jour-là un match
    d'un de ces tours (slug), RIEN n'est repris de FotMob (aucun doublon, ESPN prioritaire). Retourne (matchs, statut de lecture)."""
    if cle not in FOTMOB_COUPES:
        return [], "ok"
    slugs = set(FOTMOB_COUPES[cle]["tours"].values())
    if any(slug_tour(ev) in slugs for ev in evs_espn or []):
        return [], "ok"
    brut, st = fixtures_fotmob(cle, lecture)
    out = []
    for raw in brut:
        m = match_fotmob(cle, raw, niveaux)
        if m and m["date"] == jour:
            out.append(m)
    return out, st


def jours_fotmob(cle: str, debut: str, fin: str, lecture: Optional[Callable[[int], Tuple[list, str]]] = None) -> Dict[str, List[str]]:
    """{jour (Paris): [match_id]} des matchs FotMob terminés ou annulés dans [debut, fin[ (reconstitution)."""
    brut, st = fixtures_fotmob(cle, lecture)
    out: Dict[str, List[str]] = {}
    for raw in brut:
        m = match_fotmob(cle, raw)
        if m and debut <= m["date"] < fin:
            out.setdefault(m["date"], []).append(m["match_id"])
    return out


# ------------------------------------------------------------------------------
# Match
# ------------------------------------------------------------------------------
def match_cn(cle: str, ev: Dict[str, Any], jour: str, pro: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Événement ESPN -> match au schéma des coupes (base de `ligues.match_de_base`), tour, tirs au but, niveau des clubs pros."""
    enregistrer([cle])
    m = ligues.match_de_base(cle, ev)
    m.pop("ligue", None)
    slug = slug_tour(ev)
    tour = tour_de(cle, slug)
    cs = {c.get("homeAway"): c for c in (ev.get("competitions") or [{}])[0].get("competitors") or []}
    h, a = (cs.get("home") or {}).get("shootoutScore"), (cs.get("away") or {}).get("shootoutScore")
    reduit = COUPES[cle].get("flux") == "reduit"
    source = SOURCE if reduit else ligues.SOURCE
    m.update({"stage": "knockout", "phase": "finale", "matchday": "", "tour_court": tour, "tour_slug": slug,
              "round": {"name": tour, "type": "KNOCKOUT"}, "edition": edition_de(cle, ev, jour),
              "source": source, "is_french_match": COUPES[cle]["country"] == "FRA",
              **({"flux": "reduit"} if reduit else {})})
    if isinstance(h, int) and isinstance(a, int):
        m["tab"] = [h, a]
        m["penalties"] = f"{h}-{a}"
    if pro:
        for side in ("home_team", "away_team"):
            n = pro.get(m[side]["espn_id"])
            if n:
                m[side]["niveau"] = n
                m[side]["niveau_source"] = SOURCE
    return m


def reporter_niveaux(anciens: List[Dict[str, Any]], nouveaux: List[Dict[str, Any]], cle_id: str = "espn_id") -> None:
    """Reporte `niveau` / `niveau_source` d'une version précédente (même match, même équipe) : une collecte qui refait un match, ou un
    programme réécrit, n'efface jamais un niveau déjà obtenu (les niveaux Wikipédia sont ajoutés après coup, § niveaux_coupes)."""
    prec = {str(a.get(cle_id) or a.get("match_id") or a.get("id")): a for a in anciens}
    for m in nouveaux:
        a = prec.get(str(m.get(cle_id) or m.get("match_id") or m.get("id")))
        if not a:
            continue
        for side in ("home_team", "away_team"):
            t, ta = m[side], a.get(side) or {}
            cle_eq = "espn_id" if t.get("espn_id") else "fm_id"
            if not t.get("niveau") and ta.get("niveau") and ta.get(cle_eq) and str(ta.get(cle_eq)) == str(t.get(cle_eq)):
                t["niveau"], t["niveau_source"] = ta["niveau"], ta.get("niveau_source") or (
                    "ESPN" if ta["niveau"] in ("L1", "L2", "PL", "CH", "BL", "BL2", "SA", "SB", "Liga", "LL2") else "Wikipédia"
                )


def a_recollecter(m: Dict[str, Any], maintenant: datetime, cle: str = "") -> bool:
    """Un match déjà collecté est refait seulement s'il est détaillé, que ses buts ne retrouvent pas le score et que
    son coup d'envoi date de moins de 48 h (ESPN complète parfois les actions après coup). Les tours 1 à 8 de Coupe de France
    n'ont jamais d'actions."""
    if not m.get("buts_incomplets"):
        return False
    if cle in ("cdf", "") and m.get("tour_slug") in TOURS_REGIONAUX:
        return False
    coup = ligues._dt(m.get("date_utc", ""))
    return bool(coup) and maintenant < coup + timedelta(hours=48)


def collecter(cle: str, jour: str, donnees: str, maintenant: Optional[datetime] = None, reconstituee: bool = False,
              pro: Optional[Dict[str, str]] = None, scoreboard: Optional[Callable[[str, str], Tuple[list, str]]] = None,
              fotmob: Optional[Callable[[int], Tuple[list, str]]] = None, niveaux_fm: Optional[Dict[str, str]] = None
              ) -> Dict[str, Any]:
    """Un jour (heure de Paris) d'une coupe -> fichier du jour + ligne d'index. Retourne le bilan
    {statut, matchs, termines, edition, tours, pro, nouveaux, ecrit}. Un match terminé depuis moins de 2 h après son coup d'envoi est
    `en_attente` ; un match déjà complet n'est jamais recollecté."""
    maintenant = maintenant or datetime.now(timezone.utc)
    enregistrer([cle])
    scoreboard = scoreboard or ligues.scoreboard
    veille = (date.fromisoformat(jour) - timedelta(days=1)).isoformat()
    vus: Dict[str, Dict[str, Any]] = {}
    incomplet = False
    for j in (veille, jour):
        evs, st = scoreboard(cle, j)
        incomplet |= st != "ok"
        for ev in evs:
            if not tour_inclus(cle, slug_tour(ev)):
                continue
            if ligues._jour_paris(ev.get("date", "")) == jour:
                vus[str(ev.get("id"))] = ev
    # Tours absents d'ESPN (Coupe de France : 6e tour) : résultats seuls FotMob, jamais en doublon d'un match ESPN
    fm_matchs: List[Dict[str, Any]] = []
    niv_fm = niveaux_fm
    if cle in FOTMOB_COUPES:
        if niv_fm is None:
            try:
                niv_fm = niveaux_fotmob(donnees, maintenant)
            except Exception as e:
                print(f"[WARN] niveaux FotMob : {type(e).__name__} : {e}")
        fm_matchs, st_fm = fotmob_du_jour(cle, jour, list(vus.values()), niv_fm, fotmob)
        if st_fm != "ok" and not vus:
            incomplet = True
    if not vus and not fm_matchs:
        return {"statut": "partiel" if incomplet else "aucun_match", "matchs": 0, "termines": 0, "edition": None, "tours": [],
                "pro": None, "nouveaux": 0, "ecrit": False}
    editions = sorted({edition_de(cle, ev, jour) for ev in vus.values()} or {m["edition"] for m in fm_matchs})
    if len(editions) > 1:   # jamais vu : deux éditions un même jour ; on garde la plus récente et on le signale
        print(f"[WARN] {cle} {jour} : plusieurs éditions ({editions}), seule la dernière est écrite")
    edition = editions[-1]
    dossier = os.path.join(donnees, "coupes", cle, edition)
    chemin = os.path.join(dossier, f"{jour}.json")
    precedent = _lire(chemin) or {}
    anciens = ((precedent.get("competitions") or {}).get(cle) or {}).get("matches") or []
    deja = {m["espn_id"]: m for m in anciens
            if m.get("espn_id") and m.get("finished") and (m.get("flux") or m.get("source")) and not m.get("detail_manquant")
            and not m.get("en_attente") and not a_recollecter(m, maintenant, cle)}
    matchs, nouveaux = [], 0
    for ev in vus.values():
        if edition_de(cle, ev, jour) != edition:
            continue
        m = match_cn(cle, ev, jour, pro)
        coup = ligues._dt(m.get("date_utc", ""))
        if m["espn_id"] in deja:
            m = deja[m["espn_id"]]
        elif m["finished"] and coup and maintenant < coup + timedelta(minutes=DELAI_APRES_COUP_MIN):
            m["en_attente"] = True       # fini depuis trop peu : collecté au passage suivant
        elif m["finished"]:
            r = ligues.completer_match(cle, m)
            nouveaux += 1
            if r != "ok":
                m["detail_manquant"] = True
                incomplet = True
            print(f"[INFO] {COUPES[cle]['court']} {m['tour_court'] or m['tour_slug']} : {m['home_team']['name']} "
                  f"{m['home_team']['score']}-{m['away_team']['score']} {m['away_team']['name']} : {r}")
        matchs.append(m)
    matchs.extend(m for m in fm_matchs if m["edition"] == edition)
    reporter_niveaux(anciens, matchs)
    if incomplet and not matchs and precedent:
        print(f"[WARN] {cle} {jour} : ESPN illisible ; fichier précédent conservé")
        return {"statut": "partiel", "matchs": 0, "termines": 0, "edition": edition, "tours": [], "pro": None, "nouveaux": 0,
                "ecrit": False}
    matchs.sort(key=lambda x: (x.get("date_utc", ""), x["home_team"]["name"]))
    notes: Dict[str, Any] = {}
    try:   # Complément non bloquant (FotMob / LFP / 365Scores) : notes internes, momentum (si assez d'actions), mi-temps, xG
        import enrichir_matchs
        enrichir_matchs.enrichir_matchs_jour("coupe", cle, [m for m in matchs if m.get("detail") != "resultat"], saison=str(edition), donnees=donnees)
    except Exception as e:
        print(f"[ENRICHIR] {cle} {jour} : ignoré ({type(e).__name__}: {e})")
    lot_notes = [m for m in matchs if m.get("players") and (m.get("flux") != "reduit" or m.get("notes_source"))]
    if lot_notes:
        import ratings
        notes = ratings.rate_matches(lot_notes)
        for m in lot_notes:
            if sum(1 for p in (m.get("players") or {}).values() if p.get("rating") is not None) >= 14 and m.get("momentum") and m.get("flux") == "reduit":
                m.pop("flux", None)
    comptes = [m for m in matchs if m.get("status") not in EXCLUS_COMPTE]
    termines = sum(1 for m in comptes if m["finished"] and not m.get("en_attente") and not m.get("detail_manquant"))
    bloc = {"id": cle, "name": COUPES[cle]["nom"], "short_name": COUPES[cle]["court"], "stage_type": "knockout",
            "type": "coupe_nationale", "pays": COUPES[cle]["country"], "matches": matchs, "standings": [], "standings_source": "absent",
            "french_clubs_focus": [], "notes": notes, "incomplet": incomplet}
    sortie = {"format": FORMAT, "last_updated": _horo(maintenant), "target_dates": [jour], "edition": edition,
              "source": SOURCE, "competitions": {cle: bloc}}
    if reconstituee or precedent.get("reconstituee"):
        sortie["reconstituee"] = True
        sortie["reconstituee_le"] = precedent.get("reconstituee_le") or maintenant.date().isoformat()
    ecrit = ecrire_si_change(chemin, sortie)
    tours = sorted({m["tour_slug"] for m in comptes if m.get("tour_slug")}, key=rang_tour)
    par_tour: Dict[str, int] = {}
    for m in comptes:
        t = m.get("tour_court") or m.get("tour_slug") or ""
        if t:
            par_tour[t] = par_tour.get(t, 0) + 1
    # « pro » = un club de L1 / L2 joue. Matchs FotMob : seuls L1 / L2 comptent (un club de L3 ne déclenche rien) et la réponse est connue
    # même sans la liste ESPN des clubs pros dès que les classements FotMob sont lus.
    fm_connu = bool(fm_matchs) and niv_fm is not None and all(m.get("source") == SOURCE_FM for m in comptes)
    avec_pro = None if (pro is None and not fm_connu) else any(
        (t.get("niveau") in ("L1", "L2")) if m.get("source") == SOURCE_FM else bool(t.get("niveau"))
        for m in comptes for t in (m["home_team"], m["away_team"]))
    ligne = {"date": jour, "matchs": len(comptes), "termines": termines, "incomplet": incomplet, "par_tour": par_tour,
             "tours": tours, "pro": avec_pro, "maj": _horo(maintenant), "fichier": f"{jour}.json",
             **({"reconstituee": True} if sortie.get("reconstituee") else {})}
    chemin_idx = os.path.join(dossier, "index.json")
    idx = [l for l in (_lire(chemin_idx) or []) if l.get("date") != jour] + [ligne]
    idx.sort(key=lambda l: l["date"], reverse=True)
    ecrire_si_change(chemin_idx, idx)
    ecrire_index_racine(donnees)
    statut = "aucun_match" if not comptes else "complet" if termines == len(comptes) and not incomplet else "partiel"
    print(f"[OK] {COUPES[cle]['nom']} {edition} {jour} : {statut}, {termines}/{len(comptes)} prêt(s), {nouveaux} nouveau(x), "
          f"fichier {'écrit' if ecrit else 'inchangé'}")
    return {"statut": statut, "matchs": len(comptes), "termines": termines, "edition": edition, "tours": tours,
            "pro": avec_pro, "nouveaux": nouveaux, "ecrit": ecrit}


def ecrire_index_racine(donnees: str) -> None:
    """coupes/index.json {cle: {nom, editions (la plus récente d'abord), defaut}} d'après les dossiers présents."""
    out: Dict[str, Any] = {}
    for cle in COUPES:
        base = os.path.join(donnees, "coupes", cle)
        eds = sorted((d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d))), reverse=True) if os.path.isdir(base) else []
        if eds:
            out[cle] = {"nom": COUPES[cle]["nom"], "editions": eds, "defaut": eds[0]}
    if out:
        ecrire_si_change(os.path.join(donnees, FICHIER_INDEX), out)


# ------------------------------------------------------------------------------
# Programme (matchs à venir connus d'ESPN)
# ------------------------------------------------------------------------------
def programme(cle: str, evs: List[Dict[str, Any]], maintenant: datetime) -> Dict[str, Any]:
    """Matchs À VENIR d'une coupe d'après des événements ESPN : non terminés, programmés après `maintenant` - 3 h, ou reportés ; tour
    d'après `season.slug` (vide s'il est inconnu : jamais deviné)."""
    seuil = (maintenant - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
    out = []
    for ev in evs:
        slug = slug_tour(ev)
        if not tour_inclus(cle, slug):
            continue
        m = ligues.match_de_base(cle, ev)
        if m["finished"] or m["status"] in ("Annulé", "Arrêté"):
            continue
        if m["status"] != "Reporté" and (m.get("date_utc") or "") < seuil:
            continue
        comp = (ev.get("competitions") or [{}])[0]
        eqs = []
        for e in (m["home_team"], m["away_team"]):
            e = dict(e)
            e.pop("score", None)
            eqs.append(e)
        x = {"id": m["match_id"], "debut": m["date_utc"], "date": m["date"], "tour": tour_de(cle, slug), "tour_slug": slug,
             "stage": "knockout", "home_team": eqs[0], "away_team": eqs[1], "statut": m["status"]}
        if m.get("venue"):
            x["stade"] = m["venue"]
        ville = ((comp.get("venue") or {}).get("address") or {}).get("city")
        if ville:
            x["ville"] = ville
        out.append(x)
    out.sort(key=lambda x: (x["debut"], x["id"]))
    return {"cle": cle, "source": SOURCE, "matchs": out}


def lire_programme(cle: str, donnees: str, maintenant: datetime,
                   scoreboard: Optional[Callable[[str, str], Tuple[list, str]]] = None, jours: int = PROGRAMME_JOURS) -> bool:
    """Programme d'une coupe : un scoreboard par jour de la veille à `jours` jours après aujourd'hui (les plages `dates=A-B` sont
    refusées par ESPN) -> `coupes/<cle>/<édition>/programme.json`. Une lecture en erreur ne remplace rien. Jamais bloquant."""
    enregistrer([cle])
    scoreboard = scoreboard or ligues.scoreboard
    auj = maintenant.astimezone(_PARIS).date()
    evs: Dict[str, Dict[str, Any]] = {}
    for k in range(-1, jours + 1):
        liste, st = scoreboard(cle, (auj + timedelta(days=k)).isoformat())
        if st != "ok":
            print(f"[WARN] programme {cle} : scoreboard du {(auj + timedelta(days=k)).isoformat()} illisible ; programme inchangé")
            return False
        for ev in liste:
            evs[str(ev.get("id"))] = ev
    par_ed: Dict[str, List[Dict[str, Any]]] = {}
    for ev in evs.values():
        par_ed.setdefault(edition_de(cle, ev, auj.isoformat()), []).append(ev)
    ecrits = 0
    for ed, liste in par_ed.items():
        prog = programme(cle, liste, maintenant)
        chemin = os.path.join(donnees, "coupes", cle, ed, "programme.json")
        if not prog["matchs"] and not os.path.exists(chemin):
            continue
        prog.update({"edition": ed, "maj": _horo(maintenant)})
        reporter_niveaux((_lire(chemin) or {}).get("matchs") or [], prog["matchs"], "id")
        ecrits += ecrire_si_change(chemin, prog)
        print(f"[PROGRAMME] {cle} {ed} : {len(prog['matchs'])} match(s) à venir")
    # programme périmé d'une édition qui n'a plus aucun événement : vidé
    base = os.path.join(donnees, "coupes", cle)
    for ed in (os.listdir(base) if os.path.isdir(base) else []):
        chemin = os.path.join(base, ed, "programme.json")
        if ed not in par_ed and (_lire(chemin) or {}).get("matchs"):
            ecrire_si_change(chemin, {"cle": cle, "source": SOURCE, "edition": ed, "maj": _horo(maintenant), "matchs": []})
    return True


def programme_du_jour(donnees: str, cles: List[str], maintenant: datetime,
                      scoreboard: Optional[Callable[[str, str], Tuple[list, str]]] = None) -> None:
    """Programmes relus une fois par jour (UTC) et par coupe (marqueur `coupes/programme_lu.json`)."""
    chemin = os.path.join(donnees, FICHIER_PROGRAMME_LU)
    lu = _lire(chemin) or {}
    auj = maintenant.date().isoformat()
    for cle in cles:
        if lu.get(cle) == auj:
            continue
        try:
            if lire_programme(cle, donnees, maintenant, scoreboard):
                lu[cle] = auj
        except Exception as e:   # le programme est un complément : rien ne doit arrêter la collecte
            print(f"[WARN] programme {cle} en erreur : {e}")
    ecrire_si_change(chemin, lu)


# ------------------------------------------------------------------------------
# État (lu par la veille et par la notification commune du jour)
# ------------------------------------------------------------------------------
def statut_jour(coupes: Dict[str, Any]) -> str:
    st = [c.get("statut") for c in coupes.values()]
    if any(s == "partiel" for s in st):
        return "partiel"
    return "complet" if any(s == "complet" for s in st) else "aucun_match"


def ecrire_etat(donnees: str, jour: str, bilan: Dict[str, Any], maintenant: datetime) -> Dict[str, Any]:
    """etat_coupes_nationales.json : {jour: {statut, coupes: {cle: {edition, statut, matchs, termines, tours, pro}}, maj}} (60 jours).
    Seules les coupes qui ont des matchs (ou une collecte partielle) y figurent ; `matchs` exclut les reportés / annulés ; `termines` =
    terminés ET collectés en entier ; `tours` = slugs ESPN des tours joués ; `pro` = un club de Ligue 1 / 2 joue (None si inconnu)."""
    chemin = os.path.join(donnees, ETAT)
    etat = _lire(chemin) or {}
    ancien = etat.get(jour) or {}
    coupes = dict(ancien.get("coupes") or {})
    for cle, b in bilan.items():
        coupes.pop(cle, None)
        if b.get("matchs") or b.get("statut") == "partiel":
            coupes[cle] = {"edition": b.get("edition"), "statut": b.get("statut"), "matchs": b.get("matchs", 0),
                           "termines": b.get("termines", 0), "tours": b.get("tours") or [], "pro": b.get("pro")}
    etat[jour] = {"statut": statut_jour(coupes), "coupes": coupes, "maj": _horo(maintenant)}
    limite = (maintenant.date() - timedelta(days=GARDE_JOURS)).isoformat()
    etat = {j: v for j, v in sorted(etat.items()) if j >= limite}
    os.makedirs(donnees, exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(etat, f, ensure_ascii=False, indent=1)
    print(f"[ÉTAT] {jour} : {etat[jour]['statut'] if jour in etat else 'hors des ' + str(GARDE_JOURS) + ' jours gardés'} " +
          ", ".join(f"{k} {v['termines']}/{v['matchs']}" for k, v in coupes.items()))
    return etat


# ------------------------------------------------------------------------------
# Passage (un jour, toutes les coupes) et reconstitution
# ------------------------------------------------------------------------------
def completer_niveaux(donnees: str, cles: List[str], maintenant: Optional[datetime] = None) -> None:
    """Niveau (N2, R3…) des équipes : voir `niveaux_coupes`. Jamais bloquant."""
    try:
        import niveaux_coupes
        niveaux_coupes.completer(donnees, cles, maintenant)
    except Exception as e:
        print(f"[WARN] niveaux des équipes en erreur : {e}")


def stats_coupes(donnees: str, cles: List[str]) -> None:
    """`coupes/<cle>/<édition>/stats.json` pour chaque édition présente (voir stats_competition.py). Jamais bloquant."""
    try:
        import stats_competition
        for cle in cles:
            base = os.path.join(donnees, "coupes", cle)
            for ed in sorted(os.listdir(base)) if os.path.isdir(base) else []:
                if os.path.isdir(os.path.join(base, ed)):
                    stats_competition.mettre_a_jour_dossier(os.path.join(base, ed), cle, "nat", ed, source="ESPN")
    except Exception as e:
        print(f"[STATS] coupes nationales : erreur {type(e).__name__} : {e}")


def _entree_club(m: Dict[str, Any], cote: str, cle: str, jour: str, fichier: bool) -> Dict[str, Any]:
    """Un match vu d'un club, au format de `saison.matchs` des fiches (fiches_ligues.py) ; score du point de vue du club."""
    autre = "away" if cote == "home" else "home"
    t, a = m.get(cote + "_team") or {}, m.get(autre + "_team") or {}
    x: Dict[str, Any] = {"match_id": m.get("match_id") or m.get("id"), "date": jour, "heure_utc": m.get("date_utc") or m.get("debut") or "",
                         "comp": cle, "stage": "knockout", "tour": m.get("tour_court") or m.get("tour") or "", "domicile": cote == "home",
                         "adversaire": {"id": a.get("id") or "", "nom": a.get("name") or "?", "logo": a.get("logo") or "",
                                        "pays": a.get("country") or "", "drapeau": a.get("flag") or "",
                                        **({"niveau": a["niveau"]} if a.get("niveau") else {})},
                         "statut": m.get("status") or m.get("statut") or ""}
    if fichier and m.get("finished") and t.get("score") is not None and a.get("score") is not None:
        p, c = int(t["score"]), int(a["score"])
        x.update(pour=p, contre=c, soiree=jour)
        tab = m.get("tab")
        if isinstance(tab, list) and len(tab) == 2:
            tp, tc = (tab[0], tab[1]) if cote == "home" else (tab[1], tab[0])
            x["tab"] = {"pour": tp, "contre": tc}
            x["resultat"] = "V" if tp > tc else "D"
        elif p == c and m.get("tab_vainqueur") in ("home", "away"):
            x["resultat"] = "V" if m["tab_vainqueur"] == cote else "D"      # qualifié aux tirs au but (score des tirs au but non publié)
        else:
            x["resultat"] = "V" if p > c else "N" if p == c else "D"
    return x


def matchs_clubs(dossier: str, cle: str) -> Dict[str, List[Dict[str, Any]]]:
    """{id d'équipe: [matchs de l'édition vus du club]} d'après les fichiers de jour (matchs joués, ouvrables) et `programme.json`
    (à venir) ; un match déjà dans un fichier de jour n'est pas repris du programme. Rien n'est inventé : champs de la source seulement."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    vus = set()
    for nom in sorted(os.listdir(dossier)):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", nom):
            continue
        for m in (((_lire(os.path.join(dossier, nom)) or {}).get("competitions") or {}).get(cle) or {}).get("matches") or []:
            if not m.get("match_id") or m["match_id"] in vus:
                continue
            vus.add(m["match_id"])
            for cote in ("home", "away"):
                tid = (m.get(cote + "_team") or {}).get("id")
                if tid:
                    out.setdefault(tid, []).append(_entree_club(m, cote, cle, nom[:10], True))
    for m in (_lire(os.path.join(dossier, "programme.json")) or {}).get("matchs") or []:
        if not m.get("id") or m["id"] in vus:
            continue
        for cote in ("home", "away"):
            tid = (m.get(cote + "_team") or {}).get("id")
            if tid:
                out.setdefault(tid, []).append(_entree_club(m, cote, cle, m.get("date") or "", False))
    for l in out.values():
        l.sort(key=lambda x: (x["heure_utc"] or x["date"], x["match_id"]))
    return dict(sorted(out.items()))


def ecrire_matchs_clubs(donnees: str, cles: List[str]) -> None:
    """`coupes/<cle>/<édition>/clubs.json` {maj, clubs: {id: [matchs]}} (onglet Matchs des fiches de club). Jamais bloquant."""
    try:
        for cle in cles:
            base = os.path.join(donnees, "coupes", cle)
            for ed in sorted(os.listdir(base)) if os.path.isdir(base) else []:
                d = os.path.join(base, ed)
                if os.path.isdir(d):
                    ecrire_si_change(os.path.join(d, "clubs.json"), {"cle": cle, "edition": ed, "maj": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                                    "clubs": matchs_clubs(d, cle)})
    except Exception as e:
        print(f"[WARN] matchs des clubs (coupes nationales) non écrits : {type(e).__name__} : {e}")


def traiter_jour(jour: str, donnees: str, cles: Optional[List[str]] = None, maintenant: Optional[datetime] = None,
                 avec_programme: bool = True, avec_niveaux: bool = True, scoreboard: Optional[Callable[[str, str], Tuple[list, str]]] = None,
                 pro: Optional[Dict[str, str]] = None, lecture_pro: Optional[Callable[[str], Dict[str, List[str]]]] = None
                 ) -> Dict[str, Any]:
    maintenant = maintenant or datetime.now(timezone.utc)
    cles = cles or list(COUPES)
    bilan = {
        cle: collecter(
            cle, jour, donnees, maintenant, False,
            pro if pro is not None else clubs_pro(donnees, maintenant, lecture_pro, cle=cle),
            scoreboard,
        )
        for cle in cles
    }
    if avec_programme:
        programme_du_jour(donnees, cles, maintenant, scoreboard)
    if avec_niveaux:
        completer_niveaux(donnees, cles, maintenant)
    stats_coupes(donnees, cles)
    ecrire_matchs_clubs(donnees, cles)
    return bilan


def scoreboard_mois(cle: str, mois: str) -> Tuple[list, str]:
    """Événements ESPN d'une coupe pour un mois entier (AAAA-MM) : `dates=AAAAMM` (vérifié le 11/12/2026, une requête au lieu de 30)."""
    data, statut = ligues._get(f"{ligues.SITE}/{ligues.LIGUES[cle]['slug']}/scoreboard?dates={mois.replace('-', '')}&limit=500")
    if statut != "ok":
        return [], statut
    return data.get("events") or [], "ok"


def _mois_entre(debut: date, fin: date) -> List[str]:
    out, a, m = [], debut.year, debut.month
    while (a, m) <= (fin.year, fin.month):
        out.append(f"{a:04d}-{m:02d}")
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out


def a_reconstituer(donnees: str, cles: List[str], maintenant: datetime, du: Optional[str] = None,
                   scoreboard: Optional[Callable[[str, str], Tuple[list, str]]] = None,
                   fotmob: Optional[Callable[[int], Tuple[list, str]]] = None) -> List[Tuple[str, str]]:
    """[(jour, coupe)] : jours (heure de Paris) antérieurs à aujourd'hui avec au moins un match terminé, sans fichier publié, du plus
    récent au plus ancien. Un scoreboard ESPN par MOIS depuis le début de la saison (`du` ; Trophée : DEBUT_RECONSTITUTION) ; un mois
    illisible est simplement sauté (repris au passage suivant)."""
    scoreboard = scoreboard or scoreboard_mois
    auj = maintenant.astimezone(_PARIS).date()
    out: List[Tuple[str, str]] = []
    for cle in cles:
        enregistrer([cle])
        debut = date.fromisoformat(du or DEBUT_RECONSTITUTION.get(cle) or f"{ligues.saison_de(auj.isoformat())}-08-01")
        jours = set()
        for mois in _mois_entre(debut, auj):
            evs, st = scoreboard(cle, mois)
            if st != "ok":
                print(f"[WARN] {cle} {mois} : liste ESPN illisible", file=sys.stderr)
            for ev in evs:
                if not tour_inclus(cle, slug_tour(ev)):
                    continue
                if ((ev.get("status") or {}).get("type") or {}).get("completed"):
                    j = ligues._jour_paris(ev.get("date", ""))
                    if j and debut.isoformat() <= j < auj.isoformat():
                        jours.add((j, edition_de(cle, ev, j)))
        for j, ed in jours:
            if not os.path.exists(os.path.join(donnees, "coupes", cle, ed, f"{j}.json")):
                out.append((j, cle))
        # Tours absents d'ESPN (FotMob) : un jour sans fichier, OU dont le fichier (ESPN) ne porte pas encore ses matchs FotMob
        for j, ids in jours_fotmob(cle, debut.isoformat(), auj.isoformat(), fotmob).items():
            ed = ligues.libelle_saison(ligues.saison_de(j))
            fichier = _lire(os.path.join(donnees, "coupes", cle, ed, f"{j}.json"))
            if fichier is None:
                out.append((j, cle))
                continue
            presents = {m.get("match_id") for m in ((fichier.get("competitions") or {}).get(cle) or {}).get("matches") or []}
            if not set(ids) <= presents:
                out.append((j, cle))
    return sorted(set(out), reverse=True)


def reconstituer(donnees: str, cles: List[str], budget_min: float, du: Optional[str] = None) -> Dict[str, int]:
    """Rejoue les jours passés sans fichier (même collecte, `reconstituee: true`) dans la limite du budget ; jamais d'état du jour ni de
    notification. Reprenable : un jour déjà écrit n'est plus demandé."""
    debut = datetime.now(timezone.utc)
    todo = a_reconstituer(donnees, cles, debut, du)
    print(f"[RECONSTITUTION] {len(todo)} jour(s) x coupe à reconstituer")
    pro_par_cle = {cle: clubs_pro(donnees, debut, cle=cle) for cle in {c for _, c in todo}}
    faits = 0
    for jour, cle in todo:
        if (datetime.now(timezone.utc) - debut).total_seconds() > budget_min * 60:
            print(f"[RECONSTITUTION] budget de {budget_min} min atteint")
            break
        collecter(cle, jour, donnees, datetime.now(timezone.utc), True, pro_par_cle.get(cle))
        faits += 1
    restants = len(todo) - faits
    if faits:
        completer_niveaux(donnees, cles)
        stats_coupes(donnees, cles)
        ecrire_matchs_clubs(donnees, cles)
    print(f"[RECONSTITUTION] {faits} fait(s), {restants} restant(s)")
    sortie = os.environ.get("GITHUB_OUTPUT")
    if sortie:
        with open(sortie, "a", encoding="utf-8") as f:
            f.write(f"traites={faits}\nrestants={restants}\n")
    return {"traites": faits, "restants": restants}


# ------------------------------------------------------------------------------
# Tests (sans réseau ; fixtures réelles allégées : tools/fixtures/coupes_nationales/)
# ------------------------------------------------------------------------------
def _fixture(nom: str) -> Dict[str, Any]:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "coupes_nationales", nom),
              encoding="utf-8") as f:
        return json.load(f)


def _test() -> None:
    u = timezone.utc
    # --- tours, éditions ---
    assert tour_de("cdf", "qualifying-round") == "Tour de qualification" and tour_de("cdf", "preliminary-round") == "Tour préliminaire"
    assert tour_de("cdf", "seventh-round") == "7e tour" and tour_de("cdf", "eighth-round") == "8e tour"
    assert tour_de("cdf", "round-of-128") == "64es de finale" and tour_de("cdf", "round-of-64") == "32es de finale"
    assert tour_de("cdf", "round-of-32") == "16es de finale" and tour_de("cdf", "round-of-16") == "8es de finale"
    assert tour_de("cdf", "quarterfinals") == "Quarts de finale" and tour_de("cdf", "semifinals") == "Demi-finales" and tour_de("cdf", "final") == "Finale"
    assert tour_de("cdf", "first-round") == "1er tour" and tour_de("cdf", "inconnu") == ""
    assert tour_de("tdc", "2025-french-super-cup") == "Finale"
    assert rang_tour("qualifying-round") < rang_tour("preliminary-round") < rang_tour("first-round") < rang_tour("eighth-round") \
        < rang_tour("round-of-128") < rang_tour("round-of-64") < rang_tour("round-of-32") < rang_tour("round-of-16") \
        < rang_tour("quarterfinals") < rang_tour("semifinals") < rang_tour("final") < rang_tour("x")
    assert TOURS_DIRECT <= set(TOURS) and TOURS_REGIONAUX <= set(TOURS)
    # --- filtrage des tours (tour_inclus) ---
    assert not tour_inclus("fac", "qualifying-round") and not tour_inclus("fac", "first-round") and not tour_inclus("fac", "second-round")
    assert tour_inclus("fac", "third-round") and tour_inclus("fac", "fifth-round") and tour_inclus("fac", "final")
    assert not tour_inclus("cdr", "qualifying-round") and tour_inclus("cdr", "first-round") and tour_inclus("cdr", "round-of-64")
    assert tour_inclus("cit", "preliminary-round") and tour_inclus("cit", "first-round") and tour_inclus("cit", "final")
    assert tour_inclus("dfb", "first-round") and tour_inclus("dfb", "final")
    e7 = _fixture("scoreboard_cdf_20261115_7e_tour.json")["events"]
    e32 = _fixture("scoreboard_cdf_20251219_32es.json")["events"]
    eq = _fixture("scoreboard_cdf_20260304_quarts.json")["events"]
    ef = _fixture("scoreboard_cdf_20260522_finale.json")["events"]
    t25 = _fixture("scoreboard_tdc_20260108.json")["events"]
    t26 = _fixture("scoreboard_tdc_20260816.json")["events"]
    assert edition_de("cdf", e7[0], "2026-11-15") == "2026-27" and edition_de("cdf", e32[0], "2025-12-19") == "2025-26"
    assert edition_de("tdc", t25[0], "2026-01-08") == "2025" and edition_de("tdc", t26[0], "2026-08-16") == "2026"
    assert edition_de("cdf", {}, "2026-11-15") == "2026-27" and edition_de("cdf", {}, "2027-03-01") == "2026-27"   # repli : la saison du jour
    assert edition_de("fac", {"season": {"year": 2026}}, "2027-01-10") == "2026-27"
    assert edition_de("dfb", {"season": {"year": 2025}}, "2026-05-23") == "2025-26"
    assert edition_de("cit", {}, "2026-12-10") == "2026-27"
    assert edition_de("cdr", {"season": {"year": 2026}}, "2027-01-10") == "2026-27"
    # --- un match : tour, tirs au but (ESPN `shootoutScore`), niveau des clubs pros ---
    pro = {"175": "L1", "2502": "L1"}
    pen = next(m for m in (match_cn("cdf", ev, "2026-11-15") for ev in e7) if m.get("tab"))
    assert pen["stage"] == "knockout" and pen["tour_slug"] == "seventh-round" and pen["round"]["name"] == "7e tour" \
        and pen["tab"] == [1, 3] and pen["penalties"] == "1-3" and pen["flux"] == "reduit" and pen["source"] == "ESPN" \
        and pen["finished"] and pen["edition"] == "2026-27" and pen["home_team"]["is_french"] and pen["is_french_match"], pen
    mf = match_cn("cdf", ef[0], "2026-05-22", pro)
    assert (mf["home_team"]["name"], mf["home_team"]["score"], mf["away_team"]["name"], mf["away_team"]["score"]) == ("Lens", 3, "Nice", 1)
    assert mf["home_team"]["niveau"] == "L1" and mf["away_team"]["niveau"] == "L1" and "tab" not in mf and mf["tour_court"] == "Finale"
    mq = match_cn("cdf", eq[0], "2026-03-04", pro)
    assert mq["tab"] == [5, 6] and mq["status"] == "Terminé" and mq["tour_court"] == "Quarts de finale" and "niveau" not in mq["home_team"]
    mt = match_cn("tdc", t25[0], "2026-01-08")
    assert mt["tab"] == [4, 1] and mt["tour_court"] == "Finale" and mt["edition"] == "2025" and mt["date"] == "2026-01-08"
    assert mt["home_team"]["official_name"] == "Paris Saint-Germain" and mt["home_team"]["score"] == 2 and mt["away_team"]["score"] == 2
    assert match_cn("tdc", t26[0], "2026-08-16")["edition"] == "2026"
    # FA Cup : flux complet (pas de flux="reduit"), source="ESPN (Opta)", pays="ENG", is_french_match=False
    ev_fac = {**e32[5], "id": "88001", "date": "2027-01-10T15:00Z", "season": {"year": 2026, "slug": "third-round"}}
    mfac = match_cn("fac", ev_fac, "2027-01-10", {mf["home_team"]["espn_id"]: "PL"})
    assert "flux" not in mfac and mfac["source"] == "ESPN (Opta)" and mfac["is_french_match"] is False \
        and mfac["edition"] == "2026-27" and mfac["tour_court"] == "3e tour" and mfac["home_team"]["country"] == "ENG", mfac
    # a_recollecter : TOURS_REGIONAUX bloque seulement cdf, pas dfb/cit/cdr
    m_reg = {"buts_incomplets": True, "tour_slug": "first-round", "date_utc": "2026-12-11T19:00:00Z"}
    assert not a_recollecter(m_reg, datetime(2026, 12, 12, 10, tzinfo=u), "cdf")
    assert a_recollecter(m_reg, datetime(2026, 12, 12, 10, tzinfo=u), "dfb")

    # --- collecte d'un jour (réseau simulé : ligues._get) ---
    scoreboards = {("cdf", "2026-11-15"): e7, ("cdf", "2025-12-19"): e32, ("cdf", "2026-03-04"): eq, ("tdc", "2026-01-08"): t25,
                   ("fac", "2027-01-10"): [ev_fac, {**ev_fac, "id": "88002", "season": {"year": 2026, "slug": "second-round"}}]}

    def sb(cle: str, j: str) -> Tuple[list, str]:
        return scoreboards.get((cle, j), []), "ok"

    appels: List[str] = []

    def faux_get(url: str) -> Tuple[Optional[Any], str]:
        appels.append(url)
        if "/summary?" in url:
            return {"gameInfo": {"venue": {"fullName": "Stade test"}}, "rosters": []}, "ok"      # 7e tour : aucune compo
        if "/plays?" in url:
            return {"items": [], "pageCount": 0}, "ok"
        if "/statistics" in url:
            return None, "absent"
        if "/roster" in url:
            return None, "absent"
        return None, "erreur"

    reel = ligues._get
    ligues._get = faux_get
    import enrichir_matchs
    enr_reel = enrichir_matchs.enrichir_matchs_jour
    enrichir_matchs.enrichir_matchs_jour = lambda *a, **k: None   # le complément FotMob / LFP ne doit JAMAIS appeler le réseau pendant l'essai
    try:
        with tempfile.TemporaryDirectory() as d:
            soir = datetime(2026, 11, 15, 22, 0, tzinfo=u)
            b = collecter("cdf", "2026-11-15", d, soir, False, {"134085": "L2"}, sb)
            assert (b["statut"], b["matchs"], b["termines"], b["edition"], b["tours"], b["pro"]) == \
                ("complet", 6, 6, "2026-27", ["seventh-round"], True), b
            f = _lire(os.path.join(d, "coupes", "cdf", "2026-27", "2026-11-15.json"))
            ms = f["competitions"]["cdf"]["matches"]
            assert len(ms) == 6 and all(m["flux"] == "reduit" and m["source"] == "ESPN" and m["momentum"] == [] for m in ms)
            assert all(m["stats"] == {"all": [], "1st": [], "2nd": []} and m["players"] == {} for m in ms)
            assert sum(1 for m in ms if m.get("tab")) == 2 and f["competitions"]["cdf"]["standings_source"] == "absent"
            idx = _lire(os.path.join(d, "coupes", "cdf", "2026-27", "index.json"))
            assert idx[0]["par_tour"] == {"7e tour": 6} and idx[0]["pro"] is True and idx[0]["termines"] == 6
            ecrire_matchs_clubs(d, ["cdf"])
            mc = _lire(os.path.join(d, "coupes", "cdf", "2026-27", "clubs.json"))["clubs"]
            assert sum(len(v) for v in mc.values()) == 12 and all(len(v) == 1 for v in mc.values()), mc
            un = next(iter(mc.values()))[0]
            assert un["comp"] == "cdf" and un["tour"] == "7e tour" and un["soiree"] == "2026-11-15" and un["resultat"] in "VND", un
            assert _lire(os.path.join(d, "coupes", "index.json")) == {"cdf": {"nom": "Coupe de France", "editions": ["2026-27"],
                                                                              "defaut": "2026-27"}}
            n = len(appels)
            # un match complet n'est jamais recollecté
            b2 = collecter("cdf", "2026-11-15", d, soir, False, None, sb)
            assert len(appels) == n and b2["nouveaux"] == 0 and b2["ecrit"] is False and b2["pro"] is None
            # FA Cup : second-round filtré par tour_inclus, third-round sans flux="reduit" et jamais recollecté
            bfac = collecter("fac", "2027-01-10", d, datetime(2027, 1, 10, 22, 0, tzinfo=u), False, None, sb)
            assert (bfac["statut"], bfac["matchs"], bfac["termines"], bfac["tours"]) == ("complet", 1, 1, ["third-round"]), bfac
            ffac = _lire(os.path.join(d, "coupes", "fac", "2026-27", "2027-01-10.json"))
            assert ffac["competitions"]["fac"]["pays"] == "ENG"
            assert "flux" not in ffac["competitions"]["fac"]["matches"][0]
            n_fac = len(appels)
            bfac2 = collecter("fac", "2027-01-10", d, datetime(2027, 1, 10, 23, 0, tzinfo=u), False, None, sb)
            assert len(appels) == n_fac and bfac2["nouveaux"] == 0 and bfac2["ecrit"] is False
            # fini depuis moins de 2 h : en attente, jour partiel
            tot = datetime(2026, 11, 15, 14, 30, tzinfo=u)
            with tempfile.TemporaryDirectory() as d2:
                b3 = collecter("cdf", "2026-11-15", d2, tot, False, None, sb)
                assert b3["statut"] == "partiel" and b3["termines"] < b3["matchs"] and b3["matchs"] == 6, b3
                ms3 = _lire(os.path.join(d2, "coupes", "cdf", "2026-27", "2026-11-15.json"))["competitions"]["cdf"]["matches"]
                assert any(m.get("en_attente") for m in ms3)
            # jour sans match / scoreboard illisible
            assert collecter("cdf", "2026-11-16", d, soir, False, None, sb)["statut"] == "aucun_match"
            assert collecter("cdf", "2026-11-16", d, soir, False, None, lambda c, j: ([], "erreur"))["statut"] == "partiel"
            # Trophée : édition de la source, tirs au but, 1 match
            bt = collecter("tdc", "2026-01-08", d, datetime(2026, 1, 9, 6, 0, tzinfo=u), False, None, sb)
            assert (bt["statut"], bt["edition"], bt["matchs"], bt["tours"]) == ("complet", "2025", 1, ["2025-french-super-cup"]), bt
            assert _lire(os.path.join(d, "coupes", "index.json"))["tdc"]["editions"] == ["2025"]
            # reconstituée : marque posée
            collecter("cdf", "2025-12-19", d, datetime(2026, 2, 1, tzinfo=u), True, None, sb)
            assert _lire(os.path.join(d, "coupes", "cdf", "2025-26", "2025-12-19.json"))["reconstituee"] is True
            assert _lire(os.path.join(d, "coupes", "index.json"))["cdf"]["editions"] == ["2026-27", "2025-26"]

            # --- état : coupes avec matchs seulement, 60 jours, fusion d'une coupe à la fois ---
            e = ecrire_etat(d, "2026-11-15", {"cdf": b, "tdc": {"statut": "aucun_match", "matchs": 0, "termines": 0}}, soir)
            assert e["2026-11-15"]["coupes"] == {"cdf": {"edition": "2026-27", "statut": "complet", "matchs": 6, "termines": 6,
                                                         "tours": ["seventh-round"], "pro": True}} and e["2026-11-15"]["statut"] == "complet"
            e = ecrire_etat(d, "2026-11-15", {"tdc": {"statut": "partiel", "matchs": 1, "termines": 0, "edition": "2026", "tours": []}}, soir)
            assert sorted(e["2026-11-15"]["coupes"]) == ["cdf", "tdc"] and e["2026-11-15"]["statut"] == "partiel"
            e = ecrire_etat(d, "2026-11-16", {}, soir)
            assert e["2026-11-16"] == {"statut": "aucun_match", "coupes": {}, "maj": "2026-11-15T22:00:00Z"}
            e = ecrire_etat(d, "2026-12-20", {}, datetime(2026, 12, 20, tzinfo=u))
            assert "2026-11-15" in e
            e = ecrire_etat(d, "2027-02-02", {}, datetime(2027, 2, 2, tzinfo=u))
            assert "2026-11-15" not in e

            # --- programme : matchs à venir, jamais de tour deviné ---
            futur = {**e32[0], "id": "999", "date": "2026-12-19T19:45Z",
                     "status": {"type": {"name": "STATUS_SCHEDULED", "state": "pre", "completed": False}}}
            futur["competitions"] = [{**e32[0]["competitions"][0], "status": {"type": {"name": "STATUS_SCHEDULED", "state": "pre",
                                                                                      "completed": False}}}]
            futur["season"] = {"year": 2026, "slug": "round-of-64"}
            inconnu = {**futur, "id": "998", "season": {"year": 2026, "slug": "tour-qui-n-existe-pas"}}
            termine = {**e7[0], "id": "997"}
            pj = programme("cdf", [futur, inconnu, termine], datetime(2026, 12, 11, 12, tzinfo=u))
            assert [(x["id"], x["tour"], x["date"]) for x in pj["matchs"]] == [("espn-998", "", "2026-12-19"), ("espn-999", "32es de finale", "2026-12-19")] \
                or [x["id"] for x in pj["matchs"]] == ["espn-998", "espn-999"], pj
            assert all("score" not in x["home_team"] and x["stage"] == "knockout" for x in pj["matchs"])
            # programme FA Cup exclut first-round / second-round
            p_fac = programme("fac", [{**futur, "id": "777", "season": {"year": 2026, "slug": "second-round"}},
                                      {**futur, "id": "778", "season": {"year": 2026, "slug": "third-round"}}],
                              datetime(2026, 12, 11, 12, tzinfo=u))
            assert [x["id"] for x in p_fac["matchs"]] == ["espn-778"], p_fac
            vus: List[str] = []

            def sb_prog(cle: str, j: str) -> Tuple[list, str]:
                vus.append(j)
                return ([futur] if j == "2026-12-19" else []), "ok"
            now = datetime(2026, 12, 11, 12, tzinfo=u)
            programme_du_jour(d, ["cdf"], now, sb_prog)
            assert len(vus) == PROGRAMME_JOURS + 2 and vus[0] == "2026-12-10"
            p = _lire(os.path.join(d, "coupes", "cdf", "2026-27", "programme.json"))
            assert p["edition"] == "2026-27" and [x["id"] for x in p["matchs"]] == ["espn-999"] and p["matchs"][0]["tour"] == "32es de finale"
            vus.clear()
            programme_du_jour(d, ["cdf"], now, sb_prog)
            assert vus == []                                          # une lecture par jour et par coupe
            programme_du_jour(d, ["cdf"], now + timedelta(days=1), lambda c, j: ([], "erreur"))
            assert len(_lire(os.path.join(d, "coupes", "cdf", "2026-27", "programme.json"))["matchs"]) == 1   # lecture en erreur : rien ne change
            programme_du_jour(d, ["cdf"], now + timedelta(days=2), lambda c, j: ([], "ok"))
            assert _lire(os.path.join(d, "coupes", "cdf", "2026-27", "programme.json"))["matchs"] == []    # plus rien d'annoncé : vidé

            # --- reconstitution : jours terminés sans fichier (Trophée depuis le 1er août 2025) ---
            with tempfile.TemporaryDirectory() as d3:
                def sb_rec(cle: str, j: str) -> Tuple[list, str]:
                    return {("cdf", "2026-11-15"): e7, ("tdc", "2026-01-08"): t25, ("tdc", "2026-08-16"): t26}.get((cle, j), []), "ok"
                mois_vus = []
                def sb_mois(cle: str, m: str) -> Tuple[list, str]:
                    mois_vus.append((cle, m))
                    return {("cdf", "2026-11"): e7, ("tdc", "2026-01"): t25, ("tdc", "2026-08"): t26}.get((cle, m), []), "ok"
                auj = datetime(2026, 12, 11, 8, tzinfo=u)
                todo = a_reconstituer(d3, ["cdf", "tdc"], auj, None, sb_mois, lambda i: ([], "ok"))
                assert len(mois_vus) == 5 + 17 and ("tdc", "2025-08") in mois_vus and ("cdf", "2026-12") in mois_vus, mois_vus
                assert todo == [("2026-11-15", "cdf"), ("2026-08-16", "tdc"), ("2026-01-08", "tdc")], todo
                collecter("tdc", "2026-01-08", d3, auj, True, None, sb_rec)
                assert a_reconstituer(d3, ["tdc"], auj, None, sb_mois, lambda i: ([], "ok")) == [("2026-08-16", "tdc")]
                assert a_reconstituer(d3, ["cdf"], auj, "2026-11-16", sb_mois, lambda i: ([], "ok")) == []
                assert a_reconstituer(d3, ["cdf"], auj, None, lambda c, m: ([], "erreur"), lambda i: ([], "ok")) == []
    finally:
        ligues._get = reel
        enrichir_matchs.enrichir_matchs_jour = enr_reel
    # --- clubs pros : cache quotidien, panne = cache, jamais par nom, multi-pays ---
    with tempfile.TemporaryDirectory() as d:
        l1 = {str(i): ["x"] for i in range(18)}
        l2 = {str(100 + i): ["y"] for i in range(18)}
        r = clubs_pro(d, datetime(2026, 12, 11, 8, tzinfo=u), lambda lg: l1 if lg == "fl1" else l2)
        assert r["0"] == "L1" and r["100"] == "L2" and len(r) == 36
        assert clubs_pro(d, datetime(2026, 12, 11, 20, tzinfo=u), lambda lg: 1 / 0) == r                    # relu le même jour : aucune requête
        assert clubs_pro(d, datetime(2026, 12, 12, 8, tzinfo=u), lambda lg: {}) == r                       # panne : fichier de la veille
        pl = {str(200 + i): ["p"] for i in range(20)}
        ch = {str(300 + i): ["c"] for i in range(24)}
        r_fac = clubs_pro(d, datetime(2026, 12, 11, 8, tzinfo=u), lambda lg: pl if lg == "pl" else ch, cle="fac")
        assert r_fac["200"] == "PL" and r_fac["300"] == "CH" and len(r_fac) == 44
        cache_pro = _lire(os.path.join(d, FICHIER_PRO))
        assert "fl1" in cache_pro and "fl2" in cache_pro and "pl" in cache_pro and "eng2" in cache_pro
        assert "maj" in cache_pro and "maj_pl" in cache_pro
        assert clubs_pro(d, datetime(2026, 12, 11, 20, tzinfo=u), lambda lg: 1 / 0, cle="fac") == r_fac
        assert clubs_pro(d, datetime(2026, 12, 11, 20, tzinfo=u), lambda lg: 1 / 0, cle="cdf") == r
        assert clubs_pro(d, datetime(2026, 12, 12, 8, tzinfo=u), lambda lg: {}, cle="fac") == r_fac
        assert clubs_pro(d, datetime(2026, 12, 12, 8, tzinfo=u), lambda lg: {}, cle="dfb") is None        # pays absent du cache + panne
        assert clubs_pro(tempfile.mkdtemp(), datetime(2026, 12, 12, 8, tzinfo=u), lambda lg: {}) is None   # ni l'un ni l'autre : inconnu
    # --- 6e tour de la Coupe de France : FotMob (résultats seuls, tour absent d'ESPN) ---
    fm = _fixture("fotmob_cdf_6e_tour.json")
    lec = lambda i: (fm, "ok")
    jf = jours_fotmob("cdf", "2026-10-01", "2026-12-01", lec)
    assert sorted(jf) == ["2026-10-23", "2026-10-24", "2026-10-25", "2026-10-28", "2026-10-31", "2026-11-01"], jf
    assert jf["2026-10-28"] == ["fm-6503683", "fm-6503684"]                       # le reporté (FotMob « PP ») n'est pas écrit ; l'annulé l'est, avec son statut
    pen = next(match_fotmob("cdf", r) for r in fm if r["id"] == "6522596")
    assert pen["match_id"] == "fm-6522596" and pen["source"] == "FotMob" and pen["flux"] == "reduit" and pen["detail"] == "resultat"
    assert pen["tour_court"] == "6e tour" and pen["tour_slug"] == "sixth-round" and pen["stage"] == "knockout" and pen["edition"] == "2026-27"
    assert pen["home_team"]["score"] == 0 and pen["away_team"]["score"] == 0 and pen.get("tab") is None and pen["tab_vainqueur"] == "away"
    assert next(match_fotmob("cdf", r) for r in fm if r["id"] == "6522597")["tab_vainqueur"] == "home"      # éliminé = extérieur
    ann = next(match_fotmob("cdf", r) for r in fm if r["id"] == "6503684")
    assert ann["status"] == "Annulé" and ann["home_team"]["score"] is None and not ann["finished"]
    assert next(match_fotmob("cdf", r, {"165429": "L3"}) for r in fm if r["id"] == "6522596")["home_team"]["niveau"] == "L3"
    assert "niveau" not in pen["home_team"]                                       # sans identifiant connu : aucun niveau (jamais par nom)
    assert match_fotmob("cdf", {**fm[1], "status": {**fm[1]["status"], "scoreStr": ""}}) is None      # score illisible : rien d'écrit
    assert match_fotmob("cdf", {**fm[1], "away": {"name": "", "id": ""}}) is None
    j25, st25 = fotmob_du_jour("cdf", "2026-10-25", [], None, lec)
    assert st25 == "ok" and len(j25) == 2
    assert fotmob_du_jour("cdf", "2026-10-25", [{"season": {"slug": "sixth-round"}}], None, lec)[0] == []   # ESPN couvre le tour : jamais de doublon
    assert fotmob_du_jour("tdc", "2026-10-25", [], None, lec) == ([], "ok")
    with tempfile.TemporaryDirectory() as d6:
        auj6 = datetime(2026, 12, 15, 8, tzinfo=u)
        assert ("2026-10-24", "cdf") in a_reconstituer(d6, ["cdf"], auj6, "2026-10-23", lambda c, m: ([], "ok"), lec)
        # collecte d'un jour 100 % FotMob (aucun match ESPN) : fichier + index, annulé non compté, pro seulement pour L1 / L2
        nivs = {"165429": "L3", "889903": "L2"}
        b = collecter("cdf", "2026-10-28", d6, auj6, True, None, lambda c, j: ([], "ok"), lec, nivs)
        assert (b["statut"], b["matchs"], b["termines"], b["edition"], b["tours"], b["pro"]) == ("complet", 1, 1, "2026-27", ["sixth-round"], False), b
        idx6 = _lire(os.path.join(d6, "coupes", "cdf", "2026-27", "index.json"))
        assert idx6[0]["par_tour"] == {"6e tour": 1} and idx6[0]["termines"] == 1, idx6      # l'annulé (Sporting BM, L2) n'est ni compté ni « pro »
        assert collecter("cdf", "2026-10-28", d6, auj6, True, None, lambda c, j: ([], "ok"), lec, {"213658": "L2"})["pro"] is True   # club de L2 : « pro »
        f28 = _lire(os.path.join(d6, "coupes", "cdf", "2026-27", "2026-10-28.json"))["competitions"]["cdf"]["matches"]
        assert [m["match_id"] for m in f28] == ["fm-6503683", "fm-6503684"] and f28[1]["status"] == "Annulé" and f28[0]["source"] == "FotMob"
        b = collecter("cdf", "2026-10-23", d6, auj6, True, None, lambda c, j: ([], "ok"), lec, nivs)
        assert b["pro"] is False and b["matchs"] == 1, b                                  # un club de L3 ne compte pas comme « pro »
        assert all(m["tour_slug"] in TOURS_REGIONAUX for m in _lire(os.path.join(d6, "coupes", "cdf", "2026-27", "2026-10-23.json"))["competitions"]["cdf"]["matches"])
        import notification_jour
        assert notification_jour.comps_coupes_nationales({"coupes": {"cdf": {"matchs": 1, "pro": False, "tours": ["sixth-round"]}}}) == []   # 6e tour : jamais nommé
        assert not notification_jour.comps_coupes_nationales({"coupes": {"cdf": {"matchs": 1, "pro": b["pro"], "tours": b["tours"]}}})
        nf = niveaux_fotmob(d6, auj6, lambda fid: [str(fid * 100 + i) for i in range(12)])
        assert nf["5300"] == "L1" and nf["11000"] == "L2" and nf["897000"] == "L3" and len(nf) == 36
        assert niveaux_fotmob(d6, auj6, lambda fid: 1 / 0) == nf                  # relu le même jour : aucune requête
        assert niveaux_fotmob(tempfile.mkdtemp(), auj6, lambda fid: []) is None   # classements illisibles et pas de cache : inconnu
    for c in COUPES:
        assert c not in ligues.PRINCIPAUX and c not in ligues.SECONDAIRES
    import niveaux_coupes
    niveaux_coupes._test()
    print("[OK] coupes_nationales : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Coupe de France et Trophée des champions : collecte d'un jour -> dépôt de données")
    ap.add_argument("--date", help="AAAA-MM-JJ (jour de Paris ; défaut : aujourd'hui, heure UTC)")
    ap.add_argument("--du", help="première date d'une plage (avec --au) ; avec --reconstituer : début du balayage")
    ap.add_argument("--au")
    ap.add_argument("--donnees", default="../donnees-football")
    ap.add_argument("--coupes", default=",".join(COUPES))
    ap.add_argument("--etat", action="store_true", help="écrire etat_coupes_nationales.json (collecte quotidienne)")
    ap.add_argument("--sans-programme", action="store_true", help="ne pas relire le programme des matchs à venir")
    ap.add_argument("--niveaux", action="store_true", help="ajouter le niveau (N2, R3…) aux fichiers déjà publiés, sans appeler ESPN")
    ap.add_argument("--reconstituer", action="store_true", help="rejouer les jours passés sans fichier")
    ap.add_argument("--budget-min", type=float, default=40)
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
        raise SystemExit(0)
    cles = a.coupes.split(",")
    if a.niveaux:
        import niveaux_coupes
        niveaux_coupes.completer(a.donnees, cles)
        raise SystemExit(0)
    if a.reconstituer:
        reconstituer(a.donnees, cles, a.budget_min, a.du)
        agrege_matchs.ecrire(a.donnees)
        interet.ecrire(a.donnees)   # notes d'intérêt des matchs : jamais bloquant
        raise SystemExit(0)
    if a.du and a.au:
        d, fin = date.fromisoformat(a.du), date.fromisoformat(a.au)
        jours = []
        while d <= fin:
            jours.append(d.isoformat())
            d += timedelta(days=1)
    else:
        jours = [a.date or datetime.now(timezone.utc).date().isoformat()]
    for j in jours:
        b = traiter_jour(j, a.donnees, cles, avec_programme=not a.sans_programme)
        if a.etat:
            ecrire_etat(a.donnees, j, b, datetime.now(timezone.utc))
    agrege_matchs.ecrire(a.donnees)   # fichier de l'onglet Matchs : jamais bloquant
    interet.ecrire(a.donnees)   # notes d'intérêt des matchs : jamais bloquant
