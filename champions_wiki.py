#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Champion de chaque saison d'un championnat, lu dans le palmarès publié par Wikipédia (CC BY-SA 4.0) : source INDÉPENDANTE du classement.
Pourquoi : le « 1er du tableau » est le leader de la saison régulière, pas le champion, dès qu'un championnat se joue avec des play-offs (Belgique,
Danemark, Autriche, Mexique, MLS…), un barrage, un match d'appui ou une finale (Uruguay, Costa Rica…). Le palmarès désigne le champion.

Même méthode que `finales_wiki.py` : wikitexte brut (`niveaux_coupes.lire_wikitexte`, User-Agent du projet, pauses, Retry-After), tableau reconnu
par ses EN-TÊTES (colonne « saison / année » + colonne « champion / vainqueur »), club = article cité -> élément Wikidata (redirections suivies,
`encyclo_ligues.qids_articles`), jamais le nom. Rien d'inventé : une saison dont la ligne est illisible est ABSENTE ; « non attribué », « annulé »,
« suspendu » sont gardés tels quels ; un titre partagé = plusieurs clubs ; Apertura / Clausura = tournois distincts.

Sortie (donnees-football) `championnats/historique/champions/<ligue>.json` :
  {ligue, source: "Wikipédia", page, url, licence, periode: {du, au}, depuis, maj, controle?, saisons: {"2023-24": [{club, titre?, qid?, tournoi?}] | {statut}}}
`depuis` = première saison du MÊME championnat que celui de l'historique (ex. Serie A : « depuis 1929-30 », pas les titres de la Première catégorie).
Relu tous les 7 jours ; lecture réduite de plus de 20 % ou illisible = fichier précédent gardé ; jamais bloquant.

    python champions_wiki.py --test
    python champions_wiki.py --donnees DIR [--ligues bel,den]
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import finales_wiki as FW
import niveaux_coupes

LICENCE = "CC BY-SA 4.0"
RELIRE_JOURS = 7
_RX_SAISON = re.compile(r"saison|ann[ée]e|season|a[ñn]o|temporada|stagione|saison|sezon|jaar|[ée]dition|year", re.I)
_RX_CHAMP = re.compile(r"champion(?!.*vice)|vainqueur|winner|campe[óo]n|campione|meister|kampioen|campe[ãa]o|sampiyon|şampiyon|champions?\b|titulaire|titre", re.I)
_RX_VICE = re.compile(r"vice|second|runner|subcamp|2e\b|finaliste|deuxi", re.I)
_RX_NA = re.compile(r"non attribu|non jou|annul|suspend|interromp|pas de championnat|aucun|not (awarded|held|played)|abandon|vacant|inconnu|no (championship|competition)|cancel|not completed|non termin", re.I)
_RX_RETIRE = re.compile(r"titre (annul|retir|r[ée]voqu)|d[ée]chu|retir[ée]|r[ée]voqu|d[ée]class", re.I)
_RX_AN = re.compile(r"(\d{4})\s*[-–]\s*(\d{4})")
_RX_TOURNOI = re.compile(r"apertura|clausura|ouverture|cl[ôo]ture|invierno|verano|finalizaci", re.I)


_RX_AUTRE = re.compile(r"ligue des champions|ligue europa|supercoupe|coupe des (clubs|vainqueurs)|coupe uefa|libertadores|intertoto", re.I)


def saison_de(cellule: str, mode: str = "auto") -> Optional[str]:
    """« 1912-1913 » / « 2023–24 » -> « 1912-13 » / « 2023-24 » ; année seule : « 1998 » (championnats en année civile) ; sinon None.
    `mode` « fin » : une année seule vaut la saison (année-1)-année (page qui date la saison par sa fin) ; « annee » : garde l'année."""
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", cellule)
    t = re.sub(r"<[^>]+>|'''?|\{\{[^}]*\}\}", "", t).replace("\xa0", " ").strip()
    m = re.match(r"^(\d{4})\s*[-–/—]\s*(\d{2,4})\b", t)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if b < 100 and (a + 1) % 100 != b:
            return None
        if b >= 100 and b != a + 1:
            return None
        return f"{a}-{(a + 1) % 100:02d}"
    m = re.match(r"^(\d{4})\b", t)
    if m:
        a = int(m.group(1))
        return f"{a - 1}-{a % 100:02d}" if mode == "fin" else str(a)
    return None


def saison_cellule(cellule: str, mode: str = "auto") -> Optional[str]:
    """Saison d'une cellule : plage écrite (« 1974-75 ») sinon titre de l'article lié (« … 1973-1974 » pour « 1974 ») sinon année seule."""
    s = saison_de(cellule, mode)
    if s and "-" in s:
        return s
    for m in FW.LIEN.finditer(cellule):
        t = _RX_AN.search(m.group(1) or "")
        if t and int(t.group(2)) == int(t.group(1)) + 1:
            return f"{t.group(1)}-{t.group(2)[2:]}"
    return s


def clubs_de(cellule: str) -> List[Dict[str, str]]:
    """Clubs cités dans la cellule (articles, gras d'abord), dans l'ordre ; jamais de drapeau ni de fichier."""
    liens = []
    for m in FW.LIEN.finditer(cellule):
        t = m.group(1).strip()
        if t.lower().startswith(("fichier:", "file:", "image:", "catégorie:", "category:")) or re.fullmatch(r"\d{4}([-–]\d{2,4})?", (m.group(2) or t).strip()):
            continue
        liens.append({"club": re.sub(r"\s+", " ", re.sub(r"\s*\(\d+\)\s*$", "", re.sub(r"'{2,}", "", m.group(2) or t))).strip(), "titre": t, "_gras": cellule[max(0, m.start() - 3): m.start()] == "'''"})
    if any(x["_gras"] for x in liens):
        liens = [x for x in liens if x["_gras"]]
    out, vus = [], set()
    for x in liens:
        if x["titre"] not in vus:
            vus.add(x["titre"]); out.append({"club": x["club"], "titre": x["titre"]})
    # « CURCC/Peñarol » : deux liens séparés par une simple barre = deux noms du MÊME club -> le dernier (nom actuel), l'autre en `ancien`
    if len(out) == 2 and re.search(r"\]\]\s*/\s*\[\[", cellule) and not re.search(r"<br|\bet\b|,|;", FW.LIEN.sub("", cellule)):
        return [{**out[1], "ancien": out[0]["club"]}]
    return out


def _lignes(tab: str) -> List[Tuple[List[str], List[str]]]:
    """[(cellules d'en-tête, cellules de données)] par ligne du tableau."""
    out = []
    for chunk in re.split(r"\n\|-[^\n]*", tab):
        ent = []
        for l in chunk.split("\n"):
            if l.startswith("!"):
                ent.extend(FW._cellule(x).strip() for x in FW._decouper(l[1:], "!!"))
        out.append((ent, FW.cellules(chunk)))
    return out


_RX_LABEL = re.compile(r"(?:tournoi (?:d['’]|de )?)?(apertura|clausura|ouverture|cl[ôo]ture|invierno|verano|finalizaci[óo]n)(?:\s+(\d{4}))?(?![\w'’])", re.I)


def tournoi_de(cellule: str) -> Optional[Tuple[str, Optional[int]]]:
    """(« Apertura » / « Ouverture »…, année écrite ou None) si la cellule COMMENCE par un nom de tournoi ; sinon None."""
    m = _RX_LABEL.match(_txt(re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<br[^>]*>|''", " ", cellule)).strip())
    if not m:
        return None
    nom = m.group(1).capitalize()
    return ({"Cloture": "Clôture"}.get(nom, nom), int(m.group(2)) if m.group(2) else None)


def saison_tournoi(nom: str, an: int, mode: str) -> str:
    """Championnat en année civile : l'année ; sinon le tournoi d'automne (Apertura, Invierno, Ouverture) ouvre la saison, celui de printemps la clôt."""
    if mode == "annee":
        return str(an)
    debut = an if nom in ("Apertura", "Ouverture", "Invierno") else an - 1
    return f"{debut}-{(debut + 1) % 100:02d}"


def _txt(c: str) -> str:
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", c)
    return re.sub(r"<[^>]+>|\{\{[^}]*\}\}|'''?", " ", t).replace("\xa0", " ").strip()


def _paires(lignes: List[Tuple[List[str], List[str]]], mode: str) -> Dict[str, List[Dict[str, Any]]]:
    """Chaque cellule « saison » suivie de la cellule de son champion, plusieurs fois par ligne."""
    res: Dict[str, List[Dict[str, Any]]] = {}
    for _, d in lignes:
        for i in range(len(d) - 1):
            s = saison_cellule(d[i], mode) if saison_de(d[i], mode) else None
            if not s or s in res or saison_de(d[i + 1], mode):
                continue
            if _RX_NA.search(_txt(d[i + 1])) and "'''" not in d[i + 1]:
                res[s] = [{"statut": "non_attribue", "texte": _txt(d[i + 1])[:80]}]
            elif clubs_de(d[i + 1]):
                res[s] = clubs_de(d[i + 1])
    return res


def analyser_tableau(tab: str, mode: str = "auto", tournois: bool = False) -> Dict[str, List[Dict[str, Any]]]:
    """Un tableau « palmarès par saison » -> {saison: [clubs] | [{statut}]}. Vide si les en-têtes ne sont pas reconnus."""
    lignes = []
    for e, d in _lignes(tab):
        if len(e) == 1 and d and saison_de(e[0], mode):      # la saison écrite en cellule d'en-tête de ligne (« ! 1932-1933 »)
            e, d = [], e + d
        lignes.append((e, d))
    ent: List[str] = []
    for e, d in lignes:
        if e and not d:
            if len(e) == 1 and len(ent) >= 2:                # intertitre sur toute la largeur (« Division d'Honneur ») : pas une colonne
                continue
            ent = ent + e if ent and len(e) < 3 else e
        elif e and d and not ent:
            ent = e
    saut = -1
    if not ent:                                  # en-tête écrit en cellules simples (gras) : première ligne reconnue
        for k, (e, d) in enumerate(lignes):
            tx = [_txt(c) for c in d]
            if len(d) >= 2 and any(_RX_SAISON.search(c) for c in tx) and any(_RX_CHAMP.search(c) and not _RX_VICE.search(c) for c in tx):
                ent, saut = d, k
                break
    if not ent:
        return {}
    ts = [_txt(e) for e in ent]
    if any(_RX_AUTRE.search(e) for e in ts):     # tableau des coupes continentales : jamais un palmarès du championnat
        return {}
    i_s = next((i for i, e in enumerate(ts) if re.search(r"saison|ann[ée]e|season|year", e, re.I)), None)
    if i_s is None:
        i_s = next((i for i, e in enumerate(ts) if _RX_SAISON.search(e)), 0)
    cols = [i for i, e in enumerate(ts) if i != i_s and _RX_CHAMP.search(e) and not _RX_VICE.search(e)]
    cols = [i for i in cols if re.search(r"champion|campe|kampio|meister|ampiyon|campione", ts[i], re.I)] or cols
    if not cols:
        return {}
    res: Dict[str, List[Dict[str, Any]]] = {}
    an_prec: Optional[int] = None                # année d'une cellule « rowspan » : les tournois suivants la reprennent
    if sum(1 for e in ts if re.search(r"saison|season|ann[ée]e", e, re.I)) > 1:
        return _paires(lignes, mode)          # plusieurs groupes de colonnes « Saison | Vainqueur » côte à côte (Tunisie)
    for k, (e, d) in enumerate(lignes):
        if k == saut:
            continue
        # tournois (Apertura / Clausura, Ouverture / Clôture) : chaque tournoi a SON champion ; les deux s'ajoutent à la saison
        t = next(((i, tournoi_de(d[i])) for i in (0, 1) if i < len(d) and tournoi_de(d[i])), None) if not e else None
        if t and len(d) > t[0] + 1:
            i, (nom, an) = t
            if i == 1:
                an_prec = int(m.group()) if (m := re.search(r"(?<!\d)(19|20)\d\d(?!\d)", _txt(d[0]))) else None
            an = an or an_prec
            if an:
                sa = saison_tournoi(nom, an, mode)
                c = d[i + 1]
                if _RX_NA.search(_txt(c)) and "'''" not in c:
                    res.setdefault(sa, []).append({"statut": "non_attribue", "texte": _txt(c)[:80], "tournoi": nom})
                else:
                    res.setdefault(sa, []).extend({**x, "tournoi": nom} for x in clubs_de(c))
                if not res.get(sa):
                    res.pop(sa, None)
                continue
        if not e and d and (m := re.match(r"(19|20)\d\d$", _txt(d[0]))):
            an_prec = int(m.group())
        if e or len(d) <= max(cols) or len(d) <= i_s:
            if d and not e and len(d) > 1:
                s = saison_de(d[0], mode) or saison_de(next((x for x in d[:2] if saison_de(x, mode)), ""), mode)
                if s and s not in res and _RX_NA.search(_txt(" ".join(d[1:]))):
                    res[s] = [{"statut": "non_attribue", "texte": _txt(" ".join(d[1:]))[:80]}]
            continue
        s = saison_cellule(d[i_s], mode)
        if not s:
            continue
        lot: List[Dict[str, Any]] = []
        for c in cols:
            if _RX_NA.search(_txt(d[c])) and "'''" not in d[c]:             # « Championnat suspendu en raison de la [[Première Guerre mondiale]] » : pas un club
                lot.append({"statut": "non_attribue", "texte": _txt(d[c])[:80]})
                continue
            cl = clubs_de(d[c])
            if cl and _RX_RETIRE.search(_txt(d[c])):                      # « Titre annulé à la Juventus (Calciopoli) » : le club perd le titre, le reste est une note
                cl = [{**cl[0], "retire": True}]
            tn = ts[c] if len(cols) > 1 else None
            if cl:
                for x in cl:
                    if tn and _RX_TOURNOI.search(tn):
                        x["tournoi"] = re.sub(r"\s+", " ", tn)
                    lot.append(x)
            elif _RX_NA.search(_txt(d[c])):
                lot.append({"statut": "non_attribue", "texte": _txt(d[c])[:80]})
        if lot:
            deja = res.get(s) or []
            if any(x.get("club") for x in deja):          # deux lignes pour la même saison (deux fédérations : Argentine 1932) : les deux champions
                lot = deja + [x for x in lot if x.get("club") and x["club"] not in {y.get("club") for y in deja}]
            res[s] = lot
    return res


def analyser_page(texte: str, cfg: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Tous les tableaux de palmarès de la page (ou de ses sections `sections`), fusionnés ; une saison déjà lue n'est jamais remplacée."""
    zones = [texte]
    if cfg.get("sections"):
        zones = [FW.section(texte, s, sous_sections=True) or "" for s in cfg["sections"]]
    res: Dict[str, List[Dict[str, Any]]] = {}
    for z in zones:
        for tab in FW._tableaux(z):
            for s, v in analyser_tableau(tab, "annee" if cfg.get("annee_civile") else cfg.get("saison", "auto")).items():
                res.setdefault(s, v)
    return res


def _saison_lien(m_titre: str, m_txt: str, mode: str) -> Optional[str]:
    """Saison d'un lien « année » du tableau par club : le TITRE de l'article porte la saison (« … football 1985-1986 » -> 1985-86), sinon le texte."""
    t = _RX_AN.search(m_titre or "")
    if t and int(t.group(2)) == int(t.group(1)) + 1:
        return f"{t.group(1)}-{t.group(2)[2:]}"
    return saison_de(m_txt, mode)


def analyser_clubs(tab: str, mode: str = "fin") -> List[Dict[str, Any]]:
    """Tableau « Palmarès des clubs champions » (rang, club, nombre de titres, années) -> [{club, titre, officiel, saisons[]}] ; `officiel` = nombre
    de titres écrit dans la page (CONTROLE : doit égaler le nombre d'années listées, sinon la ligne est marquée `incoherent`).
    `mode` : « fin » = une année seule est l'année de FIN de saison ; « annee » = championnat en année civile."""
    out: List[Dict[str, Any]] = []
    nombre = re.compile(r"(?:'''\s*)?\d{1,3}(?:\s*'''|\s*<[^>]*>)?\s*")
    for chunk in re.split(r"\n\|-[^\n]*", tab):
        chunk = re.sub(r"(\n\|[^\n\[]*=[^\n\[]*\|)[ \t]*\n(?!\|)", r"\1", chunk)   # « | bgcolor=... | » seul sur sa ligne : le contenu suit
        cells = FW.cellules(chunk)
        if len(cells) < 3:
            continue
        i_c = next((i for i, c in enumerate(cells) if clubs_de(c) and not re.search(r"football \d{4}", c)), None)
        if i_c is None:
            continue
        club = clubs_de(cells[i_c])[0]
        n = next((int(re.sub(r"\D", "", c)) for c in cells[i_c + 1:] if nombre.fullmatch(c.strip())), None)
        saisons: List[str] = []
        for c in cells[i_c + 1:]:
            if nombre.fullmatch(c.strip()):
                continue
            for m in FW.LIEN.finditer(c):                                  # années en lien : le titre de l'article donne la saison
                s = _saison_lien(m.group(1), m.group(2) or "", mode)
                if s and s not in saisons:
                    saisons.append(s)
            reste = FW.LIEN.sub(" ", c)                                    # années SANS lien : « 1918, 1919 »
            for y in re.findall(r"(?<![\d-])(\d{4})(?![\d-])", re.sub(r"<[^>]+>|\{\{[^}]*\}\}", " ", reste)):
                s = saison_de(y, mode)
                if s and s not in saisons:
                    saisons.append(s)
        if n is None or not saisons:
            continue
        out.append({**club, "officiel": n, "saisons": saisons, **({"incoherent": True} if n != len(saisons) else {})})
    return out


def analyser_page_clubs(texte: str, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    res: List[Dict[str, Any]] = []
    for tab in FW._tableaux(texte):
        ent = " ".join(l for l in tab.split("\n") if l.startswith(("!", "|+")))
        if (re.search(r"titre", ent, re.I) and re.search(r"club|équipe|team", ent, re.I) and re.search(r"ann[ée]e|saison|year", ent, re.I)
                and not re.search(r"joueur|buteur|entra[îi]neur|player|coach", ent, re.I)):
            for c in analyser_clubs(tab, "annee" if cfg.get("annee_civile") else "fin"):
                if not any(x["titre"] == c["titre"] for x in res):          # le premier tableau (palmarès des champions) fait foi
                    res.append(c)
    return res


def analyser_liste(texte: str) -> Dict[str, List[Dict[str, Any]]]:
    """Palmarès écrit en LISTE (« * [[Championnat … 1929-1930|1929/1930]] : [[Casale]] ») : lignes à puces dont le premier lien porte la saison."""
    res: Dict[str, List[Dict[str, Any]]] = {}
    for l in texte.split("\n"):
        m = re.match(r"^\*\s*\[\[([^\]|]*)\|?([^\]]*)\]\]\s*:\s*(.+)$", l)
        if not m:
            continue
        t = _RX_AN.search(m.group(1) or "")
        s = f"{t.group(1)}-{t.group(2)[2:]}" if t and int(t.group(2)) == int(t.group(1)) + 1 else None
        if not s:
            continue
        cl = clubs_de(m.group(3))
        if cl:
            res.setdefault(s, cl)
        elif _RX_NA.search(_txt(m.group(3))):
            res.setdefault(s, [{"statut": "non_attribue", "texte": _txt(m.group(3))[:80]}])
    return res


def par_saison(texte: str, cfg: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Palmarès par saison : tableaux d'abord, complétés par la liste à puces pour les saisons qu'ils n'ont pas."""
    sais = analyser_page(texte, cfg)
    for k, v in analyser_liste(texte).items():
        sais.setdefault(k, v)
    return sais


def lire_page(texte: str, cfg: Dict[str, Any]) -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """(saisons, clubs) : palmarès PAR SAISON d'abord (tableau, sinon liste) ; les saisons qu'il n'a pas, complétées par le tableau PAR CLUB
    (années en lien ou en clair). `clubs` = lignes du tableau par club avec leur total officiel (contrôle)."""
    par_club = analyser_page_clubs(texte, cfg)
    sais = par_saison(texte, cfg)
    src: Dict[str, str] = {k: "saisons" for k in sais}
    for c in par_club:
        for ss in c["saisons"]:
            if ss not in sais:
                sais[ss] = [{"club": c["club"], "titre": c["titre"]}]
                src[ss] = "clubs"
            elif src.get(ss) == "clubs" and not any(x.get("titre") == c["titre"] for x in sais[ss]):
                sais[ss].append({"club": c["club"], "titre": c["titre"]})      # deux clubs pour la même année : titre partagé
    return sais, par_club


# ------------------------------------------------------------------------------
# Pages lues, par championnat (titres FR exacts, vérifiés le 22/12/2026). Plusieurs pages : la première qui donne une saison la fixe.
# Les saisons lues sont limitées à celles de l'historique de la ligue (`championnats/historique/<ligue>.json`) : le MÊME championnat (Serie A depuis
# 1929-30, Superliga danoise depuis 1995-96…), jamais les titres d'une compétition antérieure différente. `groupes` : 2e division à groupes.
# ------------------------------------------------------------------------------
PAGES: Dict[str, List[str]] = {
    "alg": ["Championnat d'Algérie de football"], "arg": ["Championnat d'Argentine de football"], "aut": ["Championnat d'Autriche de football"],
    "bel": ["Championnat de Belgique de football"], "bl": ["Championnat d'Allemagne de football"],
    "bl2": ["Championnat d'Allemagne de football de deuxième division"], "bra": ["Championnat du Brésil de football"],
    "col": ["Championnat de Colombie de football"], "crc": ["Championnat du Costa Rica de football"], "cyp": ["Championnat de Chypre de football"],
    "cze": ["Championnat de Tchéquie de football"], "den": ["Championnat du Danemark de football"], "ecu": ["Championnat d'Équateur de football"],
    "egy": ["Championnat d'Égypte de football"], "eng2": ["Championnat d'Angleterre de football de deuxième division"],
    "fl1": ["Palmarès du championnat de France de football", "Championnat de France de football"],
    "fl2": ["Championnat de France de football de deuxième division"], "fl3": ["Championnat de France de football de troisième division"],
    "gre": ["Championnat de Grèce de football"], "gua": ["Championnat du Guatemala de football"], "hon": ["Championnat du Honduras de football"],
    "jpn": ["Championnat du Japon de football"], "kor": ["Championnat de Corée du Sud de football"], "ksa": ["Championnat d'Arabie saoudite de football"],
    "liga": ["Championnat d'Espagne de football"], "ll2": ["Championnat d'Espagne de football de deuxième division"],
    "mar": ["Championnat du Maroc de football"], "mex": ["Championnat du Mexique de football"], "mls": ["Major League Soccer"],
    "ned": ["Championnat des Pays-Bas de football"], "nor": ["Championnat de Norvège de football"], "nzl": ["Championnat de Nouvelle-Zélande de football"],
    "pl": ["Championnat d'Angleterre de football"], "pol": ["Championnat de Pologne de football"], "por": ["Championnat du Portugal de football"],
    "qat": ["Championnat du Qatar de football"], "rsa": ["Championnat d'Afrique du Sud de football"], "sa": ["Championnat d'Italie de football"],
    "sb": ["Championnat d'Italie de football de deuxième division"], "sui": ["Championnat de Suisse de football"],
    "tun": ["Championnat de Tunisie de football"], "tur": ["Championnat de Turquie de football"],
    "uae": ["Championnat des Émirats arabes unis de football"], "uru": ["Championnat d'Uruguay de football"],
}
# Sans page : OFC Pro League (palmarès non lu, jamais deviné).
CHAMPIONNATS_SANS_PAGE = ["ofcpl"]


def construire(ligue: str, textes: Dict[str, str], saisons_ligue: List[str], qids: Dict[str, str], maj: str) -> Dict[str, Any]:
    """Fichier de champions d'un championnat. `textes` = {titre de page: wikitexte} ; `saisons_ligue` = clés de l'historique (périmètre du même championnat)."""
    annee = bool(saisons_ligue) and all(re.fullmatch(r"\d{4}", k) for k in saisons_ligue)
    cfg = {"annee_civile": annee}
    sais: Dict[str, List[Dict[str, Any]]] = {}
    page: Dict[str, List[Dict[str, Any]]] = {}          # palmarès PAR SAISON seul, toute la page (contrôle : jamais complété par le tableau par club)
    officiels: List[Dict[str, Any]] = []
    pages: List[str] = []
    for titre, texte in textes.items():
        s, clubs = lire_page(texte, cfg)
        for k, v in par_saison(texte, cfg).items():
            page.setdefault(k, v)
        n0 = len(sais)
        for k, v in s.items():
            sais.setdefault(k, v)
        officiels.extend(c for c in clubs if not any(x["titre"] == c["titre"] for x in officiels))
        if len(sais) > n0:
            pages.append(titre)
    ok = set(saisons_ligue)
    sais = {k: v for k, v in sais.items() if k in ok}
    for v in sais.values():
        for x in v:
            if x.get("titre") and qids.get(x["titre"]):
                x["qid"] = qids[x["titre"]]
    p = pages[0] if pages else (list(textes) or [""])[0]
    res: Dict[str, Any] = {"ligue": ligue, "source": "Wikipédia", "page": p, "pages": pages,
                           "url": "https://fr.wikipedia.org/wiki/" + p.replace(" ", "_"), "licence": LICENCE, "maj": maj,
                           "periode": {"du": min(sais) if sais else None, "au": max(sais) if sais else None},
                           "saisons": dict(sorted(sais.items(), reverse=True))}
    # contrôle : total lu dans le palmarès PAR SAISON de toute la page, comparé au total écrit dans le tableau par club de la même page
    ident = lambda x: qids.get(x.get("titre")) or x.get("titre")
    def compter(saisons: Any) -> Dict[str, int]:
        n: Dict[str, int] = {}
        for v in saisons:
            for x in v:
                if ident(x) and not x.get("retire"):
                    n[ident(x)] = n.get(ident(x), 0) + 1
        return n
    lus, periode = compter(page.values()), compter(v for k, v in page.items() if k in ok)
    off = [{"club": c["club"], "titre": c["titre"], "officiel": c["officiel"], **({"calcule": lus.get(ident(c), 0), "calcule_periode": periode.get(ident(c), 0)} if page else {}),
            **({"qid": qids[c["titre"]]} if qids.get(c["titre"]) else {})} for c in officiels if c.get("officiel")]
    if off:
        res["officiels"] = off
    return res


def _lire(chemin: str) -> Optional[Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def mettre_a_jour(donnees: str, ligues: Optional[List[str]] = None, maintenant: Optional[datetime] = None, budget_s: float = 600.0,
                  lire: Any = None, qids_de: Any = None) -> Dict[str, int]:
    """Relit les pages dont le fichier a plus de RELIRE_JOURS jours (ou manque). Jamais bloquant : un échec garde le fichier précédent ; lecture
    réduite de plus de 20 % = fichier précédent gardé ; budget borné (`budget_s`), reprise au passage suivant."""
    import time
    import encyclo_ligues
    lire = lire or niveaux_coupes.lire_wikitexte
    qids_de = qids_de or encyclo_ligues.qids_articles
    maintenant = maintenant or datetime.now(timezone.utc)
    t0 = time.time()
    n: Dict[str, int] = {}
    chemin_cache = os.path.join(donnees, "championnats", "clubs", "wiki_qid.json")
    cache = _lire(chemin_cache) or {}
    nouveaux: Dict[str, Any] = {}

    def garder_cache() -> None:       # relire juste avant d'écrire : fiches_ligues écrit aussi ce fichier
        actuel = _lire(chemin_cache) or {}
        actuel.update(nouveaux)
        os.makedirs(os.path.dirname(chemin_cache), exist_ok=True)
        with open(chemin_cache, "w", encoding="utf-8") as f:
            json.dump(actuel, f, ensure_ascii=False, separators=(",", ":"))

    def qids_cache(lang: str, titres: List[str]) -> Optional[Dict[str, str]]:
        """Éléments Wikidata des articles : cache de fiches_ligues (`wiki_qid.json`, clé « fr|titre ») d'abord, le reste par lots de 50 (redirections suivies)."""
        out = {t: cache[f"{lang}|{t}"]["qid"] for t in titres if (cache.get(f"{lang}|{t}") or {}).get("qid")}
        manque = [t for t in titres if f"{lang}|{t}" not in cache]
        for k in range(0, len(manque), 50):
            lot = manque[k:k + 50]
            r = qids_de(lang, lot)
            if r is None:
                return None          # les lots déjà lus restent en cache : reprise au passage suivant
            for t in lot:
                e = {"qid": r.get(t), "maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")}
                cache[f"{lang}|{t}"] = nouveaux[f"{lang}|{t}"] = e
                if r.get(t):
                    out[t] = r[t]
            garder_cache()
        return out

    for lg in ligues or list(PAGES):
        if lg not in PAGES or time.time() - t0 > budget_s:
            continue
        chemin = os.path.join(donnees, "championnats", "historique", "champions", f"{lg}.json")
        prec = _lire(chemin) or {}
        try:
            age = (maintenant - datetime.fromisoformat(str(prec.get("maj", "")).replace("Z", "+00:00"))).days if prec.get("maj") else 999
        except ValueError:
            age = 999
        if age < RELIRE_JOURS and prec.get("saisons"):
            continue
        hist = _lire(os.path.join(donnees, "championnats", "historique", f"{lg}.json")) or {}
        cles = list((hist.get("saisons") or {}).keys())
        if not cles:
            continue
        textes: Dict[str, str] = {}
        for t in PAGES[lg]:
            x = lire(t)
            if x:
                textes[t] = x
        if not textes:
            print(f"[WARN] champions {lg} : aucune page lisible ({', '.join(PAGES[lg])}), {'fichier précédent gardé' if prec else 'PAS de palmarès : saisons non départagées'}")
            continue
        brut = construire(lg, textes, cles, {}, "")
        titres = sorted({c["titre"] for t in textes.values() for v in par_saison(t, {"annee_civile": all(len(k) == 4 for k in cles)}).values() for c in v if c.get("titre")}
                        | {c["titre"] for v in brut["saisons"].values() for c in v if c.get("titre")}   # contrôle : TOUTE la page, pas le seul périmètre
                        | {o["titre"] for o in brut.get("officiels", [])})
        qids = qids_cache("fr", titres) if titres else {}
        if qids is None:
            print(f"[WARN] champions {lg} : éléments Wikidata illisibles, fichier précédent gardé")
            continue
        res = construire(lg, textes, cles, qids, maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"))
        if not res["saisons"] or (prec.get("saisons") and len(res["saisons"]) < 0.8 * len(prec["saisons"])):
            print(f"[WARN] champions {lg} : {len(res['saisons'])} saison(s) lues, fichier précédent gardé")
            continue
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
        n[lg] = len(res["saisons"])
        print(f"[CHAMPIONS] {lg} : {len(res['saisons'])}/{len(cles)} saison(s) ({res['page']})")
    return n


def _fixture(nom: str) -> str:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "champions_wiki", nom + ".wiki"), encoding="utf-8") as f:
        return f.read()


def _test() -> None:
    # saisons : plage, année seule, titre du lien
    assert saison_de("[[Championnat 1912-1913|1912-1913]]") == "1912-13" and saison_de("2023–24") == "2023-24"
    assert saison_de("1998") == "1998" and saison_de("1998", "fin") == "1997-98" and saison_de("1912-1915") is None
    assert saison_cellule("[[Championnat des Émirats arabes unis de football 1973-1974|1974]]") == "1973-74"
    # deux fédérations la même année (Argentine 1932) : les deux champions, jamais seulement le dernier lu
    tab = "{| class=\"wikitable\"\n! Saison !! Champion\n|-\n|1932\n|'\'\'[[River Plate]]'\'\'\n|-\n|1932\n|'\'\'[[Sportivo Barracas]]'\'\'\n|}"
    assert [x["club"] for x in analyser_tableau(tab, "annee")["1932"]] == ["River Plate", "Sportivo Barracas"], analyser_tableau(tab, "annee")
    # Danemark : « suspendu » = saison sans champion, jamais un club (le lien « Première Guerre mondiale » n'est pas un club)
    r, _ = lire_page(_fixture("den"), {})
    assert r["1912-13"][0]["club"] == "KB Copenhague" and r["1914-15"] == [{"statut": "non_attribue", "texte": "Championnat suspendu en raison de la Première Guerre mondiale."}], r
    # Serie A : barrage (Bologne), titre retiré (Juventus 2004-05), périmètre = tableau « depuis 1929-30 »
    r, _ = lire_page(_fixture("sa"), {})
    assert r["1963-64"][0]["club"] == "Bologne FC" and len(r["1963-64"]) == 1, r["1963-64"]
    assert r["2004-05"] == [{"club": "Juventus FC", "titre": "Juventus Football Club", "retire": True}], r["2004-05"]
    assert r["2005-06"][0]["club"] == "Inter"
    # Arabie saoudite : « Annulée » conservé tel quel ; Uruguay : « CURCC/Peñarol » = UN club (nom actuel), année civile
    r, _ = lire_page(_fixture("ksa"), {})
    assert r["1975-76"][0]["statut"] == "non_attribue" and r["1976-77"][0]["club"] == "Al-Hilal"
    r, _ = lire_page(_fixture("uru"), {"annee_civile": True})
    assert r["1900"] == [{"club": "Peñarol", "titre": "CA Peñarol", "ancien": "CURCC"}] and r["1902"][0]["club"] == "Nacional", r
    assert r["1904"][0]["statut"] == "non_attribue"
    # tableau PAR CLUB (années en lien dont le TITRE porte la saison, ou années en clair) : total officiel = années listées (contrôle)
    r, pc = lire_page(_fixture("fl1_clubs"), {})
    assert pc[0]["club"] == "Paris Saint-Germain" and pc[0]["officiel"] == 14 == len(pc[0]["saisons"]) and not pc[0].get("incoherent"), pc[0]
    assert r["1985-86"][0]["club"] == "Paris Saint-Germain" and r["2012-13"][0]["club"] == "Paris Saint-Germain"
    r, pc = lire_page(_fixture("ned_clubs"), {})
    assert pc[0]["officiel"] == 36 == len(pc[0]["saisons"]) and "1917-18" in pc[0]["saisons"], pc[0]["saisons"][:3]
    # liste à puces (2e division italienne) : saison = titre du lien
    r, _ = lire_page(_fixture("sb"), {})
    assert r["1929-30"][0]["club"] == "Casale" and [x["club"] for x in r["1934-35"]] == ["Genoa", "Bari"], r["1934-35"]
    # construction : périmètre = saisons de l'historique de la ligue, élément Wikidata par le titre de l'article
    res = construire("sa", {"Championnat d'Italie de football": _fixture("sa")}, ["1959-60", "1963-64", "2004-05"],
                     {"Bologna Football Club 1909": "Q1", "Juventus Football Club": "Q2"}, "2026-12-22T00:00:00Z")
    assert sorted(res["saisons"]) == ["1959-60", "1963-64", "2004-05"] and res["saisons"]["1963-64"][0]["qid"] == "Q1"
    assert res["licence"] == LICENCE and res["periode"] == {"du": "1959-60", "au": "2004-05"}
    # mise à jour sans réseau : cache d'éléments Wikidata lu avant tout appel, lecture réduite de plus de 20 % = fichier précédent gardé
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "championnats", "historique"))
        with open(os.path.join(d, "championnats", "historique", "sa.json"), "w", encoding="utf-8") as f:
            json.dump({"saisons": {"1959-60": {}, "1963-64": {}, "2004-05": {}}}, f)
        appels: List[Any] = []
        n = mettre_a_jour(d, ["sa"], lire=lambda t: _fixture("sa"), qids_de=lambda lg, t: appels.append(t) or {x: "Q9" for x in t})
        assert n == {"sa": 3} and len(appels) == 1
        sortie = _lire(os.path.join(d, "championnats", "historique", "champions", "sa.json"))
        assert sortie["saisons"]["1963-64"][0]["qid"] == "Q9"
        n = mettre_a_jour(d, ["sa"], lire=lambda t: _fixture("sa"), qids_de=lambda lg, t: appels.append(t) or {})
        assert n == {} and len(appels) == 1                    # relu seulement après 7 jours
        vieux = datetime(2027, 1, 1, tzinfo=timezone.utc)
        n = mettre_a_jour(d, ["sa"], maintenant=vieux, lire=lambda t: "{|\n|}", qids_de=lambda lg, t: {})
        assert n == {} and _lire(os.path.join(d, "championnats", "historique", "champions", "sa.json"))["saisons"]
        assert mettre_a_jour(d, ["sa"], maintenant=vieux, lire=lambda t: None, qids_de=lambda lg, t: {}) == {}      # page illisible : rien ne change
    assert set(PAGES) >= {"bel", "mls", "den", "sa", "ksa", "mex", "aut"}
    # extraits réels des pages : tournois (en colonne ou dans la saison), intertitres, colonnes répétées, saison en cellule d'en-tête
    lu = lambda n, civile=False: {k: [(x.get("club"), x.get("tournoi")) for x in v] for k, v in par_saison(_fixture(n), {"annee_civile": civile}).items()}
    col = lu("col", True)
    assert col["2002"] == [("América de Cali", "Ouverture"), ("Independiente Medellín", "Clôture")] and len(col["2023"]) == 2, col
    mex = lu("mex")
    assert mex["2016-17"] == [("Tigres UANL", "Apertura"), ("Chivas de Guadalajara", "Clausura")] and mex["2019-20"] == [(None, "Clausura")], mex
    assert lu("bel")["2016-17"] == [("RSC Anderlecht", None)] and lu("bel")["1895-96"] == [("RFC Liège", None)]
    tun = lu("tun")
    assert tun["1955-56"][0][0] == "Club sportif de Hammam Lif" and tun["2005-06"][0][0] == "Espérance de Tunis", tun
    assert lu("fra") == {"1932-33": [("Olympique lillois", None)], "1933-34": [("FC Sète", None)]}
    assert clubs_de("[[Club Atlético Platense|'''Platense''']]")[0]["club"] == "Platense"      # gras à l'intérieur du lien
    assert analyser_tableau("{|\n! Saison !! Ligue des champions\n|-\n| 1999-2000 || [[X]]\n|}") == {}      # coupes continentales : jamais
    print("[OK] champions_wiki : tests passés")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--donnees")
    ap.add_argument("--ligues", default="")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
    elif a.donnees:
        mettre_a_jour(a.donnees, [x for x in a.ligues.split(",") if x] or None)
    else:
        ap.print_help()
