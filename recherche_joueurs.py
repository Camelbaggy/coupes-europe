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
import collections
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
REGLE = 5          # version des règles de fusion : un index d'une règle plus ancienne est reconstruit sans attendre 6 h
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
    """Repli de la photo de liste (décision du 15/12/2026) : n'importe quelle photo https de l'entrée, primaire d'une source de match
    (UEFA, ESPN, CONCACAF…) ou Commons ; les sources et crédits sont dans la fiche. La photo CHOISIE par `photos.json` (ordre de couverture) la remplace
    quand le joueur y figure (`appliquer_photos`)."""
    p = j.get("photo")
    if isinstance(p, str) and p.startswith("https://"):
        return p
    c = ((j.get("wd") or {}).get("photo") or {}).get("url")
    return c if isinstance(c, str) and c.startswith("https://") else None


def appliquer_photos(entrees: List[Dict[str, Any]], photos: Dict[str, List[str]]) -> int:
    """`ph` de chaque entrée = photo choisie par photos.json pour l'un de ses identifiants (`ids`, `p` ou `i`) ; sans entrée, `ph` reste le repli.
    Retourne le nombre d'entrées dont la photo vient de photos.json."""
    n = 0
    for e in entrees:
        for i in _ids(e):
            h = photos.get(str(i)) if i else None
            if h:
                e["ph"] = h[0]
                n += 1
                break
    return n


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
        # drapeau d'une sélection = celui de ses joueurs qui n'ont qu'elle pour sélection (vote unanime) : nationalité des fiches CONCACAF sans drapeau
        votes: Dict[str, set] = {}
        for j in intl.get("joueurs") or []:
            sels = [eq.get("id") for eq in (j.get("equipes") or []) if eq.get("type") == "selection"]
            if len(sels) == 1 and j.get("drapeau"):
                votes.setdefault(str(sels[0]), set()).add(j["drapeau"])
        drapeau_sel = {k: next(iter(v)) for k, v in votes.items() if len(v) == 1}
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
            x: Dict[str, Any] = {"n": j.get("nom") or "", "i": iid, "cn": (club or sel or {}).get("nom", ""),
                                 "_eq": [eq.get("nom") or "" for eq in (j.get("equipes") or []) if eq.get("type") == "club"],
                                 "_eqid": [str(eq.get("id")) for eq in (j.get("equipes") or []) if eq.get("id")]}
            if club and club.get("id"):
                x["ci"] = str(club["id"])        # fiche du club du monde : logo devant l'équipe (n'ouvre pas la fiche du joueur, à la différence de `c`)
            if j.get("naissance"):
                x["_nais"] = j["naissance"]
            if j.get("drapeau"):
                x["d"] = j["drapeau"]
            elif sel and drapeau_sel.get(str(sel.get("id"))):
                x["d"] = drapeau_sel[str(sel["id"])]
            po = POSTES.get(j.get("poste") or "")
            if po:
                x["po"] = po
            if j.get("drapeau") == "fr" or (sel and sel.get("id") == "FRA"):
                x["fr"] = 1
            ph = _photo(j)
            if ph:
                x["ph"] = ph
            ajouter(x, cands, [])
    entrees = fusion_nom_rare(fusion_nationalite(fusion_equipe(fusion_naissance(fusion_meme_club(entrees)))))
    for e in entrees:
        for k in ("_nais", "_eq", "_eqid"):
            e.pop(k, None)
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
    """Même fiche de club et nom IDENTIQUE (sans accents ni casse), exactement deux entrées, naissance inconnue d'un côté ou décalée de 2 jours
    au plus (saisie UEFA / ESPN) : une seule personne (fiche UEFA et effectif ESPN que la page n'a pas rapprochés)."""
    groupes: Dict[tuple, List[Dict[str, Any]]] = {}
    for e in entrees:
        if "c" in e:
            groupes.setdefault((e["c"], " ".join(sorted(mots_nom(e["n"])))), []).append(e)
    retires = set()
    for (c, nom), g in groupes.items():
        if len(g) != 2 or not nom:
            continue
        a, b = g
        if a.get("_nais") and b.get("_nais") and not _proches(a["_nais"], b["_nais"]):
            continue   # deux naissances éloignées : peut-être deux joueurs (un jeune inscrit à l'UEFA et un aîné du même nom)
        garde, autre = (a, b) if a.get("_nais") else (b, a)
        _reunir(garde, autre)
        retires.add(id(autre))
    return [e for e in entrees if id(e) not in retires]


def _proches(a: str, b: str) -> bool:
    try:
        return abs((dt.date.fromisoformat(a[:10]) - dt.date.fromisoformat(b[:10])).days) <= 2
    except ValueError:
        return False


def _reunir(garde: Dict[str, Any], autre: Dict[str, Any]) -> None:
    ids = _ids(garde) + [i for i in _ids(autre) if i not in _ids(garde)]
    if len(ids) > 1:
        garde["ids"] = ids
    for k in ("ph", "d", "fr", "po", "_nais"):
        if autre.get(k) and not garde.get(k):
            garde[k] = autre[k]
    for k in ("_eq", "_eqid"):
        if autre.get(k):
            garde[k] = list(garde.get(k) or []) + [x for x in autre[k] if x not in (garde.get(k) or [])]


def _rang(e: Dict[str, Any]) -> int:
    """Entrée gardée lors d'une fusion : club de championnat (effectif actuel), puis club UEFA, puis fiche internationale avec naissance."""
    if "i" in e:
        return 1 if e.get("_nais") else 0
    return 3 if any(str(i).startswith("espn-") for i in _ids(e)) else 2


def _cle_nom(n: str) -> str:
    return " ".join(sorted(re.split(r"[^a-z0-9]+", _sans_accents(str(n or "")).lower()))).strip()


def _compatibles(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Rien ne contredit l'identité : naissances égales ou l'une inconnue, nationalités égales ou l'une inconnue."""
    if a.get("_nais") and b.get("_nais") and a["_nais"] != b["_nais"]:
        return False
    return not (a.get("d") and b.get("d") and a["d"] != b["d"])


def _clubs(e: Dict[str, Any]) -> List[str]:
    return [x for x in ([e.get("cn")] if "c" in e else []) + list(e.get("_eq") or []) if x]


def clubs_concordent(a: str, b: str) -> bool:
    """Deux noms du même club : égaux, tous les mots de l'un dans l'autre (« Toluca » / « Toluca FC »), ou sigle préfixe d'un sigle
    (« LAF » / « LAFC », noms courts de la CONCACAF)."""
    na, nb = _sans_accents(a).lower(), _sans_accents(b).lower()
    wa, wb = set(re.findall(r"[a-z0-9]+", na)) - {"fc", "cf", "sc", "ac", "club", "de", "the"}, set(re.findall(r"[a-z0-9]+", nb)) - {"fc", "cf", "sc", "ac", "club", "de", "the"}
    if not wa or not wb:
        return False
    if wa <= wb or wb <= wa:
        return True
    ca, cb = re.sub(r"[^a-z]", "", na), re.sub(r"[^a-z]", "", nb)
    return 3 <= len(ca) <= 5 and 3 <= len(cb) <= 5 and (ca.startswith(cb) or cb.startswith(ca)) and " " not in a.strip() and " " not in b.strip()


def _fusion_paires(entrees: List[Dict[str, Any]], lien) -> List[Dict[str, Any]]:
    """Fusionne, par nom identique (au moins deux mots), les paires reliées par `lien` et compatibles, si chacune n'a QU'UN partenaire possible."""
    groupes: Dict[str, List[Dict[str, Any]]] = {}
    for e in entrees:
        k = _cle_nom(e["n"])
        if len(k.split()) >= 2:
            groupes.setdefault(k, []).append(e)
    retires = set()
    for g in groupes.values():
        if len(g) < 2:
            continue
        paires = [(a, b) for i, a in enumerate(g) for b in g[i + 1:] if _compatibles(a, b) and lien(a, b)]
        for a, b in paires:
            if id(a) in retires or id(b) in retires:
                continue
            if sum(1 for x, y in paires if a in (x, y)) != 1 or sum(1 for x, y in paires if b in (x, y)) != 1:
                continue
            garde, autre = (a, b) if _rang(a) >= _rang(b) else (b, a)
            _reunir(garde, autre)
            retires.add(id(autre))
    return [e for e in entrees if id(e) not in retires]


def fusion_equipe(entrees: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Nom identique + un club commun (même identifiant de fiche, ou noms de club concordants) + rien de contradictoire, partenaire unique."""
    def lien(a, b):
        ia = set(a.get("_eqid") or []) | ({a["c"]} if "c" in a else set())
        ib = set(b.get("_eqid") or []) | ({b["c"]} if "c" in b else set())
        return bool(ia & ib) or any(clubs_concordent(x, y) for x in _clubs(a) for y in _clubs(b))
    return _fusion_paires(entrees, lien)


def fusion_nom_rare(entrees: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Nom identique (au moins deux mots) porté par exactement DEUX entrées de tout l'index, dont un mot (4 lettres ou plus) n'apparaît dans
    AUCUN autre joueur (« Benlahlou » : prêté par Lyon à Montpellier, ESPN sans naissance ni nationalité), rien de contradictoire (naissances,
    nationalités) : le même joueur vu par deux sources ou deux clubs. Un nom courant (« Mamadou Diallo ») ne suffit jamais."""
    freq: Dict[str, int] = {}
    for e in entrees:
        for w in set(_cle_nom(e["n"]).split()):
            freq[w] = freq.get(w, 0) + 1
    groupes: Dict[str, int] = {}
    for e in entrees:
        groupes[_cle_nom(e["n"])] = groupes.get(_cle_nom(e["n"]), 0) + 1
    def lien(a, b):
        k = _cle_nom(a["n"])
        return groupes.get(k) == 2 and any(len(w) >= 4 and freq.get(w) == 2 for w in k.split())
    return _fusion_paires(entrees, lien)


def fusion_nationalite(entrees: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Nom identique (au moins deux mots) + même nationalité (drapeau) + naissances non contradictoires, et SEULEMENT deux joueurs de ce nom
    et de cette nationalité (deux homonymes de même pays aux naissances connues et différentes ne sont jamais réunis)."""
    def lien(a, b):
        return bool(a.get("d") and a.get("d") == b.get("d"))
    groupes: Dict[tuple, int] = {}
    for e in entrees:
        groupes[(_cle_nom(e["n"]), e.get("d"))] = groupes.get((_cle_nom(e["n"]), e.get("d")), 0) + 1
    return _fusion_paires(entrees, lambda a, b: lien(a, b) and groupes[(_cle_nom(a["n"]), a.get("d"))] == 2)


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
            _reunir(garde, autre)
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
    if not forcer and etat.get("maj") and etat.get("regle") == REGLE:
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
    try:   # photo choisie par ordre de couverture (photos_joueurs, construit juste avant ; sinon dernier photos.json publié dans le dossier)
        import photos_joueurs
        n_ph = appliquer_photos(entrees, photos_joueurs.charger_photos(donnees))
    except Exception as e:
        n_ph = 0
        print(f"[WARN] photos des listes : photos.json non lu ({e}), photos de repli conservées")
    parts = repartir(entrees)
    for l, liste in parts.items():
        _ecrire(os.path.join(dossier, l + ".json"), liste)
    for nom in os.listdir(dossier):   # lettre devenue vide
        if nom.endswith(".json") and nom not in ("etat.json",) and nom[:-5] not in parts:
            os.remove(os.path.join(dossier, nom))
    etat = {"maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), "regle": REGLE, "joueurs": len(entrees), "francais": sum(1 for e in entrees if e.get("fr")),
            "sources": {"championnats": len(ligues), "coupes": len(coupes), "internationaux": len((intl or {}).get("joueurs") or [])},
            "lettres": sorted(parts), "photos_choisies": n_ph, "avec_photo": sum(1 for e in entrees if e.get("ph"))}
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
    assert len([e for e in E if "Bellingham" in e["n"]]) == 1   # même effectif, même nom : une personne (naissances UEFA / ESPN discordantes)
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
    mdc = construire_entrees({}, {}, {"joueurs": [{"id": "espn-7", "nom": "Bao Shimeng", "equipes": [{"id": "espn-15515", "type": "club", "nom": "Shanghai Port"}]}]})
    assert mdc == [{"n": "Bao Shimeng", "i": "espn-7", "cn": "Shanghai Port", "ci": "espn-15515"}] and "ci" not in par["Teuira Tehau"], mdc   # club du monde : identifiant pour le logo
    E3 = construire_entrees({"espn-160": {"nom": "PSG", "uefa_id": "52747", "effectif": [{"id": "espn-9", "nom": "Adam Mouak"}]}},
                            {"52747": {"nom": "Paris", "effectif": [{"id": 1, "nom": "Adam Mouak", "naissance": "2009-06-01"}]}}, None)
    assert len(E3) == 1 and E3[0]["ids"] == ["1", "espn-9"], E3
    E4 = construire_entrees(
        {"espn-9": {"nom": "Villarreal", "uefa_id": "70691", "effectif": [{"id": "espn-1", "nom": "Pau Navarro", "naissance": "2005-05-05"},
                                                                          {"id": "espn-2", "nom": "Amin Ibrahim", "naissance": "2004-10-19"}]},
         "espn-8": {"nom": "Bayern Munich", "uefa_id": "50037", "effectif": []}},
        {"70691": {"nom": "Villarreal", "effectif": [{"id": 1, "nom": "Pau Navarro", "naissance": "2005-05-06"}, {"id": 9, "nom": "Amin Ibrahim", "naissance": "2008-06-23"}]},
         "50037": {"nom": "Bayern", "effectif": [{"id": 2, "nom": "Alphonso Davies", "naissance": "2000-11-02", "drapeau": "ca"},
                                                 {"id": 3, "nom": "Dany Jean", "drapeau": "ht"}]}},
        {"joueurs": [
            {"id": "concacaf-1", "nom": "Alphonso Davies", "drapeau": "ca", "equipes": [{"id": "CAN", "type": "selection", "nom": "Canada"}]},   # même nationalité
            {"id": "concacaf-2", "nom": "Hugo González", "equipes": [{"id": "concacaf-t", "type": "club", "nom": "Toluca"}]},                  # club concordant
            {"id": "espn-3", "nom": "Hugo González", "naissance": "1990-08-01", "equipes": [{"id": "espn-223", "type": "club", "nom": "Toluca FC"}]},
            {"id": "concacaf-3", "nom": "David Martínez", "equipes": [{"id": "concacaf-l", "type": "club", "nom": "LAF"}]},                      # sigle
            {"id": "espn-4", "nom": "David Martínez", "equipes": [{"id": "espn-18966", "type": "club", "nom": "LAFC"}]},
            {"id": "espn-5", "nom": "Kim Tae-Hwan", "drapeau": "kr", "naissance": "1989-07-24", "equipes": [{"id": "a", "type": "club", "nom": "Jeonbuk"}]},  # homonymes
            {"id": "espn-6", "nom": "Kim Tae-Hwan", "drapeau": "kr", "naissance": "2000-01-01", "equipes": [{"id": "b", "type": "club", "nom": "Gangwon"}]},
            {"id": "espn-10", "nom": "Dany Jean", "equipes": [{"id": "HAI", "type": "selection"}]},
            {"id": "espn-11", "nom": "Wilde Jean", "drapeau": "ht", "equipes": [{"id": "HAI", "type": "selection"}]},
            {"id": "espn-7", "nom": "Mamadou Diallo", "drapeau": "sn", "equipes": []}, {"id": "espn-8", "nom": "Mamadou Diallo", "drapeau": "sn", "equipes": []},
            {"id": "espn-9", "nom": "Mamadou Diallo", "drapeau": "sn", "equipes": []}]})      # trois homonymes de même pays : rien
    N4 = collections.Counter(e["n"] for e in E4)
    assert N4["Pau Navarro"] == 1 and N4["Alphonso Davies"] == 1 and N4["Hugo González"] == 1 and N4["David Martínez"] == 1, N4
    E5 = construire_entrees({"espn-274": {"nom": "Montpellier", "effectif": [{"id": "espn-31", "nom": "Daryll Benlahlou"},
                                                                       {"id": "espn-32", "nom": "Mamadou Diallo"}, {"id": "espn-33", "nom": "Ali Diallo"},
                                                                       {"id": "espn-34", "nom": "Mamadou Koné"}]}},
                            {"5312": {"nom": "Lyon", "effectif": [{"id": 31, "nom": "Daryll Benlahlou", "naissance": "2006-05-23", "drapeau": "fr", "pays": "FRA"}]},
                             "4608": {"nom": "Gent", "effectif": [{"id": 32, "nom": "Mamadou Diallo", "naissance": "2004-01-01", "drapeau": "sn"}]}}, None)
    N5 = collections.Counter(e["n"] for e in E5)
    assert N5["Daryll Benlahlou"] == 1 and N5["Mamadou Diallo"] == 2, N5
    assert next(e for e in E5 if e["n"] == "Daryll Benlahlou")["c"] == "espn-274"   # club du championnat gardé (club actuel : le prêt)
    assert N4["Amin Ibrahim"] == 2 and N4["Dany Jean"] == 1 and N4["Kim Tae-Hwan"] == 2 and N4["Mamadou Diallo"] == 3, N4
    assert next(e for e in E4 if e["n"] == "Alphonso Davies")["ids"] == ["2", "concacaf-1"]
    assert next(e for e in E4 if e["n"] == "Hugo González")["i"] == "espn-3"     # fiche avec naissance gardée
    assert all(not k.startswith("_") for e in E4 for k in e)
    # photo des listes : repli = n'importe quelle photo https (primaire ESPN, Commons) ; la photo choisie par photos.json la remplace par identifiant
    assert _photo({"photo": "https://a.espncdn.com/i/headshots/1.png"}) == "https://a.espncdn.com/i/headshots/1.png"
    assert _photo({"wd": {"photo": {"url": "https://upload.wikimedia.org/x.jpg"}}}) == "https://upload.wikimedia.org/x.jpg"
    assert _photo({"photo": "http://x/1.jpg"}) is None and _photo({"nom": "A"}) is None
    EP = [{"n": "A", "c": "1", "p": "10", "ids": ["10", "espn-1"], "ph": "https://img.uefa.com/a.jpg"}, {"n": "B", "i": "espn-2"}, {"n": "C", "i": "espn-3", "ph": "https://x/c.jpg"}]
    n_ph = appliquer_photos(EP, {"espn-1": ["https://commons/a.jpg", "commons"], "espn-2": ["https://tm/b.jpg", "tm"]})
    assert n_ph == 2 and EP[0]["ph"] == "https://commons/a.jpg" and EP[1]["ph"] == "https://tm/b.jpg" and EP[2]["ph"] == "https://x/c.jpg", EP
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
