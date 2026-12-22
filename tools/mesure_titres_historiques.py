#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mesure de l'attribution des titres (avant : 1er de CHAQUE tableau compte, règle de l'ancienne page ; après : `attribuer_titres`).
    python tools/mesure_titres_historiques.py --donnees DIR [--ligues bel,aut] [--detail]"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import historique_classements as H  # noqa: E402


def _lire(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--donnees", required=True)
    ap.add_argument("--ligues", default="")
    ap.add_argument("--detail", action="store_true")
    a = ap.parse_args()
    base = os.path.join(a.donnees, "championnats")
    cache = _lire(os.path.join(base, "clubs", "wiki_qid.json"))
    liens = _lire(os.path.join(base, "clubs", "liens_historique.json"))
    dep = _lire(H.DEPARTAGES_FICHIER)
    print(f"{'ligue':6}{'avant':>7}{'après':>7}{'saisons':>9}{'illisibles':>11}{'non départagées':>17}")
    for nom in sorted(os.listdir(os.path.join(base, "historique"))):
        lg = nom[:-5]
        if not nom.endswith(".json") or nom == "index.json" or (a.ligues and lg not in a.ligues.split(",")):
            continue
        f = _lire(os.path.join(base, "historique", nom))
        avant = 0
        for sv in f["saisons"].values():
            for tab in H._tableaux_page(sv):
                r = next((z for z in tab if z.get("rang") == 1), None)
                if r and not re.search(r"d[ée]class|retir", r.get("mention") or "", re.I):
                    avant += 1
        H.assainir_fichier(f)
        pal = H._lire(os.path.join(a.donnees, "championnats", "historique", "champions", f"{lg}.json"))
        H.identifier_fichier(f, cache, liens.get(lg), None, None, dep.get(lg), pal, lg)
        apres = sum(1 for c in f["champions"] if not c.get("retire"))
        nd = f.get("non_departages") or []
        print(f"{lg:6}{avant:7}{apres:7}{len(f['saisons']):9}{f['illisibles']['n']:11}{len(nd):17}")
        if a.detail:
            for x in nd:
                print(f"       non départagé {x['s']} : {x['raison'][:90]} -> {x['clubs'][:4]}")


if __name__ == "__main__":
    main()
