#!/usr/bin/env python3
"""Transferts FotMob (demande du propriétaire du 15/12/2026), puis valeurs calculées par notre modèle (`valeur_joueurs.py`, 22/12/2026) et page Transferts.

Lecture SEULEMENT des pages HTML SSR de FotMob (`__NEXT_DATA__`), jamais `/api/*` :

TRANSFERTS : `https://www.fotmob.com/teams/<id>/transfers/x` (fenêtre d'environ 12 mois : arrivées, départs, prolongations
   ignorées). Pour chaque club dont l'identifiant FotMob est PROUVÉ (fiches `fm-<id>`, correspondances ESPN <-> FotMob de
   `fotmob_effectifs`, ou prouvées ici par `fotmob_effectifs.relier_clubs`) : un mouvement = date, club de départ, club d'arrivée,
   `type` (seulement ce que la source dit : pret / libre / transfert / fin_pret), `montant` (EUR, seulement si FotMob le donne :
   l'estimation `amountEuroEstimated` n'est JAMAIS utilisée), `source: "FotMob"`. Les mouvements déjà publiés ne sont jamais
   supprimés (la fenêtre de la source glisse).
VALEURS DE REPLI : `https://www.fotmob.com/players/<id>/x` -> `marketValues.values` (points mensuels, estimation SciSports), SEULEMENT pour nos joueurs que notre
   modèle (`valeur_joueurs.py`) ne sait pas évaluer. Cache 30 jours, budget par passage, identité contrôlée sur la date de naissance.

Sortie (`--sortie`, défaut `championnats/transferts/` dans le dossier de données) :
  clubs/<id équipe FotMob>.json   {id, nom, lu, source, mouvements[]}      (mouvements vus sur la page de CE club)
  joueurs/<NN>.json               {id joueur FotMob: [mouvement sans joueur]}  (NN = id % 64, dédoublonné entre clubs)
  valeurs/<NN>.json               {id joueur FotMob: {lu, nom, v: [[date, valeur EUR]]}}  (ou {lu, refuse: "naissance"})
  index.json                      {source, maj, clubs: {id: {nom, maj, n}}, fiches: {id de fiche: id équipe}}
  liens.json                      {j: {id de joueur de nos fiches: id FotMob}}  (les `fm-<id>` se déduisent du préfixe)
  clubs_fm.json                   preuves ESPN <-> FotMob propres à ce module
  etat.json                       bilan du dernier passage

Usage : python transferts_fotmob.py --donnees DIR --coupes DIR [--budget-min 40] [--sortie DIR] [--equipes-max N] [--joueurs-max N]
        python transferts_fotmob.py --test        (sans réseau, fixtures réelles allégées : tools/fixtures/transferts_fotmob/)
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fotmob_effectifs as fe  # noqa: E402

UA = fe.UA                      # « coupes-europe/1.0 (dashboard personnel) »
PAUSE_S = 1.6
MAX_ERREURS_SUITES = 5
JOURS_EQUIPE = 7
JOURS_VALEURS = 30
SORTIE_DEFAUT = os.path.join("championnats", "transferts")
FRACTION_EQUIPES = 0.6          # part du budget réservée aux transferts (le reste : modèle de valeur, valeurs FotMob de repli, page Transferts)
FICHES = 64
STAT = {"pages": 0, "erreurs": 0, "ko_gz": 0, "ko_brut": 0}
_DERNIERE = [0.0]
_ERREURS = [0]
LOGO = "https://images.fotmob.com/image_resources/logo/teamlogo/{}_small.png"


# ------------------------------------------------------------------------------
# Lecture réseau (pages SSR seulement)
# ------------------------------------------------------------------------------
def lire_page(url: str) -> Optional[Dict[str, Any]]:
    """`pageProps` d'une page SSR FotMob, ou None. Pause >= 1,6 s, arrêt après 5 erreurs de suite, octets comptés."""
    assert "/api/" not in url and url.startswith("https://www.fotmob.com/"), url
    if _ERREURS[0] >= MAX_ERREURS_SUITES:
        return None
    attente = PAUSE_S - (time.monotonic() - _DERNIERE[0])
    if attente > 0:
        time.sleep(attente)
    _DERNIERE[0] = time.monotonic()
    STAT["pages"] += 1
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            raw = r.read()
            STAT["ko_gz"] += len(raw)
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
        STAT["ko_brut"] += len(raw)
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', raw.decode("utf-8", errors="replace"), re.S)
        pp = ((json.loads(m.group(1)) if m else {}).get("props") or {}).get("pageProps")
        if not isinstance(pp, dict):
            raise ValueError("pageProps absent")
    except urllib.error.HTTPError as e:
        STAT["erreurs"] += 1
        if e.code != 404:
            _ERREURS[0] += 1
        return None
    except Exception:
        STAT["erreurs"] += 1
        _ERREURS[0] += 1
        return None
    _ERREURS[0] = 0
    return pp


# ------------------------------------------------------------------------------
# Extraction (pure, testée sur des pages réelles allégées)
# ------------------------------------------------------------------------------
def _entier(v: Any) -> Optional[int]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)) and v == v and v > 0:
        return int(round(v))
    return None


def type_mouvement(e: Dict[str, Any]) -> Optional[str]:
    """Type d'un mouvement d'après ce que la source dit, sinon None. `fin_pret` seulement si un texte de la source parle d'un retour."""
    fee = e.get("fee") if isinstance(e.get("fee"), dict) else {}
    texte = " ".join(str(x or "").lower() for x in (fee.get("feeText"), fee.get("localizedFeeText"), (e.get("transferType") or {}).get("text"),
                                                     (e.get("transferType") or {}).get("localizationKey")))
    if re.search(r"return", texte):
        return "fin_pret"
    if e.get("onLoan"):
        return "pret"
    if str(fee.get("feeText") or "").strip().lower() == "free transfer":
        return "libre"
    if _entier(fee.get("value")) is not None or str(fee.get("feeText") or "").strip().lower() == "undisclosed":
        return "transfert"
    return None


def _club(e: Dict[str, Any], cote: str, fiches: Dict[str, str]) -> Optional[Dict[str, Any]]:
    cid = e.get(cote + "ClubId")
    nom = str(e.get(cote + "ClubFullName") or e.get(cote + "Club") or "").strip()
    if cid in (None, "", 0) and not nom:
        return None
    out: Dict[str, Any] = {}
    if cid not in (None, "", 0):
        out["id"] = str(cid)
        out["logo"] = LOGO.format(cid)
        if str(cid) in fiches:
            out["fiche"] = fiches[str(cid)]
    if nom:
        out["nom"] = nom
    return out


def lire_mouvement(e: Any, fiches: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Un mouvement d'après une entrée FotMob (page d'une équipe ou d'un championnat), ou None (prolongation, date / joueur / clubs manquants).
    Jamais de valeur inventée : type et montant seulement si la source les donne."""
    if not isinstance(e, dict) or e.get("contractExtension"):
        return None
    jour = str(e.get("transferDate") or "")[:10]
    pid = e.get("playerId")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", jour) or not pid:
        return None
    de, vers = _club(e, "from", fiches), _club(e, "to", fiches)
    if not de and not vers:
        return None
    m: Dict[str, Any] = {"date": jour}
    if de:
        m["de"] = de
    if vers:
        m["vers"] = vers
    t = type_mouvement(e)
    if t:
        m["type"] = t
    montant = _entier((e.get("fee") or {}).get("value")) if isinstance(e.get("fee"), dict) else None
    if montant:
        m["montant"] = montant
    m["source"] = "FotMob"
    j = {"id": str(pid), "nom": str(e.get("name") or "").strip()}
    poste = ((e.get("position") or {}).get("label") or "").strip() if isinstance(e.get("position"), dict) else ""
    if poste:
        j["poste"] = poste
    m["joueur"] = j
    return m


def parser_mouvements(pp: Dict[str, Any], tid: str, fiches: Optional[Dict[str, str]] = None) -> Optional[Tuple[str, List[Dict[str, Any]]]]:
    """`(nom du club, mouvements)` d'après la page `/teams/<tid>/transfers/x`, ou None si la structure manque.
    Prolongations de contrat ignorées ; jamais de valeur inventée (type et montant seulement si la source les donne)."""
    fiches = fiches or {}
    fb = pp.get("fallback") or {}
    td = fb.get(f"team-{tid}")
    if not isinstance(td, dict):
        return None
    data = ((td.get("transfers") or {}).get("data"))
    if not isinstance(data, dict):
        return None
    out: List[Dict[str, Any]] = []
    for cle in ("Players in", "Players out"):
        for e in data.get(cle) or []:
            m = lire_mouvement(e, fiches)
            if m:
                out.append(m)
    nom = str(td.get("details", {}).get("name") or "") if isinstance(td.get("details"), dict) else ""
    return nom, out


def cle_mouvement(m: Dict[str, Any]) -> Tuple[str, str, str, str]:
    return (str((m.get("joueur") or {}).get("id") or m.get("pid") or ""), m.get("date", ""), str((m.get("de") or {}).get("id") or (m.get("de") or {}).get("nom") or ""),
            str((m.get("vers") or {}).get("id") or (m.get("vers") or {}).get("nom") or ""))


ECART_DOUBLON_J = 3


def _compatibles(a: Any, b: Any) -> bool:
    return a in (None, "") or b in (None, "") or a == b


def dedoublonner(ms: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Un même mouvement publié deux fois par FotMob (page du club de départ et page du club d'arrivée, dates à 1-3 jours d'écart) :
    même club de départ ET d'arrivée, dates à `ECART_DOUBLON_J` jours au plus, type et montant égaux ou absents d'un côté -> UN mouvement
    (date la plus ancienne, champs connus réunis). Types ou montants contradictoires (« transfert » contre « libre ») : les deux restent,
    rien n'est tranché."""
    def club(c: Any) -> str:
        c = c or {}
        return str(c.get("id") or c.get("nom") or "")
    out: List[Dict[str, Any]] = []
    for m in sorted(ms, key=lambda x: x.get("date", "")):
        fus = None
        for o in out:
            try:
                ecart = abs((date.fromisoformat(m.get("date", "")[:10]) - date.fromisoformat(o.get("date", "")[:10])).days)
            except ValueError:
                continue
            if ecart <= ECART_DOUBLON_J and club(m.get("de")) == club(o.get("de")) and club(m.get("vers")) == club(o.get("vers")) \
                    and club(m.get("de")) and _compatibles(m.get("type"), o.get("type")) and _compatibles(m.get("montant"), o.get("montant")):
                fus = o
                break
        if fus is None:
            out.append(dict(m))
        else:
            for k, v in m.items():
                if fus.get(k) in (None, "", {}, []) and v not in (None, "", {}, []):
                    fus[k] = v
    return out


def fusionner(anciens: List[Dict[str, Any]], nouveaux: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Les mouvements lus remplacent ceux de même clé ; ceux qui ont quitté la fenêtre de la source restent (jamais supprimés)."""
    par = {cle_mouvement(m): m for m in anciens}
    for m in nouveaux:
        par[cle_mouvement(m)] = m
    return sorted(par.values(), key=lambda m: (m["date"], cle_mouvement(m)), reverse=True)


def parser_valeurs(pp: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """`{id, nom, naissance, v: [[AAAA-MM-JJ, EUR], ...]}` d'après la page joueur, ou None. Un point sans valeur positive est ignoré ;
    deux points à la même date : le dernier lu ; devise autre que l'euro : ignoré."""
    d = pp.get("data")
    if not isinstance(d, dict) or not d.get("id"):
        return None
    pts: Dict[str, int] = {}
    for p in ((d.get("marketValues") or {}).get("values") or []):
        if not isinstance(p, dict) or str(p.get("currency") or "EUR") != "EUR":
            continue
        jour = str(p.get("date") or "")[:10]
        val = _entier(p.get("value"))
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", jour) and val:
            pts[jour] = val
    nais = str(((d.get("birthDate") or {}).get("utcTime") or ""))[:10]
    return {"id": str(d["id"]), "nom": str(d.get("name") or ""), "naissance": nais if re.fullmatch(r"\d{4}-\d{2}-\d{2}", nais) else "",
            "v": [[j, pts[j]] for j in sorted(pts)]}


def identite_ok(page: Dict[str, Any], naissance_nos: str) -> bool:
    """Refus seulement si les deux naissances sont connues et différentes ; une naissance absente d'un côté ne prouve rien (acceptée)."""
    a, b = page.get("naissance") or "", (naissance_nos or "")[:10]
    return not (len(a) == 10 and len(b) == 10 and a != b)


# ------------------------------------------------------------------------------
# E/S et connaissances locales
# ------------------------------------------------------------------------------
def _frais(lu: Any, auj: date, jours: int) -> bool:
    try:
        return (auj - date.fromisoformat(str(lu)[:10])).days < jours
    except ValueError:
        return False


def _fiches_clubs(donnees: str) -> Dict[str, Dict[str, Any]]:
    """{id de fiche: doc} pour les fiches locales de `championnats/clubs/` (sauf index)."""
    dc = os.path.join(donnees, "championnats", "clubs")
    out: Dict[str, Dict[str, Any]] = {}
    for fn in sorted(os.listdir(dc)) if os.path.isdir(dc) else []:
        if fn.endswith(".json") and fn[:3] in ("fm-", "esp") and not fn.startswith("index"):
            out[fn[:-5]] = fe._lire_json(os.path.join(dc, fn))
    return out


def equipes_connues(donnees: str, sortie: str, auj: date, fin: float, lire: Callable[[str], Optional[Dict[str, Any]]] = lire_page
                    ) -> Dict[str, str]:
    """`{id équipe FotMob: id de fiche}` des clubs dont le lien est PROUVÉ : fiches `fm-<id>` ; correspondances de `fm_effectifs.json` ;
    et, pour les championnats ESPN absents de ce cache, résultats concordants (`fotmob_effectifs.relier_clubs`, une page de ligue par
    championnat, cache 30 jours dans `clubs_fm.json`)."""
    out: Dict[str, str] = {}
    for fid in _fiches_clubs(donnees):
        if fid.startswith("fm-") and fid[3:].isdigit():
            out[fid[3:]] = fid
    fm_eff = fe._lire_json(os.path.join(donnees, "championnats", "photos", fe.FICHIER)).get("ligues") or {}
    couvertes = set()
    for lg, e in fm_eff.items():
        for cid, tid in (e.get("clubs") or {}).items():
            out.setdefault(str(tid), cid)
            couvertes.add(lg)
    chemin = os.path.join(sortie, "clubs_fm.json")
    cache = fe._lire_json(chemin)
    cl = cache.setdefault("ligues", {})
    try:
        idm = fe.ligues_fotmob()
        clubs_all = fe.lire_clubs(donnees)
    except Exception as ex:  # jamais bloquant
        print(f"[WARN] transferts : championnats ESPN illisibles ({ex})")
        idm, clubs_all = {}, {}
    for lg, clubs in sorted(clubs_all.items()):
        if lg in couvertes or lg not in idm or not clubs:
            continue
        e = cl.setdefault(lg, {"fm": idm[lg], "clubs": {}, "preuve": {}})
        if e.get("fm") != idm[lg]:
            e.update({"fm": idm[lg], "clubs": {}, "preuve": {}, "liste_lue": ""})
        a_relier = {c: v for c, v in clubs.items() if c not in e["clubs"]}
        if a_relier and not _frais(e.get("liste_lue"), auj, 30) and time.time() < fin:
            pp = lire(f"https://www.fotmob.com/leagues/{idm[lg]}/table/x")
            if pp is not None:
                doc = fe.parser_ligue(pp)
                attendu = fe._pays_attendu(lg)
                if str(doc["details"]["id"]) != str(idm[lg]) or (attendu and doc["details"]["country"] != attendu):
                    print(f"[WARN] transferts : page FotMob {idm[lg]} ne correspond pas à {lg}, championnat ignoré")
                else:
                    res, pr = fe.relier_clubs(a_relier, doc["equipes"], doc["resultats"])
                    e["clubs"].update(res)
                    e["preuve"].update(pr)
                    e["liste_lue"] = auj.isoformat()
        for cid, tid in e["clubs"].items():
            out.setdefault(str(tid), cid)
    if cl:
        cache["v"] = 1
        fe._ecrire(chemin, cache)
    return out


def joueurs_connus(donnees: str) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """`({id FotMob: {nom, naissance, ids: [ids de nos fiches]}}, {id de nos fiches non fm-: id FotMob})`.
    Identifiants FotMob : préfixe `fm-` des fiches FotMob, et `championnats/photos/fm_ids.json` (écrit par `photos_joueurs`) pour les autres."""
    fm_ids = fe._lire_json(os.path.join(donnees, "championnats", "photos", "fm_ids.json")).get("ids") or {}
    par_fm: Dict[str, Dict[str, Any]] = {}
    liens: Dict[str, str] = {}
    for fid, doc in _fiches_clubs(donnees).items():
        for j in doc.get("effectif") or []:
            jid = str(j.get("id") or "")
            if jid.startswith("fm-") and jid[3:].isdigit():
                f = jid[3:]
            elif jid in fm_ids and str(fm_ids[jid]).isdigit():
                f = str(fm_ids[jid])
                liens[jid] = f
            else:
                continue
            e = par_fm.setdefault(f, {"nom": j.get("nom") or "", "naissance": j.get("naissance") or "", "ids": []})
            if jid not in e["ids"]:
                e["ids"].append(jid)
            if not e["naissance"] and j.get("naissance"):
                e["naissance"] = j["naissance"]
    for k, v in fm_ids.items():
        if not str(k).startswith("fm-") and str(v).isdigit():
            liens[str(k)] = str(v)
    return par_fm, liens


def _ids_avec_valeur_tm(donnees: str) -> set:
    j = (fe._lire_json(os.path.join(donnees, "championnats", "transfermarkt", "liens.json")).get("j")) or {}
    return set(j)


def _shard(fm_id: str) -> str:
    return f"{int(fm_id) % FICHES:02d}"


def _lire_shards(dossier: str) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(FICHES):
        out[f"{i:02d}"] = fe._lire_json(os.path.join(dossier, f"{i:02d}.json"))
    return out


# ------------------------------------------------------------------------------
# Passage
# ------------------------------------------------------------------------------
def collecter_equipes(donnees: str, sortie: str, tids: Dict[str, str], auj: date, fin: float, maximum: Optional[int],
                      seulement: Optional[set] = None, lire: Callable[[str], Optional[Dict[str, Any]]] = lire_page) -> Dict[str, Any]:
    """Lit les pages de transferts : équipes jamais lues d'abord, puis les plus anciennes ; cache 7 jours ; écriture au fil de l'eau."""
    etat = fe._lire_json(os.path.join(sortie, "etat.json"))
    lus = etat.setdefault("equipes", {})
    ordre = sorted(tids, key=lambda t: (t in lus, lus.get(t, {}).get("lu", ""), 0 if not tids[t].startswith("fm-") else 1, t))
    bilan = {"equipes_lues": 0, "equipes_connues": len(tids), "mouvements": 0, "arret": ""}
    for tid in ordre:
        if seulement is not None and tid not in seulement:
            continue
        if _frais((lus.get(tid) or {}).get("lu"), auj, JOURS_EQUIPE):
            continue
        if time.time() > fin:
            bilan["arret"] = "budget"
            break
        if maximum is not None and bilan["equipes_lues"] >= maximum:
            bilan["arret"] = "maximum"
            break
        if _ERREURS[0] >= MAX_ERREURS_SUITES:
            bilan["arret"] = "erreurs"
            break
        pp = lire(f"https://www.fotmob.com/teams/{tid}/transfers/x")
        if pp is None:
            continue
        fiches = dict(tids)
        r = parser_mouvements(pp, tid, fiches)
        if r is None:
            continue
        nom, mouv = r
        chemin = os.path.join(sortie, "clubs", f"{tid}.json")
        ancien = fe._lire_json(chemin)
        tous = fusionner(ancien.get("mouvements") or [], mouv)
        fe._ecrire(chemin, {"id": tid, "nom": nom or ancien.get("nom") or "", "lu": auj.isoformat(), "source": "FotMob", "mouvements": tous})
        lus[tid] = {"lu": auj.isoformat(), "n": len(tous)}
        bilan["equipes_lues"] += 1
        bilan["mouvements"] += len(mouv)
        fe._ecrire(os.path.join(sortie, "etat.json"), etat)
    fe._ecrire(os.path.join(sortie, "etat.json"), etat)
    return bilan


def reconstruire_index(sortie: str, tids: Dict[str, str], auj: date) -> Dict[str, Any]:
    """`index.json` et `joueurs/<NN>.json` d'après `clubs/*.json` (mouvements dédoublonnés entre le club de départ et celui d'arrivée)."""
    dc = os.path.join(sortie, "clubs")
    clubs: Dict[str, Any] = {}
    par_joueur: Dict[str, Dict[Tuple[str, str, str, str], Dict[str, Any]]] = {}
    for fn in sorted(os.listdir(dc)) if os.path.isdir(dc) else []:
        doc = fe._lire_json(os.path.join(dc, fn))
        if not doc.get("id"):
            continue
        clubs[doc["id"]] = {"nom": doc.get("nom") or "", "maj": doc.get("lu") or "", "n": len(doc.get("mouvements") or [])}
        for m in doc.get("mouvements") or []:
            pid = str((m.get("joueur") or {}).get("id") or "")
            if not pid:
                continue
            sans = {k: v for k, v in m.items() if k != "joueur"}
            par_joueur.setdefault(pid, {})[cle_mouvement(m)] = sans
    shards: Dict[str, Dict[str, Any]] = {f"{i:02d}": {} for i in range(FICHES)}
    for pid, ms in par_joueur.items():
        shards[_shard(pid)][pid] = sorted(dedoublonner(list(ms.values())), key=lambda m: m["date"], reverse=True)
    for k, v in shards.items():
        chemin = os.path.join(sortie, "joueurs", f"{k}.json")
        if v or os.path.exists(chemin):
            fe._ecrire(chemin, v)
    index = {"source": "FotMob", "maj": auj.isoformat(), "clubs": clubs,
             "fiches": {fid: tid for tid, fid in sorted(tids.items()) if tid in clubs}}
    ancien = fe._lire_json(os.path.join(sortie, "index.json"))
    if {k: v for k, v in ancien.items() if k != "maj"} != {k: v for k, v in index.items() if k != "maj"}:
        fe._ecrire(os.path.join(sortie, "index.json"), index)
    return {"joueurs_avec_mouvements": len(par_joueur), "clubs_publies": len(clubs)}


def ecrire_liens(donnees: str, sortie: str) -> int:
    """`liens.json` : joueur de nos fiches -> identifiant FotMob prouvé (transferts de la fiche joueur, flux, valeurs)."""
    liens = joueurs_connus(donnees)[1]
    fe._ecrire(os.path.join(sortie, "liens.json"), {"regle": 1, "j": dict(sorted(liens.items()))})
    return len(liens)


def collecter_valeurs(donnees: str, sortie: str, auj: date, fin: float, maximum: Optional[int],
                      lire: Callable[[str], Optional[Dict[str, Any]]] = lire_page) -> Dict[str, Any]:
    """Séries de valeur FotMob des joueurs que notre modèle ne sait PAS évaluer (repli) : d'abord ceux qui ont déjà une valeur Transfermarkt, puis les autres ; jamais lus = d'abord ;
    cache 30 jours ; identité contrôlée sur la naissance."""
    import valeur_joueurs
    modele = valeur_joueurs.Valeurs(donnees)
    if not modele:                     # premier calcul pas encore publié : ne pas relire tous les joueurs
        return {"joueurs_sans_modele": 0, "avec_serie": 0, "refuses": 0, "lus": 0, "arret": "modele_absent"}
    connus = {f: o for f, o in joueurs_connus(donnees)[0].items() if not modele.fiche(*sorted(o["ids"]))}
    avec_tm = _ids_avec_valeur_tm(donnees)
    dv = os.path.join(sortie, "valeurs")
    shards = _lire_shards(dv)
    modifies = set()

    def ent(f: str) -> Dict[str, Any]:
        return shards[_shard(f)].get(f) or {}

    def tri(f: str) -> Tuple[int, int, str, str]:
        e = ent(f)
        return (0 if any(i in avec_tm for i in connus[f]["ids"]) else 1, 1 if e else 0, e.get("lu", ""), f)
    bilan = {"joueurs_sans_modele": len(connus), "avec_serie": 0, "refuses": 0, "lus": 0, "arret": ""}
    for f in sorted(connus, key=tri):
        e = ent(f)
        if _frais(e.get("lu"), auj, JOURS_VALEURS):
            continue
        if time.time() > fin:
            bilan["arret"] = "budget"
            break
        if maximum is not None and bilan["lus"] >= maximum:
            bilan["arret"] = "maximum"
            break
        if _ERREURS[0] >= MAX_ERREURS_SUITES:
            bilan["arret"] = "erreurs"
            break
        pp = lire(f"https://www.fotmob.com/players/{f}/x")
        if pp is None:
            continue
        bilan["lus"] += 1
        p = parser_valeurs(pp)
        if p is None or p["id"] != f:
            res: Dict[str, Any] = {"lu": auj.isoformat(), "refuse": "page"}
        elif not identite_ok(p, connus[f]["naissance"]):
            res = {"lu": auj.isoformat(), "refuse": "naissance"}
        else:
            res = {"lu": auj.isoformat(), "nom": p["nom"], "v": p["v"]}
        shards[_shard(f)][f] = res
        modifies.add(_shard(f))
        if bilan["lus"] % 25 == 0:
            for k in sorted(modifies):
                fe._ecrire(os.path.join(dv, f"{k}.json"), shards[k])
            modifies.clear()
    for k in sorted(modifies):
        fe._ecrire(os.path.join(dv, f"{k}.json"), shards[k])
    for f in connus:
        e = ent(f)
        if e.get("v"):
            bilan["avec_serie"] += 1
        elif e.get("refuse"):
            bilan["refuses"] += 1
    return bilan


def executer(donnees: str, sortie: Optional[str] = None, budget_min: float = 40.0, equipes_max: Optional[int] = None,
             joueurs_max: Optional[int] = None, auj: Optional[date] = None, seulement: Optional[set] = None,
             lire: Callable[[str], Optional[Dict[str, Any]]] = lire_page, coupes: Optional[str] = None) -> Dict[str, Any]:
    auj = auj or datetime.now(timezone.utc).date()
    sortie = sortie or os.path.join(donnees, SORTIE_DEFAUT)
    t0 = time.time()
    fin = t0 + budget_min * 60
    tids = equipes_connues(donnees, sortie, auj, fin, lire)
    print(f"[TRANSFERTS] {len(tids)} équipes FotMob dont le lien est prouvé")
    b1 = collecter_equipes(donnees, sortie, tids, auj, min(fin, t0 + FRACTION_EQUIPES * budget_min * 60), equipes_max, seulement, lire)
    b2 = reconstruire_index(sortie, tids, auj)
    b2["joueurs_relies"] = ecrire_liens(donnees, sortie)
    try:   # valeurs des joueurs par notre modèle (une fois par semaine) : avant le flux, qui les lit ; jamais bloquant
        import valeur_joueurs
        valeur_joueurs.executer(donnees, coupes, auj=auj)
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] valeurs des joueurs non mises à jour : {e}")
    try:   # repli FotMob pour les joueurs sans valeur du modèle ; jamais bloquant
        b3 = collecter_valeurs(donnees, sortie, auj, fin, joueurs_max, lire)
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] valeurs FotMob de repli non mises à jour : {e}")
        b3 = {"joueurs_sans_modele": 0, "avec_serie": 0, "refuses": 0, "lus": 0, "arret": "erreur"}
    bilan = {"equipes": b1, "index": b2, "valeurs": b3, "requetes": dict(STAT), "maj": auj.isoformat()}
    etat = fe._lire_json(os.path.join(sortie, "etat.json"))
    etat["dernier_passage"] = bilan
    fe._ecrire(os.path.join(sortie, "etat.json"), etat)
    try:   # fichiers prêts pour la page Transferts (flux, top des valeurs, records) : lecture seule des fichiers publiés, jamais bloquant
        import transferts_flux
        transferts_flux.executer(donnees, os.path.join(sortie, "flux"), auj)
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] flux de transferts non mis à jour : {e}")
    ko = STAT["ko_gz"] / max(1, STAT["pages"]) / 1024
    print(f"[TRANSFERTS] équipes lues {b1['equipes_lues']}/{b1['equipes_connues']} ({b1['mouvements']} mouvements lus), "
          f"joueurs avec mouvements {b2['joueurs_avec_mouvements']}, {b2['joueurs_relies']} liens joueur -> FotMob ; "
          f"valeurs de repli : {b3['lus']} pages lues, {b3['avec_serie']}/{b3['joueurs_sans_modele']} joueurs sans valeur du modèle ont une série ; "
          f"{STAT['pages']} requêtes ({STAT['erreurs']} en erreur), {ko:.0f} Ko compressés par page")
    return bilan


# ------------------------------------------------------------------------------
# Tests (fixtures réelles allégées : tools/fixtures/transferts_fotmob/)
# ------------------------------------------------------------------------------
def _fixture(nom: str) -> Dict[str, Any]:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "transferts_fotmob", nom), encoding="utf-8") as f:
        return json.load(f)


def _test() -> None:
    a = {"date": "2026-09-01", "de": {"id": "1"}, "vers": {"id": "2"}, "type": "pret", "source": "FotMob"}
    b = {"date": "2026-09-02", "de": {"id": "1"}, "vers": {"id": "2"}, "type": "pret", "montant": 500000, "source": "FotMob"}
    c = {"date": "2026-09-02", "de": {"id": "1"}, "vers": {"id": "2"}, "type": "libre", "source": "FotMob"}
    d = {"date": "2026-09-20", "de": {"id": "1"}, "vers": {"id": "2"}, "type": "pret", "source": "FotMob"}
    r1 = dedoublonner([b, a])
    assert len(r1) == 1 and r1[0]["date"] == "2026-09-01" and r1[0]["montant"] == 500000, r1
    assert len(dedoublonner([a, c])) == 2          # types contradictoires : rien n'est tranché
    assert len(dedoublonner([a, d])) == 2          # 19 jours d'écart : deux mouvements
    import tempfile
    # 1. Mouvements : prolongations ignorées, types seulement d'après la source, montant seulement s'il est donné
    pp = _fixture("equipe_9847_transferts.json")
    pp["fallback"]["team-9847"]["details"] = {"name": "Paris Saint-Germain"}
    nom, mv = parser_mouvements(pp, "9847", {"9847": "espn-160", "8593": "espn-1"})
    assert nom == "Paris Saint-Germain" and len(mv) == 13 and all(m["source"] == "FotMob" for m in mv), (nom, len(mv))
    par = {m["joueur"]["nom"]: m for m in mv}
    g = par["Mika Godts"]
    assert g["type"] == "transfert" and g["montant"] == 45000000 and g["date"] == "2026-08-16", g
    assert g["de"]["id"] == "8593" and g["de"]["fiche"] == "espn-1" and g["vers"]["fiche"] == "espn-160"
    assert g["de"]["logo"].endswith("/8593_small.png") and g["joueur"]["id"] == "1396372"
    assert "type" not in par["Maghnes Akliouche"] and "montant" not in par["Maghnes Akliouche"], par["Maghnes Akliouche"]   # frais absents = type inconnu
    assert par["Yoram Zague"]["type"] == "pret" and "montant" not in par["Yoram Zague"]
    assert par["Thomas Cordier"]["type"] == "libre"
    assert par["Douglas Luiz"]["type"] == "pret" and par["Douglas Luiz"]["montant"] > 0           # prêt payant : le montant est celui de la source
    assert par["Lewis Dobbin"]["type"] == "transfert" and "montant" not in par["Lewis Dobbin"]     # « undisclosed » : l'estimation n'est jamais utilisée
    assert par["Fabian Mrozek"]["type"] == "pret"                                                  # prêt et « free transfer » : le prêt l'emporte
    assert "Fabián Ruiz" not in par, "prolongation de contrat ignorée"
    assert type_mouvement({"fee": {"feeText": "loan return"}, "onLoan": False}) == "fin_pret"
    assert type_mouvement({"fee": None, "onLoan": False}) is None
    assert parser_mouvements({"fallback": {}}, "9847") is None
    # 2. Fusion : un mouvement sorti de la fenêtre n'est jamais supprimé ; la nouvelle lecture remplace le même mouvement
    ancien = [{"date": "2025-07-01", "de": {"id": "1"}, "vers": {"id": "2"}, "joueur": {"id": "9", "nom": "X"}, "source": "FotMob"}]
    fus = fusionner(ancien, mv[:3])
    assert len(fus) == 4 and fus[-1]["date"] == "2025-07-01"
    neuf = dict(mv[0], type="libre")
    assert len(fusionner(mv, [neuf])) == len(mv) and any(m.get("type") == "libre" for m in fusionner(mv, [neuf]))
    # 3. Valeurs : points mensuels, euros, naissance
    p = parser_valeurs(_fixture("joueur_1297165.json"))
    assert p["id"] == "1297165" and p["naissance"] == "2002-09-02" and len(p["v"]) == 16, p["v"][:2]
    assert p["v"][-1] == ["2026-12-01", 97274299] and p["v"][0] == ["2019-12-31", 150000]
    assert parser_valeurs({"data": {"id": 5, "marketValues": {"values": [{"date": "2026-01-01T00:00:00+00:00", "value": 0, "currency": "EUR"},
                                                                        {"date": "2026-02-01T00:00:00+00:00", "value": 10, "currency": "USD"}]}}})["v"] == []
    assert identite_ok(p, "2002-09-02") and identite_ok(p, "") and not identite_ok(p, "2002-09-03")
    import valeur_joueurs
    valeur_joueurs.executer = lambda *a, **k: False          # testé à part (télécharge le recensement)
    # 4. Passage complet sans réseau : fiche fm-<id>, effectif, cache 7 / 30 jours, liens, valeurs de repli seulement sans valeur du modèle, refus sur naissance
    with tempfile.TemporaryDirectory() as tmp:
        dc = os.path.join(tmp, "championnats", "clubs")
        os.makedirs(dc)
        os.makedirs(os.path.join(tmp, "championnats", "photos"))
        with open(os.path.join(dc, "fm-9847.json"), "w", encoding="utf-8") as f:
            json.dump({"id": "fm-9847", "effectif": [{"id": "fm-1297165", "nom": "Bradley Barcola", "naissance": "2002-09-02"},
                                                      {"id": "fm-777", "nom": "Autre", "naissance": "1990-01-01"},
                                                      {"id": "espn-5", "nom": "Joueur ESPN", "naissance": "1999-05-05"}]}, f)
        with open(os.path.join(tmp, "championnats", "photos", "fm_ids.json"), "w", encoding="utf-8") as f:
            json.dump({"regle": 1, "ids": {"espn-5": "12345"}}, f)
        appels: List[str] = []

        def faux(url: str) -> Optional[Dict[str, Any]]:
            appels.append(url)
            if "/teams/9847/transfers/" in url:
                return pp
            if "/players/1297165/" in url:
                return _fixture("joueur_1297165.json")
            if "/players/12345/" in url:
                d = _fixture("joueur_1297165.json")
                d["data"]["id"] = 12345
                return d                                          # naissance 2002-09-02 contre 1999-05-05 chez nous : refusé
            if "/players/777/" in url:
                return None
            return None
        j = date(2026, 12, 15)
        dv = os.path.join(tmp, "championnats", "valeurs")
        fe._ecrire(os.path.join(dv, "etat.json"), {"jour": "2026-12-14", "dates": ["2026-12-14"]})
        fe._ecrire(os.path.join(dv, "0.json"), {"fm-1396372": {"v": [40000], "b": 1, "h": 2}})
        b = executer(tmp, budget_min=5, auj=j, lire=faux)
        assert b["equipes"]["equipes_lues"] == 1 and b["index"]["joueurs_avec_mouvements"] >= 10, b
        sortie = os.path.join(tmp, SORTIE_DEFAUT)
        idx = fe._lire_json(os.path.join(sortie, "index.json"))
        assert idx["fiches"] == {"fm-9847": "9847"} or idx["fiches"].get("fm-9847") == "9847", idx["fiches"]
        pj = fe._lire_json(os.path.join(sortie, "joueurs", _shard("1396372") + ".json"))["1396372"]
        assert pj[0]["vers"]["id"] == "9847" and "joueur" not in pj[0] and pj[0]["montant"] == 45000000
        v = fe._lire_json(os.path.join(sortie, "valeurs", _shard("1297165") + ".json"))["1297165"]
        assert v["v"][-1] == ["2026-12-01", 97274299] and v["lu"] == "2026-12-15"
        assert fe._lire_json(os.path.join(sortie, "valeurs", _shard("12345") + ".json"))["12345"] == {"lu": "2026-12-15", "refuse": "naissance"}
        assert b["valeurs"]["avec_serie"] == 1 and b["valeurs"]["refuses"] == 1, b["valeurs"]
        assert not any("/players/1396372/" in a for a in appels), appels          # évalué par notre modèle : jamais lu
        liens = fe._lire_json(os.path.join(sortie, "liens.json"))["j"]
        assert liens == {"espn-5": "12345"}, liens
        # Cache : un second passage le même jour ne lit rien de frais
        appels.clear()
        executer(tmp, budget_min=5, auj=j + timedelta(days=3), lire=faux)
        assert not any("/teams/9847/" in a for a in appels) and not any("/players/1297165/" in a for a in appels), appels
        appels.clear()
        executer(tmp, budget_min=5, auj=j + timedelta(days=8), lire=faux)
        assert any("/teams/9847/" in a for a in appels) and not any("/players/1297165/" in a for a in appels), appels
        # Index : l'ancien mouvement conservé même si la page ne le donne plus
        ch = os.path.join(sortie, "clubs", "9847.json")
        doc = fe._lire_json(ch)
        doc["mouvements"].append({"date": "2025-01-01", "de": {"id": "1"}, "vers": {"id": "9847"}, "joueur": {"id": "55", "nom": "Ancien"}, "source": "FotMob"})
        fe._ecrire(ch, doc)
        executer(tmp, budget_min=5, auj=j + timedelta(days=20), lire=faux)
        assert any(m["joueur"]["id"] == "55" for m in fe._lire_json(ch)["mouvements"])
    # 5. Aucune requête /api/ possible
    try:
        lire_page("https://www.fotmob.com/api/x")
        raise SystemExit("assertion /api/ attendue")
    except AssertionError:
        pass
    print("[OK] transferts_fotmob : tests passés")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--donnees", default=".")
    ap.add_argument("--coupes", default=".", help="dossier du code (clubs/ des coupes d'Europe)")
    ap.add_argument("--sortie", default="")
    ap.add_argument("--budget-min", type=float, default=40.0)
    ap.add_argument("--equipes-max", type=int, default=None)
    ap.add_argument("--equipes", default="", help="essai : ne lire que ces identifiants d'équipes FotMob (séparés par des virgules)")
    ap.add_argument("--joueurs-max", type=int, default=None)
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
        return
    executer(a.donnees, a.sortie or None, a.budget_min, a.equipes_max, a.joueurs_max, coupes=a.coupes,
             seulement={x for x in a.equipes.split(",") if x} or None)


if __name__ == "__main__":
    main()
