#!/usr/bin/env python3
"""Apprentissage du modèle de valeur des joueurs (hors ligne ; seul fichier du dépôt qui demande scikit-learn) -> `valeur_modele.json`.

    pip install scikit-learn
    OMP_NUM_THREADS=1 python tools/entrainer_valeurs.py --donnees DIR --cache DIR [--jour AAAA-MM-JJ]

1. exemples = indemnités réellement payées depuis juillet 2014, joueur décrit la veille du transfert (`valeur_joueurs.exemples`) ;
2. contrôle à origine glissante : chaque semestre depuis 2019 est prédit par un modèle qui n'a vu que les transferts antérieurs ;
3. ces prédictions « jamais vues » donnent l'effet du contrat, le calibrage en euros, la fourchette et les mesures publiées dans le fichier ;
4. le modèle final est appris sur tous les exemples.
Relancé après chaque mercato par `.github/workflows/entrainer_valeurs.yml` (contrôles : `tools/controler_modele.py`) : un modèle ancien ne connaît pas l'inflation récente.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
import valeur_joueurs as vj  # noqa: E402
import valeur_modele as vm  # noqa: E402

CROISSANT = ("elo", "min12", "niv12", "intl", "achats_l", "prix_v", "buts", "passes", "achat", "achat_max", "europe", "achats_max", "prix_max")     # plus = jamais moins cher
CALIBRAGE_JOURS = 570
DEMI_VIE = 4.0                    # un transfert d'il y a 4 ans compte moitié moins
NOEUDS = ((0.03, 0.03), (0.12, 0.06), (0.25, 0.06), (0.37, 0.06), (0.5, 0.06), (0.62, 0.06), (0.75, 0.06), (0.86, 0.05), (0.94, 0.03), (0.975, 0.015), (0.9935, 0.0065))    # (rang, demi-largeur) des
#                                   points du calibrage : resserrés en haut, où se fait la plus grande part des sommes payées


def ajuster(X, Y, D, a, graine=0):
    g = HistGradientBoostingRegressor(max_iter=450, learning_rate=0.04, max_leaf_nodes=12, min_samples_leaf=25, l2_regularization=5, max_features=0.4, random_state=graine,
                                      early_stopping=False, monotonic_cst=[int(v in CROISSANT) for v in vm.VARS])
    return g.fit(X, Y, sample_weight=0.5 ** ((a - D) / 365 / DEMI_VIE))


def _fenetre(arg):
    X, Y, D, a, b, XL, DL = arg
    tr, te, tl = D < a, (D >= a) & (D < b), (DL >= a) & (DL < b)
    g = ajuster(X[tr], Y[tr], D[tr], a)
    return te, g.predict(X[te]), tl, g.predict(XL[tl]) if tl.any() else None


def mesures(y, p):
    e = p - y
    return {"n": int(len(y)), "r2": round(float(1 - (e ** 2).sum() / ((y - y.mean()) ** 2).sum()), 3), "biais_log": round(float(e.mean()), 3),
            "erreur_mediane": round(float(np.median(np.abs(np.exp(e) - 1))), 3), "dans_un_facteur_2": round(float(np.mean(np.abs(e) < math.log(2))), 3)}


def calibrer(p, y):
    """Points (ln prédit, ln de l'indemnité MOYENNE constatée, quantiles 15 et 85 %) ; croissants, médianes glissantes sur les prédictions triées."""
    o = np.argsort(p)
    xs, moy, b, h = [], [], [], []
    for c, demi in NOEUDS:
        z = o[max(0, round((c - demi) * len(o))):round((c + demi) * len(o))]
        xs.append(p[z].mean())
        moy.append(math.log(np.exp(y[z]).mean()))
        b.append(np.quantile(y[z], 0.15))
        h.append(np.quantile(y[z], 0.85))
    f = lambda l: [round(float(v), 4) for v in np.maximum.accumulate(l)]
    return {"x": f(xs), "moyenne": f(moy), "bas": f(b), "haut": f(h)}


def dernier_mercato(auj, D, minimum=300):
    """Dernier jour (31 août ou 31 janvier) du dernier mercato terminé et bien connu : après lui, trop peu d'indemnités pour apprendre une tendance."""
    fins = sorted((f"{y}-{m}" for y in range(auj.year - 3, auj.year + 1) for m in ("01-31", "08-31")), reverse=True)
    return next(f for f in fins if vm.jour(f) <= auj.toordinal() and ((D > vm.jour(f) - 92) & (D <= vm.jour(f))).sum() >= minimum)


def arbres(g):
    out = []
    for etape in g._predictors:
        n = etape[0].nodes

        def r(i):
            q = n[i]
            if q["is_leaf"]:
                return [round(float(q["value"]), 5)], float(q["value"]), int(q["count"])
            (a, va, ca), (b, vb, cb) = r(q["left"]), r(q["right"])
            v = (va * ca + vb * cb) / (ca + cb)
            return [int(q["feature_idx"]), float(min(q['num_threshold'], 1e300)), int(q["missing_go_to_left"]), a, b, round(v, 5)], v, ca + cb
        out.append(r(0)[0])
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--donnees", required=True)
    ap.add_argument("--coupes", default=RACINE)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--sortie", default=os.path.join(RACINE, "valeur_modele.json"))
    ap.add_argument("--jour", default=date.today().isoformat())
    a = ap.parse_args()
    auj = date.fromisoformat(a.jour)
    w = vj.Monde()
    w.charger(vj.lecteur(a.cache))
    vj.ajouter_projet(w, a.donnees, a.coupes, auj)
    w.finir()
    ex = [e for e in vj.exemples(w) if e[0] <= auj.toordinal()]
    X = np.array([vm.vecteur(e[5]) for e in ex])
    Y = np.array([math.log(e[4]) for e in ex])
    D = np.array([e[0] for e in ex])
    C = np.array([e[6] if e[6] is not None else np.nan for e in ex])
    lib = [e for e in vj.exemples(w, "2023-06-01", libres=True) if e[0] <= w.fin_tm]      # au-delà : prêts en cours pas encore reconnaissables
    XL, DL, PL = np.array([vm.vecteur(e[5]) for e in lib]), np.array([e[0] for e in lib]), np.full(len(lib), np.nan)
    bornes = [vm.jour(f"{y}-{m}-01") for y in range(2019, auj.year + 1) for m in ("01", "06")] + [auj.toordinal() + 1]
    bornes = [b for b in bornes if b <= auj.toordinal() + 1]
    P = np.full(len(Y), np.nan)
    with ProcessPoolExecutor(os.cpu_count()) as ex_:
        fini = ex_.submit(ajuster, X, Y, D, auj.toordinal())
        for te, q, tl, ql in ex_.map(_fenetre, [(X, Y, D, b0, b1, XL, DL) for b0, b1 in zip(bornes, bornes[1:])]):
            P[te] = q
            if ql is not None:
                PL[tl] = ql
        g = fini.result()
    # contrat : élasticité au temps restant, sur les erreurs du modèle qui l'ignore
    c = ~np.isnan(P) & ~np.isnan(C)
    l = np.log(np.clip(C[c], *vm.CONTRAT_BORNES))
    A = np.c_[np.ones(int(c.sum())), X[c, 0], P[c]]
    attendu = np.linalg.lstsq(A, l, rcond=None)[0]          # durée habituelle d'un joueur de cet âge et de ce prix : seul l'écart à cette durée compte
    pente = np.linalg.lstsq(np.c_[A, l], (Y - P)[c], rcond=None)[0][3]
    contrat = {"pente": round(float(pente), 4), "attendu": [round(float(v), 5) for v in attendu], "n": int(c.sum())}
    Pc = P.copy()
    Pc[c] += pente * (l - A @ attendu)
    recent = ~np.isnan(P) & (D >= vm.jour("2023-06-01"))
    # calibrage sur les 18 derniers mois (prédits par des modèles presque aussi instruits que le modèle final) ; contrôle imbriqué : appris sur la 1re moitié, mesuré sur la 2de
    dernier = recent & (D >= auj.toordinal() - CALIBRAGE_JOURS)
    moitie = np.median(D[dernier])
    av, ap_ = dernier & (D < moitie), dernier & (D >= moitie)
    k = calibrer(Pc[av], Y[av])
    z = lambda nom, p: np.array([vm.interpoler(k["x"], k[nom], float(v)) for v in p])
    cal = {"n": int(ap_.sum()), "top_100": [round(float(np.exp(t[np.argsort(-Pc[ap_])[:100]]).mean()) / 1e6, 1) for t in (z("moyenne", Pc[ap_]), Y[ap_])], "part_dans_fourchette": round(float(np.mean((Y[ap_] >= z("bas", Pc[ap_])) & (Y[ap_] <= z("haut", Pc[ap_])))), 3),
           "somme_predite_sur_payee": round(float(np.exp(z("moyenne", Pc[ap_])).sum() / np.exp(Y[ap_]).sum()), 3)}
    # part des départs payants, d'après le prix prédit et l'âge ; contrôle : somme attendue contre somme payée, départs libres compris
    pay = recent & (D <= w.fin_tm)
    T = np.array([vm.termes_payant(p, a_) for p, a_ in list(zip(Pc[pay], X[pay, 0])) + list(zip(PL, XL[:, 0]))])
    R = np.r_[np.ones(int(pay.sum())), np.zeros(len(PL))]
    beta = np.zeros(T.shape[1])
    for _ in range(30):                                      # Newton
        m_ = 1 / (1 + np.exp(-T @ beta))
        beta += np.linalg.solve((T * (m_ * (1 - m_))[:, None]).T @ T + 1e-6 * np.eye(len(beta)), T.T @ (R - m_))
    tous = np.r_[Pc[pay], PL]
    att = (1 / (1 + np.exp(-T @ beta))) * np.exp([vm.interpoler(k["x"], k["moyenne"], float(p)) for p in tous])
    verse = np.r_[np.exp(Y[pay]), np.zeros(len(PL))]
    tranches = []
    for z_ in np.array_split(np.argsort(tous), 8):
        tranches.append([round(float(np.exp(tous[z_].mean()) / 1e6), 2), round(float(R[z_].mean()), 2), round(float(att[z_].mean() / 1e6), 2), round(float(verse[z_].mean() / 1e6), 2)])
    couv = ~np.isnan(X[:, vm.VARS.index("min12")])
    seg = {"tous": mesures(Y[recent], Pc[recent]), "matchs_connus": mesures(Y[recent & couv], Pc[recent & couv]), "matchs_inconnus": mesures(Y[recent & ~couv], Pc[recent & ~couv])}
    for i, n in enumerate("GDMA"):
        s = recent & (X[:, 1] == i)
        seg["poste_" + n] = mesures(Y[s], Pc[s])
    doc = {"regle": vj.REGLE, "appris_le": a.jour, "exemples": len(ex), "contrats": contrat["n"], "variables": list(vm.VARS), "base": round(float(g._baseline_prediction.ravel()[0]), 5),
           "contrat": contrat, "payant": [round(float(b_), 5) for b_ in beta], "libres": len(lib), "calibrage": calibrer(Pc[dernier], Y[dernier]), "controle": {"depuis": "2023-06-01", "segments": seg, "calibrage": cal, "tranches": tranches}, "arbres": arbres(g)}
    m = vm.Modele(doc)
    ecart = max(abs(m.brut(list(map(float, x))) - v) for x, v in zip(X[::40], g.predict(X[::40])))
    assert ecart < 5e-3, ecart
    doc["marche_jusqu_au"] = dernier_mercato(auj, D)
    with open(a.sortie, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({k: v for k, v in doc.items() if k not in ("arbres", "variables")}, ensure_ascii=False, indent=1), "écart export", ecart)


if __name__ == "__main__":
    main()
