#!/usr/bin/env python3
"""Index de RECHERCHE des joueurs (onglet Joueurs de la page, demande du propriétaire du 13/12/2026).

Un joueur n'est indexé que s'il a une fiche ouvrable par la page :
- joueur d'un effectif de club : fiches de championnat (donnees-football `championnats/clubs/<id>.json`, lues sur le disque) et fiches
  UEFA des coupes d'Europe (coupes-europe `clubs/<id>.json`, lues sur GitHub) ; un club des deux mondes (`uefa_id` de l'index des
  championnats) est FUSIONNÉ exactement comme le fait la page (`fusionnerFiches` d'index.html) : joueur UEFA et joueur ESPN rapprochés par
  la date de naissance ET un mot du nom (> 2 lettres), sinon deux joueurs distincts ;
- joueur international sans fiche de club (`internationales/fiches/joueurs/index.json`) : rapproché d'un joueur de club par le MÊME
  identifiant (ou l'`alias` publié), ou par un club commun (identifiant de fiche) + un mot du nom en commun ; sinon entrée à part.
Rien n'est deviné : sans preuve, deux entrées restent distinctes.

Sortie (donnees-football) `championnats/recherche_joueurs/<lettre>.json` : une entrée par joueur, rangée sous la PREMIÈRE LETTRE DE
CHACUN des mots de son nom (« Kylian Mbappé » dans k.json et m.json ; chiffres et autres : `_.json`), `etat.json` {maj, joueurs, sources}.
Entrée compacte : {n nom, c fiche de club + p joueur (ouverture par l'effectif) | i fiche internationale, ids, cn nom du club, d drapeau de
nationalité, po poste G/D/M/A, fr si français, ph photo UEFA}. Reconstruit au plus toutes les 6 h (`fiches_ligues.construire`, jamais
bloquant) ; une source illisible = fichiers précédents gardés.

Tests : python recherche_joueurs.py --test (sans réseau).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional

COUPES_BASE = "https://raw.githubusercontent.com/Camelbaggy/coupes-europe/main/clubs/"
DOSSIER = os.path.join("championnats", "recherche_joueurs")
INTERVALLE_H = 6
POSTES = {"GOALKEEPER": "G", "DEFENDER": "D", "MIDFIELDER": "M", "FORWARD": "A", "Gardien": "G", "Défenseur": "D", "Milieu": "M", "Attaquant": "A"}


def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def mots_nom(n: str) -> set:
    """Miroir de `motsNom` d'index.html (fusion des fiches) : minuscules, sans accents, mots de plus de 2 lettres a-z."""
    return {w for w in re.split(r"[^a-z]+", _sans_accents(str(n or "")).lower()) if len(w) > 2}


def lettres(n: str) -> List[str]:
    """Fichiers où ranger un nom : première lettre (a-z) de chaque mot normalisé, `_` sinon."""
    out = []
    for w in re.split(r"[^a-z0-9]+", _sans_accents(str(n or "")).lower()):
        if not w:
            continue
        l = w[0] if "a" <= w[0] <= "z" else "_"
        if l not in out:
            out.append(l)
    return out


def _photo(j: Dict[str, Any]) -> Optional[str]:
    """Seules les photos officielles des sources de match (UEFA) vont dans la liste ; les photos Commons exigent leur crédit (fiche seulement)."""
    p = j.get("photo")
    return p if isinstance(p, str) and p.startswith("https://img.uefa.com/") else None


def entree_club(j: Dict[str, Any], club_id: str, club_nom: str, ids: Optional[List[str]] = None) -> Dict[str, Any]:
    e: Dict[str, Any] = {"n": j.get("nom") or j.get("nom_court") or "", "c": str(club_id), "p": str(j["id"]), "cn": club_nom}
    if ids and len(ids) > 1:
        e["ids"] = ids
    if j.get("drapeau"):
        e["d"] = j["drapeau"]
    po = POSTES.get(j.get("poste") or "")
    if po:
        e["po"] = po
    if j.get("pays") == "FRA":
        e["fr"] = 1
    ph = _photo(j)
    if ph:
        e["ph"] = ph
    if j.get("naissance"):
        e["_nais"] = j["naissance"]
    return e


def fusion_effectifs(u: Optional[List[Dict[str, Any]]], l: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Effectif d'un club des deux mondes, comme `fusionnerFiches` : base UEFA, joueur ESPN rapproché par naissance + mot du nom ;
    chaque joueur porte `ids` (tous ses identifiants)."""
    eff = [dict(j, ids=[str(j["id"])]) for j in (u or []) if j.get("id") is not None]
    n_uefa = len(eff)
    for e in l or []:
        if e.get("id") is None:
            continue
        mots = mots_nom(e.get("nom"))
        j = e.get("naissance") and next((x for x in eff[:n_uefa] if len(x["ids"]) == 1 and x.get("naissance") == e["naissance"]
                                         and mots_nom(x.get("nom")) & mots), None)
        if j:
            j["ids"] = [j["ids"][0], str(e["id"])]
            if not j.get("pays") and e.get("pays"):
                j["pays"] = e["pays"]
        else:
            eff.append(dict(e, ids=[str(e["id"])]))
    return eff


def construire_entrees(ligues: Dict[str, Dict[str, Any]], coupes: Dict[str, Dict[str, Any]], intl: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`ligues` / `coupes` : {id de fiche: fiche (avec `effectif`)} ; `ligues` porte `uefa_id` (club des deux mondes) ; `intl` = index publié
    des joueurs internationaux. Fonction pure."""
    entrees: List[Dict[str, Any]] = []
    par_id: Dict[str, Dict[str, Any]] = {}
    par_club: Dict[str, List[Dict[str, Any]]] = {}
    vus_uefa = set()

    def ajouter(e: Dict[str, Any], ids: List[str], clubs: List[str]) -> None:
        if any(i in par_id for i in ids):   # même joueur déjà indexé (deux clubs ne le revendiquent pas deux fois)
            return
        entrees.append(e)
        for i in ids:
            par_id[i] = e
        for c in clubs:
            par_club.setdefault(c, []).append(e)

    for lid, l in sorted(ligues.items()):
        uid = str(l.get("uefa_id") or "")
        u = coupes.get(uid) if uid else None
        if u is not None:
            vus_uefa.add(uid)
            club_nom = l.get("nom") if not re.fullmatch(r"[A-Z0-9]{2,4}", l.get("nom") or "") else (u.get("nom_officiel") or u.get("nom"))
            ouvrir = uid
        else:
            club_nom, ouvrir = l.get("nom") or lid, lid
        for j in fusion_effectifs(u.get("effectif") if u else None, l.get("effectif")):
            ajouter(entree_club(j, ouvrir, club_nom or "", j["ids"]), j["ids"], [lid] + ([uid] if u is not None else []))
    for uid, u in sorted(coupes.items()):
        if uid in vus_uefa:
            continue
        for j in fusion_effectifs(u.get("effectif"), None):
            ajouter(entree_club(j, uid, u.get("nom") or uid), j["ids"], [uid])
    if intl:
        alias = {str(k): str(v) for k, v in (intl.get("alias") or {}).items()}
        for j in intl.get("joueurs") or []:
            iid = str(j.get("id") or "")
            if not iid:
                continue
            cands = [iid] + [k for k, v in alias.items() if v == iid] + ([alias[iid]] if iid in alias else [])
            e = next((par_id[c] for c in cands if c in par_id), None)
            if e is None:   # club commun (identifiant de fiche) + un mot du nom en commun, un seul candidat
                mots = mots_nom(j.get("nom"))
                trouves = {id(x): x for eq in (j.get("equipes") or []) if eq.get("type") == "club"
                           for x in par_club.get(str(eq.get("id")), []) if mots & mots_nom(x["n"])}
                if len(trouves) == 1:
                    e = next(iter(trouves.values()))
            if e is not None:
                e.setdefault("ids", [e["p"]])
                for c in cands:
                    if c not in e["ids"]:
                        e["ids"].append(c)
                    par_id[c] = e
                if j.get("drapeau") and not e.get("d"):
                    e["d"] = j["drapeau"]
                if j.get("drapeau") == "fr":
                    e["fr"] = 1
                continue
            sel = next((eq for eq in (j.get("equipes") or []) if eq.get("type") == "selection"), None)
            club = next((eq for eq in (j.get("equipes") or []) if eq.get("type") == "club"), None)
            x: Dict[str, Any] = {"n": j.get("nom") or "", "i": iid, "cn": (club or sel or {}).get("nom", "")}
            if j.get("naissance"):
                x["_nais"] = j["naissance"]
            if j.get("drapeau"):
                x["d"] = j["drapeau"]
            po = POSTES.get(j.get("poste") or "")
            if po:
                x["po"] = po
            if j.get("drapeau") == "fr" or (sel and sel.get("id") == "FRA"):
                x["fr"] = 1
            ph = _photo(j)
            if ph:
                x["ph"] = ph
            ajouter(x, cands, [])
    entrees = fusion_naissance(fusion_meme_club(entrees))
    for e in entrees:
        e.pop("_nais", None)
        if "ids" in e and len(e["ids"]) <= 1:
            del e["ids"]
    return [e for e in entrees if e["n"]]


def meme_nom(a: str, b: str) -> bool:
    """Tous les mots (> 2 lettres) du nom le plus court se retrouvent dans l'autre."""
    ma, mb = mots_nom(a), mots_nom(b)
    if not ma or not mb:
        return False
    petit, grand = (ma, mb) if len(ma) <= len(mb) else (mb, ma)
    return petit <= grand


def _ids(e: Dict[str, Any]) -> List[str]:
    return e.get("ids") or [e.get("p") or e.get("i")]


def fusion_meme_club(entrees: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Même fiche de club, nom IDENTIQUE (sans accents ni casse), un seul côté avec une date de naissance (ESPN n'en publie pas pour certains
    jeunes) : une seule personne. Deux entrées avec deux naissances différentes restent distinctes."""
    groupes: Dict[tuple, List[Dict[str, Any]]] = {}
    for e in entrees:
        if "c" in e:
            groupes.setdefault((e["c"], " ".join(sorted(mots_nom(e["n"])))), []).append(e)
    retires = set()
    for (c, nom), g in groupes.items():
        if len(g) != 2 or not nom:
            continue
        a, b = g
        if a.get("_nais") and b.get("_nais"):
            continue
        garde, autre = (a, b) if a.get("_nais") else (b, a)
        garde["ids"] = _ids(garde) + [i for i in _ids(autre) if i not in _ids(garde)]
        for k in ("ph", "d", "fr", "po"):
            if autre.get(k) and not garde.get(k):
                garde[k] = autre[k]
        retires.add(id(autre))
    return [e for e in entrees if id(e) not in retires]


def fusion_naissance(entrees: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Même joueur listé deux fois (deux clubs, club + fiche internationale, deux fiches internationales) : MÊME date de naissance
    (au jour) + tous les mots du nom le plus court dans l'autre, et un seul candidat. On garde l'entrée de club (championnat d'abord :
    effectif actuel), complétée des identifiants, de la photo, du drapeau et de la marque « français » de l'autre."""
    def rang(e: Dict[str, Any]) -> int:
        if "i" in e:
            return 0
        return 2 if any(str(i).startswith("espn-") for i in _ids(e)) else 1
    par_nais: Dict[str, List[Dict[str, Any]]] = {}
    for e in entrees:
        if e.get("_nais") and len(e["_nais"]) == 10:
            par_nais.setdefault(e["_nais"], []).append(e)
    retires = set()
    for groupe in par_nais.values():
        if len(groupe) < 2:
            continue
        for e in sorted(groupe, key=rang):           # les moins bonnes d'abord : chacune cherche UN partenaire meilleur ou égal
            if id(e) in retires:
                continue
            cands = [x for x in groupe if x is not e and id(x) not in retires and meme_nom(e["n"], x["n"])]
            if len(cands) != 1:
                continue
            x = cands[0]
            garde, autre = (x, e) if rang(x) >= rang(e) else (e, x)
            ids = _ids(garde) + [i for i in _ids(autre) if i not in _ids(garde)]
            if len(ids) > 1 and "i" not in garde:
                garde["ids"] = ids
            for k in ("ph", "d", "fr", "po"):
                if autre.get(k) and not garde.get(k):
                    garde[k] = autre[k]
            retires.add(id(autre))
    return [e for e in entrees if id(e) not in retires]


def repartir(entrees: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for e in sorted(entrees, key=lambda x: (_sans_accents(x["n"]).lower(), x.get("c", ""), x.get("p", x.get("i", "")))):
        for l in lettres(e["n"]):
            out.setdefault(l, []).append(e)
    return out


def _lire(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _ecrire(chemin: str, data: Any) -> bool:
    texte = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    try:
        with open(chemin, encoding="utf-8") as f:
            if f.read().strip() == texte:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte + "\n")
    return True


def _get_json(url: str) -> Any:
    from netutil import fetch_json
    return fetch_json(url)


def construire(donnees: str, maintenant: Optional[dt.datetime] = None, get: Callable[[str], Any] = _get_json, forcer: bool = False,
               pause: float = 0.15, coupes: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Reconstruit l'index dans `donnees`/championnats/recherche_joueurs/ ; None si rien n'est fait (trop tôt, source illisible).
    `coupes` = dossier du dépôt coupes-europe (fiches `clubs/` lues sur le disque) ; sinon lues sur GitHub."""
    if coupes:
        dossier_coupes = coupes
        get, pause = (lambda url: _lire(os.path.join(dossier_coupes, "clubs", url[len(COUPES_BASE):]))), 0
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    dossier = os.path.join(donnees, DOSSIER)
    etat = _lire(os.path.join(dossier, "etat.json")) or {}
    if not forcer and etat.get("maj"):
        try:
            if maintenant - dt.datetime.fromisoformat(etat["maj"].replace("Z", "+00:00")) < dt.timedelta(hours=INTERVALLE_H):
                return None
        except ValueError:
            pass
    idx = _lire(os.path.join(donnees, "championnats", "clubs", "index.json")) or {}
    ligues: Dict[str, Dict[str, Any]] = {}
    for c in idx.get("clubs") or []:
        f = _lire(os.path.join(donnees, c.get("fichier") or ""))
        if f and c.get("id"):
            ligues[str(c["id"])] = {"nom": c.get("nom") or f.get("nom"), "uefa_id": c.get("uefa_id"), "effectif": f.get("effectif") or []}
    ci = get(COUPES_BASE + "index.json") or {}
    coupes: Dict[str, Dict[str, Any]] = {}
    echecs = 0
    for c in ci.get("clubs") or []:
        f = get(COUPES_BASE + str(c.get("fichier") or f"{c.get('id')}.json").split("/")[-1])
        if f and f.get("effectif") is not None:
            coupes[str(c["id"])] = {"nom": c.get("nom"), "nom_officiel": c.get("nom_officiel"), "effectif": f["effectif"]}
        else:
            echecs += 1
        time.sleep(pause)
    n_coupes = len(ci.get("clubs") or [])
    if len(ligues) < 50 or n_coupes < 50 or echecs > n_coupes // 10:
        print(f"[RECHERCHE] sources incomplètes ({len(ligues)} clubs de championnat, {len(coupes)}/{n_coupes} fiches UEFA) : index précédent conservé")
        return None
    intl = _lire(os.path.join(donnees, "internationales", "fiches", "joueurs", "index.json"))
    if intl:   # naissances lues dans les fiches internationales (l'index léger ne les porte pas)
        nais = {}
        dj = os.path.join(donnees, "internationales", "fiches", "joueurs")
        for nom in sorted(os.listdir(dj)):
            if re.fullmatch(r"\d\d\.json", nom):
                for k, j in ((_lire(os.path.join(dj, nom)) or {}).get("joueurs") or {}).items():
                    if isinstance(j, dict) and j.get("naissance"):
                        nais[str(j.get("id") or k)] = j["naissance"]
        for j in intl.get("joueurs") or []:
            if str(j.get("id")) in nais:
                j["naissance"] = nais[str(j["id"])]
    entrees = construire_entrees(ligues, coupes, intl)
    parts = repartir(entrees)
    for l, liste in parts.items():
        _ecrire(os.path.join(dossier, l + ".json"), liste)
    for nom in os.listdir(dossier):   # lettre devenue vide
        if nom.endswith(".json") and nom not in ("etat.json",) and nom[:-5] not in parts:
            os.remove(os.path.join(dossier, nom))
    etat = {"maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), "joueurs": len(entrees), "francais": sum(1 for e in entrees if e.get("fr")),
            "sources": {"championnats": len(ligues), "coupes": len(coupes), "internationaux": len((intl or {}).get("joueurs") or [])},
            "lettres": sorted(parts)}
    _ecrire(os.path.join(dossier, "etat.json"), etat)
    print(f"[RECHERCHE] {len(entrees)} joueurs indexés ({etat['francais']} français), {len(parts)} fichiers")
    return etat


def _test() -> None:
    assert lettres("Kylian Mbappé") == ["k", "m"] and lettres("N'Golo Kanté") == ["n", "g", "k"] and lettres("2 de Mayo") == ["_", "d", "m"]
    assert mots_nom("Kylian Mbappé Lottin") == {"kylian", "mbappe", "lottin"}
    u = [{"id": 1, "nom": "Kylian Mbappé", "naissance": "1998-12-20", "pays": "FRA", "drapeau": "fr", "poste": "FORWARD",
          "photo": "https://img.uefa.com/x/1.jpg"},
         {"id": 2, "nom": "Jude Bellingham", "naissance": "2003-06-29", "pays": "ENG", "drapeau": "gb-eng", "poste": "MIDFIELDER"}]
    l = [{"id": "espn-9", "nom": "Kylian Mbappe", "naissance": "1998-12-20", "pays": "FRA", "poste": "FORWARD"},
         {"id": "espn-8", "nom": "Arda Güler", "naissance": "2005-02-25", "poste": "MIDFIELDER"},
         {"id": "espn-7", "nom": "Jude Bellingham", "naissance": "2003-06-30"}]   # naissance différente : jamais fusionné
    eff = fusion_effectifs(u, l)
    assert [j["ids"] for j in eff] == [["1", "espn-9"], ["2"], ["espn-8"], ["espn-7"]], [j["ids"] for j in eff]
    ligues = {"espn-86": {"nom": "Real Madrid", "uefa_id": "50051", "effectif": l},
              "espn-160": {"nom": "PSG", "uefa_id": "52747", "effectif": [{"id": "espn-5", "nom": "Ousmane Dembélé", "pays": "FRA", "drapeau": "fr"}]},
              "espn-1": {"nom": "Lens", "effectif": [{"id": "espn-3", "nom": "Robin Risser", "pays": "FRA", "drapeau": "fr", "poste": "GOALKEEPER"}]}}
    coupes = {"50051": {"nom": "Real Madrid", "effectif": u}, "52747": {"nom": "Paris", "nom_officiel": "Paris Saint-Germain", "effectif": []},
              "7": {"nom": "Club Brugge", "effectif": [{"id": 70, "nom": "Hans Vanaken", "drapeau": "be"}]}}
    intl = {"alias": {"espn-100": "1"}, "joueurs": [
        {"id": "1", "nom": "Kylian Mbappé", "equipes": [{"id": "FRA", "type": "selection", "nom": "France"}], "drapeau": "fr"},   # même id
        {"id": "espn-200", "nom": "Arda Guler", "equipes": [{"id": "espn-86", "type": "club"}], "drapeau": "tr"},              # club + nom
        {"id": "espn-300", "nom": "Teuira Tehau", "equipes": [{"id": "TAH", "type": "selection", "nom": "Tahiti"}], "drapeau": "pf", "poste": "Attaquant"}]}
    E = construire_entrees(ligues, coupes, intl)
    par = {e["n"]: e for e in E}
    assert par["Kylian Mbappé"] == {"n": "Kylian Mbappé", "c": "50051", "p": "1", "cn": "Real Madrid", "ids": ["1", "espn-9", "espn-100"], "d": "fr",
                                     "po": "A", "fr": 1, "ph": "https://img.uefa.com/x/1.jpg"}, par["Kylian Mbappé"]
    assert "Kylian Mbappe" not in par and par["Arda Güler"]["c"] == "50051" and par["Arda Güler"]["ids"] == ["espn-8", "espn-200"]
    assert par["Ousmane Dembélé"]["c"] == "52747" and par["Ousmane Dembélé"]["cn"] == "Paris Saint-Germain"   # sigle ESPN : nom UEFA
    assert par["Robin Risser"] == {"n": "Robin Risser", "c": "espn-1", "p": "espn-3", "cn": "Lens", "d": "fr", "po": "G", "fr": 1}
    assert par["Hans Vanaken"]["c"] == "7" and par["Teuira Tehau"] == {"n": "Teuira Tehau", "i": "espn-300", "cn": "Tahiti", "d": "pf", "po": "A"}
    assert len([e for e in E if "Bellingham" in e["n"]]) == 2   # naissances différentes : deux entrées
    # doublons : deux clubs (naissance + nom), club + fiche internationale, deux fiches internationales ; jumeaux jamais fusionnés
    L2 = {"espn-2": {"nom": "Lille", "effectif": [{"id": "espn-50", "nom": "Ethan Mbappé", "naissance": "2006-12-29", "pays": "FRA", "drapeau": "fr"},
                                                  {"id": "espn-51", "nom": "Kevin Tonnerre", "naissance": "2000-01-01"},
                                                  {"id": "espn-52", "nom": "Kelvin Tonnerre", "naissance": "2000-01-01"}]}}
    C2 = {"52747": {"nom": "Paris", "effectif": [{"id": 9, "nom": "Ethan Mbappé", "naissance": "2006-12-29", "photo": "https://img.uefa.com/e.jpg"}]}}
    I2 = {"joueurs": [{"id": "concacaf-1", "nom": "Lionel Messi", "naissance": "1987-06-24", "equipes": [{"id": "x", "type": "club", "nom": "Inter Miami"}]},
                      {"id": "espn-45843", "nom": "Lionel Andrés Messi", "naissance": "1987-06-24", "equipes": [{"id": "ARG", "type": "selection", "nom": "Argentine"}], "drapeau": "ar"},
                      {"id": "250100997", "nom": "Artem Dovbyk", "naissance": "1997-06-21", "equipes": [{"id": "UKR", "type": "selection"}]}]}
    L2["espn-3"] = {"nom": "Bologna", "effectif": [{"id": "espn-226211", "nom": "Artem Dovbyk", "naissance": "1997-06-21"}]}
    E2 = {e["n"]: e for e in construire_entrees(L2, C2, I2)}
    assert E2["Ethan Mbappé"]["c"] == "espn-2" and E2["Ethan Mbappé"]["ids"] == ["espn-50", "9"] and E2["Ethan Mbappé"]["ph"] == "https://img.uefa.com/e.jpg", E2["Ethan Mbappé"]
    assert "Kevin Tonnerre" in E2 and "Kelvin Tonnerre" in E2
    assert len([n for n in E2 if "Messi" in n]) == 1 and E2["Artem Dovbyk"]["c"] == "espn-3" and E2["Artem Dovbyk"]["ids"] == ["espn-226211", "250100997"]
    assert all("_nais" not in e for e in E2.values())
    E3 = construire_entrees({"espn-160": {"nom": "PSG", "uefa_id": "52747", "effectif": [{"id": "espn-9", "nom": "Adam Mouak"}]}},
                            {"52747": {"nom": "Paris", "effectif": [{"id": 1, "nom": "Adam Mouak", "naissance": "2009-06-01"}]}}, None)
    assert len(E3) == 1 and E3[0]["ids"] == ["1", "espn-9"], E3
    R = repartir(E)
    assert [e["n"] for e in R["m"]] == ["Kylian Mbappé"] and "Kylian Mbappé" in [e["n"] for e in R["k"]] and "Teuira Tehau" in [e["n"] for e in R["t"]]
    # construction complète sur un faux dépôt : sources incomplètes = rien n'est écrit
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        assert construire(d, get=lambda u: None, forcer=True, pause=0) is None and not os.path.exists(os.path.join(d, DOSSIER))
    print("[OK] recherche_joueurs : tests passés")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--donnees", help="dossier du dépôt donnees-football")
    ap.add_argument("--forcer", action="store_true", help="sans attendre 6 h depuis la dernière construction")
    ap.add_argument("--coupes", help="dossier du dépôt coupes-europe (sinon fiches lues sur GitHub)")
    a = ap.parse_args()
    if a.test:
        _test()
        return 0
    if not a.donnees:
        ap.error("--donnees obligatoire")
    construire(a.donnees, forcer=a.forcer, coupes=a.coupes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
