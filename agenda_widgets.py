#!/usr/bin/env python3
"""Agenda des widgets Android : UN fichier léger des matchs de J-3 à J+7, toutes compétitions suivies.

Source unique des widgets (docs/application_android.md, étape 2) : le widget ne sait pas, à partir des favoris de la page seuls, quels
matchs concernent quelle équipe (identifiants différents selon la source : id UEFA, `espn-…`, `fm-…`, code de sélection). Ce module
lit les fichiers DÉJÀ publiés (aucune donnée nouvelle, aucune requête vers UEFA / ESPN / FIFA) et publie, dans donnees-football,
`agenda/agenda.json` :

    {"version": 2, "maj", "du", "au",
     "competitions": {clé: {"nom", "court", "slug"?, "famille": "clubs|selections|ligue|coupe",
                            "logo"?: URL absolue (celle de la page : LOGO_COMP / LOGO_NAT d'index.html), "lv"?: "detour" (logo FIFA sur fond blanc),
                            "f"?: code drapeau du pays d'une compétition nationale}},
     "matchs": [{"id", "k", "d": coup d'envoi UTC « AAAA-MM-JJTHH:MMZ », "s": "A" à venir | "F" terminé | "R" reporté | "X" annulé,
                 "st"?: "league" | "qualifying" | "knockout" (stage de la source, absent si inconnu),
                 "t": tour / journée, "e": id d'événement ESPN si connu, "tab": [x, y] tirs au but,
                 "h" / "a": {"n": nom, "c": sigle, "l": logo de CLUB (jamais pour une sélection : voir `f`), "lv"?: "inverse" | "halo",
                             "f": code drapeau (SÉLECTION seulement), "sel"?: true (sélection nationale), "fr"?: true (équipe française prouvée),
                             "s": score, "i": [identifiants]}}]}

Version 2 (15/12/2026) : un club a TOUJOURS son logo (même en Coupe du monde des clubs / Coupe intercontinentale : le logo de la fiche ou de
l'identifiant ESPN prouvé), jamais un drapeau ; le drapeau `f` ne sert que pour une sélection (`sel`). `l` est DÉJÀ la variante pour fond sombre
quand la page en utilise une (ESPN `500-dark`, `espn_dark` de `championnats/clubs/logos_sombres.json`) ; `lv` = traitement que la page applique
en plus (« inverse » : luminosité inversée, teinte gardée ; « halo » : liseré clair), même règle que le bloc LOGOS SOMBRES d'index.html.
`fr` : club de code pays FRA (fichier du match, ou fiche liée par identifiant prouvé) ou sélection FRA ; absent sinon (jamais deviné).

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
import re
import sys
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import netutil
import agrege_matchs

try:
    from zoneinfo import ZoneInfo
    PARIS = ZoneInfo("Europe/Paris")
except Exception:   # pragma: no cover : environnement sans base de fuseaux
    PARIS = None

VERSION = 2
FENETRE_AVANT = 3          # jours avant aujourd'hui (heure de Paris)
FENETRE_APRES = 7          # jours après
APRES_SAISON = 240        # jours à venir publiés dans agenda/jours/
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
STAGES = ("league", "qualifying", "knockout")
ESPN_LOGO_CLUB = "https://a.espncdn.com/i/teamlogos/soccer/500/{}.png"
FIFA_HOTE = "api.fifa.com"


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
    pays = str(t.get("country") or "").strip().upper()
    if selection:
        if pays:
            ids.add("n:" + pays)
    else:
        propres = {str(x) for x in (t.get("id"), ("espn-" + str(t["espn_id"])) if t.get("espn_id") else None) if x}
        for x in propres:
            ids |= {"c:" + y for y in classes.de(x)}
    e: Dict[str, Any] = {"n": str(t.get("name") or "")}
    if t.get("short"):
        e["c"] = str(t["short"])
    if str(t.get("logo") or "").startswith("http"):
        e["l"] = t["logo"]
    # drapeau = sélection seulement ; un club est reconnu à son logo (le drapeau du fichier n'est que le pays du club)
    if selection:
        e["sel"] = True
        if t.get("flag"):
            e["f"] = str(t["flag"])
    if pays == "FRA" or (not selection and t.get("is_french") is True):
        e["fr"] = True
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
    if m.get("stage") in STAGES:
        out["st"] = m["stage"]
    espn = str(m.get("espn_id") or "") or (str(mid)[5:] if str(mid).startswith("espn-") else "")
    if espn:
        out["e"] = espn
    if s == "F" and _tab(m):
        out["tab"] = _tab(m)
    return out


# ------------------------------------------------------------------------------
# Habillage (version 2) : logos de club, variantes sombres, équipes françaises, logos de compétition
# ------------------------------------------------------------------------------
class Habillage:
    """Données publiées qui complètent une équipe : variante sombre des logos (`logos_sombres.json`) et fiches de club (pays) reliées par
    identifiant. Un fichier illisible = rien n'est ajouté (jamais de valeur devinée)."""

    def __init__(self, sombres: Any = None, fiches: Iterable[Any] = ()) -> None:
        sombres = sombres if isinstance(sombres, dict) else {}
        self.logos: Dict[str, str] = {k: v for k, v in (sombres.get("logos") or {}).items() if v in ("inverse", "halo")}
        self.espn_dark: Set[str] = {str(x) for x in sombres.get("espn_dark") or []}
        self.francais: Set[str] = set()   # identifiants de fiche (sans préfixe) de clubs français prouvés
        for idx in fiches:
            for c in (idx or {}).get("clubs", []) if isinstance(idx, dict) else []:
                if isinstance(c, dict) and (c.get("francais") is True or str(c.get("code_pays") or "").upper() == "FRA"):
                    for k in ("id", "uefa_id"):
                        if c.get(k):
                            self.francais.add(str(c[k]))


def logo_sombre(url: str, hab: Habillage) -> Tuple[str, Optional[str]]:
    """(adresse à afficher, traitement) d'un logo de club sur fond sombre : même règle que `logoTraiter` d'index.html."""
    import logos_sombres
    cle = logos_sombres.cle_logo(url)
    if not cle:
        return url, None
    if cle.startswith("espn:") and cle[5:] in hab.espn_dark and not re.search(r"500-dark|500%2Fdark", url):
        url = re.sub(r"(teamlogos(?:/|%2F)soccer(?:/|%2F))500((?:/|%2F)\d+\.png)", r"\g<1>500-dark\2", url, flags=re.I)
    return url, hab.logos.get(cle)


def habiller(matchs: Iterable[Dict[str, Any]], hab: Habillage, logo_espn: bool = True) -> None:
    """Complète les équipes de CLUB des matchs (en place) : logo de l'identifiant ESPN prouvé quand le fichier n'en a pas (`logo_espn` : programme de
    la Coupe du monde des clubs / Coupe intercontinentale, compétitions internationales de clubs ; jamais pour les coupes nationales où ESPN n'a
    pas de logo pour les clubs amateurs), variante sombre, `fr` d'après la fiche liée."""
    for x in matchs:
        for cote in ("h", "a"):
            e = x.get(cote)
            if not isinstance(e, dict) or e.get("sel"):
                continue
            ids = [i[2:] for i in e.get("i", []) if i.startswith("c:")]
            if not e.get("l") and logo_espn:
                espn = sorted(i[5:] for i in ids if re.fullmatch(r"espn-\d+", i))
                if espn:
                    e["l"] = ESPN_LOGO_CLUB.format(espn[0])
            if e.get("l"):
                e["l"], lv = logo_sombre(e["l"], hab)
                if lv:
                    e["lv"] = lv
                else:
                    e.pop("lv", None)
            if not e.get("fr") and any(i in hab.francais for i in ids):
                e["fr"] = True


def _evaluer_logo(expr: str, relatif: str) -> Optional[str]:
    """Valeur d'une entrée de LOGO_COMP / LOGO_NAT d'index.html (ESPN_LOGO(n), ESPN_LOGO_CLAIR(n), WIKI_LOGO(w, h, f), chaîne)."""
    m = re.fullmatch(r"ESPN_LOGO\((\d+)\)", expr)
    if m:
        return f"https://a.espncdn.com/combiner/i?img=/i/leaguelogos/soccer/500-dark/{m.group(1)}.png&w=64&h=64"
    m = re.fullmatch(r"ESPN_LOGO_CLAIR\((\d+)\)", expr)
    if m:
        return f"https://a.espncdn.com/combiner/i?img=/i/leaguelogos/soccer/500/{m.group(1)}.png&w=64&h=64"
    m = re.fullmatch(r"WIKI_LOGO\('([^']*)', '([^']*)', '([^']*)'\)", expr)
    if m:
        w, h, f = m.groups()
        return f"https://upload.wikimedia.org/wikipedia/{w}/thumb/{h}/{f}/120px-{f}{'.png' if f.endswith('.svg') else ''}"
    m = re.fullmatch(r"'([^']*)'", expr)
    if m:
        v = m.group(1)
        return v if v.startswith("https://") else (relatif + v if re.match(r"^[\w./-]+$", v) else None)
    return None


def logos_de_la_page(chemin_html: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """({clé: URL absolue du logo}, {clé: code drapeau du pays}) lus dans index.html (LOGO_COMP, LOGO_NAT, DRAPEAU_LIGUE) : la page reste
    la source unique de ces tables. Page absente ou bloc introuvable : rien (les widgets n'affichent alors pas de logo)."""
    try:
        with open(chemin_html, encoding="utf-8") as f:
            texte = f.read()
    except OSError:
        return {}, {}

    def bloc(nom: str) -> str:
        i = texte.find(f"const {nom} = {{")
        if i < 0:
            return ""
        j = texte.find("};", i)
        corps = texte[i:j] if j > 0 else ""
        return re.sub(r"(?<=\s)//[^\n]*", "", corps)

    logos: Dict[str, str] = {}
    for nom in ("LOGO_NAT", "LOGO_COMP"):   # LOGO_COMP l'emporte (compétition internationale)
        for k, expr in re.findall(r"(\w+): (ESPN_LOGO_CLAIR\(\d+\)|ESPN_LOGO\(\d+\)|WIKI_LOGO\('[^']*', '[^']*', '[^']*'\)|'[^']*')", bloc(nom)):
            v = _evaluer_logo(expr, URL_COUPES)
            if v:
                logos[k] = v
    drapeaux = dict(re.findall(r"(\w+): \['([a-z-]+)', '[^']*'\]", bloc("DRAPEAU_LIGUE")))
    return logos, drapeaux


def habiller_competitions(connues: Dict[str, Dict[str, Any]], chemin_html: str) -> None:
    """`logo` (URL absolue de la page), `lv: "detour"` (image FIFA sur fond blanc, détourée par la page puis par le widget) et `f` (drapeau du
    pays d'une compétition nationale) des compétitions (en place)."""
    logos, drapeaux = logos_de_la_page(chemin_html)
    for k, c in connues.items():
        if k in logos:
            c["logo"] = logos[k]
            if FIFA_HOTE in logos[k]:
                c["lv"] = "detour"
        if k in drapeaux and c.get("famille") in ("ligue", "coupe"):
            c["f"] = drapeaux[k]


# ------------------------------------------------------------------------------
# Collecte par famille de fichiers
# ------------------------------------------------------------------------------
def _lignes(idx: Any) -> List[Dict[str, Any]]:
    return [l for l in idx if isinstance(l, dict) and isinstance(l.get("date"), str)] if isinstance(idx, list) else []


def _matchs_du_jour(day: Any, k: str) -> List[Dict[str, Any]]:
    return [m for m in (((day or {}).get("competitions") or {}).get(k) or {}).get("matches") or [] if isinstance(m, dict)]


def _deja_collecte(n: Dict[str, Any], collectes: Iterable[Dict[str, Any]]) -> bool:
    """Un match du programme (identifiant de la liste FIFA, `fifa-…`) est déjà dans un fichier de jour (identifiant ESPN) : même coup d'envoi
    et une équipe reconnue par un identifiant commun prouvé de chaque côté (ou inversée)."""
    def commun(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
        return bool(set(a.get("i", [])) & set(b.get("i", [])))
    for o in collectes:
        if o["d"] == n["d"] and ((commun(o["h"], n["h"]) and commun(o["a"], n["a"])) or (commun(o["h"], n["a"]) and commun(o["a"], n["h"]))):
            return True
    return False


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
        if n and n["id"] not in out and not _deja_collecte(n, out.values()):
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


def construire(donnees: Depot, coupes: Depot, maintenant: dt.datetime, precedent: Optional[Dict[str, Any]] = None,
               page: Optional[str] = None, avant_j: int = FENETRE_AVANT, apres_j: int = FENETRE_APRES) -> Dict[str, Any]:
    """Agenda complet. Une compétition dont une lecture est en PANNE garde ses matchs de l'agenda précédent (jamais une liste tronquée)."""
    auj = jour_paris(maintenant)
    du = (dt.date.fromisoformat(auj) - dt.timedelta(days=avant_j)).isoformat()
    au = (dt.date.fromisoformat(auj) + dt.timedelta(days=apres_j)).isoformat()
    connues = competitions_connues()
    ligues_idx, _ = donnees.lire("championnats/clubs/index.json")
    corr, _ = donnees.lire("internationales/fiches/clubs/correspondances.json")
    intl_idx, _ = donnees.lire("internationales/fiches/clubs/index.json")
    classes = classes_depuis_index(ligues_idx, corr, intl_idx)
    sombres, _ = donnees.lire("championnats/clubs/logos_sombres.json")
    coupes_idx_clubs, _ = coupes.lire("clubs/index.json")
    hab = Habillage(sombres, (ligues_idx, intl_idx, coupes_idx_clubs))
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

    for k, ms in matchs.items():
        habiller(ms, hab, logo_espn=connues.get(k, {}).get("famille") == "clubs")
    habiller_competitions(connues, page if page is not None else os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"))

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
    noter(liste, donnees)
    return {"version": VERSION, "maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), "du": du, "au": au,
            "competitions": dict(sorted(connues.items())),
            "matchs": liste}


def noter(matchs: List[Dict[str, Any]], donnees: Depot) -> None:
    """Sur un match terminé : `n` (note d'intérêt publiée, championnats/interet/) et `v` (résumé vidéo publié, championnats/videos/), en
    place. Fichier absent ou illisible : rien."""
    for k in sorted({x["k"] for x in matchs if x.get("s") == "F"}):
        notes, videos = ((donnees.lire(f"championnats/{d}/{k}.json")[0] or {}).get("matchs") or {} for d in ("interet", "videos"))
        for x in matchs:
            if x["k"] != k or x.get("s") != "F":
                continue
            v = notes.get(x["id"])
            if isinstance(v, list) and v and isinstance(v[0], (int, float)):
                x["n"] = v[0]
            if x["id"] in videos:
                x["v"] = True


def fenetre(large: Dict[str, Any], du: str, au: str) -> Dict[str, Any]:
    """Partie de l'agenda `large` entre deux jours de Paris : `agenda.json`."""
    return dict(large, du=du, au=au, matchs=[x for x in large["matchs"] if du <= jour_paris(_parse_utc(x["d"])) <= au])


def lire_jours(dossier: str) -> Dict[str, Dict[str, Any]]:
    """Fichiers de jour déjà écrits (matchs gardés si une source tombe en panne)."""
    res: Dict[str, Dict[str, Any]] = {}
    for nom in sorted(os.listdir(dossier)) if os.path.isdir(dossier) else []:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", nom):
            try:
                with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                    res[nom[:-5]] = json.load(f)
            except (OSError, ValueError):
                pass
    return res


def ecrire_jours(large: Dict[str, Any], dossier: str) -> int:
    """`agenda/jours/<date>.json` pour CHAQUE jour de la période, même vide (les widgets naviguent jour par jour) ; nombre de fichiers écrits."""
    par: Dict[str, List[Dict[str, Any]]] = {}
    for x in large["matchs"]:
        par.setdefault(jour_paris(_parse_utc(x["d"])), []).append(x)
    j, fin, n = dt.date.fromisoformat(large["du"]), dt.date.fromisoformat(large["au"]), 0
    while j <= fin:
        d = j.isoformat()
        n += ecrire({"version": VERSION, "maj": large["maj"], "du": d, "au": d, "matchs": par.get(d, [])}, os.path.join(dossier, d + ".json"))
        j += dt.timedelta(days=1)
    return n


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
    assert ag["version"] == 2 and ag["du"] == "2026-12-10" and ag["au"] == "2026-12-20", (ag["du"], ag["au"])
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
    # version 2 : PSG - Mamelodi Sundowns (Coupe intercontinentale) = DEUX logos de club (jamais de drapeau), variante sombre ESPN, PSG français
    sun = [x for x in par["ci"] if x["s"] == "A"][0]
    assert sun["h"]["l"] == "https://a.espncdn.com/i/teamlogos/soccer/500-dark/160.png" and sun["a"]["l"].endswith("/500-dark/7084.png"), sun
    assert sun["h"].get("fr") is True and "fr" not in sun["a"] and all("f" not in e and "sel" not in e for e in (sun["h"], sun["a"])), sun
    assert [x["st"] for x in par["ci"] if x["s"] == "F"] == ["knockout"] and "st" not in sun        # stage connu seulement quand la source le donne
    assert all(x["st"] == "league" for x in par["uel"] if x["s"] == "F")
    assert all(bool(t.get("fr")) == (t["n"] in ("Marseille", "Rennes")) for x in par["uel"] for t in (x["h"], x["a"]))   # adversaires étrangers : pas de `fr`
    assert all(t.get("fr") is True for x in par["fl1"] for t in (x["h"], x["a"])) and all("f" not in t for x in par["fl1"] for t in (x["h"], x["a"]))
    assert ag["competitions"]["fl1"]["logo"] == "https://camelbaggy.github.io/coupes-europe/img/logos/fl1.png" and ag["competitions"]["fl1"]["f"] == "fr"
    assert ag["competitions"]["ci"]["lv"] == "detour" and ag["competitions"]["ci"]["logo"].startswith("https://api.fifa.com/") and "lv" not in ag["competitions"]["ucl"]
    assert ag["competitions"]["ucl"]["logo"].startswith("https://a.espncdn.com/combiner/i?img=/i/leaguelogos/soccer/500-dark/2.png")
    # un match du programme déjà présent dans un fichier de jour (identifiant FIFA / ESPN) n'est pas listé deux fois
    ancien = {"id": "espn-1", "d": "2026-12-16T16:00Z", "h": {"i": ["c:espn-160"]}, "a": {"i": ["c:espn-7084"]}}
    assert _deja_collecte({"id": "fifa-2", "d": "2026-12-16T16:00Z", "h": {"i": ["c:espn-160", "c:fifa-1"]}, "a": {"i": ["c:espn-7084"]}}, [ancien])
    assert not _deja_collecte({"id": "fifa-2", "d": "2026-12-16T19:00Z", "h": {"i": ["c:espn-160"]}, "a": {"i": ["c:espn-7084"]}}, [ancien])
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
    # notes et résumés : seulement sur un match terminé
    class Faux:
        def lire(self, chemin):
            return ({"matchs": {"1": [7.5], "2": [6]}} if "interet" in chemin else {"matchs": {"1": ["yt"]}}), "ok"
    ms = [{"id": i, "k": "fl1", "s": s} for i, s in (("1", "F"), ("2", "A"), ("3", "F"))]
    noter(ms, Faux())
    assert ms[0]["n"] == 7.5 and ms[0]["v"] is True and all("n" not in x and "v" not in x for x in ms[1:]), ms
    # fichiers de jour : un par date de la période, même vide ; l'agenda en est une tranche
    large = {"maj": "x", "du": "2026-12-12", "au": "2026-12-14", "matchs": [{"id": "1", "d": "2026-12-12T23:30Z"}]}
    assert [x["id"] for x in fenetre(large, "2026-12-13", "2026-12-13")["matchs"]] == ["1"] and fenetre(large, "2026-12-14", "2026-12-14")["matchs"] == []
    with tempfile.TemporaryDirectory() as t:
        assert ecrire_jours(large, t) == 3 and ecrire_jours(large, t) == 0
        assert sorted(lire_jours(t)) == ["2026-12-12", "2026-12-13", "2026-12-14"] and lire_jours(t)["2026-12-13"]["matchs"][0]["id"] == "1"
    # veille
    mini = {"matchs": [{"d": "2026-12-15T20:00Z", "s": "A"}]}
    assert fenetre_active(mini, dt.datetime(2026, 12, 15, 19, 15, tzinfo=u)) is True      # dans l'heure avant le coup d'envoi
    assert fenetre_active(mini, dt.datetime(2026, 12, 15, 18, 0, tzinfo=u)) is False
    assert fenetre_active(mini, dt.datetime(2026, 12, 16, 0, 30, tzinfo=u)) is True       # résultat pas encore publié
    assert fenetre_active(mini, dt.datetime(2026, 12, 16, 1, 30, tzinfo=u)) is False
    assert fenetre_active({"matchs": [{"d": "2026-12-15T20:00Z", "s": "R"}]}, dt.datetime(2026, 12, 15, 20, 30, tzinfo=u)) is False   # reporté
    assert delai_min(mini, dt.datetime(2026, 12, 15, 20, 30, tzinfo=u)) == ACTIF_MIN and delai_min(mini, dt.datetime(2026, 12, 14, 8, tzinfo=u)) == REPOS_MIN
    assert delai_min(None, maintenant) == ACTIF_MIN
    # habillage : variante sombre ESPN, traitement « inverse » / « halo », fiche liée, sélection (drapeau, pas de logo de club)
    hab = Habillage({"logos": {"espn:111": "inverse", "espn:177": "halo", "espn:9": "autre"}, "espn_dark": ["111", "367"]},
                    [{"clubs": [{"id": "espn-9", "uefa_id": "999", "francais": True}, {"id": "espn-8", "code_pays": "ITA"}]}])
    assert hab.logos == {"espn:111": "inverse", "espn:177": "halo"}
    juv = "https://a.espncdn.com/i/teamlogos/soccer/500/111.png"
    assert logo_sombre(juv, hab) == (juv.replace("/500/", "/500-dark/"), "inverse")
    assert logo_sombre(juv.replace("/500/", "/500-dark/"), hab) == (juv.replace("/500/", "/500-dark/"), "inverse")     # idempotent
    assert logo_sombre("https://a.espncdn.com/i/teamlogos/soccer/500/177.png", hab) == ("https://a.espncdn.com/i/teamlogos/soccer/500/177.png", "halo")
    assert logo_sombre("https://exemple.org/x.png", hab) == ("https://exemple.org/x.png", None)
    e = [{"k": "ucl", "h": {"n": "Juve", "l": juv, "i": ["c:50139", "c:espn-111"]}, "a": {"n": "Fiche", "i": ["c:999", "c:espn-9"]}},
         {"k": "cdm", "h": {"n": "France", "sel": True, "f": "fr", "fr": True, "i": ["n:FRA"]}, "a": {"n": "Brésil", "sel": True, "f": "br", "i": ["n:BRA"]}}]
    habiller(e, hab)
    assert e[0]["h"]["lv"] == "inverse" and "/500-dark/" in e[0]["h"]["l"] and "fr" not in e[0]["h"]
    assert e[0]["a"]["fr"] is True and e[0]["a"]["l"] == "https://a.espncdn.com/i/teamlogos/soccer/500/9.png"      # fiche : français prouvé ; logo de l'identifiant ESPN
    assert "l" not in e[1]["h"] and "l" not in e[1]["a"] and e[1]["h"]["fr"] is True                                  # une sélection n'a jamais de logo de club
    n_sel = normaliser("euro", {"id": "1", "debut": "2026-12-16T19:00:00Z", "stage": "knockout", "home_team": {"country": "FRA", "name": "France", "flag": "fr"},
                                "away_team": {"country": "BRA", "name": "Brésil", "flag": "br"}}, False, True, c)
    assert n_sel["st"] == "knockout" and n_sel["h"] == {"n": "France", "sel": True, "f": "fr", "fr": True, "i": ["n:FRA"]} and "fr" not in n_sel["a"], n_sel
    n_club = normaliser("fl1", dict(m, home_team={"id": "espn-176", "name": "Marseille", "country": "FRA", "flag": "fr", "logo": "https://x/y.png"},
                                    away_team={"id": "espn-1", "name": "Etranger", "country": "ITA", "flag": "it", "is_french": False}), True, False, c)
    assert n_club["h"]["fr"] is True and n_club["h"]["l"] == "https://x/y.png" and "f" not in n_club["h"] and "fr" not in n_club["a"] and "st" not in n_club
    # logos de la page : LOGO_COMP / LOGO_NAT / DRAPEAU_LIGUE lus dans index.html (source unique), relatifs rendus absolus
    if os.path.exists(os.path.join(ici, "index.html")):
        lg, dr = logos_de_la_page(os.path.join(ici, "index.html"))
        assert lg["fl1"] == URL_COUPES + "img/logos/fl1.png" and lg["tdc"].endswith("120px-Logo_Troph%C3%A9e_des_Champions_-_2026.svg.png"), lg.get("tdc")
        assert lg["ucl"].endswith("500-dark/2.png&w=64&h=64") and lg["cnl"].endswith("soccer/500/2406.png&w=64&h=64") and lg["ofcpl"].endswith("OFC_Pro_League.png")
        assert lg["ci"] == "https://api.fifa.com/api/v3/picture/tournaments-sq-4/292989" and lg["cafcc"].startswith("https://www.cafonline.com/")
        assert dr["fl1"] == "fr" and dr["pl"] == "gb-eng" and dr["nor"] == "no" and len(lg) >= 30 and len(dr) >= 40, (len(lg), len(dr))
    assert logos_de_la_page("/inexistant/index.html") == ({}, {})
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
    auj = dt.date.fromisoformat(jour_paris(maintenant))
    du = (auj - dt.timedelta(days=FENETRE_AVANT)).isoformat()
    au = (auj + dt.timedelta(days=FENETRE_APRES)).isoformat()
    if a.sortie:
        # toute la saison d'un coup (depuis le 1er juillet), puis découpage : l'agenda (J-3..J+7) et un fichier par jour
        dossier_jours = os.path.join(os.path.dirname(os.path.abspath(a.sortie)), "jours")
        avant = {x["id"]: x for f in lire_jours(dossier_jours).values() for x in f.get("matchs", [])}
        avant.update({x["id"]: x for x in (precedent or {}).get("matchs", [])})
        debut = dt.date(auj.year if auj.month >= 7 else auj.year - 1, 7, 1)
        large = construire(donnees, coupes, maintenant, {"matchs": list(avant.values())},
                           avant_j=max(FENETRE_AVANT, (auj - debut).days), apres_j=APRES_SAISON)
        ag = fenetre(large, du, au)
    else:
        ag = construire(donnees, coupes, maintenant, precedent)
    n = len(ag["matchs"])
    print(f"[AGENDA] {n} match(s) du {ag['du']} au {ag['au']}, {len({x['k'] for x in ag['matchs']})} compétition(s), {donnees.erreurs + coupes.erreurs} lecture(s) en erreur")
    if a.sortie:
        ecrit = ecrire(ag, a.sortie)
        print(f"[AGENDA] {a.sortie} : {'écrit' if ecrit else 'inchangé'} ({os.path.getsize(a.sortie)} octets)")
        n_jours = ecrire_jours(large, dossier_jours)
        print(f"[AGENDA] {dossier_jours} : {large['du']} au {large['au']}, {len(large['matchs'])} match(s), {n_jours} fichier(s) écrit(s)")
        if os.path.isdir(a.donnees):
            agrege_matchs.ecrire(a.donnees)   # filet : reconstruit après deux collectes simultanées (rebase -X theirs)
    else:
        print(json.dumps(ag, ensure_ascii=False, separators=(",", ":"))[:2000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
