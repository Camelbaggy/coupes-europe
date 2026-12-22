#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mesure (lecture seule) de la fragmentation des « clubs les plus titrés » des historiques de championnats, AVANT / APRÈS l'identité de
club (`historique_classements.identifier_fichier`) : pour chaque championnat, nombre de lignes du palmarès, nombre de clubs dont les titres
sont éclatés sur plusieurs lignes, et liste des réunions à faire contrôler par un humain.

    python tools/mesure_identites_historiques.py --donnees DIR [--ligues ksa,bel] [--detail] [--json sortie.json]

AVANT = la règle de la page avant le lot 2 (fiche ESPN / FotMob de la ligne, sinon lien `liens_historique.json`, sinon article, sinon nom) ;
APRÈS = `cle` de l'historique. Rien n'est écrit dans DIR. Un titre est compté comme dans la page : 1er de chaque tableau, hors mention
« déclassé » / « retiré ».
"""
import argparse
import copy
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import historique_classements as H  # noqa: E402

TOTAUX_CONNUS = {   # repères de culture générale pour juger les totaux (jamais utilisés par le code) : (ligue, mot du nom) -> titres attendus (ordre de grandeur)
    ("bel", "anderlecht"): 34, ("sa", "milan"): 19, ("fl1", "paris"): 14, ("ksa", "hilal"): 19, ("por", "benfica"): 38, ("por", "porto"): 30,
    ("ned", "ajax"): 36, ("liga", "real madrid"): 36, ("bl", "bayern"): 34, ("egy", "ahly"): 44, ("uru", "pe"): 51, ("crc", "saprissa"): 37,
}


def _lire(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _mots(nom):
    s = unicodedata.normalize("NFKD", nom or "").encode("ascii", "ignore").decode().lower()
    return {m for m in re.split(r"[^a-z0-9]+", s) if len(m) > 2}


def cle_avant(r, liens):
    """Règle de la page avant le lot 2 (index.html, generalLigueHtml)."""
    i = ("fm-" + str(r["fm_id"])) if r.get("fm_id") else (("espn-" + str(r["espn_id"])) if r.get("espn_id") else liens.get(r.get("club_wiki")))
    return i or (("w" + r["club_wiki"]) if r.get("club_wiki") else "n" + r["club"])


def titres_lignes(fichier):
    """[(saison, ligne)] des titres comptés (1er de chaque tableau affiché, hors titre retiré), de la saison la plus récente à la plus ancienne."""
    out = []
    for s in sorted(fichier["saisons"], reverse=True):
        for tab in H._tableaux_page(fichier["saisons"][s]):
            r = next((z for z in tab if z.get("rang") == 1), None)
            if r and not re.search(r"d[ée]class|retir", r.get("mention") or "", re.I):
                out.append((s, r))
    return out


def charger_noms_nus(fichier, cache, verifier=True):
    """Ajoute au cache les noms nus résolus (fichier JSON {« langue|nom »: [qid, homonymie, titre, manquant, redirige]} produit par une sonde
    MediaWiki) : seulement les redirections vers un élément qui est un club de football (SPARQL, `encyclo_ligues.verifier_clubs`)."""
    import encyclo_ligues
    brut = _lire(fichier) or {}
    cand = {k: v for k, v in brut.items() if v[0] and not v[1] and not v[3] and v[4]}
    verif = encyclo_ligues.verifier_clubs(sorted({v[0] for v in cand.values()})) if verifier else {}
    n = 0
    for k, v in cand.items():
        if (verif or {}).get(v[0]):
            cache[k] = {"qid": v[0], "titre": v[2], "redirige": True, "club": True}
            n += 1
    return n


def mesurer(donnees, ligues=None, cache=None, liens=None, noms_nus=None):
    cache = cache if cache is not None else (_lire(os.path.join(donnees, "championnats", "clubs", "wiki_qid.json")) or {})
    nus_tout = H.noms_nus_par_ligue({lg: _lire(os.path.join(donnees, "championnats", "historique", lg + ".json")) for lg in
                                     [n[:-5] for n in os.listdir(os.path.join(donnees, "championnats", "historique")) if n.endswith(".json") and n != "index.json"]}, cache) if noms_nus else {}
    liens = liens if liens is not None else (_lire(os.path.join(donnees, "championnats", "clubs", "liens_historique.json")) or {})
    rapport = {}
    for nom in sorted(os.listdir(os.path.join(donnees, "championnats", "historique"))):
        lg = nom[:-5]
        if not nom.endswith(".json") or nom == "index.json" or (ligues and lg not in ligues):
            continue
        f0 = _lire(os.path.join(donnees, "championnats", "historique", nom))
        L = liens.get(lg, {})
        f = copy.deepcopy(f0)
        for sv in f["saisons"].values():
            for tab in H._tableaux_saison(sv):
                for r in tab:
                    r["_k0"] = cle_avant(r, L)                       # clé de la page AVANT, posée sur la ligne d'origine
        nettoyage = H.assainir_fichier(f)
        res = H.identifier_fichier(f, cache, L, None, nus_tout.get(lg))
        avant, apres = {}, {}
        for s, r in titres_lignes(f):
            avant.setdefault(r["_k0"], []).append(s)
            x = apres.setdefault(r["cle"], {"anciennes": set(), "n": 0, "noms": set()})
            x["n"] += 1
            x["anciennes"].add(r["_k0"])
            x["noms"].add(r["club"])
        fragmentes = {c: x for c, x in apres.items() if len(x["anciennes"]) > 1}
        top5_avant = sorted(((len(v), k) for k, v in avant.items()), reverse=True)[:5]
        top5_apres = sorted(((x["n"], f["clubs"].get(c, {}).get("nom", c)) for c, x in apres.items()), reverse=True)[:5]
        fusions = [fu for fu in res["fusions"] if fu["cle"] in apres]
        suspects = []
        for fu in fusions:
            noms = list(fu["noms"])
            sans_mot_commun = [(a, b) for i, a in enumerate(noms) for b in noms[i + 1:] if not (_mots(a) & _mots(b))]
            seulement_qid = not (fu["espn"] or fu["fm"])
            if sans_mot_commun and (seulement_qid or len(fu["preuves"]) <= 2):
                suspects.append({"cle": fu["cle"], "noms": noms, "paires_sans_mot_commun": sans_mot_commun[:3], "preuves": fu["preuves"],
                                 "titres": f["clubs"].get(fu["cle"], {}).get("titres")})
        rapport[lg] = {"lignes_avant": len(avant), "lignes_apres": len(apres), "clubs_fragmentes": len(fragmentes),
                       "titres": sum(len(v) for v in avant.values()), "nettoyage": nettoyage, "conflits": res["conflits"], "collisions": res["collisions"],
                       "top5_avant": top5_avant, "top5_apres": top5_apres, "suspects": suspects,
                       "fragmentes": {c: {"titres": x["n"], "noms": sorted(x["noms"]), "lignes_avant": len(x["anciennes"])} for c, x in sorted(fragmentes.items())},
                       "fusions_titrees": [{"cle": fu["cle"], "noms": list(fu["noms"]), "preuves": fu["preuves"], "qid": fu["qid"]} for fu in fusions],
                       "par_redirection": sorted({r["club"] + " -> " + r["qid"] for t in [H._tableaux_saison(sv) for sv in f["saisons"].values()] for tab in t for r in tab if r.get("qid_preuve")}),
                       "clubs": {c: dict(v) for c, v in f.get("clubs", {}).items()}}
    return rapport


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--donnees", required=True)
    ap.add_argument("--ligues", default="")
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--json", default="")
    ap.add_argument("--noms-resolus", default="", help="noms nus résolus par MediaWiki (redirections vers un club)")
    a = ap.parse_args()
    cache = _lire(os.path.join(a.donnees, "championnats", "clubs", "wiki_qid.json")) or {}
    if a.noms_resolus:
        print(f"{charger_noms_nus(a.noms_resolus, cache)} nom(s) nu(s) = redirection vers un club vérifié")
    rap = mesurer(a.donnees, [x for x in a.ligues.split(",") if x] or None, cache=cache, noms_nus=bool(a.noms_resolus))
    tot_av = tot_ap = tot_fr = 0
    print(f"{'ligue':6} {'lignes avant':>12} {'après':>6} {'clubs fragmentés':>17}  top 5 après")
    for lg, r in rap.items():
        tot_av += r["lignes_avant"]; tot_ap += r["lignes_apres"]; tot_fr += r["clubs_fragmentes"]
        print(f"{lg:6} {r['lignes_avant']:12} {r['lignes_apres']:6} {r['clubs_fragmentes']:17}  " + ", ".join(f"{n} {t}" for t, n in [(a_[0], a_[1]) for a_ in r["top5_apres"]]))
        if a.detail:
            for c, x in r["fragmentes"].items():
                print(f"       {c}: {x['titres']} titres, {x['lignes_avant']} lignes avant : {x['noms']}")
    print(f"TOTAL : {tot_av} lignes de palmarès avant, {tot_ap} après ; {tot_fr} clubs fragmentés réunis ; "
          f"{sum(1 for r in rap.values() if r['clubs_fragmentes'])} championnats concernés sur {len(rap)}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(rap, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
