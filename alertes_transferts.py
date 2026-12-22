#!/usr/bin/env python3
"""Transferts récents pour les ALERTES de l'appli (demande du propriétaire du 22/12/2026 : être prévenu d'un transfert touchant un club ou un joueur favori).

Source : pages SSR FotMob d'un championnat, `https://www.fotmob.com/leagues/<id>/transfers/x` (`transfers.data` = les 100 derniers mouvements annoncés des clubs du
championnat, ~150 Ko compressés), UNE page par championnat suivi : ~45 pages, ~2 min. Jamais `/api/*`. Les pages d'équipe (`transferts_fotmob.py`, cache de 7 jours) restent
la source de l'historique ; ce module ne sert qu'à la FRAÎCHEUR.

Un mouvement est NOUVEAU s'il n'a jamais été vu (clé joueur + club de départ + club d'arrivée) ET s'il est annoncé depuis moins de 7 jours. Le premier passage, et la première
lecture d'un championnat ajouté plus tard, n'annoncent rien (tout est noté « vu »). Un mouvement dont le montant ou le type est précisé ensuite est complété, jamais réannoncé.

Identifiants : jamais de rapprochement par nom. Club = `fm-<id FotMob>` + fiche prouvée (`transferts/index.json`) + fiches du même club (`agenda_widgets.classes_depuis_index` :
UEFA, clubs du monde) ; joueur = `fm-<id FotMob>` + joueurs de nos fiches reliés à ce même id (`transferts/liens.json`) + identifiants de leur entrée de l'index de recherche.

Sorties (`championnats/transferts/`) :
  alertes.json       {v, maj, mouvements: [...]}   mouvements vus depuis 48 h (lu par le serveur de notifications, volontairement petit)
  recents.json       idem sur 10 jours            (lu par la page Transferts : le flux quotidien ne les a pas forcément encore)
  alertes_vus.json   {v, ligues: {clé: premier relevé}, vus: {clé de mouvement: dernier jour vu}}
Mouvement : {id, vu (UTC, moment où NOUS l'avons vu), d (jour d'annonce), e? (date d'effet si postérieure), t? (transfert | pret | libre | fin_pret), m? (EUR),
             j: {n, ids[], f? {c, p} | {i}, d? drapeau, fr?, ph?}, de?: {n, ids[], i, f?, g?}, a?: {...}}

Usage : python alertes_transferts.py --donnees DIR [--ligues fl1,pl]     python alertes_transferts.py --test (sans réseau, fixture réelle allégée)
Cadence : `delai_min` (30 min les derniers jours d'un mercato, 60 min pendant un mercato, 6 h sinon), appliquée par `veille_ligues.passage_transferts`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agenda_widgets  # noqa: E402
import fotmob_effectifs as fe  # noqa: E402
import transferts_fotmob as tf  # noqa: E402

DOSSIER = os.path.join("championnats", "transferts")
AGE_MAX_J = 7            # un mouvement annoncé il y a plus longtemps n'est jamais présenté comme nouveau
HEURES_ALERTES = 48
JOURS_RECENTS = 10
JOURS_VUS = 200          # une page garde ~100 mouvements : jusqu'à 6 mois en période creuse
MAX_ALERTES = 800
SANS_CLUB = "2"          # « Free agent » de FotMob : pas un club
# Fenêtres (mois, jour) des mercatos des championnats suivis, un peu élargies ; fins = derniers jours des grands championnats
MERCATOS = (((12, 15), (12, 31)), ((1, 1), (2, 10)), ((6, 10), (9, 15)))
FINS = (((1, 29), (2, 3)), ((8, 29), (9, 3)))


def delai_min(maintenant: datetime) -> int:
    """Minutes entre deux relevés."""
    md = (maintenant.month, maintenant.day)
    if any(a <= md <= b for a, b in FINS):
        return 30
    return 60 if any(a <= md <= b for a, b in MERCATOS) else 360


def ligues_suivies() -> Dict[str, int]:
    """{ligue: id FotMob} de TOUS les championnats de `ligues.LIGUES`."""
    import ligues
    out = {}
    for lg, cfg in ligues.LIGUES.items():
        fid = cfg.get("fm_id") or fe.FM_SUPPL.get(lg)
        if fid:
            out[lg] = int(fid)
    return out


def cle(m: Dict[str, Any]) -> str:
    def c(x: Any) -> str:
        x = x or {}
        return str(x.get("id") or x.get("nom") or "")
    return f"{m['joueur']['id']}:{c(m.get('de'))}:{c(m.get('vers'))}"


def parser_page(pp: Dict[str, Any], fid: int) -> Optional[List[Dict[str, Any]]]:
    """Mouvements de la page d'un championnat (avec `effet`), ou None si ce n'est pas la bonne page ou si la structure manque."""
    det = pp.get("details") or {}
    data = (pp.get("transfers") or {}).get("data") if isinstance(pp.get("transfers"), dict) else None
    if str(det.get("id")) != str(fid) or not isinstance(data, list):
        return None
    out = []
    for e in data:
        m = tf.lire_mouvement(e, {})
        if not m:
            continue
        effet = str(e.get("fromDate") or "")[:10]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", effet) and effet > m["date"]:
            m["effet"] = effet
        out.append(m)
    return out


def _ids_entree(e: Dict[str, Any]) -> List[str]:
    """Identifiants d'une entrée de l'index de recherche (`ids` mêle chaînes et objets {id, source})."""
    out = []
    for i in [e.get("p"), e.get("i")] + list(e.get("ids") or []):
        i = i.get("id") if isinstance(i, dict) else i
        if i and str(i) not in out:
            out.append(str(i))
    return out


class Identites:
    """Identifiants PROUVÉS des clubs et des joueurs, d'après les fichiers publiés."""

    def __init__(self, donnees: str) -> None:
        ch = os.path.join(donnees, "championnats")
        intl = os.path.join(donnees, "internationales", "fiches", "clubs")
        idx = fe._lire_json(os.path.join(ch, "clubs", "index.json"))
        self.fiches = {str(c.get("id")): c for c in idx.get("clubs") or [] if isinstance(c, dict)}
        self.classes = agenda_widgets.classes_depuis_index(idx, fe._lire_json(os.path.join(intl, "correspondances.json")), fe._lire_json(os.path.join(intl, "index.json")))
        self.club: Dict[str, str] = {}
        for fiche, tid in (fe._lire_json(os.path.join(ch, "transferts", "index.json")).get("fiches") or {}).items():
            self.club[str(tid)] = str(fiche)
        for fid in self.fiches:
            if fid.startswith("fm-"):
                self.club.setdefault(fid[3:], fid)
        self.joueur: Dict[str, List[str]] = {}
        for nos, fm in (fe._lire_json(os.path.join(ch, "transferts", "liens.json")).get("j") or {}).items():
            self.joueur.setdefault(str(fm), []).append(str(nos))
        self.recherche: Dict[str, Dict[str, Any]] = {}
        dr = os.path.join(ch, "recherche_joueurs")
        for fn in sorted(os.listdir(dr)) if os.path.isdir(dr) else []:
            if not re.fullmatch(r"[a-z_0-9]\.json|autres\.json", fn):
                continue
            try:
                with open(os.path.join(dr, fn), encoding="utf-8") as f:
                    liste = json.load(f)
            except (OSError, ValueError):
                continue
            for e in liste if isinstance(liste, list) else []:
                for i in _ids_entree(e):
                    self.recherche.setdefault(i, e)

    def habiller_club(self, c: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not c:
            return None
        out: Dict[str, Any] = {"n": c.get("nom") or ""}
        tid = str(c.get("id") or "")
        if not tid:
            return {**out, "ids": []}
        if tid == SANS_CLUB:
            return {"n": "Sans club", "i": tid, "ids": []}
        ids = {"fm-" + tid}
        fiche = self.club.get(tid)
        if fiche:
            ids |= {x for x in self.classes.de(fiche)}
            out["f"] = fiche
            e = self.fiches.get(fiche) or {}
            out["n"] = e.get("nom") or out["n"]
            if e.get("ligue"):
                out["g"] = str(e["ligue"]).split("-")[0]
        return {**out, "i": tid, "ids": sorted(ids)}

    def habiller_joueur(self, j: Dict[str, Any]) -> Dict[str, Any]:
        ids = ["fm-" + j["id"]] + sorted(self.joueur.get(j["id"], []))
        out: Dict[str, Any] = {"n": j.get("nom") or ""}
        e = next((self.recherche[i] for i in ids if i in self.recherche), None)
        if e:
            ids += [i for i in _ids_entree(e) if i not in ids]
            out["n"] = e.get("n") or out["n"]
            out["f"] = {"c": e["c"], "p": e["p"]} if e.get("c") and e.get("p") else {"i": e.get("i")}
            for k in ("d", "fr"):
                if e.get(k):
                    out[k] = e[k]
        out["ids"] = ids
        return out


def compacter(m: Dict[str, Any], idt: Identites, vu: str) -> Dict[str, Any]:
    r: Dict[str, Any] = {"id": cle(m), "vu": vu, "d": m["date"], "j": idt.habiller_joueur(m["joueur"])}
    for a, b in (("effet", "e"), ("type", "t"), ("montant", "m")):
        if m.get(a):
            r[b] = m[a]
    for a, b in (("de", "de"), ("vers", "a")):
        c = idt.habiller_club(m.get(a))
        if c:
            r[b] = c
    return r


def mettre_a_jour(etat: Dict[str, Any], recents: List[Dict[str, Any]], lus: Dict[str, List[Dict[str, Any]]], idt: Identites, maintenant: datetime
                  ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], int]:
    """(état, mouvements récents, nombre de nouveaux) d'après les pages lues `{ligue: mouvements}`. Fonction pure (hors `idt`)."""
    iso, auj = maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), maintenant.date().isoformat()
    ligues_vues, vus = dict(etat.get("ligues") or {}), dict(etat.get("vus") or {})
    limite = (maintenant - timedelta(days=AGE_MAX_J)).date().isoformat()
    par_id = {m["id"]: m for m in recents}
    actuels = {cle(m) for lg, ms in lus.items() if lg in ligues_vues for m in ms}    # championnat lu pour la première fois : noté, pas annoncé
    n = 0
    for lg, ms in sorted(lus.items()):
        for m in ms:
            k = cle(m)
            if k in par_id:      # déjà annoncé : montant, type, date d'effet précisés depuis
                r = compacter(m, idt, par_id[k]["vu"])
                r["d"] = par_id[k]["d"]
                par_id[k] = {**par_id[k], **r}
            elif k not in vus and m["date"] >= limite and k in actuels:
                par_id[k] = compacter(m, idt, iso)
                n += 1
            vus[k] = auj
        ligues_vues.setdefault(lg, auj)
    vieux = (maintenant - timedelta(days=JOURS_VUS)).date().isoformat()
    borne = (maintenant - timedelta(days=JOURS_RECENTS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    gardes = sorted((m for m in par_id.values() if m["vu"] >= borne), key=lambda m: (m["vu"], m["id"]), reverse=True)
    return {"v": 1, "ligues": ligues_vues, "vus": {k: v for k, v in sorted(vus.items()) if v >= vieux}}, gardes, n


def _ecrire_si_change(chemin: str, doc: Dict[str, Any]) -> bool:
    ancien = fe._lire_json(chemin)
    if {k: v for k, v in ancien.items() if k != "maj"} == {k: v for k, v in doc.items() if k != "maj"}:
        return False
    fe._ecrire(chemin, doc)
    return True


def executer(donnees: str, seulement: Optional[List[str]] = None, maintenant: Optional[datetime] = None,
             lire: Callable[[str], Optional[Dict[str, Any]]] = tf.lire_page) -> Dict[str, Any]:
    maintenant = maintenant or datetime.now(timezone.utc)
    base = os.path.join(donnees, DOSSIER)
    lus: Dict[str, List[Dict[str, Any]]] = {}
    echecs = []
    for lg, fid in ligues_suivies().items():
        if seulement and lg not in seulement:
            continue
        pp = lire(f"https://www.fotmob.com/leagues/{fid}/transfers/x")
        ms = parser_page(pp, fid) if pp else None
        if ms is None:
            echecs.append(lg)
        else:
            lus[lg] = ms
    if not lus:
        print("[ALERTES] aucune page de championnat lisible : fichiers précédents gardés")
        return {"lus": 0, "nouveaux": 0, "echecs": echecs}
    etat = fe._lire_json(os.path.join(base, "alertes_vus.json"))
    recents = fe._lire_json(os.path.join(base, "recents.json")).get("mouvements") or []
    etat, recents, n = mettre_a_jour(etat, recents, lus, Identites(donnees), maintenant)
    iso = maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")
    borne = (maintenant - timedelta(hours=HEURES_ALERTES)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _ecrire_si_change(os.path.join(base, "alertes_vus.json"), etat)
    _ecrire_si_change(os.path.join(base, "recents.json"), {"v": 1, "source": "FotMob", "maj": iso, "mouvements": recents})
    # Fichier du serveur : le strict nécessaire (identifiants et textes), 48 h
    alertes = []
    for m in [m for m in recents if m["vu"] >= borne][:MAX_ALERTES]:
        a = {k: m[k] for k in ("id", "vu", "d", "e", "t", "m") if k in m}
        a["j"] = {"n": m["j"]["n"], "ids": m["j"]["ids"]}
        for c in ("de", "a"):
            if c in m:
                a[c] = {k: m[c][k] for k in ("n", "ids", "f") if k in m[c]}
        alertes.append(a)
    _ecrire_si_change(os.path.join(base, "alertes.json"), {"v": 1, "maj": iso, "mouvements": alertes})
    print(f"[ALERTES] {len(lus)} championnat(s) lu(s), {n} nouveau(x) mouvement(s), {len(alertes)} sur 48 h, {len(recents)} sur {JOURS_RECENTS} jours"
          + (f" ; pages illisibles : {', '.join(echecs)}" if echecs else ""))
    return {"lus": len(lus), "nouveaux": n, "echecs": echecs}


# ------------------------------------------------------------------------------
# Tests (sans réseau)
# ------------------------------------------------------------------------------
def _test() -> None:
    u = timezone.utc
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "fixtures", "transferts_fotmob", "ligue_fl1.json"), encoding="utf-8") as f:
        page = json.load(f)
    ms = parser_page(page, 53)
    assert ms and parser_page(page, 47) is None and parser_page({"details": {"id": 53}}, 53) is None
    t = ms[0]
    assert t["joueur"]["nom"] == "Matt Turner" and t["type"] == "pret" and t["date"] == "2026-12-22" and t["effet"] == "2027-01-01" and "montant" not in t, t
    assert cle(t) == "729988:9748:6580"
    assert [delai_min(datetime(*d, tzinfo=u)) for d in ((2026, 12, 14), (2026, 12, 22), (2027, 1, 31), (2027, 2, 11), (2027, 7, 1), (2027, 9, 1), (2027, 11, 1))] == [360, 60, 30, 360, 60, 30, 360]
    assert len(ligues_suivies()) >= 45 and ligues_suivies()["fl1"] == 53
    with tempfile.TemporaryDirectory() as d:
        ch = os.path.join(d, "championnats")
        fe._ecrire(os.path.join(ch, "clubs", "index.json"), {"clubs": [{"id": "espn-167", "nom": "Lyon", "ligue": "fl1", "uefa_id": "50075"}]})
        fe._ecrire(os.path.join(ch, "transferts", "index.json"), {"fiches": {"espn-167": "9748"}})
        fe._ecrire(os.path.join(ch, "transferts", "liens.json"), {"j": {"espn-55": "729988"}})
        os.makedirs(os.path.join(ch, "recherche_joueurs"))
        with open(os.path.join(ch, "recherche_joueurs", "t.json"), "w", encoding="utf-8") as f:
            json.dump([{"n": "Matt Turner", "c": "espn-167", "p": "espn-55", "ids": [{"id": "espn-55", "source": "ESPN"}, {"id": "250001", "source": "UEFA"}], "d": "us"}], f)
        t0 = datetime(2026, 12, 22, 5, 0, tzinfo=u)
        lire_ch = lambda nom: fe._lire_json(os.path.join(ch, "transferts", nom))
        # 1er passage : rien n'est annoncé
        sans = {**page, "transfers": {"data": page["transfers"]["data"][1:]}}
        b = executer(d, ["fl1"], t0, lambda url: sans)
        assert b["nouveaux"] == 0 and lire_ch("alertes.json")["mouvements"] == [] and len(lire_ch("alertes_vus.json")["vus"]) == len(ms) - 1
        # 2e passage : le nouveau mouvement seul, avec tous les identifiants prouvés
        b = executer(d, ["fl1"], t0 + timedelta(hours=1), lambda url: page)
        a = lire_ch("alertes.json")["mouvements"]
        assert b["nouveaux"] == 1 and len(a) == 1 and a[0]["vu"] == "2026-12-22T06:00:00Z", (b, a)
        assert a[0]["de"] == {"n": "Lyon", "ids": ["50075", "espn-167", "fm-9748"], "f": "espn-167"} and a[0]["a"]["ids"] == ["fm-6580"] and "f" not in a[0]["a"], a
        assert a[0]["j"] == {"n": "Matt Turner", "ids": ["fm-729988", "espn-55", "250001"]}, a
        r = lire_ch("recents.json")["mouvements"][0]
        assert r["j"]["f"] == {"c": "espn-167", "p": "espn-55"} and r["j"]["d"] == "us" and r["de"]["g"] == "fl1" and r["de"]["i"] == "9748", r
        # rien de neuf : fichiers inchangés (pas de commit) ; montant précisé : complété sans être réannoncé
        avant = lire_ch("alertes.json")
        assert executer(d, ["fl1"], t0 + timedelta(hours=2), lambda url: page)["nouveaux"] == 0 and lire_ch("alertes.json") == avant
        p2 = json.loads(json.dumps(page)); p2["transfers"]["data"][0]["fee"] = {"feeText": "x", "value": 2500000}
        assert executer(d, ["fl1"], t0 + timedelta(hours=3), lambda url: p2)["nouveaux"] == 0
        a = lire_ch("alertes.json")["mouvements"]
        assert len(a) == 1 and a[0]["m"] == 2500000 and a[0]["vu"] == "2026-12-22T06:00:00Z", a
        # nouveau championnat lu : silencieux ; page illisible : fichiers gardés ; 48 h puis 10 jours
        p3 = {**p2, "details": {"id": 47}, "transfers": {"data": [{**p2["transfers"]["data"][0], "playerId": 1}]}}
        assert executer(d, ["pl"], t0 + timedelta(hours=4), lambda url: p3)["nouveaux"] == 0
        assert executer(d, ["fl1"], t0 + timedelta(hours=5), lambda url: None)["lus"] == 0 and len(lire_ch("alertes.json")["mouvements"]) == 1
        executer(d, ["fl1"], t0 + timedelta(days=4), lambda url: p2)
        assert lire_ch("alertes.json")["mouvements"] == [] and len(lire_ch("recents.json")["mouvements"]) == 1
        executer(d, ["fl1"], t0 + timedelta(days=12), lambda url: p2)
        assert lire_ch("recents.json")["mouvements"] == []
        # mouvement jamais vu mais annoncé il y a plus de 7 jours : noté, pas annoncé
        p4 = json.loads(json.dumps(p2)); p4["transfers"]["data"].insert(0, {**p2["transfers"]["data"][0], "playerId": 2})
        assert executer(d, ["fl1"], t0 + timedelta(days=13), lambda url: p4)["nouveaux"] == 0
    print("[OK] alertes_transferts : tests passés")


def main() -> None:
    ap = argparse.ArgumentParser(description="Transferts récents pour les alertes de l'appli")
    ap.add_argument("--donnees", default="../donnees-football")
    ap.add_argument("--ligues", default="")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
        return
    b = executer(a.donnees, [x for x in a.ligues.split(",") if x] or None)
    if not b["lus"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
