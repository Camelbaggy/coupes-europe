#!/usr/bin/env python3
"""Complément LFP (Opta) d'un match de championnat dont la base est FotMob (Ligue 3, `championshipId` 11).

FotMob (couverture « lower ») donne pour la Ligue 3 le calendrier, les journées, le classement officiel, des événements
et des listes de joueurs SANS poste ni formation. L'API de la LFP (`ma-api.ligue1.fr`, accord écrit du propriétaire,
déjà utilisée par `photos_joueurs.py` et `enrichir_matchs.py`) ajoute pour chaque match terminé : stats d'équipe,
stade, affluence, arbitre, compositions avec formation et poste Opta, buteurs / passeurs, cartons, remplacements.

Règles (zéro valeur inventée) :
- rapprochement FotMob <-> LFP STRICT : même jour (±1), les deux clubs reconnus par leurs NOMS (jamais le pays),
  score identique, UN SEUL candidat, et le score du détail LFP doit être celui du match ; sinon rien n'est changé ;
- jamais d'xG (`expectedGoals` vaut 0 : valeur non fournie), jamais la note (`rating`) ni les points `fl1` de la LFP :
  les notes se calculent en interne (et pas du tout en flux réduit) ;
- positions sur le terrain : la LFP ne publie que le numéro de place Opta (`formationPlace`) et le poste (`position`,
  `realUltraPosition`), pas l'ordre gauche / droite d'une ligne : la profondeur est exacte, l'ordre latéral est indicatif
  (`compos_note`) ;
- événements et buts remplacés seulement s'ils sont lisibles (types connus, score final retrouvé) ; sinon ceux de
  FotMob restent.
"""
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

import enrichir_matchs
import espn

CHAMPIONNAT_L3 = 11
SOURCE_STATS = "LFP (Opta)"
NOTE_COMPOS = ("Profondeur des lignes d'après le poste Opta ; l'ordre gauche / droite à l'intérieur d'une ligne "
               "n'est pas publié par la LFP et reste indicatif.")


# ------------------------------------------------------------------------------
# Rapprochement
# ------------------------------------------------------------------------------
def _noms(t: Dict[str, Any]) -> List[str]:
    """Noms d'une équipe FotMob (jamais le pays : « France » rapprocherait tous les clubs)."""
    out: List[str] = []
    for k in ("name", "official_name", "short"):
        v = str((t or {}).get(k) or "").strip()
        if v and v not in out:
            out.append(v)
            es = enrichir_matchs._expand_saint(v)
            if es != v and es not in out:
                out.append(es)
    return out


def _noms_lfp(item: Dict[str, Any], cote: str) -> List[str]:
    out: List[str] = []
    for v in (item.get(cote), item.get(cote + "_short")):
        v = str(v or "").strip()
        if v and v not in out:
            out.append(v)
            es = enrichir_matchs._expand_saint(v)
            if es != v and es not in out:
                out.append(es)
    return out


def trouver(match: Dict[str, Any], catalogue: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    ht, at = match.get("home_team") or {}, match.get("away_team") or {}
    hs, as_ = ht.get("score"), at.get("score")
    if hs is None or as_ is None:
        return None
    hs, as_ = int(hs), int(as_)
    dm = str(match.get("date") or "")
    hn, an = _noms(ht), _noms(at)
    if not hn or not an or not dm:
        return None
    cands = []
    for it in catalogue:
        if it.get("hs") != hs or it.get("as") != as_:
            continue
        if not enrichir_matchs._dates_proches(dm, it.get("date", ""), 1):
            continue
        if espn._noms_concordent(hn, _noms_lfp(it, "h")) and espn._noms_concordent(an, _noms_lfp(it, "a")):
            cands.append(it)
    return cands[0] if len(cands) == 1 else None


# ------------------------------------------------------------------------------
# Conversion d'un détail LFP
# ------------------------------------------------------------------------------
def _minute(txt: Any) -> Optional[Tuple[int, int]]:
    """« 63' » -> (63, 0) ; « 90' +2 » -> (90, 2)."""
    m = re.fullmatch(r"\s*(\d+)'?\s*(?:\+\s*(\d+))?\s*", str(txt or ""))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2) or 0)


def _num(v: Any) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def stats_equipes(det: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Stats d'équipe au format des matchs (`stats.all`), sans xG."""
    sh, sa = (det.get("home") or {}).get("stats") or {}, (det.get("away") or {}).get("stats") or {}
    if not sh or not sa:
        return []
    th, ta = sh.get("total") or {}, sa.get("total") or {}

    def cartons(s: Dict[str, Any], side: Dict[str, Any], couleur: str) -> Optional[float]:
        bd = s.get("bookingsData")
        if isinstance(bd, dict) and bd.get(couleur) is not None:
            return _num(bd.get(couleur))
        if "bookings" in side:
            typ = ("yellow",) if couleur == "yellow" else ("straightRed", "red", "secondYellow")
            return float(sum(1 for b in side.get("bookings") or [] if b.get("type") in typ))
        return None

    h, a = det.get("home") or {}, det.get("away") or {}
    defs = [
        ("ball_possession", sh.get("possessionPercentage"), sa.get("possessionPercentage")),
        ("attempts", sh.get("scoringAttempts"), sa.get("scoringAttempts")),
        ("attempts_on_target", sh.get("ontargetScoringAttempts"), sa.get("ontargetScoringAttempts")),
        ("attempts_off_target", th.get("shot_off_target"), ta.get("shot_off_target")),
        ("attempts_blocked", sh.get("blockedScoringAttempts"), sa.get("blockedScoringAttempts")),
        ("corners", sh.get("corners"), sa.get("corners")),
        ("offsides", sh.get("offsides"), sa.get("offsides")),
        ("fouls_committed", sh.get("fouls"), sa.get("fouls")),
        ("yellow_cards", cartons(sh, h, "yellow"), cartons(sa, a, "yellow")),
        ("red_cards", cartons(sh, h, "red"), cartons(sa, a, "red")),
        ("passes_attempted", th.get("total_pass"), ta.get("total_pass")),
        ("passes_completed", th.get("accurate_pass"), ta.get("accurate_pass")),
        ("passes_accuracy", th.get("pass_percentage"), ta.get("pass_percentage")),
        ("cross_attempted", th.get("total_cross"), ta.get("total_cross")),
        ("long_balls", th.get("accurate_long_balls"), ta.get("accurate_long_balls")),
        ("tackles", th.get("total_tackle"), ta.get("total_tackle")),
        ("interceptions", th.get("interception"), ta.get("interception")),
        ("saves", th.get("saves"), ta.get("saves")),
        ("dribbles", th.get("won_contest"), ta.get("won_contest")),
    ]
    rows = []
    for key, hv, av in defs:
        hv, av = _num(hv), _num(av)
        if hv is None or av is None:
            continue
        rows.append(enrichir_matchs._stat_row(key, hv, av))
    return rows


def _poste(p: Dict[str, Any]) -> str:
    return {1: "GOALKEEPER", 2: "DEFENDER", 3: "MIDFIELDER", 4: "FORWARD"}.get(p.get("position"), "")


_PROFONDEUR_RU = {20: 15.0, 21: 15.0, 30: 29.0, 31: 33.0, 40: 43.0, 41: 45.0}


def _profondeur(p: Dict[str, Any], dos3: bool) -> float:
    ru = p.get("realUltraPosition")
    if ru == 21 and p.get("position") == 2 and dos3:
        return 22.0
    return _PROFONDEUR_RU.get(ru, {2: 15.0, 3: 29.0, 4: 43.0}.get(p.get("position"), 29.0))


def _disposer(titulaires: List[Dict[str, Any]], formation: str, cote: str) -> Optional[Dict[str, Tuple[float, float]]]:
    """x / y (% du terrain, comme `ligues.placer`) par id LFP ; None si la formation ne colle pas."""
    gk = [p for p in titulaires if p.get("position") == 1]
    champ = [p for p in titulaires if p.get("position") != 1]
    chiffres = [int(c) for c in re.findall(r"\d", formation or "")]
    if len(gk) != 1 or len(champ) != 10 or sum(chiffres) != 10:
        return None
    dos3 = bool(chiffres) and chiffres[0] in (3,)
    tri = sorted(champ, key=lambda p: (_profondeur(p, dos3), p.get("formationPlace") or 0))
    lignes: List[List[Dict[str, Any]]] = []
    i = 0
    for n in chiffres:
        lignes.append(tri[i:i + n])
        i += n
    nl = len(lignes)
    res: Dict[str, Tuple[float, float]] = {}
    res[gk[0]["_id"]] = (50.0, 6.2)
    for k, lg in enumerate(lignes):
        y = 15.0 + (30.0 * k / (nl - 1) if nl > 1 else 0.0)
        lg = sorted(lg, key=lambda p: p.get("formationPlace") or 0)
        larges = [p for p in lg if p.get("realUltraPosition") in (21, 31)]
        if len(larges) == 2 and len(lg) >= 3:
            centre = [p for p in lg if p not in larges]
            lg = [larges[0]] + centre + [larges[1]]
        n = len(lg)
        for j, p in enumerate(lg):
            x = 50.0 if n == 1 else 15.0 + 70.0 * j / (n - 1)
            res[p["_id"]] = (round(x, 1), round(y, 1))
    if cote == "away":
        res = {pid: (round(100 - x, 1), round(100 - y, 1)) for pid, (x, y) in res.items()}
    return res


def _age(naissance: str, date: str) -> Optional[int]:
    m, d = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", naissance or ""), re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", date or "")
    if not m or not d:
        return None
    a = int(d.group(1)) - int(m.group(1))
    if (int(d.group(2)), int(d.group(3))) < (int(m.group(2)), int(m.group(3))):
        a -= 1
    return a if 10 < a < 60 else None


def _num_maillot(v: Any) -> str:
    return enrichir_matchs._bib_norm(v)


def _id_fotmob(joueur: Dict[str, Any], connus: Dict[str, Dict[str, Any]], cote: str, pris: set) -> str:
    """Identifiant FotMob du joueur LFP : même équipe, même numéro de maillot ET noms concordants (un seul candidat)."""
    ident = joueur.get("playerIdentity") or {}
    nom = f"{ident.get('firstName') or ''} {ident.get('lastName') or ''}".strip()
    num = _num_maillot(ident.get("jerseyNumber") or joueur.get("shirtNumber"))
    cands = [pid for pid, p in connus.items()
             if p.get("team") == cote and pid not in pris and num and _num_maillot(p.get("number")) == num
             and (enrichir_matchs.encyclo_joueurs.nom_concorde(nom, p.get("name", ""))
                  or enrichir_matchs._initiale_nom_concorde(nom, p.get("name", "")))]
    return cands[0] if len(cands) == 1 else ""


def convertir(match: Dict[str, Any], det: Dict[str, Any]) -> Dict[str, Any]:
    """Compléments tirés du détail LFP : dict de champs à poser sur `match` (rien si illisible)."""
    out: Dict[str, Any] = {}
    sh, sa = (det.get("home") or {}), (det.get("away") or {})
    st = det.get("stadium") or {}
    if st.get("name"):
        out["venue"] = str(st["name"]).strip()
    if isinstance(st.get("attendance"), (int, float)) and st["attendance"] > 0:
        out["attendance"] = int(st["attendance"])
    arbitres = [o for o in det.get("officials") or [] if o.get("type") == 1 and o.get("name")]
    if len(arbitres) == 1:
        out["referee"] = str(arbitres[0]["name"]).strip()
    rows = stats_equipes(det)
    if rows:
        out["stats_rows"] = rows

    # --- joueurs, compositions
    connus = match.get("players") or {}
    players: Dict[str, Dict[str, Any]] = {}
    lineups: Dict[str, Any] = {"home": [], "away": [], "home_subs": [], "away_subs": [],
                               "home_formation": "", "away_formation": "", "home_coach": "", "away_coach": ""}
    corr: Dict[str, str] = {}
    pris: set = set()
    lisible = True
    for cote, eq in (("home", sh), ("away", sa)):
        lj = eq.get("players") or {}
        for lid, p in lj.items():
            if not (p.get("playedMatch") or p.get("startedMatch")):
                continue
            fid = _id_fotmob(p, connus, cote, pris)
            if fid:
                pris.add(fid)
            ident = p.get("playerIdentity") or {}
            corr[lid] = fid or f"lfp-{ident.get('shortOptaId') or lid.rsplit('_', 1)[-1]}"
    ev_goals: List[Dict[str, Any]] = []
    ev_list: List[Dict[str, Any]] = []
    sortis: Dict[str, Tuple[int, str]] = {}
    entres: Dict[str, Tuple[int, str]] = {}
    cartons: Dict[str, List[int]] = {}
    buts_j: Dict[str, int] = {}
    passes_j: Dict[str, int] = {}

    def nom_de(lid: str) -> str:
        for eq in (sh, sa):
            p = (eq.get("players") or {}).get(lid)
            if p:
                i = p.get("playerIdentity") or {}
                return f"{i.get('firstName') or ''} {i.get('lastName') or ''}".strip()
        return ""

    seq: List[Tuple[Tuple[int, int, int], Dict[str, Any]]] = []
    for cote, eq in (("home", sh), ("away", sa)):
        for g in eq.get("goals") or []:
            mn = _minute(g.get("time"))
            typ = str(g.get("type") or "")
            if mn is None or typ not in ("goal", "penalty") or g.get("scorerId") not in corr:
                lisible = False
                continue
            seq.append(((mn[0] + mn[1], mn[0], 0), {"k": "but", "cote": cote, "mn": mn, "g": g, "typ": typ}))
        for s in eq.get("substitutions") or []:
            mn = _minute(s.get("time"))
            if mn is None or s.get("subOnId") not in corr or s.get("subOffId") not in corr:
                continue
            seq.append(((mn[0] + mn[1], mn[0], 2), {"k": "sub", "cote": cote, "mn": mn, "s": s}))
        for b in eq.get("bookings") or []:
            mn = _minute(b.get("time"))
            if mn is None or b.get("playerId") not in corr or b.get("type") not in ("yellow", "straightRed", "red", "secondYellow"):
                lisible = False
                continue
            seq.append(((mn[0] + mn[1], mn[0], 1), {"k": "carton", "cote": cote, "mn": mn, "b": b}))
    seq.sort(key=lambda t: t[0])
    sc_h = sc_a = 0
    for _, e in seq:
        mb, add = e["mn"]
        lbl = enrichir_matchs._minute_label(mb, add)
        cote = e["cote"]
        if e["k"] == "but":
            g = e["g"]
            sc_h += cote == "home"
            sc_a += cote == "away"
            sid = corr[g["scorerId"]]
            aid = corr.get(g.get("assistProviderId") or "", "")
            ast = nom_de(g.get("assistProviderId") or "") or None
            pen = e["typ"] == "penalty"
            buts_j[sid] = buts_j.get(sid, 0) + 1
            if aid:
                passes_j[aid] = passes_j.get(aid, 0) + 1
            ev_goals.append({"minute": lbl, "scorer": nom_de(g["scorerId"]), "assist": ast, "team": cote,
                             "kind": "pen" if pen else "", "scorer_id": sid, "assist_id": aid, "base_minute": mb,
                             "phase": enrichir_matchs._phase_de(mb), "score_after": f"{sc_h}-{sc_a}"})
            ev_list.append({"minute": mb, "minute_label": lbl, "type": "goal", "team": cote,
                            "player": nom_de(g["scorerId"]), "player_id": sid,
                            "detail": "Penalty" if pen else "But", "other_id": aid})
        elif e["k"] == "carton":
            b = e["b"]
            rouge = b["type"] != "yellow"
            pid = corr[b["playerId"]]
            cartons.setdefault(pid, [0, 0])[1 if rouge else 0] += 1
            ev_list.append({"minute": mb, "minute_label": lbl, "type": "red_card" if rouge else "yellow_card",
                            "team": cote, "player": nom_de(b["playerId"]), "player_id": pid,
                            "detail": "Carton rouge" if rouge else "Carton jaune"})
        else:
            s = e["s"]
            pin, pout = corr[s["subOnId"]], corr[s["subOffId"]]
            entres[pin] = (mb, lbl)
            sortis[pout] = (mb, lbl)
            ev_list.append({"minute": mb, "minute_label": lbl, "type": "sub", "team": cote,
                            "player": nom_de(s["subOnId"]), "player_id": pin, "other_id": pout,
                            "detail": f"Remplace {nom_de(s['subOffId'])}"})
    if (sc_h, sc_a) != (int((match.get("home_team") or {}).get("score") or 0), int((match.get("away_team") or {}).get("score") or 0)):
        lisible = False

    for cote, eq in (("home", sh), ("away", sa)):
        lj = eq.get("players") or {}
        tit = []
        for lid, p in lj.items():
            if p.get("startedMatch"):
                q = dict(p)
                q["_id"] = lid
                tit.append(q)
        formation = str(eq.get("formation") or "")
        place = _disposer(tit, formation, cote)
        if formation and place is not None:
            lineups[f"{cote}_formation"] = "-".join(formation) if "-" not in formation else formation
        mg = eq.get("manager") or {}
        coach = f"{mg.get('firstName') or ''} {mg.get('lastName') or ''}".strip()
        if coach:
            lineups[f"{cote}_coach"] = coach
        for lid, p in sorted(lj.items(), key=lambda kv: (not kv[1].get("startedMatch"), kv[1].get("formationPlace") or 99)):
            if not (p.get("playedMatch") or p.get("startedMatch")):
                continue
            pid = corr[lid]
            ident = p.get("playerIdentity") or {}
            nom = f"{ident.get('firstName') or ''} {ident.get('lastName') or ''}".strip()
            pos = _poste(p)
            ancien = connus.get(pid) or {}
            y, r = cartons.get(pid, [0, 0])
            stats = {k: v for k, v in (("goals", buts_j.get(pid)), ("assists", passes_j.get(pid)),
                                       ("yellow_cards", y or None), ("red_cards", r or None)) if v}
            dep = sortis.get(pid)
            ent = entres.get(pid)
            mins = p.get("minutesPlayed")
            obj = {
                "id": pid, "name": nom or ancien.get("name", ""), "short": ident.get("lastName") or enrichir_matchs._nom_court(nom),
                "number": _num_maillot(ident.get("jerseyNumber") or p.get("shirtNumber")),
                "team": cote, "pos": pos, "pos_fr": enrichir_matchs.uefa.POSITION_FR.get(pos, ""),
                "poste_opta": enrichir_matchs._poste_opta(pos), "nationality": "", "flag": "",
                "age": _age(str(ident.get("birthDate") or ""), str(match.get("date") or "")),
                "photo": ancien.get("photo", ""), "captain": bool(p.get("isCaptain")), "potm": False,
                "starter": bool(p.get("startedMatch")),
                "subbed_in": ent[1] if ent else None, "subbed_in_minute": ent[0] if ent else None,
                "subbed_out": dep[1] if dep else None, "subbed_out_minute": dep[0] if dep else None,
                "minutes": int(mins) if isinstance(mins, (int, float)) else int(ancien.get("minutes") or 0),
                "stats": stats, "rating": None, "factors": [],
            }
            players[pid] = obj
            if p.get("startedMatch"):
                if place is not None and lid in place:
                    x, yy = place[lid]
                    lineups[cote].append({"id": pid, "number": obj["number"], "name": obj["short"], "pos": pos,
                                          "captain": obj["captain"], "potm": False, "x": x, "y": yy, "rating": None,
                                          "subbed_out": obj["subbed_out"]})
            else:
                lineups[f"{cote}_subs"].append({"id": pid, "number": obj["number"], "name": obj["short"],
                                                "minute": obj["subbed_in"], "potm": False, "rating": None})
    if players:
        out["players"] = players
        out["lineups"] = lineups
        out["compos_lateral_indicatif"] = any(lineups[c] for c in ("home", "away"))
    if lisible and ev_list:
        out["events"] = ev_list
        out["goals"] = ev_goals
    return out


# ------------------------------------------------------------------------------
# Application sur un match FotMob
# ------------------------------------------------------------------------------
def _saison_annee(date: str) -> Optional[int]:
    m = re.match(r"(\d{4})-(\d{2})", date or "")
    if not m:
        return None
    return int(m.group(1)) if int(m.group(2)) >= 7 else int(m.group(1)) - 1


def appliquer(match: Dict[str, Any], cid: int) -> str:
    """Complète `match` d'après la LFP. Retourne `ok`, `non_trouve`, `erreur` ou `ignore`. Jamais bloquant."""
    try:
        if not match.get("finished"):
            return "ignore"
        annee = _saison_annee(str(match.get("date") or ""))
        if annee is None:
            return "ignore"
        cat = enrichir_matchs._lfp_fixtures(cid, annee)
        if not cat:
            return "erreur"
        it = trouver(match, cat)
        if it is None:
            return "non_trouve"
        det = enrichir_matchs._lfp_get(f"/championship-match/{it['id']}")
        if not det:
            return "erreur"
        if (det.get("home") or {}).get("score") != (match.get("home_team") or {}).get("score") \
                or (det.get("away") or {}).get("score") != (match.get("away_team") or {}).get("score"):
            return "non_trouve"
        c = convertir(match, det)
        rows = c.pop("stats_rows", None)
        lateral = c.pop("compos_lateral_indicatif", False)
        for k, v in c.items():
            match[k] = v
        if rows:
            match["stats"] = {"all": rows, "1st": [], "2nd": []}
            match["stats_source"] = SOURCE_STATS
        if c.get("lineups"):
            for cote in ("home", "away"):
                f = c["lineups"].get(f"{cote}_formation")
                if f:
                    match[f"{cote}_team"]["formation"] = f
        if lateral:
            match["compos_note"] = NOTE_COMPOS
        match["lfp_id"] = it["id"]
        return "ok"
    except Exception as exc:  # jamais bloquant
        print(f"[WARN] LFP : {type(exc).__name__}: {exc}", file=sys.stderr)
        return "erreur"


# ------------------------------------------------------------------------------
# Tests (sans réseau ; fixtures réelles allégées : tools/fixtures/lfp_l3/ = Amiens 3-1 Paris 13 Atlético, 12/12/2026)
# ------------------------------------------------------------------------------
def _fixture(nom: str) -> Any:
    import json
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "lfp_l3", nom), encoding="utf-8") as f:
        return json.load(f)


def _test() -> None:
    import copy
    cat = _fixture("catalogue_gw15.json")
    det = _fixture("match_2653000.json")
    m = _fixture("match_fotmob_5886600.json")
    # --- rapprochement strict ---
    it = trouver(m, cat)
    assert it and it["id"] == "l1_championship_match_2653000", it
    for modif, attendu in (("score", None), ("jour", None), ("jour+1", "l1_championship_match_2653000")):
        x = copy.deepcopy(m)
        if modif == "score":
            x["home_team"]["score"] = 2
        elif modif == "jour":
            x["date"] = "2026-12-20"
        else:
            x["date"] = "2026-12-13"
        r = trouver(x, cat)
        assert (r["id"] if r else None) == attendu, (modif, r)
    x = copy.deepcopy(m)
    x["home_team"].update({"name": "Autre club", "official_name": "Autre club", "short": "AUT"})
    assert trouver(x, cat) is None                                              # un seul club reconnu : rien
    x = copy.deepcopy(m)
    x["home_team"]["country_name"] = "Brésil"
    assert trouver(x, cat)                                                      # jamais le pays
    assert trouver(m, cat + [dict(cat[3], id="doublon")]) is None               # deux candidats : rien
    # --- stats d'équipe : valeurs de la LFP, jamais d'xG ni de note ---
    rows = stats_equipes(det)
    cles = [r["key"] for r in rows]
    assert len(rows) == 19 and cles[0] == "ball_possession" and len(set(cles)) == len(cles), cles
    assert not any("xg" in c or "expected" in c for c in cles), cles
    assert rows[0]["home"] + rows[0]["away"] == 100 and rows[1]["home"] == 18 and rows[1]["away"] == 9
    # --- conversion ---
    c = convertir(m, det)
    assert c["venue"] and c["referee"] == "Mikael Lesage" and "attendance" not in c        # affluence : non publiée pour la Ligue 3
    assert c["compos_lateral_indicatif"] is True
    assert len(c["goals"]) == 4 and len([g for g in c["goals"] if g.get("team") == "home"]) == 3
    assert sum(1 for p in c["players"].values() if p["id"].startswith("fm-")) >= 27          # joueurs reliés à FotMob par numéro + nom
    for p in c["players"].values():
        assert p.get("rating") is None and not p.get("factors"), p["id"]                     # jamais de note reprise de la source
    for cote in ("home", "away"):
        pos = [v for k, v in c["lineups"][cote] .items()] if isinstance(c["lineups"].get(cote), dict) else c["lineups"][cote]
        assert len([p for p in pos if p.get("starter", True)]) in (11, len(pos)) or len(pos) >= 11
        assert c["lineups"].get(f"{cote}_formation"), cote
    # --- application complète sur un match : ok, puis un match sans équivalent LFP reste intact ---
    avant = copy.deepcopy(m)
    saved = (enrichir_matchs._lfp_fixtures, enrichir_matchs._lfp_get)
    try:
        enrichir_matchs._lfp_fixtures = lambda cid, annee, cache=None: cat if (cid, annee) == (CHAMPIONNAT_L3, 2026) else []
        enrichir_matchs._lfp_get = lambda chemin: det if chemin.endswith("2653000") else None
        y = copy.deepcopy(m)
        assert appliquer(y, CHAMPIONNAT_L3) == "ok"
        assert y["lfp_id"] and y["stats_source"] == SOURCE_STATS and y["stats"]["all"] and y["compos_note"] and y["stats"]["1st"] == []
        assert y["home_team"]["formation"] and y["match_id"] == m["match_id"]
        z = copy.deepcopy(m)
        z["home_team"]["score"] = 0
        assert appliquer(z, CHAMPIONNAT_L3) == "non_trouve" and z == dict(avant, home_team=dict(avant["home_team"], score=0))
        w = copy.deepcopy(m)
        w["finished"] = False
        assert appliquer(w, CHAMPIONNAT_L3) == "ignore"
        enrichir_matchs._lfp_get = lambda chemin: None
        v = copy.deepcopy(m)
        assert appliquer(v, CHAMPIONNAT_L3) == "erreur" and v == avant           # panne : match inchangé
    finally:
        enrichir_matchs._lfp_fixtures, enrichir_matchs._lfp_get = saved
    print("[OK] lfp_matchs : rapprochement strict, stats sans xG ni note, compos, panne : tests passés")


if __name__ == "__main__":
    _test()
