#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Note d'intérêt des matchs (0 à 10) : l'intérêt que mérite un match terminé = ce qu'il a donné (60 %) + l'importance de l'affiche (40 %).
Demande du propriétaire du 30/12/2026, d'après son rapport de recherche. Méthode, mesures et limites : `docs/regles/interet.md`.

  spectacle  buts, xG, tirs cadrés, grosses occasions (rendements décroissants)
  scenario   variations minute par minute des probabilités de victoire (modèle de Poisson), suspense, retournements, ampleur INATTENDUE de la victoire
  niveau     valeur moyenne des titulaires à la date du match (NOTRE modèle, `championnats/valeurs/`), équilibre des deux équipes
  enjeu      ce que le résultat change au classement (titre, places européennes, qualification, maintien) et tour à élimination directe

Règle cardinale : calcul déterministe sur les fichiers publiés ; une donnée indispensable absente (déroulé des buts) = PAS de note.
Tirs absents : occasions et tirs cadrés estimés d'après les buts et penalties, pour le calcul seulement.
Équipe que le modèle de valeur n'évalue pas : niveau plancher de sa compétition (`PLANCHERS`).
xG absents : `volume_occasions` les remplace DANS LE CALCUL seulement (jamais publié ni affiché comme un xG).
Les cotes des bookmakers et les notes des joueurs ne sont pas utilisées.

Sortie `championnats/interet/<comp>.json` (donnees-football, coupes d'Europe comprises) :
  {"version", "matchs": {id: [note, spectacle, scenario, niveau, enjeu]}}           + `etat.json` (empreintes, valeurs figées des équipes)

    python interet.py --donnees DIR [--coupes DIR]        python interet.py --test
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import math
import os
import re
import statistics
import sys
from bisect import bisect_right
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from historique import stage_du_match

VERSION = 4
DOSSIER = os.path.join("championnats", "interet")
ICI = os.path.dirname(os.path.abspath(__file__))
JOUR = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
POIDS_MATCH = 0.60                       # le reste = affiche
MEDIANE, ETALEMENT = 4.4, 1.25           # étalonnage : le match médian des matchs publiés (30/12/2026) vaut 5
V_MIN, V_MAX = 0.3, 60.0                 # valeur moyenne d'un titulaire (M€) : bornes de l'échelle logarithmique du niveau
TITULAIRES_MIN = 4                       # titulaires évalués sans lesquels le niveau d'une équipe n'est pas mesuré
VOLUME = (-0.191, 0.047, 0.074, 0.186, 0.489)  # sans xG : constante, puis par tir cadré, tir, but, penalty marqué (mesuré, docs)
# Équipe jamais évaluée = niveau faible (décision du propriétaire, 30/12/2026) : plancher en M€ par titulaire selon l'importance de la compétition (choix éditorial,
# calé sur le bas des valeurs connues, docs). Un championnat de D1 reste au-dessus des amateurs (V_MIN = 0,3).
PLANCHERS = {v: c.split() for v, c in {
    3.0: "pl bl sa fl1 liga tdc",
    1.5: "copa",
    0.8: "eng2 bel ned por tur bra mex den ksa sui ucl cdm euro ldn can",
    0.6: "mls arg aut bl2 sb ll2 nor cze gre pol jpn col ecu uru uel lib acle",
    0.45: "fl2 uae qat egy kor cyp rsa mar alg tun sud ccc acl2 cafcl ci cdmc gold cit",
    0.35: "fl3 crc hon gua uecl cafcc cnl dfb cdr",
    0.3: "cdf nzl ofccl ofcn ofcpl"}.items()}
PLANCHERS = {c: v for v, l in PLANCHERS.items() for c in l}
PLANCHER_DEFAUT = 0.35
VOLUME_BUTS = (1.884, 0.312, 0.484)      # sans tirs : xG estimés = constante, puis par but et par penalty marqué (mesuré, docs)
CADRES_BUTS = (6.055, 1.013)             # sans tirs : tirs cadrés estimés = constante, puis par but
BIAIS_SANS_TIRS = 0.1                    # la note estimée d'après les buts sortait en moyenne 0,12 point trop haut
BUTS_MOYENS, AVANTAGE, PENTE = 2.9, 0.30, 3.2   # buts par match ; écart attendu à domicile ; écart de buts attendu par unité de niveau (mesuré, docs)


def _lire(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def sat(x: float, r: float) -> float:
    return 1 - math.exp(-x / r)


def sig(x: float, m: float, k: float) -> float:
    return 1 / (1 + math.exp(-k * (x - m)))


# ------------------------------------------------------------------------------
# Ce que le match a donné
# ------------------------------------------------------------------------------
def _poisson(l: float) -> List[float]:
    p = [math.exp(-l)]
    for i in range(1, 11):
        p.append(p[-1] * l / i)
    return p


@lru_cache(200_000)
def probas(d: int, lh: float, la: float, sec: bool) -> Tuple[float, float, float]:
    """(domicile, nul, extérieur) avec `d` buts d'avance et lh / la buts encore attendus ; `sec` : élimination directe, égalité = une chance sur deux."""
    ph, pa = _poisson(lh), _poisson(la)
    h = n = 0.0
    for i, x in enumerate(ph):
        for j, y in enumerate(pa):
            if d + i > j:
                h += x * y
            elif d + i == j:
                n += x * y
    return (h + n / 2, 0.0, 1 - h - n / 2) if sec else (h, n, 1 - h - n)


def minute(g: Dict[str, Any]) -> Optional[int]:
    """Minute sur une horloge où la 1re période dure 47 minutes et la 2e 49 (temps additionnel compris) ; au-delà de 96 : prolongation."""
    n = [int(x) for x in re.findall(r"\d+", str(g.get("minute") or ""))]
    if not n:
        return None
    b, add = n[0], n[1] if len(n) > 1 else 0
    if "EXTRA" in str(g.get("phase") or "") or b > 90:
        return 96 + min(max(b - 90, 1), 30)
    if b <= 45:
        return min(b + add, 47)
    return min(b + 2 + add, 96)


def buts_forfaits(lvl_h: float, lvl_a: float, neutre: bool) -> Tuple[float, float]:
    """Buts attendus avant le match d'après l'écart de niveau."""
    e = PENTE * (lvl_h - lvl_a) + (0 if neutre else AVANTAGE)
    s = max(BUTS_MOYENS, abs(e) + 0.6)
    return round((s + e) / 2, 2), round((s - e) / 2, 2)


def ampleur(ecart: int, lh: float, la: float) -> float:
    """0 à 1 : une large victoire compte d'autant plus qu'elle était improbable (5-0 entre égaux : fort ; 5-0 contre bien plus faible : peu)."""
    if not ecart:
        return 0.0
    pour, contre = (_poisson(lh), _poisson(la)) if ecart > 0 else (_poisson(la), _poisson(lh))
    p = sum(x * y for i, x in enumerate(pour) for j, y in enumerate(contre) if i - j >= abs(ecart))
    return min(1.0, -math.log10(max(p, 1e-9)) / 2.5)


def scenario(buts: List[Dict[str, Any]], lh: float, la: float, xg: float, rouges: int = 0, sec: bool = False, avance: int = 0, tab: bool = False) -> Optional[float]:
    """0 à 1. `avance` : avance du domicile à l'aller ; `sec` : le match (ou la double confrontation) désigne un qualifié."""
    par: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for g in buts:
        t = minute(g)
        if t is None:
            return None
        par[t].append(g)
    fin = 126 if tab and sec or any(t > 96 for t in par) else 96
    d, p = avance, probas(avance, lh, la, sec)
    gei = surprise = suspense = faits = 0.0
    meneur = (d > 0) - (d < 0)
    for t in range(1, fin + 1):
        reste = max(96 - t, 0) / 96 if t <= 96 else (126 - t) / 96
        a, b = round(lh * reste, 3), round(la * reste, 3)
        v = sum(q * sum((x - y) ** 2 for x, y in zip(probas(d + dd, a, b, sec), p)) for dd, q in ((1, lh / 96), (-1, la / 96)))
        suspense += math.sqrt(v)
        for g in par.get(t, ()):
            avant = d
            d += 1 if g.get("team") == "home" else -1
            tard = t >= 82
            if avant and not d:
                faits += 0.3 + (0.3 if tard else 0)          # égalisation
            elif not avant:
                faits += 0.1 + (0.35 if tard else 0)         # prise d'avantage
            s = (d > 0) - (d < 0)
            if s and meneur and s != meneur:
                faits += 0.4                                 # renversement
            meneur = s or meneur
        n = probas(d, a, b, sec)
        gei += sum(abs(x - y) for x, y in zip(n, p)) / 2
        surprise += math.sqrt(sum((x - y) ** 2 for x, y in zip(n, p)))
        p = n
    amorti = math.sqrt(fin / 96)                             # prolongation : durée amortie
    faits += 0.15 * rouges + 0.1 * sum(1 for g in buts if g.get("kind") in ("pen", "csc")) + (0.5 if tab else 0)
    # le suspense d'un match sans occasion ne vaut presque rien : il est pondéré par les xG
    s = 0.30 * sat(gei / amorti, 1.8) + 0.25 * sat(surprise / amorti, 1.8) + 0.25 * sig(suspense / amorti, 5, 0.75) * sat(xg, 1.5) + 0.20 * min(1, faits)
    diff = sum(1 if g.get("team") == "home" else -1 for g in buts)
    return 1 - (1 - s) * (1 - 0.6 * ampleur(diff, lh, la))


def spectacle(buts: int, xg: float, cadres: float, occasions: Optional[float]) -> float:
    """0 à 1, poids du rapport ; le temps de jeu effectif (15 %) n'existe pas dans les données : poids répartis sur le reste."""
    c = sat(cadres, 9)
    return (0.28 * sat(buts, 3) + 0.34 * sat(xg, 2.8) + 0.23 * (c if occasions is None else (c + sat(occasions, 4.5)) / 2)) / 0.85


# ------------------------------------------------------------------------------
# L'affiche
# ------------------------------------------------------------------------------
def echelle(v: float) -> float:
    return min(1.0, max(0.0, math.log(max(v, 1e-6) / V_MIN) / math.log(V_MAX / V_MIN)))


def niveau(h: float, a: float) -> float:
    """0 à 1 : niveau moyen, et équilibre des deux équipes dans la proportion du rapport (50 / 20)."""
    return (h + a) / 2 * (0.714 + 0.286 * math.exp(-2 * abs(h - a)))


def _phi(x: float) -> float:
    return (1 + math.erf(x / math.sqrt(2))) / 2


def importance(points: Dict[str, int], restants: Dict[str, int], eq: str, coupes: List[int]) -> float:
    """P(objectif | victoire) - P(objectif | défaite), la plus forte des objectifs (`coupes` : rangs à atteindre), approximation normale."""
    if eq not in points:
        return 0.0
    autres = sorted((p for k, p in points.items() if k != eq), reverse=True)
    n = max(restants.get(eq, 1), 1)
    sigma = 1.3 * math.sqrt(2 * (n - 1) + 1)
    out = 0.0
    for k in coupes:
        if 0 < k <= len(autres):
            g = points[eq] - autres[k - 1] - 1.4                # match du rival compris (espérance de points)
            out = max(out, _phi((g + 3) / sigma) - _phi(g / sigma))
    return out


TOURS = ((r"3e place", 0.1), (r"demi", 0.5), (r"quart", 0.25), (r"huiti|\b8es", 0.125), (r"seizi|16es", 0.0625), (r"finale des barrages|^finales? des", 0.1), (r"^finale", 1.0))


def poids_tour(nom: str) -> float:
    """Part du titre en jeu dans un tour à élimination directe : finale 1, demi-finale 1/2, quart 1/4… (équipes de force égale)."""
    n = nom.lower().split(" · ")[-1]
    if "barrage" in n and "final" in n:
        return 0.1
    return next((v for r, v in TOURS if re.search(r, n)), 0.03)


# Poids de la compétition. Sélections : coefficients d'importance officiels du classement FIFA (5 à 60), rapportés à 60. Clubs : échelle ÉDITORIALE du projet.
FIFA = {"cdm": (50, 60), "euro": (35, 40), "can": (35, 40), "copa": (35, 40), "gold": (35, 40), "acup": (35, 40), "ofcn": (35, 40), "ldn": (15, 25), "cnl": (15, 25)}
CLUBS = {"ucl": 1.0, "cdmc": 0.8, "lib": 0.8, "uel": 0.7, "acle": 0.7, "cafcl": 0.7, "ccc": 0.7, "uecl": 0.55, "sud": 0.55, "ci": 0.5, "acl2": 0.45, "cafcc": 0.45, "ofccl": 0.45, "tdc": 0.3}
COUPE_NATIONALE, CHAMPIONNAT = 0.55, 0.9


def poids_competition(comp: str, stage: str, tour: str) -> float:
    if comp in FIFA:
        t = tour.lower()
        if stage == "qualifying" or "qualif" in t or "barrage" in t:
            return 25 / 60
        phase, final = FIFA[comp]
        return (final if stage == "knockout" and (phase == 15 or re.search(r"quart|demi|finale$", t) and "huiti" not in t and "seizi" not in t) else phase) / 60
    return CLUBS.get(comp, COUPE_NATIONALE if stage == "knockout" else CHAMPIONNAT)


def coupures(rows: List[Dict[str, Any]], championnat: bool) -> List[int]:
    """Rangs qui séparent deux zones du classement publié (Europe, montée, barrage, relégation…) + le titre d'un championnat."""
    rows = sorted((r for r in rows if isinstance(r.get("rank"), int)), key=lambda r: r["rank"])
    z = [r.get("zone") for r in rows]
    if [r["rank"] for r in rows] != list(range(1, len(rows) + 1)):
        z = []
    c = {i for i in range(1, len(z)) if z[i] != z[i - 1]}
    return sorted(c | ({1} if championnat else set()))


# ------------------------------------------------------------------------------
# Lecture
# ------------------------------------------------------------------------------
class Valeurs:
    """Valeur (M€) d'un joueur à une date, d'après `championnats/valeurs/`."""

    def __init__(self, donnees: str) -> None:
        base = os.path.join(donnees, "championnats", "valeurs")
        self.dates = (_lire(os.path.join(base, "etat.json")) or {}).get("dates") or []
        self.v: Dict[str, Any] = {}
        for f in glob.glob(os.path.join(base, "[0-9]*.json")):
            self.v.update(_lire(f) or {})

    def joueur(self, pid: str, jour: str) -> Optional[float]:
        x = self.v.get(pid)
        if isinstance(x, str):
            x = self.v.get(x)
        s = (x or {}).get("v") if isinstance(x, dict) else None
        if not s:
            return None
        i = bisect_right(self.dates, jour) - 1 - (len(self.dates) - len(s))
        return s[i] / 1000 if 0 <= i < len(s) and isinstance(s[i], (int, float)) else None

    def equipe(self, compo: Any, jour: str) -> Optional[float]:
        v = [x for x in (self.joueur(str(p.get("id")), jour) for p in (compo if isinstance(compo, list) else [])[:11]) if x is not None]
        return round(sum(v) / len(v), 3) if len(v) >= TITULAIRES_MIN else None


V: Optional[Valeurs] = None


def _init(donnees: str) -> None:
    global V
    V = Valeurs(donnees)


def _reduire(m: Dict[str, Any], jour: str, comp: str, edition: str, bloc: Dict[str, Any]) -> Dict[str, Any]:
    """Le strict nécessaire d'un match terminé."""
    H, A = m.get("home_team") or {}, m.get("away_team") or {}
    st = {s.get("key"): (s.get("home"), s.get("away")) for s in ((m.get("stats") or {}).get("all") or [])}
    lu = m.get("lineups") or {}
    return {"id": str(m.get("match_id") or m.get("espn_id") or ""), "jour": (m.get("date") or jour)[:10], "comp": comp, "ed": edition,
            "h": str(H.get("id")), "a": str(A.get("id")), "sh": H.get("score"), "sa": A.get("score"), "nh": bool(H.get("niveau")), "na": bool(A.get("niveau")),
            "vh": V.equipe(lu.get("home"), jour) if V else None, "va": V.equipe(lu.get("away"), jour) if V else None,
            "buts": [{k: g.get(k) for k in ("minute", "team", "kind", "phase")} for g in m.get("goals") or []],
            "rouges": sum(1 for e in m.get("events") or [] if e.get("type") == "red_card"),
            "st": {k: st[k] for k in ("xg", "attempts", "attempts_on_target", "big_chances") if k in st},
            "stage": stage_du_match(m, bloc), "tour": str((m.get("round") or {}).get("name") or ""), "leg": m.get("leg") or "",
            "groupe": str(m.get("groupe") or ""), "tab": bool(m.get("penalties") or m.get("tab") or m.get("tab_vainqueur"))}


def _fichier(arg: Tuple[str, str, str]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """(matchs terminés, {(comp, édition): zones publiées}) d'un fichier de jour."""
    chemin, comp, edition = arg
    d, jour = _lire(chemin) or {}, os.path.basename(chemin)[:10]
    out, zones = [], {}
    for c, bloc in (d.get("competitions") or {}).items():
        ed = edition or (f"{int(jour[:4]) - (jour[5:7] < '07')}")
        for m in bloc.get("matches") or []:
            if m.get("finished"):
                out.append(_reduire(m, jour, c, ed, bloc))
        s = bloc.get("standings") or []
        if bloc.get("standings_source") != "calcule" and isinstance(s, list) and any(isinstance(r, dict) and r.get("zone") for r in s):
            zones[f"{c}|{ed}"] = (jour, coupures(s, bloc.get("type") == "championnat"))
    return out, zones


def sources(donnees: str, coupes: str) -> List[Tuple[str, str, str]]:
    out = [(f, "", "") for f in glob.glob(os.path.join(coupes, "soirees", "*.json")) if JOUR.match(os.path.basename(f))]
    for fam in ("championnats", "internationales", "coupes"):
        for f in glob.glob(os.path.join(donnees, fam, "*", "*", "*.json")):
            if JOUR.match(os.path.basename(f)):
                p = f.split(os.sep)
                out.append((f, p[-3], p[-2]))
    return sorted(out)


# ------------------------------------------------------------------------------
# Notes
# ------------------------------------------------------------------------------
def _total(m: Dict[str, Any], cle: str) -> Optional[float]:
    """Total des deux équipes ; None si la statistique manque d'un côté."""
    x = m["st"].get(cle)
    return sum(x) if x and None not in x else None


def volume_occasions(m: Dict[str, Any]) -> float:
    """xG du match ; à défaut, volume d'occasions d'après tirs, tirs cadrés, buts et penalties marqués ; sans tirs, d'après les buts seuls (régressions sur les matchs qui ont des xG, docs).
    Intermédiaire de calcul : ce n'est PAS un xG, il n'est ni publié ni affiché."""
    x, t, c = _total(m, "xg"), _total(m, "attempts"), _total(m, "attempts_on_target")
    if x:
        return x
    buts, pens = m["sh"] + m["sa"], sum(1 for g in m["buts"] if g.get("kind") == "pen")
    if not t or c is None:
        a, b, p = VOLUME_BUTS
        return a + b * buts + p * pens
    a, *k = VOLUME
    return max(0.1, a + sum(p * q for p, q in zip(k, (c, t, buts, pens))))


def tirs_connus(m: Dict[str, Any]) -> bool:
    """Des xG, ou des tirs et tirs cadrés : sinon tout est estimé d'après les buts."""
    return _total(m, "attempts_on_target") is not None and bool(_total(m, "xg") or _total(m, "attempts"))


def _ok(m: Dict[str, Any]) -> bool:
    """Déroulé des buts complet (il doit redonner le score)."""
    gh = sum(1 for g in m["buts"] if g["team"] == "home")
    return isinstance(m["sh"], int) and gh == m["sh"] and len(m["buts"]) - gh == m["sa"]


def noter(m: Dict[str, Any], vh: float, va: float, enjeu: float, avance: int = 0, sec: bool = False, neutre: bool = False) -> Optional[List[float]]:
    h, a = echelle(vh), echelle(va)
    lh, la = buts_forfaits(h, a, neutre)
    xg = volume_occasions(m)
    cadres = _total(m, "attempts_on_target")
    if cadres is None:
        cadres = CADRES_BUTS[0] + CADRES_BUTS[1] * (m["sh"] + m["sa"])
    sp = spectacle(m["sh"] + m["sa"], xg, cadres, _total(m, "big_chances"))
    sc = scenario(m["buts"], lh, la, xg, m["rouges"], sec, avance, m["tab"])
    if sc is None:
        return None
    match = math.sqrt((sp * sp + sc * sc) / 2)                      # moyenne quadratique : un seul des deux moteurs suffit à faire un bon match
    n = niveau(h, a)
    affiche = 0.6 * n + 0.4 * math.sqrt(n) * enjeu                  # l'enjeu vaut selon le niveau des équipes qui se le disputent
    brut = 10 * (POIDS_MATCH * match + (1 - POIDS_MATCH) * affiche)
    note = min(10.0, max(0.0, 5 + (brut - MEDIANE) * ETALEMENT - (0 if tirs_connus(m) else BIAIS_SANS_TIRS)))
    return [round(note, 1)] + [round(10 * x, 1) for x in (sp, sc, n, enjeu)]


def noter_edition(ms: List[Dict[str, Any]], zones: Optional[List[int]], a_venir: Dict[str, int], valeur) -> Dict[str, List[float]]:
    """Notes d'une édition ; `valeur(m, côté)` -> M€ ou None ; `a_venir` : matchs programmés par équipe."""
    ms = sorted(ms, key=lambda m: (m["jour"], m["id"]))
    ligue = [m for m in ms if m["stage"] == "league" and isinstance(m["sh"], int) and isinstance(m["sa"], int)]
    total: Dict[str, int] = defaultdict(int, a_venir)
    groupe: Dict[str, str] = {}
    for m in ligue:
        for e in (m["h"], m["a"]):
            total[e] += 1
            groupe[e] = m["groupe"]
    points: Dict[str, int] = {e: 0 for e in groupe}
    joues: Dict[str, int] = defaultdict(int)
    out: Dict[str, List[float]] = {}
    i = 0
    for m in ms:
        while i < len(ligue) and ligue[i]["jour"] < m["jour"]:      # classement au matin du match
            x = ligue[i]
            points[x["h"]] += 3 if x["sh"] > x["sa"] else x["sh"] == x["sa"]
            points[x["a"]] += 3 if x["sa"] > x["sh"] else x["sh"] == x["sa"]
            joues[x["h"]] += 1
            joues[x["a"]] += 1
            i += 1
        if not _ok(m):
            continue
        vh, va = valeur(m, "h"), valeur(m, "a")
        if vh is None or va is None:
            continue
        avance, sec = 0, False
        if m["stage"] == "league":
            g = m["groupe"]
            table = {e: p for e, p in points.items() if groupe[e] == g}
            reste = {e: total[e] - joues[e] for e in table}
            coupes = [2] if g and not zones else zones or [1]
            enjeu = 0.722 * max(importance(table, reste, e, coupes) for e in (m["h"], m["a"]))     # rapport : 0,65 importance + 0,25 élimination directe
        else:
            sec = m["leg"] != "FIRST_LEG"
            part = poids_tour(m["tour"]) if m["stage"] == "knockout" else 0.03
            enjeu = 0.722 * part + 0.278
            if sec and m["leg"] != "FINAL":
                aller = [x for x in ms if x["h"] == m["a"] and x["a"] == m["h"] and x["tour"] == m["tour"] and x["jour"] < m["jour"] and x["stage"] == m["stage"]]
                if len(aller) == 1 and isinstance(aller[0]["sh"], int) and isinstance(aller[0]["sa"], int):
                    avance = aller[0]["sa"] - aller[0]["sh"]
        enjeu *= poids_competition(m["comp"], m["stage"], m["tour"])
        n = noter(m, vh, va, enjeu, avance, sec, neutre=m["leg"] == "FINAL" or m["tour"].lower() == "finale")
        if n:
            out[m["id"]] = n
    return out


def construire(donnees: str, coupes: str) -> Dict[str, Dict[str, List[float]]]:
    fichiers = sources(donnees, coupes)
    ms: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    zones: Dict[str, Tuple[str, List[int]]] = {}
    with ProcessPoolExecutor(initializer=_init, initargs=(donnees,)) as pool:
        for l, z in pool.map(_fichier, fichiers, chunksize=16):
            for m in l:
                if m["id"]:
                    ms[f"{m['comp']}|{m['ed']}"].append(m)
            for k, x in z.items():
                zones[k] = max(zones.get(k, x), x)
    # valeurs figées au premier calcul : une note publiée ne bouge pas quand le modèle de valeur est réappris
    etat = _lire(os.path.join(donnees, DOSSIER, "etat.json")) or {}
    fige: Dict[str, List[Optional[float]]] = etat.get("valeurs") or {}
    parequipe: Dict[str, List[float]] = defaultdict(list)
    for l in ms.values():
        for m in l:
            f = fige.get(m["id"]) or [None, None]
            m["vh"], m["va"] = f[0] or m["vh"], f[1] or m["va"]
            for c in "ha":
                if m["v" + c] is not None:
                    parequipe[m[c]].append(m["v" + c])
    mediane = {e: round(statistics.median(v), 3) for e, v in parequipe.items()}

    def connue(m: Dict[str, Any], c: str) -> Optional[float]:
        v = m["v" + c] or mediane.get(m[c])                         # compo trop peu évaluée : médiane des autres matchs de la même équipe
        return v if v is not None else V_MIN if m["n" + c] else None      # équipe de coupe d'une division amateur (champ `niveau`) : bas de l'échelle

    def valeur(m: Dict[str, Any], c: str) -> float:
        v = connue(m, c)
        return v if v is not None else PLANCHERS.get(m["comp"], PLANCHER_DEFAUT)

    res: Dict[str, Dict[str, List[float]]] = defaultdict(dict)
    nouveau: Dict[str, List[Optional[float]]] = {}
    for k, l in ms.items():
        comp, ed = k.split("|")
        vus: Dict[str, Dict[str, Any]] = {m["id"]: m for m in l}
        avenir: Dict[str, int] = defaultdict(int)
        dossier = next((p for fam in ("championnats", "internationales") for p in [os.path.join(donnees, fam, comp, ed)] if os.path.isdir(p)), "")
        prog = ((_lire(os.path.join(dossier, "programme.json")) or {}).get("matchs") or []) if dossier else \
            (((_lire(os.path.join(coupes, "clubs", "programme.json")) or {}).get("competitions") or {}).get(comp) or [])
        derniere = max(m["jour"] for m in l)
        for x in prog:
            if x.get("stage", "league") == "league" and str(x.get("date") or "") >= derniere and str(x.get("id")) not in vus:
                for t in ("home_team", "away_team"):
                    avenir[str((x.get(t) or {}).get("id"))] += 1
        notes = noter_edition(list(vus.values()), (zones.get(k) or ("", None))[1], avenir, valeur)
        res[comp].update(notes)
        for i in notes:
            nouveau[i] = [connue(vus[i], "h"), connue(vus[i], "a")]   # un plancher n'est jamais figé : la vraie valeur le remplacera
    res["_valeurs"] = nouveau                                       # type: ignore[assignment]
    return res


def ecrire(donnees: str, coupes: str = ICI) -> bool:
    """Écrit les fichiers changés ; rien sans les soirées (`coupes`) ou sans les valeurs des joueurs (copie partielle : le prochain passage complet s'en charge). Jamais d'exception : un échec ne bloque pas une collecte (fichiers précédents gardés)."""
    try:
        if not os.path.isdir(os.path.join(coupes, "soirees")) or not os.path.isfile(os.path.join(donnees, "championnats", "valeurs", "etat.json")):
            return False
        base = os.path.join(donnees, DOSSIER)
        h = hashlib.sha1(f"{VERSION}".encode())
        for f, _, _ in sources(donnees, coupes):
            with open(f, "rb") as g:
                h.update(hashlib.sha1(g.read()).digest())
        empreinte = h.hexdigest()
        etat = _lire(os.path.join(base, "etat.json")) or {}
        if etat.get("empreinte") == empreinte:
            return False
        res = construire(donnees, coupes)
        valeurs = res.pop("_valeurs")
        os.makedirs(base, exist_ok=True)
        n = 0
        for comp, notes in list(res.items()) + [("etat", None)]:
            chemin = os.path.join(base, f"{comp}.json")
            doc = {"version": VERSION, "matchs": dict(sorted(notes.items()))} if notes is not None else {"empreinte": empreinte, "valeurs": dict(sorted(valeurs.items()))}
            if _lire(chemin) == doc:
                continue
            with open(chemin + ".tmp", "w", encoding="utf-8") as f:
                json.dump(doc, f, separators=(",", ":"))
            os.replace(chemin + ".tmp", chemin)
            n += 1
        print(f"[INTERET] {sum(len(x) for x in res.values())} match(s) noté(s), {n} fichier(s) écrit(s)")
        return True
    except Exception as e:                                          # jamais bloquant
        print(f"[WARN] [INTERET] notes d'intérêt non mises à jour : {e!r}")
        return False


def _tests() -> None:
    import tempfile
    but = lambda mn, t, ph="": {"minute": mn, "team": t, "kind": "", "phase": ph}
    sc = lambda buts, lh=1.5, la=1.3, xg=2.5, **k: scenario(buts, lh, la, xg, **k)
    # horloge : temps additionnel et prolongation
    assert [minute({"minute": x}) for x in ("45'", "45'+4", "46'", "90'", "90'+5", "104'")] == [45, 47, 48, 92, 96, 110] and minute({"minute": ""}) is None
    for d, sec in ((0, False), (2, True), (-1, False)):
        assert abs(sum(probas(d, 1.4, 1.1, sec)) - 1) < 1e-9
    # scénario : renversement tardif > victoire tranquille > 0-0 sans occasion ; le suspense d'un 0-0 dépend de ses occasions
    renverse = [but("20'", "away"), but("80'", "home"), but("90'+3", "home")]
    assert sc(renverse) > 0.7 > sc([but("10'", "home"), but("60'", "home")]) and sc([], xg=0.4) < sc([], xg=3.5)
    # large victoire : plus forte entre équipes égales que pour le grand favori, et plus encore pour le plus faible
    cinq = [but(f"{t}'", "home") for t in (10, 25, 40, 60, 75)]
    assert ampleur(5, 0.4, 3.5) >= ampleur(5, 1.4, 1.4) > ampleur(5, 4.0, 0.4) and sc(cinq, 1.4, 1.4) > sc(cinq, 4.0, 0.4) + 0.15 and ampleur(0, 1, 1) == 0
    # double confrontation : égaliser sur les deux matchs à la dernière minute compte, le même but sans enjeu presque pas
    assert sc([but("90'", "home")], sec=True, avance=-1) > sc([but("90'", "home")], sec=True, avance=-4) + 0.2
    assert spectacle(0, 0.5, 2, 0) < spectacle(0, 4, 14, 8) < spectacle(5, 5, 14, 8) <= 1
    # affiche
    assert echelle(V_MIN) == 0 and echelle(80) == 1 and niveau(0.9, 0.9) > niveau(0.9, 0.3) > niveau(0.2, 0.2)
    assert [poids_tour(x) for x in ("Finale", "Demi-finales", "Quarts de finale", "Ligue A · Quarts de finale", "Huitièmes de finale", "8es de finale", "Match pour la 3e place", "32es de finale", "Finales des barrages")] \
        == [1.0, 0.5, 0.25, 0.25, 0.125, 0.125, 0.1, 0.03, 0.1]
    assert [round(60 * poids_competition(*x)) for x in (("cdm", "knockout", "Finale"), ("cdm", "knockout", "Huitièmes de finale"), ("cdm", "league", "Phase de groupes"), ("cdm", "league", "Tour de qualification"),
            ("euro", "knockout", "Demi-finales"), ("can", "league", "Phase de poules"), ("ldn", "league", "Phase de ligue"), ("ldn", "knockout", "Finale"))] == [60, 50, 50, 25, 40, 35, 15, 25]
    pts = {"A": 80, "B": 79, "C": 40, "D": 39}
    fin, debut = {e: 1 for e in pts}, {e: 30 for e in pts}
    assert importance(pts, fin, "A", [1]) > 0.5 > 0.25 > importance(pts, debut, "A", [1]) and importance(pts, fin, "C", [1]) < 0.01 and importance(pts, fin, "Z", [1]) == 0
    z = [{"rank": i + 1, "zone": x} for i, x in enumerate(["ucl", "ucl", "uel", None, None, "relegation"])]
    assert coupures(z, True) == [1, 2, 3, 5] and coupures(z, False) == [2, 3, 5] and coupures([], False) == []

    def match(mid, h, a, sh, sa, **k):
        g = [but(f"{10 + 9 * i}'", "home") for i in range(sh)] + [but(f"{12 + 9 * i}'", "away") for i in range(sa)]
        st = [{"key": "xg", "home": 1.6, "away": 1.1}, {"key": "attempts_on_target", "home": 5, "away": 4}]
        return {"match_id": mid, "date": "2026-11-01", "finished": True, "stage": "league", "home_team": {"id": h, "score": sh}, "away_team": {"id": a, "score": sa}, "goals": g, "stats": {"all": st},
                "lineups": {"home": [{"id": f"{h}{i}"} for i in range(11)], "away": [{"id": f"{a}{i}"} for i in range(11)]}, **k}
    with tempfile.TemporaryDirectory() as d:
        def poser(rel, x):
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            with open(os.path.join(d, rel), "w", encoding="utf-8") as f:
                json.dump(x, f)
        def lire(rel):
            return _lire(os.path.join(d, rel))
        poser("code/soirees/2026-11-03.json", {"competitions": {"ucl": {"matches": [match("9", "P", "Q", 2, 1)]}}})
        assert ecrire(d, os.path.join(d, "code")) is False                                     # sans valeurs : rien
        vals = lambda x: {f"{e}{i}": {"v": [x * k, x * k]} for e, k in (("P", 40000), ("Q", 30000), ("R", 900)) for i in range(11)}
        poser("championnats/valeurs/etat.json", {"dates": ["2026-10-01", "2026-12-01"]})
        poser("championnats/valeurs/0.json", vals(1))
        sans_xg = match("3", "P", "Q", 1, 0)
        sans_xg["stats"]["all"][0].update(home=0, away=0)
        sans_tirs = json.loads(json.dumps(dict(sans_xg, match_id="7")))
        sans_xg["stats"]["all"].append({"key": "attempts", "home": 14, "away": 9})
        sans_tirs["stats"] = {"all": []}
        incomplet = match("4", "P", "Q", 2, 0)
        incomplet["goals"].pop()
        poser("championnats/fl1/2026-27/2026-11-01.json", {"competitions": {"fl1": {"type": "championnat", "matches": [match("1", "P", "Q", 2, 1), match("2", "P", "R", 2, 1), sans_xg, sans_tirs, incomplet, match("5", "P", "X", 2, 1)]}}})
        assert ecrire(d, os.path.join(d, "sans")) is False                                     # sans les soirées : rien
        assert ecrire(d, os.path.join(d, "code")) is True and ecrire(d, os.path.join(d, "code")) is False
        n = lire("championnats/interet/fl1.json")["matchs"]
        assert set(n) == {"1", "2", "3", "5", "7"} and n["5"][3] < n["1"][3] and n["1"][0] > n["2"][0] and all(0 <= x <= 10 for v in n.values() for x in v)   # sans xG mais avec les tirs : noté ; équipe inconnue : plancher ; sans aucune statistique : noté d'après les buts ; buts incomplets : pas de note
        assert set(lire("championnats/interet/ucl.json")["matchs"]) == {"9"}
        # modèle de valeur réappris : les notes déjà publiées ne bougent pas
        poser("championnats/valeurs/0.json", vals(0.1))
        poser("championnats/fl1/2026-27/2026-11-08.json", {"competitions": {"fl1": {"type": "championnat", "matches": [dict(match("6", "Q", "P", 0, 0), date="2026-11-08")]}}})
        assert ecrire(d, os.path.join(d, "code")) is True
        n2 = lire("championnats/interet/fl1.json")["matchs"]
        assert set(n2) == {"1", "2", "3", "5", "6", "7"} and all(n2[i][3] == n[i][3] for i in n)
    print("[OK] interet.py : essais réussis")


def main() -> int:
    p = argparse.ArgumentParser(description="Note d'intérêt des matchs")
    p.add_argument("--test", action="store_true")
    p.add_argument("--donnees", help="copie de travail de donnees-football")
    p.add_argument("--coupes", default=ICI, help="dossier qui contient soirees/ (défaut : ce dépôt)")
    a = p.parse_args()
    if a.test:
        _tests()
    elif a.donnees:
        ecrire(a.donnees, a.coupes)
    else:
        p.error("--test ou --donnees DIR")
    return 0


if __name__ == "__main__":
    sys.exit(main())
