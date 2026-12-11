#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fabrique les fixtures de tools/fixtures/momentum/ (test de parité Python / JS du momentum, tools/test_momentum_parite.py).

Entrée : le dossier de réponses ESPN brutes téléchargées UNE fois (hors dépôt) :
  <dossier>/<nom>_plays_1.json, _plays_2.json  (core API .../plays?limit=1000&page=N)
  <dossier>/<nom>_summary.json                 (site.web.api.espn.com .../summary?event=<id>)
Allègement : on ne garde que les actions qui peuvent changer le momentum ou la liste d'actions (types de ligues.TYPES, buts,
fautes, cartons ; passes / centres seulement s'ils finissent dans la surface), avec les champs lus par ligues.lire_actions.

  python tools/fixtures_momentum.py <dossier> nom1 nom2 ...
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ligues  # noqa: E402

GARDES = set(ligues.TYPES) | ligues.BUTS | {"Foul", "Second Yellow Card", "Yellow Red Card"}


def alleger(plays):
    sortie = []
    for p in plays:
        texte = (p.get("type") or {}).get("text") or ""
        if texte in ("Pass", "Cross"):
            if not (ligues._dans_surface(p.get("fieldPosition2X"), p.get("fieldPosition2Y"))):
                continue
        elif texte not in GARDES and not p.get("scoringPlay"):
            continue
        sortie.append({
            "type": {"text": texte}, "period": {"number": (p.get("period") or {}).get("number")},
            "clock": {"value": (p.get("clock") or {}).get("value"), "displayValue": (p.get("clock") or {}).get("displayValue")},
            "team": {"$ref": ((p.get("team") or {}).get("$ref") or "").split("?")[0]},
            "scoringPlay": bool(p.get("scoringPlay")),
            **{k: p[k] for k in ("fieldPositionX", "fieldPositionY", "fieldPosition2X", "fieldPosition2Y") if k in p}})
    return sortie


def main(dossier, noms):
    sortie = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "momentum")
    os.makedirs(sortie, exist_ok=True)
    for nom in noms:
        plays = []
        for n in (1, 2):
            f = os.path.join(dossier, f"{nom}_plays_{n}.json")
            if os.path.exists(f):
                plays += json.load(open(f, encoding="utf-8")).get("items") or []
        sm = json.load(open(os.path.join(dossier, f"{nom}_summary.json"), encoding="utf-8"))
        comp = sm["header"]["competitions"][0]
        cs = {c["homeAway"]: c for c in comp["competitors"]}
        out = {"nom": nom, "source": "ESPN core API plays + summary (11/12/2026), allégé par tools/fixtures_momentum.py",
               "evenement": sm["header"].get("id"), "home_espn": str(cs["home"]["team"]["id"]),
               "away_espn": str(cs["away"]["team"]["id"]), "home": cs["home"]["team"]["displayName"],
               "away": cs["away"]["team"]["displayName"], "actions_opta": len(plays), "plays": alleger(plays)}
        with open(os.path.join(sortie, nom + ".json"), "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        print(nom, len(plays), "->", len(out["plays"]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
