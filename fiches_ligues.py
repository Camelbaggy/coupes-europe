#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fiches de club et de joueur des CHAMPIONNATS (étape 5 des championnats ; décision du propriétaire du 25/11/2026 : « une fiche par
club et par joueur », coupes et championnats réunis).

Produit, dans le dépôt de données (`--donnees`), `championnats/clubs/<espn-id>.json` AU MÊME SCHÉMA que les fiches UEFA
(`clubs/<id UEFA>.json` du dépôt de code, lues par index.html) + `championnats/clubs/index.json` + `championnats/clubs/correspondances.json`.
La page fusionne la fiche de championnat et la fiche UEFA d'un même club (voir `correspondances`) : une seule fiche.

Contenu d'une fiche (valeurs absentes = absentes, aucune valeur inventée) :
- identité : nom ESPN, logo ESPN, pays du championnat ; `uefa_id` si la correspondance est PROUVÉE ;
- `saison.matchs` : calendrier ESPN de la saison (`ligues.saison`) du point de vue du club (score, V/N/D calculé, journée lue dans
  journees.json, `soiree` = jour si le fichier du jour existe : la page ouvre alors la fiche du match), `forme` (5 derniers), `prochain` ;
- `rang` : classement ESPN actuel ; `stats.<ligue>` : CUMULS calculés sur les matchs collectés (stats d'équipe ESPN / Opta), par match
  (cumul / matchs ; possession et précision = moyennes), moyenne du championnat (moyenne simple des valeurs par match de ses clubs) ;
- `stade` : stade le plus fréquent dans les matchs à domicile collectés ; `couleurs.principale` : couleur de maillot la plus fréquente à
  domicile (maillot porté, ESPN), `secondaire` : la plus fréquente à l'extérieur si différente ;
- `wikidata` / `wikipedia` / `histoire` : fondation, siège, site, surnom, stade (capacité…), extrait Wikipédia FR, historique européen
  (voir encyclo_ligues.py : club -> article Wikipédia du tableau des résultats -> élément Wikidata, jamais par le nom seul) ;
- `effectif` : effectif ESPN (poste, numéro, âge, date de naissance, nationalité, photo) + statistiques de la saison CALCULÉES sur les
  matchs collectés (matchs joués, titularisations, minutes, buts, passes décisives, cartons, xG, xA, note moyenne ; gardiens : arrêts,
  buts encaissés, matchs sans encaisser) et la liste de ses matchs (`matchs`) ; un joueur parti en cours de saison reste listé.

Correspondance ESPN <-> UEFA (`correspondances`) : seulement par PREUVE, un match de coupe du club UEFA dont l'événement ESPN est connu
(`xg_espn_id` des soirées publiées du dépôt de code) : le résumé ESPN de cet événement donne l'id ESPN du club à domicile / à
l'extérieur. Jamais par le nom seul.

    python fiches_ligues.py --donnees ../donnees-football [--ligues fl1,pl] [--sans-effectifs] [--test]
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import classement_ligue
import encyclo_joueurs
import encyclo_ligues
import finales_wiki
import ligues
import palmares_joueurs
from netutil import FLAG_CODES, sans_faux_xg

COUPES_PAGES = "https://camelbaggy.github.io/coupes-europe/"
POURCENTAGES = {"ball_possession", "passes_accuracy", "ppda"}   # moyennes (jamais additionnées)
ESPN_COUPES = {"ucl": "uefa.champions", "uel": "uefa.europa", "uecl": "uefa.europa.conf"}


def _lire(chemin: str) -> Optional[Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _ecrire(chemin: str, obj: Any) -> bool:
    """Écrit si le contenu change (hors `maj`)."""
    ancien = _lire(chemin)
    sans = lambda o: {k: v for k, v in o.items() if k != "maj"} if isinstance(o, dict) else o  # noqa: E731
    if ancien is not None and sans(ancien) == sans(obj):
        return False
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(chemin + ".tmp", chemin)
    return True


def resultat(pour: int, contre: int) -> str:
    return "V" if pour > contre else "N" if pour == contre else "D"


# ------------------------------------------------------------------------------
# Agrégats (fonctions pures)
# ------------------------------------------------------------------------------
def stats_club(matchs_detail: List[Dict[str, Any]], club: str) -> Optional[Dict[str, Any]]:
    """Cumuls / moyennes par match d'un club sur ses matchs collectés (`club` = id `espn-…`)."""
    jou = [m for m in matchs_detail if m.get("finished") and not m.get("en_attente")]
    if not jou:
        return None
    cumul: Dict[str, float] = {}
    pct: Dict[str, List[float]] = {}
    v = n = d = cs = 0
    for m in jou:
        cote = "home" if m["home_team"]["id"] == club else "away"
        autre = "away" if cote == "home" else "home"
        pour, contre = m[f"{cote}_team"]["score"], m[f"{autre}_team"]["score"]
        cumul["goals"] = cumul.get("goals", 0) + pour
        cumul["goals_conceded"] = cumul.get("goals_conceded", 0) + contre
        cs += contre == 0
        r = resultat(pour, contre)
        v, n, d = v + (r == "V"), n + (r == "N"), d + (r == "D")
        for s in sans_faux_xg((m.get("stats") or {}).get("all")):   # xG 0 / 0 d'un ancien fichier = absent
            val = s.get(cote)
            if not isinstance(val, (int, float)):
                continue
            if s["key"] in POURCENTAGES:
                pct.setdefault(s["key"], []).append(val)
            else:
                cumul[s["key"]] = cumul.get(s["key"], 0) + val
    cumul["clean_sheet"] = cs
    nb = len(jou)
    par_match = {k: round(x / nb, 2) for k, x in cumul.items()}
    for k, vals in pct.items():
        cumul[k] = par_match[k] = round(sum(vals) / len(vals), 1)
    cumul = {k: (round(x, 3) if isinstance(x, float) else x) for k, x in cumul.items()}
    return {"matchs": nb, "cumul": cumul, "par_match": par_match, "vnd": {"v": v, "n": n, "d": d}}


def stats_joueurs(matchs_detail: List[Dict[str, Any]], club: str, ligue: str) -> Dict[str, Dict[str, Any]]:
    """{id joueur: {identite (depuis les matchs), stats, matchs[]}} pour les joueurs du club ayant JOUÉ (minutes > 0)."""
    out: Dict[str, Dict[str, Any]] = {}
    for m in sorted(matchs_detail, key=lambda x: x.get("date_utc", "")):
        if not m.get("players"):
            continue
        cote = "home" if m["home_team"]["id"] == club else "away"
        adv = m["away_team" if cote == "home" else "home_team"]
        compo = {str(x.get("id")): x for x in ((m.get("lineups") or {}).get(cote) or [])}
        for pid, p in m["players"].items():
            if p.get("team") != cote or not p.get("minutes"):
                continue
            j = out.setdefault(pid, {"ident": p, "notes": [], "stats": Counter(), "matchs": [], "xs": [], "ys": []})
            x = compo.get(str(pid))
            if x and isinstance(x.get("x"), (int, float)) and isinstance(x.get("y"), (int, float)):   # vue de SA cage (l'extérieur est miroir)
                j["xs"].append(x["x"] if cote == "home" else 100 - x["x"])
                j["ys"].append(x["y"] if cote == "home" else 100 - x["y"])
            st = p.get("stats") or {}
            s = j["stats"]
            s["matches_appearance"] += 1
            s["titulaire"] += 1 if p.get("starter") else 0
            s["minutes_played_official"] += int(p.get("minutes") or 0)
            for cle in ("goals", "assists", "yellow_cards", "red_cards", "saves", "xg", "xa"):
                if st.get(cle):
                    s[cle] += st[cle]
            if p.get("pos") == "GOALKEEPER":
                s["goals_conceded"] += int(st.get("goals_conceded") or 0)
                s["clean_sheet"] += 1 if st.get("clean_sheet") else 0
            if p.get("rating") is not None:
                j["notes"].append(p["rating"])
            j["matchs"].append({"date": m.get("date"), "match_id": m.get("match_id"), "comp": ligue,
                                "adversaire": adv.get("name"), "domicile": cote == "home",
                                "score": f"{m['home_team']['score']}-{m['away_team']['score']}",
                                "minutes": p.get("minutes"), "note": p.get("rating"),
                                **({"buts": st["goals"]} if st.get("goals") else {}),
                                **({"passes": st["assists"]} if st.get("assists") else {})})
    for j in out.values():
        s = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in j["stats"].items() if v}
        if j["notes"]:
            s["note_moyenne"] = round(sum(j["notes"]) / len(j["notes"]), 2)
            s["matchs_notes"] = len(j["notes"])
        j["stats"] = s
        if j["xs"]:   # position moyenne dans les compositions (x : 0 = gauche, y : profondeur depuis sa cage), pour l'équipe type de la saison
            j["pos_moy"] = {"x": round(sum(j["xs"]) / len(j["xs"]), 1), "y": round(sum(j["ys"]) / len(j["ys"]), 1), "n": len(j["xs"])}
    return out


# ------------------------------------------------------------------------------
# Correspondance ESPN <-> UEFA (preuve par un match de coupe commun)
# ------------------------------------------------------------------------------
def correspondances(ancien: Dict[str, Any], pays: List[str]) -> Dict[str, Any]:
    """{espn_id brut: {uefa_id, preuve}} pour les clubs UEFA des pays donnés (codes UEFA : FRA, ENG, ESP, ITA, GER). Les
    correspondances déjà prouvées sont gardées ; seuls les clubs UEFA non rapprochés sont cherchés."""
    if not pays:
        return dict(ancien)
    idx = ligues._get(COUPES_PAGES + "clubs/index.json")[0] or {}
    connus = {v["uefa_id"] for v in ancien.values()}
    out = dict(ancien)
    soirees: Dict[str, Any] = {}
    for c in idx.get("clubs") or []:
        if c.get("code_pays") not in pays or str(c["id"]) in connus:
            continue
        fiche = ligues._get(COUPES_PAGES + "clubs/" + str(c["id"]) + ".json")[0] or {}
        for x in (fiche.get("saison") or {}).get("matchs") or []:
            if not x.get("soiree") or x.get("pour") is None:
                continue
            if x["soiree"] not in soirees:
                soirees[x["soiree"]] = ligues._get(COUPES_PAGES + "soirees/" + x["soiree"] + ".json")[0] or {}
            m = next((mm for comp in (soirees[x["soiree"]].get("competitions") or {}).values()
                      for mm in comp.get("matches") or [] if mm.get("match_id") == x["match_id"]), None)
            if not m or not m.get("xg_espn_id"):
                continue
            slug = m.get("xg_espn_ligue") or ESPN_COUPES.get(x["comp"], "")
            res, st = ligues._get(f"{ligues.SITE}/{slug}/summary?event={m['xg_espn_id']}")
            comps = ((((res or {}).get("header") or {}).get("competitions") or [{}])[0].get("competitors")) or []
            cote = "home" if x.get("domicile") else "away"
            e = next((k for k in comps if k.get("homeAway") == cote), None)
            if e and str((e.get("team") or {}).get("id") or ""):
                out[str(e["team"]["id"])] = {"uefa_id": str(c["id"]), "nom_uefa": c.get("nom"),
                                             "preuve": f"match UEFA {x['match_id']} du {x['date']} = événement ESPN {m['xg_espn_id']}"}
                break
    return out


# ------------------------------------------------------------------------------
# Construction des fiches
# ------------------------------------------------------------------------------
CLUB_ENCYCLO_CLES = ("wikidata", "wikipedia", "entraineur", "fm_entraineur", "histoire", "championnat_hist")
JOUEUR_ENCYCLO_CLES = ("wd", "wp")


def _lire_club_git(donnees: str, ref: str, cid: str) -> Dict[str, Any]:
    """Lit une ancienne fiche club depuis `ref` git sans modifier l'espace de travail."""
    fn = f"{cid}.json" if str(cid).startswith(("espn-", "fm-")) else f"espn-{cid}.json"
    try:
        out = subprocess.check_output(
            ["git", "-C", donnees, "show", f"{ref}:championnats/clubs/{fn}"],
            stderr=subprocess.DEVNULL,
        )
        d = json.loads(out.decode("utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _restaurer_anciens(donnees: str, anciens: Dict[str, Dict[str, Any]], ref: str, pref: str = "espn-") -> int:
    """Comble dans `anciens` les champs encyclopédiques perdus depuis `ref`."""
    rest = 0
    for cid, cur in list(anciens.items()):
        full_cid = cur.get("id") or (cid if str(cid).startswith(("espn-", "fm-")) else f"{pref}{cid}")
        old = _lire_club_git(donnees, ref, full_cid)
        if not old:
            continue
        mod = False
        for k in CLUB_ENCYCLO_CLES:
            if old.get(k) and not cur.get(k):
                cur[k] = old[k]
                mod = True
        par_old = {str(p.get("id")): p for p in (old.get("effectif") or []) if p.get("id")}
        par_cur = {str(p.get("id")): p for p in (cur.get("effectif") or []) if p.get("id")}
        for pid, pj in par_cur.items():
            opj = par_old.get(pid)
            if not opj:
                continue
            for k in JOUEUR_ENCYCLO_CLES:
                if opj.get(k) and not pj.get(k):
                    pj[k] = opj[k]
                    mod = True
        if mod:
            rest += 1
    return rest


def _preserver_encyclo(fiches: Dict[str, Dict[str, Any]], anciens: Dict[str, Dict[str, Any]]) -> None:
    """Conserve les données Wikidata / Wikipédia / entraîneurs / historiques sur `fiches` lors d'un `--sans-encyclo`."""
    prec = {j["id"]: j for a in anciens.values() for j in (a.get("effectif") or []) if j.get("id")}
    for cid, f in fiches.items():
        anc = anciens.get(cid) or {}
        for k in CLUB_ENCYCLO_CLES:
            if anc.get(k) and not f.get(k):
                f[k] = anc[k]
        if anc.get("stade") and isinstance(anc["stade"], dict):
            st = f.setdefault("stade", dict(anc["stade"]))
            for sk in ("capacite", "ville", "qid"):
                if anc["stade"].get(sk) and not st.get(sk):
                    st[sk] = anc["stade"][sk]
        for j in f.get("effectif") or []:
            pj = prec.get(j.get("id"))
            if not pj:
                continue
            for k in JOUEUR_ENCYCLO_CLES:
                if pj.get(k) and not j.get(k):
                    j[k] = pj[k]


def construire(donnees: str, ligues_demandees: List[str], avec_effectifs: bool = True, avec_encyclo: bool = True,
               budget_historique_s: float = 480, budget_joueurs_s: float = 240, coupes: Optional[str] = None,
               restaurer_encyclo: Optional[str] = None) -> Dict[str, Any]:
    import run_ligues
    maintenant = datetime.now(timezone.utc)
    fin_historique = time.time() + budget_historique_s
    ids_coupes = {str(c["id"]) for c in ((ligues._get(COUPES_PAGES + "clubs/index.json")[0] or {}).get("clubs") or [])}
    jour_paris = maintenant.astimezone(ligues._PARIS).date().isoformat()
    annee = run_ligues.saison_de(jour_paris)
    lib = run_ligues.libelle_saison(annee)        # libellé de l'index commun (saison sur deux années)
    base = os.path.join(donnees, "championnats", "clubs")
    corr_chemin = os.path.join(base, "correspondances.json")
    corr = _lire(corr_chemin) or {}
    pays_uefa = sorted({
        ligues.LIGUES[lg]["country"]
        for lg in ligues_demandees
        if not ligues.est_fotmob(lg) and ligues.LIGUES.get(lg, {}).get("confederation", "UEFA") == "UEFA"
    })
    if pays_uefa:
        try:
            corr = correspondances(corr, pays_uefa)
            _ecrire(corr_chemin, corr)
        except Exception as e:   # jamais bloquant
            print(f"[WARN] correspondances UEFA non mises à jour : {e}")
    qid_cache = _lire(os.path.join(base, "wiki_qid.json")) or {}
    liens_hist = _lire(os.path.join(base, "liens_historique.json")) or {}
    prouves_hist = encyclo_ligues.lire_qid_historique(base)   # élément Wikidata des clubs hors journees_wiki.PAGES, établi par les historiques
    index = (_lire(os.path.join(base, "index.json")) or {}).get("clubs") or []
    index = [c for c in index if c.get("ligue") not in ligues_demandees]
    for lg in ligues_demandees:
        meta = ligues.LIGUES[lg]
        est_fm = ligues.est_fotmob(lg)
        pref = ligues.prefixe_id(lg)
        annee, lib_lg = run_ligues.saison_de(jour_paris, lg), run_ligues.libelle_saison(run_ligues.saison_de(jour_paris, lg), lg)
        dossier = os.path.join(donnees, "championnats", lg, lib_lg)
        calendrier = run_ligues.matchs_saison(lg, annee)
        clubs_bruts = run_ligues._CLUBS.get(lg) or {}
        clubs = {
            str(k).removeprefix("espn-").removeprefix("fm-"): v
            for k, v in clubs_bruts.items()
        }
        if not calendrier or not clubs:
            print(f"[WARN] {lg} : calendrier ou classement {'FotMob' if est_fm else 'ESPN'} illisible, fiches inchangées")
            index += [c for c in ((_lire(os.path.join(base, "index.json")) or {}).get("clubs") or []) if c.get("ligue") == lg]
            continue
        journees_doc = _lire(os.path.join(dossier, "journees.json")) or {}
        journees = journees_doc.get("journees") or {}
        details: Dict[str, Dict[str, Any]] = {}
        jours = set()
        for f in sorted(os.listdir(dossier)) if os.path.isdir(dossier) else []:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", f):
                jours.add(f[:10])
                for m in ((_lire(os.path.join(dossier, f)) or {}).get("competitions") or {}).get(lg, {}).get("matches") or []:
                    mid = str(m.get("espn_id") or m.get("fm_id") or "")
                    if mid:
                        details[mid] = m
        rang = {r.get("team_id") or f"{pref}{k}": r for k, r in clubs.items()}
        fiches = {}
        source_ligue = "FotMob" if est_fm else "ESPN"
        for cid, row in clubs.items():
            club = f"{pref}{cid}"
            mes = [m for m in calendrier if cid in (m["home"], m["away"])]
            det = [details[mid] for m in mes for mid in (str(m.get("espn_id") or m.get("fm_id") or ""),) if mid in details]
            liste = []
            for m in mes:
                mid = str(m.get("espn_id") or m.get("fm_id") or "")
                dom = m["home"] == cid
                adv_id = m["away"] if dom else m["home"]
                adv = clubs.get(adv_id, {})
                jour = classement_ligue.jour_paris(m["date_utc"])
                j_num = journees.get(mid) or m.get("journee")
                match_id = m.get("id") or f"{pref}{mid}"
                x = {"match_id": match_id, "date": jour, "heure_utc": m["date_utc"], "comp": lg, "stage": "league",
                     "tour": f"Journée {j_num}" if j_num else "Journée",
                     "journee": f"J {j_num}" if j_num else "",
                     "domicile": dom, "adversaire": {"id": f"{pref}{adv_id}", "nom": adv.get("team") or "?", "logo": adv.get("logo", ""),
                                                     "pays": meta["country"], "drapeau": FLAG_CODES.get(meta["country"], "")},
                     "statut": "Terminé" if m.get("score") else "À venir"}
                if m.get("score"):
                    p, c = (m["score"][0], m["score"][1]) if dom else (m["score"][1], m["score"][0])
                    x.update(pour=p, contre=c, resultat=resultat(p, c))
                    if jour in jours and mid in details:
                        x["soiree"] = jour
                liste.append(x)
            liste.sort(key=lambda x: x["heure_utc"])
            joues = [x for x in liste if x.get("pour") is not None]
            futurs = [x for x in liste if x.get("pour") is None and x["heure_utc"] >= maintenant.strftime("%Y-%m-%dT%H:%M")]
            r = rang.get(club, {})
            dom_det = [m for m in det if m["home_team"]["id"] == club]
            stades = Counter(m.get("venue") for m in dom_det if m.get("venue"))
            maillots_d = Counter(m["home_team"].get("shirt_color") for m in dom_det if m["home_team"].get("shirt_color"))
            maillots_e = Counter(m["away_team"].get("shirt_color") for m in det if m["away_team"]["id"] == club and m["away_team"].get("shirt_color"))
            st = stats_club(det, club)
            f = {"id": club, **({"fm_id": cid} if est_fm else {"espn_id": cid}),
                 "nom": row.get("team"), "nom_officiel": row.get("team"), "nom_court": row.get("short_name"),
                 "pays": meta["country_name"], "code_pays": meta["country"], "drapeau": FLAG_CODES.get(meta["country"], ""),
                 "francais": meta["country"] == "FRA", "ligue": lg, "competitions": [lg], "saison_label": lib_lg,
                 "logos": {"70": row.get("logo", ""), "240": row.get("logo", "")},
                 "saison": {"matchs": liste, "forme": [x["resultat"] for x in joues[-5:]],
                            "prochain": futurs[0]["match_id"] if futurs else None},
                 "rang": [{"comp": lg, "rang": r.get("rank"), "points": r.get("points"), "joues": r.get("played"), "v": r.get("won"),
                           "n": r.get("drawn"), "d": r.get("lost"), "bp": r.get("gf"), "bc": r.get("ga"), "diff": r.get("gd"),
                           "zone_libelle": r.get("zone_libelle"), "source": source_ligue}] if r else [],
                 "stats": {lg: st} if st else {}, "maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")}
            if stades:
                f["stade"] = {"nom": stades.most_common(1)[0][0], "source": source_ligue,
                              **({"autres_stades": [s for s, _ in stades.most_common()[1:]]} if len(stades) > 1 else {})}
            if maillots_d:
                coul = {"principale": maillots_d.most_common(1)[0][0],
                        "source": "maillots_fotmob" if est_fm else "maillots_espn",
                        "nb_matchs": maillots_d.most_common(1)[0][1]}
                sec = [c for c, _ in maillots_e.most_common() if c != coul["principale"]]
                if sec:
                    coul["secondaire"] = sec[0]
                f["couleurs"] = coul
            if not est_fm and cid in corr:
                f["uefa_id"] = corr[cid]["uefa_id"]
            # Effectif : ESPN ou FotMob (identité) + stats calculées sur les matchs collectés
            js = stats_joueurs(det, club, lg)
            eff = []
            roster = ligues.effectif(lg, cid) if avec_effectifs else {}
            vus = set()
            for aid, a in roster.items():
                pid = str(a["id"]) if str(a.get("id") or "").startswith(("espn-", "fm-")) else f"{pref}{aid}"
                vus.add(pid)
                cit = a.get("citizenshipCountry") or {}
                code = (cit.get("abbreviation") or "").upper()
                j = js.get(pid)
                eff.append({"id": pid, "nom": a.get("displayName"), "nom_court": a.get("lastName") or a.get("shortName"),
                            "poste": ligues.POSTE.get(((a.get("position") or {}).get("name")) or "", ""),
                            "poste_fr": {"GOALKEEPER": "Gardien", "DEFENDER": "Défenseur", "MIDFIELDER": "Milieu", "FORWARD": "Attaquant"}.get(
                                ligues.POSTE.get(((a.get("position") or {}).get("name")) or "", ""), ""),
                            "numero": str(a.get("jersey") or ""), "age": a.get("age"),
                            "naissance": (a.get("dateOfBirth") or "")[:10] or None, "pays": code, "nationalite": a.get("citizenship"),
                            "drapeau": FLAG_CODES.get(code, ""), "photo": ((a.get("headshot") or {}).get("href")) or "",
                            "joue": bool(j), **({"stats": {lg: j["stats"]}, "matchs": j["matchs"], **({"pos_moy": j["pos_moy"]} if j.get("pos_moy") else {})} if j else {})})
            for pid, j in js.items():
                if pid in vus:
                    continue
                p = j["ident"]
                eff.append({"id": pid, "nom": p.get("name"), "nom_court": p.get("short"), "poste": p.get("pos"),
                            "poste_fr": p.get("pos_fr"), "numero": p.get("number"), "age": p.get("age"), "nationalite": p.get("nationality"),
                            "drapeau": p.get("flag"), "photo": p.get("photo", ""), "joue": True, "parti": True,
                            "stats": {lg: j["stats"]}, "matchs": j["matchs"],
                            **({"pos_moy": j["pos_moy"]} if j.get("pos_moy") else {})})
            f["effectif"] = [{k: v for k, v in e.items() if v not in (None, "")} for e in eff]
            if est_fm:
                import fotmob_ligues
                meta_fm = fotmob_ligues.meta_equipe(cid)
                if meta_fm.get("coach"):
                    f["fm_entraineur"] = meta_fm["coach"]
                if not f.get("stade") and meta_fm.get("stade"):
                    f["stade"] = {"nom": meta_fm["stade"], "source": "FotMob"}
                if lg == "ofcpl" and meta_fm.get("country"):
                    code_p = fotmob_ligues._resoudre_code_pays(meta_fm["country"], meta_fm["country"])
                    if code_p in FLAG_CODES:
                        f["code_pays"] = code_p
                        f["drapeau"] = FLAG_CODES[code_p]
            fiches[cid] = f
        # Moyenne du championnat (valeurs par match des clubs ayant joué)
        pms = [f["stats"][lg]["par_match"] for f in fiches.values() if f["stats"]]
        moy = {k: round(sum(p.get(k, 0) for p in pms) / len(pms), 2) for k in {k for p in pms for k in p}} if pms else {}
        # Encyclopédie (Wikidata / Wikipédia) et historique européen : jamais bloquants (encyclo_ligues.py)
        anciens = {cid: _lire(os.path.join(base, f"{pref}{cid}.json")) or {} for cid in fiches}
        if restaurer_encyclo:
            nb_r = _restaurer_anciens(donnees, anciens, restaurer_encyclo, pref=pref)
            if nb_r:
                print(f"[RESTAURER] {meta['name']} : {nb_r} fiche(s) complétées depuis {restaurer_encyclo}")
        if avec_encyclo:
            try:
                n = encyclo_ligues.enrichir(fiches, anciens, lg, annee, journees_doc, maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"))
                print(f"[ENCYCLO] {meta['name']} : {n['wikidata']} élément(s) Wikidata, {n['wikipedia']} extrait(s) Wikipédia relus, "
                      f"{n['non_relies']} club(s) non relié(s)")
            except Exception as e:
                print(f"[WARN] {meta['name']} : encyclopédie non mise à jour ({e}), valeurs précédentes conservées")
                for cid, f in fiches.items():
                    for k in ("wikidata", "wikipedia"):
                        if anciens[cid].get(k):
                            f[k] = anciens[cid][k]
                    encyclo_ligues.completer_stade(f)
            try:
                h = encyclo_ligues.historiques(list(fiches.values()), base, ids_coupes, max(0.0, fin_historique - time.time()))
                print(f"[HISTOIRE] {meta['name']} : {sum(1 for f in fiches.values() if f.get('histoire'))} club(s) avec historique européen, "
                      f"{h} fichier(s) produit(s)")
            except Exception as e:
                print(f"[WARN] {meta['name']} : historique européen non mis à jour ({e})")
                for cid, f in fiches.items():
                    if anciens[cid].get("histoire"):
                        f["histoire"] = anciens[cid]["histoire"]
            try:   # classements des saisons passées (championnats/historique/, historique_classements.py)
                hist = _lire(os.path.join(donnees, "championnats", "historique", f"{lg}.json"))
                if hist:
                    liens = encyclo_ligues.parcours_championnat(fiches, hist, qid_cache, maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), prouves=prouves_hist)
                    liens_hist[lg] = liens
                    print(f"[HISTORIQUE] {meta['name']} : {sum(1 for f in fiches.values() if f.get('championnat_hist'))} club(s) avec leur "
                          f"parcours, {len(liens)} lien(s) Wikipédia -> club")
            except Exception as e:
                print(f"[WARN] {meta['name']} : parcours en championnat non calculé ({e})")
                for cid, f in fiches.items():
                    if anciens[cid].get("championnat_hist"):
                        f["championnat_hist"] = anciens[cid]["championnat_hist"]
            try:
                n = encyclo_joueurs.enrichir(fiches, anciens, maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), budget_s=budget_joueurs_s)
                print(f"[JOUEURS] {meta['name']} : {n['demandes']} joueur(s) à relire, {n['relies']} relié(s) à Wikidata, "
                      f"{n['photos']} photo(s), {n['extraits']} extrait(s)")
            except Exception as e:
                print(f"[WARN] {meta['name']} : joueurs non enrichis ({e}), valeurs précédentes conservées")
                prec = {j["id"]: j for a in anciens.values() for j in a.get("effectif") or []}
                for f in fiches.values():
                    for j in f.get("effectif") or []:
                        for k in ("wd", "wp"):
                            if (prec.get(j["id"]) or {}).get(k):
                                j[k] = prec[j["id"]][k]
        else:
            _preserver_encyclo(fiches, anciens)
        for cid, f in fiches.items():
            if f["stats"]:
                f["stats"][lg]["moyenne_competition"] = {"valeurs": moy, "clubs": len(pms), "maj": maintenant.date().isoformat()}
            _ecrire(os.path.join(base, f"{pref}{cid}.json"), f)
            index.append({"id": f["id"], "nom": f["nom"], "nom_court": f["nom_court"], "pays": f["pays"], "code_pays": f["code_pays"],
                          "drapeau": f["drapeau"], "francais": f["francais"], "ligue": lg, "logos": f["logos"],
                          "competitions": [lg], "fichier": f"championnats/clubs/{pref}{cid}.json",
                          **({"uefa_id": f["uefa_id"]} if f.get("uefa_id") else {}),
                          # élément Wikidata du club (rapproché par la fiche) : la page relie ainsi une ligne de carrière Wikidata (P54) à la fiche, par identifiant
                          **({"qid": f["wikidata"]["qid"]} if (f.get("wikidata") or {}).get("qid") else {}),
                          # id UEFA lu dans Wikidata (P7361 unique, encyclo_ligues) : sert au parcours européen du classement
                          # (clubs/europe.json), jamais à la fusion des fiches (réservée à la correspondance prouvée `uefa_id`)
                          **({"uefa_wd": str((f.get("wikidata") or {}).get("uefa_id"))}
                             if not f.get("uefa_id") and (f.get("wikidata") or {}).get("uefa_id") else {}),
                          **({"couleurs": f["couleurs"]} if f.get("couleurs") else {})})
        print(f"[FICHES] {meta['name']} : {len(fiches)} fiches, {sum(1 for f in fiches.values() if f.get('uefa_id'))} rapprochée(s) d'une fiche UEFA")
    try:   # historique : clubs passés dans un autre championnat (relégués…) reliés à leur fiche, quel que soit leur championnat actuel
        par_qid: Dict[str, Optional[str]] = {}
        fichiers: Dict[str, Dict[str, Any]] = {}
        if os.path.isdir(base):
            for nom in sorted(os.listdir(base)):
                if nom.startswith(("espn-", "fm-")) and nom.endswith(".json"):
                    full_cid = nom[:-5]
                    f_doc = _lire(os.path.join(base, nom)) or {}
                    fichiers[full_cid] = f_doc
                    q = (f_doc.get("wikidata") or {}).get("qid")
                    if q:
                        par_qid[q] = full_cid if par_qid.get(q, full_cid) == full_cid else None
        dh = os.path.join(donnees, "championnats", "historique")
        hists = {nom[:-5]: _lire(os.path.join(dh, nom)) or {} for nom in sorted(os.listdir(dh))
                 if nom.endswith(".json") and nom != "index.json"} if os.path.isdir(dh) else {}
        try:   # éléments Wikidata prouvés par les historiques (ligne avec identifiant de source ET article, élément vérifié club de football)
            prouves_hist = encyclo_ligues.mettre_a_jour_qid_historique(base, hists, qid_cache, maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"))
            for fid, q in prouves_hist.items():
                if fid in fichiers and not (fichiers[fid].get("wikidata") or {}).get("qid"):
                    par_qid[q] = fid if par_qid.get(q, fid) == fid else None
            print(f"[HISTORIQUE] {len(prouves_hist)} élément(s) Wikidata de club établis par les historiques (hors fiches Wikidata)")
        except Exception as e:   # jamais bloquant
            print(f"[WARN] éléments Wikidata des historiques non établis ({e})")
        n = encyclo_ligues.liens_toutes_ligues(hists, qid_cache, par_qid, liens_hist)
        print(f"[HISTORIQUE] {n} lien(s) vers la fiche d'un club d'un autre championnat")
        # parcours de chaque club dans TOUS les championnats (club relégué : ses saisons dans la division supérieure aussi)
        tous = encyclo_ligues.parcours_toutes_ligues(fichiers, hists, qid_cache, list(ligues.LIGUES), prouves=prouves_hist)
        n2 = 0
        for full_cid, f in fichiers.items():
            p = tous.get(full_cid) or []
            if p == (f.get("championnats_hist") or []) or (not p and "championnats_hist" not in f):
                continue
            if p:
                f["championnats_hist"] = p
            else:
                f.pop("championnats_hist", None)
            _ecrire(os.path.join(base, f"{full_cid}.json"), f)
            n2 += 1
        print(f"[HISTORIQUE] {sum(1 for p in tous.values() if len(p) > 1)} club(s) passés par plusieurs championnats ; {n2} fiche(s) réécrite(s)")
    except Exception as e:
        print(f"[WARN] liens de l'historique vers les autres championnats non calculés ({e})")
    if avec_encyclo:
        try:
            finales_wiki.mettre_a_jour(donnees)          # palmarès Wikipédia (7 jours de cache, un échec garde le fichier précédent)
        except Exception as e:
            print(f"[WARN] palmarès Wikipédia non relus ({e})")
        try:
            import distinctions                          # Ballon d'or, The Best, Kopa… (Wikipédia, 7 jours de cache) + Soulier d'or calculé
            distinctions.construire(donnees, coupes=coupes or os.path.dirname(os.path.abspath(__file__)))
        except Exception as e:
            print(f"[WARN] distinctions non relues ({e}), fichiers précédents conservés")
    try:
        n = palmares_effectifs(donnees, base, annee)
        print(f"[PALMARES] {n['joueurs']} joueur(s) avec un palmarès, {n['titres']} titre(s), {n['fiches']} fiche(s) réécrite(s)")
    except Exception as e:
        print(f"[WARN] palmarès des joueurs non calculés ({e}), valeurs précédentes conservées")
    if avec_encyclo:
        c_dir = coupes or (os.path.dirname(os.path.abspath(__file__)) if os.path.isdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "clubs")) else None)
        try:
            import transfermarkt                         # valeurs marchandes et transferts (jeu CC0 ; jamais bloquant)
            r = transfermarkt.mettre_a_jour(donnees, coupes=c_dir)
            print(f"[TRANSFERMARKT] {r}")
        except Exception as e:
            print(f"[WARN] Transfermarkt non mis à jour ({e}), fichiers précédents conservés")
        try:
            import photos_joueurs                        # portraits complémentaires (ligues + Reep + FotMob ; jamais bloquant)
            rp = photos_joueurs.mettre_a_jour(donnees, coupes=c_dir)
            print(f"[PHOTOS] {rp}")
        except Exception as e:
            print(f"[WARN] Photos complémentaires non mises à jour ({e}), fichiers précédents conservés")
        try:
            import logos_sombres                         # logos peu visibles sur fond sombre (mesure des images ; jamais bloquant)
            logos_sombres.mettre_a_jour(donnees, coupes=c_dir, budget_min=4)
        except Exception as e:
            print(f"[WARN] logos sombres non mesurés ({e}), fichier précédent conservé")
    _ecrire(os.path.join(base, "wiki_qid.json"), qid_cache)
    _ecrire(os.path.join(base, "liens_historique.json"), liens_hist)
    _ecrire(os.path.join(base, "index.json"), {"saison": lib, "maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                "clubs": sorted(index, key=lambda c: (c["ligue"], c["nom"] or ""))})
    try:
        import recherche_joueurs                         # index de recherche de l'onglet Joueurs (toutes les 6 h ; jamais bloquant)
        c_dir = coupes or os.path.dirname(os.path.abspath(__file__))
        recherche_joueurs.construire(donnees, coupes=c_dir if os.path.isfile(os.path.join(c_dir, "clubs", "index.json")) else None)
    except Exception as e:
        print(f"[WARN] index de recherche des joueurs non reconstruit ({e}), fichiers précédents conservés")
    try:
        import fil_joueurs                               # fil de l'onglet Joueurs (7 derniers jours, saison ; jamais bloquant)
        c_dir = coupes or os.path.dirname(os.path.abspath(__file__))
        fil_joueurs.construire(donnees, coupes=c_dir if os.path.isdir(os.path.join(c_dir, "soirees")) else None)
    except Exception as e:
        print(f"[WARN] fil des joueurs non reconstruit ({e}), fichiers précédents conservés")
    print(f"[FICHES] {ligues.REQUETES['n']} requête(s) ESPN ; {len(corr)} correspondance(s) UEFA")
    return {"clubs": len(index), "correspondances": len(corr)}


def palmares_effectifs(donnees: str, base: str, courante: int) -> Dict[str, int]:
    """Palmarès de chaque joueur relié à Wikidata (`palm`, palmares_joueurs.py) : clubs de sa carrière rapprochés par l'élément Wikidata
    des fiches (championnat : `championnats_hist` + parcours européen ; club des coupes d'Europe seul : parcours européen). Un élément
    porté par deux fiches = aucun rapprochement. Fiche réécrite seulement si un palmarès change."""
    racine = os.path.dirname(os.path.abspath(__file__))
    fichiers = {
        nom[:-5]: _lire(os.path.join(base, nom)) or {}
        for nom in (sorted(os.listdir(base)) if os.path.isdir(base) else [])
        if nom.startswith(("espn-", "fm-")) and nom.endswith(".json")
    }
    par_qid: Dict[str, Optional[Dict[str, Any]]] = {}

    def ajouter(q: Optional[str], v: Dict[str, Any]) -> None:
        if q:
            par_qid[q] = v if q not in par_qid else None
    prouves = encyclo_ligues.lire_qid_historique(base)   # élément Wikidata établi par les historiques pour les fiches qui n'en ont pas
    for full_cid, f in fichiers.items():
        q_fiche = (f.get("wikidata") or {}).get("qid") or (prouves.get(str(f.get("id") or full_cid)) if not (f.get("wikidata") or {}).get("qid") else None)
        ajouter(q_fiche, {"id": f.get("id") or full_cid, "nom": f.get("nom"), "champ": f.get("championnats_hist") or [],
                          "histoire": f.get("histoire")})
    # clubs des compétitions internationales créés SANS fiche existante (`internationales/fiches/clubs/`, Wikidata par nom exact + P31) :
    # leur élément relie aussi les palmarès ; un élément déjà porté par une fiche de championnat ou des coupes n'est jamais repris
    dossier_intl = os.path.join(donnees, "internationales", "fiches", "clubs")
    for nom_f in (sorted(os.listdir(dossier_intl)) if os.path.isdir(dossier_intl) else []):
        if not nom_f.endswith(".json") or nom_f in ("index.json", "correspondances.json"):
            continue
        fi = _lire(os.path.join(dossier_intl, nom_f)) or {}
        q_i = (fi.get("wikidata") or {}).get("qid")
        if q_i and q_i not in par_qid and fi.get("id"):
            par_qid[q_i] = {"id": str(fi["id"]), "nom": fi.get("nom"), "champ": [], "histoire": None}
    deja = {(v or {}).get("histoire", {}).get("uefa_id") for v in par_qid.values() if v and v.get("histoire")}
    for c in (_lire(os.path.join(racine, "clubs", "index.json")) or {}).get("clubs") or []:
        if c.get("qid") and str(c.get("id")) not in deja and c["qid"] not in par_qid:
            ajouter(c["qid"], {"id": str(c["id"]), "nom": c.get("nom"), "champ": [],
                               "histoire": {"uefa_id": str(c["id"]), "ou": "coupes", "fichier": f"clubs/historique/{c['id']}.json"}})
    europes: Dict[str, Any] = {}

    def fiche_de(q: str) -> Optional[Dict[str, Any]]:
        v = par_qid.get(q)
        if not v:
            return None
        h = v.get("histoire") or {}
        if h.get("fichier") and h["fichier"] not in europes:
            europes[h["fichier"]] = _lire(os.path.join(racine if h.get("ou") == "coupes" else donnees, h["fichier"]))
        return {"id": v["id"], "nom": v["nom"], "champ": v["champ"], "europe": europes.get(h.get("fichier")) if h.get("fichier") else None}
    try:
        autres = finales_wiki.par_qid(donnees)          # Coupe de France, CdM des clubs, Coupe intercontinentale (Wikipédia)
    except Exception as ex:                             # jamais bloquant
        print(f"[WARN] palmarès des finales illisible : {ex}")
        autres = {}
    n = {"joueurs": 0, "titres": 0, "fiches": 0}
    for full_cid, f in fichiers.items():
        moi = (f.get("wikidata") or {}).get("qid")
        change = False
        for j in f.get("effectif") or []:
            car = (j.get("wd") or {}).get("carriere") or []
            p = palmares_joueurs.palmares(car, courante, moi if j.get("joue") else None, fiche_de, autres) if car else None
            if p:
                lien = {e["qid"]: par_qid[e["qid"]]["id"] for e in car if e.get("qid") and par_qid.get(e["qid"])}
                if lien:
                    p["fiches"] = lien                   # élément Wikidata d'un club de la carrière -> fiche (onglet Carrière)
                n["joueurs"] += 1
                n["titres"] += len(p["titres"])
            if p != j.get("palm"):
                change = True
                if p:
                    j["palm"] = p
                else:
                    j.pop("palm", None)
        if change:
            _ecrire(os.path.join(base, f"{full_cid}.json"), f)
            n["fiches"] += 1
    try:
        finales_wiki.relier_fiches(donnees, {q: v["id"] for q, v in par_qid.items() if v})   # clubs cliquables des palmarès Wikipédia
    except Exception as ex:
        print(f"[WARN] fiches des palmarès Wikipédia non reliées : {ex}")
    return n


def _test() -> None:
    import tempfile

    def m(h, a, sh, sa, stats, players=None):
        return {"finished": True, "home_team": {"id": h, "score": sh, "name": h}, "away_team": {"id": a, "score": sa, "name": a},
                "stats": {"all": stats}, "players": players or {}, "date": "2026-11-01", "date_utc": "2026-11-01T20:00Z", "match_id": "x"}
    s1 = [{"key": "attempts", "home": 10, "away": 4}, {"key": "ball_possession", "home": 60, "away": 40}, {"key": "xg", "home": 1.5, "away": 0.4}]
    s2 = [{"key": "attempts", "home": 6, "away": 12}, {"key": "ball_possession", "home": 45, "away": 55}, {"key": "xg", "home": 0.8, "away": 2.1}]
    st = stats_club([m("A", "B", 2, 0, s1), m("C", "A", 1, 1, s2)], "A")
    assert st["matchs"] == 2 and st["cumul"]["attempts"] == 22 and st["par_match"]["attempts"] == 11.0, st
    assert st["cumul"]["ball_possession"] == 57.5 and st["vnd"] == {"v": 1, "n": 1, "d": 0} and st["cumul"]["clean_sheet"] == 1
    assert st["cumul"]["goals"] == 3 and st["cumul"]["goals_conceded"] == 1 and st["cumul"]["xg"] == 3.6, st
    pl = {"p1": {"team": "home", "minutes": 90, "starter": True, "pos": "FORWARD", "rating": 7.5, "stats": {"goals": 2, "xg": 1.2}},
          "p2": {"team": "away", "minutes": 90, "pos": "GOALKEEPER", "rating": 5.9, "stats": {"goals_conceded": 2}},
          "p3": {"team": "home", "minutes": 0, "pos": "DEFENDER", "stats": {}}}
    js = stats_joueurs([m("A", "B", 2, 0, s1, pl)], "A", "fl1")
    assert set(js) == {"p1"} and js["p1"]["stats"]["goals"] == 2 and js["p1"]["stats"]["note_moyenne"] == 7.5, js
    assert js["p1"]["matchs"][0]["buts"] == 2 and js["p1"]["matchs"][0]["score"] == "2-0"
    jb = stats_joueurs([m("A", "B", 2, 0, s1, pl)], "B", "fl1")
    assert jb["p2"]["stats"]["goals_conceded"] == 2 and "clean_sheet" not in jb["p2"]["stats"]
    mp = m("A", "B", 2, 0, s1, pl)
    mp["lineups"] = {"home": [{"id": "p1", "x": 80.0, "y": 45.0}], "away": [{"id": "p2", "x": 30.0, "y": 93.8}]}
    assert stats_joueurs([mp], "A", "fl1")["p1"]["pos_moy"] == {"x": 80.0, "y": 45.0, "n": 1}
    assert stats_joueurs([mp], "B", "fl1")["p2"]["pos_moy"] == {"x": 70.0, "y": 6.2, "n": 1}     # extérieur : miroir
    assert "pos_moy" not in stats_joueurs([m("A", "B", 2, 0, s1, pl)], "A", "fl1")["p1"]       # sans composition : absent
    assert resultat(1, 1) == "N" and resultat(0, 2) == "D"
    f_anc = {"177": {"wikidata": {"qid": "Q177"}, "wikipedia": {"extrait": "FC Metz"}, "entraineur": "S. Le Mignan",
                     "fm_entraineur": "Coach FM", "histoire": {"uefa_id": "1"}, "championnat_hist": [{"s": "2024"}],
                     "effectif": [{"id": "espn-163924", "wd": {"qid": "Q3274491", "photo": {"url": "https://commons/sav.png"}}, "wp": {"titre": "Sav"}}]}}
    f_nouv = {"177": {"id": "espn-177", "effectif": [{"id": "espn-163924", "nom": "Téji Savanier"}]}}
    _preserver_encyclo(f_nouv, f_anc)
    assert f_nouv["177"]["wikidata"]["qid"] == "Q177" and f_nouv["177"]["entraineur"] == "S. Le Mignan"
    assert f_nouv["177"]["fm_entraineur"] == "Coach FM"
    assert f_nouv["177"]["effectif"][0]["wd"]["photo"]["url"] == "https://commons/sav.png"
    assert f_nouv["177"]["effectif"][0]["wp"]["titre"] == "Sav"

    # Coexistence sans collision espn-/fm- + construire FotMob (`egy`, `ofcpl`) + palmares_effectifs
    import fotmob_ligues
    import run_ligues
    ancien_get = ligues._get
    ancien_eff = ligues.effectif
    ancien_meta = fotmob_ligues.meta_equipe
    ancien_ms = run_ligues.matchs_saison
    ancien_clubs = dict(run_ligues._CLUBS)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "championnats", "clubs")
            os.makedirs(base, exist_ok=True)
            # Fiche ESPN avec le même id numérique 517894 que Pyramids FC (FotMob)
            _ecrire(os.path.join(base, "espn-517894.json"), {
                "id": "espn-517894", "espn_id": "517894", "nom": "Club ESPN 517894", "ligue": "fl1",
                "wikidata": {"qid": "Q9001"},
                "championnats_hist": [{"ligue": "fl1", "nom": "Ligue 1", "saisons": [["2025-26", 1, 18, 80]]}],
                "effectif": [{"id": "espn-1", "nom": "Joueur ESPN", "joue": True,
                              "wd": {"qid": "Q11", "carriere": [{"club": "Pyramids", "qid": "Q9002", "debut": 2024, "fin": 2026}]}}],
            })
            # Dossiers journée + historique pour `egy` et `ofcpl`
            for lg_t, s_lib, mid_t in (("egy", "2026-27", "7001"), ("ofcpl", "2026", "7002")):
                dos_t = os.path.join(tmp, "championnats", lg_t, s_lib)
                _ecrire(os.path.join(dos_t, "journees.json"), {"journees": {mid_t: 3}})
                _ecrire(os.path.join(dos_t, "2026-10-01.json"), {
                    "competitions": {lg_t: {"matches": [{
                        "match_id": f"fm-{mid_t}", "fm_id": mid_t, "finished": True, "date": "2026-10-01",
                        "date_utc": "2026-10-01T18:00Z", "venue": "",
                        "home_team": {"id": "fm-517894" if lg_t == "egy" else "fm-1896044", "score": 2, "shirt_color": "#112233"},
                        "away_team": {"id": "fm-999", "score": 0, "shirt_color": "#ffffff"},
                        "stats": {"all": [{"key": "attempts", "home": 12, "away": 5}]},
                        "players": {"fm-297554": {"team": "home", "minutes": 90, "starter": True, "pos": "GOALKEEPER", "rating": 7.4,
                                                  "stats": {"saves": 3, "goals_conceded": 0, "clean_sheet": 1}}},
                    }]}}
                })
            # Ancienne fiche FotMob avec wikidata pour tester la conservation et palmares_effectifs sans collision
            _ecrire(os.path.join(base, "fm-517894.json"), {
                "id": "fm-517894", "fm_id": "517894", "nom": "Pyramids FC", "ligue": "egy",
                "wikidata": {"qid": "Q9002"},
                "championnat_hist": [{"ligue": "egy", "nom": "Premier League", "saisons": [["2025-26", 1, 18, 79]]}],
            })
            _ecrire(os.path.join(tmp, "championnats", "historique", "egy.json"), {
                "ligue": "egy", "nom": "Premier League",
                "saisons": {"2025-26": {"source": "FotMob", "statut": "ok", "rows": [{"rang": 1, "club": "Pyramids FC", "fm_id": "517894", "pts": 79}]}},
            })
            _ecrire(os.path.join(tmp, "championnats", "historique", "fl1.json"), {
                "ligue": "fl1", "nom": "Ligue 1",
                "saisons": {"2025-26": {"source": "ESPN", "statut": "ok", "rows": [{"rang": 1, "club": "Club ESPN 517894", "espn_id": "517894", "pts": 80}]}},
            })

            ligues._get = lambda url: ({"clubs": []}, "ok")
            run_ligues._CLUBS["egy"] = {
                "fm-517894": {"team_id": "fm-517894", "team": "Pyramids FC", "short_name": "Pyramids", "logo": "https://fm/517894.png",
                              "rank": 1, "points": 30, "played": 10, "won": 10, "drawn": 0, "lost": 0, "gf": 23, "ga": 4, "gd": "+19"},
            }
            run_ligues._CLUBS["ofcpl"] = {
                "1896044": {"team_id": "fm-1896044", "team": "Bula FC", "short_name": "Bula", "logo": "https://fm/1896044.png",
                            "rank": 1, "points": 9, "played": 3, "won": 3, "drawn": 0, "lost": 0, "gf": 6, "ga": 1, "gd": "+5"},
            }
            run_ligues.matchs_saison = lambda lg, an: [{
                "id": "fm-7001" if lg == "egy" else "fm-7002",
                "fm_id": "7001" if lg == "egy" else "7002",
                "home": "517894" if lg == "egy" else "1896044",
                "away": "999",
                "date_utc": "2026-10-01T18:00Z",
                "score": (2, 0),
            }]
            ligues.effectif = lambda lg, cid: {
                "297554": {"id": "fm-297554", "displayName": "Ahmed El Shenawy", "lastName": "El Shenawy",
                           "position": {"name": "Goalkeeper"}, "jersey": "1", "age": 35, "dateOfBirth": "1991-05-14",
                           "citizenship": "Egypt", "citizenshipCountry": {"abbreviation": "EGY"},
                           "headshot": {"href": "https://images.fotmob.com/image_resources/playerimages/297554.png"}},
            }
            fotmob_ligues.meta_equipe = lambda cid: {
                "517894": {"coach": "Rhulani Mokwena", "country": "EGY", "stade": "30 June Air Defence Stadium"},
                "1896044": {"coach": "Coach Fiji", "country": "FJI", "stade": "HFC Bank Stadium"},
            }.get(str(cid).removeprefix("fm-"), {})

            res_c = construire(tmp, ["egy", "ofcpl"], avec_effectifs=True, avec_encyclo=False)
            assert res_c["clubs"] == 2, res_c
            f_pyr = _lire(os.path.join(base, "fm-517894.json"))
            f_espn = _lire(os.path.join(base, "espn-517894.json"))
            f_bula = _lire(os.path.join(base, "fm-1896044.json"))
            assert f_pyr and f_pyr["id"] == "fm-517894" and f_pyr["fm_id"] == "517894" and "espn_id" not in f_pyr, f_pyr
            assert f_pyr["fm_entraineur"] == "Rhulani Mokwena"
            assert f_pyr["stade"] == {"nom": "30 June Air Defence Stadium", "source": "FotMob"}
            assert f_pyr["rang"][0]["source"] == "FotMob"
            assert f_pyr["saison"]["matchs"][0]["match_id"] == "fm-7001" and f_pyr["saison"]["matchs"][0]["journee"] == "J 3"
            assert f_pyr["effectif"][0]["id"] == "fm-297554" and f_pyr["effectif"][0]["joue"] is True
            assert f_espn and f_espn["espn_id"] == "517894" and "fm_id" not in f_espn
            assert f_bula["code_pays"] == "FIJ" and f_bula["drapeau"] == "fj", f_bula

            # `palmares_effectifs` avec `fm-517894` et `espn-517894` sans collision
            f_pyr["effectif"][0]["wd"] = {"qid": "Q22", "carriere": [{"club": "Club ESPN", "qid": "Q9001", "debut": 2025, "fin": 2026},
                                                                     {"club": "Club du monde", "qid": "Q9003", "debut": 2024, "fin": 2025}]}
            _ecrire(os.path.join(base, "fm-517894.json"), f_pyr)
            # club d'une compétition internationale créé sans fiche existante (internationales/fiches/clubs/) : relie le palmarès par son élément
            _ecrire(os.path.join(tmp, "internationales", "fiches", "clubs", "concacaf-abc.json"), {"id": "concacaf-abc", "nom": "Club du monde", "wikidata": {"qid": "Q9003"}})
            _ecrire(os.path.join(tmp, "internationales", "fiches", "clubs", "concacaf-def.json"), {"id": "concacaf-def", "nom": "Sans élément", "wikidata": {"qid": None}})
            palm_res = palmares_effectifs(tmp, base, 2026)
            assert palm_res["joueurs"] == 2 and palm_res["titres"] == 2, palm_res
            f_pyr2 = _lire(os.path.join(base, "fm-517894.json"))
            f_espn2 = _lire(os.path.join(base, "espn-517894.json"))
            assert f_pyr2["effectif"][0]["palm"]["fiches"]["Q9001"] == "espn-517894", f_pyr2["effectif"][0]
            assert f_pyr2["effectif"][0]["palm"]["fiches"].get("Q9003") == "concacaf-abc", f_pyr2["effectif"][0]["palm"]
            assert f_espn2["effectif"][0]["palm"]["fiches"]["Q9002"] == "fm-517894", f_espn2["effectif"][0]
    finally:
        ligues._get = ancien_get
        ligues.effectif = ancien_eff
        fotmob_ligues.meta_equipe = ancien_meta
        run_ligues.matchs_saison = ancien_ms
        run_ligues._CLUBS.clear()
        run_ligues._CLUBS.update(ancien_clubs)
    print("[OK] fiches_ligues : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Fiches de club et de joueur des championnats")
    ap.add_argument("--donnees", default="../donnees-football")
    ap.add_argument("--ligues", default=",".join(ligues.LIGUES))
    ap.add_argument("--coupes", help="dossier coupes-europe (pour clubs/<id>.json)")
    ap.add_argument("--sans-effectifs", action="store_true")
    ap.add_argument("--sans-encyclo", action="store_true", help="ni Wikidata / Wikipédia ni historique européen")
    ap.add_argument("--restaurer-encyclo", help="référence git dans --donnees pour restaurer wikidata/wd/wp manquants")
    ap.add_argument("--budget-historique", type=float, default=8, help="minutes au plus pour l'historique européen (reprenable)")
    ap.add_argument("--budget-joueurs", type=float, default=4, help="minutes au plus, par championnat, pour les photos et extraits des joueurs")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
        sys.exit(0)
    construire(a.donnees, a.ligues.split(","), not a.sans_effectifs, not a.sans_encyclo, a.budget_historique * 60, a.budget_joueurs * 60,
               coupes=a.coupes, restaurer_encyclo=a.restaurer_encyclo)
