#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parité Python / JS du momentum en direct (index.html, bloc `// ===== MOMENTUM : début / fin =====`).

Rejoue, sur des actions ESPN (Opta) RÉELLES (tools/fixtures/momentum/*.json, produites par tools/fixtures_momentum.py) :
  - la conversion des actions : ligues.lire_actions  <->  momentumActions (JS) ;
  - le calcul : uefa.compute_momentum  <->  momentumCalculer (JS), écart <= 1e-6 sur chaque champ numérique.
Cas : match complet, match en cours (60 % puis 25 % des actions, dans l'ordre du flux), prolongation (copies des deux mi-temps décalées),
équipes inversées (domicile <-> extérieur). Contrôle aussi momentumTronquer (minutes pas encore jouées retirées) et momentumFluxReduit.

  python tools/test_momentum_parite.py            # nécessite Node ; sans Node : seules les vérifications Python sont faites
"""
import copy
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
import ligues  # noqa: E402
import uefa  # noqa: E402

TOLERANCE = 1e-6
PHASES = ["FIRST_HALF", "SECOND_HALF", "FIRST_EXTRA_TIME", "SECOND_EXTRA_TIME"]


def bloc_js() -> str:
    src = open(os.path.join(RACINE, "index.html"), encoding="utf-8").read()
    m = re.search(r"// ===== MOMENTUM : début =====\n(.*?)\n\s*// ===== MOMENTUM : fin =====", src, re.S)
    assert m, "bloc MOMENTUM introuvable dans index.html"
    return m.group(1)


def trier(plays):
    return sorted(plays, key=lambda p: (int((p.get("period") or {}).get("number") or 0), float((p.get("clock") or {}).get("value") or 0)))


def decaler(p, periode, ajout):
    q = copy.deepcopy(p)
    q["period"] = {"number": periode}
    c = q["clock"]
    nums = [int(n) for n in re.findall(r"\d+", c["displayValue"])]
    base = nums[0] + ajout
    add = nums[1] if len(nums) > 1 else 0
    c["displayValue"] = f"{base}'+{add}'" if add else f"{base}'"
    c["value"] = float(c["value"]) + ajout * 60
    return q


def cas(fx):
    """Liste de (nom, plays, home_espn, away_espn)."""
    plays, h, a = trier(fx["plays"]), fx["home_espn"], fx["away_espn"]
    et = [p for p in plays if p["period"]["number"] in (1, 2)]
    for p in plays:
        if p["period"]["number"] == 1:
            et.append(decaler(p, 3, 90))
        elif p["period"]["number"] == 2:
            et.append(decaler(p, 4, 60))
    return [("complet", plays, h, a), ("60 %", plays[:int(len(plays) * 0.6)], h, a), ("25 %", plays[:int(len(plays) * 0.25)], h, a),
            ("prolongation", et, h, a), ("equipes inversees", plays, a, h)]


def python_calcul(plays, h, a):
    _, _, actions = ligues.lire_actions(plays, h, a, {})
    return actions, uefa.compute_momentum(actions)


SCRIPT_NODE = r"""
const fs = require('fs');
const [bloc, entree, sortie] = process.argv.slice(2);
const api = new Function(fs.readFileSync(bloc, 'utf8') +
  '; return { momentumActions, momentumCalculer, momentumTronquer, momentumFluxReduit, momentumArrondi };')();
const cas = JSON.parse(fs.readFileSync(entree, 'utf8'));
const res = cas.map(c => {
  const actions = api.momentumActions(c.plays, c.home, c.away);
  const momentum = api.momentumCalculer(actions);
  return { actions: actions.map(({ minute, phase, type, team }) => ({ minute, phase, type, team })), momentum,
           tronque: api.momentumTronquer(momentum, actions).length };
});
const arrondis = [0.5, 1.5, 2.5, -0.5, -1.5, -2.5, 3.4, -3.6, 0].map(api.momentumArrondi);
const reduit = [[1400, 95, true], [290, 95, true], [499, 95, true], [500, 95, true], [30, 25, false], [400, 25, false], [10, 10, false]].map(x => api.momentumFluxReduit(...x));
fs.writeFileSync(sortie, JSON.stringify({ res, arrondis, reduit }));
"""


def comparer(nom, py_actions, py_mom, js_actions, js_mom, erreurs):
    pa = [{k: x[k] for k in ("minute", "phase", "type", "team")} for x in py_actions]
    if pa != js_actions:
        i = next((i for i, (x, y) in enumerate(zip(pa, js_actions)) if x != y), min(len(pa), len(js_actions)))
        erreurs.append(f"{nom} : actions différentes (Python {len(pa)}, JS {len(js_actions)}), 1re différence à l'indice {i} : "
                       f"{pa[i] if i < len(pa) else None} / {js_actions[i] if i < len(js_actions) else None}")
    if len(py_mom) != len(js_mom):
        erreurs.append(f"{nom} : momentum {len(py_mom)} points en Python, {len(js_mom)} en JS")
        return 0
    pire = 0.0
    for i, (x, y) in enumerate(zip(py_mom, js_mom)):
        if set(x) != set(y):
            erreurs.append(f"{nom} : champs différents au point {i} : {sorted(x)} / {sorted(y)}")
            break
        for k in x:
            if isinstance(x[k], (int, float)):
                d = abs(x[k] - y[k])
                pire = max(pire, d)
                if d > TOLERANCE:
                    erreurs.append(f"{nom} : point {i} ({x['label']}) champ {k} : Python {x[k]}, JS {y[k]}")
            elif x[k] != y[k]:
                erreurs.append(f"{nom} : point {i} champ {k} : Python {x[k]!r}, JS {y[k]!r}")
    return pire


def tronquer_python(points, actions):
    """Réécriture indépendante de momentumTronquer : points jusqu'à la dernière action jouée incluse."""
    def pos(ph, m, x):
        return PHASES.index(ph) * 10 ** 6 + m * 10 ** 3 + x
    cur = -1
    for a in actions:
        n = [int(v) for v in re.findall(r"\d+", a["minute"] or "")]
        if n:
            cur = max(cur, pos(a["phase"], n[0], n[1] if len(n) > 1 else 0))
    out = []
    for p in points:
        e = re.search(r"\+(\d+)", p["label"])
        if pos(p["phase"], p["minute"], int(e.group(1)) if e else 0) <= cur:
            out.append(p)
    return len(out)


def main() -> int:
    fixtures = sorted(glob.glob(os.path.join(RACINE, "tools", "fixtures", "momentum", "*.json")))
    assert fixtures, "aucune fixture dans tools/fixtures/momentum/"
    liste, attendu = [], []
    for f in fixtures:
        fx = json.load(open(f, encoding="utf-8"))
        for nom, plays, h, a in cas(fx):
            acts, mom = python_calcul(plays, h, a)
            liste.append({"nom": f"{os.path.basename(f)} / {nom}", "plays": plays, "home": h, "away": a})
            attendu.append((acts, mom))
    erreurs = []
    # Championnats à flux réduit : la liste JS (FLUX_REDUIT_CLES) doit égaler ligues.LIGUES[...]["flux"] == "reduit"
    src = open(os.path.join(RACINE, "index.html"), encoding="utf-8").read()
    m = re.search(r"const FLUX_REDUIT_CLES = new Set\(\[(.*?)\]\)", src)
    cles_js = set(re.findall(r"'(\w+)'", m.group(1))) if m else set()
    import coupes_nationales  # noqa: E402  (cdf / tdc : enregistrés dans ligues.LIGUES à la demande, flux réduit)
    coupes_nationales.enregistrer()
    cles_py = {k for k in ligues.LIGUES if ligues.flux_reduit(k)}
    if cles_js != cles_py:
        erreurs.append(f"FLUX_REDUIT_CLES (JS) {sorted(cles_js)} != ligues.flux_reduit {sorted(cles_py)}")
    # Contrôles Python seuls : sens du résultat et bornes
    for c, (acts, mom) in zip(liste, attendu):
        assert mom and all(-100 <= p["value"] <= 100 for p in mom), c["nom"]
        assert max(abs(p["value"]) for p in mom) == 100, c["nom"]
        assert any(x["type"] == "BOX_ENTRY" for x in acts) and any(x["type"] == "FREE_KICK" for x in acts), c["nom"]
    node = shutil.which("node")
    if not node:
        print("Node absent : parité JS ignorée (contrôles Python seuls OK)")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        fb, fe, fs_, fj = (os.path.join(tmp, n) for n in ("bloc.js", "entree.json", "sortie.json", "run.js"))
        open(fb, "w", encoding="utf-8").write(bloc_js())
        json.dump(liste, open(fe, "w", encoding="utf-8"))
        open(fj, "w", encoding="utf-8").write(SCRIPT_NODE)
        r = subprocess.run([node, fj, fb, fe, fs_], capture_output=True, text=True, timeout=180)
        if r.returncode:
            print(r.stderr)
            return 1
        sortie = json.load(open(fs_, encoding="utf-8"))
    pires = []
    for c, (acts, mom), js in zip(liste, attendu, sortie["res"]):
        pires.append(comparer(c["nom"], acts, mom, js["actions"], js["momentum"], erreurs))
        if tronquer_python(mom, acts) != js["tronque"]:
            erreurs.append(f"{c['nom']} : momentumTronquer {js['tronque']} points, attendu {tronquer_python(mom, acts)}")
        print(f"  {c['nom']:<28} {len(acts):>4} actions, {len(mom):>3} points, écart max {pires[-1]:.2e}, affichés {js['tronque']}")
    if sortie["arrondis"] != [0, 2, 2, 0, -2, -2, 3, -4, 0]:
        erreurs.append(f"momentumArrondi : {sortie['arrondis']} (Python round : [0, 2, 2, 0, -2, -2, 3, -4, 0])")
    assert [round(x) for x in (0.5, 1.5, 2.5, -0.5, -1.5, -2.5, 3.4, -3.6, 0)] == [0, 2, 2, 0, -2, -2, 3, -4, 0]
    if sortie["reduit"] != [False, True, True, False, True, False, False]:
        erreurs.append(f"momentumFluxReduit : {sortie['reduit']}")
    if erreurs:
        print("ÉCHEC :\n  " + "\n  ".join(erreurs[:20]))
        return 1
    print(f"Parité Python / JS OK : {len(liste)} cas, écart max {max(pires):.2e} (tolérance {TOLERANCE:g})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
