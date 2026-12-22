"""Lance TOUS les tests sans réseau du dépôt, en parallèle (utilisé par `.github/workflows/tests.yml`, utilisable en local).

    python tools/lancer_tests.py [--jobs 4] [--timeout 300] [--seulement motif] [--liste]

Découverte : chaque module Python de la racine dont le source traite `--test` est lancé avec `--test` ; les modules dont l'essai se lance sans
argument (`EXPLICITES`) et les scripts de `tools/` sont listés à la main. Contrôle statique d'abord (`py_compile`). Les essais Playwright
(`tools/test_*_ui.js`) et les essais qui ont besoin d'un serveur ne sont PAS lancés ici. Les essais qui ont besoin de Node (parité Python / JS)
sont lancés seulement si `node` est disponible. Aucun essai n'est désactivé : un échec = code de sortie 1.
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# modules dont l'essai se lance SANS argument (pas de `--test`) ou avec un autre libellé
EXPLICITES = [
    ("journees_ordre.py", []), ("afc.py", []), ("lfp_matchs.py", []),
    ("tools/preparer_transfermarkt.py", ["--test"]),
    ("tools/controler_modele.py", ["--test"]),
    ("tools/verifier_workflows.py", []),
    ("tools/test_momentum_parite.py", []),     # Node requis (bloc MOMENTUM d'index.html exécuté avec Node)
    ("tools/test_veille.sh", []),              # bash, faux `gh`
]
NECESSITE_NODE = {"tools/test_momentum_parite.py", "couleurs.py"}   # couleurs.py --test compare aussi le bloc COULEURS avec Node
EXCLUS = {"run_pipeline.py"}   # pas de --test (point d'entrée)


def decouvrir() -> list:
    cmds = []
    for f in sorted(glob.glob(os.path.join(RACINE, "*.py"))):
        nom = os.path.basename(f)
        if nom in EXCLUS or nom in {c[0] for c in EXPLICITES}:
            continue
        with open(f, encoding="utf-8") as fh:
            src = fh.read()
        if re.search(r"""["']--test["']""", src):
            cmds.append((nom, ["--test"]))
    return cmds + EXPLICITES


def lancer(item):
    chemin, args = item
    cmd = ["bash" if chemin.endswith(".sh") else sys.executable, os.path.join(RACINE, chemin)] + args
    env = dict(os.environ, AI_BUDGET_SECONDS="0", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=RACINE, env=env, capture_output=True, text=True, timeout=lancer.timeout)
        return chemin, args, r.returncode, time.time() - t0, (r.stdout + r.stderr)
    except subprocess.TimeoutExpired as e:
        return chemin, args, 124, time.time() - t0, f"délai de {lancer.timeout} s dépassé\n" + ((e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--seulement", default="")
    ap.add_argument("--liste", action="store_true")
    a = ap.parse_args()
    lancer.timeout = a.timeout
    items = [i for i in decouvrir() if a.seulement in i[0]]
    node = shutil.which("node") is not None
    ignores = [i for i in items if i[0] in NECESSITE_NODE and not node]
    items = [i for i in items if i not in ignores]
    if a.liste:
        for c, ar in items:
            print(c, *ar)
        return 0
    # 1. contrôle statique
    t0 = time.time()
    erreurs = []
    for f in sorted(glob.glob(os.path.join(RACINE, "*.py")) + glob.glob(os.path.join(RACINE, "tools", "*.py")) + glob.glob(os.path.join(RACINE, "tools", "*", "*.py"))):
        try:   # équivalent de `py_compile` sans écrire de .pyc
            with open(f, encoding="utf-8") as fh:
                compile(fh.read(), f, "exec")
        except (SyntaxError, ValueError) as e:
            erreurs.append(f"{f} : {e}")
    print(f"[STATIQUE] py_compile : {len(erreurs)} erreur(s) ({time.time() - t0:.1f} s)")
    for e in erreurs:
        print(e)
    # 2. essais en parallèle (les plus lents d'abord : meilleure répartition)
    echecs = []
    debut = time.time()
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for chemin, args, code, duree, sortie in ex.map(lancer, items):
            etat = "OK " if code == 0 else "ÉCHEC"
            print(f"[{etat}] {chemin} {' '.join(args)} ({duree:.1f} s)")
            if code != 0:
                echecs.append(chemin)
                print("\n".join("    " + ln for ln in sortie.strip().splitlines()[-25:]))
    for i in ignores:
        print(f"[IGNORÉ] {i[0]} : node absent")
    print(f"[BILAN] {len(items) - len(echecs)}/{len(items)} essai(s) réussi(s), {len(erreurs)} erreur(s) de compilation, {time.time() - debut:.0f} s")
    return 1 if echecs or erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
