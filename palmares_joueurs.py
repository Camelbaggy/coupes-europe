#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Palmarès et résultats par saison d'un JOUEUR, calculés (jamais devinés) à partir de :
- sa carrière Wikidata (P54 : club, élément Wikidata du club, année de début / fin, mois quand la date est précise : encyclo_joueurs.py) ;
- les résultats de ses clubs : classements finaux de championnat (`championnats_hist` des fiches, historique_classements.py) et parcours
  européen (`clubs/historique/<id UEFA>.json` ou `championnats/clubs/historique/`, histoire.py) ;
- la preuve de la saison en cours : le joueur figure dans l'effectif d'une fiche et y a joué.

Règle d'attribution d'une saison (décision du propriétaire du 12/12/2026 : « saisons sûres + rapprochements logiques ») :
- passage « 2017–2023 » sans mois : saisons 2017-18 à 2022-23 (année de début = saison qui commence cette année-là ; année de fin = saison
  qui se termine cette année-là) ; sans fin : jusqu'à la saison en cours ;
- mois connu (précision au mois ou au jour) : arrivée de janvier à avril = déjà là à la fin de la saison en cours (2017-01 -> 2016-17 compte ;
  mai / juin = après la fin de saison, comme l'été) ; départ de janvier à avril = parti avant la fin de la saison (2023-01 -> 2022-23 ne
  compte pas ; un départ en mai / juin est une fin de contrat après la saison) ;
- deux clubs revendiquent la même saison (prêt pendant un contrat) : le passage le plus COURT l'emporte ; même durée = saison écartée ;
- saison en cours : le club où le joueur a joué d'après nos matchs l'emporte sur Wikidata (transfert pas encore saisi) ;
- un club de la carrière sans fiche (élément Wikidata inconnu de nos fiches, équipe réserve…) : saison listée sans résultat.
Résultats retenus : rang final de championnat (une ligne portant une mention, ex. « déclassé », n'est ni un titre ni une place d'honneur) ;
coupes d'Europe (vainqueur, finaliste ou tour atteint). Titres = champion (toute division) et victoire en C1, C2, C3, Ligue Conférence,
Supercoupe ; places d'honneur = 2e / 3e d'un championnat, finale perdue, victoire en Intertoto / Coupe des villes de foires / Coupe
intercontinentale (rangées à part par l'UEFA).

    python palmares_joueurs.py --test
"""

import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

REGLE = 2   # 2 : Coupe de France, CdM des clubs, Coupe intercontinentale (FIFA et UEFA) comptées comme titres
TITRES_UEFA = ("C1", "C2", "C3", "LC", "SE", "IC")
NOMS_UEFA = {"C1": "Ligue des champions", "C2": "Coupe des vainqueurs de coupe", "C3": "Ligue Europa", "LC": "Ligue Conférence",
             "SE": "Supercoupe d'Europe", "IT": "Coupe Intertoto", "VF": "Coupe des villes de foires", "IC": "Coupe intercontinentale"}


def libelle(debut: int) -> str:
    return f"{debut}-{(debut + 1) % 100:02d}"


def saisons_entree(e: Dict[str, Any], courante: int) -> List[int]:
    """Années de début des saisons attribuées à un passage de carrière (règle du module) ; [] si le début est inconnu."""
    d = e.get("debut")
    if not isinstance(d, int):
        return []
    premiere = d - 1 if 1 <= (e.get("debut_mois") or 7) <= 4 else d
    f = e.get("fin")
    if f is None:
        derniere = courante
    elif not isinstance(f, int):
        return []
    else:
        derniere = f - 2 if 1 <= (e.get("fin_mois") or 6) <= 4 else f - 1
    derniere = min(derniere, courante)
    return list(range(premiere, derniere + 1))


def attribuer(carriere: List[Dict[str, Any]], courante: int, club_courant: Optional[str] = None) -> Dict[int, int]:
    """{année de début de saison: indice du passage} pour les clubs (sélections exclues). `club_courant` = élément Wikidata du club où le
    joueur a joué cette saison d'après nos matchs (l'emporte pour la saison en cours)."""
    cand: Dict[int, List[Tuple[int, int]]] = {}
    for i, e in enumerate(carriere):
        if e.get("selection"):
            continue
        ss = saisons_entree(e, courante)
        for s in ss:
            cand.setdefault(s, []).append((len(ss), i))
    out: Dict[int, int] = {}
    for s, l in cand.items():
        if s == courante and club_courant:
            l2 = [x for x in l if carriere[x[1]].get("qid") == club_courant]
            if l2:
                out[s] = l2[0][1]
            continue                                     # joué ailleurs d'après nos matchs : aucun passage Wikidata ne l'emporte
        l.sort()
        if len(l) == 1 or l[0][0] < l[1][0]:
            out[s] = l[0][1]
    if club_courant and courante not in out:
        for i, e in enumerate(carriere):
            if e.get("qid") == club_courant and not e.get("selection"):
                out[courante] = i
                break
    return out


def resultats_saison(debut: int, champ: List[Dict[str, Any]], europe: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Résultats d'un club pour une saison : [{comp, nom, lib, classe: titre|honneur|resultat, rang?}]."""
    lab = libelle(debut)
    out: List[Dict[str, Any]] = []
    for b in champ or []:
        for r in b.get("saisons") or []:
            champion = len(r) > 5 and r[5]            # champion d'après le palmarès, même sans tableau lisible (rang inconnu = None)
            if r[0] != lab or not (isinstance(r[1], int) or champion):
                continue
            mention = r[4] if len(r) > 4 and r[4] else None
            if len(r) > 5:            # champion d'après le palmarès (6e valeur) : le rang 1 du tableau n'est jamais présumé champion
                titres = r[5] or 0
                if titres:
                    out.extend({"comp": b.get("ligue"), "nom": b.get("nom"), "lib": "Champion", **({"rang": r[1]} if r[1] else {}), "classe": "titre"} for _ in range(titres))
                    continue
                classe = "resultat" if mention or r[1] == 1 else "honneur" if r[1] in (2, 3) else "resultat"
                lib = ("1er du classement" if r[1] == 1 else f"{r[1]}e") + (f" ({mention})" if mention else "")
            else:
                classe = "resultat" if mention else "titre" if r[1] == 1 else "honneur" if r[1] in (2, 3) else "resultat"
                lib = ("Champion" if r[1] == 1 else f"{r[1]}e") + (f" ({mention})" if mention else "")
            out.append({"comp": b.get("ligue"), "nom": b.get("nom"), "lib": lib, "rang": r[1], "classe": classe})
    if europe:
        tours = europe.get("tours") or []
        for e in europe.get("ed") or []:
            if e.get("s") != lab:
                continue
            c = e.get("c")
            if e.get("i") == "V":
                lib, classe = "Vainqueur", "titre" if c in TITRES_UEFA else "honneur"
            elif e.get("i") == "D":
                lib, classe = "Finaliste", "honneur"
            else:
                t = e.get("t")
                lib, classe = (tours[t] if isinstance(t, int) and 0 <= t < len(tours) else ""), "resultat"
                if not lib:
                    continue
            nom = NOMS_UEFA.get(c) or ((europe.get("comp") or {}).get(c) or {}).get("nom") or c
            out.append({"comp": c, "nom": nom, "lib": lib, "classe": classe})
    return out


def palmares(carriere: List[Dict[str, Any]], courante: int, club_courant: Optional[str],
             fiche_de: Callable[[str], Optional[Dict[str, Any]]],
             autres: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> Optional[Dict[str, Any]]:
    """Palmarès d'un joueur. `fiche_de(qid)` -> {id, nom, champ (championnats_hist), europe (fichier histoire.py ou None)} ou None.
    `autres` = {élément Wikidata du club: [{s, comp, nom, lib, classe}]} (finales Wikipédia : finales_wiki.par_qid), rattachées par l'élément seul.
    Renvoie {regle, titres, honneurs, saisons} (saisons de la plus récente à la plus ancienne) ou None sans saison attribuée."""
    att = attribuer(carriere or [], courante, club_courant)
    if not att:
        return None
    saisons, titres, honneurs = [], [], []
    for s in sorted(att, reverse=True):
        e = carriere[att[s]]
        f = fiche_de(e.get("qid")) if e.get("qid") else None
        res = resultats_saison(s, f.get("champ") or [], f.get("europe")) if f else []
        if s == courante:
            res = [r for r in res if r["classe"] in ("titre", "honneur") and r["comp"] in NOMS_UEFA]   # saison en cours : finales déjà jouées
        res += [{k: v for k, v in x.items() if k != "s"} for x in (autres or {}).get(e.get("qid") or "", []) if x.get("s") == libelle(s)]
        ligne = {"s": libelle(s), "club": e.get("club"), **({"fiche": f["id"]} if f else {}),
                 **({"en_cours": True} if s == courante else {}), "r": [{k: v for k, v in r.items() if k != "classe"} | {"cl": r["classe"]} for r in res]}
        saisons.append(ligne)
        for r in res:
            x = {"s": libelle(s), "club": e.get("club"), **({"fiche": f["id"]} if f else {}), "comp": r["comp"], "nom": r["nom"], "lib": r["lib"]}
            if r["classe"] == "titre":
                titres.append(x)
            elif r["classe"] == "honneur":
                honneurs.append(x)
    return {"regle": REGLE, "titres": titres, "honneurs": honneurs, "saisons": saisons}


def _test() -> None:
    champ = [{"ligue": "bel", "nom": "Pro League", "saisons": [["2022-23", 1, 18, 75, "", 0], ["2023-24", 2, 16, 50, "", 1],
                                                              ["2024-25", 1, 16, 60, "", None], ["2021-22", 2, 18, 60, "", 2]]}]
    assert [(x["lib"], x["classe"]) for x in resultats_saison(2022, champ, None)] == [("1er du classement", "resultat")]
    assert [(x["lib"], x["classe"]) for x in resultats_saison(2023, champ, None)] == [("Champion", "titre")]
    assert [x["classe"] for x in resultats_saison(2024, champ, None)] == ["resultat"]          # champion inconnu : pas de titre
    assert resultats_saison(2016, [{"ligue": "bel", "nom": "Pro League", "saisons": [["2016-17", None, None, None, "", 1]]}], None) == [{"comp": "bel", "nom": "Pro League", "lib": "Champion", "classe": "titre"}]
    assert [x["classe"] for x in resultats_saison(2021, champ, None)] == ["titre", "titre"]    # deux tournois gagnés
    e = {"club": "PSG", "qid": "Q1", "debut": 2017, "fin": 2023}
    assert saisons_entree(e, 2026) == list(range(2017, 2023)), saisons_entree(e, 2026)
    assert saisons_entree({**e, "debut_mois": 1}, 2026)[0] == 2016                 # arrivé en janvier : déjà là à la fin de 2016-17
    assert saisons_entree({**e, "fin_mois": 1}, 2026)[-1] == 2021                  # parti en janvier 2023 : 2022-23 ne compte pas
    assert saisons_entree({**e, "fin_mois": 7}, 2026)[-1] == 2022 and saisons_entree({**e, "fin_mois": 6}, 2026)[-1] == 2022
    assert saisons_entree({"club": "PSG", "debut": 2024, "debut_mois": 6}, 2026)[0] == 2024     # arrivé en juin : saison suivante
    assert saisons_entree({"club": "X", "debut": 2024}, 2026) == [2024, 2025, 2026]
    assert saisons_entree({"club": "X"}, 2026) == []
    # prêt pendant un contrat : le passage le plus court l'emporte ; durées égales : écartée
    car = [{"club": "A", "qid": "QA", "debut": 2015, "fin": 2020}, {"club": "B", "qid": "QB", "debut": 2017, "fin": 2018},
           {"club": "Fr", "qid": "QF", "debut": 2016, "selection": True}, {"club": "C", "qid": "QC", "debut": 2020, "fin": 2021},
           {"club": "D", "qid": "QD", "debut": 2020, "fin": 2021}]
    a = attribuer(car, 2026)
    assert a[2017] == 1 and a[2016] == 0 and 2020 not in a and 2019 in a, a
    # saison en cours : nos matchs l'emportent
    car2 = [{"club": "A", "qid": "QA", "debut": 2020}, {"club": "B", "qid": "QB", "debut": 2026}]
    assert attribuer(car2, 2026, "QB")[2026] == 1 and attribuer(car2, 2026, "QZ").get(2026) is None
    champ = [{"ligue": "fl1", "nom": "Ligue 1", "saisons": [["2018-19", 1, 20, 91], ["2019-20", 2, 20, 50], ["1992-93", 1, 20, 53, "déclassé"]]}]
    europe = {"tours": ["Quarts de finale", "Finale"], "comp": {"C1": {"nom": "Ligue des champions"}},
              "ed": [{"s": "2019-20", "c": "C1", "t": 1, "i": "D"}, {"s": "2018-19", "c": "C1", "t": 0}, {"s": "2018-19", "c": "IT", "i": "V"}]}
    r = resultats_saison(2018, champ, europe)
    assert [(x["lib"], x["classe"]) for x in r] == [("Champion", "titre"), ("Quarts de finale", "resultat"), ("Vainqueur", "honneur")], r
    assert resultats_saison(1992, champ, None)[0]["classe"] == "resultat"        # mention « déclassé » : jamais un titre
    fiches = {"QA": {"id": "espn-1", "nom": "A", "champ": champ, "europe": europe}}
    p = palmares([{"club": "A", "qid": "QA", "debut": 2018, "fin": 2020}, {"club": "Réserve", "debut": 2017, "fin": 2018}], 2026, None, fiches.get)
    assert [x["s"] for x in p["saisons"]] == ["2019-20", "2018-19", "2017-18"], p["saisons"]
    assert [(t["s"], t["lib"]) for t in p["titres"]] == [("2018-19", "Champion")], p["titres"]
    assert [(t["s"], t["lib"]) for t in p["honneurs"]] == [("2019-20", "2e"), ("2019-20", "Finaliste"), ("2018-19", "Vainqueur")], p["honneurs"]
    assert p["saisons"][2]["r"] == [] and "fiche" not in p["saisons"][2]
    # saison en cours : seulement les finales déjà jouées (Supercoupe gagnée en août)
    eu2 = {"tours": ["Finale"], "ed": [{"s": "2026-27", "c": "SE", "t": 0, "i": "V"}, {"s": "2026-27", "c": "C1", "t": 0}]}
    p2 = palmares([{"club": "A", "qid": "QA", "debut": 2026}], 2026, "QA", {"QA": {"id": "x", "champ": [], "europe": eu2}}.get)
    assert [(t["comp"], t["lib"]) for t in p2["titres"]] == [("SE", "Vainqueur")] and p2["saisons"][0]["en_cours"]
    assert palmares([], 2026, None, fiches.get) is None
    # finales Wikipédia (Coupe de France, CdM des clubs) rattachées par l'élément, même sans fiche ; « Réserve » sans élément : rien
    autres = {"QR": [{"s": "2017-18", "comp": "cdf", "nom": "Coupe de France", "lib": "Vainqueur", "classe": "titre"},
                     {"s": "2015-16", "comp": "cdf", "nom": "Coupe de France", "lib": "Finaliste", "classe": "honneur"}]}
    p3 = palmares([{"club": "R", "qid": "QR", "debut": 2017, "fin": 2019}], 2026, None, fiches.get, autres)
    assert [(t["s"], t["comp"]) for t in p3["titres"]] == [("2017-18", "cdf")] and not p3["honneurs"] and "fiche" not in p3["saisons"][1], p3
    print("[OK] palmares_joueurs : tests passés")


if __name__ == "__main__":
    if "--test" in sys.argv:
        _test()
