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

Nettoyage et IDENTITÉ des clubs (Lot 2 de l'audit du 22/12/2026) : `assainir_fichier` retire les scories de Wikipédia (`\\xa0`, `&nbsp`,
`}}`, `[[…]]`, flèches, modèles ; une ligne qui n'est pas un club est écartée et listée) sans toucher au rang, à l'ordre ni aux chiffres ;
`identifier_fichier` pose sur chaque ligne `cle` (identité stable) et `qid`, et `clubs` (nom le plus récent, titres) au niveau du fichier.
Réunion SEULEMENT sur preuve : même `espn_id` / `fm_id`, même élément Wikidata de l'article (redirections suivies par MediaWiki), même titre
d'article, pont `liens_historique.json`, redirection Wikipédia d'un nom nu vers un club déjà établi dans le championnat, alias manuel validé
(`alias_clubs_historique.json`) ; jamais sur la ressemblance de noms. Exécuté à la fin de chaque collecte (jamais bloquant) ou seul :
    python historique_classements.py --donnees DIR --identifier [--ligues fl1,pl] [--sans-reseau]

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


_LIEN_IMAGE = re.compile(r"\[\[\s*(?:Fichier|File|Image)\s*:[^\]]*\]\]", re.I)


def _club(cellule: str) -> Tuple[str, str, str]:
    """(nom affiché, cible du lien, mentions) d'une cellule de club ; mentions = texte hors lien (« déclassé »…). Les liens d'IMAGE
    (`[[Fichier:…|12px]]`, drapeau ou maillot) ne sont jamais le club ; nom et mentions sont nettoyés (`nettoyer_nom`, `nettoyer_mention`)."""
    cellule = _LIEN_IMAGE.sub("", cellule)
    m = _LIEN.search(cellule)
    if m:
        cible = nettoyer_texte(m.group(1))
        nom = (m.group(2) or m.group(1)).strip()
        reste = cellule[:m.start()] + cellule[m.end():]
    elif re.search(r"\{\{\s*Calcio ", cellule):
        mc = re.search(r"\{\{\s*Calcio ([^|}]+)[^}]*\}\}", cellule)
        cible, nom, reste = "", mc.group(1).strip(), cellule[:mc.start()] + cellule[mc.end():]
    else:
        cible, nom, reste = "", cellule, ""
    nom = re.sub(r"'''?|<[^>]+>", "", nom)
    reste = re.sub(r"\{\{[^}]*\}\}|'''?|<[^>]+>|[,;()]", " ", reste)
    nom, fleches = nettoyer_nom(nom)
    mention = nettoyer_mention(" ".join(filter(None, [reste, fleches])))
    return nom, cible, mention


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


def _grand_tableau(cands: List[Tuple[str, List[Dict[str, Any]]]], v: int, taille_saine: int) -> Optional[Tuple[List[Dict[str, Any]], Dict[str, Any]]]:
    """Le vrai classement refusé pour UNE coquille de la source (matchs joués != V+N+D sur une seule ligne, tout le reste cohérent) alors qu'un
    tableau au moins deux fois plus petit (poule de promotion) est sain : on publie le grand, tel quel, avec l'incohérence signalée
    (`matchs_incoherents`). Cas réel : Liga 1952-53. None sinon."""
    if not taille_saine:
        return None
    for _, b in cands:
        if len(b) < 2 * taille_saine:
            continue
        faux = [r for r in b if r["j"] != r["g"] + r["n"] + r["p"]]
        if len(faux) != 1:
            continue
        st, c = controler([{**r, "j": r["g"] + r["n"] + r["p"]} if r is faux[0] else r for r in b], v)
        if st == "illisible":
            continue
        c.pop("matchs_inegaux", None)
        r = faux[0]
        c["matchs_incoherents"] = [{"club": r["club"], "j": r["j"], "g": r["g"], "n": r["n"], "p": r["p"]}]
        return b, c
    return None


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
    grand = _grand_tableau(cands, v, max((len(u[1]) for u in uniques), default=0))
    if grand:
        return "ecarts_points", grand[0], grand[1], []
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
# Nettoyage des noms et des mentions (scories du wikicode) : l'identité d'un club ne repose JAMAIS sur le nom, mais un nom propre évite
# qu'une espace insécable ou un fragment de modèle fasse deux « clubs » dans l'affichage. Rien n'est inventé : on retire ce qui n'est pas du texte.
# ------------------------------------------------------------------------------
_NBSP = re.compile(r"&nbsp;?|&#160;?|&#xa0;?", re.I)
_BLANCS = re.compile(r"[\s\u00a0\u2007\u2009\u200a\u200b\u202f]+")
_FLECHES = "↓↑⇓⇑⬇⬆▼▲"
_ORDINAL = re.compile(r"\{\{\s*(\d+\s*(?:er|re|ère|e|è|ᵉ|ème)|[IVX]+\s*(?:er|re)?)\s*\}\}", re.I)   # {{1er}} = « 1er » (Naval 1er Mai)
_LIEN_TXT = re.compile(r"\[\[([^\]|]*)(?:\|([^\]]*))?\]\]")
_CLE_FILE = re.compile(r"^(?:fichier|file|image)\s*:", re.I)
LONGUEUR_MAX_CLUB = 70       # mesuré : le plus long nom de club publié = 47 caractères ; au-delà, c'est une note de bas de page


def nettoyer_texte(s: Any) -> str:
    """Espaces insécables (caractère ou `&nbsp` avec / sans « ; »), blancs doubles et de bord."""
    return _BLANCS.sub(" ", _NBSP.sub(" ", str(s or ""))).strip()


def nettoyer_nom(nom: Any) -> Tuple[str, str]:
    """(nom propre, flèches). Retire les liens `[[a|b]]` (garde le texte affiché), les modèles (`{{1er}}` garde « 1er »), les flèches de
    promotion / relégation (rendues à part : elles sont une MENTION), les blancs en trop. Un fragment non fermé (`}}`) reste : la ligne
    n'est alors pas un club (`est_un_club`)."""
    s = _LIEN_TXT.sub(lambda m: m.group(2) if m.group(2) is not None else m.group(1), str(nom or ""))
    s = _ORDINAL.sub(lambda m: m.group(1), s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    fleches = "".join(c for c in s if c in _FLECHES)
    s = "".join(c for c in s if c not in _FLECHES and c not in "→←")
    return nettoyer_texte(s), fleches


def nettoyer_mention(m: Any) -> str:
    """Mention d'une cellule de club sans scories (liens, modèles, `&nbsp`, `|…}}`, apostrophes isolées, ponctuation seule). Les vraies
    mentions (P promu, T tenant du titre, C vainqueur de coupe, ↓ relégué, « déclassé », -3 points…) sont conservées telles quelles."""
    s = _LIEN_TXT.sub(lambda t: t.group(2) if t.group(2) is not None else t.group(1), str(m or ""))
    s = re.sub(r"\{\{[^{}]*\}\}", " ", s)
    s = s.replace("{{", " ").replace("}}", " ")
    s = nettoyer_texte(s)
    s = re.sub(r"^[|.\s]+", "", s)                 # « |Issu de DDR-Oberliga » : paramètre de modèle resté en tête
    s = " ".join(t for t in s.split(" ") if t not in ("'", "''", "|", "-", "–", "."))
    return nettoyer_texte(s)


def est_un_club(nom: str) -> bool:
    """Faux pour une ligne qui n'est pas un club (note de bas de page prise pour un nom : « se retire du championnat… }} »)."""
    return bool(nom) and len(nom) <= LONGUEUR_MAX_CLUB and not re.search(r"[{}|\[\]]", nom)


def _tableaux_saison(sv: Dict[str, Any]) -> List[List[Dict[str, Any]]]:
    """Les tableaux d'une saison : `rows` s'il existe, puis chaque poule (liste de lignes)."""
    out = [sv["rows"]] if sv.get("rows") else []
    out += [p["rows"] for p in sv.get("poules") or [] if p.get("rows")]
    return out


def _tableaux_page(sv: Dict[str, Any]) -> List[List[Dict[str, Any]]]:
    """Les tableaux que la page affiche d'une saison : les poules non vides s'il y en a (`poulesDe`), sinon `rows`."""
    poules = [p["rows"] for p in sv.get("poules") or [] if p.get("rows")]
    return poules if poules else ([sv["rows"]] if sv.get("rows") else [])


def assainir_fichier(fichier: Dict[str, Any]) -> Dict[str, int]:
    """Nettoie EN PLACE les lignes déjà publiées (idempotent) : noms, `club_wiki`, mentions ; un lien d'image pris pour le club
    (`club: "12px"`, `club_wiki: "Fichier:…"`, vrai club dans la mention : nzl 2014) est remis en ordre ; une ligne qui n'est pas un club
    est ÉCARTÉE du tableau (notée dans `controles.lignes_ecartees`, jamais perdue en silence). Rang, ordre, points et buts ne sont jamais
    touchés. Renvoie des compteurs."""
    n = {"noms": 0, "mentions": 0, "wiki": 0, "images": 0, "ecartees": 0}
    for sv in (fichier.get("saisons") or {}).values():
        ecartees: List[Dict[str, Any]] = []
        for tab_cle in ["rows"] + [("poule", i) for i in range(len(sv.get("poules") or []))]:
            lignes = sv.get("rows") if tab_cle == "rows" else sv["poules"][tab_cle[1]].get("rows")
            if not lignes:
                continue
            gardees = []
            for r in lignes:
                avant_nom, avant_m, avant_w = r.get("club"), r.get("mention"), r.get("club_wiki")
                nom, fleches = nettoyer_nom(r.get("club"))
                mention = nettoyer_mention(" ".join(filter(None, [r.get("mention"), fleches])))
                wiki = nettoyer_texte(r.get("club_wiki")) if r.get("club_wiki") else ""
                if wiki and _CLE_FILE.match(wiki):
                    avant_m = _LIEN_IMAGE.sub("", str(avant_m or "")).strip()                    # l'image (drapeau, maillot) a pris la place du club
                    lien = _LIEN_TXT.fullmatch(str(avant_m or "").strip())
                    if lien:                                           # le vrai club est le lien de la mention
                        nom, wiki, mention = nettoyer_texte(lien.group(2) if lien.group(2) is not None else lien.group(1)), nettoyer_texte(lien.group(1)), ""
                    elif nom.endswith("px") or not nom:                # texte seul : c'est le nom, sans article
                        nom, wiki, mention = nettoyer_texte(avant_m), "", ""
                    else:
                        wiki = ""
                    n["images"] += 1
                if not est_un_club(nom):
                    ecartees.append({"rang": r.get("rang"), "texte": nettoyer_texte(avant_nom)[:160]})
                    n["ecartees"] += 1
                    continue
                if nom != avant_nom:
                    r["club"] = nom
                    n["noms"] += 1
                if (mention or None) != (avant_m or None):
                    if mention:
                        r["mention"] = mention
                    else:
                        r.pop("mention", None)
                    n["mentions"] += 1
                if wiki != (avant_w or ""):
                    if wiki:
                        r["club_wiki"] = wiki
                    else:
                        r.pop("club_wiki", None)
                    n["wiki"] += 1
                gardees.append(r)
            if len(gardees) != len(lignes):
                if tab_cle == "rows":
                    sv["rows"] = gardees
                else:
                    sv["poules"][tab_cle[1]]["rows"] = gardees
        if ecartees:
            sv.setdefault("controles", {})["lignes_ecartees"] = ecartees[:10]
    return n


# ------------------------------------------------------------------------------
# Identité d'un club dans un historique : une clé STABLE (`cle`) par ligne, jamais déduite d'une ressemblance de noms
# ------------------------------------------------------------------------------
JOURS_QID = 180            # un article relu après 180 jours (30 pour un article sans élément Wikidata)
PAUSE_API = 2.2


def langue_source(source: Any) -> str:
    """« Wikipédia FR » -> « fr » ; ESPN / FotMob / inconnu -> « » (pas d'article)."""
    s = str(source or "")
    return s.split()[-1].lower() if s.startswith("Wikipédia ") else ""


def titre_utilisable(titre: str) -> bool:
    """Un titre avec ancre (`Club#Section`) désigne une section d'un AUTRE article : jamais un élément de club."""
    return bool(titre) and "#" not in titre and not _CLE_FILE.match(titre)


def parse_qids(rep: Any, titres: List[str]) -> Dict[str, Dict[str, Any]]:
    """Réponse MediaWiki `prop=pageprops&redirects=1` -> {titre demandé: {qid | None, titre: titre FINAL après redirections}}.
    Un titre dont la page n'existe pas (`missing`) ou sans `wikibase_item` : qid None."""
    q = (rep or {}).get("query") or {}
    suite = {r.get("from"): r.get("to") for liste in (q.get("normalized") or [], q.get("redirects") or []) for r in liste}
    pages = {p.get("title"): p for p in q.get("pages") or [] if isinstance(p, dict)}
    out: Dict[str, Dict[str, Any]] = {}
    for t in titres:
        c, k = t, 0
        while c in suite and k < 5:
            c, k = suite[c], k + 1
        p = pages.get(c) or {}
        qid = (p.get("pageprops") or {}).get("wikibase_item")
        out[t] = {"qid": qid if isinstance(qid, str) and re.fullmatch(r"Q\d+", qid) else None, "titre": c}
    return out


def interroger_qids(lang: str, titres: List[str], get: Any = None) -> Optional[Dict[str, Dict[str, Any]]]:
    """Titres d'articles -> élément Wikidata, 50 titres par requête MediaWiki (redirections suivies), pause entre requêtes et attente du
    `Retry-After` en cas de 429 (`_http_json`). None si une requête échoue (rien n'est alors enregistré pour cette langue)."""
    get = get or _http_json
    out: Dict[str, Dict[str, Any]] = {}
    for k in range(0, len(titres), 50):
        lot = titres[k:k + 50]
        time.sleep(PAUSE_API)
        REQUETES["wiki"] += 1
        q = urllib.parse.urlencode({"action": "query", "prop": "pageprops", "ppprop": "wikibase_item", "redirects": "1",
                                    "format": "json", "formatversion": "2", "titles": "|".join(lot)})
        d = get(f"https://{lang}.wikipedia.org/w/api.php?{q}")
        if d is None:
            return None
        out.update(parse_qids(d, lot))
    return out


def titres_a_resoudre(fichiers: List[Dict[str, Any]], cache: Dict[str, Dict[str, Any]], aujourdhui: dt.date) -> Dict[str, List[str]]:
    """{langue: titres} absents du cache `wiki_qid.json` (ou périmés) pour les lignes de Wikipédia des historiques."""
    besoin: Dict[str, set] = {}
    for f in fichiers:
        for sv in (f.get("saisons") or {}).values():
            lang = langue_source(sv.get("source"))
            if not lang:
                continue
            for tab in _tableaux_saison(sv):
                for r in tab:
                    t = r.get("club_wiki")
                    if not t or not titre_utilisable(t):
                        continue
                    c = cache.get(f"{lang}|{t}")
                    if not c:
                        besoin.setdefault(lang, set()).add(t)
                        continue
                    try:
                        age = (aujourdhui - dt.date.fromisoformat(str(c.get("maj"))[:10])).days
                    except ValueError:
                        age = 9999
                    if age >= (30 if c.get("qid") is None else JOURS_QID):
                        besoin.setdefault(lang, set()).add(t)
    return {lang: sorted(t) for lang, t in besoin.items()}


def completer_cache_qids(fichiers: List[Dict[str, Any]], cache: Dict[str, Dict[str, Any]], aujourdhui: dt.date,
                         budget_s: float = 240.0, get: Any = None) -> Dict[str, int]:
    """Résout dans `cache` (format de `championnats/clubs/wiki_qid.json` : {"lang|titre": {qid, maj, titre?}}) les articles qui manquent,
    dans la limite de `budget_s` ; un échec garde l'entrée précédente. Jamais bloquant."""
    debut = time.monotonic()
    n = {"resolus": 0, "restants": 0}
    maintenant = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for lang, titres in titres_a_resoudre(fichiers, cache, aujourdhui).items():
        for k in range(0, len(titres), 50):
            if time.monotonic() - debut > budget_s:
                n["restants"] += len(titres) - k
                break
            lot = titres[k:k + 50]
            res = interroger_qids(lang, lot, get)
            if res is None:
                print(f"[WARN] Historique des classements : Wikipédia {lang} illisible, éléments précédents conservés")
                n["restants"] += len(titres) - k
                break
            for t in lot:
                x = res.get(t) or {}
                cache[f"{lang}|{t}"] = {"qid": x.get("qid"), "maj": maintenant, **({"titre": x["titre"]} if x.get("titre") and x["titre"] != t else {})}
                n["resolus"] += 1
    return n


# ------------------------------------------------------------------------------
# Titres : qui est champion d'une saison (jamais d'office quand la source ne le dit pas)
# ------------------------------------------------------------------------------
_RX_EXCLU = re.compile(r"reléga|relegat|promotion|promocional|descenso|reclasificatorio|qualification|clasificatorio|pré-|premier tour|première phase|"
                       r"first (stage|phase|round)|second (stage|phase)|deuxième phase|seconde phase|phase régulière|"
                       r"^(groupe|group|grp|poule [a-z0-9]\b)|^(first|second) \w$|matchs? (aller|retour)|tournoi (aller|retour)|^(north|south)$|"
                       r"(northern|central|wellington|canterbury|southern) premier", re.I)
_RX_TITRE = re.compile(r"final standings|classement (final|général)|poule (pour le )?titre|poule finale|championship (group|round)|hexagonal final|"
                       r"zona campeonato|campeonato uruguayo|copa campeonato", re.I)
_RX_TOURNOI = re.compile(r"apertura|clausura|ouverture|clôture|invierno|verano|finalizaci|metropolitano|nacional", re.I)
_RX_AGREG = re.compile(r"cumul|aggregate|aggerate|overall", re.I)


def _poule_de_titre(poules: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], str]:
    """Les poules (tableaux) dont le CLUB EN TÊTE est champion, d'après leur NOM publié ; ([], raison) si la source ne l'identifie pas. Règles :
    (1) un seul tableau = lui ; (2) une seule poule nommée « finale / titre / championship / final standings… » = elle ; (3) une seule poule
    qui reste une fois écartées celles de relégation, de qualification, de groupes et de phases préalables = elle ; (4) uniquement des tournois
    (Apertura / Clausura, Ouverture / Clôture, Invierno / Verano, Metropolitano / Nacional : chacun donne un titre) = chacun, le classement cumulé
    n'étant pas un titre ; (5) sinon rien : « non départagé »."""
    if len(poules) == 1:
        return poules, ""
    noms = [p.get("nom") or "" for p in poules]
    restantes = [p for p in poules if not _RX_EXCLU.search(p.get("nom") or "")]
    titre = [p for p in restantes if _RX_TITRE.search(p.get("nom") or "")]
    if len(titre) == 1:
        return titre, ""
    if len(restantes) == 1:
        return restantes, ""
    tournois = [p for p in restantes if _RX_TOURNOI.search(p.get("nom") or "") and not _RX_AGREG.search(p.get("nom") or "")]
    autres = [p for p in restantes if p not in tournois and not _RX_AGREG.search(p.get("nom") or "")]
    if tournois and not autres:
        return tournois, ""
    return [], "poules : " + " / ".join(noms)


# Championnats dont la formule n'a JAMAIS comporté de play-off de titre sur la période de nos fichiers : le 1er du tableau y est le champion, même sans
# palmarès pour la saison. Partout ailleurs (play-offs, finales, tournois, poules) une saison sans palmarès lu est « non départagée ».
SANS_PLAYOFFS = {"pl", "liga", "bl", "fl1", "sa", "por", "ned", "eng2"}
# Deuxièmes divisions à groupes : un palmarès qui cite plusieurs clubs pour une saison désigne des vainqueurs de GROUPES, pas un champion unique.
D2_GROUPES = {"fl2", "fl3", "ll2", "bl2", "sb"}


def attribuer_titres(saisons: Dict[str, Dict[str, Any]], departages: Dict[str, Dict[str, Any]], palmares: Optional[Dict[str, Any]] = None,
                     ligue: Optional[str] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(champions, non_departages). Ordre de décision, saison par saison :
    1. le PALMARÈS Wikipédia (`palmares` = fichier `championnats/historique/champions/<ligue>.json`, source indépendante du tableau) PRIME : champion(s) =
       clubs qu'il cite (titre partagé = plusieurs) ; « non attribué / annulé » = saison SANS champion (entrée `{s, statut, texte}`, jamais comptée) ;
       2e division à groupes (`D2_GROUPES`) avec plusieurs clubs = vainqueurs de groupes : on passe au départage manuel ;
    2. la table MANUELLE `departages` (barrage, titre partagé lus sur la page de la saison) ;
    3. le tableau : le 1er (règle des égalités et des poules ci-dessous), SEULEMENT si la formule de la championnat n'a jamais eu de play-off de titre
       (`SANS_PLAYOFFS`) ; sinon la saison est « non départagée » (« palmarès non lu pour cette saison ») : le 1er d'une saison régulière n'est pas
       un champion.
    `champions` = [{s, cle, club, source: palmares|tableau|departage, qid?, titre?, mention?, p?, retire?}] (`retire` : titre retiré, jamais compté) ;
    `non_departages` = [{s, raison, clubs[]}]. Pour le tableau : égalité au rang 1 = aucun titre d'office, plusieurs poules = seule la poule du titre."""
    champs: List[Dict[str, Any]] = []
    nd: List[Dict[str, Any]] = []
    pal = (palmares or {}).get("saisons") or {}
    for s in sorted(set(saisons) | set(pal)):
        sv = saisons.get(s)
        if sv is None:
            continue
        pe = pal.get(s)
        if pe:
            vrais = [x for x in pe if x.get("club")]
            if not vrais:
                champs.append({"s": s, "statut": pe[0].get("statut") or "non_attribue", "texte": pe[0].get("texte") or "", "source": "palmares"})
                continue
            if not (ligue in D2_GROUPES and len({x.get("titre") or x["club"] for x in vrais}) > 1):
                for x in vrais:
                    y: Dict[str, Any] = {"s": s, "cle": None, "club": x["club"], "source": "palmares"}
                    for k in ("qid", "titre", "tournoi", "retire"):
                        if x.get(k):
                            y[k] = x[k]
                    champs.append(y)
                continue
        tabs = _tableaux_page(sv)
        dep = (departages.get(s) or {}).get("champions")
        if dep is not None and tabs:
            tete = [r for t in tabs for r in t if r.get("rang") == 1 and r.get("club") in dep]
            for r in tete:
                champs.append({"s": s, "cle": r.get("cle"), "club": r.get("club"), "source": "departage"})
            if tete:
                continue
        if not tabs:
            continue
        if ligue not in SANS_PLAYOFFS:
            nd.append({"s": s, "raison": ("2e division à groupes : plusieurs vainqueurs de groupe dans le palmarès" if pe else
                                          "palmarès non lu pour cette saison et formule pouvant comporter des play-offs : le 1er du tableau n'est pas forcément le champion"),
                       "clubs": [r.get("club") for t in tabs for r in t if r.get("rang") == 1][:6]})
            continue
        poules = [p for p in sv.get("poules") or [] if p.get("rows")] or [{"nom": "", "rows": sv["rows"]}]
        choisies, raison = _poule_de_titre(poules)
        if not choisies:
            nd.append({"s": s, "raison": raison, "clubs": [r.get("club") for p in poules for r in p["rows"] if r.get("rang") == 1][:8]})
            continue
        for p in choisies:
            tete = [r for r in p["rows"] if r.get("rang") == 1]
            if not tete:                                               # le tableau publié n'a pas de 1er (ligne absente de la source) : signalé, jamais deviné
                nd.append({"s": s, "raison": "le 1er du classement manque dans la source", "clubs": []})
                continue
            if len(tete) > 1:                                          # égalité au rang 1 : jamais de titre d'office
                nd.append({"s": s, "raison": "égalité au rang 1 (barrage ou titre partagé non tranché par la source)",
                           "clubs": [r.get("club") for r in tete]})
                continue
            for r in tete:
                x2: Dict[str, Any] = {"s": s, "cle": r.get("cle"), "club": r.get("club"), "source": "tableau"}
                if len(choisies) > 1 and p.get("nom"):
                    x2["p"] = p["nom"]
                if r.get("mention"):
                    x2["mention"] = r["mention"]
                if re.search(r"d[ée]class|retir", r.get("mention") or "", re.I):
                    x2["retire"] = True
                champs.append(x2)
    return champs, nd


def controle_palmares(palmares: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Total lu saison par saison comparé au décompte écrit sur la MÊME page (`officiels`). Concorde si le total de toute la page, ou celui du seul
    périmètre publié (la page compte parfois depuis une autre date), égale le décompte. None = la page n'a pas les deux (aucun contrôle possible)."""
    lus = [o for o in palmares.get("officiels") or [] if o.get("calcule") is not None]
    if not lus:
        return None
    faux = [o for o in lus if o["officiel"] not in (o["calcule"], o.get("calcule_periode"))]
    return {"total": len(lus), "concordants": len(lus) - len(faux),
            "ecarts": [{"club": o["club"], "calcule": o["calcule"], "officiel": o["officiel"]} for o in sorted(faux, key=lambda o: -o["officiel"])[:5]]}


# Preuve « champion » : seuls les mots DISTINCTIFS d'un nom comptent. Liste volontairement courte (formes juridiques et articles) : « city », « united »,
# « real », « atlético », « sporting » distinguent des clubs et ne sont jamais ignorés.
_TRANSLIT = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "Ae", "œ": "oe", "ß": "ss", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ð": "d", "þ": "th", "ı": "i"})
_GENERIQUES = {"fc", "sc", "ac", "cf", "cd", "ca", "sk", "fk", "bk", "kv", "kf", "nk", "sv", "afc", "fbc", "club", "clube", "football", "futbol", "foot",
               "calcio", "deportivo", "sportif", "sportive", "al", "el", "de", "del", "la", "le", "les", "da", "do", "das", "dos", "the", "and"}


def mots_distinctifs(nom: Any) -> set:
    s = re.sub(r"\([^)]*\)", " ", str(nom or "")).translate(_TRANSLIT)
    return {w for w in _norm(s).split() if len(w) > 1 and w not in _GENERIQUES}


def _mot_proche(a: str, b: str) -> bool:
    """Mots égaux, ou préfixe commun d'au moins 4 lettres couvrant les trois quarts du plus court (« lyon » / « lyonnais »)."""
    n = len(os.path.commonprefix([a, b]))
    return a == b or (n >= 4 and n >= 0.75 * min(len(a), len(b)))


def noms_concordants(a: Any, b: Any) -> bool:
    """TOUS les mots distinctifs du nom le plus court se retrouvent dans l'autre."""
    x, y = mots_distinctifs(a), mots_distinctifs(b)
    if len(x) > len(y):
        x, y = y, x
    return bool(x) and all(any(_mot_proche(m, n) for n in y) for m in x)


def _concorde(r: Dict[str, Any], champion: Dict[str, Any]) -> bool:
    return any(noms_concordants(a, b) for a in (r.get("club"), r.get("club_wiki")) for b in (champion.get("club"), champion.get("titre")) if a and b)


def restaurer_douteux(fichier: Dict[str, Any]) -> None:
    """Remet en place les tableaux écartés par `ecarter_douteux` : le jugement est refait à chaque identification (idempotent)."""
    for sv in (fichier.get("saisons") or {}).values():
        if "statut_lecture" not in sv:
            continue
        avant = sv.pop("statut_lecture")
        if avant is None:
            sv.pop("statut", None)
        else:
            sv["statut"] = avant
        sv.pop("douteux", None)
        sv["rows"] = sv.pop("rows_douteux", [])
        if "poules_douteux" in sv:
            sv["poules"] = sv.pop("poules_douteux")


def ecarter_douteux(saisons: Dict[str, Dict[str, Any]], palmares: Optional[Dict[str, Any]], racine: Any, comp_q: Any) -> List[Dict[str, Any]]:
    """Tableau publié qui n'est pas celui du championnat (poule de promotion, de barrage, autre division). Écarté seulement si, cumulativement :
    le champion du palmarès a un élément Wikidata ; il n'est relié à aucune ligne ; aucun nom ne concorde ; et soit TOUTES les lignes ont un élément
    connu différent, soit le tableau compte moins de 70 % du plus petit des deux tableaux voisins. La saison passe en `statut: douteux` (raison dans
    `douteux`), les lignes sont gardées dans `rows_douteux` / `poules_douteux` : records, classements et parcours ne les voient plus."""
    pal = (palmares or {}).get("saisons") or {}
    ordre = sorted(s for s, sv in saisons.items() if _tableaux_saison(sv))
    lignes = {s: [r for t in _tableaux_saison(saisons[s]) for r in t] for s in ordre}
    taille = {s: sum(len(t) for t in _tableaux_page(saisons[s])) for s in ordre}
    champions = {s: [x for x in pal.get(s) or [] if x.get("club") and not x.get("retire")] for s in ordre}
    # candidats : champion identifié (élément Wikidata) qu'aucune ligne ne porte, ni par identité ni par le nom
    candidats = {s for s, ch in champions.items() if ch and all(x.get("qid") for x in ch)
                 and not any(racine(r, x) or _concorde(r, x) for r in lignes[s] for x in ch)}
    juges: List[Tuple[str, str]] = []
    for i, s in enumerate(ordre):
        if s not in candidats:
            continue
        # tableaux voisins FIABLES : le premier avant et après qui n'est pas lui-même candidat (Belgique 2016-19 : trois poules de play-off de suite)
        voisins = [next((ordre[j] for j in plage if ordre[j] not in candidats), None) for plage in (range(i - 1, -1, -1), range(i + 1, len(ordre)))]
        voisins = [v for v in voisins if v]
        qids = {x["qid"] for x in champions[s]}
        elements = [comp_q(r) for r in lignes[s]]
        noms = ", ".join(sorted({x["club"] for x in champions[s]}))
        petit = min((taille[v] for v in voisins), default=0)
        inconnues = [e for e in elements if not e]
        # toutes les lignes sont d'autres clubs ; une seule sans élément est tolérée sur un grand tableau qui ne partage presque aucun club avec ses voisins
        autres = not any(e & qids for e in elements) and (not inconnues or (
            len(inconnues) == 1 and len(elements) >= 10 and voisins and all(
                len({r.get("cle") for r in lignes[s]} & {r.get("cle") for r in lignes[v]}) < 0.5 * len(lignes[s]) for v in voisins)))
        if petit and taille[s] < 0.7 * petit:
            juges.append((s, f"{taille[s]} clubs contre {petit} au moins les saisons voisines, champion du palmarès ({noms}) absent"))
        elif autres:
            juges.append((s, f"champion du palmarès ({noms}) absent : les lignes sont d'autres clubs (éléments Wikidata)"))
    out = []
    for s, raison in juges:                                             # après le jugement : les tailles voisines sont celles d'origine
        sv = saisons[s]
        sv["statut_lecture"] = sv.get("statut")
        sv["statut"], sv["douteux"] = "douteux", raison
        sv["rows_douteux"] = sv.get("rows") or []
        sv["rows"] = []
        if sv.get("poules"):
            sv["poules_douteux"] = sv.pop("poules")
        out.append({"s": s, "raison": raison, "source": sv.get("source")})
    return out


def identifier_fichier(fichier: Dict[str, Any], cache: Dict[str, Dict[str, Any]], liens: Optional[Dict[str, str]] = None,
                       alias: Optional[Dict[str, Dict[str, Any]]] = None,
                       redirections: Optional[Dict[str, str]] = None,
                       departages: Optional[Dict[str, Dict[str, Any]]] = None,
                       palmares: Optional[Dict[str, Any]] = None, ligue: Optional[str] = None,
                       qid_fiches: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Pose sur chaque ligne d'un historique une identité de club STABLE (`cle`) et, quand l'article de la ligne a un élément Wikidata, `qid`.
    Deux lignes ne sont réunies que sur une PREUVE : même `espn_id`, même `fm_id`, même élément Wikidata de l'article (`cache` : redirections
    déjà suivies par MediaWiki, `pageprops.wikibase_item`) ou même titre d'article dans la même langue. Jamais sur la ressemblance des noms ;
    deux lignes sans identifiant ne se réunissent que si leur nom est IDENTIQUE (comme avant). Gardes : un élément Wikidata porté par deux
    lignes d'un MÊME tableau (page de ville, article commun…) n'est pas utilisé ; une réunion qui donnerait deux `espn_id`, deux `fm_id` ou
    deux éléments à un même club est refusée et listée. Les clubs successeurs / refondés (éléments distincts) restent distincts.
    `liens` = {article: fiche « espn-<id> » / « fm-<id> »} de `championnats/clubs/liens_historique.json` (même élément Wikidata que la fiche : preuve
    déjà établie par `encyclo_ligues`) : une ligne qui n'a pas d'identifiant de source en reçoit celui de sa fiche.
    `alias` = {nom publié EXACT: {id: « espn-<id> » / « fm-<id> », valide_le, preuve}} du championnat (`alias_clubs_historique.json`, MANUEL,
    chaque entrée sourcée) : seule autre façon de réunir des lignes sans identifiant.
    `redirections` = {nom écrit en clair: QID} (`resoudre_noms_nus` : le NOM EXACT est une redirection Wikipédia vers un article dont l'élément est
    un club de football) : appliqué à une ligne sans identifiant NI article SEULEMENT si cet élément est déjà porté par des lignes liées du même
    championnat (la redirection ne fait que relier la ligne nue à un club déjà établi ; jamais d'élément nouveau). Preuve « redirection ».
    `qid_fiches` = {« espn-<id> » / « fm-<id> »: QID} (élément Wikidata de la fiche du club, déjà vérifié par `encyclo_ligues`) : relie les lignes
    à identifiant de source aux lignes et au palmarès qui citent l'article (même élément). Appliqué en dernier ; un conflit est refusé et listé.
    `departages` = {saison: {champions: [noms publiés], source, verifie_le}} du championnat (`departages_titres.json`, MANUEL, sourcé) : seule façon
    d'attribuer un titre quand le classement publié met plusieurs clubs au rang 1 (barrage, titre partagé) ; sinon la saison est listée dans
    `non_departages` et AUCUN titre n'est attribué.
    Clé : `espn-<id>`, sinon `fm-<id>`, sinon l'élément Wikidata (`Q…`), sinon `wiki:<langue>:<article>`, sinon `nom:<nom>`.
    Pose aussi `clubs` {cle: {nom (le plus récent), noms[] si plusieurs, id, qid, wiki[], titres}} pour les clubs classés 1er.
    Preuve « champion » (en dernier) : saison à un seul champion au palmarès (ou un par tournoi, sans ambiguïté), ligne 1re du tableau de la saison
    (ou de la poule du tournoi), noms concordants (`noms_concordants`) et aucune autre ligne concordante : la ligne est réunie à l'élément du
    palmarès, sauf éléments ou identifiants différents (refus listé) ; la ligne porte `preuve: "champion"`. Les tableaux qui ne sont pas celui du
    championnat sont ensuite écartés (`ecarter_douteux`), et une ligne qui pourrait être le champion non relié porte `titre_inconnu`.
    Renvoie un compte rendu {clubs, fusions[], conflits[], collisions[], champions_unis[], champions_refuses[], douteux[]} (contrôle humain)."""
    restaurer_douteux(fichier)
    saisons = fichier.get("saisons") or {}
    ordre = sorted(saisons)                                            # ancien -> récent (clés « AAAA-AA » : tri alphabétique = chronologique)
    lignes: List[Tuple[str, int, Dict[str, Any], str]] = []          # (saison, n° de tableau, ligne, langue)
    qid_de: Dict[Tuple[str, str], Optional[str]] = {}
    for s in ordre:
        sv = saisons[s]
        lang = langue_source(sv.get("source"))
        for i, tab in enumerate(_tableaux_saison(sv)):
            for r in tab:
                lignes.append((s, i, r, lang))
                r.pop("cle", None)
                r.pop("qid", None)
                r.pop("qid_preuve", None)
                r.pop("preuve", None)
                r.pop("titre_inconnu", None)
                t = r.get("club_wiki")
                if lang and t and titre_utilisable(t):
                    q = (cache.get(f"{lang}|{t}") or {}).get("qid")
                    if q:
                        qid_de[(lang, t)] = q
    # garde : un élément porté par deux lignes d'un même tableau n'identifie pas un club
    par_tableau: Dict[Tuple[str, int, str], List[Dict[str, Any]]] = {}
    for s, i, r, lang in lignes:
        q = qid_de.get((lang, r.get("club_wiki") or ""))
        if q:
            par_tableau.setdefault((s, i, q), []).append(r)
    suspects = {q for (s, i, q), rs in par_tableau.items() if len(rs) > 1}
    etablis = {q for q in qid_de.values() if q not in suspects}
    etablis |= {x["qid"] for v in ((palmares or {}).get("saisons") or {}).values() for x in v if x.get("qid")}   # élément d'un champion du palmarès
    collisions = sorted({f"{q} ({s})" for (s, i, q), rs in par_tableau.items() if len(rs) > 1})

    parent: Dict[Any, Any] = {}
    ids: Dict[Any, Dict[str, set]] = {}

    def trouver(x: Any) -> Any:
        parent.setdefault(x, x)
        ids.setdefault(x, {"e": set(), "f": set(), "q": set()})
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    conflits: List[Dict[str, Any]] = []

    def unir(a: Any, b: Any, ctx: str) -> bool:
        ra, rb = trouver(a), trouver(b)
        if ra == rb:
            return True
        for k in "efq":
            if len(ids[ra][k] | ids[rb][k]) > 1:
                conflits.append({"contexte": ctx, "genre": {"e": "espn_id", "f": "fm_id", "q": "qid"}[k], "valeurs": sorted(ids[ra][k] | ids[rb][k])})
                return False
        parent[rb] = ra
        for k in "efq":
            ids[ra][k] |= ids[rb][k]
        return True

    def jeton(genre: str, valeur: str) -> Any:
        x = (genre, valeur)
        r = trouver(x)
        if genre in "efq":
            ids[r][genre].add(valeur)
        return x

    for s, i, r, lang in lignes:
        noeud = ("ligne", id(r))
        trouver(noeud)
        ctx = f"{s} {r.get('club')}"
        a_id = False
        if r.get("espn_id"):
            unir(noeud, jeton("e", str(r["espn_id"])), ctx); a_id = True
        if r.get("fm_id"):
            unir(noeud, jeton("f", str(r["fm_id"])), ctx); a_id = True
        q = qid_de.get((lang, r.get("club_wiki") or ""))
        if q and q not in suspects:
            r["qid"] = q
            if unir(noeud, jeton("q", q), ctx):
                a_id = True
            else:
                r.pop("qid", None)                                      # réunion refusée (conflit d'identifiants) : listée dans `conflits`
        elif q:
            r["qid"] = q                                                # l'élément est posé, jamais utilisé pour réunir (collision)
        if r.get("club_wiki") and lang:
            unir(noeud, ("w", lang, r["club_wiki"]), ctx); a_id = True
        fiche = (liens or {}).get(r.get("club_wiki") or "")
        if fiche and not r.get("espn_id") and not r.get("fm_id"):
            genre, _, ident = str(fiche).partition("-")
            if genre in ("espn", "fm") and ident:
                unir(noeud, jeton("e" if genre == "espn" else "f", ident), ctx); a_id = True
        al = (alias or {}).get(r.get("club") or "")
        if al and al.get("valide_le") and not r.get("espn_id") and not r.get("fm_id"):   # seules les entrées VALIDÉES servent
            genre, _, ident = str(al.get("id") or "").partition("-")
            if genre in ("espn", "fm") and ident:
                unir(noeud, jeton("e" if genre == "espn" else "f", ident), ctx); a_id = True
        if not a_id and not r.get("club_wiki"):
            q_red = (redirections or {}).get(r.get("club") or "")
            if q_red and q_red in etablis and unir(noeud, jeton("q", q_red), ctx):
                r["qid"] = q_red
                r["qid_preuve"] = "redirection"
                a_id = True
        if not a_id:
            unir(noeud, ("n", r.get("club") or ""), ctx)
    for s, i, r, lang in lignes:                                      # élément de la fiche du club : après toutes les preuves des lignes
        for genre, champ in (("espn", "espn_id"), ("fm", "fm_id")):
            q_f = (qid_fiches or {}).get(f"{genre}-{r[champ]}") if r.get(champ) else None
            if q_f and q_f not in suspects:
                unir(("ligne", id(r)), jeton("q", q_f), f"{s} {r.get('club')}")
    # champions du palmarès : un « nœud » par club cité (élément Wikidata, sinon article, sinon nom). Un élément partagé par deux lignes d'un même
    # tableau (club issu d'une fusion, page de ville) ne sert pas : le nom cité par le palmarès est alors seul retenu.
    def noeud_pal(x: Dict[str, Any]) -> Any:
        q, t = x.get("qid"), x.get("titre")
        article = ("w", "fr", t) if t else None
        if q and q not in suspects:
            if article in parent:
                unir(article, jeton("q", q), f"palmarès {x.get('club')}")
            return jeton("q", q)
        if article and (not q or _norm(t) == _norm(x.get("club"))):
            return article
        return ("pal", x.get("club") or "")

    pal_saisons = (palmares or {}).get("saisons") or {}
    par_saison: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    for s, i, r, lang in lignes:
        par_saison.setdefault(s, []).append((i, r))

    def tables_de(racine: Any) -> set:
        return {(s, i) for s, i, r, lang in lignes if trouver(("ligne", id(r))) == racine}

    for liste in pal_saisons.values():                                 # tous les nœuds avant les composantes (réunions article / élément)
        for x in liste:
            if x.get("club"):
                noeud_pal(x)
    champions_unis: List[Dict[str, Any]] = []
    champions_refuses: List[Dict[str, Any]] = []
    for s in ordre:
        champs = [x for x in pal_saisons.get(s) or [] if x.get("club") and not x.get("retire")]
        if not champs or s not in par_saison:
            continue
        if len(champs) > 1 and (ligue in D2_GROUPES or len({x.get("tournoi") for x in champs}) < len(champs) or not all(x.get("tournoi") for x in champs)):
            continue                                                  # titre partagé ou groupes : ambigu
        sv = saisons[s]
        poules = [p for p in sv.get("poules") or [] if p.get("rows")]
        for x in champs:
            if poules:
                cibles = [p["rows"] for p in poules if x.get("tournoi") and _norm(x["tournoi"]) in _norm(p.get("nom") or "")]
                tab = cibles[0] if len(cibles) == 1 else None
            else:
                tab = sv.get("rows")
            if not tab:
                continue
            noeud = noeud_pal(x)
            if any(trouver(("ligne", id(r))) == trouver(noeud) for _, r in par_saison[s]):
                continue                                              # déjà relié
            tete = [r for r in tab if r.get("rang") == 1]
            if len(tete) != 1 or not _concorde(tete[0], x):
                continue
            r = tete[0]
            if any(_concorde(z, x) for z in tab if z is not r) or any(_concorde(r, y) for y in champs if y is not x and y["club"] != x["club"]):
                continue
            ctx = {"s": s, "ligne": r.get("club"), "palmares": x.get("club")}
            a, b = trouver(("ligne", id(r))), trouver(noeud)
            q_ligne = sorted(ids[a]["q"]) or ([r["qid"]] if r.get("qid") else [])
            q_pal = x.get("qid")
            motif = ""
            if q_pal and q_ligne and q_pal not in q_ligne:
                motif = f"éléments différents : ligne {q_ligne[0]}, palmarès {q_pal}"
            elif any(len(ids[a][k] | ids[b][k]) > 1 for k in "efq"):
                motif = "identifiants différents"
            elif tables_de(a) & tables_de(b):
                motif = "deux lignes d'un même tableau"
            if motif:
                champions_refuses.append({**ctx, "motif": motif})
                continue
            unir(a, b, f"{s} {r.get('club')}")
            r["preuve"] = "champion"
            champions_unis.append(ctx)
    # composantes
    comp: Dict[Any, Dict[str, Any]] = {}
    for s, i, r, lang in lignes:
        c = comp.setdefault(trouver(("ligne", id(r))), {"lignes": [], "titres": set()})
        c["lignes"].append((s, i, r))
        if r.get("club_wiki") and lang:
            c["titres"].add((lang, r["club_wiki"]))
    for racine, c in comp.items():
        e, f, q = sorted(ids[racine]["e"]), sorted(ids[racine]["f"]), sorted(ids[racine]["q"])
        if e:
            cle = f"espn-{e[0]}"
        elif f:
            cle = f"fm-{f[0]}"
        elif q:
            cle = q[0]
        elif c["titres"]:
            lg, t = sorted(c["titres"])[0]
            cle = f"wiki:{lg}:{t}"
        else:
            cle = "nom:" + (c["lignes"][0][2].get("club") or "")
        c["cle"], c["e"], c["f"], c["q"] = cle, e, f, q
        for s, i, r in c["lignes"]:
            r["cle"] = cle
    def comp_du_champion(x: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return comp.get(trouver(noeud_pal(x)))

    def elements_ligne(r: Dict[str, Any]) -> set:
        return set(comp[trouver(("ligne", id(r)))]["q"]) | ({r["qid"]} if r.get("qid") else set())

    douteux = ecarter_douteux(saisons, palmares, lambda r, x: trouver(("ligne", id(r))) == trouver(noeud_pal(x)), elements_ligne)
    # titres : palmarès Wikipédia d'abord, puis départage manuel, puis tableau si la formule n'a pas de play-off (voir `attribuer_titres`)
    champions, non_departages = attribuer_titres(saisons, departages or {}, palmares, ligue)
    preuves_champion = {(u["s"], u["palmares"]) for u in champions_unis}
    noms_pal: Dict[str, Tuple[str, str]] = {}                          # cle d'un club du palmarès -> (saison, nom) le plus récent
    pal_clubs: Dict[str, Dict[str, Any]] = {}
    for ch in champions:
        if ch.get("source") != "palmares" or not ch.get("club"):
            continue
        q, t = ch.get("qid"), ch.get("titre")
        c_ch = comp_du_champion(ch)
        cle = c_ch["cle"] if c_ch else (q or (f"wiki:fr:{t}" if t else "nom:" + ch["club"]))
        ch["cle"] = cle
        if (ch["s"], ch["club"]) in preuves_champion:
            ch["preuve"] = "champion"
        if cle not in noms_pal or ch["s"] > noms_pal[cle][0]:
            noms_pal[cle] = (ch["s"], ch["club"])
        pal_clubs.setdefault(cle, {"qid": q, "wiki": set()})
        if t:
            pal_clubs[cle]["wiki"].add(t)
    cles_champions = {c["cle"] for c in champions if c.get("cle")}
    clubs: Dict[str, Dict[str, Any]] = {}
    fusions: List[Dict[str, Any]] = []
    for c in comp.values():
        noms: Dict[str, str] = {}                                      # nom -> dernière saison où il est utilisé
        for s, i, r in c["lignes"]:
            noms[r.get("club") or ""] = max(noms.get(r.get("club") or "", ""), s)
        recent = max(noms, key=lambda n: (noms[n], n))
        champion = c["cle"] in cles_champions
        if len(noms) > 1:
            fusions.append({"cle": c["cle"], "noms": {n: noms[n] for n in sorted(noms, key=lambda n: noms[n])},
                            "espn": c["e"], "fm": c["f"], "qid": c["q"], "titres_article": sorted(f"{lg}:{t}" for lg, t in c["titres"]),
                            "preuves": _preuves(c)})
        if champion:
            x: Dict[str, Any] = {"nom": noms_pal[c["cle"]][1] if c["cle"] in noms_pal else recent}
            if len(noms) > 1:
                x["noms"] = [n for n in sorted(noms, key=lambda n: (noms[n], n), reverse=True)]
            if c["e"]:
                x["id"] = f"espn-{c['e'][0]}"
            elif c["f"]:
                x["id"] = f"fm-{c['f'][0]}"
            if c["q"]:
                x["qid"] = c["q"][0]
            if not x.get("id") and c["titres"]:
                x["wiki"] = sorted({t for _, t in c["titres"]})
            clubs[c["cle"]] = x
    for cle in cles_champions - set(clubs):                            # club du palmarès sans aucune ligne reliée dans les tableaux de ce championnat
        pc = pal_clubs.get(cle) or {}
        x = {"nom": noms_pal[cle][1] if cle in noms_pal else cle}
        if pc.get("qid"):
            x["qid"] = pc["qid"]
        if pc.get("wiki"):
            x["wiki"] = sorted(pc["wiki"])
        clubs[cle] = x
    # champion relié à AUCUNE ligne de sa saison : la ligne qui pourrait être la sienne (1re ou nom concordant, sans élément ni identifiant prouvé
    # différent) ne vaut pas « 0 titre » mais « inconnu »
    for s in sorted({c["s"] for c in champions if c.get("cle") and not c.get("retire")}):
        lignes_s = [r for t in _tableaux_page(saisons[s]) for r in t] if s in saisons else []
        du_jour = [c for c in champions if c["s"] == s and c.get("cle") and not c.get("retire")]
        cles = {c["cle"] for c in du_jour}
        for c in du_jour:
            if any(r.get("cle") == c["cle"] for r in lignes_s):
                continue
            c_ch = comp_du_champion(c) if c.get("source") == "palmares" else None
            q_ch = set(c_ch["q"] if c_ch else []) | ({c["qid"]} if c.get("qid") else set())
            fiche = str((clubs.get(c["cle"]) or {}).get("id") or "")
            for r in lignes_s:
                if r.get("cle") in cles or not (r.get("rang") == 1 or _concorde(r, c)):
                    continue
                q_r = elements_ligne(r)
                autre = bool(q_ch and q_r and not (q_ch & q_r))
                genre, _, ident = fiche.partition("-")
                champ_id = {"espn": "espn_id", "fm": "fm_id"}.get(genre)
                autre = autre or bool(champ_id and r.get(champ_id) and str(r[champ_id]) != ident)
                if not autre:
                    r["titre_inconnu"] = True
    # désaccords palmarès / 1er du tableau (attendus avec des play-offs, suspects ailleurs) : comparaison d'IDENTITÉ (clé, élément) puis, pour le seul
    # signalement, mots du nom ; ne sert qu'à listing, jamais à réunir deux clubs
    ecarts: List[Dict[str, Any]] = []
    if palmares:
        for ch_s in sorted({c["s"] for c in champions if c.get("source") == "palmares" and c.get("club")}, reverse=True):
            tabs = _tableaux_page(saisons[ch_s]) if ch_s in saisons else []
            tete = [r for t in tabs for r in t if r.get("rang") == 1]
            if not tete or len(tabs) > 1:
                continue
            pal_s = [c for c in champions if c["s"] == ch_s and c.get("source") == "palmares" and c.get("club")]
            if any(r.get("cle") in {c["cle"] for c in pal_s} for r in tete):
                continue
            mots = lambda n: {w for w in re.findall(r"[a-z0-9]{3,}", _norm(n or "")) if w not in {"club", "football", "royal", "real", "sporting", "united"}}
            if any(mots(r.get("club")) & mots(c["club"]) for r in tete for c in pal_s):
                continue
            ecarts.append({"s": ch_s, "palmares": [c["club"] for c in pal_s], "tableau": [r.get("club") for r in tete]})
    fiche_du_qid = {q: fid for fid, q in (qid_fiches or {}).items()}
    for x in clubs.values():                                           # club du palmarès sans ligne à identifiant : fiche de MÊME élément Wikidata
        if not x.get("id") and x.get("qid") in fiche_du_qid:
            x["id"] = fiche_du_qid[x["qid"]]
    for ch in champions:
        if ch.get("cle") in clubs and not ch.get("retire"):
            clubs[ch["cle"]]["titres"] = clubs[ch["cle"]].get("titres", 0) + 1
    for x in clubs.values():
        x.setdefault("titres", 0)
    if clubs:
        fichier["clubs"] = dict(sorted(clubs.items()))
    else:
        fichier.pop("clubs", None)
    fichier["champions"] = sorted(champions, key=lambda c: c["s"], reverse=True)
    if palmares and (palmares.get("saisons") or {}):
        sp = [c["s"] for c in champions if c.get("source") == "palmares"]
        fichier["champions_source"] = {"source": palmares.get("source") or "Wikipédia", "page": palmares.get("page"), "url": palmares.get("url"),
                                       "licence": palmares.get("licence"), "maj": palmares.get("maj"),
                                       "du": min(sp) if sp else None, "au": max(sp) if sp else None,
                                       "saisons": len(set(sp)), "total": len(saisons)}
        ctrl = controle_palmares(palmares)
        if ctrl and ctrl["ecarts"]:
            # toutes les saisons connues et aucun club au-dessus du décompte de la page : les écarts s'expliquent par des titres d'avant la période
            officiels = palmares.get("officiels") or []
            ctrl["hors_periode"] = len(set(sp)) == len(saisons) and all(
                max(o.get("calcule_periode") or 0, max((x["titres"] for x in clubs.values() if o.get("qid") and x.get("qid") == o["qid"]), default=0)) <= o["officiel"]
                for o in officiels)
        if ctrl:
            fichier["champions_source"]["controle"] = ctrl
        fichier["ecarts_champion"] = ecarts
    else:
        fichier.pop("champions_source", None)
        fichier.pop("ecarts_champion", None)
    if non_departages:
        fichier["non_departages"] = sorted(non_departages, key=lambda c: c["s"], reverse=True)
    else:
        fichier.pop("non_departages", None)
    ill = sorted((s for s, sv in saisons.items() if not _tableaux_saison(sv)), reverse=True)
    fichier["illisibles"] = {"n": len(ill), "total": len(saisons), "saisons": ill}
    ecartees = sorted((s for s, sv in saisons.items() if sv.get("statut") == "douteux"), reverse=True)
    if ecartees:
        fichier["illisibles"]["douteux"] = ecartees
    return {"clubs": len(comp), "fusions": fusions, "conflits": conflits, "collisions": collisions,
            "champions_unis": champions_unis, "champions_refuses": champions_refuses, "douteux": douteux}


def _preuves(c: Dict[str, Any]) -> List[str]:
    """Genres de jetons portés par des lignes de NOMS différents de la composante : ce qui prouve la réunion."""
    par_nom: Dict[str, set] = {}
    for _, _, r in c["lignes"]:
        g = par_nom.setdefault(r.get("club") or "", set())
        if r.get("espn_id"):
            g.add("espn_id")
        if r.get("fm_id"):
            g.add("fm_id")
        if r.get("qid"):
            g.add("qid")
        if r.get("club_wiki"):
            g.add("article")
    prouves = []
    for genre in ("espn_id", "fm_id", "qid", "article"):
        if sum(1 for g in par_nom.values() if genre in g) >= 2:
            prouves.append(genre)
    return prouves


def resoudre_noms_nus(fichiers: List[Dict[str, Any]], cache: Dict[str, Dict[str, Any]], get: Any = None,
                      verifier_clubs: Any = None) -> int:
    """Complète `cache` pour les lignes SANS identifiant ni article dont le NOM EXACT est une redirection Wikipédia (même langue que la
    source de la saison) vers un article dont l'élément est un club de football (`verifier_clubs(qids) -> {qid: bool}` : P31/P279* club de
    football). Une page qui n'est pas une redirection (nom = titre d'article : « Avellino » = la ville), une page d'homonymie, un élément qui
    n'est pas un club : ignorés. Résultats gardés dans `cache` sous « langue|nom » {qid, maj, redirige: True, club: bool} (jamais redemandés).
    Renvoie le nombre de noms qui sont une redirection vers un club. Le rapprochement n'est ensuite appliqué que s'il tombe sur un club déjà établi du championnat (`identifier_fichier(redirections=…)`)."""
    get = get or _http_json
    a_voir: Dict[str, List[str]] = {}
    for f in fichiers:
        for sv in (f.get("saisons") or {}).values():
            lang = langue_source(sv.get("source"))
            if not lang:
                continue
            for tab in _tableaux_saison(sv):
                for r in tab:
                    nom = r.get("club") or ""
                    if nom and not r.get("club_wiki") and not r.get("espn_id") and not r.get("fm_id") and f"{lang}|{nom}" not in cache \
                            and nom not in a_voir.setdefault(lang, []):
                        a_voir[lang].append(nom)
    for lang, noms in a_voir.items():
        for k in range(0, len(noms), 50):
            lot = noms[k:k + 50]
            time.sleep(PAUSE_API)
            REQUETES["wiki"] += 1
            q = urllib.parse.urlencode({"action": "query", "prop": "pageprops", "ppprop": "wikibase_item|disambiguation", "redirects": "1",
                                        "format": "json", "formatversion": "2", "titles": "|".join(lot)})
            d = get(f"https://{lang}.wikipedia.org/w/api.php?{q}")
            if d is None:
                break
            res = parse_qids(d, lot)
            homonymie = {p.get("title") for p in ((d.get("query") or {}).get("pages") or []) if "disambiguation" in (p.get("pageprops") or {})}
            for nom in lot:
                r = res.get(nom) or {}
                ok = bool(r.get("qid")) and r.get("titre") != nom and r.get("titre") not in homonymie
                cache[f"{lang}|{nom}"] = {"qid": r.get("qid") if ok else None, "maj": dt.date.today().isoformat(), "titre": r.get("titre"), "redirige": ok}
    cand = sorted({e["qid"] for e in cache.values() if e.get("redirige") and e.get("qid") and "club" not in e})
    if cand and verifier_clubs:
        verif = verifier_clubs(cand) or {}
        for e in cache.values():
            if e.get("redirige") and e.get("qid") in verif:
                e["club"] = bool(verif[e["qid"]])
    return sum(1 for e in cache.values() if e.get("redirige") and e.get("club"))


def noms_nus_par_ligue(fichiers: Dict[str, Dict[str, Any]], cache: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """{ligue: {nom: QID}} d'après les entrées « langue|nom » {redirige: True, club: True} du cache."""
    out: Dict[str, Dict[str, str]] = {}
    for lg, f in fichiers.items():
        for sv in (f.get("saisons") or {}).values():
            lang = langue_source(sv.get("source"))
            for tab in _tableaux_saison(sv) if lang else []:
                for r in tab:
                    e = cache.get(f"{lang}|{r.get('club') or ''}") or {}
                    if e.get("redirige") and e.get("club") and e.get("qid") and not r.get("club_wiki"):
                        out.setdefault(lg, {})[r["club"]] = e["qid"]
    return out


ALIAS_FICHIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "alias_clubs_historique.json")
DEPARTAGES_FICHIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "departages_titres.json")


def lire_qid_fiches(base: str) -> Dict[str, str]:
    """{« espn-<id> » / « fm-<id> »: QID} d'après les fiches de club publiées et `qid_historique.json` ; un élément porté par deux fiches est écarté."""
    dossier = os.path.join(base, "clubs")
    out: Dict[str, str] = {}
    for fid, v in ((_lire(os.path.join(dossier, "qid_historique.json")) or {}).get("clubs") or {}).items():
        if v.get("qid"):
            out[fid] = v["qid"]
    for nom in (sorted(os.listdir(dossier)) if os.path.isdir(dossier) else []):
        if nom.startswith(("espn-", "fm-")) and nom.endswith(".json"):
            q = (((_lire(os.path.join(dossier, nom)) or {}).get("wikidata")) or {}).get("qid")
            if q:
                out[nom[:-5]] = q
    n: Dict[str, int] = {}
    for q in out.values():
        n[q] = n.get(q, 0) + 1
    return {k: q for k, q in out.items() if n[q] == 1}


def identifier_donnees(donnees: str, ligues: List[str], budget_s: float = 240.0, aujourdhui: Optional[dt.date] = None,
                       get_wiki: Any = None, resoudre: bool = True) -> Dict[str, Any]:
    """Nettoie (`assainir_fichier`) et identifie (`identifier_fichier`) les historiques déjà publiés de `ligues`, sans rien recollecter.
    Éléments Wikidata des articles : `championnats/clubs/wiki_qid.json` (cache de fiches_ligues, complété ici pour les articles qui manquent,
    `budget_s`) ; liens de fiche : `championnats/clubs/liens_historique.json` ; alias manuels : `alias_clubs_historique.json` du dépôt de code.
    Un fichier n'est réécrit que s'il change. Jamais bloquant pour la collecte (l'appelant attrape les exceptions)."""
    aujourdhui = aujourdhui or dt.date.today()
    base = os.path.join(donnees, "championnats")
    chemin_cache = os.path.join(base, "clubs", "wiki_qid.json")
    cache = _lire(chemin_cache) or {}
    avant_cache = dict(cache)
    liens = _lire(os.path.join(base, "clubs", "liens_historique.json")) or {}
    alias = _lire(ALIAS_FICHIER) or {}
    departages = _lire(DEPARTAGES_FICHIER) or {}
    qid_fiches = lire_qid_fiches(base)
    fichiers = {}
    for lg in ligues:
        f = _lire(os.path.join(base, "historique", f"{lg}.json"))
        if f and f.get("saisons"):
            fichiers[lg] = f
    for f in fichiers.values():
        restaurer_douteux(f)
        assainir_fichier(f)
    n_res = {"resolus": 0, "restants": 0}
    if resoudre:
        n_res = completer_cache_qids(list(fichiers.values()), cache, aujourdhui, budget_s, get_wiki)
    nus: Dict[str, Dict[str, str]] = {}
    if resoudre:
        try:
            import encyclo_ligues
            resoudre_noms_nus(list(fichiers.values()), cache, get_wiki, encyclo_ligues.verifier_clubs)
        except Exception as e:   # jamais bloquant : sans cette étape, seules les preuves d'identifiant et d'article servent
            print(f"[WARN] noms nus non résolus ({e})")
    nus = noms_nus_par_ligue(fichiers, cache)
    res_tot = {"ligues": len(fichiers), "ecrits": 0, "fusions": 0, "conflits": 0, "collisions": 0, **n_res}
    for lg, f in fichiers.items():
        chemin = os.path.join(base, "historique", f"{lg}.json")
        brut = _lire(chemin)
        pal = _lire(os.path.join(base, "historique", "champions", f"{lg}.json"))
        res = identifier_fichier(f, cache, liens.get(lg), alias.get(lg), nus.get(lg), departages.get(lg), pal, lg, qid_fiches)
        res_tot["fusions"] += len(res["fusions"])
        res_tot["conflits"] += len(res["conflits"])
        res_tot["collisions"] += len(res["collisions"])
        for c in res["conflits"][:5]:
            print(f"[WARN] {lg} : réunion refusée ({c['genre']} {c['valeurs']}) pour {c['contexte']}")
        for u in res["champions_unis"]:
            print(f"[CHAMPION] {lg} {u['s']} : ligne « {u['ligne']} » = palmarès « {u['palmares']} »")
        for u in res["champions_refuses"]:
            print(f"[CHAMPION] {lg} {u['s']} REFUSÉ : ligne « {u['ligne']} » / palmarès « {u['palmares']} » ({u['motif']})")
        for d in res["douteux"]:
            print(f"[DOUTEUX] {lg} {d['s']} ({d['source']}) : {d['raison']}")
        if f != brut:
            _ecrire(chemin, f)
            res_tot["ecrits"] += 1
    nouveaux = {k: v for k, v in cache.items() if avant_cache.get(k) != v}
    if nouveaux:   # relire juste avant d'écrire : les passages de fiches_ligues écrivent aussi ce fichier
        actuel = _lire(chemin_cache) or {}
        actuel.update(nouveaux)
        _ecrire(chemin_cache, actuel)
    print(f"[IDENTITE] {res_tot['ligues']} championnat(s), {res_tot['ecrits']} fichier(s) réécrit(s), {res_tot['fusions']} club(s) réunis de plusieurs noms, "
          f"{res_tot['conflits']} réunion(s) refusée(s), {res_tot['collisions']} élément(s) Wikidata ambigus ignorés, "
          f"{res_tot['resolus']} article(s) résolu(s), {res_tot['restants']} à reprendre")
    return res_tot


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
        elif s.get("statut") in ("illisible", "douteux"):
            try:
                essai = dt.date.fromisoformat(s.get("essai", ""))
            except ValueError:
                essai = None
            if essai is None or (auj - essai).days >= RETENTE_JOURS:
                out.append(a)
    return out


def collecter(donnees: str, ligues: List[str], budget_min: float, aujourdhui: Optional[dt.date] = None,
              retenter: bool = False, identifier: bool = True, get_wiki: Any = None) -> Dict[str, int]:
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
        douteuses = [libelle(a, lg) for a in todo if (fichier["saisons"].get(libelle(a, lg)) or {}).get("statut") == "douteux"]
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
        if time.monotonic() - debut <= budget_min * 60:              # tableau écarté relu : pas de nouvel essai avant RETENTE_JOURS
            for s_ in douteuses:
                fichier["saisons"][s_]["essai"] = jour
        fichier["maj"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        fichier["saisons"] = dict(sorted(fichier["saisons"].items(), key=lambda kv: kv[0]))
        _ecrire(chemin, fichier)
        restants += sum(1 for a in a_faire(lg, fichier, derniere, aujourdhui) if a != derniere)
        st = [s["statut"] for s in fichier["saisons"].values()]
        print(f"[HISTORIQUE] {cfg['nom']} : {len(st)} saison(s) — ok {st.count('ok')}, écarts de points "
              f"{st.count('ecarts_points')}, illisibles {st.count('illisible')}")
    if identifier and get_wiki is None:
        try:   # champions : palmarès Wikipédia par saison (source indépendante du tableau), budget borné, jamais bloquant, relu tous les 7 jours
            import champions_wiki
            champions_wiki.mettre_a_jour(donnees, [lg for lg in ligues if lg in champions_wiki.PAGES],
                                         budget_s=min(300.0, max(30.0, budget_min * 60 * 0.25)))
        except Exception as e:
            print(f"[WARN] Historique des classements : palmarès des champions non mis à jour ({e})")
    if identifier:
        try:   # nettoyage + identité de club des historiques (jamais bloquant : un échec laisse les fichiers collectés tels quels)
            reste = max(30.0, budget_min * 60 - (time.monotonic() - debut))
            identifier_donnees(donnees, ligues, budget_s=min(240.0, reste), aujourdhui=aujourdhui, get_wiki=get_wiki)
        except Exception as e:
            print(f"[WARN] Historique des classements : identité des clubs non posée ({e})")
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
        lisibles = [k for k, s in ss.items() if s.get("statut") not in ("illisible", "douteux")]
        idx[lg] = {"nom": cfg["nom"], "fichier": f"{lg}.json", "saisons": len(ss), "lisibles": len(lisibles),
                   "premiere": min(lisibles) if lisibles else None, "derniere": max(lisibles) if lisibles else None,
                   "ok": sum(1 for s in ss.values() if s.get("statut") == "ok"),
                   "ecarts_points": sum(1 for s in ss.values() if s.get("statut") == "ecarts_points"),
                   "illisibles": sorted(k for k, s in ss.items() if s.get("statut") == "illisible"),
                   "douteux": sorted(k for k, s in ss.items() if s.get("statut") == "douteux"),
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
    c_, nd_ = attribuer_titres({"1959-60": {"rows": [{"rang": 2, "club": "Fiorentina", "cle": "a"}]}}, {}, None, "sa")   # 1er absent de la source : saison signalée
    assert c_ == [] and nd_[0]["s"] == "1959-60" and "manque" in nd_[0]["raison"], nd_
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
            sondes: List[str] = []
            pause_api0 = globals()["PAUSE_API"]
            globals()["PAUSE_API"] = 0

            def wiki_simule(url: str) -> Optional[Dict[str, Any]]:      # MediaWiki simulé : les articles « Club i » ont l'élément Qi
                sondes.append(url)
                titres = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["titles"][0].split("|")
                return {"query": {"pages": [{"title": t, "pageprops": {"wikibase_item": "Q" + t.split()[-1]}} for t in titres]}}
            try:
                collecter(tmpdir, ["egy"], budget_min=1, aujourdhui=dt.date(2026, 12, 13), get_wiki=wiki_simule)
            finally:
                globals()["PAUSE_API"] = pause_api0
            assert sondes and "redirects=1" in sondes[0], sondes
            data_egy = _lire(os.path.join(tmpdir, "championnats", "historique", "egy.json"))
            assert data_egy["saisons"]["2025-26"]["source"] == "FotMob"
            assert data_egy["saisons"]["2024-25"]["source"] == "FotMob"
            assert data_egy["saisons"]["2023-24"]["source"] == "Wikipédia FR"
            assert data_egy["saisons"]["2023-24"]["rows"][0]["fm_id"] == "501"
            assert appels_fm == [2025, 2024], appels_fm
            # identité posée par la collecte : le club 1 (fm_id 501) a la même clé en FotMob et en Wikipédia (article Club 1 = Q1, même identifiant)
            assert {r["cle"] for sv in data_egy["saisons"].values() for r in sv["rows"] if r["club"] == "Club 1"} == {"fm-501"}, data_egy["clubs"]
            assert _lire(os.path.join(tmpdir, "championnats", "clubs", "wiki_qid.json"))["fr|Club 1"]["qid"] == "Q1"
    finally:
        fotmob_ligues.historique_classement = ancien_hc
        globals()["pages_wiki"] = ancien_pw

    # ---- nettoyage des noms et mentions (scories de Wikipédia) ----
    assert nettoyer_texte("Naval\xa01\u00a0Mai &nbsp;x&nbsp;y  z ") == "Naval 1 Mai x y z", nettoyer_texte("Naval\xa01\u00a0Mai &nbsp;x&nbsp;y  z ")
    assert nettoyer_nom("Naval {{1er}} Mai") == ("Naval 1er Mai", "")
    assert nettoyer_nom("ASPTT Rabat  ↓") == ("ASPTT Rabat", "↓")
    assert nettoyer_nom("[[Olympique de Marseille|OM]]")[0] == "OM"
    assert nettoyer_mention("[[Hadjout]]") == "Hadjout" and nettoyer_mention("déclassé}}") == "déclassé" and nettoyer_mention("&nbsp;T") == "T"
    assert all(nettoyer_mention(m) == m for m in ("T", "C", "P", "R", "déclassé", "-3", "↓"))        # vraies mentions : inchangées
    assert not est_un_club("") and not est_un_club("se retire du championnat" + " x" * 40) and not est_un_club("a|b") and est_un_club("Al-Hilal FC")
    fx_sale = {"saisons": {"1934-35": {"source": "Wikipédia FR", "statut": "ok", "rows": [
        {"rang": 1, "club": "FC Sète\xa0", "club_wiki": "FC Sète\xa0", "mention": "T&nbsp", "pts": 40},
        {"rang": 2, "club": "Racing  Club", "pts": 38, "mention": "[[x]]}}"},
        {"rang": 3, "club": "se retire du championnat" + " (forfait général)" * 5 + " }}", "pts": 0}]},
        "2014": {"source": "Wikipédia EN", "statut": "ok", "rows": [
            {"rang": 1, "club": "12px", "club_wiki": "Fichier:Flag.png", "mention": "[[Fichier:Flag.png|12px]] [[Auckland City FC|Auckland City]]", "pts": 9}]}}}
    n = assainir_fichier(fx_sale)
    r35 = fx_sale["saisons"]["1934-35"]["rows"]
    assert [x["club"] for x in r35] == ["FC Sète", "Racing Club"] and r35[0]["club_wiki"] == "FC Sète" and r35[0]["mention"] == "T" and r35[1]["mention"] == "x", r35
    assert fx_sale["saisons"]["1934-35"]["controles"]["lignes_ecartees"], fx_sale["saisons"]["1934-35"]
    assert fx_sale["saisons"]["2014"]["rows"][0]["club"] == "Auckland City" and fx_sale["saisons"]["2014"]["rows"][0]["club_wiki"] == "Auckland City FC", fx_sale["saisons"]["2014"]
    snap = json.dumps(fx_sale, sort_keys=True)
    assainir_fichier(fx_sale)
    assert json.dumps(fx_sale, sort_keys=True) == snap, "assainir_fichier doit être idempotent"
    # ---- réponse MediaWiki : redirections suivies, titre final, absence d'élément ----
    rep = {"query": {"redirects": [{"from": "Valence CF", "to": "Valencia Club de Fútbol"}], "normalized": [{"from": "x y", "to": "X y"}],
                     "pages": [{"title": "Valencia Club de Fútbol", "pageprops": {"wikibase_item": "Q10333"}}, {"title": "X y", "missing": True}]}}
    pq = parse_qids(rep, ["Valence CF", "x y"])
    assert pq["Valence CF"] == {"qid": "Q10333", "titre": "Valencia Club de Fútbol"} and pq["x y"]["qid"] is None, pq
    appels = []

    def faux_get(url):
        appels.append(url)
        assert "redirects=1" in url and "prop=pageprops" in url
        return rep
    pause0, PAUSE_API_VAL = globals()["PAUSE_API"], 0
    globals()["PAUSE_API"] = 0
    try:
        titres = ["T%d" % i for i in range(120)]
        interroger_qids("fr", titres, get=faux_get)
        assert len(appels) == 3, len(appels)                                    # lots de 50 titres au plus
    finally:
        globals()["PAUSE_API"] = pause0
    # ---- identité : réunions sur preuve seulement ----
    def L(rang, club, **kw):
        return {"rang": rang, "club": club, "pts": 50, **kw}
    cache = {"fr|Al-Hilal FC": {"qid": "Q1"}, "fr|Al Hilal SFC": {"qid": "Q1"}, "fr|Ville": {"qid": "Q9"}, "fr|Club A": {"qid": "Q2"}, "fr|Club B": {"qid": "Q3"},
             "fr|Rep": {"qid": "Q8"}}
    f_id = {"ligue": "ksa", "saisons": {
        "1990-91": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "Al-Hilal FC", club_wiki="Al-Hilal FC"), L(2, "Club A", club_wiki="Club A")]},
        "2000-01": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "Al Hilal SFC", club_wiki="Al Hilal SFC"), L(2, "Club B", club_wiki="Club B")]},
        "2010-11": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "Hilal", club_wiki="Al Hilal SFC", espn_id="929"), L(2, "Ville", club_wiki="Ville"),
                                                                       L(3, "Ville bis", club_wiki="Ville")]},
        "2020-21": {"source": "ESPN", "statut": "ok", "rows": [L(1, "Al Hilal", espn_id="929"), L(2, "Club A", espn_id="77")]},
        "2021-22": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "Sans identifiant"), L(2, "Rép", club_wiki="Rep")]},
        "2022-23": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "Sans identifiant"), L(2, "Rep nu")]}}}
    res = identifier_fichier(f_id, cache, ligue="pl")
    cles = {r["club"]: r["cle"] for sv in f_id["saisons"].values() for r in sv["rows"]}
    assert cles["Al-Hilal FC"] == cles["Al Hilal SFC"] == cles["Hilal"] == cles["Al Hilal"] == "espn-929", cles       # même élément / même article / même espn_id
    assert f_id["saisons"]["2000-01"]["rows"][0]["qid"] == "Q1" and f_id["clubs"]["espn-929"]["titres"] == 4 and f_id["clubs"]["espn-929"]["nom"] == "Al Hilal"
    assert cles["Club A"] in ("Q2", "espn-77") and cles["Club B"] == "Q3" and cles["Club A"] != cles["Club B"], cles    # clubs distincts : jamais réunis
    assert all("qid" in r for r in f_id["saisons"]["2010-11"]["rows"][1:]) and cles["Ville"] == cles["Ville bis"], cles   # même titre d'article = même club
    assert "Q9" in " ".join(res["collisions"]) and f_id["saisons"]["2010-11"]["rows"][1]["cle"] != "Q9", res["collisions"]  # élément porté par 2 lignes d'un tableau : jamais utilisé
    assert cles["Sans identifiant"] == "nom:Sans identifiant" and res["fusions"], res                                # ligne nue : réunie à son nom EXACT seulement
    # deux espn_id pour un même élément Wikidata : réunion refusée et listée
    f_conf = {"saisons": {"2000-01": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "A", club_wiki="Al-Hilal FC", espn_id="1")]},
                          "2001-02": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "A bis", club_wiki="Al Hilal SFC", espn_id="2")]}}}
    rc = identifier_fichier(f_conf, cache, ligue="pl")
    assert rc["conflits"] and f_conf["saisons"]["2000-01"]["rows"][0]["cle"] != f_conf["saisons"]["2001-02"]["rows"][0]["cle"], rc
    # redirection Wikipédia : le nom nu n'est relié qu'à un club DÉJÀ établi dans le championnat (élément porté par des lignes liées)
    f_red = {"saisons": {"2000-01": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "Rép", club_wiki="Rep")]},
                         "2001-02": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "Rep nu"), L(2, "Inconnu nu")]}}}
    identifier_fichier(f_red, cache, None, None, {"Rep nu": "Q8", "Inconnu nu": "Q77"}, None, None, "pl")
    r2 = f_red["saisons"]["2001-02"]["rows"]
    assert r2[0]["cle"] == f_red["saisons"]["2000-01"]["rows"][0]["cle"] and r2[0]["qid_preuve"] == "redirection" and r2[1]["cle"] == "nom:Inconnu nu", r2
    # alias manuel : appliqué seulement s'il est validé
    f_al = {"saisons": {"2000-01": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "R. SC X", espn_id="5")]},
                        "2001-02": {"source": "Wikipédia FR", "statut": "ok", "rows": [L(1, "ZZ"), L(2, "YY")]}}}
    identifier_fichier(f_al, {}, None, {"ZZ": {"id": "espn-5", "valide_le": "2026-12-22", "preuve": "x"}, "YY": {"id": "espn-5"}}, None, None, None, "pl")
    assert f_al["saisons"]["2001-02"]["rows"][0]["cle"] == "espn-5" and f_al["saisons"]["2001-02"]["rows"][1]["cle"] == "nom:YY"
    # rétrocompatibilité : les champs d'origine d'une ligne ne changent pas (nom, rang, ordre, chiffres)
    ref = {"saisons": {"2000-01": {"source": "ESPN", "statut": "ok", "rows": [L(1, "Al Hilal", espn_id="929"), L(2, "Z", espn_id="3")]}}}
    avant = json.dumps(ref, sort_keys=True)
    identifier_fichier(ref, {}, ligue="pl")
    for sv in ref["saisons"].values():
        for r in sv["rows"]:
            r.pop("cle"), r.pop("qid", None)
    for k_ in ("clubs", "champions", "illisibles", "non_departages"):
        ref.pop(k_, None)
    assert json.dumps(ref, sort_keys=True) == avant
    # ---- titres : jamais d'office quand la source ne désigne pas le champion ----
    def T(*rows):
        return [{"rang": r, "club": c, **({"mention": m} if m else {})} for r, c, m in rows]
    sv_eg = {"source": "Wikipédia FR", "rows": T((1, "River", ""), (1, "Indep", ""), (3, "Racing", ""))}
    fe = {"saisons": {"1932": sv_eg}}
    identifier_fichier(fe, {}, ligue="pl")
    assert fe["champions"] == [] and fe["non_departages"][0]["clubs"] == ["River", "Indep"] and "égalité" in fe["non_departages"][0]["raison"], fe
    fe2 = {"saisons": {"1932": {"source": "Wikipédia FR", "rows": T((1, "River", ""), (1, "Indep", ""))}}}
    identifier_fichier(fe2, {}, None, None, None, {"1932": {"champions": ["River"], "source": "https://x", "verifie_le": "2026-12-22"}}, None, "pl")
    assert [c["club"] for c in fe2["champions"]] == ["River"] and fe2["clubs"]["nom:River"]["titres"] == 1 and "non_departages" not in fe2, fe2
    fe3 = {"saisons": {"1935": {"source": "Wikipédia IT", "rows": T((1, "A", ""), (1, "B", ""))}}}
    identifier_fichier(fe3, {}, None, None, None, {"1935": {"champions": ["A", "B"]}}, None, "pl")
    assert len(fe3["champions"]) == 2                                                     # titre partagé sourcé : les deux
    def poules(*noms):
        return {"source": "Wikipédia FR", "rows": [], "poules": [{"nom": n, "rows": T((1, "P-" + n, ""), (2, "Q-" + n, ""))} for n in noms]}
    cas = {  # noms de poules -> clubs champions attendus (None = non départagé)
        ("Classement", "Poule de relégation"): ["P-Classement"],
        ("Groupe A", "Groupe B", "Poule finale"): ["P-Poule finale"],
        ("Championship Group", "Relegation Group", "Grp. A"): ["P-Championship Group"],
        ("Torneo Apertura", "Torneo Clausura"): ["P-Torneo Apertura", "P-Torneo Clausura"],
        ("Torneo Apertura", "League standings"): None,
        ("Classement", "Classement"): None,
        ("Groupe A", "Groupe B"): None,
        ("Classement", "Classement cumulé"): None,
        ("Tournoi Ouverture", "Tournoi Clôture", "Classement cumulé"): ["P-Tournoi Ouverture", "P-Tournoi Clôture"],
        ("Matchs aller", "Matchs retour", "Classement Final"): ["P-Classement Final"],
        ("Première phase", "Deuxième phase"): None,
        ("Group A", "Final standings"): ["P-Final standings"],
    }
    for noms, att in cas.items():
        f_p = {"saisons": {"2000": poules(*noms)}}
        identifier_fichier(f_p, {}, ligue="pl")
        got = [c["club"] for c in f_p["champions"]]
        assert (got == att) if att is not None else (got == [] and f_p["non_departages"][0]["raison"].startswith("poules")), (noms, got)
    f_r = {"saisons": {"1990": {"source": "ESPN", "rows": T((1, "X", "déclassé"), (2, "Y", ""))}, "1991": {"source": "ESPN", "rows": [], "statut": "illisible"},
                       "1992": {"source": "ESPN", "rows": T((1, "Y", ""))}}}
    identifier_fichier(f_r, {}, ligue="pl")
    assert f_r["champions"][1]["retire"] is True and f_r["clubs"]["nom:X"]["titres"] == 0 and f_r["clubs"]["nom:Y"]["titres"] == 1
    assert f_r["illisibles"] == {"n": 1, "total": 3, "saisons": ["1991"]}, f_r["illisibles"]
    # ---- palmarès Wikipédia : source du champion, indépendante du tableau (play-offs : le 1er du tableau est le leader de la saison régulière) ----
    def S(*cl, ill=False):
        return {"source": "ESPN", "rows": [{"rang": i + 1, "club": c} for i, c in enumerate(cl)]} if not ill else {"source": "ESPN", "rows": [], "statut": "illisible"}
    pal = {"source": "Wikipédia", "page": "P", "url": "u", "licence": "CC BY-SA 4.0", "maj": "2026-12-22T00:00:00Z", "saisons": {
        "2022-23": [{"club": "KRC Genk", "titre": "KRC Genk", "qid": "Q500"}],
        "2023-24": [{"club": "Union SG", "titre": "Union SG", "qid": "Q501"}],
        "2024-25": [{"club": "Club Bruges", "titre": "Club Bruges", "qid": "Q502"}],
        "2025-26": [{"statut": "non_attribue", "texte": "Annulée"}],
        "2026-27": [{"club": "Union SG", "titre": "Union SG", "qid": "Q501", "retire": True}]}}
    f_pal = {"saisons": {"2022-23": S("Genk", "Union"), "2023-24": S("Genk", "Union"), "2024-25": S("Union", "Bruges"), "2025-26": S("Genk", "Union"),
                         "2026-27": S("Union", "Genk"), "2021-22": S("Bruges", "Genk"), "2020-21": S("X", ill=True)}}
    identifier_fichier(f_pal, {}, None, None, None, None, pal, "bel")
    cs = {c["s"]: c for c in f_pal["champions"]}
    assert cs["2023-24"]["club"] == "Union SG" and cs["2022-23"]["club"] == "KRC Genk" and cs["2024-25"]["club"] == "Club Bruges"   # le palmarès prime
    assert cs["2025-26"]["statut"] == "non_attribue" and "cle" not in cs["2025-26"] and cs["2026-27"]["retire"] is True
    assert [c["s"] for c in f_pal["non_departages"]] == ["2021-22"] and "play-offs" in f_pal["non_departages"][0]["raison"]   # sans palmarès : pas de 1er d'office
    assert f_pal["clubs"]["Q501"]["titres"] == 1 and f_pal["clubs"]["Q500"]["nom"] == "KRC Genk" and f_pal["clubs"]["Q500"]["titres"] == 1
    assert {e["s"] for e in f_pal["ecarts_champion"]} == {"2023-24", "2024-25"} and f_pal["ecarts_champion"][0]["palmares"] == ["Club Bruges"]
    assert f_pal["champions_source"]["saisons"] == 5 and f_pal["champions_source"]["du"] == "2022-23" and f_pal["champions_source"]["total"] == 7
    assert f_pal["illisibles"]["n"] == 1
    o = lambda c, n, p, t: {"club": c, "officiel": t, "calcule": n, "calcule_periode": p}
    assert controle_palmares({"officiels": [o("A", 36, 34, 36), o("B", 19, 9, 9), o("C", 5, 5, 8)]}) == {
        "total": 3, "concordants": 2, "ecarts": [{"club": "C", "calcule": 5, "officiel": 8}]}
    assert controle_palmares({"officiels": [{"club": "A", "officiel": 3}]}) is None
    # clubs écrits sous plusieurs noms dans les tableaux : le palmarès les réunit par l'ARTICLE (élément Wikidata), sans alias ni ressemblance de nom
    pal2 = {"saisons": {"1950-51": [{"club": "RSC Anderlecht", "titre": "A", "qid": "Q9"}], "1953-54": [{"club": "RSC Anderlecht", "titre": "A", "qid": "Q9"}],
                        "1990-91": [{"club": "RSC Anderlecht", "titre": "A", "qid": "Q9"}]}}
    f_a = {"saisons": {"1950-51": S("R.SC ANDERLECHTOIS"), "1953-54": S("R. SC Anderlechtois"), "1990-91": S("R. SC ANDERLECHT")}}
    identifier_fichier(f_a, {}, None, None, None, None, pal2, "bel")
    assert list(f_a["clubs"]) == ["Q9"] and f_a["clubs"]["Q9"]["titres"] == 3 and f_a["clubs"]["Q9"]["nom"] == "RSC Anderlecht", f_a["clubs"]
    # club du palmarès relié à une ligne par le MÊME élément : sa clé est celle de la ligne (identifiant ESPN conservé)
    f_l = {"saisons": {"2000-01": {"source": "Wikipédia FR", "rows": [{"rang": 1, "club": "Genk", "club_wiki": "Genk", "espn_id": "7"}]}}}
    identifier_fichier(f_l, {"fr|Genk": {"qid": "Q500"}}, None, None, None, None, {"saisons": {"2000-01": [{"club": "KRC Genk", "titre": "KRC Genk", "qid": "Q500"}]}}, "bel")
    assert f_l["champions"][0]["cle"] == "espn-7" and f_l["clubs"]["espn-7"]["id"] == "espn-7" and f_l["clubs"]["espn-7"]["nom"] == "KRC Genk", f_l
    # 2e division à groupes : plusieurs clubs dans le palmarès = vainqueurs de groupes, pas un champion (départage manuel sinon non départagé)
    f_g = {"saisons": {"1990-91": S("A", "B")}}
    identifier_fichier(f_g, {}, None, None, None, None, {"saisons": {"1990-91": [{"club": "A", "titre": "A"}, {"club": "B", "titre": "B"}]}}, "fl2")
    assert f_g["champions"] == [] and "groupes" in f_g["non_departages"][0]["raison"]
    # ligne ESPN sans article : l'élément de sa fiche la relie au champion du palmarès (même élément, jamais le nom)
    f_q = {"saisons": {"2019-20": {"source": "ESPN", "rows": [{"rang": 1, "club": "Istanbul B.", "espn_id": "79"}]}}}
    identifier_fichier(f_q, {}, palmares={"saisons": {"2019-20": [{"club": "Basaksehir", "titre": "B", "qid": "Q85"}]}}, ligue="tur",
                       qid_fiches={"espn-79": "Q85"})
    assert f_q["champions"][0]["cle"] == "espn-79" == f_q["saisons"]["2019-20"]["rows"][0]["cle"], f_q
    f_q2 = {"saisons": {"1950-51": {"source": "ESPN", "rows": [{"rang": 1, "club": "R. SC X"}]}}}
    identifier_fichier(f_q2, {}, palmares={"saisons": {"1950-51": [{"club": "X", "titre": "X", "qid": "Q9"}]}}, ligue="bel", qid_fiches={"espn-4": "Q9"})
    assert f_q2["clubs"]["Q9"]["id"] == "espn-4", f_q2["clubs"]
    # sans palmarès : le 1er du tableau reste champion dans un championnat SANS play-off de titre, jamais ailleurs
    f_n = {"saisons": {"1990-91": S("A", "B")}}
    identifier_fichier(f_n, {}, ligue="pl")
    assert f_n["champions"][0]["club"] == "A" and "champions_source" not in f_n
    f_n2 = {"saisons": {"1990-91": S("A", "B")}}
    identifier_fichier(f_n2, {}, ligue="mls")
    assert f_n2["champions"] == [] and f_n2["non_departages"][0]["s"] == "1990-91"
    # ---- preuve « champion » : noms concordants, un seul candidat, jamais contre un élément différent ----
    assert noms_concordants("R. SC Anderlechtois", "RSC Anderlecht") and noms_concordants("Bordeaux", "Girondins de Bordeaux")
    assert noms_concordants("Shabab Al-Ahli Dubai FC", "Shabab Al-Ahli Club") and noms_concordants("Modena", "Modena FC 1912")
    assert not noms_concordants("Manchester City", "Manchester United") and not noms_concordants("F.C. København", "FC Copenhague")
    assert not noms_concordants("Atlético Madrid", "Real Madrid") and not noms_concordants("FC", "SC")

    def W(*cl, **articles):
        return {"source": "Wikipédia FR", "rows": [{"rang": i + 1, "club": c, **({"club_wiki": articles[f"a{i}"]} if f"a{i}" in articles else {})}
                                                   for i, c in enumerate(cl)]}

    def P(*champs):
        return {"saisons": {s_: [dict(x) for x in v] for s_, v in champs}}

    ch = lambda club, titre, qid=None, **kw: {"club": club, "titre": titre, **({"qid": qid} if qid else {}), **kw}
    pal_c = P(("2000-01", [ch("Olimpia", "CD Olimpia", "Q1")]))
    f_c = {"saisons": {"2000-01": W("Club Deportivo Olimpia", "Motagua")}}
    res = identifier_fichier(f_c, {}, palmares=pal_c, ligue="hon")
    assert f_c["saisons"]["2000-01"]["rows"][0]["cle"] == f_c["champions"][0]["cle"] == "Q1" and f_c["champions"][0]["preuve"] == "champion"
    assert res["champions_unis"] == [{"s": "2000-01", "ligne": "Club Deportivo Olimpia", "palmares": "Olimpia"}] and f_c["clubs"]["Q1"]["titres"] == 1
    avant = json.dumps(f_c, sort_keys=True)
    identifier_fichier(f_c, {}, palmares=pal_c, ligue="hon")
    assert json.dumps(f_c, sort_keys=True) == avant                       # idempotent
    # élément différent : refus listé, la ligne n'est pas le champion (0 titre) ; deux lignes concordantes : aucun choix (inconnu)
    f_d = {"saisons": {"2000-01": W("SV Austria Salzbourg", "Sturm", a0="SV Austria Salzbourg")}}
    res = identifier_fichier(f_d, {"fr|SV Austria Salzbourg": {"qid": "Q2005"}},
                             palmares=P(("2000-01", [ch("SV Austria Salzbourg", "Red Bull Salzbourg", "Q1933")])), ligue="aut")
    r0 = f_d["saisons"]["2000-01"]["rows"][0]
    assert res["champions_refuses"][0]["motif"].startswith("éléments différents") and r0["cle"] == "Q2005" and "titre_inconnu" not in r0
    f_e = {"saisons": {"2000-01": W("Nacional Montevideo", "Club Nacional")}}
    res = identifier_fichier(f_e, {}, palmares=P(("2000-01", [ch("Nacional", "Nacional", "Q5")])), ligue="uru")
    assert not res["champions_unis"] and [r.get("titre_inconnu") for r in f_e["saisons"]["2000-01"]["rows"]] == [True, True]
    # tournois : chaque champion est traité seul ; titre partagé sans tournoi : jamais
    f_t = {"saisons": {"2000-01": W("Deportivo Saprissa", "Alajuelense")}}
    res = identifier_fichier(f_t, {}, palmares=P(("2000-01", [ch("Saprissa", "S", "Q6", tournoi="Apertura"), ch("Herediano", "H", "Q7", tournoi="Clausura")])), ligue="crc")
    assert [u["palmares"] for u in res["champions_unis"]] == ["Saprissa"]
    f_t2 = {"saisons": {"2000-01": W("Deportivo Saprissa", "Alajuelense")}}
    assert not identifier_fichier(f_t2, {}, palmares=P(("2000-01", [ch("Saprissa", "S", "Q6"), ch("Herediano", "H", "Q7")])), ligue="crc")["champions_unis"]
    # deux clubs issus d'une fusion (même élément que leur successeur) : reliés par le nom cité, jamais réunis entre eux
    f_cy = {"saisons": {"1953-54": W("Pezoporikos Larnaca", "EPA Larnaca", a0="Pezoporikos Larnaca", a1="EPA Larnaca"),
                        "1969-70": W("EPA Larnaca", "Pezoporikos Larnaca", a0="EPA Larnaca", a1="Pezoporikos Larnaca")}}
    cache_cy = {"fr|Pezoporikos Larnaca": {"qid": "Q29"}, "fr|EPA Larnaca": {"qid": "Q29"}}
    identifier_fichier(f_cy, cache_cy, ligue="cyp", palmares=P(("1953-54", [ch("Pezoporikos Larnaca", "AEK Larnaca", "Q29")]),
                                                             ("1969-70", [ch("EPA Larnaca", "AEK Larnaca", "Q29")])))
    cy = {c["s"]: c["cle"] for c in f_cy["champions"]}
    assert cy["1953-54"] == "wiki:fr:Pezoporikos Larnaca" and cy["1969-70"] == "wiki:fr:EPA Larnaca", cy

    # ---- tableau qui n'est pas celui du championnat ----
    def G(prefixe, n, qid0=None):
        return {"source": "Wikipédia FR", "statut": "ok", "rows": [{"rang": i + 1, "club": f"{prefixe}{i}", "club_wiki": f"{prefixe}{i}"} for i in range(n)]}
    cache_g = {f"fr|{p}{i}": {"qid": f"Q{100 * k + i}"} for k, p in enumerate(("Haut", "Bas"), 1) for i in range(16)}
    hauts = P(*[(y, [ch("Haut0", "Haut0", "Q100")]) for y in ("2000-01", "2001-02", "2002-03", "2003-04")])
    f_dt = {"saisons": {"2000-01": G("Haut", 16), "2001-02": G("Bas", 6), "2002-03": G("Bas", 6), "2003-04": G("Haut", 16)}}
    res = identifier_fichier(f_dt, cache_g, palmares=hauts, ligue="bel")
    sv_d = f_dt["saisons"]["2001-02"]                                         # deux poules de suite : jugées sur les voisins fiables
    assert [d_["s"] for d_ in res["douteux"]] == ["2001-02", "2002-03"] and sv_d["statut"] == "douteux" and sv_d["rows"] == [] and len(sv_d["rows_douteux"]) == 6
    assert f_dt["illisibles"]["douteux"] == ["2002-03", "2001-02"] and f_dt["clubs"]["Q100"]["titres"] == 4     # le champion du palmarès reste affiché
    avant = json.dumps(f_dt, sort_keys=True)
    identifier_fichier(f_dt, cache_g, palmares=hauts, ligue="bel")
    assert json.dumps(f_dt, sort_keys=True) == avant
    identifier_fichier(f_dt, cache_g, palmares=P(), ligue="bel")              # plus de preuve : le tableau revient tel quel
    assert f_dt["saisons"]["2001-02"]["statut"] == "ok" and len(f_dt["saisons"]["2001-02"]["rows"]) == 6 and "douteux" not in f_dt["saisons"]["2001-02"]
    f_eq = {"saisons": {"2000-01": G("Haut", 16), "2001-02": G("Bas", 16)}}                       # même taille, tous d'autres clubs
    assert [d_["s"] for d_ in identifier_fichier(f_eq, cache_g, palmares=hauts, ligue="aut")["douteux"]] == ["2001-02"]
    f_sans = {"saisons": {"2000-01": G("Haut", 16), "2001-02": {"source": "Wikipédia FR", "rows": [{"rang": i + 1, "club": f"Sans{i}"} for i in range(16)]}}}
    assert not identifier_fichier(f_sans, cache_g, palmares=hauts, ligue="bel")["douteux"]        # clubs sans élément : rien n'est prouvé
    a_relire = {"saisons": {"2001-02": {"statut": "douteux"}, "2002-03": {"statut": "douteux", "essai": "2026-12-20"}}}
    assert 2001 in a_faire("fl1", a_relire, 2025, dt.date(2026, 12, 22)) and 2002 not in a_faire("fl1", a_relire, 2025, dt.date(2026, 12, 22))
    # fixture réelle Liga 1952-53 : le classement à 16 clubs (une coquille sur Oviedo) prime sur la poule de promotion à 6
    with open(os.path.join(fx, "liga_1952-53.txt"), encoding="utf-8") as f52:
        st, rows, c, poules = classement_final_complet(f52.read(), "fr", 2)
    assert st == "ecarts_points" and len(rows) == 16 and rows[0]["club"] == "CF Barcelone" and not poules
    assert c["matchs_incoherents"] == [{"club": "Real Oviedo", "j": 30, "g": 12, "n": 4, "p": 13}] and rows[8]["j"] == 30   # publié tel quel
    # ---- écarts au décompte de la page : hors période seulement si toutes les saisons sont connues et aucun club n'est au-dessus ----
    for officiel, saisons_sup, attendu_hp in ((3, {}, True), (0, {}, False), (3, {"1999-00": W("B")}, False)):
        f_hp = {"saisons": {"2000-01": W("A"), **saisons_sup}}
        pal_hp = {"saisons": {"2000-01": [ch("A", "A", "Q1")]},
                  "officiels": [{"club": "A", "qid": "Q1", "officiel": officiel, "calcule": 5, "calcule_periode": 1}]}
        identifier_fichier(f_hp, {}, palmares=pal_hp, ligue="ned")
        assert f_hp["champions_source"]["controle"]["hors_periode"] is attendu_hp, (officiel, saisons_sup)
    print("[OK] historique_classements : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Historique des classements finaux des championnats")
    ap.add_argument("--donnees", default="../donnees-football")
    ap.add_argument("--ligues", default=",".join(LIGUES))
    ap.add_argument("--budget-min", type=float, default=40)
    ap.add_argument("--retenter", action="store_true", help="relire les saisons illisibles sans attendre 30 jours")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--valider", action="store_true")
    ap.add_argument("--identifier", action="store_true", help="nettoie et identifie les historiques déjà publiés (sans recollecter)")
    ap.add_argument("--sans-reseau", action="store_true", help="avec --identifier : n'interroge pas MediaWiki (cache wiki_qid.json seul)")
    a = ap.parse_args()
    if a.test:
        _test()
    elif a.identifier:
        identifier_donnees(a.donnees, a.ligues.split(","), budget_s=a.budget_min * 60, resoudre=not a.sans_reseau)
    elif a.valider:
        valider(a.ligues.split(","))
    else:
        collecter(a.donnees, a.ligues.split(","), a.budget_min, retenter=a.retenter)
