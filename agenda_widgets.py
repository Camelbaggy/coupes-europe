#!/usr/bin/env python3
"""Agenda des widgets Android : UN fichier léger des matchs de J-3 à J+7, toutes compétitions suivies.

Source unique des widgets (docs/application_android.md, étape 2) : le widget ne sait pas, à partir des favoris de la page seuls, quels
matchs concernent quelle équipe (identifiants différents selon la source : id UEFA, `espn-…`, `fm-…`, code de sélection). Ce module
lit les fichiers DÉJÀ publiés (aucune donnée nouvelle, aucune requête vers UEFA / ESPN / FIFA) et publie, dans donnees-football,
`agenda/agenda.json` :

    {"version": 1, "maj", "du", "au",
     "competitions": {clé: {"nom", "court", "slug"?, "famille": "clubs|selections|ligue|coupe"}},
     "matchs": [{"id", "k", "d": coup d'envoi UTC « AAAA-MM-JJTHH:MMZ », "s": "A" à venir | "F" terminé | "R" reporté | "X" annulé,
                 "t": tour / journée, "e": id d'événement ESPN si connu, "tab": [x, y] tirs au but,
                 "h" / "a": {"n": nom, "c": sigle, "l": logo, "f": code drapeau, "s": score, "i": [identifiants]}}]}

Identifiants d'une équipe (`i`), tels qu'un favori de la page les écrit dans localStorage : `c:<id de fiche>` (club : id UEFA, `espn-…`, `fm-…`,
`concacaf-…`…) et `n:<code>` (sélection nationale : seulement dans une compétition de sélections). Un club peut avoir plusieurs
identifiants : tous ceux que le match porte lui-même (`id`, `espn_id`) ET ceux que les index publiés relient PAR PREUVE
(`championnats/clubs/index.json` : `id` <-> `uefa_id`, prouvés par un match de coupe ; `internationales/fiches/clubs/correspondances.json` :
fiches d'un même club). Aucun rapprochement par le nom. Un score absent reste absent ; un match qui n'est pas dans un fichier de jour
reste « à venir » (le widget, lui, superpose le direct d'ESPN).

Un favori joueur (`favoris-joueurs`) porte `c` (fiche de son club) : ses matchs sont ceux dont une équipe a `c:<c>` dans `i`. Un joueur
international (`i` sans `c`) n'a pas de lien prouvé avec une équipe : aucun match.

Usage :
    python agenda_widgets.py --donnees DIR --sortie DIR/agenda/agenda.json     # donnees-football local ; coupes-europe lu sur Pages
    python agenda_widgets.py --donnees DIR --coupes DIR2 --sortie F --maintenant 2026-12-15T12:00:00Z
    python agenda_widgets.py --test
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import netutil

try:
    from zoneinfo import ZoneInfo
    PARIS = ZoneInfo("Europe/Paris")
except Exception:   # pragma: no cover : environnement sans base de fuseaux
    PARIS = None

VERSION = 1
FENETRE_AVANT = 3          # jours avant aujourd'hui (heure de Paris)
FENETRE_APRES = 7          # jours après
URL_DONNEES = "https://camelbaggy.github.io/donnees-football/"
URL_COUPES = "https://camelbaggy.github.io/coupes-europe/"
COUPES_EUROPE = {"ucl": ("Ligue des Champions", "LDC", "uefa.champions"), "uel": ("Ligue Europa", "LE", "uefa.europa"),
                 "uecl": ("Ligue Conférence", "LC", "uefa.europa.conf")}
# Slugs ESPN absents de ligues.LIGUES / coupes_nationales.COUPES / internationales.COMPETITIONS (= SLUG_ESPN d'index.html, contrôlé par --test)
SLUGS_SUPPL = {"ccc": "concacaf.champions", "gold": "concacaf.gold", "cnl": "concacaf.nations.league"}
# Fenêtre « active » : un match commence dans l'heure à venir ou a commencé il y a moins de ACTIF_APRES_H heures (le dernier relevé de
# la collecte arrive 2 h après le coup d'envoi) ; hors fenêtre, un passage toutes les REPOS_MIN minutes suffit.
ACTIF_AVANT_MIN = 60
ACTIF_APRES_H = 5
ACTIF_MIN = 20
REPOS_MIN = 180
REFERENCE = {"min": 0}


# ------------------------------------------------------------------------------
# Lecture : dossier local OU adresse publiée
# ------------------------------------------------------------------------------
class Depot:
    """Fichiers JSON d'un dépôt de données : `racine` = dossier local ou adresse https (terminée par « / »). `lire` -> (données, statut),
    statut = ok | absent | erreur ; chaque chemin n'est lu qu'une fois."""

    def __init__(self, racine: str):
        self.racine = racine
        self.cache: Dict[str, Tuple[Any, str]] = {}
        self.erreurs = 0

    def lire(self, chemin: str) -> Tuple[Any, str]:
        if chemin in self.cache:
            return self.cache[chemin]
        if self.racine.startswith("http"):
            r = netutil.fetch_json_ex(self.racine + chemin)
        else:
            p = os.path.join(self.racine, chemin)
            try:
                with open(p, encoding="utf-8") as f:
                    r = (json.load(f), "ok")
            except FileNotFoundError:
                r = (None, "absent")
            except (OSError, ValueError):
                r = (None, "erreur")
        if r[1] == "erreur":
            self.erreurs += 1
        self.cache[chemin] = r
        return r


# ------------------------------------------------------------------------------
# Dates (heure de Paris) et formats
# ------------------------------------------------------------------------------
def _parse_utc(txt: Any) -> Optional[dt.datetime]:
    if not isinstance(txt, str) or not txt:
        return None
    try:
        d = dt.datetime.fromisoformat(txt.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.replace(tzinfo=dt.timezone.utc) if d.tzinfo is None else d.astimezone(dt.timezone.utc)


def iso_utc(d: dt.datetime) -> str:
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def jour_paris(d: dt.datetime) -> str:
    return (d.astimezone(PARIS) if PARIS else d + dt.timedelta(hours=1)).strftime("%Y-%m-%d")


def debut_depuis_kickoff(date: Any, kickoff: Any) -> Optional[str]:
    """Coup d'envoi UTC d'un match des fichiers UEFA, qui n'ont que `date` (jour UTC) et `kickoff` « 10/12 18:45 » (heure de Paris)."""
    try:
        jm, hm = str(kickoff).strip().split(" ")
        j, m = (int(x) for x in jm.split("/"))
        h, mi = (int(x) for x in hm.split(":"))
        ref = dt.date.fromisoformat(str(date))
    except (ValueError, TypeError):
        return None
    for an in (ref.year, ref.year - 1, ref.year + 1):
        try:
            loc = dt.datetime(an, m, j, h, mi, tzinfo=PARIS) if PARIS else dt.datetime(an, m, j, h, mi, tzinfo=dt.timezone(dt.timedelta(hours=1)))
        except ValueError:
            continue
        if abs((loc.astimezone(dt.timezone.utc).date() - ref).days) <= 1:
            return iso_utc(loc)
    return None


# ------------------------------------------------------------------------------
# Identifiants d'équipe prouvés (classes d'équivalence)
# ------------------------------------------------------------------------------
class Classes:
    """Union-find sur des identifiants de fiche (sans préfixe)."""

    def __init__(self) -> None:
        self.p: Dict[str, str] = {}

    def _r(self, x: str) -> str:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def lier(self, a: Any, b: Any) -> None:
        if a not in (None, "") and b not in (None, ""):
            self.p[self._r(str(a))] = self._r(str(b))

    def de(self, x: str) -> Set[str]:
        if x not in self.p:
            return {x}
        r = self._r(x)
        return {y for y in list(self.p) if self._r(y) == r}


def classes_depuis_index(ligues_idx: Any, corr: Any, intl_idx: Any = None) -> Classes:
    """Liens PROUVÉS entre identifiants d'un même club : index des fiches de championnat (`id` <-> `uefa_id`, correspondance prouvée par un
    match de coupe), correspondances des clubs du monde (fiches d'un même club, identifiant ESPN identique) et paires `fifa-<id FIFA>` <->
    id de fiche que ces fichiers publient (`fifa_id` : la liste FIFA et ESPN y désignent la même équipe, preuve de `fiches_internationales.py`)."""
    c = Classes()
    for club in (ligues_idx or {}).get("clubs", []) if isinstance(ligues_idx, dict) else []:
        if isinstance(club, dict) and club.get("uefa_id"):
            c.lier(club.get("id"), club.get("uefa_id"))
    for cle, v in ((corr or {}).get("correspondances") or {}).items() if isinstance(corr, dict) else []:
        for f in (v or {}).get("fiches", []) or []:
            c.lier(cle, f.get("id"))
        if (v or {}).get("fifa_id"):
            c.lier(cle, "fifa-" + str(v["fifa_id"]))
    for club in (intl_idx or {}).get("clubs", []) if isinstance(intl_idx, dict) else []:
        if isinstance(club, dict) and club.get("fifa_id"):
            c.lier(club.get("id"), "fifa-" + str(club["fifa_id"]))
    return c


# ------------------------------------------------------------------------------
# Compétitions connues
# ------------------------------------------------------------------------------
def competitions_connues() -> Dict[str, Dict[str, Any]]:
    """{clé: {nom, court, slug?, famille}} d'après les modules de collecte (aucune liste recopiée) ; les noms des compétitions
    internationales sont complétés par `internationales/index.json` (voir `construire`)."""
    import coupes_nationales
    import internationales
    import ligues
    out: Dict[str, Dict[str, Any]] = {}
    for k, (nom, court, slug) in COUPES_EUROPE.items():
        out[k] = {"nom": nom, "court": court, "slug": slug, "famille": "clubs"}
    for k, v in ligues.LIGUES.items():
        out[k] = {"nom": v.get("name") or k, "court": v.get("short_name") or k.upper(), "slug": v.get("slug"), "famille": "ligue"}
    for k, v in coupes_nationales.COUPES.items():
        out[k] = {"nom": v["nom"], "court": v.get("court") or k.upper(), "slug": v.get("slug"), "famille": "coupe"}
    for k, v in internationales.COMPETITIONS.items():
        out[k] = {"nom": v.get("nom") or k, "court": v.get("court") or k.upper(), "slug": v.get("espn") or SLUGS_SUPPL.get(k),
                  "famille": v.get("famille") or "clubs"}
    for k in out:
        if not out[k].get("slug"):
            out[k].pop("slug", None)
    return out


# ------------------------------------------------------------------------------
# Normalisation d'un match
# ------------------------------------------------------------------------------
def _entier(v: Any) -> Optional[int]:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _tab(m: Dict[str, Any]) -> Optional[List[int]]:
    t = m.get("tab")
    if isinstance(t, list) and len(t) == 2 and all(_entier(x) is not None for x in t):
        return [int(t[0]), int(t[1])]
    pen = str(m.get("penalties") or "").replace("–", "-").split("-")
    if len(pen) == 2 and all(_entier(x) is not None for x in pen):
        return [int(pen[0]), int(pen[1])]
    return None


def _tour(m: Dict[str, Any]) -> str:
    for c in ("matchday_short", "tour_court", "tour"):
        v = m.get(c)
        if isinstance(v, str) and v.strip():
            return v.strip()
    j = m.get("journee")
    if isinstance(j, int) or (isinstance(j, str) and j.strip().isdigit()):
        return f"J{j}"
    if isinstance(j, str) and j.strip():
        return j.strip()
    r = m.get("round")
    return r["name"].strip() if isinstance(r, dict) and isinstance(r.get("name"), str) else ""


def _equipe(t: Any, selection: bool, classes: Classes) -> Dict[str, Any]:
    t = t if isinstance(t, dict) else {}
    ids: Set[str] = set()
    if selection:
        code = str(t.get("country") or "").strip().upper()
        if code:
            ids.add("n:" + code)
    else:
        propres = {str(x) for x in (t.get("id"), ("espn-" + str(t["espn_id"])) if t.get("espn_id") else None) if x}
        for x in propres:
            ids |= {"c:" + y for y in classes.de(x)}
    e: Dict[str, Any] = {"n": str(t.get("name") or "")}
    if t.get("short"):
        e["c"] = str(t["short"])
    if str(t.get("logo") or "").startswith("http"):
        e["l"] = t["logo"]
    if t.get("flag"):
        e["f"] = str(t["flag"])
    s = _entier(t.get("score"))
    if s is not None:
        e["s"] = s
    if ids:
        e["i"] = sorted(ids)
    return e


def normaliser(k: str, m: Dict[str, Any], fichier: bool, selection: bool, classes: Classes) -> Optional[Dict[str, Any]]:
    """Match d'un fichier de jour (`fichier` vrai) ou du programme -> entrée de l'agenda ; None si l'heure ou l'identifiant manque."""
    mid = m.get("match_id") if fichier else m.get("id")
    debut = _parse_utc(m.get("date_utc") if fichier else m.get("debut"))
    if fichier and debut is None:
        debut = _parse_utc(debut_depuis_kickoff(m.get("date"), m.get("kickoff")))
    if mid in (None, "") or debut is None:
        return None
    texte = str(m.get("status") if fichier else m.get("statut") or m.get("status") or "").lower()
    if fichier and m.get("finished") is True:
        s = "F"
    elif "report" in texte:
        s = "R"
    elif "annul" in texte:
        s = "X"
    else:
        s = "A"
    h, a = _equipe(m.get("home_team"), selection, classes), _equipe(m.get("away_team"), selection, classes)
    if s != "F":   # un score n'a de sens que pour un match terminé de la source (jamais un 0-0 de repli)
        h.pop("s", None)
        a.pop("s", None)
    out: Dict[str, Any] = {"id": str(mid), "k": k, "d": iso_utc(debut), "s": s, "h": h, "a": a}
    t = _tour(m)
    if t:
        out["t"] = t
    espn = str(m.get("espn_id") or "") or (str(mid)[5:] if str(mid).startswith("espn-") else "")
    if espn:
        out["e"] = espn
    if s == "F" and _tab(m):
        out["tab"] = _tab(m)
    return out


# ------------------------------------------------------------------------------
# Collecte par famille de fichiers
# ------------------------------------------------------------------------------
def _lignes(idx: Any) -> List[Dict[str, Any]]:
    return [l for l in idx if isinstance(l, dict) and isinstance(l.get("date"), str)] if isinstance(idx, list) else []


def _matchs_du_jour(day: Any, k: str) -> List[Dict[str, Any]]:
    return [m for m in (((day or {}).get("competitions") or {}).get(k) or {}).get("matches") or [] if isinstance(m, dict)]


def collecter_dossier(depot: Depot, base: str, k: str, du: str, au: str, selection: bool, classes: Classes) -> Tuple[List[Dict[str, Any]], bool]:
    """Fichiers de jour `<base><date>.json` (index `<base>index.json`) puis `<base>programme.json` ; (matchs de la fenêtre, panne)."""
    out: Dict[str, Dict[str, Any]] = {}
    panne = False
    idx, st = depot.lire(base + "index.json")
    panne |= st == "erreur"
    veille = (dt.date.fromisoformat(du) - dt.timedelta(days=1)).isoformat()   # un jour de marge : le jour d'un index n'est pas toujours le jour de Paris
    for l in _lignes(idx):
        if veille <= l["date"] <= au and l.get("fichier"):
            day, st = depot.lire(base + l["fichier"])
            panne |= st == "erreur"
            for m in _matchs_du_jour(day, k):
                n = normaliser(k, m, True, selection, classes)
                if n:
                    out[n["id"]] = n
    prog, st = depot.lire(base + "programme.json")
    panne |= st == "erreur"
    for m in (prog or {}).get("matchs", []) if isinstance(prog, dict) else []:
        n = normaliser(k, m, False, selection, classes) if isinstance(m, dict) else None
        if n and n["id"] not in out:
            out[n["id"]] = n
    return list(out.values()), panne


def collecter_coupes_europe(coupes: Depot, du: str, au: str, classes: Classes) -> Tuple[Dict[str, List[Dict[str, Any]]], Set[str]]:
    res: Dict[str, Dict[str, Dict[str, Any]]] = {k: {} for k in COUPES_EUROPE}
    pannes: Set[str] = set()
    idx, st = coupes.lire("soirees/index.json")
    if st == "erreur":
        pannes |= set(COUPES_EUROPE)
    veille = (dt.date.fromisoformat(du) - dt.timedelta(days=1)).isoformat()
    for l in _lignes(idx):
        if not (veille <= l["date"] <= au):
            continue
        day, st = coupes.lire(f"soirees/{l['date']}.json")
        if st == "erreur":
            pannes |= set(COUPES_EUROPE)
        for k in COUPES_EUROPE:
            for m in _matchs_du_jour(day, k):
                n = normaliser(k, m, True, False, classes)
                if n:
                    res[k][n["id"]] = n
    prog, st = coupes.lire("clubs/programme.json")
    if st == "erreur":
        pannes |= set(COUPES_EUROPE)
    for k in COUPES_EUROPE:
        for m in (((prog or {}).get("competitions") or {}).get(k) or []) if isinstance(prog, dict) else []:
            n = normaliser(k, m, False, False, classes) if isinstance(m, dict) else None
            if n and n["id"] not in res[k]:
                res[k][n["id"]] = n
    return {k: list(v.values()) for k, v in res.items()}, pannes


def construire(donnees: Depot, coupes: Depot, maintenant: dt.datetime, precedent: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Agenda complet. Une compétition dont une lecture est en PANNE garde ses matchs de l'agenda précédent (jamais une liste tronquée)."""
    auj = jour_paris(maintenant)
    du = (dt.date.fromisoformat(auj) - dt.timedelta(days=FENETRE_AVANT)).isoformat()
    au = (dt.date.fromisoformat(auj) + dt.timedelta(days=FENETRE_APRES)).isoformat()
    connues = competitions_connues()
    ligues_idx, _ = donnees.lire("championnats/clubs/index.json")
    corr, _ = donnees.lire("internationales/fiches/clubs/correspondances.json")
    intl_idx, _ = donnees.lire("internationales/fiches/clubs/index.json")
    classes = classes_depuis_index(ligues_idx, corr, intl_idx)
    matchs: Dict[str, List[Dict[str, Any]]] = {}
    pannes: Set[str] = set()

    m, p = collecter_coupes_europe(coupes, du, au, classes)
    matchs.update(m)
    pannes |= p

    saisons, _ = donnees.lire("championnats/saisons.json")
    import ligues as L
    for k in sorted(k for k, v in connues.items() if v["famille"] == "ligue"):
        saison = (saisons or {}).get(k) if isinstance(saisons, dict) else None
        saison = saison or L.libelle_saison(L.saison_de(auj, k), k)
        matchs[k], panne = collecter_dossier(donnees, f"championnats/{k}/{saison}/", k, du, au, False, classes)
        if panne:
            pannes.add(k)

    coupes_idx, _ = donnees.lire("coupes/index.json")
    for k, v in sorted((coupes_idx or {}).items()) if isinstance(coupes_idx, dict) else []:
        res: List[Dict[str, Any]] = []
        for ed in [str(e) for e in (v or {}).get("editions") or []]:
            r, panne = collecter_dossier(donnees, f"coupes/{k}/{ed}/", k, du, au, False, classes)
            res += r
            if panne:
                pannes.add(k)
        matchs[k] = res
        connues.setdefault(k, {"nom": (v or {}).get("nom") or k, "court": k.upper(), "famille": "coupe"})

    inter, _ = donnees.lire("internationales/index.json")
    for k, v in sorted(((inter or {}).get("competitions") or {}).items()) if isinstance(inter, dict) else []:
        selection = v.get("famille") == "selections"
        connues.setdefault(k, {"nom": v.get("nom") or k, "court": v.get("court") or k.upper(), "famille": v.get("famille") or "clubs"})
        if v.get("nom"):
            connues[k]["nom"], connues[k]["court"] = v["nom"], v.get("court") or connues[k]["court"]
        res = []
        for e in v.get("editions") or []:
            maj = str(e.get("maj") or "")[:10]
            if not (e.get("a_venir") or maj >= du):   # édition sans match à venir ni mise à jour récente : rien dans la fenêtre
                continue
            r, panne = collecter_dossier(donnees, f"internationales/{k}/{e['edition']}/", k, du, au, selection, classes)
            res += r
            if panne:
                pannes.add(k)
        matchs[k] = res

    # panne : matchs de l'agenda précédent pour cette compétition ; sinon rien (jamais de donnée inventée)
    avant: Dict[str, List[Dict[str, Any]]] = {}
    for x in (precedent or {}).get("matchs", []):
        avant.setdefault(x.get("k"), []).append(x)
    for k in pannes:
        if k not in matchs or not matchs[k]:
            matchs[k] = avant.get(k, [])
        else:
            vus = {x["id"] for x in matchs[k]}
            matchs[k] += [x for x in avant.get(k, []) if x.get("id") not in vus]

    liste = []
    for k, ms in matchs.items():
        for x in ms:
            jour = jour_paris(_parse_utc(x["d"]) or maintenant)
            if du <= jour <= au:
                liste.append(x)
    liste.sort(key=lambda x: (x["d"], x["k"], x["id"]))
    return {"version": VERSION, "maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), "du": du, "au": au,
            "competitions": dict(sorted(connues.items())),
            "matchs": liste}


def sans_maj(a: Optional[Dict[str, Any]]) -> Any:
    return {k: v for k, v in (a or {}).items() if k != "maj"}


def ecrire(agenda: Dict[str, Any], sortie: str) -> bool:
    """Écrit `sortie` (JSON compact) seulement si le contenu change hors `maj` ; True si le fichier a été écrit."""
    ancien = None
    try:
        with open(sortie, encoding="utf-8") as f:
            ancien = json.load(f)
    except (OSError, ValueError):
        pass
    if ancien is not None and sans_maj(ancien) == sans_maj(agenda):
        return False
    os.makedirs(os.path.dirname(os.path.abspath(sortie)), exist_ok=True)
    tmp = sortie + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(agenda, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, sortie)
    return True


# ------------------------------------------------------------------------------
# Veille : faut-il relancer le workflow ?
# ------------------------------------------------------------------------------
def fenetre_active(agenda: Optional[Dict[str, Any]], maintenant: dt.datetime) -> bool:
    """Vrai si un match de l'agenda commence dans l'heure à venir ou a commencé il y a moins de ACTIF_APRES_H heures (en cours, ou terminé
    sans que la collecte ait encore publié le résultat)."""
    for x in (agenda or {}).get("matchs", []):
        d = _parse_utc(x.get("d"))
        if d and -ACTIF_APRES_H * 60 <= (d - maintenant).total_seconds() / 60 <= ACTIF_AVANT_MIN and x.get("s") in ("A", "F"):
            return True
    return False


def delai_min(agenda: Optional[Dict[str, Any]], maintenant: dt.datetime) -> int:
    """Minutes minimales entre deux passages du workflow : ACTIF_MIN dans la fenêtre active (ou sans agenda publié), REPOS_MIN sinon."""
    return ACTIF_MIN if not agenda or fenetre_active(agenda, maintenant) else REPOS_MIN


# ------------------------------------------------------------------------------
# Tests (sans réseau : fixtures réelles allégées de tools/fixtures/agenda/)
# ------------------------------------------------------------------------------
def _test() -> None:
    import re
    u = dt.timezone.utc
    ici = os.path.dirname(os.path.abspath(__file__))
    fx = os.path.join(ici, "tools", "fixtures", "agenda")
    # heures
    assert debut_depuis_kickoff("2026-12-10", "10/12 18:45") == "2026-12-10T17:45Z"
    assert debut_depuis_kickoff("2026-07-01", "01/07 21:00") == "2026-07-01T19:00Z"       # été : UTC+2
    assert debut_depuis_kickoff("2026-12-31", "01/01 00:30") == "2026-12-31T23:30Z"       # après minuit : l'année est celle qui colle à `date`
    assert debut_depuis_kickoff("2026-12-10", "n'importe quoi") is None
    assert jour_paris(dt.datetime(2026, 12, 15, 23, 30, tzinfo=u)) == "2026-12-16"
    # classes prouvées
    c = classes_depuis_index({"clubs": [{"id": "espn-176", "uefa_id": "52748"}, {"id": "espn-1", "uefa_id": None}]},
                             {"correspondances": {"espn-1068": {"fiches": [{"id": "espn-1068"}, {"id": "50124"}], "fifa_id": "1954"}}},
                             {"clubs": [{"id": "espn-160", "fifa_id": "1956449"}]})
    assert c.de("52748") == {"52748", "espn-176"} and c.de("50124") == {"50124", "espn-1068", "fifa-1954"} and c.de("fifa-1956449") == {"fifa-1956449", "espn-160"} and c.de("zzz") == {"zzz"}
    # normalisation : un score n'existe que pour un match terminé ; le programme n'a jamais de score
    m = {"match_id": "espn-9", "date_utc": "2026-12-15T20:00Z", "status": "En cours", "finished": False, "matchday_short": "J16",
         "home_team": {"id": "espn-176", "name": "Marseille", "score": 0}, "away_team": {"id": "espn-180", "name": "Strasbourg", "score": 0}}
    n = normaliser("fl1", m, True, False, c)
    assert n["s"] == "A" and "s" not in n["h"] and n["e"] == "9" and n["t"] == "J16" and n["h"]["i"] == ["c:52748", "c:espn-176"], n
    m2 = dict(m, finished=True, status="Terminé", penalties="4-3")
    m2["home_team"] = dict(m["home_team"], score=1)
    m2["away_team"] = dict(m["away_team"], score=1)
    n2 = normaliser("fl1", m2, True, False, c)
    assert n2["s"] == "F" and n2["h"]["s"] == 1 and n2["tab"] == [4, 3]
    assert normaliser("fl1", {"match_id": "x", "home_team": {}, "away_team": {}}, True, False, c) is None   # sans heure : écarté
    sel = normaliser("cdm", {"id": "1", "debut": "2026-12-16T19:00:00Z", "statut": "Reporté", "tour": "Groupe A",
                             "home_team": {"id": "7", "country": "fra", "name": "France"}, "away_team": {"country": "BRA", "name": "Brésil"}}, False, True, c)
    assert sel["s"] == "R" and sel["h"]["i"] == ["n:FRA"] and sel["d"] == "2026-12-16T19:00Z" and sel["t"] == "Groupe A", sel
    # agenda complet sur les fixtures (compétitions, alias, panne)
    maintenant = dt.datetime(2026, 12, 13, 12, 0, tzinfo=u)
    d, cp = Depot(os.path.join(fx, "donnees")), Depot(os.path.join(fx, "coupes"))
    ag = construire(d, cp, maintenant)
    assert ag["version"] == 1 and ag["du"] == "2026-12-10" and ag["au"] == "2026-12-20", (ag["du"], ag["au"])
    par = {}
    for x in ag["matchs"]:
        par.setdefault(x["k"], []).append(x)
    assert {"uel", "fl1", "cdf", "ci"} <= set(par), sorted(par)
    # un club de coupe d'Europe porte aussi l'identifiant de sa fiche de championnat (preuve : index des fiches) et inversement
    om = [t for x in par["uel"] for t in (x["h"], x["a"]) if t["n"].startswith("Marseille")]
    assert om and all({"c:52748", "c:espn-176"} <= set(t["i"]) for t in om), om
    om1 = [t for x in par["fl1"] for t in (x["h"], x["a"]) if t["n"] == "Marseille"]
    assert om1 and all({"c:52748", "c:espn-176"} <= set(t["i"]) for t in om1)
    assert all(x["d"] >= "2026-12-10T00:00Z" and x["d"] <= "2026-12-21T00:00Z" for x in ag["matchs"])   # fenêtre (jour de Paris)
    assert any(x["s"] == "F" and "s" in x["h"] for x in ag["matchs"]) and any(x["s"] == "A" for x in ag["matchs"])
    assert all("s" not in x["h"] for x in ag["matchs"] if x["s"] != "F")
    # Coupe intercontinentale : le PSG de la liste FIFA (`fifa-…`) est relié à ses fiches par la correspondance publiée ; tirs au but conservés
    psg = [x["h"] for x in par["ci"] if x["s"] == "A"]
    assert psg and {"c:fifa-1956449", "c:espn-160", "c:52747"} <= set(psg[0]["i"]), psg
    assert [x["tab"] for x in par["ci"] if x["s"] == "F"] == [[4, 5]]
    assert ag["competitions"]["ucl"]["slug"] == "uefa.champions" and ag["competitions"]["fl1"]["slug"] == "fra.1"
    # panne de lecture : la compétition garde l'agenda précédent, jamais une liste tronquée
    casse = Depot(os.path.join(fx, "donnees"))
    casse.cache["championnats/fl1/2026-27/index.json"] = (None, "erreur")
    ag2 = construire(casse, cp, maintenant, precedent=ag)
    assert {x["id"] for x in ag2["matchs"] if x["k"] == "fl1"} >= {x["id"] for x in par["fl1"]}
    sans = construire(casse, cp, maintenant)   # sans agenda précédent : les matchs des fichiers de jour illisibles manquent, ceux du programme restent
    assert {x["id"] for x in sans["matchs"] if x["k"] == "fl1"} < {x["id"] for x in par["fl1"]}
    # écriture : inchangée hors `maj` = pas de réécriture
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        f = os.path.join(t, "agenda", "agenda.json")
        assert ecrire(ag, f) is True
        assert ecrire(dict(ag, maj="2027-01-01T00:00:00Z"), f) is False
        assert ecrire(dict(ag, du="2026-12-13"), f) is True
    # veille
    mini = {"matchs": [{"d": "2026-12-15T20:00Z", "s": "A"}]}
    assert fenetre_active(mini, dt.datetime(2026, 12, 15, 19, 15, tzinfo=u)) is True      # dans l'heure avant le coup d'envoi
    assert fenetre_active(mini, dt.datetime(2026, 12, 15, 18, 0, tzinfo=u)) is False
    assert fenetre_active(mini, dt.datetime(2026, 12, 16, 0, 30, tzinfo=u)) is True       # résultat pas encore publié
    assert fenetre_active(mini, dt.datetime(2026, 12, 16, 1, 30, tzinfo=u)) is False
    assert fenetre_active({"matchs": [{"d": "2026-12-15T20:00Z", "s": "R"}]}, dt.datetime(2026, 12, 15, 20, 30, tzinfo=u)) is False   # reporté
    assert delai_min(mini, dt.datetime(2026, 12, 15, 20, 30, tzinfo=u)) == ACTIF_MIN and delai_min(mini, dt.datetime(2026, 12, 14, 8, tzinfo=u)) == REPOS_MIN
    assert delai_min(None, maintenant) == ACTIF_MIN
    # slugs : mêmes que la table SLUG_ESPN de la page
    page = os.path.join(ici, "index.html")
    if os.path.exists(page):
        bloc = re.search(r"const SLUG_ESPN = \{(.*?)\};", open(page, encoding="utf-8").read(), re.S).group(1)
        table = dict(re.findall(r"(\w+): '([^']+)'", bloc))
        connues = competitions_connues()
        ecarts = {k: (v, connues[k].get("slug")) for k, v in table.items() if k in connues and connues[k].get("slug") != v}
        assert not ecarts, ecarts
        manquants = sorted(k for k in table if k not in connues)
        print(f"[agenda] slugs de la page absents du collecteur (pas de direct pour eux dans le widget) : {manquants}" if manquants else "[agenda] slugs : tous présents")
    print("[agenda] tests ok")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--donnees", default=URL_DONNEES, help="donnees-football : dossier local ou adresse publiée (défaut : Pages)")
    ap.add_argument("--coupes", default=URL_COUPES, help="coupes-europe (soirees/, clubs/) : dossier local ou adresse publiée (défaut : Pages)")
    ap.add_argument("--sortie", help="fichier à écrire (agenda/agenda.json de donnees-football)")
    ap.add_argument("--maintenant", help="heure de référence ISO UTC (essais)")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
        return 0
    maintenant = _parse_utc(a.maintenant) if a.maintenant else dt.datetime.now(dt.timezone.utc)
    norm = lambda s: s if os.path.isdir(s) or s.endswith("/") else s + "/"
    donnees, coupes = Depot(norm(a.donnees)), Depot(norm(a.coupes))
    precedent = None
    if a.sortie and os.path.exists(a.sortie):
        try:
            with open(a.sortie, encoding="utf-8") as f:
                precedent = json.load(f)
        except (OSError, ValueError):
            pass
    ag = construire(donnees, coupes, maintenant, precedent)
    n = len(ag["matchs"])
    print(f"[AGENDA] {n} match(s) du {ag['du']} au {ag['au']}, {len({x['k'] for x in ag['matchs']})} compétition(s), {donnees.erreurs + coupes.erreurs} lecture(s) en erreur")
    if a.sortie:
        ecrit = ecrire(ag, a.sortie)
        print(f"[AGENDA] {a.sortie} : {'écrit' if ecrit else 'inchangé'} ({os.path.getsize(a.sortie)} octets)")
    else:
        print(json.dumps(ag, ensure_ascii=False, separators=(",", ":"))[:2000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
