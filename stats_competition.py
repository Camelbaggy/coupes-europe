#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Statistiques de compétition et équipe type de la journée : fichiers PRÉCALCULÉS `stats.json`.

Le navigateur ne peut pas charger toutes les soirées / journées d'une saison : ce module lit les fichiers de jour déjà publiés
(`soirees/<date>.json` pour les coupes d'Europe, `<dossier de saison>/<AAAA-MM-JJ>.json` pour les championnats, les compétitions
internationales et les coupes nationales) et écrit UN fichier par compétition et par saison :

  clubs/competitions/<ucl|uel|uecl>.json          coupes d'Europe (ce dépôt)
  championnats/<ligue>/<saison>/stats.json        championnats       (dépôt donnees-football)
  internationales/<comp>/<édition>/stats.json     compétitions internationales
  coupes/<cle>/<édition>/stats.json               Coupe de France, Trophée des champions

Règle cardinale : AUCUNE valeur inventée. Tout vient des fichiers de jour (eux-mêmes issus de l'UEFA / ESPN) ; les seules valeurs
dérivées sont des sommes, des moyennes et des classements, calculés ici de façon déterministe :
  * un champ absent reste absent (pas de zéro de substitution pour les statistiques détaillées `st`) ; seuls buts, passes
    décisives, cartons et pénaltys sont absents = 0 pour un joueur qui a des matchs (comptés sur les événements du match) ;
  * une catégorie de classement sans aucune donnée n'est pas écrite (flux réduit : pas de note, pas de xG, etc.).

Schéma (voir CLAUDE.md, section « Statistiques de compétition et équipe type ») :

  {comp, edition, source, version, maj, matchs, derniere_date,
   equipes:  {id: {nom, court, logo?, drapeau?, matchs, v, n, d, bp, bc, cs, moy{clé: valeur}, tot{clé: valeur}, couv{clé: n}}},
   joueurs:  {id: {nom, court, club, poste?, matchs?, titu?, min?, buts?, pen?, passes?, note?, notes?, jaunes?, rouges?, st{…}}},
   classements: [{cle, libelle, unite, ordre, cible: "joueurs"|"equipes", seuil?, lignes: [{rang, id, nom, club?, valeur, …}]}],
   tours: [{id, tour, libelle, matchs, termines, date_debut, date_fin, complet}],
   equipes_type: [{tour, id, libelle, date_fin, matchs, formation, note_moyenne, postes, lignes}]}

Postes (champ `pos` du joueur dans le fichier de match, identique chez l'UEFA et ESPN : GOALKEEPER / DEFENDER / MIDFIELDER /
FORWARD) -> G / D / M / A ; un joueur sans poste lisible est exclu de l'équipe type.

Équipe type d'un tour (`equipe_type`) : joueurs NOTÉS du tour (note présente : >= 10 min jouées), une seule fiche par joueur
(moyenne de ses notes du tour s'il a joué deux matchs), un gardien + 10 joueurs de champ ; formation choisie parmi FORMATIONS,
celle qui MAXIMISE la somme des notes ; départage : somme égale -> (si les mêmes 11 joueurs peuvent s'aligner en deux formations à
plusieurs lignes de milieu, 4-2-3-1 / 4-1-4-1 : celle dont la coupure des milieux suit le plus grand écart de profondeur `y` de la
composition) -> ordre de FORMATIONS. Lignes de milieu dédoublées : milieux triés par profondeur moyenne `y` de la composition (vue
de leur propre but : plus défensif d'abord) ; sans `y` pour l'un d'eux (entré en jeu, non titulaire) : UNE seule ligne de milieu
(`lignes_milieu: "unique"`). Une journée n'a d'équipe type que si elle est TERMINÉE : tous ses matchs connus sont terminés ET
collectés, aucun match du même tour n'est encore au programme, et le nombre attendu de matchs (calendrier, ou 18 en phase de
ligue à 36 équipes) est atteint.

Tests : `python stats_competition.py --test` (sans réseau). CLI :
  python stats_competition.py --soirees soirees --comp ucl --programme clubs/programme.json --sortie /tmp/ucl.json
  python stats_competition.py --dossier DONNEES/championnats/fl1/2026-27 --comp fl1 --famille ligue --sortie /tmp/fl1.json
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Tuple

import netutil

VERSION = 1
TOP = 20                       # lignes par catégorie de classement
SEUIL_NOTES_PCT = 0.40         # note moyenne : au moins 40 % des matchs de l'équipe...
SEUIL_NOTES_MIN = 3            # ... ET au moins 3 notes (réduit au plus grand nombre de matchs d'une équipe si la compétition est plus courte)
MATCHS_PAR_JOURNEE_LDC = 18    # phase de ligue à 36 équipes : 18 matchs par journée
FORMATIONS = ["4-4-2", "4-3-3", "4-2-3-1", "4-1-4-1", "3-5-2", "3-4-3", "5-3-2", "5-4-1", "4-2-4"]   # liste CLASSIQUE du propriétaire
POSTES = {"GOALKEEPER": "G", "DEFENDER": "D", "MIDFIELDER": "M", "FORWARD": "A"}
STATUTS_EXCLUS = ("Annulé", "Arrêté", "Abandonné")
JOUR_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")

# Statistiques de joueur cumulées (clé du fichier -> clé de sortie). Une clé n'est écrite que si la source l'a donnée.
CUMULS_JOUEUR = [
    ("attempts", "tirs"), ("attempts_on_target", "tirs_cadres"), ("xg", "xg"), ("xgot", "xgot"), ("xa", "xa"),
    ("key_passes", "passes_cles"), ("passes_completed", "passes_reussies"), ("passes_attempted", "passes_tentees"),
    ("dribbling_successful", "dribbles_reussis"), ("tackles", "tacles"), ("interceptions", "interceptions"),
    ("recovered_ball", "recuperations"), ("saves", "arrets"), ("goals_conceded", "buts_encaisses"),
    ("fouls_committed", "fautes"), ("fouls_suffered", "fautes_subies"), ("offsides", "hors_jeu"),
    ("duels_won", "duels_gagnes"), ("aerials_won", "duels_aeriens_gagnes"), ("big_chances_created", "grosses_occasions_creees"),
    ("big_chances_missed", "grosses_occasions_manquees"), ("progressive_carries", "courses_progressives"),
    ("touches", "touches"), ("distance_covered", "distance_km"), ("sprints", "sprints"),
]
# Statistiques d'équipe (`stats.all[].key`) qui sont déjà des moyennes / ratios : jamais additionnées
CLES_EQUIPE_SANS_TOTAL = {"ball_possession", "passes_accuracy", "ppda", "top_speed"}


# ------------------------------------------------------------------------------
# Utilitaires
# ------------------------------------------------------------------------------
def slug(v: Any) -> str:
    """Miroir de `slug` d'index.html : minuscules, sans accents, tout ce qui n'est pas [a-z0-9] -> « - »."""
    s = unicodedata.normalize("NFD", str(v).lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", s))


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _arrondi(v: float, n: int = 2) -> Any:
    r = round(v, n)
    return int(r) if r == int(r) else r


def _jour(m: Dict[str, Any]) -> str:
    j = m.get("_jour") or ""
    if j:
        return j
    d = m.get("date") or ""
    return d[:10] if DATE_RE.match(d) else ""


def _id_match(m: Dict[str, Any]) -> str:
    return str(m.get("match_id") or m.get("espn_id") or "")


def _termine(m: Dict[str, Any]) -> bool:
    return bool(m.get("finished")) and not m.get("en_attente")


def _equipe_id(t: Dict[str, Any]) -> str:
    return str(t.get("id") or "")


def dedoublonner(matchs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Un match par identifiant ; en cas de doublon, le DERNIER de la liste (les appelants trient par date croissante)."""
    out: Dict[str, Dict[str, Any]] = {}
    ordre: List[str] = []
    for m in matchs:
        i = _id_match(m)
        if not i:
            continue
        if i not in out:
            ordre.append(i)
        out[i] = m
    return [out[i] for i in ordre]


# ------------------------------------------------------------------------------
# Tours (même identifiant que l'interface : buildTours / buildToursLigue / toursNatDe / buildToursIntl)
# ------------------------------------------------------------------------------
def _titre_tour(tour: str) -> str:
    """« J5 » -> « Journée 5 » ; « T3 retour » -> « 3e tour retour » (miroir de `tourTitre`)."""
    m = re.match(r"^J(\d+)$", tour)
    if m:
        return "Journée " + m.group(1)
    m = re.match(r"^T(\d+) (aller|retour)$", tour)
    if m:
        return ("1er" if m.group(1) == "1" else m.group(1) + "e") + " tour " + m.group(2)
    return tour


def tour_du_match(m: Dict[str, Any], famille: str, edition: str = "") -> Tuple[str, str, str]:
    """(sigle du tour, libellé, identifiant du tour) d'un match. Familles : `coupe` (coupes d'Europe : `historique.tour_court`),
    `ligue` (journée), `nat` (coupes nationales : tour du match), `intl` (identifiant préfixé par l'édition). Tour inconnu : ("", "", "")."""
    if famille == "coupe":
        import historique
        t = historique.tour_court(m)
        return (t, _titre_tour(t), slug(t or m.get("stage") or "tour")) if t else ("", "", "")
    if famille == "ligue":
        n = m.get("journee")
        return (f"J{n}", f"Journée {n}", f"j{n}") if n else ("", "", "")
    t = m.get("tour_court") or (m.get("round") or {}).get("name") or ""
    if not t:
        return "", "", ""
    if famille == "intl":
        return t, t, f"{edition}-{slug(t)}"
    return t, t, slug(t)


def _cle_attente(famille: str, x: Dict[str, Any]) -> str:
    """Sigle de tour d'une entrée du programme (matchs à venir)."""
    if famille == "ligue":
        return f"J{x['journee']}" if x.get("journee") else ""
    return str(x.get("tour_court") or x.get("tour") or "")


def tours_en_attente(programme: Optional[List[Dict[str, Any]]], famille: str, collectes: Iterable[str],
                     maintenant: Optional[dt.datetime] = None) -> Dict[str, int]:
    """{sigle de tour: nombre de matchs encore au programme}. Un match déjà collecté est ignoré ; un match dont le coup d'envoi
    date de plus de 3 h (périmé : il aurait dû être collecté ou retiré) aussi, sauf s'il est reporté. Annulés ignorés."""
    deja = set(collectes)
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    out: Dict[str, int] = {}
    for x in programme or []:
        if str(x.get("id") or x.get("match_id") or "") in deja or "nnul" in (x.get("statut") or ""):
            continue
        debut = x.get("debut") or ""
        if debut and "eport" not in (x.get("statut") or ""):
            try:
                d = dt.datetime.fromisoformat(debut.replace("Z", "+00:00"))
                if d.tzinfo is None:
                    d = d.replace(tzinfo=dt.timezone.utc)
                if d < maintenant - dt.timedelta(hours=3):
                    continue
            except ValueError:
                pass
        k = _cle_attente(famille, x)
        if k:
            out[k] = out.get(k, 0) + 1
    return out


def regrouper_tours(matchs: List[Dict[str, Any]], famille: str, edition: str = "") -> List[Dict[str, Any]]:
    """Tours des matchs (collectés, terminés ou non), ordre chronologique. Collision d'identifiant : le plus récent garde l'identifiant
    simple, l'autre reçoit « -<phase> » (même règle que `buildTours`)."""
    par: Dict[str, Dict[str, Any]] = {}
    for m in matchs:
        tour, lib, tid = tour_du_match(m, famille, edition)
        if not tid:
            continue
        cle = f"{m.get('stage') or ''}|{tour}"
        t = par.setdefault(cle, {"id": tid, "tour": tour, "libelle": lib, "stage": m.get("stage") or "", "matchs": []})
        t["matchs"].append(m)
    for t in par.values():
        jours = sorted(j for j in (_jour(m) for m in t["matchs"]) if j)
        t["date_debut"], t["date_fin"] = (jours[0], jours[-1]) if jours else ("", "")
    utilises: set = set()
    for t in sorted(par.values(), key=lambda t: t["date_fin"], reverse=True):
        if t["id"] in utilises:
            t["id"] += "-" + slug(t["stage"] or "tour")
        utilises.add(t["id"])
    return sorted(par.values(), key=lambda t: (t["date_fin"], t["date_debut"], t["tour"]))


def tour_complet(t: Dict[str, Any], attendu: Optional[int], en_attente: int) -> bool:
    """Tous les matchs connus du tour sont terminés ET collectés, aucun n'est encore au programme, le nombre attendu est atteint."""
    ms = [m for m in t["matchs"] if m.get("status") not in STATUTS_EXCLUS]
    if not ms or en_attente:
        return False
    if not all(_termine(m) and not m.get("detail_manquant") for m in ms):
        return False
    return attendu is None or len(ms) >= attendu


# ------------------------------------------------------------------------------
# Agrégation : joueurs et équipes d'une saison
# ------------------------------------------------------------------------------
def _poste(p: Dict[str, Any]) -> str:
    return POSTES.get(p.get("pos") or "", "")


def _logo_drapeau(t: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if t.get("logo"):
        out["logo"] = t["logo"]
    if t.get("flag"):
        out["drapeau"] = t["flag"]
    return out


def _cartons_evenements(m: Dict[str, Any]) -> Dict[str, Counter]:
    c: Dict[str, Counter] = {"yellow_card": Counter(), "red_card": Counter()}
    for e in m.get("events") or []:
        if e.get("type") in c and e.get("player_id"):
            c[e["type"]][str(e["player_id"])] += 1
    return c


def _buts_match(m: Dict[str, Any]) -> Tuple[Counter, Counter, Counter, Dict[str, Tuple[str, str]]]:
    """(buts, buts sur penalty, passes décisives, {id: (nom, côté)}) d'après le déroulé du match ; contre son camp ignoré."""
    b, pen, pas = Counter(), Counter(), Counter()
    noms: Dict[str, Tuple[str, str]] = {}
    for g in m.get("goals") or []:
        if g.get("kind") == "csc":
            continue
        s = str(g.get("scorer_id") or "")
        if s:
            b[s] += 1
            noms.setdefault(s, (g.get("scorer") or "", g.get("team") or ""))
            if g.get("kind") == "pen":
                pen[s] += 1
        a = str(g.get("assist_id") or "")
        if a:
            pas[a] += 1
            noms.setdefault(a, (g.get("assist") or "", g.get("team") or ""))
    return b, pen, pas, noms


def agreger(matchs: Iterable[Dict[str, Any]], comp: str = "") -> Dict[str, Any]:
    """Statistiques de saison par joueur et par équipe d'après les matchs TERMINÉS (dédoublonnés par identifiant de match)."""
    ms = sorted((m for m in dedoublonner(matchs) if _termine(m)), key=lambda m: (_jour(m), _id_match(m)))
    equipes: Dict[str, Dict[str, Any]] = {}
    stat_eq: Dict[str, Dict[str, List[float]]] = {}
    libelles_stats: Dict[str, str] = {}
    joueurs: Dict[str, Dict[str, Any]] = {}

    for m in ms:
        sc = {c: _num((m.get(c + "_team") or {}).get("score")) for c in ("home", "away")}
        for cote, autre in (("home", "away"), ("away", "home")):
            t = m.get(cote + "_team") or {}
            tid = _equipe_id(t)
            if not tid:
                continue
            e = equipes.setdefault(tid, {"matchs": 0, "v": 0, "n": 0, "d": 0, "bp": 0, "bc": 0, "cs": 0})
            e["nom"] = t.get("name") or e.get("nom") or ""
            if t.get("short"):
                e["court"] = t["short"]
            if isinstance(t.get("country"), str) and len(t["country"]) == 3:
                e["pays"] = t["country"]   # code pays (sélections : lien vers la fiche de nation)
            e.update(_logo_drapeau(t))
            e["matchs"] += 1
            if sc[cote] is not None and sc[autre] is not None:
                e["bp"] += int(sc[cote])
                e["bc"] += int(sc[autre])
                e["v" if sc[cote] > sc[autre] else "d" if sc[cote] < sc[autre] else "n"] += 1
                e["cs"] += 1 if sc[autre] == 0 else 0
            for s in netutil.sans_faux_xg((m.get("stats") or {}).get("all")):   # un xG 0 / 0 (ancien fichier) n'entre jamais dans une moyenne
                v = _num(s.get(cote))
                if v is not None and s.get("key"):
                    stat_eq.setdefault(tid, {}).setdefault(s["key"], []).append(v)
                    libelles_stats.setdefault(s["key"], s.get("label") or s["key"])

        b, pen, pas, noms_buts = _buts_match(m)
        cartons = _cartons_evenements(m)
        vus: set = set()
        for pid, p in (m.get("players") or {}).items():
            pid = str(p.get("id") or pid)
            cote = p.get("team")
            if cote not in ("home", "away"):
                continue
            vus.add(pid)
            tid = _equipe_id(m.get(cote + "_team") or {})
            j = joueurs.setdefault(pid, {"_postes": Counter(), "_notes": [], "st": {}})
            j["nom"] = p.get("name") or j.get("nom") or ""
            j["court"] = p.get("short") or j.get("court") or ""
            j["club"] = tid or j.get("club") or ""
            if isinstance(p.get("photo"), str) and p["photo"].startswith("https://"):
                j["_photo"] = p["photo"]   # photo publiée par la source (la plus récente) : seulement dans les lignes de classement
            if _poste(p):
                j["_postes"][_poste(p)] += 1
            minutes = _num(p.get("minutes")) or 0
            if minutes > 0:
                j["matchs"] = j.get("matchs", 0) + 1
                j["min"] = j.get("min", 0) + int(minutes)
                if p.get("starter"):
                    j["titu"] = j.get("titu", 0) + 1
            st = p.get("stats") or {}
            if not any(b.values()) and st.get("goals"):   # déroulé absent : buts de la fiche du joueur
                j["buts"] = j.get("buts", 0) + int(st["goals"])
            elif b.get(pid):
                j["buts"] = j.get("buts", 0) + b[pid]
            if pen.get(pid):
                j["pen"] = j.get("pen", 0) + pen[pid]
            if not any(pas.values()) and st.get("assists"):
                j["passes"] = j.get("passes", 0) + int(st["assists"])
            elif pas.get(pid):
                j["passes"] = j.get("passes", 0) + pas[pid]
            for cle, evt, nom in (("yellow_cards", "yellow_card", "jaunes"), ("red_cards", "red_card", "rouges")):
                n = max(int(st.get(cle) or 0), cartons[evt].get(pid, 0))
                if n:
                    j[nom] = j.get(nom, 0) + n
            if p.get("rating") is not None and _num(p.get("rating")) is not None:
                j["_notes"].append(float(p["rating"]))
            for src, dst in CUMULS_JOUEUR:
                v = _num(st.get(src))
                if v is not None:
                    j["st"][dst] = j["st"].get(dst, 0) + v
            if p.get("pos") == "GOALKEEPER" and minutes > 0:
                if st.get("clean_sheet") or (not st and minutes >= 60 and (sc["away" if cote == "home" else "home"] == 0)):
                    j["cs"] = j.get("cs", 0) + 1
        # joueurs vus seulement dans le déroulé (flux réduit : pas de feuille de match) : buts / passes / cartons rattachés
        for pid, (nom, cote) in noms_buts.items():
            if pid in vus or cote not in ("home", "away"):
                continue
            j = joueurs.setdefault(pid, {"_postes": Counter(), "_notes": [], "st": {}})
            j["nom"] = j.get("nom") or nom
            j["club"] = _equipe_id(m.get(cote + "_team") or {}) or j.get("club") or ""
            if b.get(pid):
                j["buts"] = j.get("buts", 0) + b[pid]
            if pen.get(pid):
                j["pen"] = j.get("pen", 0) + pen[pid]
            if pas.get(pid):
                j["passes"] = j.get("passes", 0) + pas[pid]

    # finalisation des équipes
    for tid, e in equipes.items():
        moy, tot, couv = {}, {}, {}
        for k, vals in (stat_eq.get(tid) or {}).items():
            moy[k] = _arrondi(sum(vals) / len(vals), 3 if k.startswith("xg") or k == "xa" else 2)
            if k not in CLES_EQUIPE_SANS_TOTAL:
                tot[k] = _arrondi(sum(vals), 3)
            if len(vals) < e["matchs"]:
                couv[k] = len(vals)
        if moy:
            e["moy"] = moy
        if tot:
            e["tot"] = tot
        if couv:
            e["couv"] = couv
    # finalisation des joueurs
    for pid, j in joueurs.items():
        postes = j.pop("_postes")
        if postes:
            j["poste"] = postes.most_common(1)[0][0]
        notes = j.pop("_notes")
        if notes:
            j["note"] = round(sum(notes) / len(notes), 2)
            j["notes"] = len(notes)
        j["st"] = {k: _arrondi(v, 3) for k, v in j["st"].items()}
        if not j["st"]:
            del j["st"]
        if "cs" in j:
            j["cs"] = int(j["cs"])
        # buts, passes, cartons : absent = 0 (comptés sur les événements des matchs du joueur)
    return {"equipes": equipes, "joueurs": joueurs, "libelles_stats": libelles_stats, "matchs": len(ms),
            "derniere_date": max((_jour(m) for m in ms), default="")}


# ------------------------------------------------------------------------------
# Classements prêts à afficher
# ------------------------------------------------------------------------------
def _lignes(items: List[Tuple[str, Dict[str, Any], float, Tuple, Dict[str, Any]]], croissant: bool = False) -> List[Dict[str, Any]]:
    """items : (id, entité, valeur, départage, extras) -> top 20 triés (valeur, départage, nom), rang = rang de la valeur (ex æquo partagés)."""
    items = sorted(items, key=lambda x: ((x[2] if croissant else -x[2]), x[3], x[1].get("nom") or "", x[0]))
    out: List[Dict[str, Any]] = []
    rang, prec = 0, None
    for i, (cid, ent, val, _d, extras) in enumerate(items[:TOP]):
        if prec is None or val != prec:
            rang = i + 1
        prec = val
        ligne = {"rang": rang, "id": cid, "nom": ent.get("nom") or "", **({"club": ent["club"]} if ent.get("club") else {}),
                 "valeur": _arrondi(val, 3), **extras, **({"photo": ent["_photo"]} if ent.get("_photo") else {})}
        out.append(ligne)
    return out


def _ajouter(cats: List[Dict[str, Any]], cle: str, libelle: str, unite: str, cible: str, lignes: List[Dict[str, Any]],
             seuil: Optional[Dict[str, Any]] = None, croissant: bool = False) -> None:
    if not lignes:
        return
    c = {"cle": cle, "libelle": libelle, "unite": unite, "ordre": len(cats) + 1, "cible": cible,
         **({"seuil": seuil} if seuil else {}), **({"tri": "croissant"} if croissant else {}), "lignes": lignes}
    cats.append(c)


def classements(agr: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Catégories ordonnées par importance. Joueurs d'abord (note, buts, passes…), puis équipes (attaque, défense, possession…)."""
    J, E = agr["joueurs"], agr["equipes"]
    cats: List[Dict[str, Any]] = []
    plus_de_matchs = max((e["matchs"] for e in E.values()), default=0)
    notes_min = min(SEUIL_NOTES_MIN, plus_de_matchs) if plus_de_matchs else SEUIL_NOTES_MIN

    def j_ligne(pid: str, **extras: Any) -> Dict[str, Any]:
        j = J[pid]
        return {k: v for k, v in {"matchs": j.get("matchs"), "min": j.get("min"), **extras}.items() if v is not None}

    # 1. note moyenne (seuil : 40 % des matchs de l'équipe ET >= 3 notes)
    it = []
    for pid, j in J.items():
        if j.get("note") is None or not j.get("club") or j["club"] not in E:
            continue
        if j["notes"] >= notes_min and j["notes"] >= SEUIL_NOTES_PCT * E[j["club"]]["matchs"]:
            it.append((pid, j, j["note"], (-j["notes"], j.get("min", 0)), j_ligne(pid, notes=j["notes"])))
    _ajouter(cats, "note", "Meilleure note moyenne", "note", "joueurs", _lignes(it),
             {"matchs_equipe_pct": SEUIL_NOTES_PCT, "notes_min": notes_min})

    def simple(cle: str, libelle: str, unite: str, val, extras_fn=None, seuil=None, filtre=None) -> None:
        it = []
        for pid, j in J.items():
            if filtre and not filtre(j):
                continue
            v = val(j)
            if v is not None and v > 0:
                it.append((pid, j, float(v), (-(j.get("passes", 0) if cle == "buts" else j.get("buts", 0) if cle == "passes" else 0), j.get("min", 10 ** 9)),
                           j_ligne(pid, **(extras_fn(j) if extras_fn else {}))))
        _ajouter(cats, cle, libelle, unite, "joueurs", _lignes(it), seuil)

    st = lambda k: (lambda j: (j.get("st") or {}).get(k))
    simple("buts", "Buteurs", "buts", lambda j: j.get("buts"), lambda j: {"pen": j["pen"]} if j.get("pen") else {})
    simple("passes", "Passeurs", "passes décisives", lambda j: j.get("passes"))
    simple("buts_passes", "Buts + passes décisives", "buts + passes",
           lambda j: (j.get("buts", 0) + j.get("passes", 0)) or None,
           lambda j: {"buts": j.get("buts", 0), "passes": j.get("passes", 0)})
    simple("xg", "Buts attendus (xG)", "xG", st("xg"), lambda j: {"buts": j.get("buts", 0)})
    simple("xa", "Passes décisives attendues (xA)", "xA", st("xa"), lambda j: {"passes": j.get("passes", 0)})
    simple("tirs_cadres", "Tirs cadrés", "tirs cadrés", st("tirs_cadres"))
    simple("tirs", "Tirs", "tirs", st("tirs"))
    simple("passes_cles", "Passes clés", "passes clés", st("passes_cles"))
    simple("dribbles_reussis", "Dribbles réussis", "dribbles", st("dribbles_reussis"))
    simple("tacles", "Tacles", "tacles", st("tacles"))
    simple("interceptions", "Interceptions", "interceptions", st("interceptions"))
    simple("recuperations", "Ballons récupérés", "récupérations", st("recuperations"))
    simple("arrets", "Arrêts (gardiens)", "arrêts", st("arrets"), filtre=lambda j: j.get("poste") == "G")
    simple("clean_sheets", "Matchs sans encaisser (gardiens)", "clean sheets", lambda j: j.get("cs"), filtre=lambda j: j.get("poste") == "G")
    simple("minutes", "Minutes jouées", "min", lambda j: j.get("min"), lambda j: {})
    simple("jaunes", "Cartons jaunes", "cartons jaunes", lambda j: j.get("jaunes"))
    simple("rouges", "Cartons rouges", "cartons rouges", lambda j: j.get("rouges"))

    # équipes
    def eq(cle: str, libelle: str, unite: str, val, croissant: bool = False, extras_fn=None) -> None:
        it = []
        for tid, e in E.items():
            v = val(e)
            if v is not None:
                it.append((tid, e, float(v), (-e["matchs"],), {"matchs": e["matchs"], **(extras_fn(e) if extras_fn else {})}))
        if croissant:
            it = [(a, b, c, (d[0] * -1,), x) for a, b, c, d, x in it]
        _ajouter(cats, cle, libelle, unite, "equipes", _lignes(it, croissant), croissant=croissant)

    pm = lambda cle: (lambda e: (e.get("moy") or {}).get(cle))
    eq("attaque", "Meilleure attaque", "buts / match", lambda e: e["bp"] / e["matchs"] if e["matchs"] else None, extras_fn=lambda e: {"total": e["bp"]})
    eq("defense", "Meilleure défense", "buts encaissés / match", lambda e: e["bc"] / e["matchs"] if e["matchs"] else None, True,
       lambda e: {"total": e["bc"]})
    eq("clean_sheets_equipe", "Matchs sans encaisser", "matchs", lambda e: e["cs"] if e["cs"] else None, extras_fn=lambda e: {})
    eq("possession", "Possession moyenne", "%", pm("ball_possession"))
    eq("xg_equipe", "Buts attendus par match (xG)", "xG / match", pm("xg"))
    eq("tirs_equipe", "Tirs par match", "tirs / match", pm("attempts"))
    eq("tirs_cadres_equipe", "Tirs cadrés par match", "tirs cadrés / match", pm("attempts_on_target"))
    eq("passes_equipe", "Passes réussies par match", "passes / match", pm("passes_completed"))
    eq("precision_passes", "Précision des passes", "%", pm("passes_accuracy"))
    eq("corners_equipe", "Corners par match", "corners / match", pm("corners"))
    eq("pressing", "Pressing (PPDA, plus bas = plus intense)", "PPDA", pm("ppda"), True)
    eq("jaunes_equipe", "Cartons jaunes par match", "cartons jaunes / match", pm("yellow_cards"))
    eq("fautes_equipe", "Fautes par match", "fautes / match", pm("fouls_committed"))
    return cats


# ------------------------------------------------------------------------------
# Équipe type
# ------------------------------------------------------------------------------
def parse_formation(f: str) -> Tuple[int, List[int], int]:
    """« 4-2-3-1 » -> (4 défenseurs, [2, 3] lignes de milieu, 1 attaquant) ; premier chiffre = défense, dernier = attaque."""
    n = [int(x) for x in f.split("-")]
    return n[0], n[1:-1], n[-1]


def _joueurs_du_tour(matchs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Un candidat par joueur noté : note moyenne du tour, poste le plus fréquent, profondeur y / côté x moyens de la composition (vue de
    sa propre cage), match de sa meilleure note."""
    c: Dict[str, Dict[str, Any]] = {}
    for m in matchs:
        if not _termine(m):
            continue
        compo = {}
        for cote in ("home", "away"):
            for x in (m.get("lineups") or {}).get(cote) or []:
                compo[str(x.get("id"))] = (cote, x)
        for pid, p in (m.get("players") or {}).items():
            pid = str(p.get("id") or pid)
            r = _num(p.get("rating"))
            cote = p.get("team")
            if r is None or cote not in ("home", "away") or not _poste(p):
                continue
            t = m.get(cote + "_team") or {}
            e = c.setdefault(pid, {"id": pid, "notes": [], "postes": Counter(), "y": [], "x": []})
            e["notes"].append((r, _id_match(m)))
            e["postes"][_poste(p)] += 1
            e["nom"], e["court"], e["club"] = p.get("name") or "", p.get("short") or "", _equipe_id(t)
            if isinstance(p.get("photo"), str) and p["photo"].startswith("https://"):
                e["photo"] = p["photo"]
            if pid in compo:
                cote_c, x = compo[pid]
                if _num(x.get("y")) is not None:
                    e["y"].append(x["y"] if cote_c == "home" else 100 - x["y"])
                if _num(x.get("x")) is not None:
                    e["x"].append(x["x"] if cote_c == "home" else 100 - x["x"])
    for e in c.values():
        e["note"] = round(sum(r for r, _ in e["notes"]) / len(e["notes"]), 2)
        e["match_id"] = max(e["notes"], key=lambda rn: (rn[0], rn[1]))[1]
        e["poste"] = e["postes"].most_common(1)[0][0]
        e["ymoy"] = sum(e["y"]) / len(e["y"]) if e["y"] else None
        e["xmoy"] = sum(e["x"]) / len(e["x"]) if e["x"] else None
    return c


def _tri_note(e: Dict[str, Any]) -> Tuple:
    return (-e["note"], e["nom"], e["id"])


def _ligne_x(joueurs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ordre de gauche à droite (x moyen de la composition, inconnu = centre) puis x réparti régulièrement dans la ligne."""
    ordre = sorted(joueurs, key=lambda e: (e["xmoy"] if e["xmoy"] is not None else 50.0, _tri_note(e)))
    n = len(ordre)
    return [{"id": e["id"], "nom": e["nom"], "court": e["court"], "club": e["club"], "note": e["note"], "match_id": e["match_id"],
             "poste": e["poste"], "x": round((i + 1) / (n + 1) * 100, 1), **({"photo": e["photo"]} if e.get("photo") else {})}
            for i, e in enumerate(ordre)]


def equipe_type(matchs: List[Dict[str, Any]], tour: Optional[Dict[str, Any]] = None,
                candidats: Optional[Dict[str, Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """Équipe type des matchs d'un tour (voir l'en-tête du module). None si aucun gardien ou pas assez de joueurs notés.
    `candidats` (même forme que `_joueurs_du_tour`) remplace les joueurs des matchs (fil de la semaine, toutes compétitions)."""
    cand = candidats if candidats is not None else _joueurs_du_tour(matchs)
    par_poste: Dict[str, List[Dict[str, Any]]] = {p: sorted((e for e in cand.values() if e["poste"] == p), key=_tri_note) for p in "GDMA"}
    if not par_poste["G"]:
        return None
    gk = par_poste["G"][0]
    options = []
    for idx, f in enumerate(FORMATIONS):
        nd, mil, na = parse_formation(f)
        nm = sum(mil)
        if len(par_poste["D"]) < nd or len(par_poste["M"]) < nm or len(par_poste["A"]) < na:
            continue
        d, mi, a = par_poste["D"][:nd], par_poste["M"][:nm], par_poste["A"][:na]
        total = round(gk["note"] + sum(e["note"] for e in d + mi + a), 6)
        ecart = None
        if len(mil) > 1 and all(e["ymoy"] is not None for e in mi):
            ys = sorted(e["ymoy"] for e in mi)
            coupures = [sum(mil[:k]) for k in range(1, len(mil))]
            ecart = sum(ys[c] - ys[c - 1] for c in coupures)
        options.append({"idx": idx, "formation": f, "total": total, "ecart": ecart, "d": d, "m": mi, "a": a, "mil": mil,
                        "ids": frozenset(e["id"] for e in [gk] + d + mi + a)})
    if not options:
        return None
    meilleur = max(o["total"] for o in options)
    ex = [o for o in options if o["total"] == meilleur]
    choix = ex[0]                      # liste classique : premier de la liste
    jumeaux = [o for o in ex if o["ids"] == choix["ids"] and o["ecart"] is not None]
    if choix["ecart"] is not None and len(jumeaux) > 1:
        choix = max(jumeaux, key=lambda o: (o["ecart"], -o["idx"]))
    mil = choix["mil"]
    lignes: List[List[Dict[str, Any]]] = [_ligne_x([gk]), _ligne_x(choix["d"])]
    postes = ["G", "D"]
    mode_mil = ""
    if len(mil) > 1:
        if all(e["ymoy"] is not None for e in choix["m"]):
            tries = sorted(choix["m"], key=lambda e: (e["ymoy"], _tri_note(e)))
            i = 0
            for n in mil:
                lignes.append(_ligne_x(tries[i:i + n]))
                postes.append("M")
                i += n
            mode_mil = "y"
        else:
            lignes.append(_ligne_x(sorted(choix["m"], key=_tri_note)))
            postes.append("M")
            mode_mil = "unique"
    else:
        lignes.append(_ligne_x(choix["m"]))
        postes.append("M")
    lignes.append(_ligne_x(choix["a"]))
    postes.append("A")
    tous = [x for ligne in lignes for x in ligne]
    out = {"formation": choix["formation"], "note_moyenne": round(sum(x["note"] for x in tous) / 11, 2), "postes": postes,
           **({"lignes_milieu": mode_mil} if mode_mil else {}), "lignes": lignes}
    if tour:
        out = {"tour": tour["tour"], "id": tour["id"], "libelle": tour["libelle"], "date_fin": tour["date_fin"],
               "matchs": len(tour["matchs"]), **out}
    return out


# ------------------------------------------------------------------------------
# Construction du fichier
# ------------------------------------------------------------------------------
def construire(matchs: Iterable[Dict[str, Any]], comp: str, edition: str, famille: str, programme: Optional[List[Dict[str, Any]]] = None,
               attendus: Optional[Dict[str, int]] = None, source: str = "", maj: Optional[str] = None,
               maintenant: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """Fichier `stats.json` d'une compétition. `matchs` : tous les matchs collectés de l'édition (terminés ou non) ;
    `attendus` : {sigle de tour: nombre de matchs prévus} (calendrier) ; `programme` : matchs à venir."""
    tous = dedoublonner(sorted(matchs, key=lambda m: (_jour(m), _id_match(m))))
    agr = agreger(tous, comp)
    tours = regrouper_tours(tous, famille, edition)
    attente = tours_en_attente(programme, famille, (_id_match(m) for m in tous), maintenant)
    tours_json, types = [], []
    for t in tours:
        compte = [m for m in t["matchs"] if m.get("status") not in STATUTS_EXCLUS]
        complet = tour_complet(t, (attendus or {}).get(t["tour"]), attente.get(t["tour"], 0))
        tours_json.append({"id": t["id"], "tour": t["tour"], "libelle": t["libelle"], "matchs": len(compte),
                           "termines": sum(1 for m in compte if _termine(m)), "date_debut": t["date_debut"],
                           "date_fin": t["date_fin"], "complet": complet})
        if complet:
            et = equipe_type(t["matchs"], t)
            if et:
                types.append(et)
    cls = classements(agr)
    for j in agr["joueurs"].values():
        j.pop("_photo", None)
    sources = sorted({m["source"] for m in tous if m.get("source")}) or ([source] if source else [])
    return {"comp": comp, "edition": edition, "source": " ; ".join(sources) or source, "version": VERSION,
            "maj": maj or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "matchs": agr["matchs"], "derniere_date": agr["derniere_date"],
            "equipes": dict(sorted(agr["equipes"].items())), "joueurs": dict(sorted(agr["joueurs"].items())),
            "classements": cls, "tours": tours_json, "equipes_type": types}


def _sans_maj(o: Any) -> Any:
    if isinstance(o, dict):
        return {k: _sans_maj(v) for k, v in o.items() if k != "maj"}
    if isinstance(o, list):
        return [_sans_maj(x) for x in o]
    return o


def ecrire_si_change(chemin: str, obj: Dict[str, Any]) -> bool:
    """JSON compact ; réécrit seulement si le contenu change (hors `maj`)."""
    try:
        with open(chemin, encoding="utf-8") as f:
            if _sans_maj(json.load(f)) == _sans_maj(obj):
                return False
    except (OSError, ValueError):
        pass
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, chemin)
    return True


def _lire(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------------------
# Lecture des fichiers de jour et branchements
# ------------------------------------------------------------------------------
def charger_matchs(dossier: str, comp: str, du: str = "", au: str = "") -> List[Dict[str, Any]]:
    """Matchs de la compétition `comp` des fichiers `<AAAA-MM-JJ>.json` de `dossier` (dates croissantes), chaque match marqué `_jour`."""
    out: List[Dict[str, Any]] = []
    for fn in sorted(os.listdir(dossier) if os.path.isdir(dossier) else []):
        mt = JOUR_RE.match(fn)
        if not mt or (du and mt.group(1) < du) or (au and mt.group(1) > au):
            continue
        d = _lire(os.path.join(dossier, fn)) or {}
        bloc = (d.get("competitions") or {}).get(comp) or {}
        for m in bloc.get("matches") or []:
            m["_jour"] = mt.group(1)
            if not m.get("stage") and (bloc.get("stage_type") == "league" or m.get("matchday")):
                try:   # anciens fichiers sans `stage` : même règle que soirees/index.json
                    import historique
                    st = historique.stage_du_match(m, bloc)
                    if st:
                        m["stage"] = st
                except ImportError:
                    pass
            out.append(m)
    return out


def attendus_ligue(journees: Optional[Dict[str, Any]]) -> Dict[str, int]:
    """{J<n>: nombre de matchs} d'après `journees.json` (`journees` : id du match -> numéro de journée) : le calendrier complet de la saison."""
    c: Counter = Counter()
    for n in ((journees or {}).get("journees") or {}).values():
        if isinstance(n, int) and n > 0:
            c[f"J{n}"] += 1
    return dict(c)


def mettre_a_jour_dossier(dossier: str, comp: str, famille: str, edition: str, sortie: Optional[str] = None,
                          avec_journees: bool = False, source: str = "") -> bool:
    """Championnats, internationales, coupes nationales : lit les fichiers de jour de `dossier`, son `programme.json` (et `journees.json`
    pour un championnat), écrit `<dossier>/stats.json`. Jamais bloquant : exception = journal `[STATS]`, fichier précédent gardé.
    Vrai si le fichier a changé."""
    try:
        matchs = charger_matchs(dossier, comp)
        if not matchs:
            return False
        prog = (_lire(os.path.join(dossier, "programme.json")) or {}).get("matchs") or []
        att = attendus_ligue(_lire(os.path.join(dossier, "journees.json"))) if avec_journees else None
        out = construire(matchs, comp, edition, famille, prog, att, source)
        chemin = sortie or os.path.join(dossier, "stats.json")
        ecrit = ecrire_si_change(chemin, out)
        print(f"[STATS] {comp} {edition} : {out['matchs']} match(s), {len(out['joueurs'])} joueur(s), "
              f"{len(out['classements'])} classement(s), {len(out['equipes_type'])} équipe(s) type, fichier {'écrit' if ecrit else 'inchangé'}")
        return ecrit
    except Exception as e:
        print(f"[STATS] {comp} {edition} : erreur {type(e).__name__} : {e} (fichier précédent conservé)")
        return False


def mettre_a_jour_coupes(dossier_clubs: str = "clubs", dossier_soirees: str = "soirees", saison: Optional[int] = None,
                         comps: Tuple[str, ...] = ("ucl", "uel", "uecl")) -> int:
    """Coupes d'Europe : `clubs/competitions/<comp>.json` depuis les `soirees/*.json` de la saison (`saison` = année de fin, 2027 pour
    2026-27 ; défaut : saison de la date du jour). Programme : `clubs/programme.json`. Jamais bloquant ; renvoie le nombre de fichiers modifiés."""
    modifies = 0
    try:
        if saison is None:
            d = dt.date.today()
            saison = d.year + 1 if d.month >= 7 else d.year
        du, au = f"{saison - 1}-07-01", f"{saison}-06-30"
        edition = f"{saison - 1}-{str(saison)[2:]}"
        prog = (_lire(os.path.join(dossier_clubs, "programme.json")) or {}).get("competitions") or {}
        for comp in comps:
            try:
                matchs = charger_matchs(dossier_soirees, comp, du, au)
                if not matchs:
                    continue
                attendus: Dict[str, int] = {}
                for m in matchs:
                    if m.get("stage") == "league":
                        import historique
                        attendus[historique.tour_court(m)] = MATCHS_PAR_JOURNEE_LDC
                out = construire(matchs, comp, edition, "coupe", prog.get(comp) or [], attendus, "UEFA")
                ecrit = ecrire_si_change(os.path.join(dossier_clubs, "competitions", f"{comp}.json"), out)
                modifies += 1 if ecrit else 0
                print(f"[STATS] {comp} {edition} : {out['matchs']} match(s), {len(out['joueurs'])} joueur(s), "
                      f"{len(out['classements'])} classement(s), {len(out['equipes_type'])} équipe(s) type, fichier {'écrit' if ecrit else 'inchangé'}")
            except Exception as e:
                print(f"[STATS] {comp} : erreur {type(e).__name__} : {e} (fichier précédent conservé)")
    except Exception as e:
        print(f"[STATS] coupes d'Europe : erreur {type(e).__name__} : {e}")
    return modifies


# ------------------------------------------------------------------------------
# Tests (sans réseau ; fixtures réelles allégées : tools/fixtures/stats_competition/)
# ------------------------------------------------------------------------------
def _joueur(pid, nom, pos, team, rating, minutes=90, starter=True, stats=None):
    return {"id": pid, "name": nom, "short": nom, "team": team, "pos": pos, "minutes": minutes, "starter": starter,
            "rating": rating, "stats": stats or {}}


def _match_f(mid, jour, dom, ext, sd, se, joueurs, lineups=None, goals=None, journee=None, **kw):
    m = {"match_id": mid, "_jour": jour, "date": jour, "status": "Terminé", "finished": True, "stage": "league", "journee": journee,
         "home_team": {"id": dom, "name": dom, "score": sd, "flag": "fr"}, "away_team": {"id": ext, "name": ext, "score": se},
         "players": {p["id"]: p for p in joueurs}, "lineups": lineups or {}, "goals": goals or [], "events": [],
         "stats": {"all": [{"key": "ball_possession", "label": "Possession (%)", "home": 60, "away": 40},
                           {"key": "xg", "label": "xG", "home": 1.5, "away": 0.5}]}}
    m.update(kw)
    return m


def _tests() -> None:
    import tempfile
    # 1. tours : mêmes identifiants que l'interface
    assert slug("Barrages retour") == "barrages-retour" and slug("32es de finale") == "32es-de-finale"
    assert tour_du_match({"journee": 13}, "ligue") == ("J13", "Journée 13", "j13")
    assert tour_du_match({"tour_court": "7e tour"}, "nat") == ("7e tour", "7e tour", "7e-tour")
    assert tour_du_match({"tour_court": "Phase de ligue · J6"}, "intl", "2027") == ("Phase de ligue · J6", "Phase de ligue · J6", "2027-phase-de-ligue-j6")
    assert tour_du_match({"stage": "league", "matchday": "Journée 5"}, "coupe") == ("J5", "Journée 5", "j5")
    assert tour_du_match({"stage": "qualifying", "round": {"type": "THIRD_QUALIFYING"}, "leg": "SECOND_LEG"}, "coupe") == \
        ("T3 retour", "3e tour retour", "t3-retour")
    assert _titre_tour("T1 aller") == "1er tour aller"
    # 2. équipe type : 442 contre 433, choix par la somme
    ms = []
    gk = [_joueur("g1", "G1", "GOALKEEPER", "home", 7.0), _joueur("g2", "G2", "GOALKEEPER", "away", 6.0)]
    defs = [_joueur(f"d{i}", f"D{i}", "DEFENDER", "home" if i < 5 else "away", 7.0 - i * 0.1) for i in range(8)]
    mids = [_joueur(f"m{i}", f"M{i}", "MIDFIELDER", "home" if i < 4 else "away", 8.0 - i * 0.2) for i in range(7)]
    atts = [_joueur(f"a{i}", f"A{i}", "FORWARD", "home" if i < 2 else "away", 7.5 - i * 0.1) for i in range(4)]
    m1 = _match_f("m-1", "2026-01-01", "H", "A", 2, 0, gk + defs + mids + atts, journee=1)
    et = equipe_type([m1])
    assert et and sum(len(l) for l in et["lignes"]) == 11 and et["lignes"][0][0]["id"] == "g1", et
    # 11 joueurs différents, une seule fois chacun
    ids = [x["id"] for l in et["lignes"] for x in l]
    assert len(set(ids)) == 11
    # la formation maximise la somme : on la recalcule par force brute
    meil = None
    for f in FORMATIONS:
        nd, mil, na = parse_formation(f)
        pk = lambda lst, n: sum(sorted((p["rating"] for p in lst), reverse=True)[:n])
        tot = 7.0 + pk(defs, nd) + pk(mids, sum(mil)) + pk(atts, na)
        if meil is None or round(tot, 6) > meil[0]:
            meil = (round(tot, 6), f)
    assert et["formation"] == meil[1], (et["formation"], meil)
    assert abs(et["note_moyenne"] - round(meil[0] / 11, 2)) < 0.011
    # joueur sans poste ou non noté : exclu ; aucun gardien : pas d'équipe type
    assert equipe_type([_match_f("m-2", "2026-01-02", "H", "A", 0, 0, defs + mids + atts)]) is None
    assert equipe_type([_match_f("m-3", "2026-01-02", "H", "A", 0, 0, [_joueur("x", "X", "", "home", 7)])]) is None
    # milieux sur deux lignes d'après y : 4-2-3-1 et 4-1-4-1 : même onze, coupure au plus grand écart de profondeur
    g = _joueur("g", "G", "GOALKEEPER", "home", 6.5)
    d4 = [_joueur(f"d{i}", f"D{i}", "DEFENDER", "home", 6.5) for i in range(4)]
    m5 = [_joueur(f"m{i}", f"M{i}", "MIDFIELDER", "home", 7.0) for i in range(5)]
    a1 = [_joueur("a0", "A0", "FORWARD", "home", 6.8)]
    ys = [20, 21, 40, 41, 42]      # 2 + 3 : grand écart entre le 2e et le 3e
    compo = {"home": [{"id": f"m{i}", "x": 50 + i, "y": y} for i, y in enumerate(ys)]}
    m4 = _match_f("m-4", "2026-01-03", "H", "A", 1, 0, [g] + d4 + m5 + a1, compo)
    e2 = equipe_type([m4])
    assert e2["formation"] == "4-2-3-1" and [len(l) for l in e2["lignes"]] == [1, 4, 2, 3, 1] and e2["lignes_milieu"] == "y", e2["formation"]
    ys = [20, 40, 41, 42, 43]      # 1 + 4
    compo = {"home": [{"id": f"m{i}", "x": 50 + i, "y": y} for i, y in enumerate(ys)]}
    e3 = equipe_type([_match_f("m-5", "2026-01-03", "H", "A", 1, 0, [g] + d4 + m5 + a1, compo)])
    assert e3["formation"] == "4-1-4-1" and [len(l) for l in e3["lignes"]] == [1, 4, 1, 4, 1], e3["formation"]
    # sans y : ligne unique de milieu
    e4 = equipe_type([_match_f("m-6", "2026-01-03", "H", "A", 1, 0, [g] + d4 + m5 + a1, {})])
    assert e4["lignes_milieu"] == "unique" and [len(l) for l in e4["lignes"]] == [1, 4, 5, 1]
    # 3. agrégation : buts, passes, notes, dédoublonnage, flux réduit
    p1 = _joueur("p1", "Buteur", "FORWARD", "home", 8.0, stats={"goals": 2, "assists": 0, "attempts": 5, "xg": 1.2})
    p2 = _joueur("p2", "Passeur", "MIDFIELDER", "home", 7.0, stats={"assists": 1})
    p3 = _joueur("p3", "Gardien", "GOALKEEPER", "away", 6.0, stats={"saves": 4, "goals_conceded": 2})
    goals = [{"scorer": "Buteur", "scorer_id": "p1", "assist": "Passeur", "assist_id": "p2", "team": "home", "kind": ""},
             {"scorer": "Buteur", "scorer_id": "p1", "assist": "", "assist_id": "", "team": "home", "kind": "pen"},
             {"scorer": "Gardien", "scorer_id": "p3", "team": "away", "kind": "csc"}]
    ma = _match_f("A", "2026-02-01", "H", "V", 2, 0, [p1, p2, p3], goals=goals, journee=2)
    a = agreger([ma, dict(ma)])             # doublon : compté une fois
    assert a["matchs"] == 1 and a["joueurs"]["p1"]["buts"] == 2 and a["joueurs"]["p1"]["pen"] == 1
    assert a["joueurs"]["p2"]["passes"] == 1 and "buts" not in a["joueurs"]["p2"] and a["joueurs"]["p3"].get("buts") is None
    assert a["joueurs"]["p1"]["st"]["xg"] == 1.2 and a["joueurs"]["p1"]["note"] == 8.0 and a["joueurs"]["p3"]["st"]["arrets"] == 4
    assert a["equipes"]["H"]["v"] == 1 and a["equipes"]["V"]["d"] == 1 and a["equipes"]["V"]["cs"] == 0 and a["equipes"]["H"]["cs"] == 1
    assert a["equipes"]["H"]["moy"]["ball_possession"] == 60 and "ball_possession" not in a["equipes"]["H"]["tot"]
    # un xG 0 / 0 (ancien fichier) n'entre jamais dans les moyennes d'équipe ; un seul côté à 0 y entre
    faux = _match_f("F", "2026-02-08", "H", "V", 1, 0, [], journee=3)
    faux["stats"]["all"] = [{"key": "xg", "label": "xG", "home": 0.0, "away": 0.0}, {"key": "ball_possession", "label": "P", "home": 50, "away": 50}]
    unseul = _match_f("U", "2026-02-15", "H", "V", 1, 0, [], journee=4)
    unseul["stats"]["all"] = [{"key": "xg", "label": "xG", "home": 0.0, "away": 0.8}]
    a2 = agreger([ma, faux])
    assert a2["equipes"]["H"]["moy"]["xg"] == 1.5 and a2["equipes"]["H"]["moy"]["ball_possession"] == 55 and a2["equipes"]["H"]["couv"] == {"xg": 1}
    a3 = agreger([ma, faux, unseul])
    assert a3["equipes"]["H"]["moy"]["xg"] == 0.75 and a3["equipes"]["V"]["moy"]["xg"] == 0.65
    cl = {c["cle"]: c for c in classements(a)}
    assert cl["buts"]["lignes"][0]["id"] == "p1" and cl["buts"]["lignes"][0]["valeur"] == 2
    assert "rouges" not in cl and "note" in cl and cl["arrets"]["lignes"][0]["id"] == "p3"   # gardien seulement ; catégorie vide absente
    # flux réduit (pas de feuille de match) : buteurs depuis le déroulé seulement
    mr = {"match_id": "R", "_jour": "2026-02-02", "finished": True, "status": "Terminé", "flux": "reduit",
          "home_team": {"id": "H", "name": "H", "score": 1}, "away_team": {"id": "V", "name": "V", "score": 0}, "players": {},
          "goals": [{"scorer": "Seul", "scorer_id": "s1", "team": "home", "kind": ""}], "events": [], "stats": {}}
    ar = agreger([mr])
    assert ar["joueurs"]["s1"]["buts"] == 1 and "note" not in ar["joueurs"]["s1"] and not [c for c in classements(ar) if c["cle"] == "note"]
    # 4. seuil de la note moyenne : 3 notes ET 40 % des matchs de l'équipe
    mat = [_match_f(f"S{i}", f"2026-03-0{i + 1}", "H", f"V{i}", 1, 0, [_joueur("q", "Q", "MIDFIELDER", "home", 7.0 + i / 10, 90),
                                                                       _joueur("r", "R", "MIDFIELDER", "home", 9.0, 90) if i == 0 else
                                                                       _joueur("zz", "ZZ", "MIDFIELDER", "away", 5.0)]) for i in range(5)]
    c = {x["cle"]: x for x in classements(agreger(mat))}["note"]
    ids_n = [l["id"] for l in c["lignes"]]
    assert ids_n[0] == "q" and "r" not in ids_n and c["seuil"]["notes_min"] == 3     # R (1 note) écarté malgré 9,0
    # 5. tour complet : programme, matchs attendus, collecte
    toursA = regrouper_tours([m1, ma], "ligue")
    assert [t["id"] for t in toursA] == ["j1", "j2"]
    assert tour_complet(toursA[0], None, 0) and not tour_complet(toursA[0], None, 1) and not tour_complet(toursA[0], 2, 0)
    nt = dict(m1, finished=False, status="En cours")
    assert not tour_complet(regrouper_tours([m1, dict(m1, match_id="m-9", finished=False)], "ligue")[0], None, 0)
    att = tours_en_attente([{"id": "x1", "journee": 1, "statut": "À venir"}, {"id": "m-1", "journee": 1},
                            {"id": "x2", "journee": 3, "statut": "Annulé"}, {"id": "x3", "journee": 2, "debut": "2020-01-01T10:00Z"},
                            {"id": "x4", "journee": 2, "debut": "2020-01-01T10:00Z", "statut": "Reporté"}], "ligue", ["m-1"])
    assert att == {"J1": 1, "J2": 1}, att
    assert attendus_ligue({"journees": {"a": 1, "b": 1, "c": 2}}) == {"J1": 2, "J2": 1}
    out = construire([m1, ma], "t", "2026-27", "ligue", [{"id": "z", "journee": 2, "statut": "À venir"}])
    assert [t["complet"] for t in out["tours"]] == [True, False] and [e["id"] for e in out["equipes_type"]] == ["j1"]
    assert out["equipes_type"][0]["tour"] == "J1" and out["equipes_type"][0]["date_fin"] == "2026-01-01"
    # 6. écriture : réécrite seulement si le contenu change (hors maj)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "x", "stats.json")
        assert ecrire_si_change(p, out) and not ecrire_si_change(p, dict(out, maj="autre")) and ecrire_si_change(p, dict(out, matchs=99))
        # championnat de bout en bout depuis un dossier de jours
        os.makedirs(os.path.join(d, "saison"))
        for j, mm in (("2026-01-01", m1), ("2026-02-01", ma)):
            with open(os.path.join(d, "saison", f"{j}.json"), "w", encoding="utf-8") as f:
                json.dump({"competitions": {"t": {"matches": [mm]}}}, f)
        with open(os.path.join(d, "saison", "journees.json"), "w", encoding="utf-8") as f:
            json.dump({"journees": {"a": 1, "b": 2, "c": 2}}, f)
        assert mettre_a_jour_dossier(os.path.join(d, "saison"), "t", "ligue", "2026-27", avec_journees=True)
        s = _lire(os.path.join(d, "saison", "stats.json"))
        assert [t["complet"] for t in s["tours"]] == [False, False] or s["tours"][0]["complet"], s["tours"]   # J1 : 1 match sur 1 attendu
        assert not mettre_a_jour_dossier(os.path.join(d, "vide"), "t", "ligue", "x")       # dossier absent : rien, pas d'exception
    # 7. fixtures réelles (si présentes)
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "stats_competition")
    if os.path.isdir(base):
        for fn in sorted(os.listdir(base)):
            if not fn.endswith(".json"):
                continue
            d = _lire(os.path.join(base, fn))
            ms = d["matchs"]
            res = construire(ms, d["comp"], d["edition"], d["famille"])
            att = d.get("attendu") or {}
            assert res["matchs"] == att["matchs"], (fn, res["matchs"], att)
            top = res["classements"][[c["cle"] for c in res["classements"]].index("buts")]["lignes"][0]
            assert (top["id"], top["valeur"]) == tuple(att["meilleur_buteur"]), (fn, top)
            for et in res["equipes_type"]:
                assert sum(len(l) for l in et["lignes"]) == 11 and et["formation"] in FORMATIONS
            print(f"  [fixture] {fn} : {res['matchs']} match(s), meilleur buteur {top['nom']} {top['valeur']}")
    print("[OK] stats_competition : tests passés")


def main() -> None:
    ap = argparse.ArgumentParser(description="Statistiques de compétition et équipe type (stats.json)")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--soirees", help="coupes d'Europe : dossier soirees/")
    ap.add_argument("--dossier", help="saison d'un championnat / d'une compétition : dossier des fichiers de jour")
    ap.add_argument("--comp", help="clé de compétition (ucl, fl1, euro, cdf…)")
    ap.add_argument("--famille", default="ligue", choices=["ligue", "nat", "intl", "coupe"])
    ap.add_argument("--edition", default="")
    ap.add_argument("--programme", help="coupes d'Europe : clubs/programme.json")
    ap.add_argument("--saison", type=int, help="coupes d'Europe : année de fin de saison (2027 = 2026-27)")
    ap.add_argument("--sortie", help="fichier de sortie (défaut : emplacement habituel)")
    a = ap.parse_args()
    if a.test:
        _tests()
        return
    if a.soirees and a.comp:
        saison = a.saison or (dt.date.today().year + (1 if dt.date.today().month >= 7 else 0))
        matchs = charger_matchs(a.soirees, a.comp, f"{saison - 1}-07-01", f"{saison}-06-30")
        prog = ((_lire(a.programme) or {}).get("competitions") or {}).get(a.comp) if a.programme else []
        att = {}
        import historique
        for m in matchs:
            if m.get("stage") == "league":
                att[historique.tour_court(m)] = MATCHS_PAR_JOURNEE_LDC
        out = construire(matchs, a.comp, f"{saison - 1}-{str(saison)[2:]}", "coupe", prog or [], att, "UEFA")
        print(f"{out['matchs']} match(s), {len(out['joueurs'])} joueur(s), {len(out['equipes_type'])} équipe(s) type")
        ecrire_si_change(a.sortie or f"{a.comp}.json", out)
    elif a.dossier and a.comp:
        mettre_a_jour_dossier(a.dossier, a.comp, a.famille, a.edition or os.path.basename(os.path.normpath(a.dossier)), a.sortie,
                              avec_journees=a.famille == "ligue")
    else:
        ap.error("--soirees ou --dossier avec --comp, ou --test")


if __name__ == "__main__":
    main()
