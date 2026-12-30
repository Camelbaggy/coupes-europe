#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Résumés vidéo officiels des matchs (YouTube). Demande du propriétaire du 30/12/2026 ; règles, chaînes et mesures : `docs/regles/videos.md`.

Deux voies, jamais une recherche libre :
  1. le lien du résumé publié par FotMob dans sa page de match, accepté seulement si la chaîne est OFFICIELLE (liste fermée `CHAINES`, ou l'un des deux clubs) ;
  2. les dernières vidéos des chaînes en français (`LECTURE`), reconnues par un faisceau d'indices (`est_resume`), pas par le seul mot « résumé ».
Choix : jamais une vidéo connue comme bloquée en France ; puis français, anglais, autre ; puis lisible dans la page. Sans candidat sûr : rien.

`YOUTUBE_API_KEY` (facultative) : pays bloqués, durée, lecture hors de YouTube, chaîne exacte, et nouvelle vérification des vidéos publiées.
Sans elle : flux RSS et oEmbed, une vidéo bloquée en France n'est PAS détectable (les chaînes marquées `preuve_fr` sont alors ignorées).

Sortie `championnats/videos/<comp>.json` : {"version", "matchs": {id: [vidéo, chaîne, langue, lisible dans la page 1/0]}}   + `etat.json`

    python videos_matchs.py --donnees DIR [--coupes DIR] [--depuis AAAA-MM-JJ] [--budget-min 12]        python videos_matchs.py --test
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import enrichir_matchs as em
import fotmob_effectifs
import interet
import ligues
import netutil

VERSION = 1
DOSSIER = os.path.join("championnats", "videos")
JOURS_SUIVI = 10            # un match est relu pendant 10 jours (à chaque passage les 2 premiers, puis une fois par jour)
JOURS_PUBLICATION = 5       # une vidéo est publiée entre le jour du match et J + 5
JOURS_VERIF = 25            # données YouTube relues avant 30 jours (conditions de l'API)
DUREE_MIN, DUREE_MAX = 60, 30 * 60
DUREE_LONG = 40 * 60        # résumé donné par FotMob : certaines ligues en publient de plus de 30 minutes (K League)
FM_IDS: Dict[str, List[int]] = {}
for _fam in em.COMPETITIONS.values():
    for _k, _v in _fam.items():
        if _v.get("fm"):
            FM_IDS[_k] = list(_v["fm"])
for _k, _v in ligues.LIGUES.items():
    if _v.get("fm_id"):
        FM_IDS.setdefault(_k, [int(_v["fm_id"])])
for _k, _i in fotmob_effectifs.FM_SUPPL.items():
    FM_IDS.setdefault(_k, [_i])
# Ligues B à D, qualifications et coupes que les fiches de match n'ont pas (identifiants relevés sur FotMob le 30/12/2026)
for _k, _l in {"ldn": [9806, 9807, 9808, 9809], "cnl": [9821], "cafcc": [9468], "cafcl": [526, 10619]}.items():
    FM_IDS[_k] = list(dict.fromkeys(FM_IDS.get(_k, []) + _l))
RAPPROCHEMENT = 2           # à augmenter quand le rapprochement change : les matchs restés sans lien FotMob sont repris

# Chaînes officielles : id -> (nom affiché, langue, identifiant public). Relevées une à une le 30/12/2026. Elles passent avant toute autre (`officielle`).
CHAINES: Dict[str, Tuple[str, str, str]] = {
    "UCQsH5XtIc9hONE1BQjucM0g": ("Ligue 1", "fr", "Ligue1"),
    "UCvahPKdJhfMHDN0PbJ3nSNg": ("Ligue 2", "fr", "ligue2fr"),
    "UCHWBv7p6AuGUM29HQv6FD0w": ("Ligue 3", "fr", "Ligue3Betclic"),
    "UCfj4kQ6_mYO5r4hzX5KloVw": ("beIN SPORTS", "fr", "beinsportsfrance"),
    "UC8ggH3zU61XO0nMskSQwZdA": ("CANAL+ Sport", "fr", "CanalplusSport"),
    "UCAr8_yIBSIEsZ5fTIIqIKGQ": ("CANAL+ Sport Afrique", "fr", "canalplussportafr"),
    "UC3ABnxyYGryqn2bSLyQKkYQ": ("DAZN", "fr", "DAZNFrance"),
    "UCSJxne19pJyW7l7HjHM-LRg": ("Zack Nani", "fr", "ZackNani"),
    "UCeJlXGyEl7kBgQJKADAHM3A": ("FFF", "fr", "FFF"),
    "UCjRqDyF6BnpE7_FW9TuMZlw": ("Téléfoot", "fr", "Téléfoot"),
    "UCyIV8rkza5Uk_sJIhqilBvQ": ("L'Équipe", "fr", "lequipe"),
    "UCZYeLruZnUvYvO6QRTiy88Q": ("Pro League", "fr", "proleaguebe"),
    "UCyGa1YEx9ST66rYrJTGIKOw": ("UEFA", "en", "UEFA"),
    "UCpcTrCXblq78GZrTUTLWeBw": ("FIFA", "en", "FIFA"),
    "UC6UL29enLNe4mqwTfAyeNuw": ("Bundesliga", "en", "bundesliga"),
    "UCBJeMCIeLQos7wacox4hmLQ": ("Serie A", "en", "seriea"),
    "UCG5qGWdu8nIRZqJ_GgDwQ-w": ("Premier League", "en", "premierleague"),
    "UCTv-XvfzLX3i4IGWAm4sbmA": ("LALIGA", "es", "LaLiga"),
    "UCs3Gqvp1tO-nK-XNzFlopsg": ("LALIGA Hypermotion", "es", "LALIGAHYPERMOTION"),
    "UCqXAWrjSgLb0EPa_icPt-pw": ("Saudi Pro League", "en", "-saudiproleague"),
    "UC87n-RtXJeQJUUZt2gH_qsw": ("Bundesliga (Autriche)", "de", "bundesliga-at"),
    "UCuIlu5oGIj1RzHOYmeSV5Eg": ("VSPORTS", "pt", "VSPORTSPORTUGAL"),
    "UCPe9vNjHF1kEExT5kHwc7aw": ("beIN SPORTS Türkiye", "tr", "beINSPORTSTürkiye"),
    "UCdQmcmHM_sbhDvgKvzizOaQ": ("Ekstraklasa", "pl", "Ekstraklasa"),
    "UCTR9tmCXHChytTwVravvjfw": ("Lega B", "it", "legacalcioserieb"),
    "UCChcWqwYXCEs657MQ00qVWA": ("FA Cup", "en", "thefacup"),
    "UCQBxzdEPXjy05MtpfbdtMxQ": ("RFEF", "es", "RFEFutbol"),
    "UCSZ21xyG8w_33KriMM69IxQ": ("DAZN Football", "en", "DAZNFootball"),
    "UCnj0TjaM0wyxkAWW_nz8_1g": ("AFC", "en", "TheAFCHub"),
    "UCcDhPsZnQKMn_4DfDBuYg1Q": ("Copa América", "es", "CopaAmerica"),
    "UClgFf9mS1mZI2D_vo-ZTpmQ": ("CONMEBOL Libertadores", "es", "libertadores"),
    "UCw7eDYHnA-2PIr-qIldYeBQ": ("CONMEBOL Sudamericana", "es", "sudamericana"),
    "UCmQp6ZaAejJKKkXc_Y_lh1A": ("J.LEAGUE", "en", "JLEAGUEInternational"),
    "UCYVxbD_KLbC39PPW9iTBcmQ": ("K League", "ko", "kleaguehighlights"),
    "UC55yDKHTJcYllsWMSlYMWrg": ("Qatar Stars League", "ar", "QSLTV"),
    "UC3mQCPDzpRstR58t9nfQ_Ew": ("UAE Pro League", "ar", "uaeproleague"),
    "UCymdjC8B1J5EBIWkBx2Locg": ("Cytavision Sports", "el", "CytavisionSports"),
    "UCRN5ho3UGhUi7ZCBe2G2f2w": ("Arryadia", "ar", "ArryadiaTv"),
    "UC0jQd1_qQAT4an-dDaG1Sww": ("AUF TV", "es", "AUFoficial"),
    "UCF8Fpc7bPHC8Jrflci-mUiQ": ("Abu Dhabi Sports", "ar", "adsportstv"),
    "UCAb1ZnVRP06U1iNEgN4POXw": ("FUTV", "es", "futvcr"),
    "UCSZbXT5TLLW_i-5W8FZpFsg": ("MLS", "en", "mls"),
    "UCq8BPLXtFeiSFOvmJrknWGg": ("Liga MX", "es", "LIGABBVAMX"),
    "UCfMo0xj-sbdzHuzxvKdu1hw": ("DFB", "de", "DFB"),
    "UCUnVodBnteAdGONNcUpS_kw": ("FIGC", "it", "nazionaledicalcio"),
    "UCsaS5aZjlJPJCzNwjEc3waw": ("Équipe d'Écosse", "en", "ScotlandNationalTeam"),
    "UCcz1Tizq8IFdEguy3smvnhA": ("Łączy nas piłka", "pl", "LaczynaspikaTV"),
    "UCJmCVoUfCBQb9lcfXIS8nXQ": ("Liga Profesional", "es", "LigaProfesional"),
    "UCZjpA3YBPXvJv3pg4SPEjfw": ("Win Sports", "es", "winsportstv"),
    "UC9QZZRUajPEoo1Q-V3MfvnQ": ("TV 2 Sport", "no", "TV2Sport_no"),
    "UC88hh03v2urBaf6caOnh6Bw": ("Chance Liga", "cs", "ChanceLiga-c3y"),
    "UCrfu1VaYOZ_-FBGQMzKFfMA": ("K League", "en", "KLeagueintl"),
    "UC7am34-1rGU_ky1vWYnoOJQ": ("DFB", "en", "UC7am34-1rGU_ky1vWYnoOJQ"),
    "UC4f_is0qbF8WTiJlPWqn8Rw": ("Deportes TVC", "es", "deportestvchn"),
    "UCr5K057x3mHroPHsNk9OiwA": ("CAF TV", "en", "CAF_TV"),
    "UCvEJrtUk0C2wh3P-9DOdblA": ("Fanatiz", "es", "Fanatiz"),
    "UCXnPiEv1DoUCDAqDUXT9shQ": ("ESPN NL", "nl", "ESPNnl"),
    "UCINrlkmrXi4a-kOl6unb51A": ("sport tv", "pt", "UCINrlkmrXi4a-kOl6unb51A"),
    "UCgCKagVhzGnZcuP9bSMgMCg": ("ge tv", "pt", "getv"),
    "UCFHE5FRBeksxt7YoFPGeKPw": ("CONMEBOL Sudamericana", "pt", "SudamericanaBR"),
    "UCCmo_NIuQR5eU4AvBa6sEQQ": ("EFL", "en", "theEFL"),
    "UCQ2Nj3zHw3ajTMgO7T4ABLw": ("FOX Deportes", "es", "Foxdeportes_CAM"),
    "UCEIbXco8hU9oDHXGo1kwIlA": ("Novasports", "el", "UCEIbXco8hU9oDHXGo1kwIlA"),
    "UCqfCJBfrFSO4tZM1LNZTBFQ": ("Claro Sports", "es", "clarosports"),
    "UCyuLjFPzlkMSYJpIpY8M6qA": ("CONMEBOL Libertadores", "pt", "LibertadoresBR"),
    "UCbFLOf9Un_x4KRIrJbj7DjA": ("NI Football League", "en", "OfficialNIFL"),
    "UCjuyq44hUUh0BKa7y4r5OiQ": ("Prima Sport", "ro", "PrimaSportTV"),
    "UCdZuGHA8fV0oKQRCE4AYV0A": ("MAXSport", "hr", "max-sport"),
    "UC3PLCyEg6eElkWF-aLDL5Rw": ("M4 Sport", "hu", "M4Sport-Hivatalos"),
    "UCD3rTNWI-2AdprNnsXlC0nQ": ("Go Ahead Eagles", "nl", "UCD3rTNWI-2AdprNnsXlC0nQ"),
    "UCQ9ElvawvfGZip6ZtUvo2hQ": ("PEC Zwolle", "nl", "UCQ9ElvawvfGZip6ZtUvo2hQ"),
    "UCMAgISeFFMzClo_72HIL6GA": ("ADO Den Haag", "nl", "UCMAgISeFFMzClo_72HIL6GA"),
    "UCywIk9gmEzBbjE7cGT0FG8Q": ("FC Twente", "nl", "UCywIk9gmEzBbjE7cGT0FG8Q"),
    "UCnZJsm8wS5_ZWPRHPINWeEw": ("SC Cambuur", "nl", "UCnZJsm8wS5_ZWPRHPINWeEw"),
    "UC4YFrHs1ZzkW0BSuy0r7n6Q": ("FC Groningen", "nl", "UC4YFrHs1ZzkW0BSuy0r7n6Q"),
    "UCXuBAfEJGzrDI962POtwOdA": ("AZ Alkmaar", "nl", "UCXuBAfEJGzrDI962POtwOdA"),
    "UC_2ynsXrRrKP8zYrU7Hc06A": ("PSV", "nl", "UC_2ynsXrRrKP8zYrU7Hc06A"),
    "UCAm1W5LwDRIVo4sCfjsImWg": ("scHeerenveen", "nl", "UCAm1W5LwDRIVo4sCfjsImWg"),
    "UCGpf7WX7R1one-NwOvg_PbQ": ("AFC Ajax", "nl", "UCGpf7WX7R1one-NwOvg_PbQ"),
    "UC4dZheVrm6gwxta9HQwoaHg": ("FC Utrecht", "nl", "UC4dZheVrm6gwxta9HQwoaHg"),
    "UC8jk5fdSMwHt6-cLYXTAYuA": ("Sparta Rotterdam", "nl", "UC8jk5fdSMwHt6-cLYXTAYuA"),
    "UCg_DGzRRIQlXpHxCrMMiAIQ": ("Feyenoord", "nl", "UCg_DGzRRIQlXpHxCrMMiAIQ"),
}
# Chaînes dont la lecture dans notre page est refusée (réclamation Content ID) alors que l'API les dit intégrables : on ouvre YouTube
HORS_PAGE = {"UCfj4kQ6_mYO5r4hzX5KloVw"}      # beIN SPORTS France, constaté par le propriétaire (Benfica - Sporting, 30/12/2026)
PAR_HANDLE = {v[2].casefold(): k for k, v in CHAINES.items()}

# Chaînes en français lues à chaque passage. `comps` : compétitions qu'elle peut couvrir (None = toutes) ; `comp_citee` : la compétition doit être nommée ;
# `souple` : deux équipes + compétition nommée suffisent (le titre n'annonce pas le résumé) ; `preuve_fr` : ignorée tant que la lecture en France n'est pas prouvée.
SELECTIONS = {"ldn", "euro", "cdm", "cnl", "can", "copa", "gold", "acup", "ofcn", "sud_q"}
# clubs des Pays-Bas : « Samenvatting A - B » (la chaîne d'ESPN, elle, est souvent bloquée hors du pays)
CLUBS_NL = (('UCD3rTNWI-2AdprNnsXlC0nQ', 'UCQ9ElvawvfGZip6ZtUvo2hQ', 'UCMAgISeFFMzClo_72HIL6GA', 'UCywIk9gmEzBbjE7cGT0FG8Q', 'UCnZJsm8wS5_ZWPRHPINWeEw', 'UC4YFrHs1ZzkW0BSuy0r7n6Q', 'UCXuBAfEJGzrDI962POtwOdA', 'UC_2ynsXrRrKP8zYrU7Hc06A', 'UCAm1W5LwDRIVo4sCfjsImWg', 'UCGpf7WX7R1one-NwOvg_PbQ', 'UC4dZheVrm6gwxta9HQwoaHg', 'UC8jk5fdSMwHt6-cLYXTAYuA', 'UCg_DGzRRIQlXpHxCrMMiAIQ'))
ETRANGER = {"liga", "ll2", "por", "bl", "bl2", "sa", "tur", "pl", "eng2", "cdr", "dfb", "cit", "fac"}
LECTURE: Dict[str, Dict[str, Any]] = {
    # Ligue 1 et Ligue 2 : la version française de chaque match (l'anglaise, donnée par FotMob, est bloquée en France pour la Ligue 1)
    "UCQsH5XtIc9hONE1BQjucM0g": {"comps": {"fl1"}, "comp_citee": True, "preuve_fr": True, "affiche": True},
    "UCvahPKdJhfMHDN0PbJ3nSNg": {"comps": {"fl2"}, "comp_citee": True, "preuve_fr": True, "affiche": True},
    "UCHWBv7p6AuGUM29HQv6FD0w": {"comps": {"fl3", "cdf"}},
    "UCfj4kQ6_mYO5r4hzX5KloVw": {"comps": ETRANGER | SELECTIONS},
    "UC8ggH3zU61XO0nMskSQwZdA": {"comps": {"pl", "ucl", "uel", "uecl"}},
    "UCAr8_yIBSIEsZ5fTIIqIKGQ": {"comps": {"pl"}, "comp_citee": True, "preuve_fr": True},
    "UC3ABnxyYGryqn2bSLyQKkYQ": {"comps": {"liga", "sa", "bl", "cdmc"}, "comp_citee": True},
    "UCSJxne19pJyW7l7HjHM-LRg": {"comps": {"ksa", "acle", "acl2"}},
    "UCeJlXGyEl7kBgQJKADAHM3A": {"comps": SELECTIONS | {"cdf"}},
    "UCjRqDyF6BnpE7_FW9TuMZlw": {"comps": SELECTIONS, "souple": True},
    "UCyIV8rkza5Uk_sJIhqilBvQ": {"comps": SELECTIONS, "souple": True},
    "UCZYeLruZnUvYvO6QRTiy88Q": {"comps": {"bel"}},
}
LANGUE_COMP = {"eng2": "en", "pl": "en", "fac": "en", "ned": "nl", "den": "da", "sa": "it", "sb": "it", "cit": "it", "liga": "es", "ll2": "es", "cdr": "es", "bl": "de", "bl2": "de",
               "dfb": "de", "aut": "de", "por": "pt", "tur": "tr", "gre": "el", "pol": "pl", "nor": "no", "cze": "cs", "arg": "es", "col": "es", "ecu": "es", "uru": "es",
               "mex": "es", "fl1": "fr", "fl2": "fr", "fl3": "fr", "cdf": "fr", "tdc": "fr", "mls": "en", "rsa": "en",
               "bra": "pt", "egy": "ar", "hon": "es", "kor": "ko"}

# Noms français d'usage dans les titres (clé = nom normalisé de nos données ou de FotMob)
ALIAS_FR = {"sevilla": ("seville",), "napoli": ("naples",), "barcelona": ("barcelone", "barca"), "manchester city": ("man city",), "manchester united": ("man united", "man utd"),
            "man city": ("manchester city",), "man united": ("manchester united",), "man utd": ("manchester united",), "psg": ("paris saint germain", "paris sg"),
            "paris saint germain": ("psg", "paris sg", "paris"), "paris": ("psg", "paris saint germain", "paris sg"), "bayern munchen": ("bayern munich",), "roma": ("rome",),
            "como": ("come",), "parma": ("parme",), "genoa": ("genes",), "sporting": ("sporting cp", "sporting portugal"), "sporting cp": ("sporting",), "wolves": ("wolverhampton",),
            "nottm forest": ("nottingham forest", "nottingham"), "nottingham forest": ("nottingham",), "tottenham hotspur": ("tottenham",), "spurs": ("tottenham",), "real betis": ("betis",),
            "atletico madrid": ("atletico",), "atletico": ("atletico madrid",), "athletic club": ("athletic bilbao", "bilbao"), "athletic": ("athletic bilbao", "bilbao"),
            "inter": ("inter milan",), "internazionale": ("inter milan", "inter"), "milan": ("ac milan",), "gladbach": ("monchengladbach",), "leverkusen": ("bayer leverkusen",),
            "valencia": ("valence",), "mallorca": ("majorque",), "villarreal": ("villareal",), "girona": ("gerone",), "bologna": ("bologne",), "torino": ("turin",), "marseille": ("om",), "lyon": ("ol", "olympique lyonnais"),
            "olympique lyonnais": ("lyon", "ol"), "queens park rangers": ("qpr",)}
# Mots communs à plusieurs clubs : jamais distinctifs seuls
COMMUNS = set("""fc afc cf sc ac as us rc sco cd ud sv vfl vfb tsv fk sk nk bk if ks cp ca club real sporting athletic atletico united city town saint sankt racing deportivo union olympique
olympic stade etoile star red stars royal inter milan madrid manchester paris sheffield bristol lisbonne lisbon belgrade london londres dynamo dinamo spartak lokomotiv partizan rovers wanderers
county albion hotspur forest north south west east nord sud ouest est al el the de la le les du des republique pays bas ile iles equipe national nacional sport sports bayern munich munchen
borussia bayer arabie saoudite coree congo guinee irlande new york los angeles san santa santos antwerp football ii iii b""".split()) - {"bayern"}

# « Revivez les meilleurs moments de STADE RENNAIS - AS MONACO (4-2) » : l'affiche et le score que la ligue écrit dans la description
AFFICHE = re.compile(r"meilleurs moments de ([^\n(]+?) - ([^\n(]+?) \((\d+) ?- ?(\d+)\)", re.I)


LECTURE.update({c: {"comps": {"ned", "ucl", "uel", "uecl"}, "preuve_fr": True, "nl": True} for c in CLUBS_NL})
LECTURE["UCXnPiEv1DoUCDAqDUXT9shQ"] = {"comps": {"ned"}, "preuve_fr": True, "nl": True}          # ESPN NL
LECTURE["UC6UL29enLNe4mqwTfAyeNuw"] = {"comps": {"bl2"}, "preuve_fr": True}                      # Bundesliga (2. Bundesliga)


# Clubs engagés en coupes d'Europe (`chaines_clubs.json` : [chaîne, nom, langue, nom de l'équipe dans nos données]), relevés le 31/12/2026.
# Une chaîne n'est lue que si son club a un match européen récent sans résumé (`chaines_a_lire`) : quota de l'API.
EURO = {"ucl", "uel", "uecl"}
JOURS_CLUB = 6
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "chaines_clubs.json"), encoding="utf-8") as _f:
    for _c, _n, _l, _e in json.load(_f):
        if _c not in CHAINES:
            CHAINES[_c] = (_n, _l, _c)
            PAR_HANDLE[_c.casefold()] = _c
            LECTURE[_c] = {"comps": EURO, "preuve_fr": True, "club": _e}


def chaines_a_lire(matchs: List[Dict[str, Any]], publies: Set[Tuple[str, str]], auj: dt.date, reprise: bool) -> List[str]:
    """Toutes les chaînes de `LECTURE`, sauf celles d'un club qui n'a pas de match européen récent sans résumé."""
    voulus = {(m["m"].get(c) or {}).get("name") for m in matchs if m["comp"] in EURO and (m["comp"], m["id"]) not in publies
              and (reprise or (auj - dt.date.fromisoformat(m["jour"])).days <= JOURS_CLUB) for c in ("home_team", "away_team")}
    return [c for c, r in LECTURE.items() if "club" not in r or r["club"] in voulus]


def fenetre(par_jour: Dict[str, List[Dict[str, Any]]], publiee: str, comps: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Les seuls matchs qu'une vidéo publiée ce jour-là peut résumer (évite de comparer chaque vidéo à toute la saison)."""
    p = dt.date.fromisoformat(publiee)
    return [m for k in range(JOURS_PUBLICATION + 1) for m in par_jour.get((p - dt.timedelta(days=k)).isoformat(), []) if comps is None or m["comp"] in comps]


# Indices d'un résumé : dans le titre, ou dans la partie de la description propre à la vidéo
RESUME = re.compile(r"\b(resumo|sintesi|skrot|rezumat|sazetak|sestrih|resumes?|temps forts|meilleurs moments|faits marquants|highlights?|tous les buts|les buts d|resumen|samenvatting|zusammenfassung|ozet)")
RESUME_DESC = re.compile(r"\b(le resume (du match|de la rencontre|de )|resume video|revivez (le match|la rencontre|les |tous les buts|l integralite des buts)|temps forts (du|de la) (match|rencontre)|meilleurs moments|faits marquants)")
# Ce qui n'est jamais le résumé du match des équipes premières
EXCLUS = re.compile(r"\b(samenvatting|debriefs?|debats?|reactions?|conf|conference|interviews?|entretien|notes|tirage|compos?|composition|avant match|pronostics?|prono|preview|avant gout|coulisses|inside|vestiaire|tunnel|"
                    r"replays?|en direct|live|watch along|ref cam|top (buts|arrets|\d+)|plus beaux?|le jour ou|retro|souvenir|histoire|legende|parcours|recap|bande annonce|resumes? des|journee en|"
                    r"feminin\w*|feminines?|dames|vrouwen|jong|onder \d+|femminile|kobiet|uyl|women s?|femmes|bleues|bleuets|bleuettes|espoirs|olympiques?|arkema|lyonnes|u ?(15|16|17|18|19|20|21|23)|moins de \d+|youth|primavera|futsal|beach soccer|"
                    r"rugby|top 14|champions cup|basket\w*|betclic elite|euroleague|eurocup|nba|nfl|nhl|volley\w*|handball|starligue|hockey|tennis|flechettes|darts|mma|boxe|esports?|efootball|ea sports fc \d+)\b")
EXCLUS_FEMININ = re.compile(r"\b(feminin\w*|femenin\w*|frauen|women s?|wsl|u ?(17|18|19|20|21|23)|youth|primavera|vrouwen|jong|onder \d+|femminile|kobiet|uyl)\b")
EXCLUS_SOUPLE = re.compile(r"\"|«|“")          # déclaration citée : une réaction, pas un résumé
COMPS_TITRE = [(re.compile(r), set(c.split())) for r, c in (
    (r"\bligue des nations\b|\bnations league\b", "ldn cnl"), (r"\bcoupe du monde des clubs\b|\bclub world cup\b", "cdmc"), (r"\b(qualif\w*|eliminatoires|barrages?)\b.*\b(mondial|coupe du monde|euro)\b|\bcoupe du monde(?! des clubs)|\bmondial\b", "cdm euro"),
    (r"\beuro 20\d\d\b", "euro"), (r"\bligue des champions\b|\bchampions league\b|\bldc\b", "ucl acle cafcl"), (r"\bligue europa\b|\beuropa league\b", "uel"), (r"\bligue conference\b|\bconference league\b", "uecl"),
    (r"\bcoupe de france\b", "cdf"), (r"\btrophee des champions\b", "tdc"), (r"\bcoupe du roi\b|\bcopa del rey\b", "cdr"), (r"\bdfb pokal\b|\bcoupe d allemagne\b", "dfb"), (r"\bcoppa italia\b|\bcoupe d italie\b", "cit"),
    (r"\bfa cup\b", "fac"), (r"\bcarabao cup\b|\bleague cup\b|\bsupercoupe\b|\bsupercopa\b|\bsuper cup\b|\bkings? cup\b|\bcoupe du roi saoudien\w*|\bmatch amical\b|\bamical\b", ""),
    (r"\bpremier league\b", "pl egy"), (r"\bla ?liga\b", "liga ll2"), (r"\bserie a\b", "sa bra"), (r"\bbundesliga\b", "bl bl2 aut"), (r"\bliga portugal\b", "por"), (r"\bligue 1\b", "fl1 alg tun"), (r"\bligue 2\b", "fl2"), (r"\bligue 3\b", "fl3"),
    (r"\bcan 20\d\d\b|\bcoupe d afrique\b", "can"), (r"\bcopa america\b", "copa"))]

YT_API = "https://www.googleapis.com/youtube/v3/"
COMPTEUR = {"oembed": 0, "rss": 0, "api": 0}


# ------------------------------------------------------------------------------
# Lecture de YouTube
# ------------------------------------------------------------------------------
def _get(url: str) -> Tuple[int, str]:
    """(code HTTP, texte) ; 0 = panne réseau."""
    for essai in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": em.UA, "Accept-Language": "fr"}), timeout=20) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code < 500 and not (e.code == 404 and "feeds/" in url):      # le flux RSS de YouTube répond parfois 404 à tort
                return e.code, ""
        except Exception:
            pass
        time.sleep(1 + essai)
    return 0, ""


def _api(ressource: str, cle: str, **p: Any) -> Optional[Dict[str, Any]]:
    COMPTEUR["api"] += 1
    code, t = _get(YT_API + ressource + "?" + urllib.parse.urlencode({**p, "key": cle}))
    if code != 200:
        print(f"[VIDEOS] API YouTube, {ressource} : réponse {code}")          # jamais l'adresse : elle contient la clé
        return None
    try:
        return json.loads(t)
    except ValueError:
        return None


def duree_s(iso: str) -> Optional[int]:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    return sum(int(x or 0) * k for x, k in zip(m.groups(), (86400, 3600, 60, 1))) if m else None


def lisible_fr(restriction: Any) -> bool:
    """`regionRestriction` : « allowed » = liste fermée de pays, « blocked » = pays exclus."""
    r = restriction or {}
    return "FR" in r["allowed"] if isinstance(r.get("allowed"), list) else "FR" not in (r.get("blocked") or [])


def fiches_api(ids: Iterable[str], cle: str, aujourdhui: str) -> Dict[str, Optional[Dict[str, Any]]]:
    """{vidéo: fiche}, None = supprimée ou privée ; un lot en panne est absent du résultat."""
    ids, out = sorted(set(ids)), {}
    for i in range(0, len(ids), 50):
        lot = ids[i:i + 50]
        d = _api("videos", cle, part="snippet,contentDetails,status", id=",".join(lot), maxResults=50)
        if d is None:
            continue
        out.update({v: None for v in lot})
        for x in d.get("items") or []:
            s, c, st = x.get("snippet") or {}, x.get("contentDetails") or {}, x.get("status") or {}
            if st.get("privacyStatus") == "private":
                continue
            out[x["id"]] = {"c": s.get("channelId") or "", "n": s.get("channelTitle") or "", "t": s.get("title") or "", "i": int(bool(st.get("embeddable"))),
                            "fr": int(lisible_fr(c.get("regionRestriction"))), "d": duree_s(c.get("duration") or ""), "v": aujourdhui}
    return out


def fiche_oembed(vid: str, aujourdhui: str) -> Optional[Dict[str, Any]]:
    """Fiche partielle sans clé : 200 = lisible dans une page ; 401 = lecture refusée, chaîne inconnue ; 404 = supprimée ; None = panne."""
    COMPTEUR["oembed"] += 1
    code, t = _get("https://www.youtube.com/oembed?" + urllib.parse.urlencode({"format": "json", "url": "https://www.youtube.com/watch?v=" + vid}))
    if code == 200:
        try:
            d = json.loads(t)
        except ValueError:
            return None
        u = urllib.parse.unquote(str(d.get("author_url") or "")).rstrip("/").split("/")[-1].lstrip("@")
        return {"c": u if u.startswith("UC") and len(u) == 24 else PAR_HANDLE.get(u.casefold(), ""), "n": d.get("author_name") or "", "t": d.get("title") or "", "i": 1, "v": aujourdhui}
    return {"c": "", "n": "", "t": "", "i": 0, "v": aujourdhui} if code in (400, 401, 403, 404) else None


def videos_rss(chaine: str) -> List[Dict[str, Any]]:
    """Les 15 dernières vidéos (sans les « shorts », que le lien du flux distingue)."""
    COMPTEUR["rss"] += 1
    _, t = _get("https://www.youtube.com/feeds/videos.xml?channel_id=" + chaine)
    out = []
    for e in re.findall(r"<entry>(.*?)</entry>", t, re.S):
        g = lambda p: (lambda m: html.unescape(m.group(1)) if m else "")(re.search(p, e, re.S))
        if "/shorts/" not in g(r'<link rel="alternate" href="([^"]*)"'):
            out.append({"id": g(r"<yt:videoId>(.*?)</yt:videoId>"), "c": chaine, "t": g(r"<title>(.*?)</title>"), "p": g(r"<published>(.*?)</published>")[:10], "desc": g(r"<media:description>(.*?)</media:description>")})
    return out


def videos_api(chaine: str, cle: str, depuis: str) -> List[Dict[str, Any]]:
    """Vidéos publiées depuis `depuis` (liste des mises en ligne de la chaîne, 50 par page, 1 unité la page)."""
    out, page = [], ""
    for _ in range(80):
        p = {"part": "snippet,contentDetails", "playlistId": "UU" + chaine[2:], "maxResults": 50}
        d = _api("playlistItems", cle, **({**p, "pageToken": page} if page else p))
        items = (d or {}).get("items") or []
        for x in items:
            s = x.get("snippet") or {}
            out.append({"id": (x.get("contentDetails") or {}).get("videoId") or "", "c": chaine, "t": s.get("title") or "", "desc": s.get("description") or "",
                        "p": ((x.get("contentDetails") or {}).get("videoPublishedAt") or s.get("publishedAt") or "")[:10]})
        page = (d or {}).get("nextPageToken") or ""
        if not page or not items or min(v["p"] for v in out[-len(items):]) < depuis:
            break
    return [v for v in out if v["p"] >= depuis]


# ------------------------------------------------------------------------------
# Reconnaissance d'un résumé (sans réseau)
# ------------------------------------------------------------------------------
_TR = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "ł": "l", "Ł": "L", "đ": "d", "ß": "ss", "œ": "oe", "ı": "i", "’": " ", "'": " "})


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", netutil.normalize((s or "").translate(_TR))).strip()


def noms(equipe: Dict[str, Any], fm: Iterable[str] = ()) -> Set[str]:
    """Écritures d'une équipe, normalisées ; un nom fait seulement de mots communs (« Paris FC ») n'est gardé qu'entier."""
    out: Set[str] = set()
    for n in [x for x in em._noms_equipe(equipe) if not re.fullmatch(r"[A-Z]{3}", x)] + list(fm):      # code de pays (« ALB ») : jamais un nom
        n = norm(n)
        if not n:
            continue
        out.add(n)
        court = " ".join(m for m in n.split() if m not in {"fc", "afc", "cf", "sc", "ac", "as", "us", "rc", "ca", "cd", "ud", "sv", "fk", "sk", "nk", "bk", "sco", "club", "1899", "ogc", "aj", "ea"})
        if court and not all(m in COMMUNS for m in court.split()):
            out.add(court)
        else:
            court = n
        for base in (n, court):
            out.update(ALIAS_FR.get(base, ()))
    return {n for n in out if len(n) > 1}


def cite(texte: str, ecritures: Set[str]) -> int:
    """Force de la citation d'une équipe dans un texte normalisé : longueur du nom entier trouvé, 1 pour un mot distinctif seul, 0 sinon."""
    t = f" {texte} "
    entier = max((len(n) for n in ecritures if f" {n} " in t), default=0)
    if entier:
        return 1 + entier
    mots = {m for n in ecritures for m in n.split() if len(m) > 3 and m not in COMMUNS}
    return int(any(f" {m} " in t for m in mots))


def scores_du_titre(titre: str) -> List[Tuple[int, int]]:
    """Scores écrits « 2-1 » (jamais une saison « 26-27 » ni une date)."""
    return [(int(a), int(b)) for a, b in re.findall(r"(?<![\d/.\-–])(\d{1,2})\s?[-–:]\s?(\d{1,2})(?![\d/\-–:]|\s?(?:h|min)\b)", titre) if int(a) <= 15 and int(b) <= 15]


def comps_citees(texte: str) -> Optional[Set[str]]:
    """Compétitions nommées ; None = aucune ; ensemble vide = une compétition que nous ne suivons pas."""
    trouve = [c for r, c in COMPS_TITRE if r.search(texte)]
    return set.intersection(*trouve) if trouve else None


def description_propre(videos: List[Dict[str, Any]]) -> None:
    """Pose `propre` : la description sans les paragraphes répétés d'une vidéo à l'autre (abonnez-vous, « tous les résumés sont sur… ») ni les liens."""
    vus: Dict[str, int] = {}
    for v in videos:
        for l in {norm(x) for x in (v.get("desc") or "").split("\n")}:
            vus[l] = vus.get(l, 0) + 1
    for v in videos:
        lignes = [x for x in (v.get("desc") or "").split("\n") if x.strip() and vus[norm(x)] < 3 and "http" not in x and "www." not in x and not re.match(r"\W*(resumes, buts|abonnez)", netutil.normalize(x))]
        v["propre"] = " ".join(lignes[:3])[:500]


# Chaînes de club : elles publient surtout autre chose (conférences, réactions, compilations). Le titre doit annoncer le résumé ou porter le score, sans citation.
EXCLUS_CLUB = re.compile(r"\b(pressekonferenz|presskonferens|preses|konferencija za medije|konferencia prasowa|tiskov\w*|press conference|conferin\w*|conferenza|rueda de prensa|flash interview|best\b.*\bgoals|goals under|all goals against)\b")
# « résumé » que `norm` ne garde pas ou que les chaînes de compétition n'emploient pas
RESUME_CLUB = re.compile(r"zostrih|santrauka|osszefoglalo|огляд|обзор|резюме", re.I)


def titre_de_club(titre: str) -> bool:
    t = norm(titre)
    return not re.search(r"[\"«“„]", titre) and not EXCLUS_CLUB.search(t) and bool(RESUME.search(t) or RESUME_CLUB.search(titre) or RESUME_CLUB.search(t) or scores_du_titre(titre))


def est_resume(v: Dict[str, Any], regle: Dict[str, Any]) -> bool:
    """Faisceau d'indices : rien d'exclu, durée plausible (si connue), et le résumé annoncé par le titre ou la description, ou la forme propre à la chaîne."""
    t, d = norm(v["t"]), norm(v.get("propre") or "")
    if EXCLUS.search(t.replace("samenvatting", "") if regle.get("nl") else t) or re.search(r"\b(live coverage|en direct|en replay|watch live|english commentary)\b", d) or "#shorts" in v["t"].lower():
        return False
    if "club" in regle and not titre_de_club(v["t"]):
        return False
    if v.get("d") is not None and not DUREE_MIN <= v["d"] <= DUREE_MAX:
        return False
    if RESUME.search(t) or RESUME_DESC.search(d) or "club" in regle and RESUME_CLUB.search(v["t"]):
        return True
    if EXCLUS_SOUPLE.search(v["t"]):
        return False
    if regle.get("souple"):       # Téléfoot, L'Équipe : compétition nommée, sans score (leurs débriefs commencent par « France 2-1 Turquie : »)
        return comps_citees(t) is not None and not scores_du_titre(v["t"])
    return v.get("d") is not None and v["d"] >= 100 and (comps_citees(t) is not None or bool(scores_du_titre(v["t"])))


def associer(v: Dict[str, Any], regle: Dict[str, Any], matchs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Le seul match que la vidéo peut résumer, sinon None. `matchs` : {id, comp, jour, nh, na, sh, sa}."""
    if not est_resume(v, regle):
        return None
    t = norm(v["t"])
    annees = [int(a) for a in re.findall(r"\b(?:19|20)\d\d\b", t)]
    if annees and int(v["p"][:4]) not in annees:
        return None                                   # archive : « Résumé Ligue Europa 2017-2018 »
    citees, scores = comps_citees(t), scores_du_titre(v["t"])
    affiche = AFFICHE.search(v.get("propre") or "") if regle.get("affiche") else None
    if affiche:                                   # le titre ne nomme parfois qu'un surnom : la description donne les deux clubs et le score
        t, scores = f"{t} {norm(affiche[1])} {norm(affiche[2])}", [(int(affiche[3]), int(affiche[4]))]
    if regle.get("comp_citee") and not citees:
        return None
    tout = t + " " + norm(v.get("propre") or "")
    cands: List[Tuple[int, Dict[str, Any]]] = []
    for m in matchs:
        if not (0 <= (dt.date.fromisoformat(v["p"]) - dt.date.fromisoformat(m["jour"])).days <= JOURS_PUBLICATION):
            continue
        if regle.get("comps") is not None and m["comp"] not in regle["comps"] or citees is not None and m["comp"] not in citees:
            continue
        if scores and (m["sh"], m["sa"]) not in scores and (m["sa"], m["sh"]) not in scores:
            continue
        h, a = cite(t, m["nh"]), cite(t, m["na"])
        if not (h and a):                             # une seule équipe dans le titre : l'autre peut être dans la description
            h2, a2 = cite(tout, m["nh"]), cite(tout, m["na"])
            if not (h or a) or not (h2 > 1 and a2 > 1):
                continue
            h, a = h or 1, a or 1
        cands.append((h + a, m))
    if not cands:
        return None
    mieux = max(f for f, _ in cands)
    gagnants = [m for f, m in cands if f == mieux]
    return gagnants[0] if len(gagnants) == 1 else None


def chaine_de_club(nom: str, m: Dict[str, Any]) -> bool:
    """La chaîne porte le nom de l'un des deux clubs (lien donné par FotMob seulement), et n'est pas une chaîne de supporters."""
    n = norm(nom)
    return bool(n) and not re.search(r"\b(fans?|supporters?|news|actu|goals?|highlights?|best|world|hd|zone|planet)\b", n) and max(cite(n, m["nh"]), cite(n, m["na"])) > 0


def presenter(vid: str, f: Dict[str, Any], m: Dict[str, Any], avec_cle: bool) -> Optional[List[Any]]:
    """[vidéo, chaîne, langue, lisible dans la page], ou None si la vidéo est supprimée, bloquée en France, ou d'une chaîne non officielle sans preuve de lecture en France."""
    if f.get("fr") == 0 or f.get("x"):
        return None
    if f["c"] in CHAINES:
        nom, langue, _ = CHAINES[f["c"]]
        if "samenvatting" in norm(f["t"]):            # la Pro League publie chaque résumé dans les deux langues
            langue = "nl"
        if LECTURE.get(f["c"], {}).get("preuve_fr") and f.get("fr") != 1:
            return None
    elif chaine_de_club(f["n"], m):
        nom = f["n"].strip()
        langue = "fr" if re.search(r"\bresume\b", norm(f["t"])) or "psg" in norm(nom).split() else LANGUE_COMP.get(m["comp"], "")
    elif f.get("fr") == 1 and f["n"].strip():      # autre chaîne, en repli : le lien vient de FotMob, qui l'a rattaché à ce match
        nom, langue = f["n"].strip(), LANGUE_COMP.get(m["comp"], "")
    else:
        return None
    if "club" in LECTURE.get(f["c"], {}) and not titre_de_club(f["t"]):     # aussi les vidéos déjà rattachées
        return None
    if EXCLUS_FEMININ.search(norm(f["t"])) or f.get("d") is not None and not 30 <= f["d"] <= DUREE_LONG:
        return None
    return [vid, nom, langue, 0 if f["c"] in HORS_PAGE else f["i"]]


def officielle(f: Dict[str, Any], m: Dict[str, Any]) -> bool:
    return f.get("c") in CHAINES or chaine_de_club(f.get("n") or "", m)


def rang(x: List[Any]) -> Tuple[int, int]:
    return ({"fr": 0, "en": 1}.get(x[2], 2), 1 - x[3])


# ------------------------------------------------------------------------------
# Passage
# ------------------------------------------------------------------------------
def lire_matchs(donnees: str, coupes: str, depuis: str) -> List[Dict[str, Any]]:
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for chemin, _, _ in interet.sources(donnees, coupes):
        jour = os.path.basename(chemin)[:10]
        if jour < depuis:
            continue
        for comp, bloc in ((em._lire_json(chemin) or {}).get("competitions") or {}).items():
            for m in bloc.get("matches") or []:
                H, A = m.get("home_team") or {}, m.get("away_team") or {}
                mid = str(m.get("match_id") or m.get("espn_id") or "")
                try:
                    sh, sa = int(H.get("score")), int(A.get("score"))
                except (TypeError, ValueError):
                    continue
                if m.get("finished") and mid:
                    j = (m.get("date") or jour)[:10]
                    out[comp, mid] = {"id": mid, "comp": comp, "jour": j, "nh": noms(H), "na": noms(A), "sh": sh, "sa": sa, "fm": str(m.get("fm_id") or ""), "m": {"home_team": H, "away_team": A, "date": j}}
    return sorted(out.values(), key=lambda m: (m["jour"], m["id"]), reverse=True)


def a_relire(e: Dict[str, Any], jour: str, maintenant: dt.datetime) -> bool:
    """Le lien FotMob est-il à (re)lire ? Jamais une fois trouvé ; chaque passage les 2 premiers jours, chaque jour jusqu'à J + 10, sinon une seule lecture."""
    if e.get("fmv"):
        return False
    age = (maintenant.date() - dt.date.fromisoformat(jour)).days
    vu = e.get("vu")
    if not e.get("fm") and e.get("r") != RAPPROCHEMENT:
        return True
    if not vu or age <= 2:
        return True
    return age <= JOURS_SUIVI and (maintenant - dt.datetime.fromisoformat(vu + ":00+00:00")).total_seconds() > 20 * 3600


def trouver_fotmob(m: Dict[str, Any], catalogue: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Le match chez FotMob : par ses deux noms ; à défaut, même score, date à un jour près et UNE équipe reconnue, dans un seul match de la compétition
    (« Odense » s'appelle « OB », « Guadalajara » « Chivas »). Une équipe ne joue pas deux fois en deux jours."""
    x = em._trouver_match(m["m"], catalogue)
    if x:
        return x
    cands = [i for i in catalogue if (i.get("hs"), i.get("as")) == (m["sh"], m["sa"]) and em._dates_proches(m["jour"], i.get("date", ""), 1)
             and (cite(norm(i.get("h", "")), m["nh"]) > 1 or cite(norm(i.get("a", "")), m["na"]) > 1)]
    return cands[0] if len(cands) == 1 else None


def lien_fotmob(mid: str) -> Tuple[Optional[str], str]:
    pp, st = em._fm_page_props(f"https://www.fotmob.com/match/{mid}")
    if st != "ok":
        return None, st
    h = (((pp or {}).get("content") or {}).get("matchFacts") or {}).get("highlights") or {}
    x = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([\w-]{11})(?![\w-])", str(h.get("url") or ""))
    return (x.group(1) if x else None), "ok"


def _ecrire(chemin: str, d: Dict[str, Any], cles: Tuple[str, ...]) -> bool:
    """JSON compact, une entrée par ligne (petits écarts d'un commit à l'autre) ; rien si le contenu ne change pas."""
    autres = [f"{json.dumps(k)}:{json.dumps(v, ensure_ascii=False, separators=(',', ':'))}" for k, v in d.items() if k not in cles]
    blocs = [f"{json.dumps(c)}:{{" + ",".join("\n" + json.dumps(k) + ":" + json.dumps(v, ensure_ascii=False, separators=(",", ":")) for k, v in sorted(d[c].items())) + "\n}" for c in cles]
    t = "{" + ",".join(autres + blocs) + "}\n"
    try:
        with open(chemin, encoding="utf-8") as f:
            if f.read() == t:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:
        f.write(t)
    os.replace(chemin + ".tmp", chemin)
    return True


def passer(donnees: str, coupes: str, depuis: str = "", budget_min: float = 12, cle: str = "", maintenant: Optional[dt.datetime] = None) -> Dict[str, int]:
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    fin, auj = time.monotonic() + budget_min * 60, maintenant.date().isoformat()
    reprise = bool(depuis)
    depuis = depuis or (maintenant.date() - dt.timedelta(days=JOURS_SUIVI)).isoformat()
    base = os.path.join(donnees, DOSSIER)
    etat = em._lire_json(os.path.join(base, "etat.json")) or {}
    em_, ev = etat.setdefault("matchs", {}), etat.setdefault("videos", {})     # matchs : {comp|id: {fm, fmv, fr: [vidéos], vu}} ; videos : fiches
    matchs = lire_matchs(donnees, coupes, depuis)
    fiche_m = lambda m: em_.setdefault(f"{m['comp']}|{m['id']}", {})

    # 1. liens de FotMob, du match le plus récent au plus ancien
    a_lire = [m for m in matchs if m["comp"] in FM_IDS and a_relire(em_.get(f"{m['comp']}|{m['id']}") or {}, m["jour"], maintenant)]
    dates: Dict[str, Set[str]] = {}
    for m in a_lire:
        dates.setdefault(m["comp"], set()).add(m["jour"])
    lus = trouves = 0
    for m in a_lire:
        if time.monotonic() > fin or em._ERREURS_SUITES["fm"] >= em.MAX_ERREURS_SUITES:
            break
        e = fiche_m(m)
        fid = e.get("fm") or m["fm"]
        if not fid:
            catalogue = em._fm_fixtures(FM_IDS[m["comp"]], dates[m["comp"]])
            x = trouver_fotmob(m, catalogue)
            if x:
                fid = x["id"]
        if fid:
            vid, st = lien_fotmob(fid)
            if st == "erreur":
                continue
            e["fm"] = fid
            if vid:
                e["fmv"] = vid
                trouves += 1
        e["r"] = RAPPROCHEMENT
        e["vu"] = maintenant.strftime("%Y-%m-%dT%H:%M")
        lus += 1
    restants = len(a_lire) - lus

    # 2. chaînes en français
    recents = [m for m in matchs if m["jour"] >= depuis]
    lues: List[Dict[str, Any]] = []
    par_jour: Dict[str, List[Dict[str, Any]]] = {}
    for m in recents:
        par_jour.setdefault(m["jour"], []).append(m)
    with ThreadPoolExecutor(4) as pool:
        publies = {(c, i) for c in EURO for i in ((em._lire_json(os.path.join(base, c + ".json")) or {}).get("matchs") or {})}
        chaines = chaines_a_lire(recents, publies, maintenant.date(), reprise)
        for vs in pool.map(lambda c: videos_api(c, cle, depuis) if cle else videos_rss(c), chaines):
            description_propre(vs)
            lues += [v for v in vs if v["id"] and v["p"]]
    if cle:                                                                   # durée avant de juger ; seulement les vidéos qui citent un de nos matchs
        possibles = []
        for v in lues:
            if v["id"] not in ev:
                t = norm(v["t"] + " " + v.get("propre", ""))
                if any(cite(t, m["nh"]) or cite(t, m["na"]) for m in fenetre(par_jour, v["p"], LECTURE[v["c"]].get("comps"))):
                    possibles.append(v)
        fiches = fiches_api([v["id"] for v in possibles], cle, auj)
    else:
        fiches = {}
    associees = 0
    for v in lues:
        f = fiches.get(v["id"]) or ev.get(v["id"]) or {}
        m = associer({**v, "d": f.get("d")}, LECTURE[v["c"]], fenetre(par_jour, v["p"], LECTURE[v["c"]].get("comps")))
        if m:
            l = fiche_m(m).setdefault("fr", [])
            if v["id"] not in l:
                l.append(v["id"])
                associees += 1
            if fiches.get(v["id"]):
                ev[v["id"]] = fiches[v["id"]]

    # 3. fiches des vidéos : nouvelles, jamais vues avec la clé, ou relues avant 30 jours
    utiles = {x for e in em_.values() for x in [e.get("fmv"), *(e.get("fr") or [])] if x}
    limite = (maintenant.date() - dt.timedelta(days=JOURS_VERIF)).isoformat()
    if cle:
        voulues = [x for x in utiles if x not in ev or ev[x].get("fr") is None or ev[x]["v"] < limite]
        for x, f in fiches_api(voulues, cle, auj).items():
            ev[x] = f or {**(ev.get(x) or {"c": "", "n": "", "t": "", "i": 0}), "x": 1, "v": auj, "fr": 0}
    else:
        nouvelles = [x for x in utiles if x not in ev or (ev[x].get("fr") is None and ev[x]["v"] < limite)]
        with ThreadPoolExecutor(6) as pool:
            for x, f in zip(nouvelles, pool.map(lambda x: fiche_oembed(x, auj), nouvelles)):
                if f:
                    ev[x] = f
    for v in lues:                                                            # intégration refusée sans clé : la chaîne reste connue par son flux
        f = ev.get(v["id"])
        if f and not f["c"]:
            f.update(c=v["c"], t=v["t"])

    # 4. choix, par compétition
    parid = {f"{m['comp']}|{m['id']}": m for m in matchs}
    sorties: Dict[str, Dict[str, Any]] = {}
    for k in {k.split("|")[0] for k in em_}:
        sorties[k] = (em._lire_json(os.path.join(base, k + ".json")) or {}).get("matchs") or {}
    for k, e in em_.items():
        comp, mid = k.split("|", 1)
        ids = [x for x in [e.get("fmv"), *(e.get("fr") or [])] if x]
        m = parid.get(k)
        if m:
            choix = [x for x in (presenter(i, ev[i], m, bool(cle)) for i in dict.fromkeys(ids) if i in ev) if x]
            if choix:
                sorties[comp][mid] = min(choix, key=lambda x: (not officielle(ev[x[0]], m), rang(x)))
                continue
            if all(i in ev for i in ids):
                sorties[comp].pop(mid, None)
        elif mid in sorties[comp] and (ev.get(sorties[comp][mid][0]) or {}).get("fr") == 0:      # match ancien : vidéo supprimée ou bloquée depuis
            sorties[comp].pop(mid)
    for k, s in sorties.items():
        if s or os.path.exists(os.path.join(base, k + ".json")):
            _ecrire(os.path.join(base, k + ".json"), {"version": VERSION, "matchs": s}, ("matchs",))
    _ecrire(os.path.join(base, "etat.json"), {"version": VERSION, "matchs": em_, "videos": ev}, ("matchs", "videos"))
    bilan = {"matchs": len(matchs), "lus": lus, "restants": restants, "liens_fotmob": trouves, "videos_fr": associees, "publies": sum(len(s) for s in sorties.values())}
    print("[VIDEOS] " + ", ".join(f"{k} {v}" for k, v in bilan.items()) + f" ; requêtes {COMPTEUR} ; clé YouTube : {'oui' if cle else 'NON (pays non contrôlés)'}")
    return bilan


# ------------------------------------------------------------------------------
# Essais sans réseau
# ------------------------------------------------------------------------------
def _test() -> None:
    def M(i, comp, jour, h, a, sh, sa):
        return {"id": i, "comp": comp, "jour": jour, "nh": noms({"name": h}), "na": noms({"name": a}), "sh": sh, "sa": sa}
    ms = [M("1", "ldn", "2026-11-15", "France", "Turquie", 2, 1), M("2", "ldn", "2026-11-17", "Danemark", "Norvège", 2, 3), M("3", "pl", "2026-12-29", "Everton", "Man City", 1, 2),
          M("4", "por", "2026-12-28", "Benfica", "Sporting", 3, 2), M("5", "ksa", "2026-12-12", "Al Nassr", "Al Shabab", 2, 0), M("6", "sa", "2026-12-20", "Internazionale", "Juventus", 1, 1),
          M("7", "sa", "2026-12-21", "AC Milan", "Juventus", 2, 0), M("8", "fl1", "2026-12-26", "Strasbourg", "Paris", 0, 2), M("9", "cdf", "2026-12-20", "FC Versailles", "Nantes", 2, 0),
          M("10", "cdf", "2026-12-19", "Riviera FC", "Monaco", 0, 3), M("11", "ksa", "2026-12-22", "Al Ahli", "Al Nassr", 1, 1), M("12", "pl", "2026-12-28", "Manchester United", "Everton", 2, 0)]
    TF, EQ, BE, CA, ZK, DZ, FF, L3 = ("UCjRqDyF6BnpE7_FW9TuMZlw", "UCyIV8rkza5Uk_sJIhqilBvQ", "UCfj4kQ6_mYO5r4hzX5KloVw", "UCAr8_yIBSIEsZ5fTIIqIKGQ", "UCSJxne19pJyW7l7HjHM-LRg",
                                      "UC3ABnxyYGryqn2bSLyQKkYQ", "UCeJlXGyEl7kBgQJKADAHM3A", "UCHWBv7p6AuGUM29HQv6FD0w")
    def essai(c, titre, p, desc="", d=None):
        m = associer({"t": titre, "p": p, "propre": desc, "d": d}, LECTURE[c], ms)
        return m and m["id"]
    # titres réels, sans le mot « résumé » (exemples du propriétaire)
    assert essai(TF, "France - Turquie : En route vers les quarts ? (Ligue des Nations 2026-2027)", "2026-11-15") == "1"
    assert essai(EQ, "Ligue des nations : SCÉNARIO DE DINGUE ! La FOLLE REMONTADA de la Norvège face au Danemark", "2026-11-17") == "2"
    # débriefs, réactions, tirage : jamais
    for t in ("France 2-1 Turquie : Dans la DOULEUR, les Bleus ASSURENT la première place et une place en quarts", "Ligue des Nations : France - Turquie, le débrief",
              'France 2-1 Turquie : "Il y a encore des choses à améliorer" - La réaction de Zinédine Zidane', "Ligue des nations : La FRANCE face à la TURQUIE - Le TIRAGE COMPLET"):
        assert essai(EQ, t, "2026-11-16") is None, t
    assert essai(CA, "Le résumé de Everton vs Man City  - Premier League 2026-27 (J18)", "2026-12-30") == "3"
    assert essai(BE, "Résumé : BENFICA renverse le SPORTING et s'adjuge un DERBY de Lisbonne FOU !", "2026-12-29") == "4"
    assert essai(ZK, "Résumé: Al-Nassr vs Al-Shabab", "2026-12-13") == "5"
    assert essai(ZK, "Résumé FINALE de SUPERCOUPE Al-Ahli vs Al-Nassr", "2026-12-23") is None          # autre compétition, mêmes équipes
    assert essai(ZK, "Al Ahli vs Al-Nassr : La Course aux 1000 Buts de CR7", "2026-12-23") is None
    assert essai(DZ, "Résumé Strasbourg - Paris | Betclic Élite 26-27 | DAZN", "2026-12-26") is None     # basket
    assert essai(DZ, "Inter Milan - Juventus | Serie A 2026 - 2027 | DAZN Highlights", "2026-12-21") == "6"
    assert essai(DZ, "AC Milan - Juventus | Serie A 2026 - 2027 | DAZN Highlights", "2026-12-22") == "7"
    # la description fait foi quand le titre raconte ; une diffusion intégrale n'est pas un résumé
    assert essai(L3, "Le FC Versailles fait sensation face au FC Nantes I 32es Coupe de France", "2026-12-20", "Revivez les faits marquants de la rencontre.") == "9"
    assert essai(FF, "French Cup : Riviera FC (N2 ) - AS Monaco (L1) I Round of 64", "2026-12-20", "Watch live coverage Riviera FC (N2) - AS Monaco (L1). English commentary.") is None
    assert essai(BE, "Un derby de Lisbonne renversant !", "2026-12-29", "Résumé vidéo : le Benfica bat le Sporting") is None      # aucune équipe dans le titre
    # durée (avec la clé), score contradictoire, date, archive
    assert essai(CA, "Everton 1-2 Man City - Premier League", "2026-12-30", d=300) == "3" and essai(CA, "Everton 1-2 Man City - Premier League", "2026-12-30") is None
    assert essai(CA, "Everton 1-2 Man City - Premier League", "2026-12-30", d=5400) is None
    assert essai(CA, "Résumé Everton 3-0 Man City - Premier League", "2026-12-30") is None and essai(CA, "Résumé Everton - Man City - Premier League", "2027-01-09") is None
    assert essai(CA, "Résumé Everton - Man City - Premier League 2017-2018", "2026-12-30") is None
    # description : les paragraphes répétés sont retirés
    vs = [{"desc": f"Le but {i}\nTous les résumés et temps forts du match sur l'application"} for i in range(4)]
    description_propre(vs)
    assert [v["propre"] for v in vs] == [f"Le but {i}" for i in range(4)]
    L1 = "UCQsH5XtIc9hONE1BQjucM0g"                                                               # titre réel, envoyé par le propriétaire
    r = [M("13", "fl1", "2026-12-13", "Rennes", "AS Monaco", 4, 2)]
    v = {"t": "Nagida DISTRIBUE, JOLI COUP de Rennes qui SURCLASSE l'ASM | 14ème journée - Ligue 1 McDonald's 26/27", "p": "2026-12-14", "d": 260,
         "propre": "Revivez les meilleurs moments de STADE RENNAIS - AS MONACO (4-2)"}
    assert associer(v, LECTURE[L1], r)["id"] == "13" and associer({**v, "propre": v["propre"].replace("4-2", "0-1")}, LECTURE[L1], r) is None
    assert associer({**v, "t": "Résumé 14ème journée | Ligue 1 McDonald's 26/27", "propre": ""}, LECTURE[L1], r) is None
    assert scores_du_titre("Betclic 26-27 : 2-1, J15") == [(2, 1)] and scores_du_titre("Serie A 2026 - 2027") == []
    # noms : « Manchester » ou « Paris » seuls ne désignent personne
    assert cite("manchester city everton", noms({"name": "Manchester United"})) == 0 and cite("paris saint germain", noms({"name": "Paris FC"})) == 0
    # pays, durée, présentation
    assert duree_s("PT8M5S") == 485 and duree_s("PT1H") == 3600 and duree_s("x") is None
    assert lisible_fr(None) and lisible_fr({"blocked": ["US"]}) and not lisible_fr({"blocked": ["FR"]}) and lisible_fr({"allowed": ["FR", "MC"]}) and not lisible_fr({"allowed": []})
    f = lambda c, n="", **k: {"c": c, "n": n, "t": "", "i": 1, "v": "2026-12-30", **k}
    assert presenter("v", f(BE), ms[3], False) == ["v", "beIN SPORTS", "fr", 0]
    assert presenter("v", f(TF), ms[0], False) == ["v", "Téléfoot", "fr", 1] and presenter("v", f(TF, fr=0), ms[0], True) is None
    assert presenter("v", f(CA), ms[2], False) is None and presenter("v", f(CA, fr=1), ms[2], True)[1] == "CANAL+ Sport Afrique"
    assert presenter("v", f("", "CHEFON FF"), ms[2], False) is None and presenter("v", f("", "Everton Football Club"), ms[2], False) == ["v", "Everton Football Club", "en", 1]
    assert presenter("v", f("", "Everton Fan TV"), ms[2], False) is None
    # autre chaîne : en repli seulement (après les officielles), et seulement si la lecture en France est prouvée
    assert presenter("v", f("x", "kora plus", fr=1), ms[2], True) == ["v", "kora plus", "en", 1] and presenter("v", f("x", "kora plus"), ms[2], True) is None
    assert officielle(f(TF), ms[0]) and officielle(f("", "Everton Football Club"), ms[2]) and not officielle(f("x", "kora plus"), ms[2])
    assert min([["a", "", "es", 1], ["b", "", "en", 0], ["c", "", "en", 1], ["d", "", "fr", 0]], key=rang)[0] == "d"
    # FotMob : un surnom d'un côté, le score, la date et l'autre équipe suffisent ; jamais deux candidats
    cat = [{"id": "1", "h": "OB", "a": "Viborg", "hs": 1, "as": 2, "date": "2026-11-07"}, {"id": "2", "h": "AGF", "a": "Randers FC", "hs": 1, "as": 2, "date": "2026-11-07"}]
    mo = {**M("14", "den", "2026-11-07", "Odense", "Viborg", 1, 2), "m": {"date": "2026-11-07", "home_team": {"name": "Odense", "score": 1}, "away_team": {"name": "Viborg", "score": 2}}}
    assert trouver_fotmob(mo, cat)["id"] == "1" and trouver_fotmob(mo, cat[1:]) is None and trouver_fotmob(mo, cat[:1] * 2) is None
    NL = CLUBS_NL[0]
    n1 = [M("15", "ned", "2026-12-20", "Go Ahead Eagles", "Ajax", 1, 2)]
    assert associer({"t": "Samenvatting Go Ahead Eagles - Ajax", "p": "2026-12-20", "propre": ""}, LECTURE[NL], n1)["id"] == "15"
    assert associer({"t": "Samenvatting Jong Ajax - Go Ahead Eagles", "p": "2026-12-20", "propre": ""}, LECTURE[NL], n1) is None
    # chaînes de club : lues seulement si le club a un match européen récent sans résumé
    club, r = next((c, r) for c, r in LECTURE.items() if "club" in r)
    me = [{**M("20", "uel", "2026-12-17", r["club"], "Ajax", 1, 0), "m": {"home_team": {"name": r["club"]}, "away_team": {"name": "Ajax"}}}]
    jour = dt.date(2026, 12, 20)
    assert club in chaines_a_lire(me, set(), jour, False) and club not in chaines_a_lire(me, {("uel", "20")}, jour, False)
    assert club not in chaines_a_lire(me, set(), dt.date(2027, 1, 20), False) and club in chaines_a_lire(me, set(), dt.date(2027, 1, 20), True)
    assert set(x for x, y in LECTURE.items() if "club" not in y) <= set(chaines_a_lire([], set(), jour, False))
    assert fenetre({"2026-12-17": me}, "2026-12-20", {"uel"}) == me and fenetre({"2026-12-17": me}, "2026-12-30", None) == []
    for t in ("ARSENAL’S BEST CHAMPIONS LEAGUE GOALS UNDER MIKEL ARTETA", "VIKTORS MOROZS | FC RFS 2:0 GLENTORAN FC | PRESES KONFERENCE", "Tromsø IL - CFR Cluj 2-1 | Rus: „Sunt mulți factori”"):
        assert not titre_de_club(t), t
    for t in ("Highlights: FC Nordsjælland 1 - 0 St. Gallen", "Petrocub - FK Borac 3-3", "ZOSTRIH | ŠK Slovan Bratislava – VfB Stuttgart", "ДИНАМО - ПАОК | Огляд матчу", "Konferencijska liga: Rijeka - Ilves 1:0"):
        assert titre_de_club(t), t
    # reprises
    t0 = dt.datetime(2026, 12, 30, 18, 0, tzinfo=dt.timezone.utc)
    assert a_relire({}, "2026-09-01", t0) and not a_relire({"vu": "2026-12-01T10:00", "r": RAPPROCHEMENT}, "2026-09-01", t0) and a_relire({"vu": "2026-12-30T17:00"}, "2026-12-29", t0)
    assert not a_relire({"vu": "2026-12-30T10:00", "r": RAPPROCHEMENT}, "2026-12-24", t0) and a_relire({"vu": "2026-12-29T10:00"}, "2026-12-24", t0) and not a_relire({"fmv": "x"}, "2026-12-30", t0)
    assert len(PAR_HANDLE) == len(CHAINES) and set(LECTURE) <= set(CHAINES) and all(re.fullmatch(r"UC[\w-]{22}|@CAF_TV", c) for c in CHAINES)
    assert presenter("v", {**f("UCZYeLruZnUvYvO6QRTiy88Q"), "t": "Samenvatting | KAA Gent - Antwerp"}, ms[0], False)[2] == "nl"
    print("[OK] videos_matchs : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Résumés vidéo officiels des matchs")
    ap.add_argument("--donnees")
    ap.add_argument("--coupes", default=interet.ICI)
    ap.add_argument("--depuis", default="", help="premier jour lu (rattrapage) ; par défaut 10 jours")
    ap.add_argument("--budget-min", type=float, default=12)
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
    elif a.donnees:
        b = passer(a.donnees, a.coupes, a.depuis, a.budget_min, os.environ.get("YOUTUBE_API_KEY", "").strip())
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f_:
                f_.write(f"restants={b['restants']}\nlus={b['lus']}\n")
    else:
        ap.print_help()
        sys.exit(1)
