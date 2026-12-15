#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Historique des classements FINAUX des championnats (39 ligues : 13 UEFA D1 + 4 UEFA D2 + 10 Amériques + 12 Monde),
de l'origine à la dernière saison terminée.

Demande du propriétaire (25/11/2026) : « pour les saisons précédentes, seul l'historique du classement des clubs
m'intéresse » ; Wikipédia a une page par saison ; pages locales si la page FR ne suffit pas. Détail : docs/historique_classements.md.

Sources :
- saisons depuis 2002-03 : classement final ESPN (`site.api.espn.com/apis/v2/sports/soccer/<slug>/standings?season=<année de
  début>`), pénalités de points comprises (mesuré : Serie A 2005-06 = Inter 76 pts) ;
- ligues sans ESPN (`slug=None`, `fm_id` présent) depuis 2015 : repli FotMob (`fotmob_ligues.historique_classement`) ;
- saisons antérieures ou manquantes : tableau du classement final de la page Wikipédia FR de la saison (« Championnat de France
  de football 1933-1934 »…), modèle `{{Foot classement|…}}`, `{{Fußballtabelle/…}}`, `{{#invoke:Sports table|…}}`, tableau
  `wikitable` à en-têtes ou transclusion de modèle ; repli sur les pages LOCALES (EN, ES, IT, DE, PT, NL, TR, NO) quand la
  page FR n'a pas de tableau lisible.
Début de la série (championnat à poule unique, ou poules multiples si `autoriser_poules`) : Ligue 1 1933-34 (1932-33 = deux
poules + finale), première division anglaise 1888-89, Liga 1929, Serie A 1929-30, Bundesliga 1963-64, etc. Saisons sans
championnat officiel (guerres) : `SAISONS_ABSENTES`.

Contrôles déterministes (`controler`, rien n'est jamais corrigé ni inventé) : j = g + n + p pour chaque club ; somme des buts
marqués = somme des buts encaissés ; même nombre de matchs pour tous les clubs (sinon noté) ; points = g x V + n selon le barème
de l'époque (`points_victoire`) : un écart est CONSERVÉ tel que publié et listé (pénalité, bonus offensif français 1973-1976,
titre retiré…). Statut : `ok` / `ecarts_points` (structure saine, points publiés différents du barème pour certains clubs) /
`illisible` (aucun tableau, structure incohérente, plusieurs poules non autorisées) : une saison illisible n'a pas de lignes.

    python historique_classements.py --donnees DIR [--ligues fl1,pl] [--budget-min 40]
    python historique_classements.py --test
    python historique_classements.py --valider [--ligues …]   # recouvrement ESPN / Wikipédia 2002-2010 (réseau)
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple, Union

UA = "coupes-europe/1.0 (dashboard personnel ; https://github.com/Camelbaggy/coupes-europe)"
PAUSE_S = 2.2
LOT_TITRES = 12            # pages par requête MediaWiki
ESPN_DEPUIS = 2002         # première saison lue chez ESPN (2002-03)
ESPN = "https://site.api.espn.com/apis/v2/sports/soccer"

LIGUES: Dict[str, Dict[str, Any]] = {
    "fl1": {"slug": "fra.1", "nom": "Ligue 1", "debut": 1933, "fr": "Championnat de France de football {a}-{b}",
            "local": None, "v3": 1994},
    "pl": {"slug": "eng.1", "nom": "Premier League", "debut": 1888, "fr": "Championnat d'Angleterre de football {a}-{b}",
           "local": ("en", "{a}–{b2} Football League"), "v3": 1981},
    "liga": {"slug": "esp.1", "nom": "Liga", "debut": 1929, "fr": "Championnat d'Espagne de football {a}-{b}",
             "local": ("es", "Primera División de España {a}-{b2}"), "v3": 1995},
    "sa": {"slug": "ita.1", "nom": "Serie A", "debut": 1929, "fr": "Championnat d'Italie de football {a}-{b}",
           "local": ("it", "Serie A {a}-{b}"), "v3": 1994},
    "bl": {"slug": "ger.1", "nom": "Bundesliga", "debut": 1963, "fr": "Championnat d'Allemagne de football {a}-{b}",
           "local": ("de", "Fußball-Bundesliga {a}/{b2}"), "v3": 1995},
    # Ligue 2 (deuxième division, depuis 1933-34 ; décision du 26/11/2026). Saisons à plusieurs groupes : « illisible », jamais de
    # choix entre les poules. `fr` peut être une liste de modèles essayés dans l'ordre (titres_fr).
    "fl2": {"slug": "fra.2", "nom": "Ligue 2", "debut": 1933,
            "fr": "Championnat de France de football de deuxième division {a}-{b}",   # vérifié 1933-34 à 2026-27 (autres formes = redirections)
            "local": None, "v3": 1994},
    # Championnats secondaires (ESPN depuis 2002-03, Wikipédia FR + locale avant ; poules finales = illisible avant ESPN si multi-tableaux)
    "por": {"slug": "por.1", "nom": "Liga Portugal", "debut": 1934,
            "fr": "Championnat du Portugal de football {a}-{b}",
            "local": ("pt", "Primeira Liga de {a}–{b2}"), "v3": 1995},
    "ned": {"slug": "ned.1", "nom": "Eredivisie", "debut": 1956,
            "fr": "Championnat des Pays-Bas de football {a}-{b}",
            "local": ("nl", "Eredivisie {a}/{b2}"), "v3": 1995},
    "bel": {"slug": "bel.1", "nom": "Pro League", "debut": 1895,
            "fr": "Championnat de Belgique de football {a}-{b}",
            "local": ("nl", "Eerste klasse {a}-{b} (voetbal België)"), "v3": 1995},
    "tur": {"slug": "tur.1", "nom": "Süper Lig", "debut": 1959,
            "fr": "Championnat de Turquie de football {a}-{b}",
            "local": ("tr", "{a}-{b2} Türkiye 1. Futbol Ligi"), "v3": 1987},
    "aut": {"slug": "aut.1", "nom": "Bundesliga autrichienne", "debut": 1974,
            "fr": "Championnat d'Autriche de football {a}-{b}",
            "local": ("de", "Österreichische Fußballmeisterschaft {a}/{b2}"), "v3": 1995},
    "gre": {"slug": "gre.1", "nom": "Super League grecque", "debut": 1959,
            "fr": "Championnat de Grèce de football {a}-{b}",
            "local": ("en", "{a}–{b2} Alpha Ethniki"), "v3": 1992},
    "nor": {"slug": "nor.1", "nom": "Eliteserien", "debut": 1963, "annee_civile": True,
            "fr": "Championnat de Norvège de football {a}",
            "local": ("no", "Tippeligaen {a}"), "v3": 1987},
    # 15/12/2026 : 5 premières divisions secondaires. `debut` et `v3` mesurés sur pages réelles le 15/12/2026 (statut `ok` du contrôle
    # J = V+N+D, points, buts marqués = encaissés) ; une saison illisible reste « à reprendre », jamais devinée.
    # Danemark : FR illisible en 1995 (source), page EN « Danish Superliga » lisible dès 1995-96 (3 points) ; 1991-1994 = tableaux à 10 clubs en poules, écartés.
    "den": {"slug": "den.1", "nom": "Superliga", "debut": 1995, "autoriser_poules": True,
            "fr": "Championnat du Danemark de football {a}-{b}",
            "local": ("en", "{a}–{b2} Danish Superliga"), "v3": 1995},
    # Tchéquie : FR lisible dès 1993-94 (2 points), 1994-95 illisible côté FR (EN lisible à 3 points) ; la victoire à 3 points est constatée dès 1994-95
    "cze": {"slug": None, "fm_id": 122, "nom": "Chance Liga", "debut": 1993, "autoriser_poules": True,
            "fr": "Championnat de Tchéquie de football {a}-{b}",
            "local": ("en", "{a}–{b2} Czech First League"), "v3": 1994},
    # Pologne : titre FR {a}-{b} existant dès 1995-96 (tableau illisible avant 2008, souvent sans tableau) ; page EN « Ekstraklasa » lisible et à 3 points
    # dès 1995-96 (1993-94 : écarts de points dans les deux hypothèses, donc écartée)
    "pol": {"slug": None, "fm_id": 196, "nom": "Ekstraklasa", "debut": 1995,
            "fr": "Championnat de Pologne de football {a}-{b}",
            "local": ("en", "{a}–{b2} Ekstraklasa"), "v3": 1995},
    # Suisse : pages FR 1980-2004 sans tableau lisible (2005+ lisibles), page EN « Swiss Super League » lisible dès 2003-04 (avant : « Nationalliga A »,
    # titre non géré) ; `v3` = début de la plage lue (3 points constatés sur toute la plage)
    "sui": {"slug": None, "fm_id": 69, "nom": "Super League", "debut": 2003, "autoriser_poules": True,
            "fr": "Championnat de Suisse de football {a}-{b}",
            "local": ("en", "{a}–{b2} Swiss Super League"), "v3": 2003},
    # Chypre : FR lisible depuis 1934-35 (8 clubs) ; 2 points jusqu'en 1988-89, 3 points constatés dès 1991-92 (1989-90 illisible, 1990-91 en écart) ;
    # 1940-41 sans tableau, 1941-42 à 1943-44 sans page FR : ces saisons restent « à reprendre »
    "cyp": {"slug": None, "fm_id": 136, "nom": "First Division", "debut": 1934, "autoriser_poules": True,
            "fr": "Championnat de Chypre de football {a}-{b}",
            "local": ("en", "{a}–{b2} Cypriot First Division"), "v3": 1991},
    # Ligue 3 (ex-National, 15/12/2026) : première saison 1993-94 ; pages FR « Championnat de France de football de troisième division AAAA-AAAA » (mesuré le 15/12/2026 :
    # 18 à 20 clubs, 2 points la victoire jusqu'en 1994-95, 3 points dès 1995-96 ; un tiers des saisons seulement a un tableau lisible par le parseur strict, les autres
    # restent « à reprendre » : 1993, 2001-04, 2006-15, 2017-19, 2021-25 au 15/12/2026)
    "fl3": {"slug": None, "fm_id": 8970, "nom": "Ligue 3", "debut": 1993,
            "fr": "Championnat de France de football de troisième division {a}-{b}",
            "local": None, "v3": 1995},
    # 4 D2 UEFA
    "eng2": {"slug": "eng.2", "nom": "Championship", "debut": 1892,
             "fr": "Championnat d'Angleterre de football de deuxième division {a}-{b}",
             "local": ("en", "{a}–{b2} Football League"), "v3": 1981},
    "bl2": {"slug": "ger.2", "nom": "2. Bundesliga", "debut": 1974, "autoriser_poules": True,
            "fr": "Championnat d'Allemagne de football de deuxième division {a}-{b}",
            "local": [("en", "{a}–{b2} 2. Bundesliga"), ("de", "2. Fußball-Bundesliga {a}/{b2}")], "v3": 1995},
    "sb": {"slug": "ita.2", "nom": "Serie B", "debut": 1929,
           "fr": "Championnat d'Italie de football de deuxième division {a}-{b}",
           "local": [("it", "Serie B {a}-{b}"), ("en", "{a}–{b2} Serie B")], "v3": 1994},
    "ll2": {"slug": "esp.2", "nom": "LaLiga 2", "debut": 1929, "autoriser_poules": True,
            "fr": "Championnat d'Espagne de football de deuxième division {a}-{b}",
            "local": [("en", "{a}–{b2} Segunda División"), ("es", "Segunda División de España {a}-{b2}")], "v3": 1995},
    # 5 CONMEBOL
    "bra": {"slug": "bra.1", "nom": "Brasileirão Série A", "debut": 1971, "annee_civile": True, "autoriser_poules": True,
            "fr": "Championnat du Brésil de football {a}",
            "local": ("en", "{a} Campeonato Brasileiro Série A"), "v3": 1995},
    "arg": {"slug": "arg.1", "nom": "Liga Profesional", "debut": 1931, "annee_civile": True, "autoriser_poules": True,
            "fr": ["Championnat d'Argentine de football {a}", "Championnat d'Argentine de football {a}-{b}"],
            "local": ("en", ["{a} Argentine Primera División", "{a}–{b2} Argentine Primera División",
                             "{a}–{b2} Argentine Primera División season", "{a}–{b2} Superliga Argentina",
                             "{a} AFA Liga Profesional de Fútbol"]), "v3": 1995},
    "col": {"slug": "col.1", "nom": "Categoría Primera A", "debut": 1948, "annee_civile": True, "autoriser_poules": True,
            "fr": "Championnat de Colombie de football {a}",
            "local": ("en", "{a} Categoría Primera A season"), "v3": 1995},
    "ecu": {"slug": "ecu.1", "nom": "LigaPro", "debut": 1957, "annee_civile": True, "autoriser_poules": True,
            "fr": "Championnat d'Équateur de football {a}",
            "local": ("en", ["{a} Ecuadorian Serie A", "{a} LigaPro Serie A"]), "v3": 1995},
    "uru": {"slug": "uru.1", "nom": "Liga AUF Uruguaya", "debut": 1932, "annee_civile": True, "autoriser_poules": True,
            "fr": ["Championnat d'Uruguay de football {a}", "Championnat d'Uruguay de football {a}-{b}"],
            "local": ("en", ["{a} Campeonato Uruguayo Primera División", "{a}–{b2} Campeonato Uruguayo Primera División",
                             "{a} Uruguayan Primera División"]), "v3": 1995},
    # 5 CONCACAF
    "mex": {"slug": "mex.1", "nom": "Liga MX", "debut": 1943, "autoriser_poules": True,
            "fr": "Championnat du Mexique de football {a}-{b}",
            "local": ("en", ["{a}–{b2} Liga MX season", "{a}–{b2} Mexican Primera División season"]), "v3": 1995},
    "mls": {"slug": "usa.1", "nom": "MLS", "debut": 1996, "annee_civile": True, "autoriser_poules": True,
            "fr": "Major League Soccer {a}",
            "local": ("en", "{a} Major League Soccer season"), "v3": 1996},
    "crc": {"slug": "crc.1", "nom": "Primera División", "debut": 1921, "autoriser_poules": True,
            "fr": ["Championnat du Costa Rica de football {a}-{b}", "Championnat du Costa Rica de football {a}"],
            "local": [("en", "{a}–{b2} Liga FPD"), ("en", "{a}–{b2} Costa Rican Primera División season"),
                      ("es", "Campeonato de Fútbol de Costa Rica {a}")], "v3": 1995},
    "hon": {"slug": "hon.1", "nom": "Liga Nacional", "debut": 1965, "autoriser_poules": True,
            "fr": "Championnat du Honduras de football {a}-{b}",
            "local": ("en", "{a}–{b2} Honduran Liga Nacional"), "v3": 1994},
    "gua": {"slug": "gua.1", "nom": "Liga Nacional", "debut": 1942, "autoriser_poules": True,
            "fr": "Championnat du Guatemala de football {a}-{b}",
            "local": ("en", ["{a}–{b2} Liga Guate", "{a}–{b2} Liga Nacional de Guatemala"]), "v3": 1995},
    # 5 CAF
    "egy": {"slug": None, "fm_id": 519, "nom": "Premier League", "debut": 1948, "autoriser_poules": True,
            "fr": "Championnat d'Égypte de football {a}-{b}",
            "local": ("en", "{a}–{b2} Egyptian Premier League"), "v3": 1994},
    "mar": {"slug": None, "fm_id": 530, "nom": "Botola Pro", "debut": 1956, "autoriser_poules": True,
            "fr": "Championnat du Maroc de football {a}-{b}",
            "local": ("en", "{a}–{b2} Botola"), "v3": 1995},
    "alg": {"slug": None, "fm_id": 516, "nom": "Ligue 1", "debut": 1962, "autoriser_poules": True,
            "fr": "Championnat d'Algérie de football {a}-{b}",
            "local": ("en", ["{a}–{b2} Algerian Ligue Professionnelle 1", "{a}–{b2} Algerian Championnat National"]),
            "v3": 1995},
    "rsa": {"slug": "rsa.1", "nom": "Premiership", "debut": 1996,
            "fr": "Championnat d'Afrique du Sud de football {a}-{b}",
            "local": ("en", ["{a}–{b2} South African Premiership", "{a}–{b2} Premier Soccer League"]), "v3": 1995},
    "tun": {"slug": None, "fm_id": 544, "nom": "Ligue 1", "debut": 1955, "autoriser_poules": True,
            "fr": "Championnat de Tunisie de football {a}-{b}",
            "local": ("en", "{a}–{b2} Tunisian Ligue Professionnelle 1"), "v3": 1995},
    # 5 AFC
    "ksa": {"slug": "ksa.1", "nom": "Saudi Pro League", "debut": 1974,
            "fr": "Championnat d'Arabie saoudite de football {a}-{b}",
            "local": ("en", ["{a}–{b2} Saudi Pro League", "{a}–{b2} Saudi Premier League"]), "v3": 1993},
    "jpn": {"slug": "jpn.1", "nom": "J1 League", "debut": 1993, "annee_civile_jusqua": 2025, "autoriser_poules": True,
            "fr": "Championnat du Japon de football {a}",
            "local": ("en", ["{a} J1 League", "{a} J.League Division 1", "{a} J.League"]), "v3": 2003},
    "kor": {"slug": None, "fm_id": 9080, "nom": "K League 1", "debut": 1983, "annee_civile": True, "autoriser_poules": True,
            "fr": "Championnat de Corée du Sud de football {a}",
            "local": ("en", ["{a} K League 1", "{a} K League Classic", "{a} K League"]), "v3": 1994},
    "uae": {"slug": None, "fm_id": 538, "nom": "UAE Pro League", "debut": 1973,
            "fr": "Championnat des Émirats arabes unis de football {a}-{b}",
            "local": ("en", ["{a}–{b2} UAE Pro League", "{a}–{b2} UAE Football League"]), "v3": 1995},
    "qat": {"slug": None, "fm_id": 535, "nom": "Qatar Stars League", "debut": 1972, "sections_mode": "toutes",
            "fr": "Championnat du Qatar de football {a}-{b}",
            "local": ("en", "{a}–{b2} Qatar Stars League"), "v3": 1995},
    # 2 OFC
    "ofcpl": {"slug": None, "fm_id": 11527, "nom": "OFC Pro League", "debut": 2026, "annee_civile": True,
              "autoriser_poules": True,
              "fr": "Ligue professionnelle de l'OFC {a}",
              "local": ("en", "{a} OFC Professional League"), "v3": 2026},
    "nzl": {"slug": None, "fm_id": 8870, "nom": "National League", "debut": 2004, "annee_civile": True,
            "autoriser_poules": True,
            "fr": ["Championnat de Nouvelle-Zélande de football {a}", "Championnat de Nouvelle-Zélande de football {a}-{b}"],
            "local": ("en", ["{a} New Zealand National League", "{a}–{b2} New Zealand Football Championship"]), "v3": 1983},
}


def titres_fr(ligue: str, a: int) -> List[str]:
    """Titres candidats de la page FR d'une saison, dans l'ordre d'essai."""
    if ligue == "liga" and a == 1929:
        return ["Championnat d'Espagne de football 1929"]
    if ligue == "ll2" and a == 1929:
        return ["Championnat d'Espagne de football de deuxième division 1929"]
    modeles = LIGUES[ligue]["fr"]
    return [m.format(a=a, b=a + 1) for m in (modeles if isinstance(modeles, list) else [modeles])]


def titres_locaux(ligue: str, a: int) -> List[Tuple[str, str]]:
    """Couples (langue, titre) candidats de la page locale d'une saison, dans l'ordre d'essai."""
    loc = LIGUES[ligue]["local"]
    if not loc:
        return []
    b2 = str(a + 1)[2:] if str(a + 1)[:2] == str(a)[:2] else str(a + 1)
    fmt = lambda m: m.format(a=a, b=a + 1, b2=b2)  # noqa: E731
    if ligue == "pl":
        if a >= 2007:
            return [("en", fmt("{a}–{b2} Premier League"))]
        if a >= 1992:
            return [("en", fmt("{a}–{b2} FA Premier League"))]
        return [("en", fmt("{a}–{b2} Football League"))]
    if ligue == "liga" and a == 1929:
        return [("es", "Primera División de España 1929")]
    if ligue == "por" and a < 1999:
        return [("pt", fmt("Primeira Divisão de {a}–{b2}"))]
    if ligue == "tur" and a >= 2001:
        return [("tr", fmt("{a}-{b2} Süper Lig"))]
    if ligue == "nor":
        if a >= 2017:
            return [("no", fmt("Eliteserien i fotball for menn {a}"))]
        if a < 1991:
            return [("no", fmt("1. divisjon fotball for menn {a}"))]
        return [("no", fmt("Tippeligaen {a}"))]
    if ligue == "eng2":
        if a < 2004:
            return [("en", fmt("{a}–{b2} Football League"))]
        if a <= 2015:
            return [("en", fmt("{a}–{b2} Football League Championship"))]
        return [("en", fmt("{a}–{b2} EFL Championship"))]
    if ligue == "ll2" and a == 1929:
        return [("en", "1929 Segunda División"), ("es", "Segunda División de España 1929")]
    if ligue == "col":
        if a < 1991:
            return [("en", fmt("{a} Campeonato Profesional"))]
        if a <= 2019:
            return [("en", fmt("{a} Categoría Primera A season"))]
        return [("en", fmt("{a} Liga DIMAYOR")), ("en", fmt("{a} Categoría Primera A season"))]
    if ligue == "ecu":
        if a < 2018:
            return [("en", fmt("{a} Campeonato Ecuatoriano de Fútbol Serie A"))]
        return [("en", fmt("{a} Ecuadorian Serie A")), ("en", fmt("{a} LigaPro Serie A"))]
    if isinstance(loc, list):
        return [(lang, fmt(m)) for lang, m in loc]
    lang, modeles = loc
    return [(lang, fmt(m)) for m in (modeles if isinstance(modeles, list) else [modeles])]


def titre_local(ligue: str, a: int) -> Tuple[str, str]:
    """(langue, titre) principal de la page locale d'une saison."""
    return titres_locaux(ligue, a)[0]


# Saisons sans championnat national officiel (année de début) : rien n'est demandé ni écrit
SAISONS_ABSENTES = {
    "fl1": set(range(1939, 1945)),                          # championnats de guerre, non officiels
    "pl": set(range(1915, 1919)) | set(range(1939, 1946)),  # Première et Seconde Guerres mondiales
    "liga": set(range(1936, 1939)),                         # guerre civile
    "sa": {1943, 1944},                                     # 1943-44 Campionato Alta Italia (non officiel), 1944-45 aucun
    "bl": set(),
    "fl2": set(range(1939, 1945)),                          # comme la première division
    "por": set(),
    "ned": set(),
    "bel": set(range(1914, 1919)) | {1939, 1940, 1944},
    "tur": set(),
    "aut": set(),
    "gre": set(),
    "nor": set(),
    "den": set(), "cze": set(), "pol": set(), "sui": set(), "cyp": set(), "fl3": set(),
    "eng2": set(range(1915, 1919)) | set(range(1939, 1946)),
    "bl2": set(),
    "sb": {1943, 1944},
    "ll2": set(range(1936, 1939)),
    "bra": set(),
    "arg": set(),
    "col": set(),
    "ecu": set(),
    "uru": set(),
    "mex": set(),
    "mls": set(),
    "crc": set(),
    "hon": set(),
    "gua": set(),
    "egy": set(),
    "mar": set(),
    "alg": set(),
    "rsa": set(),
    "tun": set(),
    "ksa": set(),
    "jpn": set(),
    "kor": set(),
    "uae": set(),
    "qat": set(),
    "ofcpl": set(),
    "nzl": set(),
}


def libelle(annee: int, ligue: str = "") -> str:
    """« 1933-34 » ; la Liga 1929 et les championnats sur l'année civile utilisent l'année simple."""
    cfg = LIGUES.get(ligue, {}) if ligue else {}
    jusqua = cfg.get("annee_civile_jusqua")
    if (ligue == "liga" and annee == 1929) or cfg.get("annee_civile") or (jusqua and annee <= jusqua):
        return str(annee)
    return f"{annee}-{str(annee + 1)[2:]}"


def saisons(ligue: str, derniere: int) -> List[int]:
    return [a for a in range(LIGUES[ligue]["debut"], derniere + 1) if a not in SAISONS_ABSENTES.get(ligue, set())]


def points_victoire(ligue: str, annee: int) -> int:
    return 3 if annee >= LIGUES[ligue]["v3"] else 2


def derniere_saison_terminee(aujourdhui: Optional[dt.date] = None, ligue: str = "") -> int:
    """Année de début de la dernière saison terminée (juillet -> juin, ou année civile - 1)."""
    d = aujourdhui or dt.date.today()
    cfg = LIGUES.get(ligue, {}) if ligue else {}
    if cfg.get("annee_civile"):
        return d.year - 1
    jusqua = cfg.get("annee_civile_jusqua")
    if jusqua and d < dt.date(jusqua + 2, 7, 1):
        return min(d.year - 1, jusqua)
    courante = d.year if d.month >= 7 else d.year - 1
    return courante - 1


# ------------------------------------------------------------------------------
# Contrôles (purs)
# ------------------------------------------------------------------------------
def controler(rows: List[Dict[str, Any]], v: int) -> Tuple[str, Dict[str, Any]]:
    """(statut, contrôles). Statut `illisible` si la structure est incohérente (aucune valeur n'est alors gardée)."""
    c: Dict[str, Any] = {"clubs": len(rows), "points_victoire": v}
    if len(rows) < 6:
        return "illisible", {**c, "erreur": "moins de 6 clubs"}
    faux_j = [r["club"] for r in rows if r["j"] != r["g"] + r["n"] + r["p"]]
    if faux_j:
        return "illisible", {**c, "erreur": f"j != g+n+p : {faux_j[:5]}"}
    bp, bc = sum(r["bp"] for r in rows), sum(r["bc"] for r in rows)
    c["buts"] = bp
    if bp != bc:
        return "illisible", {**c, "erreur": f"buts marqués {bp} != buts encaissés {bc}"}
    js = sorted({r["j"] for r in rows})
    if len(js) > 1:
        c["matchs_inegaux"] = js
    rangs = [r["rang"] for r in rows]
    if rangs != sorted(rangs):
        return "illisible", {**c, "erreur": "rangs non croissants"}
    ecarts = [{"club": r["club"], "publie": r["pts"], "bareme": r["g"] * v + r["n"]}
              for r in rows if r["pts"] != r["g"] * v + r["n"]]
    if ecarts:
        c["ecarts_points"] = ecarts
        return "ecarts_points", c
    return "ok", c


# ------------------------------------------------------------------------------
# Analyse du wikitexte
# ------------------------------------------------------------------------------
_REF = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", re.S)
_LIEN = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
_NUM = re.compile(r"^[+−–-]?\d+$")


def _cellules(corps: str) -> List[str]:
    """Cellules séparées par | hors des liens [[…]] et des modèles imbriqués {{…}}."""
    out, cur, prof, i = [], "", 0, 0
    while i < len(corps):
        d = corps[i:i + 2]
        if d in ("[[", "{{", "]]", "}}"):
            prof += 1 if d in ("[[", "{{") else -1
            cur += d
            i += 2
            continue
        if corps[i] == "|" and prof == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += corps[i]
        i += 1
    out.append(cur.strip())
    return out


def _cellules_ligne(l: str) -> List[str]:
    """Découpe une ligne de wikitable sur « || » hors des liens et des modèles."""
    out, cur, prof, i = [], "", 0, 0
    while i < len(l):
        d = l[i:i + 2]
        if d == "||" and prof == 0:
            out.append(cur)
            cur = ""
            i += 2
            continue
        if d in ("[[", "{{", "]]", "}}"):
            prof += 1 if d in ("[[", "{{") else -1
            cur += d
            i += 2
            continue
        cur += l[i]
        i += 1
    out.append(cur)
    return out


def _nettoyer_titre_poule(s: str) -> str:
    """Nettoie un titre de section Wikipédia ou une légende `|+` pour nommer une poule."""
    s = _REF.sub("", s or "")
    s = re.sub(r"\[\[(?:[^\]|]+\|)?([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\{\{[^}]*\}\}|'''?|<[^>]+>", "", s)
    return " ".join(s.split()).strip()


def _titre_section_avant(w: str, pos: int) -> str:
    """Retourne le titre de section Wikipédia (`== ... ==`) immédiatement au-dessus de `pos`."""
    titres = list(re.finditer(r"^(={2,})\s*(.+?)\s*\1\s*$", w[:pos], re.M))
    return _nettoyer_titre_poule(titres[-1].group(2)) if titres else ""


def sections_mode_pour(ligue: str, annee: int) -> str:
    """Mode de filtrage des sections `Sports table` pour une ligue et une saison données."""
    if ligue == "eng2":
        return "d2" if annee < 1992 else "toutes"
    cfg = LIGUES.get(ligue) or {}
    if cfg.get("sections_mode"):
        return str(cfg["sections_mode"])
    if cfg.get("autoriser_poules"):
        return "toutes"
    return "d1"


def _tables_fussballtabelle_sections(w: str) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """Variante de `tables_fussballtabelle` retournant `[(titre_section, rows), ...]`."""
    w = _REF.sub("", w)
    blocs: List[Tuple[int, List[Dict[str, Any]]]] = []
    cur: Optional[List[Dict[str, Any]]] = None
    for m in re.finditer(r"\{\{\s*Fußballtabelle/(Kopf|Zeile|Ende)", w):
        kind = m.group(1)
        if kind == "Kopf":
            cur = []
            blocs.append((m.start(), cur))
            continue
        if kind == "Ende":
            cur = None
            continue
        if cur is None:
            cur = []
            blocs.append((m.start(), cur))
        i, prof, j = m.start(), 0, m.start()
        while j < len(w):
            if w.startswith("{{", j):
                prof += 1
                j += 2
            elif w.startswith("}}", j):
                prof -= 1
                j += 2
                if prof == 0:
                    break
            else:
                j += 1
        params = {}
        for c in _cellules(w[i + 2:j - 2])[1:]:
            if "=" in c:
                k, v = c.split("=", 1)
                params[k.strip()] = v.strip()
        nums = {k: _nombre(params.get(k, "")) for k in ("Rang", "S", "U", "N", "ET", "GT")}
        sp = _nombre(params.get("Siegpunkte", ""))
        if any(v is None for v in nums.values()) or not sp or not params.get("Verein"):
            continue
        abzug = _nombre(params.get("Abzug", "")) or 0
        nom, cible, mention = _club(params["Verein"])
        r = {"rang": nums["Rang"], "club": nom, "pts": nums["S"] * sp + nums["U"] - abzug,
             "j": nums["S"] + nums["U"] + nums["N"], "g": nums["S"], "n": nums["U"], "p": nums["N"],
             "bp": nums["ET"], "bc": nums["GT"], "pts_calcule": True}
        if abzug:
            r["penalite"] = abzug
        if cible:
            r["club_wiki"] = cible
        mention = re.sub(r"\(\d\)", "", mention).strip()
        if mention:
            r["mention"] = mention
        cur.append(r)
    return [(_titre_section_avant(w, pos), b) for pos, b in blocs if b]


def tables_fussballtabelle(w: str) -> List[List[Dict[str, Any]]]:
    """Modèle allemand `{{Fußballtabelle/Zeile|Rang=|S=|U=|N=|ET=|GT=|Siegpunkte=|Abzug=|Verein=}}`. La page ne publie
    pas les points : le modèle les AFFICHE en calculant S x Siegpunkte + U - Abzug ; on refait ce même calcul (ligne
    marquée `pts_calcule`) et `Abzug` (points retirés) est gardé en `penalite`."""
    return [b for _, b in _tables_fussballtabelle_sections(w)]


# Module Lua « Sports table » (EN) / « Football table » (ES) : paramètres nommés par code d'équipe.
_ST_CLES = {
    "g": ("win", "ganados"), "n": ("draw", "empates"), "p": ("loss", "perdidos"),
    "bp": ("gf",), "bc": ("ga", "gc"), "nom": ("name", "nombre"),
    "ajust": ("adjust_points", "ajustar_puntos", "ajuste_puntos", "startpoints", "puntos_iniciales"),
}
_ST_V = ("winpoints", "puntos_ganado", "puntos_victoria")
_ST_N = ("drawpoints", "puntos_empate")


def tables_sports_table_sections(w: str, sections_mode: str = "d1") -> List[Tuple[str, List[Dict[str, Any]]]]:
    """Variante de `tables_sports_table` retournant `[(nom_section, rows), ...]` avec filtrage selon `sections_mode`."""
    w = re.sub(r"<!--.*?-->", "", w, flags=re.S)
    w = _REF.sub("", w)
    out: List[Tuple[str, List[Dict[str, Any]]]] = []
    for m in re.finditer(r"\{\{\s*#invoke:\s*(?:[Ss]ports|[Ff]ootball) table\s*\|", w):
        i, prof, j = m.start(), 0, m.start()
        while j < len(w):
            if w.startswith("{{", j):
                prof += 1
                j += 2
            elif w.startswith("}}", j):
                prof -= 1
                j += 2
                if prof == 0:
                    break
            else:
                j += 1
        params: Dict[str, str] = {}
        for c in _cellules(w[i + 2:j - 2])[2:]:
            if "=" in c:
                k, v = c.split("=", 1)
                params[k.strip()] = v.strip()
        section = params.get("section", "")
        sl = section.lower()
        if sections_mode == "d1":
            if section and "first division" not in sl and "primera" not in sl:
                continue
        elif sections_mode == "d2":
            if section and (
                any(bad in sl for bad in ("first division", "third division", "fourth division", "premier league"))
                or not any(ok in sl for ok in ("second division", "championship", "segunda", "serie b", "2. bundesliga"))
            ):
                continue
        elif sections_mode == "toutes":
            if section and any(bad in sl for bad in ("third division", "fourth division")):
                continue
        if (params.get("style") or params.get("estilo") or "WDL").upper() not in ("WDL", "FOOTBALL", ""):
            continue
        if any(k.startswith(("hth_", "result_", "match_")) for k in params) and not any(k.startswith(("win_", "ganados_")) for k in params):
            continue
        ordre = [x.strip() for x in params.get("team_order", "").split(",") if x.strip()]
        if not ordre:
            n = 1
            while params.get(f"team{n}") or params.get(f"equipo{n}"):
                ordre.append((params.get(f"team{n}") or params.get(f"equipo{n}")).strip())
                n += 1
        if not ordre:   # codes numériques « nombre_1 … nombre_20 » sans ordre explicite : le numéro est le rang
            nums = sorted(int(k.split("_")[-1]) for k in params if re.match(r"^(?:name|nombre)_\d+$", k))
            if nums and nums == list(range(1, len(nums) + 1)):
                ordre = [str(x) for x in nums]
        vp = next((_nombre(params[k]) for k in _ST_V if k in params), 3)
        np_ = next((_nombre(params[k]) for k in _ST_N if k in params), 1)
        if not ordre or vp is None or np_ is None:
            continue
        connus = {f"{p}_" for t in _ST_CLES.values() for p in t} | {"status_", "result", "col_", "text_", "note_", "estado_",
                                                                     "color_", "texto_", "nota_", "resultado", "hth_", "dq_"}
        douteux = [k for k in params if re.search(r"(?i)point|punt", k) and k not in _ST_V + _ST_N
                   and not k.startswith(_ST_CLES["ajust"])]
        if douteux:
            continue
        rows, ok = [], True
        for rang, code in enumerate(ordre, 1):
            def val(champ: str) -> Optional[int]:
                for p in _ST_CLES[champ]:
                    if f"{p}_{code}" in params:
                        return _nombre(params[f"{p}_{code}"])
                return None
            g, n_, p_, bp, bc = val("g"), val("n"), val("p"), val("bp"), val("bc")
            nom_brut = next((params[f"{p}_{code}"] for p in _ST_CLES["nom"] if f"{p}_{code}" in params), "")
            if None in (g, n_, p_, bp, bc) or not nom_brut:
                ok = False
                break
            aj = 0
            for p in _ST_CLES["ajust"]:
                if f"{p}_{code}" in params:
                    v = _nombre(params[f"{p}_{code}"])
                    if v is None:
                        ok = False
                    aj += v or 0
            nom, cible, mention = _club(nom_brut)
            r = {"rang": rang, "club": nom, "pts": g * vp + n_ * np_ + aj, "j": g + n_ + p_, "g": g, "n": n_, "p": p_,
                 "bp": bp, "bc": bc, "pts_calcule": True}
            if aj:
                r["penalite"] = -aj
            if cible:
                r["club_wiki"] = cible
            if mention:
                r["mention"] = mention
            rows.append(r)
        if ok and rows:
            nom_sec = _nettoyer_titre_poule(section) or _titre_section_avant(w, i)
            out.append((nom_sec, rows))
    return out


def tables_sports_table(w: str, sections_mode: str = "d1") -> List[List[Dict[str, Any]]]:
    """`{{#invoke:Sports table|main|style=WDL|team_order=…|win_ARS=…|draw_ARS=…|loss_ARS=…|gf_ARS=…|ga_ARS=…|name_ARS=…}}` (EN)
    et `{{#invoke:Football table|main|equipo1=…|ganados_X=…|empates_X=…|perdidos_X=…|gf_X=…|gc_X=…|nombre_X=…}}` (ES). La page ne
    publie pas les points : le module les AFFICHE en calculant V x victoires + nuls (+ ajustement publié) ; on refait ce calcul
    (`pts_calcule`). Un paramètre de points par équipe inconnu = tableau refusé (on ne devine pas son effet). `sections_mode`
    contrôle le filtrage des sections (`d1`, `d2`, `toutes`)."""
    return [rows for _, rows in tables_sports_table_sections(w, sections_mode=sections_mode)]


def _club(cellule: str) -> Tuple[str, str, str]:
    """(nom affiché, cible du lien, mentions) d'une cellule de club ; mentions = texte hors lien (« déclassé »…)."""
    m = _LIEN.search(cellule)
    if m:
        cible = m.group(1).strip()
        nom = (m.group(2) or m.group(1)).strip()
        reste = cellule[:m.start()] + cellule[m.end():]
    elif re.search(r"\{\{\s*Calcio ", cellule):
        mc = re.search(r"\{\{\s*Calcio ([^|}]+)[^}]*\}\}", cellule)
        cible, nom, reste = "", mc.group(1).strip(), cellule[:mc.start()] + cellule[mc.end():]
    else:
        cible, nom, reste = "", re.sub(r"\{\{[^}]*\}\}", "", cellule), ""
    nom = re.sub(r"'''?|<[^>]+>", "", nom).strip()
    reste = re.sub(r"\{\{[^}]*\}\}|'''?|<[^>]+>|[,;()]", " ", reste)
    return nom, cible, " ".join(reste.split())


def _nombre(s: str) -> Optional[int]:
    s = re.sub(r"'''?|<[^>]+>|\{\{formatnum:([^}]*)\}\}", r"\1", s or "").replace("−", "-").replace("–", "-").strip()
    s = s.split("<")[0].strip()
    return int(s) if _NUM.match(s) else None


def _rang(s: str) -> Optional[int]:
    s = re.sub(r"\{\{[^}]*\}\}|'''?", "", s or "").strip().rstrip(".").strip()
    return int(s) if s.isdigit() else None


def _tables_foot_classement_sections(w: str) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """Variante de `tables_foot_classement` retournant `[(titre_section, rows), ...]`."""
    w = _REF.sub("", w)
    blocs: List[Tuple[int, List[Dict[str, Any]]]] = []
    cur: Optional[List[Dict[str, Any]]] = None
    for m in re.finditer(r"\{\{\s*[Ff]oot classement(\s+début|\s+fin)?\s*(\||\}\})", w):
        kind = (m.group(1) or "").strip()
        if kind == "début":
            cur = []
            blocs.append((m.start(), cur))
            continue
        if kind == "fin":
            cur = None
            continue
        if cur is None:
            cur = []
            blocs.append((m.start(), cur))
        # modèle d'une ligne : jusqu'à la fermeture }} de même niveau
        i, prof = m.start(), 0
        j = i
        while j < len(w):
            if w.startswith("{{", j):
                prof += 1
                j += 2
            elif w.startswith("}}", j):
                prof -= 1
                j += 2
                if prof == 0:
                    break
            else:
                j += 1
        corps = w[i + 2:j - 2]
        cells = _cellules(corps)[1:]
        cells = [c for c in cells if not re.match(r"^\s*[A-Za-zéÉ_]+\s*=", c)]
        if len(cells) < 9:
            continue
        rang = _rang(cells[0])
        nom, cible, mention = _club(cells[1])
        nums = [_nombre(c) for c in cells[2:9]]
        if rang is None or not nom or any(n is None for n in nums):
            continue
        pts, j_, g, n, p, bp, bc = nums
        r = {"rang": rang, "club": nom, "pts": pts, "j": j_, "g": g, "n": n, "p": p, "bp": bp, "bc": bc}
        if cible:
            r["club_wiki"] = cible
        if mention:
            r["mention"] = mention
        cur.append(r)
    return [(_titre_section_avant(w, pos), b) for pos, b in blocs if b]


def tables_foot_classement(w: str) -> List[List[Dict[str, Any]]]:
    """Blocs `{{Foot classement début}}` … `{{Foot classement fin}}` (ou fin de tableau) : lignes {rang, club, pts, j, g, n,
    p, bp, bc}. Ordre des nombres du modèle : pts, j, g, n, p, bp, bc (vérifié sur 11 pages de 1888 à 1993)."""
    return [b for _, b in _tables_foot_classement_sections(w)]


# En-têtes de colonnes des wikitables (FR, EN, IT, ES, DE, PT, NL, TR, NO) -> champ
ENTETES = {
    "j": ["j", "mj", "joués", "matchs", "pld", "p", "pj", "sp", "spiele", "g", "wed", "gs", "o", "k", "kamper"],
    "g": ["g", "v", "victoires", "w", "won", "vinte", "pg", "s", "siege", "b", "seire"],
    "n": ["n", "nuls", "d", "drawn", "pareggiate", "pe", "u", "unentschieden", "x", "e", "b", "uavgjort"],
    "p": ["p", "défaites", "l", "lost", "perse", "pp", "niederlagen", "d", "v", "m", "tap"],
    "bp": ["bp", "buts pour", "gf", "f", "goals for", "gol fatti", "gf.", "tore", "gm", "gp", "dv", "gv", "a"],
    "bc": ["bc", "buts contre", "ga", "a", "goals against", "gol subiti", "gc", "gs", "dt", "gt", "y"],
    "pts": ["pts", "points", "pt", "puntos", "punkte", "pontos", "pnt", "ptn", "p", "poeng"],
}


_MODELE_ABBR = re.compile(r"\{\{\s*(?:[Aa]bbr|[Dd]escrizione comando|[Tt]ooltip|[Aa]breviatura|[Hh]:title)\s*\|([^|}]*)\|[^}]*\}\}")
COL_CLUB = {"équipe", "equipe", "club", "clubs", "squadra", "equipo", "verein", "mannschaft", "team", "teams",
            "equipa", "clube", "takım", "lag"}


def _texte_entete(h: str) -> str:
    h = _MODELE_ABBR.sub(r"\1", h)
    h = re.sub(r"<[^>]+>|\{\{[^}]*\}\}|\[\[(?:[^\]|]+\|)?([^\]]+)\]\]|'''?", r"\1", h)
    return re.sub(r"^.*\|", "", h).strip().lower().rstrip(".")


def _entete(h: str, lang: str) -> Optional[str]:
    h = _texte_entete(h)
    sp = {  # lettres ambiguës selon la langue
        "fr": {"j": "j", "mj": "j", "g": "g", "v": "g", "n": "n", "d": "p", "p": "p", "bp": "bp", "bc": "bc"},
        "en": {"p": "j", "w": "g", "d": "n", "l": "p", "f": "bp", "a": "bc"},
        "it": {"g": "j", "v": "g", "n": "n", "p": "p", "pt": "pts", "gf": "bp", "gs": "bc"},
        "es": {"pj": "j", "pg": "g", "pe": "n", "pp": "p", "gf": "bp", "gc": "bc"},
        "de": {"sp": "j", "s": "g", "u": "n", "n": "p"},
        "pt": {"j": "j", "pj": "j", "v": "g", "e": "n", "d": "p", "gm": "bp", "gp": "bp", "gs": "bc", "gc": "bc"},
        "nl": {"gs": "j", "wed": "j", "w": "g", "g": "n", "v": "p", "dv": "bp", "gv": "bp", "dt": "bc", "gt": "bc", "pnt": "pts", "p": "pts"},
        "tr": {"o": "j", "g": "g", "b": "n", "m": "p", "a": "bp", "y": "bc", "p": "pts"},
        "no": {"k": "j", "s": "g", "v": "g", "u": "n", "t": "p", "p": "pts"},
    }.get(lang, {})
    if h in sp:
        return sp[h]
    for champ, noms in ENTETES.items():
        if h in noms and len(h) > 2:
            return champ
    return None


def _tables_wikitable_sections(w: str, lang: str) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """Variante de `tables_wikitable` retournant `[(titre_ou_caption, rows), ...]`."""
    w = _REF.sub("", w)
    out: List[Tuple[str, List[Dict[str, Any]]]] = []
    for t in re.finditer(r"\{\|[^\n]*wikitable[^\n]*\n(.*?)\n\|\}", w, re.S):
        lignes = t.group(1).split("\n")
        heads: List[str] = []
        rows_raw: List[List[str]] = []
        cur: Optional[List[str]] = None
        caption = ""
        for l in lignes:
            if l.startswith("|+"):
                cap = l[2:].strip()
                if "|" in cap and "[[" not in cap.split("|", 1)[0] and "{{" not in cap.split("|", 1)[0]:
                    cap = cap.split("|", 1)[1]
                cap = _nettoyer_titre_poule(cap)
                if cap:
                    caption = cap
                continue
            if l.startswith("!"):
                heads += [x.strip() for x in re.split(r"!!", l[1:])]
                continue
            if l.startswith("|-"):
                if cur:
                    rows_raw.append(cur)
                cur = []
                continue
            if l.startswith("|") and cur is not None:
                parts = [x.strip() for x in _cellules_ligne(l[1:])]
                if l.startswith("||") and parts and parts[0].startswith("|"):   # suite de ligne : « ||44||30… »
                    parts[0] = parts[0][1:].strip()
                cur += parts
        if cur:
            rows_raw.append(cur)
        champs = [_entete(h, lang) for h in heads]
        idx = {c: i for i, c in enumerate(champs) if c and c not in ()}
        if not all(k in idx for k in ("j", "g", "n", "p", "bp", "bc", "pts")):
            continue
        rows = []
        for cells in rows_raw:
            cells = [re.sub(r"^[a-z]+=\"?[^|\"]*\"?\s*\|\s*", "", c) for c in cells]  # attributs de cellule
            if len(cells) != len(heads):
                continue
            club_i = next((i for i, h in enumerate(heads) if _texte_entete(h) in COL_CLUB), None)
            if club_i is None:
                club_i = next((i for i, c in enumerate(cells) if "[[" in c or "{{Calcio" in c), None)
            rang = next((_rang(c) for c in cells[:club_i or 0] if _rang(c) is not None), None)
            if club_i is None or rang is None:
                continue
            nom, cible, mention = _club(cells[club_i])
            vals = {k: _nombre(cells[i]) for k, i in idx.items()}
            if any(v is None for v in vals.values()):
                continue
            r = {"rang": rang, "club": nom, **vals}
            if cible:
                r["club_wiki"] = cible
            if mention:
                r["mention"] = mention
            rows.append(r)
        if rows:
            out.append((caption or _titre_section_avant(w, t.start()), rows))
    return out


def tables_wikitable(w: str, lang: str) -> List[List[Dict[str, Any]]]:
    """Tableaux `{| class="wikitable"` dont les en-têtes donnent au moins j, g, n, p, bp, bc, pts et une colonne de club."""
    return [rows for _, rows in _tables_wikitable_sections(w, lang)]


def classement_final_complet(w: str, lang: str, v: int, autoriser_poules: bool = False,
                             sections_mode: str = "d1") -> Tuple[str, List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]:
    """`(statut, lignes, contrôles, poules)` du classement final d'une page de saison.
    Si `autoriser_poules=True` et entre 2 et 8 tableaux sains distincts sont présents, les retourne tous dans `poules`."""
    cands = [
        (nom_sec, b)
        for nom_sec, b in (
            _tables_foot_classement_sections(w)
            + _tables_fussballtabelle_sections(w)
            + tables_sports_table_sections(w, sections_mode=sections_mode)
            + _tables_wikitable_sections(w, lang)
        )
        if len(b) >= 6
    ]
    sains: List[Tuple[str, List[Dict[str, Any]], Dict[str, Any], str]] = []
    for nom_sec, b in cands:
        st, c = controler(b, v)
        if st != "illisible":
            sains.append((st, b, c, nom_sec))
    # un même tableau peut apparaître deux fois (modèle + tableau) : dédoublonnage sur (club, pts, j)
    uniques: List[Tuple[str, List[Dict[str, Any]], Dict[str, Any], str]] = []
    for s in sains:
        sig = [(r["club"], r["pts"], r["j"]) for r in s[1]]
        if not any(sig == [(r["club"], r["pts"], r["j"]) for r in u[1]] for u in uniques):
            uniques.append(s)
    if len(uniques) == 1:
        st, rows, c, _ = uniques[0]
        return st, rows, c, []
    if autoriser_poules and 2 <= len(uniques) <= 8:
        st_global = "ecarts_points" if any(u[0] == "ecarts_points" for u in uniques) else "ok"
        poules = [
            {"nom": u[3] or f"Groupe {idx}", "rows": u[1], "statut": u[0], "controles": u[2]}
            for idx, u in enumerate(uniques, 1)
        ]
        return st_global, uniques[0][1], {**uniques[0][2], "poules": len(uniques)}, poules
    if not uniques:
        raison = "aucun tableau de classement lisible" if not cands else controler(cands[0][1], v)[1].get("erreur", "")
        return "illisible", [], {"erreur": raison, "tableaux": len(cands)}, []
    return "illisible", [], {"erreur": f"{len(uniques)} tableaux de classement (poules ?)", "tableaux": len(uniques)}, []


def classement_final(w: str, lang: str, v: int) -> Tuple[str, List[Dict[str, Any]], Dict[str, Any]]:
    """(statut, lignes, contrôles) du classement final d'une page de saison. Plusieurs tableaux candidats sains et
    différents (poules) = illisible : on ne choisit jamais au hasard."""
    st, rows, c, _ = classement_final_complet(w, lang, v, autoriser_poules=False, sections_mode="d1")
    return st, rows, c


_TRANSCLUSION = re.compile(
    r"\{\{\s*([^|}\n]*(?:[Tt]able|[Cc]lassement|[Cc]onference|[Ss]tandings)[^|}\n]*)\s*(?:\|[^}]*)?\}\}"
)


def _candidats_transclusion(w: str) -> List[str]:
    """Extrait jusqu'à 4 titres de modèles Wikipédia susceptibles de contenir le classement transclus."""
    w_propre = _REF.sub("", w)
    titres: List[str] = []
    vus: set = set()
    for m in _TRANSCLUSION.finditer(w_propre):
        nom = m.group(1).strip()
        if not nom or nom.startswith("#"):
            continue
        t = nom[1:].split("|")[0].strip() if nom.startswith(":") else f"Template:{nom}"
        if t and t not in vus:
            vus.add(t)
            titres.append(t)
            if len(titres) >= 4:
                break
    return titres


def classement_wiki_page(w: str, lang: str, v: int, autoriser_poules: bool = False,
                         sections_mode: str = "d1") -> Tuple[str, List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]:
    """Classement final d'une page Wikipédia avec résolution simple des transclusions si aucun tableau n'est trouvé."""
    aucun_tableau = not (
        tables_foot_classement(w)
        or tables_fussballtabelle(w)
        or tables_sports_table(w, sections_mode=sections_mode)
        or tables_wikitable(w, lang)
    )
    if aucun_tableau:
        cands = _candidats_transclusion(w)
        if cands:
            tp = pages_wiki(lang, cands)
            morceaux = []
            for t in cands:
                p = tp.get(t)
                if p and p[0]:
                    txt = re.sub(r"<noinclude>.*?</noinclude>", "", p[0], flags=re.S)
                    txt = re.sub(r"</?(?:onlyinclude|includeonly)>", "", txt)
                    morceaux.append(txt)
            if morceaux:
                return classement_final_complet(
                    "\n\n".join(morceaux), lang, v,
                    autoriser_poules=autoriser_poules, sections_mode=sections_mode,
                )
    return classement_final_complet(w, lang, v, autoriser_poules=autoriser_poules, sections_mode=sections_mode)


# ------------------------------------------------------------------------------
# Réseau
# ------------------------------------------------------------------------------
REQUETES = {"wiki": 0, "espn": 0}


def _http_json(url: str, essais: int = 5) -> Optional[Any]:
    for i in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
            attente = int(e.headers.get("Retry-After") or 0) if e.code == 429 else 0
            attente = max(attente, 10 * (i + 1))
            print(f"[WARN] HTTP {e.code} ; nouvel essai dans {attente} s")
            time.sleep(attente)
        except Exception as e:
            print(f"[WARN] réseau : {e}")
            time.sleep(5 * (i + 1))
    return None


def pages_wiki(lang: str, titres: List[str]) -> Dict[str, Optional[Tuple[str, str]]]:
    """{titre demandé: (wikitexte, titre final) ou None}, redirections suivies, par lots de LOT_TITRES."""
    out: Dict[str, Optional[Tuple[str, str]]] = {}
    for k in range(0, len(titres), LOT_TITRES):
        lot = titres[k:k + LOT_TITRES]
        time.sleep(PAUSE_S)
        REQUETES["wiki"] += 1
        q = urllib.parse.urlencode({"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
                                    "titles": "|".join(lot), "redirects": "1", "format": "json", "formatversion": "2"})
        d = _http_json(f"https://{lang}.wikipedia.org/w/api.php?{q}")
        if d is None:
            continue   # lot illisible : ces saisons restent à faire
        qd = d.get("query") or {}
        vers = {t: t for t in lot}
        for n in qd.get("normalized") or []:
            for t, cible in list(vers.items()):
                if cible == n["from"]:
                    vers[t] = n["to"]
        for rd in qd.get("redirects") or []:
            for t, cible in list(vers.items()):
                if cible == rd["from"]:
                    vers[t] = rd["to"]
        pages = {p["title"]: p for p in qd.get("pages") or []}
        for t in lot:
            p = pages.get(vers[t]) or {}
            rev = (p.get("revisions") or [{}])[0]
            txt = (rev.get("slots") or {}).get("main", {}).get("content")
            out[t] = (txt, vers[t]) if txt else None
    return out


def classement_espn_complet(ligue: str, annee: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Lit TOUS les `children` de `/standings?season={annee}` et retourne `(rows, poules)`.
    Si au plus un enfant est valide, `poules = []` ; sinon `poules = [{'nom': ..., 'rows': ...}, ...]`."""
    REQUETES["espn"] += 1
    time.sleep(0.3)
    d = _http_json(f"{ESPN}/{LIGUES[ligue]['slug']}/standings?season={annee}")
    children = (d or {}).get("children") or []
    enfants_valides: List[Dict[str, Any]] = []
    for idx, ch in enumerate(children, 1):
        entries = ((ch.get("standings") or {}).get("entries")) or []
        rows_i: List[Dict[str, Any]] = []
        ok = True
        for e in entries:
            s = {x.get("name"): x.get("value") for x in e.get("stats") or []}
            t = e.get("team") or {}
            try:
                rows_i.append({
                    "rang": int(s["rank"]),
                    "club": t.get("displayName") or t.get("shortDisplayName"),
                    "espn_id": str(t.get("id")),
                    "pts": int(s["points"]),
                    "j": int(s["gamesPlayed"]),
                    "g": int(s["wins"]),
                    "n": int(s["ties"]),
                    "p": int(s["losses"]),
                    "bp": int(s["pointsFor"]),
                    "bc": int(s["pointsAgainst"]),
                    **({"penalite": int(s["deductions"])} if s.get("deductions") not in (None, "", 0) else {}),
                })
            except (KeyError, TypeError, ValueError):
                ok = False
                break
        if ok and rows_i:
            rows_i.sort(key=lambda r: r["rang"])
            nom = ch.get("name") or ch.get("shortName") or f"Groupe {idx}"
            enfants_valides.append({"nom": nom, "rows": rows_i})
    if not enfants_valides:
        return [], []
    rows = enfants_valides[0]["rows"]
    poules = [] if len(enfants_valides) <= 1 else enfants_valides
    return rows, poules


def classement_espn(ligue: str, annee: int) -> Optional[List[Dict[str, Any]]]:
    rows, _ = classement_espn_complet(ligue, annee)
    return rows or None


# ------------------------------------------------------------------------------
# Rapprochement avec les clubs ESPN / FotMob (saisons anciennes) : nom identique sans ambiguïté
# ------------------------------------------------------------------------------
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.split(r"[^a-z0-9]+", s)).strip()


def _index_noms_cle(fichier: Dict[str, Any], cle: str) -> Dict[str, str]:
    vus: Dict[str, set] = {}
    for s in (fichier.get("saisons") or {}).values():
        lignes = list(s.get("rows") or []) + [r for p in (s.get("poules") or []) for r in (p.get("rows") or [])]
        for r in lignes:
            if r.get(cle):
                vus.setdefault(_norm(r["club"]), set()).add(str(r[cle]))
    return {n: next(iter(ids)) for n, ids in vus.items() if len(ids) == 1}


def index_noms_espn(fichier: Dict[str, Any]) -> Dict[str, str]:
    """{nom normalisé: espn_id} d'après les saisons ESPN déjà lues (nom affiché ESPN) ; un nom porté par deux ids est
    écarté. Les noms des saisons Wikipédia ne sont rapprochés que s'ils sont IDENTIQUES (normalisés) à un nom ESPN."""
    return _index_noms_cle(fichier, "espn_id")


def index_noms_fm(fichier: Dict[str, Any]) -> Dict[str, str]:
    """{nom normalisé: fm_id} d'après les saisons FotMob déjà lues ; un nom porté par deux ids est écarté."""
    return _index_noms_cle(fichier, "fm_id")


# ------------------------------------------------------------------------------
# Collecte
# ------------------------------------------------------------------------------
def _lire(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _ecrire(chemin: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, chemin)


RETENTE_JOURS = 30          # une saison illisible n'est retentée qu'après ce délai (pas de relance sans fin)


def a_faire(ligue: str, fichier: Dict[str, Any], derniere: int, aujourdhui: Optional[dt.date] = None) -> List[int]:
    """Saisons à (re)lire : absentes, illisibles dont le dernier essai date de plus de RETENTE_JOURS jours, et la dernière
    saison terminée (classement final possiblement revu)."""
    auj = aujourdhui or dt.date.today()
    faites = fichier.get("saisons") or {}
    out = []
    for a in saisons(ligue, derniere):
        s = faites.get(libelle(a, ligue))
        if s is None or a == derniere:
            out.append(a)
        elif s.get("statut") == "illisible":
            try:
                essai = dt.date.fromisoformat(s.get("essai", ""))
            except ValueError:
                essai = None
            if essai is None or (auj - essai).days >= RETENTE_JOURS:
                out.append(a)
    return out


def collecter(donnees: str, ligues: List[str], budget_min: float, aujourdhui: Optional[dt.date] = None,
              retenter: bool = False) -> Dict[str, int]:
    debut = time.monotonic()
    jour = (aujourdhui or dt.date.today()).isoformat()
    traites = restants = 0
    for lg in ligues:
        cfg = LIGUES[lg]
        derniere = derniere_saison_terminee(aujourdhui, lg)
        chemin = os.path.join(donnees, "championnats", "historique", f"{lg}.json")
        fichier = _lire(chemin) or {"ligue": lg, "nom": cfg["nom"], "saisons": {}}
        if retenter:   # --retenter : saisons illisibles relues sans attendre RETENTE_JOURS (nouveau lecteur, par exemple)
            for s_ in fichier["saisons"].values():
                if s_.get("statut") == "illisible":
                    s_.pop("essai", None)
        todo = a_faire(lg, fichier, derniere, aujourdhui)
        ap = bool(cfg.get("autoriser_poules"))
        wiki_todo: List[int] = []

        if cfg.get("slug"):
            # 1a. ESPN (2002-03 et après), du plus récent au plus ancien
            for a in sorted([a for a in todo if a >= ESPN_DEPUIS], reverse=True):
                if time.monotonic() - debut > budget_min * 60:
                    break
                rows, poules_brut = classement_espn_complet(lg, a)
                v = points_victoire(lg, a)
                poules_out: List[Dict[str, Any]] = []
                if ap and poules_brut:
                    poules_ctrl: List[Dict[str, Any]] = []
                    for p_ in poules_brut:
                        st_p, c_p = controler(p_["rows"], v)
                        if st_p != "illisible":
                            poules_ctrl.append({"nom": p_["nom"], "rows": p_["rows"], "statut": st_p, "controles": c_p})
                    if len(poules_ctrl) >= 2:
                        rows = poules_ctrl[0]["rows"]
                        st = "ecarts_points" if any(p_["statut"] == "ecarts_points" for p_ in poules_ctrl) else "ok"
                        c = {**poules_ctrl[0]["controles"], "poules": len(poules_ctrl)}
                        poules_out = poules_ctrl
                    elif len(poules_ctrl) == 1:
                        rows = poules_ctrl[0]["rows"]
                        st, c = poules_ctrl[0]["statut"], poules_ctrl[0]["controles"]
                    else:
                        st, c = controler(rows, v) if rows else ("illisible", {"erreur": "ESPN illisible"})
                else:
                    st, c = controler(rows, v) if rows else ("illisible", {"erreur": "ESPN illisible"})
                ancien = fichier["saisons"].get(libelle(a, lg))
                if not (st == "illisible" and ancien and ancien.get("statut") != "illisible"):
                    fichier["saisons"][libelle(a, lg)] = {
                        "source": "ESPN", "url": f"{ESPN}/{cfg['slug']}/standings?season={a}",
                        "statut": st, "controles": c, "rows": rows if st != "illisible" else [],
                        **({"poules": poules_out} if st != "illisible" and poules_out else {}),
                        **({"essai": jour} if st == "illisible" else {}),
                    }
                traites += a != derniere
            espn_illisibles = [a for a in todo if a >= ESPN_DEPUIS
                               and (fichier["saisons"].get(libelle(a, lg)) or {}).get("statut") == "illisible"]
            wiki_todo = sorted([a for a in todo if a < ESPN_DEPUIS] + espn_illisibles, reverse=True)
        elif cfg.get("fm_id"):
            # 1b. Repli FotMob (2015 et après) pour les ligues sans ESPN
            import fotmob_ligues
            avail_fm: Optional[set] = None
            for a in sorted([a for a in todo if a >= 2015], reverse=True):
                if time.monotonic() - debut > budget_min * 60:
                    break
                if avail_fm is not None and fotmob_ligues.saison_fotmob(lg, a) not in avail_fm:
                    continue
                h = fotmob_ligues.historique_classement(lg, a)
                if h is None:
                    dispo = getattr(fotmob_ligues, "_TABLES_SAISONS_DISPO", {}).get(str(cfg["fm_id"]))
                    if dispo:
                        avail_fm = set(dispo)
                    continue
                if h.get("available_seasons"):
                    avail_fm = set(h["available_seasons"])
                v = points_victoire(lg, a)
                rows_fm = h.get("rows") or []
                poules_fm = h.get("poules") or []
                st, c = controler(rows_fm, v)
                poules_out = []
                if poules_fm:
                    poules_ctrl = []
                    for p_ in poules_fm:
                        p_rows = p_.get("rows") or []
                        st_p, c_p = controler(p_rows, v)
                        if st_p != "illisible":
                            poules_ctrl.append({
                                "nom": p_.get("nom") or "",
                                "rows": p_rows,
                                "statut": st_p,
                                "controles": c_p,
                                **({"ligue": p_["ligue"]} if p_.get("ligue") else {}),
                            })
                    if len(poules_ctrl) >= 2:
                        rows_fm = poules_ctrl[0]["rows"]
                        st = "ecarts_points" if (st == "ecarts_points" or any(p_["statut"] == "ecarts_points" for p_ in poules_ctrl)) else "ok"
                        c = {**poules_ctrl[0]["controles"], "poules": len(poules_ctrl)}
                        poules_out = poules_ctrl
                    elif len(poules_ctrl) == 1:
                        rows_fm = poules_ctrl[0]["rows"]
                        st, c = poules_ctrl[0]["statut"], poules_ctrl[0]["controles"]
                ancien = fichier["saisons"].get(libelle(a, lg))
                if not (st == "illisible" and ancien and ancien.get("statut") != "illisible"):
                    fichier["saisons"][libelle(a, lg)] = {
                        "source": "FotMob", "url": h["url"], "statut": st, "controles": c,
                        "rows": rows_fm if st != "illisible" else [],
                        **({"poules": poules_out} if st != "illisible" and poules_out else {}),
                        **({"essai": jour} if st == "illisible" else {}),
                    }
                traites += a != derniere
            wiki_todo = sorted(
                [a for a in todo if a < 2015
                 or (fichier["saisons"].get(libelle(a, lg)) or {}).get("statut") in (None, "illisible")],
                reverse=True,
            )
        else:
            wiki_todo = sorted(todo, reverse=True)

        noms = index_noms_espn(fichier)
        noms_fm = index_noms_fm(fichier)
        # 2. Wikipédia : FR, puis pages locales pour les saisons restées illisibles
        for k in range(0, len(wiki_todo), LOT_TITRES):
            if time.monotonic() - debut > budget_min * 60:
                break
            lot = wiki_todo[k:k + LOT_TITRES]
            cands = {a: titres_fr(lg, a) for a in lot}
            pages = pages_wiki("fr", [t for ts in cands.values() for t in ts])
            titres = {a: next((t for t in cands[a] if pages.get(t)), cands[a][0]) for a in lot}
            restes = []
            for a in lot:
                p = pages.get(titres[a])
                sm = sections_mode_pour(lg, a)
                res = (
                    classement_wiki_page(p[0], "fr", points_victoire(lg, a), autoriser_poules=ap, sections_mode=sm)
                    if p else ("illisible", [], {"erreur": "page absente"}, [])
                )
                if res[0] == "illisible" and cfg.get("local"):
                    restes.append(a)
                ecrire_saison(fichier, lg, a, res, "Wikipédia FR", "fr", p[1] if p else titres[a],
                              noms, jour, noms_fm=noms_fm)
            if restes:
                cands_loc: Dict[int, List[Tuple[str, str]]] = {}
                langs_ordre: List[str] = []
                for a in restes:
                    lst: List[Tuple[str, str]] = []
                    for lang_l, t in titres_locaux(lg, a):
                        # Angleterre : certaines saisons ont un article propre « … Football League First Division »
                        if lg == "pl" and t.endswith("Football League"):
                            lst.append((lang_l, t.replace("Football League", "Football League First Division")))
                        lst.append((lang_l, t))
                        if lang_l not in langs_ordre:
                            langs_ordre.append(lang_l)
                    cands_loc[a] = lst
                restes_loc = list(restes)
                for lang in langs_ordre:
                    titres_lang: List[str] = []
                    vus_t: set = set()
                    for a in restes_loc:
                        for l_c, t_c in cands_loc[a]:
                            if l_c == lang and t_c not in vus_t:
                                vus_t.add(t_c)
                                titres_lang.append(t_c)
                    if not titres_lang:
                        continue
                    pl = pages_wiki(lang, titres_lang)
                    nouveaux_restes = []
                    for a in restes_loc:
                        res_loc: Tuple[str, List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]] = ("illisible", [], {}, [])
                        p_loc = None
                        sm = sections_mode_pour(lg, a)
                        for l_c, t_c in cands_loc[a]:
                            if l_c != lang:
                                continue
                            p_cand = pl.get(t_c)
                            if p_cand:
                                p_loc = p_cand
                                res_loc = classement_wiki_page(
                                    p_cand[0], lang, points_victoire(lg, a),
                                    autoriser_poules=ap, sections_mode=sm,
                                )
                                if res_loc[0] != "illisible":
                                    break
                        if p_loc and res_loc[0] != "illisible":
                            ecrire_saison(fichier, lg, a, res_loc, f"Wikipédia {lang.upper()}", lang,
                                          p_loc[1], noms, jour, noms_fm=noms_fm)
                        else:
                            nouveaux_restes.append(a)
                    restes_loc = nouveaux_restes
                    if not restes_loc:
                        break
            traites += sum(1 for a in lot if a != derniere)
        fichier["maj"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        fichier["saisons"] = dict(sorted(fichier["saisons"].items(), key=lambda kv: kv[0]))
        _ecrire(chemin, fichier)
        restants += sum(1 for a in a_faire(lg, fichier, derniere, aujourdhui) if a != derniere)
        st = [s["statut"] for s in fichier["saisons"].values()]
        print(f"[HISTORIQUE] {cfg['nom']} : {len(st)} saison(s) — ok {st.count('ok')}, écarts de points "
              f"{st.count('ecarts_points')}, illisibles {st.count('illisible')}")
    ecrire_index(donnees)
    print(f"[HISTORIQUE] {REQUETES['wiki']} requête(s) Wikipédia, {REQUETES['espn']} ESPN, "
          f"{time.monotonic() - debut:.0f} s ; {traites} saison(s) traitée(s), {restants} à reprendre")
    sortie = os.environ.get("GITHUB_OUTPUT")
    if sortie:
        with open(sortie, "a", encoding="utf-8") as f:
            f.write(f"traites={traites}\nrestants={restants}\n")
    return {"traites": traites, "restants": restants}


def ecrire_saison(fichier: Dict[str, Any], lg: str, a: int,
                  res: Union[Tuple[str, List[Dict[str, Any]], Dict[str, Any]],
                             Tuple[str, List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]],
                  source: str, lang: str, titre: str, noms: Dict[str, str], jour: str = "",
                  noms_fm: Optional[Dict[str, str]] = None) -> None:
    if len(res) == 4:
        st, rows, c, poules = res
    else:
        st, rows, c = res
        poules = []
    ancien = (fichier["saisons"] or {}).get(libelle(a, lg))
    if st == "illisible" and ancien and ancien.get("statut") != "illisible":
        return   # un échec ne remplace jamais une saison lue

    def _mapper_ids(lignes: List[Dict[str, Any]]) -> None:
        for r in lignes:
            k = _norm(r["club"])
            e = noms.get(k) if noms else None
            if e and not r.get("espn_id"):
                r["espn_id"] = e
            fm = noms_fm.get(k) if noms_fm else None
            if fm and not r.get("fm_id"):
                r["fm_id"] = fm

    if st != "illisible":
        _mapper_ids(rows)
        for p in poules:
            _mapper_ids(p.get("rows") or [])

    fichier["saisons"][libelle(a, lg)] = {
        "source": source, "titre": titre,
        "url": f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(titre.replace(' ', '_'))}",
        "statut": st, "controles": c, "rows": rows if st != "illisible" else [],
        **({"poules": poules} if st != "illisible" and poules else {}),
        **({"essai": jour} if st == "illisible" and jour else {}),
    }


def ecrire_index(donnees: str) -> None:
    idx = {}
    for lg, cfg in LIGUES.items():
        f = _lire(os.path.join(donnees, "championnats", "historique", f"{lg}.json"))
        if not f:
            continue
        ss = f.get("saisons") or {}
        lisibles = [k for k, s in ss.items() if s.get("statut") != "illisible"]
        idx[lg] = {"nom": cfg["nom"], "fichier": f"{lg}.json", "saisons": len(ss), "lisibles": len(lisibles),
                   "premiere": min(lisibles) if lisibles else None, "derniere": max(lisibles) if lisibles else None,
                   "ok": sum(1 for s in ss.values() if s.get("statut") == "ok"),
                   "ecarts_points": sum(1 for s in ss.values() if s.get("statut") == "ecarts_points"),
                   "illisibles": sorted(k for k, s in ss.items() if s.get("statut") == "illisible"),
                   "sources": sorted({s.get("source") for s in ss.values() if s.get("source")}),
                   "maj": f.get("maj")}
    _ecrire(os.path.join(donnees, "championnats", "historique", "index.json"),
            {"maj": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "ligues": idx})


# ------------------------------------------------------------------------------
# Validation (réseau) et tests
# ------------------------------------------------------------------------------
def valider(ligues: List[str], annees: range = range(2002, 2011)) -> None:
    for lg in ligues:
        cfg = LIGUES[lg]
        titres = {a: titres_fr(lg, a)[0] for a in annees}
        pages = pages_wiki("fr", list(titres.values()))
        ok = tot = 0
        for a in annees:
            e = classement_espn(lg, a)
            p = pages.get(titres[a])
            st, rows, c = classement_final(p[0], "fr", points_victoire(lg, a)) if p else ("illisible", [], {})
            if not e or st == "illisible":
                print(f"[VALIDATION] {lg} {libelle(a, lg)} : {'ESPN illisible' if not e else 'Wikipédia ' + str(c.get('erreur'))}")
                continue
            tot += 1
            cle = lambda r: (r["rang"], r["pts"], r["j"], r["g"], r["n"], r["p"], r["bp"], r["bc"])  # noqa: E731
            diff = [(x, y) for x, y in zip(map(cle, e), map(cle, rows)) if x != y]
            if len(e) == len(rows) and not diff:
                ok += 1
            else:
                print(f"[VALIDATION] {lg} {libelle(a, lg)} : {len(diff)} ligne(s) différente(s), ex. {diff[:2]}")
        print(f"[VALIDATION] {cfg['nom']} : {ok}/{tot} saison(s) identiques ESPN / Wikipédia FR (rangs, points, matchs, buts)")


def _test() -> None:
    fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "historique_classements")
    attendu = {
        "fl1_1975-76.txt": ("fr", 2, "ecarts_points", 20, ("AS Saint-Étienne", 57)),   # bonus offensif 1973-1976
        "fl1_1992-93.txt": ("fr", 2, "ok", 20, ("Olympique de Marseille", 53)),
        "pl_1960-61.txt": ("fr", 2, "ok", 22, ("Tottenham Hotspur", 66)),
        "liga_1929.txt": ("fr", 2, "illisible", 0, None),             # page FR incohérente : 383 buts marqués, 380 encaissés
        "liga_1960-61.txt": ("fr", 2, "ok", 16, ("Real Madrid", 52)),
        "sa_1929-30.txt": ("fr", 2, "ok", 18, ("AS Ambrosiana", 50)),
        "bl_1963-64.txt": ("fr", 2, "ok", 16, ("1. FC Cologne", 45)),
        "fl1_1932-33.txt": ("fr", 2, "illisible", 0, None),                             # deux poules + finale
        "sa_1934-35_it.txt": ("it", 2, "ok", 16, ("Juventus", 44)),                     # {{Descrizione comando}}, {{Calcio X}}
        "bl_1971-72_de.txt": ("de", 2, "ecarts_points", 18, ("FC Bayern München", 55)),  # Fußballtabelle ; Bielefeld : Abzug 19
        "pl_1980-81_en.txt": ("en", 2, "ok", 22, ("Aston Villa", 60)),                # Sports table ; 2e division écartée
        "liga_1977-78_es.txt": ("es", 2, "ok", 18, ("Real Madrid C. F.", 47)),          # Football table (ES)
    }
    for nom, (lang, v, st_att, n_att, premier) in attendu.items():
        w = open(os.path.join(fx, nom), encoding="utf-8").read()
        st, rows, c = classement_final(w, lang, v)
        assert st == st_att, (nom, st, c)
        assert len(rows) == n_att, (nom, len(rows))
        if premier:
            assert (rows[0]["club"], rows[0]["pts"]) == premier, (nom, rows[0])
    # Marseille 1992-93 : titre retiré, la page publie la ligne avec la mention « déclassé »
    rows = classement_final(open(os.path.join(fx, "fl1_1992-93.txt"), encoding="utf-8").read(), "fr", 2)[1]
    assert "déclassé" in rows[0].get("mention", ""), rows[0]
    # contrôles
    r = lambda c, pts, g, n, p, bp, bc, rang=1: {"rang": rang, "club": c, "pts": pts, "j": g + n + p, "g": g, "n": n,  # noqa: E731
                                                 "p": p, "bp": bp, "bc": bc}
    base = [r(f"c{i}", 6, 3, 0, 0, 3, 3, i) for i in range(1, 7)]
    assert controler(base, 2)[0] == "ok"
    pen = [dict(base[0], pts=4)] + base[1:]
    st, c = controler(pen, 2)
    assert st == "ecarts_points" and c["ecarts_points"][0]["publie"] == 4
    assert controler([dict(base[0], bp=9)] + base[1:], 2)[0] == "illisible"
    assert controler([dict(base[0], j=5)] + base[1:], 2)[0] == "illisible"
    assert points_victoire("fl1", 1993) == 2 and points_victoire("fl1", 1994) == 3 and points_victoire("pl", 1981) == 3
    assert libelle(1929, "liga") == "1929" and libelle(1929, "sa") == "1929-30"
    assert 1940 not in saisons("fl1", 2025) and saisons("bl", 2025)[0] == 1963
    # 7 championnats secondaires + année civile Norvège + en-têtes pt/nl/tr/no
    for lg in ("por", "ned", "bel", "tur", "aut", "gre", "nor"):
        assert lg in LIGUES and lg in SAISONS_ABSENTES, lg
    assert libelle(2025, "nor") == "2025" and libelle(2025, "por") == "2025-26"
    assert derniere_saison_terminee(dt.date(2026, 12, 12), "nor") == 2025
    assert titre_local("nor", 2020) == ("no", "Eliteserien i fotball for menn 2020")
    assert titre_local("por", 1995) == ("pt", "Primeira Divisão de 1995–96")
    assert titre_local("tur", 2005) == ("tr", "2005-06 Süper Lig")
    assert _entete("J", "pt") == "j" and _entete("Wed", "nl") == "j" and _entete("O", "tr") == "j" and _entete("K", "no") == "j"
    # reprise : saison illisible retentée seulement après RETENTE_JOURS jours ; dernière saison toujours relue
    f = {"saisons": {libelle(a, "bl"): {"statut": "ok"} for a in saisons("bl", 2025)}}
    f["saisons"]["1971-72"] = {"statut": "illisible", "essai": "2026-11-20"}
    assert a_faire("bl", f, 2025, dt.date(2026, 11, 25)) == [2025]
    assert a_faire("bl", f, 2025, dt.date(2026, 12, 25)) == [1971, 2025]

    # Sports table : style=football + sections_mode (d1 / d2 / toutes)
    def _mk_st(section: str, style: str = "football", prefixe: str = "A") -> str:
        noms = "|".join(f"|name_{prefixe}{i}=[[Club {prefixe}{i}]]" for i in range(1, 7))
        res = "|".join(
            f"|win_{prefixe}{i}=3|draw_{prefixe}{i}=0|loss_{prefixe}{i}=0|gf_{prefixe}{i}=3|ga_{prefixe}{i}=3"
            for i in range(1, 7)
        )
        ordre = ",".join(f"{prefixe}{i}" for i in range(1, 7))
        return f"{{{{#invoke:Sports table|main|style={style}|section={section}|team_order={ordre}{noms}{res}}}}}"

    w_multi = "\n".join([
        _mk_st("Second Division", style="football", prefixe="D2"),
        _mk_st("Third Division", style="football", prefixe="D3"),
        _mk_st("Apertura", style="football", prefixe="AP"),
        _mk_st("Clausura", style="football", prefixe="CL"),
    ])
    assert tables_sports_table(w_multi, sections_mode="d1") == []
    secs_d2 = tables_sports_table_sections(w_multi, sections_mode="d2")
    assert len(secs_d2) == 1 and secs_d2[0][0] == "Second Division" and secs_d2[0][1][0]["club"] == "Club D21"
    secs_all = tables_sports_table_sections(w_multi, sections_mode="toutes")
    assert [s for s, _ in secs_all] == ["Second Division", "Apertura", "Clausura"]

    # classement_final_complet avec autoriser_poules=True vs False (2 poules)
    w_poules = _mk_st("Eastern Conference", prefixe="E") + "\n" + _mk_st("Western Conference", prefixe="W")
    st_non, rows_non, c_non, poules_non = classement_final_complet(w_poules, "en", 3, autoriser_poules=False, sections_mode="toutes")
    assert st_non == "illisible" and rows_non == [] and poules_non == [] and c_non["tableaux"] == 2
    st_ok, rows_ok, c_ok, poules_ok = classement_final_complet(w_poules, "en", 3, autoriser_poules=True, sections_mode="toutes")
    assert st_ok == "ok" and len(rows_ok) == 6 and c_ok["poules"] == 2
    assert [p["nom"] for p in poules_ok] == ["Eastern Conference", "Western Conference"]
    assert all(p["statut"] == "ok" and len(p["rows"]) == 6 for p in poules_ok)

    # fl1_1932-33 : 2 poules -> autoriser_poules=True extrait Groupe A et Groupe B
    w32 = open(os.path.join(fx, "fl1_1932-33.txt"), encoding="utf-8").read()
    st32, rows32, c32, poules32 = classement_final_complet(w32, "fr", 2, autoriser_poules=True)
    assert st32 == "ok" and len(rows32) == 10 and c32["poules"] == 2
    assert [p["nom"] for p in poules32] == ["Groupe A", "Groupe B"]

    # Transclusions Wikipédia
    w_tr = "== Conferences ==\n{{2024 Major League Soccer Eastern Conference table}}\n{{2024 Major League Soccer Western Conference table}}"
    assert _candidats_transclusion(w_tr) == [
        "Template:2024 Major League Soccer Eastern Conference table",
        "Template:2024 Major League Soccer Western Conference table",
    ]
    ancien_pw = globals()["pages_wiki"]
    try:
        globals()["pages_wiki"] = lambda lang, titres: {
            "Template:2024 Major League Soccer Eastern Conference table": (
                _mk_st("Eastern Conference", prefixe="E") + "<noinclude>doc</noinclude>",
                "Template:2024 Major League Soccer Eastern Conference table",
            ),
            "Template:2024 Major League Soccer Western Conference table": (
                _mk_st("Western Conference", prefixe="W"),
                "Template:2024 Major League Soccer Western Conference table",
            ),
        }
        st_tr, rows_tr, c_tr, poules_tr = classement_wiki_page(w_tr, "en", 3, autoriser_poules=True, sections_mode="toutes")
        assert st_tr == "ok" and c_tr["poules"] == 2 and len(poules_tr) == 2
    finally:
        globals()["pages_wiki"] = ancien_pw

    # classement_espn_complet + ecrire_saison avec poules et mapping espn_id/fm_id
    ancien_http = globals()["_http_json"]
    try:
        globals()["_http_json"] = lambda url: {
            "children": [
                {"name": "Eastern Conference", "standings": {"entries": [
                    {"team": {"id": "10", "displayName": "Club E1"},
                     "stats": [{"name": "rank", "value": 1}, {"name": "points", "value": 9}, {"name": "gamesPlayed", "value": 3},
                               {"name": "wins", "value": 3}, {"name": "ties", "value": 0}, {"name": "losses", "value": 0},
                               {"name": "pointsFor", "value": 5}, {"name": "pointsAgainst", "value": 2}]}
                ]}},
                {"name": "Western Conference", "standings": {"entries": [
                    {"team": {"id": "20", "displayName": "Club W1"},
                     "stats": [{"name": "rank", "value": 1}, {"name": "points", "value": 6}, {"name": "gamesPlayed", "value": 3},
                               {"name": "wins", "value": 2}, {"name": "ties", "value": 0}, {"name": "losses", "value": 1},
                               {"name": "pointsFor", "value": 4}, {"name": "pointsAgainst", "value": 3}]}
                ]}},
            ]
        }
        rows_ec, poules_ec = classement_espn_complet("mls", 2024)
        assert len(rows_ec) == 1 and len(poules_ec) == 2 and poules_ec[1]["nom"] == "Western Conference"
        assert classement_espn("mls", 2024) == rows_ec
    finally:
        globals()["_http_json"] = ancien_http

    f_test: Dict[str, Any] = {"saisons": {}}
    ecrire_saison(
        f_test, "mls", 2024, (st_ok, rows_ok, c_ok, poules_ok),
        "Wikipédia EN", "en", "2024 Major League Soccer season",
        {"club e1": "10"}, noms_fm={"club w1": "999"},
    )
    entree = f_test["saisons"]["2024"]
    assert len(entree["poules"]) == 2
    assert entree["rows"][0]["espn_id"] == "10"
    assert entree["poules"][0]["rows"][0]["espn_id"] == "10"
    assert entree["poules"][1]["rows"][0]["fm_id"] == "999"

    # Japon transition
    assert libelle(2025, "jpn") == "2025"
    assert libelle(2026, "jpn") == "2026-27"
    assert derniere_saison_terminee(dt.date(2026, 12, 13), "jpn") == 2025
    assert derniere_saison_terminee(dt.date(2027, 7, 1), "jpn") == 2026

    # Toutes les 45 ligues présentes dans LIGUES et SAISONS_ABSENTES
    toutes_ligues = (
        "fl1", "pl", "liga", "sa", "bl", "fl2",
        "por", "ned", "bel", "tur", "aut", "gre", "nor",
        "eng2", "bl2", "sb", "ll2",
        "bra", "arg", "col", "ecu", "uru",
        "mex", "mls", "crc", "hon", "gua",
        "egy", "mar", "alg", "rsa", "tun",
        "ksa", "jpn", "kor", "uae", "qat",
        "ofcpl", "nzl",
        "den", "cze", "pol", "sui", "cyp", "fl3",
    )
    assert len(LIGUES) == 45 and len(SAISONS_ABSENTES) == 45
    for lg in toutes_ligues:
        assert lg in LIGUES and lg in SAISONS_ABSENTES, lg
        assert titres_fr(lg, 2024), lg
    assert sections_mode_pour("eng2", 1990) == "d2" and sections_mode_pour("eng2", 1992) == "toutes"
    assert sections_mode_pour("qat", 2020) == "toutes" and sections_mode_pour("pl", 1980) == "d1"
    assert titres_locaux("bl2", 2000) == [("en", "2000–01 2. Bundesliga"), ("de", "2. Fußball-Bundesliga 2000/01")]
    assert titres_locaux("eng2", 2020) == [("en", "2020–21 EFL Championship")]

    # Légende |+ sur wikitable
    w_cap = (
        '{| class="wikitable"\n|+ Groupe Nord\n! Pos !! Équipe !! J !! G !! N !! P !! BP !! BC !! Pts\n'
        + "\n".join(f"|-\n| {i} || [[Club N{i}]] || 3 || 3 || 0 || 0 || 3 || 3 || 9" for i in range(1, 7))
        + "\n|}"
    )
    secs_cap = _tables_wikitable_sections(w_cap, "fr")
    assert len(secs_cap) == 1 and secs_cap[0][0] == "Groupe Nord"

    # Repli FotMob + garde available_seasons + mapping fm_id sur Wikipédia dans collecter() (hors ligne)
    import tempfile
    import fotmob_ligues
    ancien_hc = fotmob_ligues.historique_classement
    ancien_pw = globals()["pages_wiki"]
    appels_fm: List[int] = []
    try:
        rows_fm_test = [dict(r(f"Club {i}", 9, 3, 0, 0, 3, 3, i), fm_id=str(500 + i)) for i in range(1, 7)]

        def fake_hc(lg_arg: str, a_arg: int) -> Optional[Dict[str, Any]]:
            appels_fm.append(a_arg)
            if a_arg in (2025, 2024):
                return {
                    "url": "https://www.fotmob.com/leagues/519/table/x",
                    "rows": rows_fm_test,
                    "poules": [],
                    "available_seasons": ["2025/2026", "2024/2025"],
                }
            return None

        w_egy_2023 = (
            '{| class="wikitable"\n! Pos !! Équipe !! J !! G !! N !! P !! BP !! BC !! Pts\n'
            + "\n".join(f"|-\n| {i} || [[Club {i}]] || 3 || 3 || 0 || 0 || 3 || 3 || 9" for i in range(1, 7))
            + "\n|}"
        )

        fotmob_ligues.historique_classement = fake_hc
        globals()["pages_wiki"] = lambda lang, titres: (
            {titres_fr("egy", 2023)[0]: (w_egy_2023, titres_fr("egy", 2023)[0])}
            if lang == "fr" and titres_fr("egy", 2023)[0] in titres else {}
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            collecter(tmpdir, ["egy"], budget_min=1, aujourdhui=dt.date(2026, 12, 13))
            data_egy = _lire(os.path.join(tmpdir, "championnats", "historique", "egy.json"))
            assert data_egy["saisons"]["2025-26"]["source"] == "FotMob"
            assert data_egy["saisons"]["2024-25"]["source"] == "FotMob"
            assert data_egy["saisons"]["2023-24"]["source"] == "Wikipédia FR"
            assert data_egy["saisons"]["2023-24"]["rows"][0]["fm_id"] == "501"
            assert appels_fm == [2025, 2024], appels_fm
    finally:
        fotmob_ligues.historique_classement = ancien_hc
        globals()["pages_wiki"] = ancien_pw

    print("[OK] historique_classements : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Historique des classements finaux des championnats")
    ap.add_argument("--donnees", default="../donnees-football")
    ap.add_argument("--ligues", default=",".join(LIGUES))
    ap.add_argument("--budget-min", type=float, default=40)
    ap.add_argument("--retenter", action="store_true", help="relire les saisons illisibles sans attendre 30 jours")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--valider", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
    elif a.valider:
        valider(a.ligues.split(","))
    else:
        collecter(a.donnees, a.ligues.split(","), a.budget_min, retenter=a.retenter)
