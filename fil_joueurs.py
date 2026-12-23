#!/usr/bin/env python3
"""Fil de l'onglet Joueurs (étape 2, décisions du propriétaire du 13/12/2026 : priorité aux Français, 7 derniers jours glissants).

Calcul DÉTERMINISTE sur les fichiers de match publiés (aucune valeur inventée ; notes = celles des fichiers, `ratings.py`) :
- `francais` : joueurs français (drapeau « fr » ou entrée française de l'index de recherche, sauf si leur fiche affiche une autre nationalité) qui ont joué ces 7 derniers jours, toutes compétitions ;
  tri : meilleure note, puis buts + passes décisives, puis nom ; leurs matchs de la semaine.
- `equipe` : équipe type de la semaine, toutes compétitions (règle de `stats_competition.equipe_type` ; note = moyenne des notes du joueur sur 7 jours).
- `equipe_fr` : même calcul sur les seuls joueurs de `francais` ; clé absente s'il n'y a pas de quoi composer un onze (gardien compris).
- `forme` : meilleure moyenne des 5 derniers matchs NOTÉS d'au moins 45 minutes sur 30 jours (au moins 3 tels matchs).
- `jeunes` : même règle, 21 ans au plus.
- `buteurs` / `passeurs` : cumuls de la saison, toutes compétitions : saison EN COURS de chaque championnat (`championnats/saisons.json` ; année civile pour la
  Norvège) + matchs depuis le 1er juillet des autres compétitions dont l'édition a commencé depuis le 1er juillet (la Coupe du monde de juin-juillet n'y entre pas), COMPTÉS match par match d'après le déroulé
  (`goals` : buteur, passeur ; contre son camp ignoré) ; les `stats.json` cumulent une édition entière (Coupe du monde de juin, saison norvégienne) et ne servent pas ici.
Un même joueur vu par plusieurs sources (identifiant UEFA, ESPN, CONCACAF…) est réuni par l'index de recherche (`recherche_joueurs.py`, fusions prouvées) ;
un joueur absent de l'index garde son identifiant (sans fiche à ouvrir).

Sources : donnees-football (championnats/, internationales/, coupes/ : fichiers de jour `AAAA-MM-JJ.json`) + coupes-europe (`soirees/`), lues sur le disque. Sortie : `championnats/fil_joueurs/fil.json` + `derniers/<NN>.json` (NN = crc32(clé) mod 32 : 3 derniers matchs
de chaque joueur ayant joué depuis 30 jours, pour « Mes joueurs »). Appelé en fin de `fiches_ligues.construire` (jamais bloquant ; réécrit si le contenu change).
Tests : python fil_joueurs.py --test (sans réseau).
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
import zlib
from typing import Any, Dict, List, Optional, Tuple

import stats_competition as sc

DOSSIER = os.path.join("championnats", "fil_joueurs")
JOURS_SEMAINE = 7
JOURS_FORME = 30
MIN_FORME = 45          # minutes d'un match retenu pour la forme
N_FORME = 5             # derniers matchs notés retenus
MIN_MATCHS_FORME = 3
AGE_JEUNE = 21
PARTS = 32
TOP = 20
RE_JOUR = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
# Logo de CLUB d'une équipe de la feuille de match (jamais un drapeau de sélection ni l'image par défaut d'ESPN)
LOGO_CLUB = re.compile(r"https://(a\.espncdn\.com/i/teamlogos/soccer/500/\d+\.png|images\.fotmob\.com/image_resources/logo/teamlogo/\d+[a-z_]*\.png|img\.uefa\.com/imgml/TP/teams/logos/\S+|media-sdp\.concacaf\.com/clubLogos/\S+)")
CHAMPS_ENTREE = ("n", "c", "p", "i", "ids", "cn", "ci", "d", "po", "fr", "ph")


def cle_entree(e: Dict[str, Any]) -> str:
    """Même clé que `cleJ` d'index.html."""
    return "i:" + str(e["i"]) if e.get("i") else f"c:{e['c']}:{e['p']}"


def charger_index(donnees: str) -> Dict[str, Dict[str, Any]]:
    """{identifiant de joueur: entrée de l'index de recherche}."""
    par_id: Dict[str, Dict[str, Any]] = {}
    for f in sorted(glob.glob(os.path.join(donnees, "championnats", "recherche_joueurs", "*.json"))):
        if os.path.basename(f) == "etat.json":
            continue
        for e in _lire(f) or []:
            for i in e.get("ids") or [e.get("p") or e.get("i")]:
                par_id.setdefault(str(i), e)
    return par_id


def _lire(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def fichiers_jour(donnees: str, coupes: Optional[str], du: str, au: str) -> List[str]:
    """Fichiers de jour publiés dont la date est dans [du, au]."""
    motifs = [os.path.join(donnees, x, "*", "*", "????-??-??.json") for x in ("championnats", "internationales", "coupes")]
    if coupes:
        motifs.append(os.path.join(coupes, "soirees", "????-??-??.json"))
    out = []
    for m in motifs:
        for f in glob.glob(m):
            j = os.path.basename(f)[:10]
            if RE_JOUR.match(os.path.basename(f)) and du <= j <= au:
                out.append(f)
    return sorted(out)


def performances(jour: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Une performance par joueur ayant joué (minutes > 0) dans chaque match TERMINÉ du fichier."""
    out = []
    for comp, c in (jour.get("competitions") or {}).items():
        for m in c.get("matches") or []:
            if not sc._termine(m):
                continue
            b, _, pas, _ = sc._buts_match(m)
            date = sc._jour(m)
            mid = sc._id_match(m)
            for pid, p in (m.get("players") or {}).items():
                pid = str(p.get("id") or pid)
                cote = p.get("team")
                mn = sc._num(p.get("minutes"))
                if cote not in ("home", "away") or not mn:
                    continue
                t, o = m.get(cote + "_team") or {}, m.get(("away" if cote == "home" else "home") + "_team") or {}
                sp, so = sc._num(t.get("score")), sc._num(o.get("score"))
                perf = {"pid": pid, "comp": comp, "date": date, "match": mid, "dom": cote == "home", "adv": o.get("name") or "",
                        "eq": t.get("official_name") or t.get("name") or "", "nom": p.get("name") or "", "pos": sc._poste(p),
                        "flag": p.get("flag") or "", "age": p.get("age"), "minutes": int(mn), "note": sc._num(p.get("rating")),
                        "buts": b.get(pid, 0), "passes": pas.get(pid, 0)}
                if sp is not None and so is not None:
                    perf["score"] = f"{int(sp)}-{int(so)}"
                    perf["res"] = "V" if sp > so else ("D" if sp < so else "N")
                if LOGO_CLUB.fullmatch(str(t.get("logo") or "")):
                    perf["logo"] = t["logo"]
                if isinstance(p.get("photo"), str) and p["photo"].startswith("https://"):
                    perf["photo"] = p["photo"]
                out.append(perf)
    return out


def _entree(perf: Dict[str, Any], index: Dict[str, Dict[str, Any]],
            photos: Optional[Dict[str, List[str]]] = None) -> Tuple[str, Dict[str, Any]]:
    e = index.get(perf["pid"])
    if e:
        return cle_entree(e), {k: e[k] for k in CHAMPS_ENTREE if e.get(k) is not None}
    x: Dict[str, Any] = {"n": perf["nom"], "cn": perf["eq"]}
    if perf.get("logo"):                       # club sans fiche (Coupe de France…) : logo de la feuille de match où il a joué
        x["lo"] = perf["logo"]
    if perf["flag"]:
        x["d"] = perf["flag"]
    if perf["flag"] == "fr":
        x["fr"] = 1
    ch = (photos or {}).get(perf["pid"])        # photo choisie par photos.json (ordre de couverture) avant celle du match
    if ch:
        x["ph"] = ch[0]
    elif perf.get("photo"):
        x["ph"] = perf["photo"]
    if perf["pos"]:
        x["po"] = perf["pos"]
    return "x:" + perf["pid"], x


def _compact(perf: Dict[str, Any]) -> Dict[str, Any]:
    out = {"d": perf["date"], "c": perf["comp"], "m": perf["match"], "adv": perf["adv"], "dom": 1 if perf["dom"] else 0, "mn": perf["minutes"]}
    for a, b in (("score", "s"), ("res", "r"), ("note", "n")):
        if perf.get(a) is not None:
            out[b] = perf[a]
    if perf["buts"]:
        out["b"] = perf["buts"]
    if perf["passes"]:
        out["pd"] = perf["passes"]
    return out


def _forme(perfs: List[Dict[str, Any]]) -> Optional[Tuple[float, int]]:
    notes = [p for p in sorted(perfs, key=lambda p: (p["date"], p["match"])) if p["note"] is not None and p["minutes"] >= MIN_FORME][-N_FORME:]
    if len(notes) < MIN_MATCHS_FORME:
        return None
    return round(sum(p["note"] for p in notes) / len(notes), 2), len(notes)


def _saison_debut(aujourdhui: dt.date) -> str:
    return f"{aujourdhui.year if aujourdhui.month >= 7 else aujourdhui.year - 1}-07-01"


def construire_fil(perfs: List[Dict[str, Any]], index: Dict[str, Dict[str, Any]], aujourdhui: dt.date,
                   photos: Optional[Dict[str, List[str]]] = None) -> Tuple[Dict[str, Any], Dict[str, List[Dict[str, Any]]]]:
    """Fonction pure : (fil, {clé: 3 derniers matchs})."""
    au = aujourdhui.isoformat()
    du7 = (aujourdhui - dt.timedelta(days=JOURS_SEMAINE - 1)).isoformat()
    joueurs: Dict[str, Dict[str, Any]] = {}
    par_cle: Dict[str, List[Dict[str, Any]]] = {}
    vus = set()
    for p in perfs:
        if (p["pid"], p["match"]) in vus:      # même match lu deux fois (soirée + data.json, deux sources)
            continue
        vus.add((p["pid"], p["match"]))
        k, e = _entree(p, index, photos)
        joueurs.setdefault(k, e)
        par_cle.setdefault(k, []).append(p)
    # un même match vu sous deux identifiants du même joueur : une seule performance
    for k, l in par_cle.items():
        u: Dict[str, Dict[str, Any]] = {}
        for p in l:
            u.setdefault(p["match"], p)
        par_cle[k] = sorted(u.values(), key=lambda p: (p["date"], p["match"]))
    semaine = {k: [p for p in l if du7 <= p["date"] <= au] for k, l in par_cle.items()}
    semaine = {k: l for k, l in semaine.items() if l}
    utiles = set()

    def note_max(l):
        n = [p["note"] for p in l if p["note"] is not None]
        return max(n) if n else None

    # Les Français
    fr = []
    for k, l in semaine.items():
        e = joueurs[k]
        if not (e.get("fr") or any(p["flag"] == "fr" for p in l)) or e.get("d") not in (None, "", "fr"):
            continue                                     # nationalité affichée d'un autre pays (sélection d'un autre pays…) : pas dans la liste des Français
        if not e.get("d"):
            joueurs[k] = {**e, "d": "fr"}                # nationalité lue dans la feuille de match : drapeau devant le nom, comme les autres
        nm = note_max(l)
        bp = sum(p["buts"] + p["passes"] for p in l)
        fr.append((-(nm if nm is not None else -1), -bp, e.get("n") or "", k, l))
    fr.sort()
    francais = [{"k": k, "matchs": [_compact(p) for p in reversed(l)]} for _, _, _, k, l in fr]
    utiles.update(x["k"] for x in francais)
    # Équipe type de la semaine
    cand: Dict[str, Dict[str, Any]] = {}
    for k, l in semaine.items():
        notes = [p for p in l if p["note"] is not None and p["pos"]]
        if not notes:
            continue
        postes: Dict[str, int] = {}
        for p in notes:
            postes[p["pos"]] = postes.get(p["pos"], 0) + 1
        meil = max(notes, key=lambda p: (p["note"], p["match"]))
        cand[k] = {"id": k, "nom": joueurs[k].get("n") or meil["nom"], "court": "", "club": joueurs[k].get("cn") or meil["eq"],
                   "note": round(sum(p["note"] for p in notes) / len(notes), 2), "match_id": meil["match"],
                   "poste": max(sorted(postes), key=lambda x: postes[x]), "ymoy": None, "xmoy": None,
                   **({"photo": joueurs[k]["ph"]} if joueurs[k].get("ph") else {})}
    def onze(candidats):
        e = sc.equipe_type([], candidats=candidats) if candidats else None
        if not e:
            return None
        for ligne in e["lignes"]:
            for x in ligne:
                utiles.add(x["id"])
                p = next(q for q in semaine[x["id"]] if q["match"] == x["match_id"])
                x["comp"] = p["comp"]
        return {"du": du7, "au": au, **e}

    equipe = onze(cand)
    # Équipe type française : mêmes candidats, restreints aux joueurs de la liste `francais`
    equipe_fr = onze({x["k"]: cand[x["k"]] for x in francais if x["k"] in cand})
    # En forme et jeunes (30 jours)
    forme, jeunes = [], []
    for k, l in par_cle.items():
        l = [p for p in l if p["date"] >= (aujourdhui - dt.timedelta(days=JOURS_FORME - 1)).isoformat()]
        f = _forme(l)
        if not f:
            continue
        ligne = {"k": k, "note": f[0], "matchs": f[1]}
        forme.append(ligne)
        ages = [p["age"] for p in l if isinstance(p.get("age"), (int, float))]
        if ages and max(ages) <= AGE_JEUNE:
            jeunes.append({**ligne, "age": int(max(ages))})
    cle_tri = lambda x: (-x["note"], -x["matchs"], joueurs[x["k"]].get("n") or "")
    forme = sorted(forme, key=cle_tri)[:TOP]
    jeunes = sorted(jeunes, key=cle_tri)[:TOP]
    utiles.update(x["k"] for x in forme + jeunes)
    # Saison : buteurs, passeurs (matchs depuis le 1er juillet)
    debut = _saison_debut(aujourdhui)
    tot: Dict[str, Dict[str, int]] = {}
    for k, l in par_cle.items():
        for p in l:
            if p.get("saison", p["date"] >= debut):
                t = tot.setdefault(k, {"buts": 0, "passes": 0, "matchs": 0})
                t["buts"] += p["buts"]
                t["passes"] += p["passes"]
                t["matchs"] += 1
    buteurs, passeurs = [], []
    for nom, liste in (("buts", buteurs), ("passes", passeurs)):
        l = sorted(((-t[nom], t["matchs"], joueurs[k].get("n") or "", k) for k, t in tot.items() if t[nom] > 0))[:TOP]
        liste.extend({"k": k, "valeur": -v, "matchs": m} for v, m, _, k in l)
    utiles.update(x["k"] for x in buteurs + passeurs)
    fil = {"maj": "", "du": du7, "au": au, "saison_du": debut, "francais": francais, "equipe": equipe, "forme": forme, "jeunes": jeunes,
           "buteurs": buteurs, "passeurs": passeurs, "regles": {"jours": JOURS_SEMAINE, "jours_forme": JOURS_FORME, "min_forme": MIN_FORME,
                                                                 "n_forme": N_FORME, "min_matchs_forme": MIN_MATCHS_FORME, "age_jeune": AGE_JEUNE},
           "joueurs": {k: joueurs[k] for k in sorted(utiles)}}
    if equipe_fr:
        fil["equipe_fr"] = equipe_fr
    du30 = (aujourdhui - dt.timedelta(days=JOURS_FORME - 1)).isoformat()
    derniers = {k: [_compact(p) for p in reversed(l[-3:])] for k, l in par_cle.items() if l[-1]["date"] >= du30}
    return fil, derniers


def partie(k: str) -> str:
    return f"{zlib.crc32(k.encode('utf-8')) % PARTS:02d}"


def _ecrire_si_change(chemin: str, obj: Any) -> bool:
    texte = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    ancien = _lire(chemin)
    if isinstance(ancien, dict) and isinstance(obj, dict) and {a: b for a, b in ancien.items() if a != "maj"} == {a: b for a, b in obj.items() if a != "maj"}:
        return False
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte + "\n")
    return True


def construire(donnees: str, coupes: Optional[str] = None, maintenant: Optional[dt.datetime] = None) -> Optional[Dict[str, Any]]:
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    auj = maintenant.date()
    index = charger_index(donnees)
    if len(index) < 1000:
        print(f"[FIL] index de recherche absent ou réduit ({len(index)} identifiants) : fil précédent conservé")
        return None
    debut = _saison_debut(auj)
    du30 = (auj - dt.timedelta(days=JOURS_FORME - 1)).isoformat()
    saisons = _lire(os.path.join(donnees, "championnats", "saisons.json")) or {}
    perfs: List[Dict[str, Any]] = []
    fichiers = fichiers_jour(donnees, coupes, "0000-00-00", auj.isoformat())
    debut_edition: Dict[str, str] = {}
    for f in fichiers:
        d = os.path.dirname(f)
        debut_edition[d] = min(debut_edition.get(d, "9999"), os.path.basename(f)[:10])
    lus = 0
    for f in fichiers:
        jour, d = os.path.basename(f)[:10], os.path.dirname(f)
        rel = os.path.relpath(d, donnees).split(os.sep)
        if rel[0] == "championnats":
            en_saison = saisons.get(rel[1]) == rel[2]
        else:
            en_saison = jour >= debut and debut_edition[d] >= debut
        if not en_saison and jour < du30:
            continue
        j = _lire(f)
        if isinstance(j, dict):
            lus += 1
            for p in performances(j):
                p["saison"] = en_saison
                perfs.append(p)
    if not perfs:
        print("[FIL] aucun match lu : fil précédent conservé")
        return None
    try:
        import photos_joueurs
        photos = photos_joueurs.charger_photos(donnees)
    except Exception as e:
        photos = {}
        print(f"[WARN] fil : photos.json non lu ({e})")
    fil, derniers = construire_fil(perfs, index, auj, photos)
    fil["maj"] = maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")
    fil["saisons"] = saisons
    dossier = os.path.join(donnees, DOSSIER)
    n = int(_ecrire_si_change(os.path.join(dossier, "fil.json"), fil))
    parts: Dict[str, Dict[str, Any]] = {}
    for k, l in derniers.items():
        parts.setdefault(partie(k), {})[k] = l
    for i in range(PARTS):
        n += int(_ecrire_si_change(os.path.join(dossier, "derniers", f"{i:02d}.json"), dict(sorted(parts.get(f"{i:02d}", {}).items()))))
    print(f"[FIL] {lus} fichiers de jour, {len(perfs)} performances ; {len(fil['francais'])} Français cette semaine, "
          f"équipe type {'oui' if fil['equipe'] else 'non'} (française {'oui' if fil.get('equipe_fr') else 'non'}), {len(fil['forme'])} en forme, {len(fil['jeunes'])} jeunes ; {n} fichier(s) réécrit(s)")
    return fil


def _test() -> None:
    def j(pid, nom, team, pos, note, mn=90, flag="fr", age=25, photo=""):
        return {"id": pid, "name": nom, "team": team, "pos": pos, "rating": note, "minutes": mn, "flag": flag, "age": age, "photo": photo}

    def match(mid, date, h, a, sh, sa, joueurs, goals=()):
        return {"match_id": mid, "date": date, "status": "FINISHED", "finished": True,
                "home_team": {"id": h, "name": h, "score": sh}, "away_team": {"id": a, "name": a, "score": sa},
                "players": {x["id"]: x for x in joueurs}, "goals": list(goals)}
    eq = lambda side, base, flag="it": [j(f"{base}{i}", f"Joueur {base}{i}", side, pos, 6.5, flag=flag)
                                         for i, pos in enumerate(["GOALKEEPER"] + ["DEFENDER"] * 4 + ["MIDFIELDER"] * 3 + ["FORWARD"] * 3)]
    m1 = match("1", "2026-12-12", "PSG", "Lens", 2, 1, [j("u1", "Kylian Mbappé", "home", "FORWARD", 9.1), j("e7", "Robin Risser", "away", "GOALKEEPER", 7.0, age=21)]
               + eq("home", "h") + eq("away", "a"), goals=[{"scorer_id": "u1", "assist_id": "h5"}, {"scorer_id": "u1"}])
    m2 = match("2", "2026-12-09", "Real", "City", 0, 0, [j("espn-9", "Kylian Mbappe", "home", "FORWARD", 7.2), j("z1", "Erling Haaland", "away", "FORWARD", None, flag="no")])
    m_vieux = match("3", "2026-11-20", "PSG", "Nice", 1, 0, [j("u1", "Kylian Mbappé", "home", "FORWARD", 8.0)])
    jours = [{"competitions": {"fl1": {"matches": [m1, m_vieux]}}}, {"competitions": {"ucl": {"matches": [m2]}}}]
    perfs = [p for jr in jours for p in performances(jr)]
    index = {"u1": {"n": "Kylian Mbappé", "c": "50051", "p": "u1", "ids": ["u1", "espn-9"], "cn": "Real Madrid", "fr": 1, "d": "fr"},
             "espn-9": {"n": "Kylian Mbappé", "c": "50051", "p": "u1", "ids": ["u1", "espn-9"], "cn": "Real Madrid", "fr": 1, "d": "fr"},
             "e7": {"n": "Robin Risser", "c": "52277", "p": "e7", "cn": "Lens", "fr": 1, "d": "fr"}}
    fil, derniers = construire_fil(perfs, index, dt.date(2026, 12, 13))
    fr = {x["k"]: x for x in fil["francais"]}
    assert list(fr) == ["c:50051:u1", "c:52277:e7"], list(fr)          # meilleure note d'abord ; Haaland (non français) absent
    mb = fr["c:50051:u1"]
    assert [m["m"] for m in mb["matchs"]] == ["1", "2"] and mb["matchs"][0] == {"d": "2026-12-12", "c": "fl1", "m": "1", "adv": "Lens", "dom": 1, "mn": 90,
                                                                                 "s": "2-1", "r": "V", "n": 9.1, "b": 2}, mb      # match du 20 novembre hors semaine
    assert "x:z1" not in fr and fil["joueurs"]["c:50051:u1"]["cn"] == "Real Madrid"
    assert fil["buteurs"] == [{"k": "c:50051:u1", "valeur": 2, "matchs": 3}], fil["buteurs"]        # deux identifiants réunis, buts du déroulé
    assert fil["passeurs"] == [{"k": "x:h5", "valeur": 1, "matchs": 1}], fil["passeurs"]
    assert fil["equipe"] and fil["equipe"]["lignes"][-1] and any(x["id"] == "c:50051:u1" for x in fil["equipe"]["lignes"][-1])
    assert all(x.get("comp") for l in fil["equipe"]["lignes"] for x in l)
    assert len(derniers["c:50051:u1"]) == 3 and derniers["c:50051:u1"][0]["m"] == "1"
    assert fil["forme"] and fil["forme"][0]["k"] == "c:50051:u1" and fil["forme"][0]["note"] == round((8.0 + 7.2 + 9.1) / 3, 2)
    assert not fil["jeunes"]                                         # Risser : un seul match
    # photo d'un joueur absent de l'index : celle de photos.json, sinon celle du match (toute source https)
    esp = "https://a.espncdn.com/i/teamlogos/soccer/500/2990.png"
    assert _entree({**perfs[0], "pid": "zz8", "logo": esp}, {})[1]["lo"] == esp and "lo" not in _entree({**perfs[0], "pid": "zz8"}, {})[1]
    assert LOGO_CLUB.fullmatch(esp) and not LOGO_CLUB.fullmatch("https://a.espncdn.com/guid/x/logos/default.png") and not LOGO_CLUB.fullmatch("https://img.uefa.com/imgml/flags/70x70/FIN.png")
    p_ph = [{**perfs[0], "pid": "zz9", "photo": "https://a.espncdn.com/i/z.png"}]
    assert _entree(p_ph[0], {}, {"zz9": ["https://tm/z.jpg", "tm"]})[1]["ph"] == "https://tm/z.jpg"
    assert _entree(p_ph[0], {}, {})[1]["ph"] == "https://a.espncdn.com/i/z.png"
    autre = construire_fil(perfs[:1], {perfs[0]["pid"]: {"n": "X", "i": perfs[0]["pid"], "d": "cd", "fr": 1}}, dt.date(2026, 12, 13))[0]
    assert autre["francais"] == []                                   # affiché avec un autre drapeau
    sans_d = construire_fil([{**perfs[0], "flag": "fr", "date": "2026-12-12"}], {perfs[0]["pid"]: {"n": "X", "i": perfs[0]["pid"]}}, dt.date(2026, 12, 13))[0]
    assert len(sans_d["francais"]) == 1 and [e["d"] for e in sans_d["joueurs"].values()] == ["fr"]
    assert "equipe_fr" not in fil                                    # deux Français seulement : pas de onze
    postes = ["GOALKEEPER"] + ["DEFENDER"] * 4 + ["MIDFIELDER"] * 3 + ["FORWARD"] * 3
    onze_fr = [j(f"f{i}", f"Français {i}", "home", pos, 6.0) for i, pos in enumerate(postes)]
    etr = [j(f"e{i}", f"Étranger {i}", "away", pos, 8.0, flag="it") for i, pos in enumerate(postes)]
    m4 = match("4", "2026-12-12", "A", "B", 1, 1, onze_fr + etr)
    fil_fr = construire_fil(performances({"competitions": {"fl1": {"matches": [m4]}}}), {}, dt.date(2026, 12, 13))[0]
    ids = [x["id"] for l in fil_fr["equipe_fr"]["lignes"] for x in l]
    assert sorted(ids) == sorted(f"x:f{i}" for i in range(11)), ids                       # onze Français, meilleurs étrangers écartés
    assert len(fil_fr["equipe_fr"]["lignes"][0]) == 1 and fil_fr["equipe_fr"]["lignes"][0][0]["poste"] == "G"
    assert all(k in fil_fr["joueurs"] for k in ids) and fil_fr["equipe_fr"]["du"] == "2026-12-07"
    assert all(x["id"].startswith("x:e") for l in fil_fr["equipe"]["lignes"] for x in l)
    assert all(x["comp"] == "fl1" for l in fil_fr["equipe_fr"]["lignes"] for x in l)
    sans_g = match("4", "2026-12-12", "A", "B", 1, 1, onze_fr[1:] + etr)                  # sans gardien français : clé absente
    assert "equipe_fr" not in construire_fil(performances({"competitions": {"fl1": {"matches": [sans_g]}}}), {}, dt.date(2026, 12, 13))[0]
    vieux = construire_fil(perfs, index, dt.date(2027, 1, 10))[0]   # plus de 30 jours : ni forme ni derniers matchs
    assert not vieux["forme"] and not vieux["francais"]
    assert partie("c:50051:u1") == f"{zlib.crc32(b'c:50051:u1') % 32:02d}"
    print("[OK] fil_joueurs : tests passés")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--donnees")
    ap.add_argument("--coupes", help="dossier du dépôt coupes-europe (soirees/, clubs/competitions/)")
    ap.add_argument("--date", help="AAAA-MM-JJ (défaut : aujourd'hui UTC)")
    a = ap.parse_args()
    if a.test:
        _test()
        return 0
    if not a.donnees:
        ap.error("--donnees obligatoire")
    m = dt.datetime.fromisoformat(a.date + "T12:00:00+00:00") if a.date else None
    construire(a.donnees, a.coupes, m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
