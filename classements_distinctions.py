#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Classements COMPLETS des distinctions individuelles (demande du propriétaire du 13/12/2026 : « mettre les classements complets pour tous les
trophées et toutes les éditions où ils sont disponibles ; sur Wikipédia, vérifier toujours dans d'autres langues s'il manque des détails sur les
pages françaises »).

Pour chaque distinction de `distinctions.DISTINCTIONS`, `SOURCES[cle]` liste les pages à lire dans PLUSIEURS langues (français d'abord, puis anglais,
italien…) : pages d'édition (« Ballon d'or 1970 », « 1970 Ballon d'Or ») ou pages générales dont un tableau porte une colonne Année / Saison
(Joueur africain de l'année : 1er, 2e, 3e et points chaque année). Un tableau de classement est reconnu par ses EN-TÊTES (rang + joueur, puis
nationalité, club, points s'ils existent) ; une ligne est gardée seulement si son rang est un nombre lisible. Rien n'est deviné : nationalité
lue dans un modèle de drapeau ({{FRA football}}, {{flag|West Germany}}, {{Allemagne de l'Ouest}}…) et convertie par `PAYS` (nom inconnu =
`pays` en texte, sans drapeau), points tels quels.

Contrôle : un classement n'est retenu pour une édition que si son 1er (ou ses 1ers ex aequo) est le lauréat de la page principale (même élément
Wikidata, sinon même nom normalisé) ET, quand la page principale donne un 2e, si ce 2e est aussi le 2e du classement. Entre plusieurs sources
concordantes, la plus complète (le plus de lignes) l'emporte, le français à égalité ; un 2e / 3e absent de la page principale est repris du
classement retenu (`laureats`, `source_rang`).

Une page lue est mise en cache (`championnats/distinctions/cache/pages.json` : classements déjà analysés, essai daté) : une édition passée n'est
plus relue ; l'édition de l'année et une page introuvable sont retentées après 7 / 30 jours. Budget de temps par passage (reprise au suivant).

    python classements_distinctions.py --test
"""

import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import distinctions as D

UA = "coupes-europe/1.0 (dashboard personnel ; https://github.com/Camelbaggy/coupes-europe)"
PAUSE_S = 2.0
REGLE = 1

# ------------------------------------------------------------------------------
# Sources par distinction. page : titre (« {a} » = année de l'édition, « {s} » = saison « 2022-23 », « {sl} » = saison « 2022–23 »),
# annees : (début, fin incluse ou None), section : regex du titre de section à lire (sinon toute la page), exclure : regex des titres de section
# qui ARRÊTENT la lecture (autres trophées de la même page), sous_sections : un tableau par sous-section titrée par la saison / l'année.
# ------------------------------------------------------------------------------
AUTRES_BO = r"f[ée]minin|women|kopa|yachine|yashin|gerd|s[óo]crates|club of the year|club de l'ann[ée]e|trophée des clubs|meilleur club|entra[îi]neur|coach"
SOURCES: Dict[str, List[Dict[str, Any]]] = {
    "ballon-or": [
        {"lang": "fr", "page": "Ballon d'or {a}", "annees": (1956, None), "exclure": AUTRES_BO},
        {"lang": "en", "page": "{a} Ballon d'Or", "annees": (1956, None), "exclure": AUTRES_BO},
        {"lang": "en", "page": "{a} FIFA Ballon d'Or", "annees": (2010, 2015), "exclure": AUTRES_BO},
    ],
    "kopa": [
        {"lang": "fr", "page": "Ballon d'or {a}", "annees": (2018, None), "section": r"kopa"},
        {"lang": "en", "page": "{a} Ballon d'Or", "annees": (2018, None), "section": r"kopa"},
    ],
    "yachine": [
        {"lang": "fr", "page": "Ballon d'or {a}", "annees": (2019, None), "section": r"yachine|yashin"},
        {"lang": "en", "page": "{a} Ballon d'Or", "annees": (2019, None), "section": r"yachine|yashin"},
    ],
    "gerd-muller": [
        {"lang": "fr", "page": "Ballon d'or {a}", "annees": (2021, None), "section": r"gerd"},
        {"lang": "en", "page": "{a} Ballon d'Or", "annees": (2021, None), "section": r"gerd"},
    ],
    "the-best": [
        {"lang": "en", "page": "{a} FIFA World Player of the Year", "annees": (1991, 2009), "exclure": r"women"},
        {"lang": "en", "page": "{a} FIFA Ballon d'Or", "annees": (2010, 2015), "exclure": AUTRES_BO},
        {"lang": "en", "page": "The Best FIFA Football Awards {a}", "annees": (2016, None), "section": r"men's player", "exclure": r"goalkeeper|coach|women"},
    ],
    "uefa": [
        {"lang": "en", "page": "UEFA Men's Player of the Year Award", "section": r"finalists", "sous_sections": "saison"},
    ],
    "caf": [
        {"lang": "en", "page": "African Footballer of the Year", "section": r"CAF award", "par_annee": True},
    ],
    "asie": [
        {"lang": "en", "page": "Asian Footballer of the Year", "section": r"^AFC award$", "par_annee": True},
    ],
    "amsud": [
        {"lang": "en", "page": "South American Footballer of the Year", "section": r"^''El Mundo'' award", "par_annee": True},
        {"lang": "en", "page": "South American Footballer of the Year", "section": r"^''El País'' award", "par_annee": True},
    ],
}

# Noms de pays (français et anglais, sans accents ni casse) -> code FIFA / CIO d'époque. Un nom absent n'a pas de drapeau (texte gardé).
_PAYS_BRUT = {
    "ARG": "argentine|argentina", "AUS": "australie|australia", "AUT": "autriche|austria", "BEL": "belgique|belgium", "BIH": "bosnie-herzegovine|bosnia and herzegovina",
    "BRA": "bresil|brazil", "BUL": "bulgarie|bulgaria", "CMR": "cameroun|cameroon", "CAN": "canada", "CHI": "chili|chile", "CHN": "chine|china|republique populaire de chine",
    "COL": "colombie|colombia", "CRO": "croatie|croatia", "CZE": "republique tcheque|tchequie|czech republic|czechia", "DEN": "danemark|denmark",
    "ECU": "equateur|ecuador", "EGY": "egypte|egypt", "ENG": "angleterre|england", "ESP": "espagne|spain", "FIN": "finlande|finland", "FRA": "france",
    "GER": "allemagne|germany", "FRG": "allemagne de l'ouest|rfa|west germany|republique federale d'allemagne",
    "GDR": "allemagne de l'est|rda|east germany|republique democratique allemande", "GHA": "ghana", "GRE": "grece|greece",
    "HUN": "hongrie|hungary", "ISL": "islande|iceland", "IRN": "iran", "IRQ": "irak|iraq", "IRL": "irlande|republic of ireland|ireland",
    "NIR": "irlande du nord|northern ireland", "ISR": "israel", "ITA": "italie|italy", "CIV": "cote d'ivoire|ivory coast|cote divoire",
    "JPN": "japon|japan", "KOR": "coree du sud|south korea|korea republic", "PRK": "coree du nord|north korea", "KSA": "arabie saoudite|saudi arabia",
    "MLI": "mali", "MAR": "maroc|morocco", "MEX": "mexique|mexico", "NED": "pays-bas|netherlands|holland", "NGA": "nigeria",
    "NOR": "norvege|norway", "PAR": "paraguay", "PER": "perou|peru", "POL": "pologne|poland", "POR": "portugal", "QAT": "qatar",
    "ROU": "roumanie|romania", "RUS": "russie|russia", "SCO": "ecosse|scotland", "SEN": "senegal", "SRB": "serbie|serbia",
    "SVK": "slovaquie|slovakia", "SVN": "slovenie|slovenia", "SUI": "suisse|switzerland", "SWE": "suede|sweden", "TUR": "turquie|turkey|turkiye",
    "UKR": "ukraine", "URU": "uruguay", "USA": "etats-unis|united states|usa", "WAL": "pays de galles|wales", "GEO": "georgie|georgia",
    "URS": "union sovietique|urss|soviet union", "TCH": "tchecoslovaquie|czechoslovakia", "YUG": "yougoslavie|yugoslavia|sfr yugoslavia",
    "SCG": "serbie-et-montenegro|serbia and montenegro", "ALG": "algerie|algeria", "TUN": "tunisie|tunisia", "ZAM": "zambie|zambia",
    "GAB": "gabon", "TOG": "togo", "GUI": "guinee|guinea", "LBR": "liberia", "RSA": "afrique du sud|south africa", "ZIM": "zimbabwe",
    "ZAI": "zaire", "COD": "rd congo|dr congo|republique democratique du congo", "CGO": "congo|republique du congo", "ANG": "angola",
    "BFA": "burkina faso", "BEN": "benin", "CPV": "cap-vert|cape verde", "GAM": "gambie|gambia", "SLE": "sierra leone", "KEN": "kenya",
    "UGA": "ouganda|uganda", "SUD": "soudan|sudan", "LBY": "libye|libya", "MOZ": "mozambique", "UAE": "emirats arabes unis|united arab emirates",
    "KUW": "koweit|kuwait", "BHR": "bahrein|bahrain", "OMA": "oman", "UZB": "ouzbekistan|uzbekistan", "SYR": "syrie|syria", "JOR": "jordanie|jordan",
    "THA": "thailande|thailand", "MAS": "malaisie|malaysia", "IDN": "indonesie|indonesia", "VIE": "vietnam", "IND": "inde|india", "SIN": "singapour|singapore",
    "HKG": "hong kong", "VEN": "venezuela", "BOL": "bolivie|bolivia", "CRC": "costa rica", "HON": "honduras", "JAM": "jamaique|jamaica",
    "PAN": "panama", "TRI": "trinite-et-tobago|trinidad and tobago", "LUX": "luxembourg", "MNE": "montenegro", "MKD": "macedoine du nord|north macedonia",
    "ALB": "albanie|albania", "ARM": "armenie|armenia", "KVX": "kosovo", "LVA": "lettonie|latvia", "LTU": "lituanie|lithuania", "EST": "estonie|estonia",
    "CYP": "chypre|cyprus", "NZL": "nouvelle-zelande|new zealand", "ETH": "ethiopie|ethiopia", "MTN": "mauritanie|mauritania", "NIG": "niger",
    "GNB": "guinee-bissau|guinea-bissau", "EQG": "guinee equatoriale|equatorial guinea", "MAD": "madagascar", "TAN": "tanzanie|tanzania",
    "RWA": "rwanda", "BDI": "burundi", "CTA": "republique centrafricaine|central african republic", "NAM": "namibie|namibia", "BOT": "botswana",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s.replace("’", "'")).strip()


PAYS: Dict[str, str] = {}
for _c, _noms in _PAYS_BRUT.items():
    for _n in _noms.split("|"):
        PAYS[_norm(_n)] = _c
CODES_ALIAS = {"ALL": "GER", "SUE": "SWE", "HOL": "NED", "RFA": "FRG", "RDA": "GDR", "IRE": "IRL", "BUR": "BFA"}
MODELES_DRAPEAU = {"flag", "flagu", "flagicon", "fb", "fbicon", "fbaicon", "flagcountry", "flagathlete", "drapeau", "drapeau2", "drapeau3", "nft", "fb-rt"}


def code_pays(arg: str) -> Optional[str]:
    a = (arg or "").strip()
    if re.fullmatch(r"[A-Z]{3}", a):
        return CODES_ALIAS.get(a, a)
    return PAYS.get(_norm(a))


RE_MODELE = re.compile(r"\{\{\s*([^{}|]+?)\s*(?:\|([^{}]*))?\}\}")


def nation(cellule: Optional[str], club: bool = False) -> Tuple[Optional[str], Optional[str]]:
    """(code, nom brut) du premier modèle de drapeau de la cellule. `club` : cellule d'un club (les drapeaux y sont ceux du pays du club : ignorés)."""
    if not cellule or club:
        return None, None
    for m in RE_MODELE.finditer(D.nettoyer(cellule)):
        nom, args = m.group(1).strip(), (m.group(2) or "")
        n = nom.lower()
        mm = re.fullmatch(r"([A-Z]{3})(?:\s*\([^)]*\))?(?:-d|\s+football)?", nom)
        if mm:
            return CODES_ALIAS.get(mm.group(1), mm.group(1)), mm.group(1)
        if n in MODELES_DRAPEAU or n.startswith("flag") or n.startswith("drapeau"):
            a = args.split("|")[0].strip()
            return code_pays(a), a or None
        c = PAYS.get(_norm(re.sub(r"\s+football$", "", nom, flags=re.I)))
        if c:
            return c, nom
    return None, None


# ------------------------------------------------------------------------------
# Tableaux de classement
# ------------------------------------------------------------------------------
def _entete(c: Optional[str]) -> str:
    t = re.sub(r"\{\{\s*(?:abr|abréviation|abbr)\s*\|([^|}]*)\|[^}]*\}\}", r"\1", c or "", flags=re.I)
    t = re.sub(r"<br\s*/?>", " ", t, flags=re.I)
    t = re.sub(r"<[^>]+>|\[\[(?:[^\]|]*\|)?([^\]]*)\]\]|'{2,}|\{\{[^}]*\}\}", r"\1", t)
    return _norm(t)


COLONNES = {
    "annee": r"^(annee|year|season|saison|edition|anno|stagione)\b",
    "rang": r"^(rang|rank|pos|place|classement|#|position finale|piazzamento|posizione|pl\.)$|^(rang|rank)\b",
    "joueur": r"^(joueur|joueurs|nom|player|players|name|winner|vainqueur|laureat|giocatore|calciatore|nominee)\b",
    "nat": r"^(pays|selection|selection nationale|nationalite|nationality|national team|country|nation|nazionalita|nazionale)\b",
    "club": r"^(club|clubs|club\(s\)|equipe|team|team\(s\)|club\(s\) played for|squadra|club di appartenenza)\b",
    "points": r"^(points|pts|votes|punti|total points|points totaux)\b",
    "pct": r"^(percent|percentage|pourcentage|pourcentage de points|vote share|%)",
}


def _colonnes(row: List[Optional[str]]) -> Optional[Dict[str, int]]:
    cols: Dict[str, int] = {}
    for i, c in enumerate(row):
        t = _entete(c)
        for k, rx in COLONNES.items():
            if k not in cols and re.search(rx, t):
                cols[k] = i
                break
    return cols if "joueur" in cols and ("rang" in cols or "annee" in cols) else None


RE_RANG_TXT = re.compile(r"(\d+)\s*(?:er|e|re|st|nd|rd|th|°|º)?\b", re.I)


def _rang(c: Optional[str]) -> Optional[int]:
    t = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|\{\{(?:efn|note|refn)[^}]*\}\}", "", c or "", flags=re.S | re.I)
    m = re.search(r"\{\{\s*(1er|\d+e)\s*\}\}", t)
    if m:
        return int(re.match(r"\d+", m.group(1)).group())
    t = re.sub(r"\{\{[^}]*\}\}|'{2,}|<[^>]+>", "", t).strip()
    t = re.sub(r"^[=T]\s*", "", t)
    m = re.fullmatch(r"(\d{1,3})\s*(?:er|e|re|st|nd|rd|th|°|º|\.)?\s*=?", t, re.I)
    return int(m.group(1)) if m and 0 < int(m.group(1)) < 400 else None


def _personne(c: Optional[str]) -> Optional[Dict[str, str]]:
    t = c or ""
    m = re.search(r"\{\{\s*sortname\s*\|([^|}]*)\|([^|}]*)(?:\|([^|}]*))?(?:\|[^}]*)?\}\}", t, re.I)
    ps = D.personnes(t)
    if m and (not ps or t.find("{{") < t.find("[[") or "[[" not in t):
        nom = f"{m.group(1).strip()} {m.group(2).strip()}".strip()
        titre = (m.group(3) or "").strip()
        if titre in ("nolink", ""):
            titre = nom if (m.group(3) or "").strip() != "nolink" else ""
        return {"nom": nom, "titre": titre} if nom else None
    return ps[0] if ps else None


def reparer(table: str) -> str:
    """Lignes vides retirées ; en-têtes à `rowspan` sans seconde ligne d'en-tête (la ligne suivante est déjà une ligne de données) :
    `rowspan` retiré (sinon la 1re ligne de données serait absorbée par l'en-tête : Ballon d'or 2024 FR)."""
    t = re.sub(r"\|-[^\n]*\n(?:\s*\n)*(?=\s*\|-)", "", table)
    lignes = t.split("\n")
    i = next((k for k, l in enumerate(lignes) if l.lstrip().startswith("!")), None)
    if i is None:
        return t
    j = next((k for k in range(i, len(lignes)) if lignes[k].lstrip().startswith("|-")), None)
    if j is None or j + 1 >= len(lignes):
        return t
    if lignes[j + 1].lstrip().startswith("!"):
        return t
    for k in range(i, j):
        lignes[k] = re.sub(r"\b(?:rowspan|roswpan)\s*=\s*\"?\d+\"?\s*\|", "", lignes[k], flags=re.I)
    return "\n".join(lignes)


def lire_tableau(table: str, par_annee: bool = False) -> Dict[Any, List[Dict[str, Any]]]:
    """{clé d'édition: lignes} ; clé = année (int) / saison (« 2022-23 ») quand le tableau a une colonne Année, sinon None."""
    out: Dict[Any, List[Dict[str, Any]]] = {}
    cols = None
    for row in D.grille(reparer(table)):
        if not row:
            continue
        if cols is None or (_colonnes(row) and len(row) >= len(cols)):
            c2 = _colonnes(row)
            if c2:
                cols = c2
                continue
        if cols is None or (par_annee and "annee" not in cols):
            continue
        if len(set(x or "" for x in row)) == 1:
            continue
        g = lambda k: row[cols[k]] if k in cols and cols[k] < len(row) else None
        ed = None
        if "annee" in cols:
            sais = D.saison_cellule(g("annee"))
            an = D.annee_cellule(g("annee"))
            if not an:
                continue
            ed = sais or an
        if "rang" in cols:
            rang = _rang(g("rang"))
        else:
            rang = None
        if rang is None:
            continue
        p = _personne(g("joueur"))
        if not p:
            continue
        code, brut = nation(g("nat")) if "nat" in cols else (None, None)
        if not code and not brut:
            code, brut = nation(g("joueur"))
        x: Dict[str, Any] = {"rang": rang, "nom": re.sub(r"'{2,}", "", p["nom"]).strip()}
        if p.get("titre"):
            x["titre"] = p["titre"]
        if code:
            x["code"] = code
        elif brut:
            x["pays"] = brut
        club = D.club_cellule(g("club")) if "club" in cols else None
        club = re.sub(r"'{2,}", "", club).strip() if club else None
        if club:
            x["club"] = club
        if "points" in cols:
            v = D.valeur_cellule(g("points"))
            if v is not None:
                x["points"] = int(v) if float(v).is_integer() else v
        if "pct" in cols:
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", re.sub(r"<[^>]+>|\{\{[^}]*\}\}", "", g("pct") or ""))
            if m:
                x["pct"] = float(m.group(1).replace(",", "."))
        out.setdefault(ed, []).append(x)
    return out


# ------------------------------------------------------------------------------
# Sections
# ------------------------------------------------------------------------------
RE_TITRE = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$", re.M)


def sections(texte: str) -> List[Tuple[int, str, int, int]]:
    """[(niveau, titre, début du contenu, fin)] ; fin = prochain titre de niveau inférieur ou égal."""
    ts = [(len(m.group(1)), m.group(2), m.start(), m.end()) for m in RE_TITRE.finditer(texte)]
    out = []
    for i, (niv, titre, deb, fin_titre) in enumerate(ts):
        fin = next((t[2] for t in ts[i + 1:] if t[0] <= niv), len(texte))
        out.append((niv, titre, fin_titre, fin))
    return out


def extraire(texte: str, src: Dict[str, Any]) -> List[Tuple[Optional[str], str]]:
    """[(étiquette de sous-section, texte)] à analyser."""
    if src.get("section"):
        rx = re.compile(src["section"], re.I)
        morceaux = [texte[d:f] for (_, t, d, f) in sections(texte) if rx.search(_entete(t) if not src["section"].startswith("^''") else t.strip())]
        if not morceaux:
            return []
        # première section correspondante seulement (une page peut citer le trophée plus loin)
        texte = morceaux[0]
    if src.get("exclure"):
        rx = re.compile(src["exclure"], re.I)
        coupe = next((m.start() for m in RE_TITRE.finditer(texte) if rx.search(_norm(m.group(2)))), None)
        if coupe is not None:
            texte = texte[:coupe]
    if src.get("sous_sections"):
        return [(t, texte[d:f]) for (_, t, d, f) in sections(texte) if re.search(r"\b(19|20)\d\d", t)]
    return [(None, texte)]


def analyser_page(texte: str, src: Dict[str, Any]) -> Dict[Any, List[Dict[str, Any]]]:
    """{clé d'édition (année, saison ou None pour une page d'édition): lignes du PREMIER tableau de classement reconnu}."""
    res: Dict[Any, List[Dict[str, Any]]] = {}
    for etiquette, morceau in extraire(texte, src):
        cle_sous = None
        if etiquette:
            m = re.search(r"((?:19|20)\d\d)\s*[–-]\s*(\d{2,4})", etiquette)
            if m:
                fin_s = m.group(2)
                cle_sous = int(fin_s) if len(fin_s) == 4 else int(m.group(1)[:2] + fin_s) + (100 if fin_s < m.group(1)[2:] else 0)
            else:
                cle_sous = D.annee_cellule(etiquette)
        for t in D.tableaux(morceau):
            if "wikitable" not in t.split("\n", 1)[0] and "sortable" not in t.split("\n", 1)[0]:
                continue
            lu = lire_tableau(t, par_annee=bool(src.get("par_annee")))
            if not lu:
                continue
            if src.get("par_annee"):
                for ed, lignes in lu.items():
                    res.setdefault(ed if ed is not None else cle_sous, []).extend(lignes)
                continue
            k = cle_sous
            lignes = [l for v in lu.values() for l in v]
            deja = res.get(k)
            if deja is None:
                res[k] = lignes
            elif min(l["rang"] for l in lignes) > max(l["rang"] for l in deja):
                deja.extend(lignes)          # suite du même classement (tableau du podium puis « autres candidats »)
            else:
                break                        # autre classement : on s'arrête au premier
    return {k: v for k, v in res.items() if v}


# ------------------------------------------------------------------------------
# Contrôle et fusion
# ------------------------------------------------------------------------------
def _mots(n: str) -> set:
    return {w for w in re.split(r"[^a-z0-9]+", _norm(n)) if len(w) >= 3}


def meme_personne(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    if a.get("qid") and b.get("qid"):
        return a["qid"] == b["qid"]
    ma, mb = _mots(a.get("nom", "")), _mots(b.get("nom", ""))
    if not ma or not mb:
        return _norm(a.get("nom", "")) == _norm(b.get("nom", ""))
    petit, grand = (ma, mb) if len(ma) <= len(mb) else (mb, ma)
    return petit <= grand


def concorde(laureats: List[Dict[str, Any]], lignes: List[Dict[str, Any]]) -> bool:
    """Le 1er de la page principale est 1er du classement (et le 2e, s'il est connu, est 2e)."""
    for rang in (1, 2):
        attendus = [l for l in laureats if l.get("rang") == rang]
        if not attendus:
            if rang == 1:
                return False
            continue
        trouves = [l for l in lignes if l["rang"] == rang]
        if not trouves or not all(any(meme_personne(a, t) for t in trouves) for a in attendus):
            return False
    return True


def cle_edition(ed: Dict[str, Any]) -> Any:
    return ed.get("saison") or ed["annee"]


# ------------------------------------------------------------------------------
# Lecture polie (wikitexte brut ?action=raw, toutes langues)
# ------------------------------------------------------------------------------
def lire_page(lang: str, titre: str, essais: int = 3) -> Tuple[Optional[str], bool]:
    """(texte, introuvable)."""
    url = f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(titre.replace(" ", "_"), safe="_") + "?action=raw"
    for i in range(essais):
        time.sleep(PAUSE_S)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r:
                return r.read().decode("utf-8"), False
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, True
            attente = int(e.headers.get("Retry-After") or 0) if e.code == 429 else 0
            time.sleep(min(max(attente, 5 * (i + 1)), 60))
        except Exception:
            time.sleep(5 * (i + 1))
    return None, False


def titres_page(src: Dict[str, Any], annees: List[int]) -> List[Tuple[str, Optional[int]]]:
    """[(titre de page, année de l'édition ou None pour une page générale)]."""
    if "{a}" not in src["page"]:
        return [(src["page"], None)]
    a0, a1 = src.get("annees") or (1900, None)
    ans = sorted({a for a in annees if a >= a0 and (a1 is None or a <= a1)}, reverse=True)
    return [(src["page"].replace("{a}", str(a)), a) for a in ans]


def candidats(cle: str, annees: List[int], cache: Dict[str, Any], aujourdhui: str, fin: float, lire=lire_page,
              textes: Optional[Dict[str, Optional[str]]] = None, stats: Optional[Dict[str, int]] = None) -> Dict[Any, List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]]:
    """{édition (année / saison): [(source, lignes)]} d'après toutes les sources de `cle`. Une page n'est lue que si son analyse pour `cle` manque
    au cache, est d'une règle plus ancienne, concerne l'année en cours ou précédente (7 jours) ou était introuvable (30 jours). `textes` : pages
    déjà lues pendant ce passage (une page sert à plusieurs distinctions : Ballon d'or, Kopa, Yachine, Gerd Müller)."""
    textes = {} if textes is None else textes
    stats = {} if stats is None else stats
    annee_cour = int(aujourdhui[:4])
    out: Dict[Any, List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]] = {}
    for i_src, src in enumerate(SOURCES.get(cle) or []):
        cle_res = cle if i_src == 0 else f"{cle}#{i_src}"
        for titre, an in titres_page(src, annees):
            k = src["lang"] + ":" + titre
            c = cache.get(k) or {}
            r = (c.get("res") or {}).get(cle_res)
            age = _jours(c.get("lu"), aujourdhui)
            recent = an is None or an >= annee_cour - 1
            a_lire = (c.get("regle") != REGLE) or (c.get("introuvable") and age >= 30) or (not c.get("introuvable") and r is None) \
                or (recent and age >= 7)
            if a_lire and (k in textes or time.time() < fin):
                if k not in textes:
                    texte, introuvable = lire(src["lang"], titre)
                    stats["pages"] = stats.get("pages", 0) + 1
                    if texte is None and not introuvable:
                        textes[k] = None
                        stats["pannes"] = stats.get("pannes", 0) + 1
                    else:
                        textes[k] = texte or ""
                        if c.get("regle") != REGLE or (c.get("lu") != aujourdhui):
                            c = {"lu": aujourdhui, "regle": REGLE, "res": {} if c.get("regle") != REGLE else (c.get("res") or {})}
                        if introuvable:
                            c["introuvable"] = True
                        else:
                            c.pop("introuvable", None)
                        cache[k] = c
                texte = textes.get(k)
                if texte is not None:
                    res = analyser_page(texte, src) if texte else {}
                    c.setdefault("res", {})[cle_res] = {json.dumps(e): l for e, l in res.items()}
                    c["lu"], c["regle"] = aujourdhui, REGLE
                    cache[k] = c
                    r = c["res"][cle_res]
            for ek, lignes in (r or {}).items():
                e = json.loads(ek)
                cible = an if e is None else e
                if cible is not None:
                    out.setdefault(cible, []).append(({"lang": src["lang"], "page": titre}, lignes))
    return out


def _url(s: Dict[str, Any]) -> str:
    return f"https://{s['lang']}.wikipedia.org/wiki/" + urllib.parse.quote(s["page"].replace(" ", "_"), safe="_'()")


def appliquer(editions: List[Dict[str, Any]], cands: Dict[Any, List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]]) -> Dict[str, int]:
    """Classement + 2e / 3e manquants pour chaque édition dont une source concorde (voir la docstring du module)."""
    st = {"classements": 0, "completes": 0}
    par_cle: Dict[Any, Dict[str, Any]] = {}
    for ed in editions:
        par_cle.setdefault(cle_edition(ed), ed)
        par_cle.setdefault(ed["annee"], ed)
    for cible, cs in cands.items():
        ed = par_cle.get(cible)
        if ed is None or not ed.get("laureats"):
            continue
        bons = [(s, l) for s, l in cs if concorde(ed["laureats"], l)]
        if not bons:
            continue
        s, lignes = max(bons, key=lambda x: (len(x[1]), x[0]["lang"] == "fr"))
        base = [l for l in ed["laureats"] if not l.get("source_rang")]
        if len(lignes) > max(len(base), 3):
            ed["classement"] = [_ligne(l, ed["annee"]) for l in lignes]
            ed["classement_source"] = {"langue": s["lang"], "page": s["page"], "url": _url(s)}
            st["classements"] += 1
        for b in base:                       # points / pourcentage du podium repris du classement retenu
            t = next((l for l in lignes if l["rang"] == b.get("rang") and meme_personne(b, l)), None)
            for k in ("points", "pct"):
                if t and k in t and k not in b:
                    b[k] = t[k]
        rangs = {l["rang"] for l in base}
        ajout = []
        for l in sorted(lignes, key=lambda x: x["rang"]):
            if l["rang"] in (2, 3) and l["rang"] not in rangs:
                x = _ligne(l, ed["annee"])
                x["source_rang"] = s["lang"]
                ajout.append(x)
        if ajout or len(base) != len(ed["laureats"]):
            ed["laureats"] = sorted(base + ajout, key=lambda l: l["rang"])
            st["completes"] += len(ajout)
    return st


def editions_depuis(cands: Dict[Any, List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]]) -> List[Dict[str, Any]]:
    """Distinction SANS page française de palmarès (joueur asiatique / sud-américain de l'année) : éditions bâties sur les classements,
    lauréats = rangs 1 à 3 de la source (la première source qui donne l'année : sources dans l'ordre de `SOURCES`)."""
    eds = []
    for cible, cs in cands.items():
        if not isinstance(cible, int):
            continue
        s, lignes = cs[0]
        if not any(l["rang"] == 1 for l in lignes):
            continue
        ed = {"annee": cible, "laureats": [_ligne(l, cible) for l in lignes if l["rang"] <= 3]}
        if len(lignes) > max(len(ed["laureats"]), 3):
            ed["classement"] = [_ligne(l, cible) for l in lignes]
        ed["classement_source"] = {"langue": s["lang"], "page": s["page"], "url": _url(s)}
        eds.append(ed)
    return sorted(eds, key=lambda e: -e["annee"])


def completer(cle: str, editions: List[Dict[str, Any]], cache: Dict[str, Any], aujourdhui: str, fin: float,
              lire=lire_page, textes: Optional[Dict[str, Optional[str]]] = None) -> Dict[str, int]:
    st: Dict[str, int] = {}
    cands = candidats(cle, [e["annee"] for e in editions], cache, aujourdhui, fin, lire=lire, textes=textes, stats=st)
    st.update(appliquer(editions, cands))
    return st


def _ligne(l: Dict[str, Any], annee: Optional[int] = None) -> Dict[str, Any]:
    """Ligne publiée : code -> drapeau. « Allemagne » d'une édition antérieure à 1990 = RFA (l'Allemagne unifiée n'existait pas ;
    un joueur de RDA est noté RDA par les pages)."""
    x = {k: v for k, v in l.items() if k != "code"}
    code = l.get("code")
    if code == "GER" and annee and annee < 1990:
        code = "FRG"
    if code:
        d = drapeau(code)
        if d:
            x["d"] = d
        else:
            x["pays"] = code
    return x


def drapeau(code: str) -> Optional[str]:
    try:
        import histoire_internationale as H
        return H.drapeau(code) or None
    except Exception:
        return D.drapeau(code)


def _jours(a: Optional[str], b: str) -> int:
    from datetime import date
    try:
        return (date.fromisoformat(b[:10]) - date.fromisoformat(str(a)[:10])).days
    except Exception:
        return 999


# ------------------------------------------------------------------------------
# Tests (sans réseau ; fixtures réelles allégées tools/fixtures/distinctions/classements/)
# ------------------------------------------------------------------------------
def _tests() -> None:
    F = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "distinctions", "classements")
    lire_f = lambda n: open(os.path.join(F, n), encoding="utf-8").read()
    assert code_pays("West Germany") == "FRG" and code_pays("Allemagne de l'Ouest") == "FRG" and code_pays("FRA") == "FRA" and code_pays("Xyz") is None
    assert nation("{{FRA football}}")[0] == "FRA" and nation("{{flag|West Germany}}")[0] == "FRG" and nation("{{Allemagne de l'Ouest}}")[0] == "FRG"
    assert nation("{{flagicon|Iraq|1963}} '''[[Ahmed Radhi]]'''")[0] == "IRQ" and nation("{{Flagu|Norway}}")[0] == "NOR"
    assert _rang("'''1st'''") == 1 and _rang("2e") == 2 and _rang("{{1er}}") == 1 and _rang("=8") == 8 and _rang("The finalists") is None
    fr70 = analyser_page(lire_f("fr_bo1970.wiki"), SOURCES["ballon-or"][0])[None]
    assert "golden-boy" not in SOURCES   # aucune langue ne publie son classement complet (EN / IT : lauréats seuls, vérifié le 13/12/2026)
    en70 = analyser_page(lire_f("en_bo1970.wiki"), SOURCES["ballon-or"][1])[None]
    assert fr70[0]["nom"] == "Gerd Müller" and fr70[0]["code"] == "FRG" and fr70[0]["points"] == 77 and fr70[0]["club"] == "Bayern Munich", fr70[0]
    assert [l["rang"] for l in en70[:12]] == [1, 2, 3, 4, 5, 6, 7, 8, 8, 10, 10, 10] and en70[8]["nom"] == "Sandro Mazzola" and en70[8]["points"] == 8, en70[:12]
    fr23 = analyser_page(lire_f("fr_bo2023.wiki"), SOURCES["ballon-or"][0])[None]
    assert len(fr23) == 30 and fr23[0]["nom"] == "Lionel Messi" and fr23[0]["code"] == "ARG" and fr23[0]["points"] == 462, fr23[:2]
    kopa = analyser_page(lire_f("fr_bo2023.wiki"), SOURCES["kopa"][0])[None]
    assert kopa[0]["nom"] == "Jude Bellingham" and kopa[0]["rang"] == 1 and len(kopa) >= 5, kopa[:2]
    en23 = analyser_page(lire_f("en_bo2023.wiki"), SOURCES["ballon-or"][1])[None]
    assert en23[0]["nom"] == "Lionel Messi" and en23[0]["code"] == "ARG" and en23[1]["nom"] == "Erling Haaland", en23[:2]
    caf = analyser_page(lire_f("en_caf.wiki"), SOURCES["caf"][0])
    c19 = caf.get(2019)
    assert c19 and [l["rang"] for l in c19] == [1, 2, 3], c19
    asie = analyser_page(lire_f("en_asie.wiki"), SOURCES["asie"][0])
    assert len(asie) >= 20 and all(1 in {l["rang"] for l in v} for v in asie.values()), list(asie)[:5]
    # Contrôle
    lau = [{"rang": 1, "nom": "Gerd Müller"}, {"rang": 2, "nom": "Bobby Moore"}]
    assert concorde(lau, en70) and not concorde([{"rang": 1, "nom": "Bobby Moore"}], en70)
    eds = [{"annee": 1970, "laureats": [{"rang": 1, "nom": "Gerd Müller", "titre": "Gerd Müller"}]}]
    pages = {"fr:Ballon d'or 1970": lire_f("fr_bo1970.wiki"), "en:1970 Ballon d'Or": lire_f("en_bo1970.wiki")}
    st = completer("ballon-or", eds, {}, "2026-12-13", time.time() + 60, lire=lambda l, t: (pages.get(l + ":" + t), l + ":" + t not in pages))
    e = eds[0]
    assert e["classement"][0]["nom"] == "Gerd Müller" and e["classement_source"]["langue"] in ("fr", "en") and len(e["classement"]) >= 20, e.get("classement_source")
    assert [l["rang"] for l in e["laureats"]] == [1, 2, 3] and e["laureats"][1]["nom"] == "Bobby Moore" and e["laureats"][1]["source_rang"], e["laureats"]
    assert e["classement"][0].get("d") == "h-frg", e["classement"][0]
    # page partagée (Ballon d'or + Kopa) : lue une seule fois pendant le passage, analysée pour chaque distinction
    appels = []
    def lire_c(l, t):
        appels.append(l + ":" + t)
        return pages.get(l + ":" + t), l + ":" + t not in pages
    cache, textes = {}, {}
    eds = [{"annee": 1970, "laureats": [{"rang": 1, "nom": "Gerd Müller"}]}]
    completer("ballon-or", eds, cache, "2026-12-13", time.time() + 60, lire=lire_c, textes=textes)
    completer("kopa", [{"annee": 1970, "laureats": [{"rang": 1, "nom": "X"}]}], cache, "2026-12-13", time.time() + 60, lire=lire_c, textes=textes)
    assert len(appels) == len(set(appels)), appels
    # passage suivant : aucune lecture (cache), même résultat
    appels.clear()
    eds2 = [{"annee": 1970, "laureats": [{"rang": 1, "nom": "Gerd Müller"}]}]
    completer("ballon-or", eds2, cache, "2026-12-20", time.time() + 60, lire=lire_c)
    assert appels == [] and len(eds2[0]["classement"]) == len(eds[0]["classement"]), appels
    # rang 1 sous un en-tête à rowspan sans 2e ligne (FR 2024)
    f24 = analyser_page(lire_f("fr_bo2024.wiki"), SOURCES["ballon-or"][0])[None]
    assert f24[0]["nom"] == "Rodri" and f24[0]["code"] == "ESP" and f24[0]["points"] == 1170, f24[:2]
    # sous-sections « 2022–23 » = édition 2023 (convention du palmarès UEFA)
    u = analyser_page(lire_f("en_uefa.wiki"), SOURCES["uefa"][0])
    assert 2023 in u and u[2023][0]["nom"] == "Erling Haaland" and 2011 in u, sorted(u)
    # club en gras nettoyé (CAF)
    assert all("'" not in (l.get("club") or "") for v in caf.values() for l in v)
    # Allemagne avant 1990 = RFA
    assert _ligne({"rang": 3, "nom": "Uwe Seeler", "code": "GER"}, 1960)["d"] == "h-frg"
    # distinction sans page FR : éditions bâties sur les classements (joueur sud-américain de l'année)
    sam = {}
    for src in SOURCES["amsud"]:
        for k, v in analyser_page(lire_f("en_sam.wiki"), src).items():
            sam.setdefault(k, []).append(({"lang": "en", "page": src["page"]}, v))
    eds = editions_depuis(sam)
    e82 = next(e for e in eds if e["annee"] == 1982)
    assert [l["nom"] for l in e82["laureats"]] == ["Zico", "Falcão", "Diego Maradona"] and e82["laureats"][0]["d"] == "br" and e82["laureats"][0]["points"] == 78 and "classement" not in e82, e82
    assert len(eds) >= 50 and eds[0]["annee"] >= 2025
    print("[OK] classements_distinctions : tests passés")


if __name__ == "__main__":
    if "--test" in sys.argv:
        _tests()
