#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Transfermarkt (matchs, clubs et records historiques par compétition).

Exploite les tables de `transfermarkt-datasets` (`games.csv.gz`, `game_events.csv.gz`, `game_lineups.csv.gz`,
`appearances.csv.gz`, `clubs.csv.gz`, `players.csv.gz`, `player_valuations.csv.gz`) via `transfermarkt.table(...)` :
1. **Records historiques** (`championnats/transfermarkt/records/<comp>.json` + `index.json`) : top 20 buteurs, passeurs,
   apparitions et top 5 affluences depuis 2012-13, avec période explicite ;
2. **Clubs rapprochés et valorisation d'effectif** (`championnats/transfermarkt/clubs.json`) : rapprochement par preuve
   (majorité des joueurs reliés partageant le même `current_club_id`, candidat unique ; jamais par le nom seul) +
   valeur totale de l'effectif + entraîneur (`coach_name`) en repli pour la fiche club uniquement ;
3. **Complément des matchs** (`championnats/transfermarkt/matchs/<comp>-<saison>.json`) : rapprochement strict par
   date (±1 j) + deux clubs rapprochés + score identique (candidat unique) -> arbitre, affluence, formations, valeur
   marchande comparée des XI titulaires (`valeur_xi`), et compléments optionnels pour les matchs en flux réduit.
   Jamais d'entraîneur sur les matchs (décision du propriétaire du 12/12/2026).

    python transfermarkt_matchs.py --test
    python transfermarkt_matchs.py --donnees /tmp/donnees --coupes . [--forcer]
"""
import argparse
import bisect
import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import transfermarkt

COMP_VERS_TM: Dict[str, str] = {
    "fl1": "FR1", "fl2": "FR2", "pl": "GB1", "liga": "ES1", "sa": "IT1", "bl": "L1",
    "por": "PO1", "ned": "NL1", "bel": "BE1", "tur": "TR1", "aut": "A1", "gre": "GR1", "nor": "NO1",
    "den": "DK1", "cze": "TS1", "pol": "PL1", "sui": "C1",   # 15/12/2026 ; Chypre absente du jeu de données (aucun code ZYP1)
    "ucl": "CL", "uel": "EL", "uecl": "UCOL",
    "cdm": "FIWC", "euro": "EURO", "copa": "COPA", "can": "AFCN", "acup": "AFAC",
    "cdmc": "KLUB", "tdc": "FRCH",
}
TM_VERS_COMP: Dict[str, str] = {v: k for k, v in COMP_VERS_TM.items()}
SEUIL_JOUEURS_CLUB = 5
PART_MIN_CLUB = 0.60


def _entier(v: Any) -> Optional[int]:
    if v in (None, ""):
        return None
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def _lire_json(chemin: str) -> Dict[str, Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _ecrire(chemin: str, obj: Any) -> bool:
    return transfermarkt._ecrire(chemin, obj)


def _libelle_saison_tm(s: str) -> str:
    """« 2012 » -> « 2012-13 » ; « 2025 » -> « 2025-26 »."""
    try:
        a = int(str(s)[:4])
        return f"{a}-{(a + 1) % 100:02d}"
    except ValueError:
        return str(s)


# ------------------------------------------------------------------------------
# A. Records historiques par compétition (depuis 2012-13)
# ------------------------------------------------------------------------------
def construire_records(appearances: Iterable[Dict[str, str]], games: Iterable[Dict[str, str]],
                       tm_joueurs: Dict[str, Dict[str, str]], source: str, version: str,
                       fige: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """Agrège `appearances` et `games` par compétition suivie -> top 20 buteurs/passeurs/apparitions et top 5 affluences."""
    stats_j: Dict[str, Dict[str, List[Any]]] = defaultdict(dict)
    noms_app: Dict[str, str] = {}
    dates_app: Dict[str, List[str]] = defaultdict(list)

    for a in appearances:
        comp = TM_VERS_COMP.get(a.get("competition_id") or "")
        pid = str(a.get("player_id") or "")
        if not comp or not pid:
            continue
        if a.get("player_name") and pid not in noms_app:
            noms_app[pid] = a["player_name"]
        d = (a.get("date") or "")[:10]
        if d:
            if comp not in dates_app:
                dates_app[comp] = [d, d]
            else:
                if d < dates_app[comp][0]:
                    dates_app[comp][0] = d
                if d > dates_app[comp][1]:
                    dates_app[comp][1] = d
        cur = stats_j[comp].get(pid)
        if cur is None:
            cur = [0, 0, 0, 0]   # buts, passes, matchs, minutes
            stats_j[comp][pid] = cur
        cur[0] += _entier(a.get("goals")) or 0
        cur[1] += _entier(a.get("assists")) or 0
        cur[2] += 1
        cur[3] += _entier(a.get("minutes_played")) or 0

    meta_g: Dict[str, Dict[str, Any]] = {}
    aff_g: Dict[str, List[Tuple[int, List[Any]]]] = defaultdict(list)
    for g in games:
        comp = TM_VERS_COMP.get(g.get("competition_id") or "")
        if not comp:
            continue
        m = meta_g.setdefault(comp, {"matchs": 0, "saisons": set(), "min_d": None, "max_d": None})
        m["matchs"] += 1
        if g.get("season"):
            m["saisons"].add(str(g["season"]))
        d = (g.get("date") or "")[:10]
        if d:
            if not m["min_d"] or d < m["min_d"]:
                m["min_d"] = d
            if not m["max_d"] or d > m["max_d"]:
                m["max_d"] = d
        att = _entier(g.get("attendance"))
        hg, ag = _entier(g.get("home_club_goals")), _entier(g.get("away_club_goals"))
        if att and att > 0 and d and g.get("home_club_name") and g.get("away_club_name"):
            score = f"{hg}-{ag}" if hg is not None and ag is not None else ""
            aff_g[comp].append((att, [d, g["home_club_name"], g["away_club_name"], score, g.get("stadium") or "", att]))

    out: Dict[str, Dict[str, Any]] = {}
    for comp in sorted(set(stats_j) | set(meta_g)):
        pj = stats_j.get(comp, {})

        def nom_de(pid: str) -> str:
            return (tm_joueurs.get(pid) or {}).get("name") or noms_app.get(pid) or pid

        buteurs = [[pid, nom_de(pid), v[0], v[2], v[3]]
                   for pid, v in pj.items() if v[0] > 0]
        buteurs.sort(key=lambda r: (-r[2], -r[3], r[4], r[1]))

        passeurs = [[pid, nom_de(pid), v[1], v[2], v[3]]
                    for pid, v in pj.items() if v[1] > 0]
        passeurs.sort(key=lambda r: (-r[2], -r[3], r[4], r[1]))

        apparitions = [[pid, nom_de(pid), v[2], v[3]]
                       for pid, v in pj.items() if v[2] > 0]
        apparitions.sort(key=lambda r: (-r[2], -r[3], r[1]))

        mg = meta_g.get(comp) or {}
        saisons = sorted(mg.get("saisons") or ())
        if saisons:
            deb = _libelle_saison_tm(saisons[0])
            fin = _libelle_saison_tm(saisons[-1])
        else:
            ds = dates_app.get(comp)
            deb = transfermarkt.saison_de(ds[0]) if ds else ""
            fin = transfermarkt.saison_de(ds[1]) if ds else ""

        affs = [row for _, row in sorted(aff_g.get(comp, []), key=lambda x: (-x[0], x[1][0]))[:5]]
        rec: Dict[str, Any] = {
            "comp": comp,
            "tm_comp": COMP_VERS_TM[comp],
            "source": source,
            "version": version,
            "periode": {"debut": deb, "fin": fin, "matchs": mg.get("matchs", 0)},
            "buteurs": buteurs[:20],
            "passeurs": passeurs[:20],
            "apparitions": apparitions[:20],
        }
        if affs:
            rec["affluences"] = affs
        if fige:
            rec["fige"] = fige
        if rec["buteurs"] or rec["apparitions"]:
            out[comp] = rec
    return out


# ------------------------------------------------------------------------------
# B. Rapprochement strict des clubs & valeur d'effectif
# ------------------------------------------------------------------------------
def _collecter_fiches_clubs(donnees: str, coupes: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """{id_fiche: fiche} pour championnats (`espn-*`) et coupes UEFA (`<digits>`)."""
    out: Dict[str, Dict[str, Any]] = {}
    dc = os.path.join(donnees, "championnats", "clubs")
    for fn in sorted(os.listdir(dc)) if os.path.isdir(dc) else []:
        if fn.startswith("espn-") and fn.endswith(".json"):
            doc = _lire_json(os.path.join(dc, fn))
            if doc.get("id"):
                out[str(doc["id"])] = doc
    if coupes:
        du = os.path.join(coupes, "clubs")
        for fn in sorted(os.listdir(du)) if os.path.isdir(du) else []:
            if fn.endswith(".json") and fn[:-5].isdigit():
                doc = _lire_json(os.path.join(du, fn))
                if doc.get("id"):
                    out[str(doc["id"])] = doc
    return out


def relier_clubs(fiches: Dict[str, Dict[str, Any]], liens_joueurs: Dict[str, Dict[str, str]],
                 tm_joueurs: Dict[str, Dict[str, str]], tm_clubs: Dict[str, Dict[str, str]],
                 valeurs_courantes: Dict[str, Tuple[str, int]]) -> Dict[str, Dict[str, Any]]:
    """Rapproche chaque club par la majorité prouvée de ses joueurs reliés (`current_club_id`)."""
    q_map = liens_joueurs.get("q") or {}
    j_map = liens_joueurs.get("j") or {}
    out: Dict[str, Dict[str, Any]] = {}

    for fid, f in sorted(fiches.items()):
        eff = f.get("effectif") or []
        votes: Counter = Counter()
        val_sum = 0
        val_n = 0
        val_max_d = ""
        for e in eff:
            pid = str(e.get("id") or "")
            qid = ((e.get("wd") or {}).get("qid") or "")
            tid = (qid and q_map.get(qid)) or j_map.get(pid)
            if not tid:
                continue
            p_tm = tm_joueurs.get(tid) or {}
            cid_tm = str(p_tm.get("current_club_id") or "")
            if cid_tm:
                votes[cid_tm] += 1
            vc = valeurs_courantes.get(tid)
            if vc:
                d_vc, eur = vc
                val_sum += eur
                val_n += 1
                if d_vc > val_max_d:
                    val_max_d = d_vc

        tot_votes = sum(votes.values())
        if tot_votes < SEUIL_JOUEURS_CLUB:
            continue
        top_tm, top_n = votes.most_common(1)[0]
        if top_n / tot_votes < PART_MIN_CLUB:
            continue
        # vérifier l'absence d'ex aequo
        deux = votes.most_common(2)
        if len(deux) > 1 and deux[1][1] == top_n:
            continue

        c_tm = tm_clubs.get(top_tm) or {}
        bloc: Dict[str, Any] = {"tm_id": top_tm, "nb_preuves": top_n, "total_relies": tot_votes}
        if c_tm.get("url"):
            bloc["url"] = c_tm["url"]
        if c_tm.get("coach_name"):
            bloc["entraineur"] = c_tm["coach_name"]
        if val_n > 0:
            bloc["valeur"] = [val_sum, val_n, len(eff), val_max_d]
        out[fid] = bloc
    return out


# ------------------------------------------------------------------------------
# C. Rapprochement et complément des matchs
# ------------------------------------------------------------------------------
def _collecter_matchs_publies(donnees: str, coupes: Optional[str]) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """{cle '<comp>-<saison>': {match_id: match_simplifie}}."""
    par_cle: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)

    def enregistrer(cle: str, m: Dict[str, Any]) -> None:
        mid = str(m.get("match_id") or "")
        if not mid:
            return
        h, a = m.get("home_team") or {}, m.get("away_team") or {}
        if not h.get("id") or not a.get("id"):
            return
        evs = m.get("events") or []
        lu = m.get("lineups") or {}
        par_cle[cle][mid] = {
            "match_id": mid,
            "date": (m.get("date") or "")[:10],
            "home_id": str(h["id"]),
            "away_id": str(a["id"]),
            "home_score": h.get("score"),
            "away_score": a.get("score"),
            "finished": bool(m.get("finished")),
            "flux": m.get("flux") or "",
            "buts_incomplets": bool(m.get("buts_incomplets")),
            "sans_events": len(evs) == 0,
            "sans_compos": not (lu.get("home") or lu.get("away")),
            "attendance": m.get("attendance"),
        }

    # Championnats
    d_ch = os.path.join(donnees, "championnats")
    if os.path.isdir(d_ch):
        for lg in sorted(os.listdir(d_ch)):
            p_lg = os.path.join(d_ch, lg)
            if lg in ("clubs", "historique", "transfermarkt") or not os.path.isdir(p_lg):
                continue
            for sa in sorted(os.listdir(p_lg)):
                p_sa = os.path.join(p_lg, sa)
                if not os.path.isdir(p_sa):
                    continue
                for fn in sorted(os.listdir(p_sa)):
                    if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", fn):
                        doc = _lire_json(os.path.join(p_sa, fn))
                        for m in ((doc.get("competitions") or {}).get(lg) or {}).get("matches") or []:
                            enregistrer(f"{lg}-{sa}", m)

    # Coupes d'Europe (soirées)
    if coupes:
        d_s = os.path.join(coupes, "soirees")
        for fn in sorted(os.listdir(d_s)) if os.path.isdir(d_s) else []:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", fn):
                doc = _lire_json(os.path.join(d_s, fn))
                sa = transfermarkt.saison_de(fn[:10])
                for comp, bloc in (doc.get("competitions") or {}).items():
                    for m in (bloc or {}).get("matches") or []:
                        enregistrer(f"{comp}-{sa}", m)

    # Coupes nationales
    d_cn = os.path.join(donnees, "coupes")
    for cle_c in ("cdf", "tdc"):
        p_c = os.path.join(d_cn, cle_c)
        for ed in sorted(os.listdir(p_c)) if os.path.isdir(p_c) else []:
            p_ed = os.path.join(p_c, ed)
            if not os.path.isdir(p_ed):
                continue
            for fn in sorted(os.listdir(p_ed)):
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", fn):
                    doc = _lire_json(os.path.join(p_ed, fn))
                    for m in ((doc.get("competitions") or {}).get(cle_c) or {}).get("matches") or []:
                        enregistrer(f"{cle_c}-{ed}", m)
    return par_cle


def _jours_proches(d1: str, d2: str) -> bool:
    if not d1 or not d2:
        return False
    if d1 == d2:
        return True
    try:
        return abs((date.fromisoformat(d1[:10]) - date.fromisoformat(d2[:10])).days) <= 1
    except ValueError:
        return False


def relier_matchs(matchs_par_cle: Dict[str, Dict[str, Dict[str, Any]]],
                  clubs_tm: Dict[str, Dict[str, Any]],
                  games: Iterable[Dict[str, str]],
                  corr_uefa_espn: Optional[Dict[str, str]] = None) -> Tuple[Dict[str, Dict[str, Dict[str, Any]]], Dict[str, Dict[str, str]]]:
    """Rapproche les matchs publiés de `games.csv.gz` par date (±1 j) + deux clubs rapprochés + score, candidat unique."""
    corr_uefa_espn = corr_uefa_espn or {}

    def tm_club_de(cid: str) -> Optional[str]:
        c = clubs_tm.get(cid)
        if c:
            return c["tm_id"]
        if cid in corr_uefa_espn and corr_uefa_espn[cid] in clubs_tm:
            return clubs_tm[corr_uefa_espn[cid]]["tm_id"]
        return None

    par_paire: Dict[Tuple[str, str], List[Dict[str, str]]] = defaultdict(list)
    par_gid: Dict[str, Dict[str, str]] = {}
    for g in games:
        hid, aid = str(g.get("home_club_id") or ""), str(g.get("away_club_id") or "")
        gid = str(g.get("game_id") or "")
        if hid and aid and gid:
            par_paire[(hid, aid)].append(g)
            par_gid[gid] = g

    liens_par_cle: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    gids_utiles: Dict[str, Dict[str, str]] = {}
    for cle, ms in matchs_par_cle.items():
        for mid, m in ms.items():
            hd = tm_club_de(m["home_id"])
            ad = tm_club_de(m["away_id"])
            if not hd or not ad or not m["date"]:
                continue
            cands = []
            for g in par_paire.get((hd, ad), []):
                if not _jours_proches(m["date"], (g.get("date") or "")[:10]):
                    continue
                if m["finished"] and m["home_score"] is not None and m["away_score"] is not None:
                    gh, ga = _entier(g.get("home_club_goals")), _entier(g.get("away_club_goals"))
                    if gh is not None and ga is not None and (gh != m["home_score"] or ga != m["away_score"]):
                        continue
                cands.append(g)
            if len(cands) != 1:
                continue
            g = cands[0]
            gid = str(g["game_id"])
            gids_utiles[gid] = g
            ent: Dict[str, Any] = {"tm_game_id": gid, "_meta_match": m}
            if g.get("referee"):
                ent["arbitre"] = g["referee"]
            att = _entier(g.get("attendance"))
            if att and att > 0 and not m.get("attendance"):
                ent["affluence"] = att
            hf, af = (g.get("home_club_formation") or "").strip(), (g.get("away_club_formation") or "").strip()
            if hf or af:
                ent["formations"] = [hf, af]
            liens_par_cle[cle][mid] = ent
    return liens_par_cle, gids_utiles


def _valeur_a_date(hist: List[Tuple[str, int]], jour: str) -> Optional[int]:
    if not hist:
        return None
    idx = bisect.bisect_right(hist, (jour, 10**12)) - 1
    if idx < 0:
        return None
    return hist[idx][1]


def completer_matchs_details(liens_par_cle: Dict[str, Dict[str, Dict[str, Any]]],
                             gids_utiles: Dict[str, Dict[str, str]],
                             game_lineups: Optional[Iterable[Dict[str, str]]],
                             game_events: Optional[Iterable[Dict[str, str]]],
                             valuations_par_pid: Dict[str, List[Tuple[str, int]]],
                             tm_joueurs: Optional[Dict[str, Dict[str, str]]] = None) -> None:
    """Enrichit `liens_par_cle` avec `valeur_xi` et les éventuels `complement` pour matchs en flux réduit."""
    tm_joueurs = tm_joueurs or {}
    lineups_par_g: Dict[str, Dict[str, List[Dict[str, str]]]] = defaultdict(lambda: defaultdict(list))
    if game_lineups is not None:
        for row in game_lineups:
            gid = str(row.get("game_id") or "")
            if gid not in gids_utiles:
                continue
            cid = str(row.get("club_id") or "")
            lineups_par_g[gid][cid].append(row)

    events_par_g: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    if game_events is not None:
        # déterminer quels matchs en flux réduit ont besoin d'un complément événements
        besoin_ev = {
            ent["tm_game_id"]
            for ms in liens_par_cle.values()
            for ent in ms.values()
            if ent["_meta_match"].get("flux") == "reduit"
            and (ent["_meta_match"].get("buts_incomplets") or ent["_meta_match"].get("sans_events"))
        }
        for row in game_events:
            gid = str(row.get("game_id") or "")
            if gid in besoin_ev:
                events_par_g[gid].append(row)

    for ms in liens_par_cle.values():
        for mid, ent in list(ms.items()):
            m = ent.pop("_meta_match")
            gid = ent.pop("tm_game_id")
            g = gids_utiles[gid]
            hid, aid = str(g.get("home_club_id") or ""), str(g.get("away_club_id") or "")
            jour = (g.get("date") or "")[:10]
            lu_g = lineups_par_g.get(gid) or {}

            # Valeur marchande des XI titulaires
            t_dom = [r for r in lu_g.get(hid, []) if r.get("type") == "starting_lineup"]
            t_ext = [r for r in lu_g.get(aid, []) if r.get("type") == "starting_lineup"]
            v_dom, n_dom = 0, 0
            for r in t_dom:
                v = _valeur_a_date(valuations_par_pid.get(str(r.get("player_id") or ""), []), jour)
                if v is not None:
                    v_dom += v
                    n_dom += 1
            v_ext, n_ext = 0, 0
            for r in t_ext:
                v = _valeur_a_date(valuations_par_pid.get(str(r.get("player_id") or ""), []), jour)
                if v is not None:
                    v_ext += v
                    n_ext += 1
            if n_dom >= 9 and n_ext >= 9:
                ent["valeur_xi"] = [v_dom, v_ext, n_dom, n_ext]

            # Complément optionnel pour flux réduit incomplet
            if m.get("flux") == "reduit":
                comp: Dict[str, Any] = {}
                if (m.get("buts_incomplets") or m.get("sans_events")) and gid in events_par_g:
                    evs = []
                    for ev in sorted(events_par_g[gid], key=lambda x: (_entier(x.get("minute")) or 0)):
                        tp = (ev.get("type") or "").strip().lower()
                        t_fr = {"goals": "goal", "substitutions": "sub", "cards": "yellow_card"}.get(tp)
                        if not t_fr:
                            continue
                        if t_fr == "yellow_card" and "red" in (ev.get("description") or "").lower():
                            t_fr = "red_card"
                        pid_ev = str(ev.get("player_id") or "")
                        pnom = (tm_joueurs.get(pid_ev) or {}).get("name") or ev.get("player_name") or ev.get("description") or ""
                        evs.append({
                            "minute": _entier(ev.get("minute")) or 0,
                            "type": t_fr,
                            "team": "home" if str(ev.get("club_id") or "") == hid else "away",
                            "player": pnom,
                            "detail": ev.get("description") or "",
                        })
                    if evs:
                        comp["events"] = evs
                if m.get("sans_compos") and (t_dom or t_ext):
                    def fmt_lu(rows: List[Dict[str, str]]) -> List[Dict[str, Any]]:
                        return [{"name": r.get("player_name") or "", "number": r.get("number") or "", "pos": r.get("position") or ""}
                                for r in rows if r.get("player_name")]
                    comp["lineups"] = {"home": fmt_lu(t_dom), "away": fmt_lu(t_ext)}
                if comp:
                    comp["source"] = "Transfermarkt"
                    ent["complement"] = comp

            if not ent:
                del ms[mid]


# ------------------------------------------------------------------------------
# Orchestration
# ------------------------------------------------------------------------------
def mettre_a_jour(donnees: str, lire: Optional[Callable[[str], Optional[bytes]]] = None,
                  version: Optional[str] = None, source: Optional[str] = None, fige: Optional[str] = None,
                  coupes: Optional[str] = None, forcer: bool = False,
                  liens_joueurs: Optional[Dict[str, Dict[str, str]]] = None,
                  tm_joueurs: Optional[Dict[str, Dict[str, str]]] = None) -> Dict[str, Any]:
    """Met à jour `records/`, `clubs.json` et `matchs/` sous `championnats/transfermarkt/`."""
    base = os.path.join(donnees, transfermarkt.DOSSIER)
    etat_chemin = os.path.join(base, "etat_matchs.json")
    etat = _lire_json(etat_chemin)
    if version is None:
        version, meta = transfermarkt.version_distante(lire)
        source = source or transfermarkt.source_libelle(meta)
        fige = fige if fige is not None else meta.get("fige")
    if not version:
        return {"ecrit": False}
    source = source or transfermarkt.source_libelle({"source": source} if source else None)

    if liens_joueurs is None:
        liens_doc = _lire_json(os.path.join(base, "liens.json"))
        liens_joueurs = {"q": liens_doc.get("q") or {}, "j": liens_doc.get("j") or {}}
    if tm_joueurs is None:
        tp = transfermarkt.table("players", lire)
        if tp is None:
            return {"ecrit": False}
        tm_joueurs = {p["player_id"]: p for p in tp}

    games_list = list(transfermarkt.table("games", lire, optionnelle=True) or [])
    tm_clubs_list = list(transfermarkt.table("clubs", lire) or [])
    tm_clubs = {str(c["club_id"]): c for c in tm_clubs_list if c.get("club_id")}

    ecrit = False

    # 1. Records historiques (seulement si la version change ou forcé)
    if forcer or etat.get("version") != version:
        ta = transfermarkt.table("appearances", lire)
        if ta is not None:
            recs = construire_records(ta, games_list, tm_joueurs, source, version, fige=fige)
            rec_dir = os.path.join(base, "records")
            idx_rec = {}
            for comp, r in recs.items():
                ecrit |= _ecrire(os.path.join(rec_dir, f"{comp}.json"), r)
                idx_rec[comp] = r["periode"]
            ecrit |= _ecrire(os.path.join(rec_dir, "index.json"),
                             {"source": source, "version": version, **({"fige": fige} if fige else {}), "comps": idx_rec})
            print(f"[TM-MATCHS] records : {len(recs)} compétition(s)")

    # 2. Valuations nécessaires (joueurs des effectifs ou des compos de matchs)
    fiches = _collecter_fiches_clubs(donnees, coupes)
    q_map = liens_joueurs.get("q") or {}
    j_map = liens_joueurs.get("j") or {}
    ids_relies = set(q_map.values()) | set(j_map.values())

    # Lecture unique des valuations en streaming pour ne garder que l'historique des joueurs utiles
    # (effectifs + titulaires des matchs rapprochés)
    matchs_pub = _collecter_matchs_publies(donnees, coupes)
    corr_raw = _lire_json(os.path.join(donnees, "championnats", "clubs", "correspondances.json"))
    corr_uefa_espn = {str(v["uefa_id"]): f"espn-{k}" for k, v in corr_raw.items() if isinstance(v, dict) and v.get("uefa_id")}

    # On passe d'abord sur valuations pour les dernières valeurs d'effectifs, et on garde l'historique pour relier_matchs
    tv = transfermarkt.table("player_valuations", lire)
    val_hist_relies: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
    val_courantes: Dict[str, Tuple[str, int]] = {}
    if tv is not None:
        for v in tv:
            pid = str(v.get("player_id") or "")
            d = (v.get("date") or "")[:10]
            eur = _entier(v.get("market_value_in_eur"))
            if not pid or not d or eur is None:
                continue
            cur = val_courantes.get(pid)
            if cur is None or d > cur[0]:
                val_courantes[pid] = (d, eur)
            val_hist_relies[pid].append((d, eur))
    for hist in val_hist_relies.values():
        hist.sort()

    clubs_tm = relier_clubs(fiches, liens_joueurs, tm_joueurs, tm_clubs, val_courantes)
    clubs_doc: Dict[str, Any] = {"source": source, "version": version, "clubs": clubs_tm}
    if fige:
        clubs_doc["fige"] = fige
    ecrit |= _ecrire(os.path.join(base, "clubs.json"), clubs_doc)
    print(f"[TM-MATCHS] clubs : {len(clubs_tm)}/{len(fiches)} rapproché(s)")

    # 3. Complément des matchs
    liens_par_cle, gids_utiles = relier_matchs(matchs_pub, clubs_tm, games_list, corr_uefa_espn=corr_uefa_espn)
    if gids_utiles:
        t_lu = transfermarkt.table("game_lineups", lire, optionnelle=True)
        t_ev = transfermarkt.table("game_events", lire, optionnelle=True)
        completer_matchs_details(liens_par_cle, gids_utiles, t_lu, t_ev, val_hist_relies, tm_joueurs=tm_joueurs)
    else:
        for ms in liens_par_cle.values():
            for ent in ms.values():
                ent.pop("_meta_match", None)
                ent.pop("tm_game_id", None)

    nb_m = 0
    for cle, ms in sorted(liens_par_cle.items()):
        if not ms:
            continue
        nb_m += len(ms)
        doc_m: Dict[str, Any] = {"source": source, "version": version, "matchs": ms}
        if fige:
            doc_m["fige"] = fige
        ecrit |= _ecrire(os.path.join(base, "matchs", f"{cle}.json"), doc_m)
    print(f"[TM-MATCHS] matchs : {nb_m} rapproché(s)")

    _ecrire(etat_chemin, {"version": version, "clubs": len(clubs_tm), "matchs": nb_m,
                          "maj": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    return {"ecrit": ecrit, "clubs": len(clubs_tm), "matchs": nb_m}


def _test() -> None:
    import csv
    import gzip
    import io
    import tempfile

    fix_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "transfermarkt")
    assert os.path.isdir(fix_dir), f"fixtures absentes : {fix_dir}"

    def lire_fix(nom: str) -> Optional[bytes]:
        if nom == "version.json":
            return json.dumps({"version": "2026-12-01", "source": "Transfermarkt (fixture)", "fige": None}).encode()
        p = os.path.join(fix_dir, nom + ".csv")
        if not os.path.isfile(p):
            return None
        with open(p, "rb") as f:
            raw = f.read()
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
            gz.write(raw)
        return buf.getvalue()

    with tempfile.TemporaryDirectory() as tmp:
        # 2 fiches clubs avec >= 5 joueurs reliés chacun
        eff_dom = [{"id": f"espn-{i}", "nom": f"Dom {i}", "naissance": f"2000-01-0{i}", "wd": {"qid": f"QD{i}"}} for i in range(1, 7)]
        eff_ext = [{"id": f"espn-1{i}", "nom": f"Ext {i}", "naissance": f"1999-02-0{i}", "wd": {"qid": f"QE{i}"}} for i in range(1, 7)]
        _ecrire(os.path.join(tmp, "championnats", "clubs", "espn-160.json"), {"id": "espn-160", "nom": "PSG", "effectif": eff_dom})
        _ecrire(os.path.join(tmp, "championnats", "clubs", "espn-176.json"), {"id": "espn-176", "nom": "OM", "effectif": eff_ext})
        _ecrire(os.path.join(tmp, "championnats", "fl1", "2026-27", "2026-10-25.json"), {
            "competitions": {"fl1": {"matches": [
                {"match_id": "espn-9001", "date": "2026-10-25", "finished": True,
                 "home_team": {"id": "espn-160", "score": 3}, "away_team": {"id": "espn-176", "score": 0},
                 "events": [], "lineups": {}},
                {"match_id": "espn-9002", "date": "2026-10-26", "finished": True, "flux": "reduit", "buts_incomplets": True,
                 "home_team": {"id": "espn-176", "score": 1}, "away_team": {"id": "espn-160", "score": 1},
                 "events": [], "lineups": {}},
            ]}}
        })
        liens_j = {
            "q": {**{f"QD{i}": str(100 + i) for i in range(1, 7)}, **{f"QE{i}": str(200 + i) for i in range(1, 7)}},
            "j": {},
        }
        res = mettre_a_jour(tmp, lire=lire_fix, version="2026-12-01", source="Transfermarkt (fixture)",
                            forcer=True, liens_joueurs=liens_j)
        assert res["clubs"] == 2 and res["matchs"] == 2, res
        rec = _lire_json(os.path.join(tmp, "championnats", "transfermarkt", "records", "fl1.json"))
        assert rec["buteurs"][0][0] == "101" and rec["buteurs"][0][2] == 2, rec
        assert rec["passeurs"][0][0] == "102" and rec["affluences"][0][5] == 64000 and rec["affluences"][1][5] == 47926, rec
        cd = _lire_json(os.path.join(tmp, "championnats", "transfermarkt", "clubs.json"))["clubs"]
        assert cd["espn-160"]["tm_id"] == "583" and cd["espn-160"]["entraineur"] == "Luis Enrique"
        assert cd["espn-160"]["valeur"][0] == 60000000 and cd["espn-160"]["valeur"][1] == 6, cd["espn-160"]
        md = _lire_json(os.path.join(tmp, "championnats", "transfermarkt", "matchs", "fl1-2026-27.json"))["matchs"]
        assert md["espn-9001"]["arbitre"] == "François Letexier" and md["espn-9001"]["affluence"] == 47926
        assert md["espn-9001"]["formations"] == ["4-3-3", "4-2-3-1"]
        assert "valeur_xi" not in md["espn-9001"]  # moins de 9 titulaires dans la petite fixture
        assert md["espn-9002"]["complement"]["events"][0]["type"] == "goal"
        assert md["espn-9002"]["complement"]["events"][0]["player"] == "Ext Un"
        assert md["espn-9002"]["complement"]["source"] == "Transfermarkt"

        # Vérifier valeur_xi quand >= 9 titulaires par équipe
        lu_rows = ([{"game_id": "5001", "player_id": str(100 + i), "club_id": "583", "type": "starting_lineup", "player_name": f"D{i}"}
                    for i in range(1, 12)] +
                   [{"game_id": "5001", "player_id": str(200 + i), "club_id": "244", "type": "starting_lineup", "player_name": f"E{i}"}
                    for i in range(1, 12)])
        vals = {str(100 + i): [("2026-06-01", 10_000_000)] for i in range(1, 12)}
        vals.update({str(200 + i): [("2026-06-01", 5_000_000)] for i in range(1, 12)})
        liens_test = {"fl1-2026-27": {"espn-9001": {"tm_game_id": "5001", "_meta_match": {"flux": ""}}}}
        completer_matchs_details(liens_test, {"5001": {"game_id": "5001", "home_club_id": "583", "away_club_id": "244", "date": "2026-10-25"}},
                                 lu_rows, [], vals)
        assert liens_test["fl1-2026-27"]["espn-9001"]["valeur_xi"] == [110_000_000, 55_000_000, 11, 11], liens_test
    print("[OK] transfermarkt_matchs : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Transfermarkt : records, clubs et compléments de matchs")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--donnees", help="dossier du dépôt de données")
    ap.add_argument("--coupes", help="dossier coupes-europe")
    ap.add_argument("--forcer", action="store_true")
    a = ap.parse_args()
    if a.test or not a.donnees:
        _test()
    else:
        print(mettre_a_jour(a.donnees, coupes=a.coupes, forcer=a.forcer))
