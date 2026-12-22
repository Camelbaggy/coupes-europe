#!/usr/bin/env python3
"""Moteur de valeur des joueurs : description d'un joueur à une date, arbres du modèle, lissage (22/12/2026, demande du propriétaire ; méthode, mesures et limites : `docs/valeur_joueurs.md`).

Cible = indemnités de transfert RÉELLEMENT payées (jamais une valeur marchande Transfermarkt ou FotMob). Bibliothèque standard seulement.
Une seule fonction `variables(...)` décrit un joueur à une date, avec les seules informations connues AVANT cette date : elle sert à la fois à
l'apprentissage (veille du transfert) et à la courbe (fin de chaque mois), donc aucune fuite temporelle et aucun écart entre les deux.
"""
from __future__ import annotations

import bisect
import math
from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

AN = 365
ELO_BASE, ELO_K, ELO_DOM = 1500.0, 20.0, 60.0
ELO_MIN_MATCHS = 15            # matchs sur 12 mois sous lesquels le niveau Elo d'un club n'est pas utilisé
MIN_AN_MAX = 4500              # plafond de minutes sur 12 mois (équation du CIES)
A_PRIORI_MIN = 900.0           # lissage des buts / passes par 90 min vers la moyenne du poste (petits temps de jeu)
J2020 = 737425                 # 1er janvier 2020
COUPES_EUROPE = {"CL": 1.0, "EL": 0.5, "UCOL": 0.3}
GROUPES = "GDMA"
SOUS = {"Goalkeeper": "G", "Centre-Back": "D", "Left-Back": "D", "Right-Back": "D", "Defensive Midfield": "M", "Central Midfield": "M", "Attacking Midfield": "M",
        "Left Midfield": "M", "Right Midfield": "M", "Left Winger": "A", "Right Winger": "A", "Second Striker": "A", "Centre-Forward": "A"}
LATERAUX, AILES, DEF6, OFF10 = {"Left-Back", "Right-Back"}, {"Left Winger", "Right Winger"}, {"Defensive Midfield"}, {"Attacking Midfield"}
MOY90 = {"G": (0.0, 0.003), "D": (0.035, 0.045), "M": (0.09, 0.10), "A": (0.27, 0.13)}     # buts, passes par 90 min : point de départ du lissage


def saison(j: int) -> int:
    """Année de début de la saison (1er juillet)."""
    d = date.fromordinal(j)
    return d.year if d.month >= 7 else d.year - 1


def jour(iso: str) -> int:
    return date(int(iso[:4]), int(iso[5:7]), int(iso[8:10])).toordinal()


# ------------------------------------------------------------------------------
# Niveau sportif des clubs : Elo calculé sur tous les matchs
# ------------------------------------------------------------------------------
class Elo:
    """Elo de club (avantage du terrain, écart de buts), tous championnats et coupes d'Europe ensemble : les matchs continentaux relient les championnats."""

    def __init__(self) -> None:
        self.r: Dict[str, float] = {}
        self.h: Dict[str, Tuple[List[int], List[float]]] = {}

    def match(self, j: int, a: str, b: str, ba: int, bb: int, neutre: bool = False) -> Tuple[float, float]:
        ra, rb = self.r.get(a, ELO_BASE), self.r.get(b, ELO_BASE)
        att = 1 / (1 + 10 ** ((rb - ra - (0 if neutre else ELO_DOM)) / 400))
        res = 1.0 if ba > bb else 0.0 if ba < bb else 0.5
        d = ELO_K * (1 + math.log1p(max(abs(ba - bb) - 1, 0))) * (res - att)
        for c, v in ((a, ra + d), (b, rb - d)):
            self.r[c] = v
            js, vs = self.h.setdefault(c, ([], []))
            js.append(j)
            vs.append(v)
        return ra, rb

    def a(self, club: str, j: int) -> Optional[float]:
        """Niveau du club juste avant le jour `j` ; None si trop peu de matchs sur les 12 mois précédents."""
        h = self.h.get(club)
        if not h:
            return None
        i = bisect.bisect_left(h[0], j)
        return h[1][i - 1] if i - bisect.bisect_left(h[0], j - AN - 60) >= ELO_MIN_MATCHS else None


# ------------------------------------------------------------------------------
# Puissance financière : indemnités payées et reçues par chaque club avant la date
# ------------------------------------------------------------------------------
class Finances:
    """Pour chaque club : somme des indemnités payées / reçues sur 3 ans, en logarithme et corrigée du volume total recensé la même période
    (le recensement grossit avec les années : sans cette correction, tout club semblerait s'enrichir)."""
    FEN = 3 * AN

    def __init__(self, lignes: Sequence[Tuple[int, str, str, float]], ligue: Dict[str, str], elite: Optional[Set[Tuple[str, int]]] = None,
                 suivies: Optional[Set[str]] = None) -> None:
        """`elite` : (club, saison) réellement joués dans un championnat de `suivies` ; un club relégué n'y est plus rattaché."""
        self.ligue, self.elite, self.suivies = ligue, elite or set(), suivies or set()
        self.c: Dict[Tuple[str, str], Tuple[List[int], List[float]]] = {}
        self.p: Dict[Tuple[str, str], Tuple[List[int], List[float]]] = {}
        self.tot: Tuple[List[int], List[float]] = ([], [0.0])
        nb: Dict[str, int] = defaultdict(int)
        for c, l in ligue.items():
            nb[l] += 1
        self.nb = nb
        for j, de, vers, m in sorted(lignes):
            self.tot[0].append(j)
            self.tot[1].append(self.tot[1][-1] + m)
            for sens, club in (("v", de), ("a", vers)):
                js, cs = self.p.setdefault((sens, club), ([], [0.0]))
                js.append(j)
                cs.append(cs[-1] + math.log(m / 1e6))
                for cle in ((sens, club), (sens + "L", ligue.get(club, ""))):
                    if cle[1]:
                        js, cs = self.c.setdefault(cle, ([], [0.0]))
                        js.append(j)
                        cs.append(cs[-1] + m)

    def championnat(self, club: str, j: int) -> str:
        lg = self.ligue.get(club, "")
        return "" if lg in self.suivies and (club, saison(j)) not in self.elite else lg

    def _somme(self, s: Optional[Tuple[List[int], List[float]]], j: int) -> float:
        if not s:
            return 0.0
        return s[1][bisect.bisect_left(s[0], j)] - s[1][bisect.bisect_left(s[0], j - self.FEN)]

    def club(self, club: str, j: int) -> Tuple[float, float, float, float]:
        """(achats, ventes du club ; achats, ventes moyens d'un club de son championnat) : ln(1 + part du marché en cent-millièmes)."""
        t = max(self._somme(self.tot, j), 1.0) / 1e5
        lg = self.championnat(club, j)
        n = max(self.nb.get(lg, 1), 1)
        return (math.log1p(self._somme(self.c.get(("a", club)), j) / t), math.log1p(self._somme(self.c.get(("v", club)), j) / t),
                math.log1p(self._somme(self.c.get(("aL", lg)), j) / t / n) if lg else 0.0, math.log1p(self._somme(self.c.get(("vL", lg)), j) / t / n) if lg else 0.0)

    def prix(self, club: str, j: int) -> Tuple[float, float]:
        """Prix moyen (logarithme, en M€) des ventes puis des achats du club sur 4 ans, ramené vers 1 M€ quand les transferts connus sont rares."""
        out = []
        for sens in ("v", "a"):
            s = self.p.get((sens, club))
            if not s:
                out.append(0.0)
                continue
            i, k = bisect.bisect_left(s[0], j - 4 * AN), bisect.bisect_left(s[0], j)
            out.append((s[1][k] - s[1][i]) / (k - i + 3))
        return out[0], out[1]


# ------------------------------------------------------------------------------
# Joueur
# ------------------------------------------------------------------------------
class Joueur:
    __slots__ = ("nais", "sous", "g", "intl", "tr", "ap", "js", "cu", "nation", "sel", "pays")

    def __init__(self, nais: int, sous: str, g: str, intl: Optional[int] = None, nation: float = 1.0) -> None:
        self.nais, self.sous, self.g, self.intl, self.nation = nais, sous, g, intl, nation
        self.sel: List[int] = []                                     # entrées dans les sélections nationales, jeunes compris (jour approché)
        self.pays: Optional[float] = None                            # force du pays de citoyenneté (logarithme du nombre de joueurs de haut niveau)
        self.tr: List[Tuple[int, str, str, Optional[float]]] = []    # (jour, de, vers, indemnité ; None = inconnue)
        self.ap: List[Tuple[Any, ...]] = []                          # (jour, club, minutes, buts, passes, Elo du club, Elo de l'adversaire, poids européen)
        self.js: List[int] = []
        self.cu: List[Tuple[float, ...]] = []

    def finir(self) -> None:
        """Trie et cumule : une fenêtre = différence de deux cumuls."""
        self.tr.sort(key=lambda x: x[0])
        self.ap.sort(key=lambda x: x[0])
        self.js = [x[0] for x in self.ap]
        c = [0.0] * 6
        self.cu = [tuple(c)]
        for _, _, mn, b, p, ec, ea, eu in self.ap:
            if ec is None:            # match hors des championnats recensés : activité connue, minutes jamais comparées à celles de l'élite
                self.cu.append(tuple(c))
                continue
            w = math.exp(((ea or ELO_BASE) - ELO_BASE) / 400)        # un but contre un adversaire fort compte plus
            c[0] += mn
            c[1] += mn * ec
            c[2] += b * w
            c[3] += p * w
            c[4] += mn * eu
            c[5] += 1
            self.cu.append(tuple(c))

    def fenetre(self, a: int, b: int) -> Tuple[float, ...]:
        """Cumuls des matchs du jour `a` (compris) au jour `b` (exclu)."""
        x, y = self.cu[bisect.bisect_left(self.js, a)], self.cu[bisect.bisect_left(self.js, b)]
        return tuple(v - u for u, v in zip(x, y))

    def club_a(self, j: int) -> Tuple[str, Optional[int]]:
        """Club propriétaire juste avant le jour `j` (dernier mouvement) et date d'arrivée ; sinon club du dernier match."""
        i = bisect.bisect_left([t[0] for t in self.tr], j)
        if i:
            return self.tr[i - 1][2], self.tr[i - 1][0]
        k = bisect.bisect_left(self.js, j)
        return (self.ap[k - 1][1], None) if k else ("", None)


def variables(p: Joueur, j: int, club: str, elo: Elo, fin: Finances, part: Optional[float] = None) -> Dict[str, float]:
    """Variables d'un joueur du club `club` à la veille du jour `j` ; une clé absente = information inconnue (jamais remplacée par une valeur).
    `part` : 1 = tous ses matchs des 12 derniers mois sont connus ; entre 0 et 1 = fraction de l'année observée (les cumuls sont ramenés à l'année) ;
    None = matchs inconnus (championnat hors du recensement) : ni temps de jeu ni production."""
    age = (j - p.nais) / 365.25
    v: Dict[str, float] = {"age": min(max(age, 15), 42), "groupe": float(GROUPES.index(p.g)), "temps": (j - J2020) / 365.25,
                           "lateral": float(p.sous in LATERAUX), "aile": float(p.sous in AILES), "def6": float(p.sous in DEF6), "off10": float(p.sous in OFF10),
                           "hiver": float(date.fromordinal(j).month in (12, 1, 2))}
    v["achats"], v["ventes"], v["achats_l"], v["ventes_l"] = fin.club(club, j)
    v["prix_v"], v["prix_a"] = fin.prix(club, j)
    clubs = {club} | {c for t in p.tr if t[0] < j for c in t[1:3]}
    v["achats_max"], v["prix_max"] = max(fin.club(c, j)[0] for c in clubs), max(fin.prix(c, j)[0] for c in clubs)      # meilleur club fréquenté
    v["ligue_connue"] = float(bool(fin.championnat(club, j)))
    e = elo.a(club, j)
    if e is not None:
        v["elo"] = (e - ELO_BASE) / 200
    if part:
        a, b = p.fenetre(j - AN, j), p.fenetre(j - 2 * AN, j - AN)
        v["min12"] = min(a[0] / part, MIN_AN_MAX) / 1000
        if part >= 1:
            v["min6"] = p.fenetre(j - AN // 2, j)[0] / 1000
            v["min34"] = min(b[0], MIN_AN_MAX) / 1000
            v["carriere"] = math.log1p(p.fenetre(0, j)[0] / 1000)
            v["europe"] = (a[4] + 0.6 * b[4]) / 1000
        if a[0] > 90 and a[1]:
            v["niv12"] = (a[1] / a[0] - ELO_BASE) / 200
        if b[0] > 90 and b[1]:
            v["niv34"] = (b[1] / b[0] - ELO_BASE) / 200
        m = (a[0] + 0.5 * b[0]) / 90
        for i, k in ((2, "buts"), (3, "passes")):
            base = MOY90[p.g][i - 2]
            v[k] = ((a[i] + 0.5 * b[i] + base * A_PRIORI_MIN / 90) / (m + A_PRIORI_MIN / 90) - base) * 10
    v["intl"] = (p.nation if p.intl is not None and p.intl < j else 0.0)
    v["selections"] = float(sum(1 for d in p.sel if d < j))
    if p.pays is not None:
        v["pays"] = p.pays
    av = [t for t in p.tr if t[0] < j]
    payes = [(t[0], t[3]) for t in av if t[3]]
    v["achat"] = v["achat_max"] = -3.0        # aucun transfert payant connu
    if payes:
        v["achat"] = math.log(payes[-1][1] / 1e6 + 0.05)
        v["achat_max"] = math.log(max(q[1] for q in payes) / 1e6 + 0.05)
        v["achat_age"] = (j - payes[-1][0]) / 365.25
    if av:
        v["anciennete"] = min((j - av[-1][0]) / 365.25, 8)
    return v


VARS = ("age", "groupe", "temps", "lateral", "aile", "def6", "off10", "hiver", "achats", "ventes", "achats_l", "ventes_l", "prix_v", "prix_a", "ligue_connue", "elo", "min12", "min34",
        "carriere", "europe", "niv12", "niv34", "buts", "passes", "intl", "achat", "achat_max", "achat_age", "anciennete",
        "achats_max", "prix_max", "min6", "selections", "pays")
NAN = float("nan")


def vecteur(v: Dict[str, float]) -> List[float]:
    return [v.get(k, NAN) for k in VARS]


# ------------------------------------------------------------------------------
# Modèle appris (`valeur_modele.json`) : arbres de décision boostés, exécutés sans dépendance
# ------------------------------------------------------------------------------
CONTRAT_BORNES = (0.25, 5.0)      # années de contrat : au-delà de 5 ans (1 825 jours), plus d'effet
GROUPES_FACTEURS = {
    "age": ("age",), "poste": ("groupe", "lateral", "aile", "def6", "off10"),
    "club": ("achats", "ventes", "achats_l", "ventes_l", "prix_v", "prix_a", "ligue_connue", "elo", "achats_max", "prix_max"),
    "jeu": ("min12", "min34", "min6", "carriere", "europe", "niv12", "niv34"), "production": ("buts", "passes"),
    "achats": ("achat", "achat_max", "achat_age", "anciennete"), "selection": ("intl", "selections", "pays"), "marche": ("temps", "hiver")}


def interpoler(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    """Interpolation linéaire ; hors des points appris, l'écart au point extrême est conservé (jamais de pente extrapolée)."""
    if x <= xs[0]:
        return ys[0] + x - xs[0]
    if x >= xs[-1]:
        return ys[-1] + x - xs[-1]
    i = bisect.bisect_right(xs, x)
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / ((xs[i] - xs[i - 1]) or 1)


class Modele:
    """Nœud = [variable, seuil, inconnu à gauche, gauche, droite, moyenne] ; feuille = [valeur]."""

    def __init__(self, doc: Dict[str, Any]) -> None:
        if tuple(doc["variables"]) != VARS:
            raise ValueError("valeur_modele.json : variables différentes de valeur_modele.VARS (relancer tools/entrainer_valeurs.py)")
        self.doc, self.base, self.arbres, self.cal = doc, doc["base"], doc["arbres"], doc["calibrage"]
        self.moyen = self.base + sum(a[5] for a in self.arbres if len(a) > 1)      # prix moyen appris : point de départ des facteurs
        # au-delà du dernier mercato appris, presque aucune indemnité n'est connue : la tendance du marché reste celle de ce mercato (jamais extrapolée)
        self.temps_max = (jour(doc["marche_jusqu_au"]) - J2020) / 365.25 if doc.get("marche_jusqu_au") else math.inf
        self.groupe = {VARS.index(v): g for g, vs in GROUPES_FACTEURS.items() for v in vs}
        self.lots = []
        for i in range(0, len(self.arbres), 30):       # arbres traduits en expressions Python : environ 10 fois plus rapide qu'un parcours
            env: Dict[str, Any] = {}
            exec("def f(x):\n return " + "+".join(self._expr(a) for a in self.arbres[i:i + 30]), env)
            self.lots.append(env["f"])

    def _expr(self, n: List[Any]) -> str:
        if len(n) == 1:
            return repr(float(n[0]))
        x = f"x[{int(n[0])}]"
        return f"({self._expr(n[3])} if {x}<={float(n[1])!r}{f' or {x}!={x}' if n[2] else ''} else {self._expr(n[4])})"

    def borner(self, x: List[float]) -> List[float]:
        """Variables avec la date ramenée au dernier mercato appris."""
        i = VARS.index("temps")
        return x if not x[i] > self.temps_max else x[:i] + [self.temps_max] + x[i + 1:]

    def brut(self, x: List[float]) -> float:
        """Logarithme du prix (€), hors effet du contrat."""
        x = self.borner(x)
        return self.base + sum(f(x) for f in self.lots)

    def effet_contrat(self, annees: Optional[float], age: float, p: float) -> float:
        """Effet du temps de contrat restant, par rapport à la durée habituelle d'un joueur de cet âge et de ce prix ; contrat inconnu = aucun effet."""
        if annees is None:
            return 0.0
        c, (b, h) = self.doc["contrat"], CONTRAT_BORNES
        a0, a1, a2 = c["attendu"]
        return c["pente"] * (math.log(min(max(annees, b), h)) - min(max(a0 + a1 * age + a2 * p, math.log(0.5)), math.log(4)))

    def facteurs(self, x: List[float]) -> Dict[str, float]:
        """Part de chaque famille d'informations dans le logarithme du prix : écart au prix moyen appris, somme exacte (chemin suivi dans chaque arbre)."""
        out = {g: 0.0 for g in GROUPES_FACTEURS}
        x = self.borner(x)
        for n in self.arbres:
            while len(n) > 1:
                v = x[n[0]]
                s = n[3] if (v <= n[1] or (n[2] and v != v)) else n[4]
                out[self.groupe[n[0]]] += (s[5] if len(s) > 1 else s[0]) - n[5]
                n = s
        return out

    def payant(self, p: float, age: float) -> float:
        """Part des départs de ce niveau et de cet âge qui donnent lieu à une indemnité (régression logistique) : le reste part libre."""
        return 1 / (1 + math.exp(-sum(c * t for c, t in zip(self.doc["payant"], termes_payant(p, age)))))

    def euros(self, p: float, age: float) -> Tuple[float, float, float]:
        """(valeur, bas, haut) en logarithme : indemnité ATTENDUE = part de départs payants × indemnité moyenne constatée pour ce niveau de prédiction ; bas et haut =
        15 % et 85 % des indemnités constatées, ramenés de la même façon."""
        l = math.log(self.payant(p, age))
        v, b, h = (l + interpoler(self.cal["x"], self.cal[k], p) for k in ("moyenne", "bas", "haut"))
        return v, min(b, v), max(h, v)


def termes_payant(p: float, age: float) -> Tuple[float, ...]:
    q, a = min(max(p, 11.0), 18.0) - 14, (min(max(age, 17), 36) - 25) / 5
    return 1.0, q, q * q, a, a * a, a * q


# ------------------------------------------------------------------------------
# Lissage : filtre de Kalman puis passage arrière (Rauch-Tung-Striebel), niveau local
# ------------------------------------------------------------------------------
Q_MOIS, R_OBS, Q_CHOC = 0.0064, 0.010, 0.60      # variances : dérive d'un mois, bruit d'une estimation, marche possible à un transfert ou un contrat


def lisser(js: Sequence[int], ys: Sequence[float], chocs: Sequence[int]) -> List[float]:
    """Série lissée ; `chocs` = jours où la valeur peut changer d'un coup (transfert, nouveau contrat)."""
    m, v, avant = [], [], []
    for i, (j, y) in enumerate(zip(js, ys)):
        if not i:
            mp, vp = y, 1.0
        else:
            q = Q_MOIS * (j - js[i - 1]) / 30.4 + (Q_CHOC if any(js[i - 1] < c <= j for c in chocs) else 0.0)
            mp, vp = m[-1], v[-1] + q
        k = vp / (vp + R_OBS)
        avant.append((mp, vp))
        m.append(mp + k * (y - mp))
        v.append((1 - k) * vp)
    for i in range(len(m) - 2, -1, -1):
        m[i] += v[i] / avant[i + 1][1] * (m[i + 1] - avant[i + 1][0])
    return m
