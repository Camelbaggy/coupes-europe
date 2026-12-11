#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Palmarès des coupes d'Europe : vainqueur et finaliste de TOUTES les éditions, d'après les finales UEFA.

  clubs/historique/palmares_<comp>.json   comp = c1 (Coupe des clubs champions / Ligue des champions), c2 (Coupe des coupes),
                                          c3 (Coupe UEFA / Ligue Europa), lc (Ligue Conférence), se (Supercoupe), ic (Coupe intercontinentale)

Source : `match.uefa.com/v5/matches?competitionId=<id>&seasonYear=<année>` (même API, sans clé, que `uefa.fetch_season_matches` ; les
anciennes saisons y sont). Règle du vainqueur = celle de `histoire.resoudre_finale` (jamais devinée) : match rejoué = le rejoué décide,
match unique = score puis tirs au but, deux manches = CUMUL puis tirs au but puis vainqueur donné par l'UEFA, sinon `?` (« non déterminé »).
Tout désaccord avec le vainqueur donné par l'UEFA est consigné (`ecarts`). Saison européenne = `histoire.debut_saison_match`.
Aucun meilleur buteur historique : seulement des résultats de finales.

Coût : une requête par compétition et par saison (+ une page de plus si > 500 matchs) : environ 270 requêtes pour les six
compétitions, 1 s de pause ; reprenable avec `--cache DIR` (JSON brut hors du dépôt).

  python palmares_coupes.py --test
  python palmares_coupes.py [--comps c1,c2] [--dossier clubs/historique] [--cache DIR]
"""

import argparse
import datetime as dt
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

import histoire
import uefa
from netutil import fetch_json

# comp -> (identifiant de compétition UEFA, première saison essayée, dernière saison, libellé)
COMPS = {
    "c1": (1, 1956, "Coupe des clubs champions / Ligue des champions"),
    "c2": (2, 1961, "Coupe des coupes"),
    "c3": (14, 1956, "Coupe UEFA / Ligue Europa"),
    "lc": (2019, 2022, "Ligue Conférence"),
    "se": (9, 1972, "Supercoupe de l'UEFA"),
    "ic": (4, 1960, "Coupe intercontinentale"),
}
CODE_HISTOIRE = {"c1": "C1", "c2": "C2", "c3": "C3", "lc": "LC", "se": "SE", "ic": "IC"}
PAUSE = 1.0


def finales(brut: List[Dict[str, Any]], comp: str) -> Dict[int, List[Dict[str, Any]]]:
    """{saison de début: matchs de la finale (bruts)} d'une liste de matchs d'une compétition (statut terminé seulement)."""
    out: Dict[int, List[Dict[str, Any]]] = {}
    for m in brut:
        if m.get("status") != "FINISHED":
            continue
        jour = ((m.get("kickOffTime") or {}).get("date") or "")[:10]
        tour_type = ((m.get("round") or {}).get("metaData") or {}).get("type") or ""
        if len(jour) != 10:
            continue
        if comp in ("se", "ic") or tour_type == "FINAL":
            sy = m.get("seasonYear")
            debut = histoire.debut_saison_match(jour, CODE_HISTOIRE[comp], "FINAL", int(sy) if str(sy or "").isdigit() else None)
            out.setdefault(debut, []).append(m)
    return out


def _equipe(t: Dict[str, Any]) -> Dict[str, Any]:
    i = uefa.team_info(t)
    return {"id": i["id"], "nom": i["name"], "dr": i["flag"], "pays": i["country"]}


def edition(legs_bruts: List[Dict[str, Any]], comp: str, debut: int) -> Dict[str, Any]:
    """Édition d'une finale : vainqueur / finaliste (jamais devinés), manches, départage."""
    premier = sorted(legs_bruts, key=lambda m: (m["kickOffTime"]["date"], str(m.get("id"))))[0]
    ref = premier["homeTeam"]
    ref_id = str(ref.get("id"))
    autre = premier["awayTeam"]
    legs = [histoire.normaliser_match(m, ref_id) for m in legs_bruts]
    legs = [x for x in legs if x]
    for x in legs:
        x["comp"] = CODE_HISTOIRE[comp]
    res = histoire.resoudre_finale(legs, ref_id)
    e: Dict[str, Any] = {"saison": histoire.libelle_saison(debut), "debut": debut, "date": legs[-1]["date"] if legs else "",
                         "manches": [{"date": x["date"], "dom": ref["internationalName"] if x.get("dom") else autre["internationalName"],
                                      "score": f"{x['pour']}-{x['contre']}" if x.get("dom") else f"{x['contre']}-{x['pour']}",
                                      **({"tab": f"{x['tab'][0]}-{x['tab'][1]}" if x.get("dom") else f"{x['tab'][1]}-{x['tab'][0]}"} if x.get("tab") else {}),
                                      **({"lieu": x["lieu"]} if x.get("lieu") else {})} for x in legs if x.get("pour") is not None]}
    if res["r"] in ("V", "D"):
        gagnant, perdant = (ref, autre) if res["r"] == "V" else (autre, ref)
        e["statut"] = "ok"
        e["vainqueur"], e["finaliste"] = _equipe(gagnant), _equipe(perdant)
    else:
        e["statut"] = "non_determine"
        e["equipes"] = [_equipe(ref), _equipe(autre)]
        e["pourquoi"] = res.get("pourquoi") or ""
    for k in ("dep", "cumul", "rejoue"):
        if res.get(k):
            e[k] = res[k]
    if res.get("ecarts"):
        e["ecarts"] = res["ecarts"]
    return e


def telecharger(comp: str, annee: int, cache: Optional[str]) -> Optional[List[Dict[str, Any]]]:
    """Tous les matchs de la compétition pour `seasonYear = annee` (pagination par 500). None = illisible (rien n'est écrit)."""
    cid = COMPS[comp][0]
    chemin = os.path.join(cache, f"{comp}-{annee}.json") if cache else None
    if chemin and os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    out: List[Dict[str, Any]] = []
    for offset in range(0, 5000, 500):
        time.sleep(PAUSE)
        data = fetch_json(f"https://match.uefa.com/v5/matches?competitionId={cid}&seasonYear={annee}&offset={offset}&limit=500&order=ASC&language=FR")
        if not isinstance(data, list):
            return None
        out.extend(data)
        if len(data) < 500:
            break
    if chemin:
        os.makedirs(cache, exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    return out


def construire(comp: str, cache: Optional[str] = None, fin: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Palmarès complet d'une compétition ; None si une saison est illisible (jamais un palmarès tronqué)."""
    _cid, debut, nom = COMPS[comp]
    fin = fin or dt.date.today().year + 1
    editions: Dict[int, Dict[str, Any]] = {}
    for an in range(debut, fin + 1):
        brut = telecharger(comp, an, cache if an < fin - 1 else None)   # les deux dernières saisons ne sont jamais mises en cache
        if brut is None:
            print(f"[PALMARES] {comp} {an} : illisible, abandon")
            return None
        for d, legs in finales(brut, comp).items():
            if d not in editions or len(legs) > len(editions[d].get("manches") or []):
                editions[d] = edition(legs, comp, d)
    liste = [editions[d] for d in sorted(editions)]
    return {"comp": comp, "nom": nom, "source": "UEFA", "regle": histoire.REGLE, "maj": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "editions": liste}


def _tests() -> None:
    def match(i, jour, dom, ext, sh, sa, tour_type="FINAL", typ="SINGLE", pen=None, w=None, sy=2000):
        return {"id": str(i), "status": "FINISHED", "kickOffTime": {"date": jour}, "seasonYear": str(sy), "type": typ,
                "competition": {"code": "UCL"}, "round": {"metaData": {"type": tour_type, "name": "Finale"}},
                "homeTeam": {"id": str(dom), "internationalName": f"E{dom}", "countryCode": "ESP"},
                "awayTeam": {"id": str(ext), "internationalName": f"E{ext}", "countryCode": "ITA"},
                "score": {"total": {"home": sh, "away": sa}, "penalty": ({"home": pen[0], "away": pen[1]} if pen else {})},
                "winner": w or {}}
    # match unique gagné ; tirs au but ; deux manches au cumul
    assert edition([match(1, "2000-05-24", 1, 2, 3, 0)], "c1", 1999)["vainqueur"]["id"] == "1"
    e = edition([match(2, "2001-05-23", 1, 2, 1, 1, pen=(4, 5))], "c1", 2000)
    assert e["vainqueur"]["id"] == "2" and e["dep"] == "tirs au but" and e["finaliste"]["id"] == "1"
    e = edition([match(3, "1999-05-01", 1, 2, 1, 0, sy=1999), match(4, "1999-05-08", 2, 1, 1, 1, sy=1999)], "c3", 1998)
    assert e["vainqueur"]["id"] == "1" and e["cumul"] == [2, 1]
    # égalité sans départage : non déterminé, jamais deviné
    e = edition([match(5, "2001-05-23", 1, 2, 1, 1)], "c1", 2000)
    assert e["statut"] == "non_determine" and "vainqueur" not in e
    # finales() : seuls les matchs FINAL terminés ; supercoupe = tous les matchs
    brut = [match(6, "2000-05-24", 1, 2, 1, 0), match(7, "2000-04-01", 1, 2, 1, 0, tour_type="SEMI_FINAL")]
    assert list(finales(brut, "c1").values()) == [[brut[0]]]
    print("[OK] palmares_coupes : tests passés")


def main() -> None:
    ap = argparse.ArgumentParser(description="Palmarès des coupes d'Europe (finales UEFA)")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--comps", default=",".join(COMPS))
    ap.add_argument("--dossier", default=histoire.DOSSIER_HISTO)
    ap.add_argument("--cache")
    a = ap.parse_args()
    if a.test:
        _tests()
        return
    for comp in a.comps.split(","):
        p = construire(comp, a.cache)
        if p is None:
            sys.exit(1)
        os.makedirs(a.dossier, exist_ok=True)
        chemin = os.path.join(a.dossier, f"palmares_{comp}.json")
        histoire.ecrire(chemin, p)
        print(f"[PALMARES] {comp} : {len(p['editions'])} édition(s), {sum(1 for e in p['editions'] if e['statut'] != 'ok')} non déterminée(s) -> {chemin}")


if __name__ == "__main__":
    main()
