#!/usr/bin/env python3
"""Contrôles avant de remplacer `valeur_modele.json` par un modèle réappris (`.github/workflows/entrainer_valeurs.yml`).

    python tools/controler_modele.py --a-faire                                       # code 0 si le modèle en place a plus de 30 jours, 1 sinon
    python tools/controler_modele.py --ancien F --nouveau F --donnees DIR --cache DIR   # code 0 = le nouveau peut remplacer l'ancien
    python tools/controler_modele.py --test

Un modèle refusé n'est jamais publié : l'ancien continue de servir.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
from datetime import date
from typing import Any, Dict, List, Tuple

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
import valeur_joueurs as vj  # noqa: E402

AGE_MIN = 30                      # jours : un modèle plus jeune n'est pas réappris (le workflow a trois dates par mercato, une seule suffit)
RECUL = 0.04                      # recul toléré du R² et de la part d'estimations entre la moitié et le double du prix payé
SOMME = (0.8, 1.25)               # somme attendue / payée, et somme des valeurs nouvelles / anciennes
CORRELATION = 0.93                # entre les valeurs (en logarithme) des deux modèles, joueur par joueur


def a_faire(doc: Dict[str, Any], auj: date) -> bool:
    return (auj - date.fromisoformat(doc["appris_le"])).days >= AGE_MIN


def refus_modele(a: Dict[str, Any], n: Dict[str, Any]) -> List[str]:
    """Raisons de refuser le modèle `n` d'après ses propres mesures, comparées à celles du modèle en place."""
    out = []
    if n["exemples"] < 0.98 * a["exemples"]:
        out.append(f"transferts appris en baisse : {a['exemples']} -> {n['exemples']}")
    ma, mn = a["controle"]["segments"]["tous"], n["controle"]["segments"]["tous"]
    for k, nom in (("r2", "R²"), ("dans_un_facteur_2", "part entre la moitié et le double")):
        if not mn[k] >= ma[k] - RECUL:
            out.append(f"{nom} en recul : {ma[k]} -> {mn[k]}")
    s = n["controle"]["calibrage"]["somme_predite_sur_payee"]
    if not SOMME[0] <= s <= SOMME[1]:
        out.append(f"somme attendue / payée : {s}")
    if n.get("marche_jusqu_au", "") < a.get("marche_jusqu_au", ""):
        out.append(f"dernier mercato plus ancien : {a.get('marche_jusqu_au')} -> {n.get('marche_jusqu_au')}")
    return out


def refus_valeurs(paires: List[Tuple[float, float]], avant: int) -> List[str]:
    """`paires` = (valeur ancienne, valeur nouvelle) des joueurs évalués par les deux modèles, `avant` = joueurs évalués par l'ancien."""
    if len(paires) < 0.95 * avant or len(paires) < 3:
        return [f"joueurs évalués : {avant} -> {len(paires)}"]
    s = sum(b for _, b in paires) / sum(a for a, _ in paires)
    x, y = [math.log(a) for a, _ in paires], [math.log(b) for _, b in paires]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    vx, vy = sum((v - mx) ** 2 for v in x), sum((v - my) ** 2 for v in y)
    r = sum((u - mx) * (v - my) for u, v in zip(x, y)) / math.sqrt(vx * vy) if vx and vy else 0.0
    print(f"[MODELE] {len(paires)} joueurs : somme des valeurs × {s:.3f}, corrélation {r:.3f}")
    out = []
    if not SOMME[0] <= s <= SOMME[1]:
        out.append(f"somme des valeurs × {s:.2f}")
    if r < CORRELATION:
        out.append(f"corrélation avec les valeurs actuelles : {r:.3f}")
    return out


def valeurs(modele: str, donnees: str, cache: str) -> Dict[str, float]:
    with tempfile.TemporaryDirectory() as d:
        garde, vj.MODELE = vj.MODELE, modele
        try:
            vj.executer(donnees, RACINE, cache, forcer=True, sortie=d)
        finally:
            vj.MODELE = garde
        return {k: r["v"][-1] * 1000.0 for k, r in vj.Valeurs(d).j.items() if isinstance(r, dict)}


def _lire(chemin: str) -> Dict[str, Any]:
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def _test() -> int:
    m = lambda **k: {"appris_le": "2026-12-22", "exemples": k.get("ex", 1000), "marche_jusqu_au": k.get("mj", "2026-08-31"),
                     "controle": {"segments": {"tous": {"r2": k.get("r2", 0.63), "dans_un_facteur_2": k.get("f2", 0.53)}}, "calibrage": {"somme_predite_sur_payee": k.get("s", 1.03)}}}
    assert not a_faire(m(), date(2027, 1, 10)) and a_faire(m(), date(2027, 2, 12))
    assert refus_modele(m(), m(ex=1100, mj="2027-01-31", r2=0.61)) == []
    for k in ({"ex": 900}, {"r2": 0.5}, {"r2": float("nan")}, {"f2": 0.4}, {"s": 1.5}, {"mj": "2026-01-31"}):
        assert len(refus_modele(m(), m(**k))) == 1, k
    p = [(1e6 * i, 1.1e6 * i) for i in range(1, 50)]
    assert refus_valeurs(p, 49) == [] and refus_valeurs(p, 80) and refus_valeurs([(a, 2 * a) for a, _ in p], 49)
    assert refus_valeurs([(a, p[-i - 1][0]) for i, (a, _) in enumerate(p)], 49)
    assert refus_modele(_lire(vj.MODELE), _lire(vj.MODELE)) == []
    print("[OK] controler_modele")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--a-faire", action="store_true")
    for o in ("--ancien", "--nouveau", "--donnees", "--cache"):
        ap.add_argument(o)
    a = ap.parse_args()
    if a.test:
        return _test()
    if a.a_faire:
        return 0 if a_faire(_lire(vj.MODELE), date.today()) else 1
    anc, nouv = _lire(a.ancien), _lire(a.nouveau)
    refus = refus_modele(anc, nouv)
    va, vn = valeurs(a.ancien, a.donnees, a.cache), valeurs(a.nouveau, a.donnees, a.cache)
    refus += refus_valeurs([(v, vn[k]) for k, v in va.items() if k in vn], len(va))
    print("[MODELE] mesures", anc["controle"]["segments"]["tous"], "->", nouv["controle"]["segments"]["tous"], "| mercato", nouv.get("marche_jusqu_au"))
    for r in refus:
        print(f"::error::Modèle refusé : {r}")
    return 1 if refus else 0


if __name__ == "__main__":
    sys.exit(main())
