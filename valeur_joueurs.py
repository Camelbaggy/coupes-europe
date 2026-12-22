#!/usr/bin/env python3
"""Valeur des joueurs calculée par NOTRE modèle (22/12/2026, demande du propriétaire) : remplace les valeurs marchandes Transfermarkt et FotMob partout.

Méthode, mesures et limites : `docs/valeur_joueurs.md`. En bref :
  1. `valeur_modele.json` (appris par `tools/entrainer_valeurs.py` sur les indemnités réellement payées) donne le prix de transfert estimé d'un joueur à une date ;
  2. la série mensuelle est lissée par un filtre de Kalman : un match isolé ne fait pas de pic, un transfert ou un nouveau contrat fait une marche nette ;
  3. la fourchette (environ 2 transferts payants sur 3) et les facteurs viennent du modèle et de ses erreurs mesurées sur des mercatos jamais vus.

Aucune valeur marchande n'est lue. Faits utilisés : indemnités, dates et clubs des transferts (Transfermarkt, FotMob), feuilles de match depuis 2012
(jeu `transfermarkt-datasets`), matchs collectés par le projet, naissance, poste, contrat, sélections.

Sortie `championnats/valeurs/` : `<NN>.json` (NN = crc32(id de fiche) mod 128 ; `{id: {v: [k€, …], b, h, f, c…} | "id principal"}` ; `v` est alignée sur la FIN de
`etat.json.dates`), `comparables.json` (transferts réels cités par `c`), `etat.json`.

    python valeur_joueurs.py --donnees DIR [--coupes .] [--cache DIR] [--jour AAAA-MM-JJ]
    python valeur_joueurs.py --test
"""
from __future__ import annotations

import argparse
import bisect
import csv
import io
import json
import math
import multiprocessing
import os
import re
import sys
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transfermarkt  # noqa: E402
import transfermarkt_matchs  # noqa: E402
import valeur_modele as vm  # noqa: E402

ICI = os.path.dirname(os.path.abspath(__file__))
DOSSIER = os.path.join("championnats", "valeurs")
MODELE = os.path.join(ICI, "valeur_modele.json")
REGLE = 1
PARTS = 128
DEBUT = "2014-07-01"              # premiers prix appris : mercato d'été 2014
MOIS_FINS = 24                    # points mensuels sur 24 mois, trimestriels avant
CHAMPIONNATS_TM = {"BE1", "DK1", "ES1", "FR1", "GB1", "GR1", "IT1", "L1", "NL1", "PO1", "RU1", "SC1", "TR1", "UKR1"}    # feuilles de match complètes depuis 2012
SANS_CLUB = {"515", "123", "75", "2113", ""}       # sans club, retraité, inconnu, pause (identifiants Transfermarkt)
POSTES = {"GOALKEEPER": "G", "DEFENDER": "D", "MIDFIELDER": "M", "FORWARD": "A", "Goalkeeper": "G", "Defender": "D", "Midfield": "M", "Attack": "A"}
TABLES = ("players", "clubs", "games", "appearances", "transfers")
SALIMT_SEL = "https://raw.githubusercontent.com/salimt/football-datasets/main/datalake/transfermarkt/player_national_performances/player_national_performances.csv"


def _json(chemin: str, defaut: Any) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def _iso(j: int) -> str:
    return date.fromordinal(j).isoformat()


# ------------------------------------------------------------------------------
# Sources
# ------------------------------------------------------------------------------
def lecteur(cache: Optional[str]) -> Callable[[str], Iterable[Dict[str, str]]]:
    """Table -> lignes. `cache` : dossier des fichiers déjà téléchargés (`<table>.csv.gz`, `salimt.csv`, `selections.csv`), complété au besoin."""
    adresses = {"salimt": transfermarkt.salimt_url(), "selections": SALIMT_SEL}

    def lire(nom: str) -> Iterable[Dict[str, str]]:
        gz = nom in TABLES
        chemin = os.path.join(cache, nom + (".csv.gz" if gz else ".csv")) if cache else ""
        if chemin and os.path.exists(chemin):
            with open(chemin, "rb") as f:
                brut = f.read()
        else:
            url = transfermarkt.base_url() + nom + ".csv.gz" if gz else adresses[nom]
            brut, _ = transfermarkt._ouvrir(url, essais=3 if gz else 2, timeout=180) if url else (None, {})
            if brut and chemin:
                os.makedirs(cache or ".", exist_ok=True)
                with open(chemin, "wb") as f:
                    f.write(brut)
        if not brut:
            if gz:
                raise RuntimeError(f"table {nom} illisible")
            print(f"[WARN] valeurs : {nom} illisible, ignoré")
            return []
        if gz:
            import gzip
            return csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(brut)), encoding="utf-8"))
        return csv.DictReader(io.TextIOWrapper(io.BytesIO(brut), encoding="utf-8-sig"))
    return lire


def _mode_pret(tr: List[Tuple[int, str, str, Optional[float], str]]) -> List[Tuple[int, str, str, Optional[float], str]]:
    """Marque « pret » un mouvement suivi, dans les 13 mois et demi, du retour inverse sans indemnité (Transfermarkt ne nomme pas les prêts)."""
    out = []
    for i, t in enumerate(tr):
        typ = t[4]
        if not typ and any(u[1] == t[2] and u[2] == t[1] and u[0] - t[0] <= 410 and not u[3] for u in tr[i + 1:i + 4]):
            typ = "pret"
        elif not typ and i and any(u[4] == "pret" and u[1] == t[2] and u[2] == t[1] for u in out[-3:]):
            typ = "fin_pret"
        out.append((*t[:4], typ))
    return out


class Monde:
    """Tout ce qui décrit le passé : joueurs, clubs, niveaux, finances, contrats."""

    def __init__(self) -> None:
        self.elo = vm.Elo()
        self.joueurs: Dict[str, vm.Joueur] = {}
        self.noms: Dict[str, str] = {}
        self.club_actuel: Dict[str, str] = {}
        self.ligue: Dict[str, str] = {}
        self.nom_club: Dict[str, str] = {}
        self.contrats: Dict[str, List[Tuple[int, int, str]]] = {}      # joueur -> [(connu depuis, échéance, club)]
        self.nom_fiche: Dict[str, str] = {}
        self.pays: Dict[str, str] = {}
        self.force: Dict[str, float] = {}
        self.fin_tm = 0
        self.elite: Set[Tuple[str, int]] = set()          # (club, saison) dont tous les matchs sont connus
        self.fin: vm.Finances = None  # type: ignore[assignment]
        self.lignes_fin: List[Tuple[int, str, str, float]] = []

    def charger(self, lire: Callable[[str], Iterable[Dict[str, str]]]) -> None:
        for c in lire("clubs"):
            self.nom_club[c["club_id"]] = c.get("name") or ""
            if c.get("domestic_competition_id"):
                self.ligue[c["club_id"]] = c["domestic_competition_id"]
        gs = [g for g in lire("games") if g.get("home_club_id") and g.get("away_club_id") and g.get("date")]
        ids_dates = sorted((int(g["game_id"]), vm.jour(g["date"])) for g in gs)
        gs = sorted((g for g in gs if g.get("home_club_goals") and g.get("away_club_goals") and g.get("competition_type") != "national_team_competition"),
                    key=lambda g: (g["date"], int(g["game_id"])))
        niveau: Dict[str, Tuple[str, float, float]] = {}
        for g in gs:
            niveau[g["game_id"]] = (g["home_club_id"], *self.elo.match(vm.jour(g["date"]), g["home_club_id"], g["away_club_id"], int(g["home_club_goals"]), int(g["away_club_goals"])))
        equipe_a: Dict[str, str] = {}
        jour_contrat = 0
        for p in lire("players"):
            sous, pid = p.get("sub_position") or "", p["player_id"]
            g = vm.SOUS.get(sous) or POSTES.get(p.get("position") or "")
            self.noms[pid] = p.get("name") or ""
            self.club_actuel[pid] = p.get("current_club_id") or ""
            if p.get("current_national_team_id"):
                equipe_a[pid] = p["current_national_team_id"]
            if g and re.match(r"\d{4}-\d{2}-\d{2}", p.get("date_of_birth") or ""):
                self.joueurs[pid] = vm.Joueur(vm.jour(p["date_of_birth"]), sous, g)
                self.pays[pid] = p.get("country_of_citizenship") or ""
                if re.match(r"\d{4}-\d{2}-\d{2}", p.get("contract_expiration_date") or ""):
                    self.contrats.setdefault(pid, []).append((0, vm.jour(p["contract_expiration_date"]), p.get("current_club_id") or ""))
        for a in lire("appearances"):
            q, e = self.joueurs.get(a["player_id"]), niveau.get(a["game_id"])
            if q is None or e is None:
                continue
            ec, ea = (e[1], e[2]) if e[0] == a["player_club_id"] else (e[2], e[1])
            j = vm.jour(a["date"])
            jour_contrat = max(jour_contrat, j)
            q.ap.append((j, a["player_club_id"], int(a["minutes_played"] or 0), int(a["goals"] or 0), int(a["assists"] or 0), ec, ea, vm.COUPES_EUROPE.get(a["competition_id"], 0.0)))
        self.fin_tm = jour_contrat
        nb = Counter((c, vm.saison(j)) for c, h in self.elo.h.items() for j in h[0])
        self.elite = {k for k, n in nb.items() if n >= 15}
        haut: Counter = Counter(self.pays[pid] for pid, q in self.joueurs.items() if self.pays.get(pid) and sum(a[2] for a in q.ap if a[5] > 1700) >= 3000)
        self.force = {c: math.log1p(haut[c]) for c in set(self.pays.values()) if c}
        for pid, q in self.joueurs.items():
            q.pays = self.force.get(self.pays.get(pid, ""))
        self._selections(lire("selections"), set(equipe_a.values()), ids_dates)
        for pid, eq in equipe_a.items():      # international A connu à la date du relevé
            q = self.joueurs.get(pid)
            if q is not None and q.intl is None:
                q.intl = self.fin_tm
        self._contrats_anciens(lire("salimt"))
        bruts: Dict[str, List[Tuple[int, str, str, Optional[float], str]]] = defaultdict(list)
        limite = vm.jour("2027-12-31")
        for t in lire("transfers"):
            j = vm.jour(t["transfer_date"])
            if t["player_id"] in self.joueurs and j <= limite:
                f = float(t["transfer_fee"]) if t.get("transfer_fee") else None
                bruts[t["player_id"]].append((j, t["from_club_id"], t["to_club_id"], f, ""))
        self.bruts = bruts

    def _selections(self, lignes: Iterable[Dict[str, str]], equipes_a: set, ids_dates: List[Tuple[int, int]]) -> None:
        """Première sélection A : l'identifiant du match donne une date approchée (matchs voisins du recensement) ; les feuilles étant créées
        6 à 15 mois à l'avance, un an est ajouté, pour ne jamais utiliser une sélection avant qu'elle ait eu lieu."""
        ids = [a for a, _ in ids_dates]
        joueurs_eq: Dict[str, List[str]] = defaultdict(list)
        for r in lignes:
            q = self.joueurs.get(r.get("player_id") or "")
            if q is None or not (r.get("debut_game_id") or "").replace(".", "").isdigit():
                continue
            k = bisect.bisect_left(ids, int(float(r["debut_game_id"])))
            v = sorted(d for _, d in ids_dates[max(0, k - 15):k + 15])
            if len(v) < 20 or v[-6] - v[5] > 150:
                continue
            q.sel.append(v[len(v) // 2] + vm.AN)
            if r.get("team_id") not in equipes_a:
                continue
            q.intl = v[len(v) // 2] + vm.AN
            joueurs_eq[r["team_id"]].append(r["player_id"])
        for eq, l in joueurs_eq.items():       # force de la sélection : nombre d'internationaux ayant joué 3 000 minutes à un niveau de haut de tableau européen
            n = sum(1 for pid in l if sum(a[2] for a in self.joueurs[pid].ap if a[5] > 1700) >= 3000)
            for pid in l:
                self.joueurs[pid].nation = 1 + math.log1p(n)

    def _contrats_anciens(self, lignes: Iterable[Dict[str, str]]) -> None:
        """Relevé de contrats de septembre 2025 : échéance connue depuis la dernière prolongation, sinon depuis l'arrivée au club."""
        rel = vm.jour("2025-09-13")
        for r in lignes:
            pid = r.get("player_id") or ""
            pret = bool(r.get("on_loan_from_club_id"))
            ech = (r.get("contract_there_expires") if pret else r.get("contract_expires")) or ""
            if pid not in self.joueurs or not re.match(r"\d{4}-\d{2}-\d{2}", ech):
                continue
            dep = max((x[:10] for x in (r.get("joined"), r.get("date_of_last_contract_extension")) if re.match(r"\d{4}-\d{2}-\d{2}", x or "")), default="")
            club = str(r.get("on_loan_from_club_id") if pret else r.get("current_club_id") or "").split(".")[0]
            self.contrats.setdefault(pid, []).append((min(vm.jour(dep), rel) if dep else rel, vm.jour(ech), club))

    def finir(self) -> None:
        """Mouvements triés, prêts reconnus, finances des clubs, cumuls."""
        for pid, l in self.bruts.items():
            l = _mode_pret(sorted(l, key=lambda x: (x[0], x[4] == "")))
            self.bruts[pid] = l
            q = self.joueurs[pid]
            q.tr = [(t[0], t[1], t[2], t[3] if t[4] not in ("pret", "fin_pret") else None) for t in l]
            self.lignes_fin += [(t[0], t[1], t[2], t[3]) for t in q.tr if t[3]]
        self.fin = vm.Finances(self.lignes_fin, self.ligue, self.elite, CHAMPIONNATS_TM)
        for q in self.joueurs.values():
            q.finir()

    # -- état d'un joueur à une date ----------------------------------------------------
    def club(self, pid: str, j: int) -> str:
        """Club PROPRIÉTAIRE la veille du jour `j` (le club prêteur pendant un prêt)."""
        prop = ""
        for t in self.bruts.get(pid, ()):
            if t[0] >= j:
                break
            prop = (t[1] if t[4] == "pret" and not (prop and prop != t[1]) else prop if t[4] == "pret" else t[2])
        if prop:
            return prop
        q = self.joueurs[pid]
        k = bisect.bisect_left(q.js, j)
        return q.ap[k - 1][1] if k else ""

    def contrat(self, pid: str, j: int, club: str) -> Optional[float]:
        """Années de contrat restantes, si l'échéance est connue à cette date et signée dans le club actuel."""
        cs = self.contrats.get(pid)
        if not cs:
            return None
        rec = next((c for c in cs if c[0] == 0), None)       # relevé le plus récent (juin 2026)
        anc = next((c for c in cs if c[0] > 0), None)
        c = None
        if rec and rec[2] == club and (j >= self.fin_tm or (anc and anc[1] == rec[1] and j >= anc[0])):
            c = rec
        elif anc and anc[2] == club and j >= anc[0]:
            c = anc
        if c is None or c[1] < j - 30:
            return None
        return min(max((c[1] - j) / 365.25, 0.05), 6.0)


# ------------------------------------------------------------------------------
# Nos données : fiches, matchs de la saison, transferts FotMob
# ------------------------------------------------------------------------------
def fiches_clubs(donnees: str, coupes: Optional[str]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for d, motif in ((os.path.join(donnees, "championnats", "clubs"), r"(espn|fm)-[^.]*\.json"), (os.path.join(coupes or ICI, "clubs"), r"\d+\.json")):
        for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if re.fullmatch(motif, fn):
                doc = _json(os.path.join(d, fn), {})
                if doc:
                    out[fn[:-5]] = {k: doc.get(k) for k in ("nom", "ligue", "uefa_id", "effectif", "saison")}
    return out


def clubs_vers_tm(fiches: Dict[str, Dict[str, Any]], D: Dict[str, Any], racine_tm: Dict[str, str], w: Monde) -> Dict[str, str]:
    """Fiche de club -> identifiant Transfermarkt : lien publié (`clubs.json`), sinon club actuel ou dernière destination d'au moins 3 joueurs de l'effectif et de la moitié
    des joueurs reliés ; un identifiant réclamé par deux clubs différents n'est pas retenu."""
    out = dict(D["fiche_tm"])
    pris = {v: k for k, v in out.items()}
    for f, doc in fiches.items():
        if f in out:
            continue
        votes: Counter = Counter()
        n = 0
        for x in doc.get("effectif") or []:
            t = racine_tm.get(str(x.get("id")))
            if not t or x.get("parti"):
                continue
            n += 1
            cs = {w.club_actuel.get(t, "")} | {m[2] for m in w.bruts.get(t, [])[-2:]}
            votes.update(c for c in cs if c not in SANS_CLUB)
        if votes:
            (c, k), *reste = votes.most_common(2)
            if k >= 3 and 2 * k >= n and not (reste and reste[0][1] == k):
                autre = pris.get(c)
                if autre is None or fiches.get(f, {}).get("uefa_id") == autre or fiches.get(autre, {}).get("uefa_id") == f:
                    out[f] = c
                    pris.setdefault(c, f)
    return out


def ajouter_projet(w: Monde, donnees: str, coupes: Optional[str], auj: date) -> Dict[str, Dict[str, Any]]:
    """Complète le monde avec nos données (matchs depuis la fin du recensement, transferts FotMob) et retourne nos joueurs : {clé: {ids, nom}}.
    La clé est l'identifiant Transfermarkt quand le lien est prouvé, sinon `x:<id de fiche>` (le joueur n'a alors que nos données)."""
    import transferts_flux
    D = transferts_flux.charger(donnees, avec_valeurs=False)
    fiches = fiches_clubs(donnees, coupes)
    qid_tm = {q: t for t, q in D["tm_q"].items()}
    for doc in fiches.values():
        for x in doc.get("effectif") or []:
            q = str((x.get("wd") or {}).get("qid") or "")
            if q in qid_tm:
                D["tm_j"].setdefault(str(x["id"]), qid_tm[q])
    di = os.path.join(donnees, "internationales", "fiches", "joueurs")
    intl: Dict[str, Dict[str, Any]] = {}
    for fn in sorted(os.listdir(di)) if os.path.isdir(di) else []:
        if re.fullmatch(r"\d+\.json", fn):
            intl.update(_json(os.path.join(di, fn), {}).get("joueurs") or {})
    comps = transferts_flux.composantes(D)
    cle_de: Dict[str, str] = {}
    fm_de: Dict[str, str] = {}
    out: Dict[str, Dict[str, Any]] = {}
    for c in comps.values():
        tms = sorted((t for t in c["tm"] if t in w.joueurs), key=int)
        fs = sorted(c["fiches"])
        if not fs and not tms:
            continue
        cle = tms[0] if tms else "x:" + fs[0]
        for f in fs:
            cle_de[f] = cle
        for f in c["fm"]:
            fm_de[f] = cle
    # une même entrée de la recherche = un même joueur (fusions prouvées de recherche_joueurs)
    for e in {id(x): x for x in D["rj"].values()}.values():
        ids = [str(i) for i in [e.get("p"), e.get("i")] + list(e.get("ids") or []) if i]
        cles = sorted({cle_de[i] for i in ids if i in cle_de}, key=lambda k: (k.startswith("x:"), k))
        if len([k for k in cles if not k.startswith("x:")]) > 1:
            continue
        cle = cles[0] if cles else "x:" + ids[0]
        for i in ids:
            if cle_de.get(i, "x:").startswith("x:"):
                cle_de[i] = cle
    racine_tm = {f: k for f, k in cle_de.items() if not k.startswith("x:")}
    vers_tm = clubs_vers_tm(fiches, D, racine_tm, w)
    groupe = lambda f: vers_tm.get(f) or vers_tm.get(str((fiches.get(f) or {}).get("uefa_id") or "")) or f
    ligue_de = {groupe(f): doc["ligue"] for f, doc in fiches.items() if doc.get("ligue")}
    # niveau des clubs : nos résultats prolongent l'Elo quand les deux clubs y sont déjà
    vus: Dict[Tuple[int, str, str], Tuple[int, int, str]] = {}
    matchs_club: Dict[str, Dict[str, Tuple[str, str]]] = {}
    for f, doc in fiches.items():
        moi = groupe(f)
        mm = matchs_club.setdefault(f, {})
        for m in ((doc.get("saison") or {}).get("matchs") or []):
            if m.get("resultat") is None or m.get("pour") is None or m.get("contre") is None:
                continue
            j = vm.jour(m["date"])
            adv = groupe(str((m.get("adversaire") or {}).get("id") or ""))
            mm[str(m["match_id"])] = (moi, adv)
            if j <= w.fin_tm:
                continue
            k = (j, moi, adv) if m.get("domicile") else (j, adv, moi)
            vus[k] = (m["pour"], m["contre"], m.get("comp") or "") if m.get("domicile") else (m["contre"], m["pour"], m.get("comp") or "")
    # clubs qui jouent CETTE saison un championnat recensé depuis 2012 (d'après la fiche : un relégué n'y est plus) : leurs matchs prolongent le recensement
    dedans = {}
    for c, lg in ligue_de.items():
        code = transfermarkt_matchs.COMP_VERS_TM.get(lg)
        if code in CHAMPIONNATS_TM:
            dedans[c] = w.ligue[c] = code         # promus compris
    for (j, a, b), (x, y, _) in sorted(vus.items()):
        if a in dedans and b in dedans:
            w.elo.match(j, a, b, x, y)
    an = vm.saison(auj.toordinal())
    w.elite |= {(c, s) for c in dedans for s in (an, an + 1) if s > vm.saison(w.fin_tm)}
    # joueurs
    for f, doc in fiches.items():
        moi = groupe(f)
        for x in doc.get("effectif") or []:
            pid = str(x.get("id") or "")
            if not pid:
                continue
            cle = cle_de.setdefault(pid, "x:" + pid)
            g, nais = POSTES.get(x.get("poste") or ""), str(x.get("naissance") or "")
            q = w.joueurs.get(cle)
            if q is None:
                if not g or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", nais) or nais.endswith("-01-01"):
                    continue          # sans date de naissance fiable : pas de valeur
                q = w.joueurs[cle] = vm.Joueur(vm.jour(nais), "", g)
            o = out.setdefault(cle, {"ids": set(), "nom": x.get("nom") or "", "clubs": [], "mids": set(), "suivi": False})
            o["ids"].add(pid)
            if not x.get("parti"):
                o["clubs"].append((f.isdigit(), moi, f))
            for m in x.get("matchs") or []:
                j, mid = vm.jour(m["date"]), str(m.get("match_id"))
                if mid in o["mids"] or (j <= w.fin_tm and (moi, vm.saison(j)) in w.elite) or not m.get("minutes"):
                    continue
                o["mids"].add(mid)
                a, b = matchs_club[f].get(mid, (moi, ""))
                q.ap.append((j, moi, int(m["minutes"]), int(m.get("buts") or 0), int(m.get("passes") or 0),
                             w.elo.a(a, j) if (a, vm.saison(j)) in w.elite else None, w.elo.a(b, j) if b else None, {"ucl": 1.0, "uel": 0.5, "uecl": 0.3}.get(m.get("comp") or "", 0.0)))
    for pid, e in intl.items():
        cle = cle_de.get(str(pid))
        for a in [str(x.get("id") or "") for x in e.get("ids") or []]:
            cle = cle or cle_de.get(a)
        q = w.joueurs.get(cle or "")
        if q is None:
            continue
        o = out.setdefault(cle, {"ids": set(), "nom": e.get("nom") or "", "clubs": [], "mids": set(), "suivi": False})
        o["ids"] |= {str(pid)} | {str(x.get("id")) for x in e.get("ids") or [] if x.get("id")}
        sel = sorted(m["jour"] for m in e.get("matchs") or [] if m.get("jour") and m.get("equipe") and re.fullmatch(r"[A-Z]{3}", str(m["equipe"])))
        if sel and q.intl is None:
            q.intl = vm.jour(sel[0])
    for i, cle in cle_de.items():
        if cle in out:
            out[cle]["ids"].add(i)
    # transferts FotMob absents du recensement
    fm_club = {}
    for fiche, fid in _json(os.path.join(donnees, "championnats", "transferts", "index.json"), {}).get("fiches", {}).items():
        fm_club[str(fid)] = groupe(str(fiche))
    noms_tm: Dict[str, set] = defaultdict(set)
    for c, n in w.nom_club.items():
        noms_tm[transferts_flux._sans_accents(n).strip()].add(c)
    cote = lambda c: fm_club.get(str((c or {}).get("id") or "")) or "fm:" + str((c or {}).get("id") or (c or {}).get("nom") or "")
    n_fm = 0
    lim = (auj + timedelta(days=1)).isoformat()
    for m in D["fm_mouv"]:
        cle = fm_de.get(str((m.get("joueur") or {}).get("id") or "")) or cle_de.get("fm-" + str((m.get("joueur") or {}).get("id") or ""))
        if not cle or cle not in w.joueurs or m["date"] >= lim:
            continue
        j, de, vers = vm.jour(m["date"]), cote(m.get("de")), cote(m.get("vers"))
        l = w.bruts.setdefault(cle, [])
        typ = m.get("type") if m.get("type") in ("pret", "fin_pret") else ""
        mont = float(m["montant"]) if m.get("montant") and typ != "pret" else 0.0 if m.get("type") == "libre" else None
        proche = next((k for k, t in enumerate(l) if abs(t[0] - j) <= 45 and (t[2] == vers or t[1] == de)), None)
        if proche is not None:
            t = l[proche]
            l[proche] = (*t[:3], t[3] or mont, t[4] or typ)
        else:
            l.append((j, de, vers, mont, typ))
            n_fm += 1
    # club actuel de nos fiches absent des mouvements connus : arrivée au premier match joué avec lui, sans indemnité supposée
    n_arr = 0
    for cle, o in out.items():
        l, q = sorted(w.bruts.get(cle, []), key=lambda t: t[0]), w.joueurs[cle]
        actuels = {c for _, c, _ in o["clubs"]}
        if not l or not actuels or actuels & {l[-1][1], l[-1][2]}:
            continue
        js = sorted((a[0], a[1]) for a in q.ap if a[1] in actuels and a[0] > l[-1][0])
        if js:
            w.bruts[cle].append((js[0][0], l[-1][2], js[0][1], None, ""))
            n_arr += 1
    for f, c in vers_tm.items():                             # nom court de nos fiches plutôt que la raison sociale du recensement
        if fiches.get(f, {}).get("nom") and (c not in w.nom_fiche or not f.isdigit()):
            w.nom_fiche[c] = fiches[f]["nom"]
    drap: Dict[str, Counter] = defaultdict(Counter)          # citoyenneté d'un joueur non relié : celle que portent les joueurs reliés du même drapeau
    for doc in fiches.values():
        for x in doc.get("effectif") or []:
            c = cle_de.get(str(x.get("id")), "")
            if x.get("drapeau") and w.pays.get(c):
                drap[x["drapeau"]][w.pays[c]] += 1
    for doc in fiches.values():
        for x in doc.get("effectif") or []:
            q = w.joueurs.get(cle_de.get(str(x.get("id")), ""))
            if q is not None and q.pays is None and drap.get(x.get("drapeau") or ""):
                q.pays = w.force.get(drap[x["drapeau"]].most_common(1)[0][0])
    print(f"[VALEURS] {len(out)} joueurs dans nos fiches, {sum(1 for k in out if not k.startswith('x:'))} reliés au recensement ; {len(vers_tm)} clubs reliés ; {n_fm} mouvements FotMob ajoutés, {n_arr} arrivées déduites des matchs")
    return out


def couverture(w: Monde, club: str, a: int, b: int) -> float:
    """Part des jours [a, b[ pendant lesquels tous les matchs du club sont connus (saisons d'élite recensées). Les matchs d'autres divisions, connus depuis 2025
    seulement, ne comptent pas : l'apprentissage n'en a presque pas vu et lirait leurs minutes comme des minutes de première division."""
    vu = 0
    for s in range(vm.saison(a), vm.saison(b) + 1):
        if (club, s) in w.elite:
            vu += max(0, min(b, date(s + 1, 7, 1).toordinal()) - max(a, date(s, 7, 1).toordinal()))
    return vu / (b - a) if b > a else 0.0


def part_observee(w: Monde, pid: str, j: int, club: str) -> Optional[float]:
    """Part des 12 derniers mois pendant laquelle les matchs du joueur sont connus, club après club (prêts compris) ; None sous un tiers."""
    fin, vu = j, 0.0
    for t in reversed(w.bruts.get(pid, [])):
        if t[0] >= j:
            continue
        deb = max(t[0], j - vm.AN)
        vu += couverture(w, t[2], deb, fin) * (fin - deb)
        fin = deb
        if fin <= j - vm.AN:
            break
    else:
        premier = next((t[1] for t in w.bruts.get(pid, []) if t[0] < j), club)
        vu += couverture(w, premier, j - vm.AN, fin) * (fin - (j - vm.AN))
    p = vu / vm.AN
    return None if p < 0.34 else 1.0 if p > 0.97 else p


def decrire(w: Monde, pid: str, j: int, club: Optional[str] = None) -> Tuple[Dict[str, float], str]:
    club = club if club is not None else w.club(pid, j)
    return vm.variables(w.joueurs[pid], j, club, w.elo, w.fin, part_observee(w, pid, j, club)), club


def exemples(w: Monde, debut: str = DEBUT, mini: float = 1e4, libres: bool = False) -> List[Tuple[int, str, str, str, float, Dict[str, float], Optional[float]]]:
    """Transferts payants (hors prêts) décrits la veille : (jour, joueur, de, vers, indemnité, variables, années de contrat). `libres` : seulement les départs
    SANS indemnité (0 € publié, jamais un montant inconnu) d'un club à un autre."""
    d0, out = vm.jour(debut), []
    for pid, l in w.bruts.items():
        for t in l:
            if t[4] in ("pret", "fin_pret") or t[0] < d0 or t[3] is None or t[1] in SANS_CLUB or t[2] in SANS_CLUB:
                continue
            if (t[3] == 0) if libres else (t[3] >= mini):
                x, _ = decrire(w, pid, t[0], t[1])
                out.append((t[0], pid, t[1], t[2], t[3], x, w.contrat(pid, t[0], t[1])))
    out.sort(key=lambda r: (r[0], r[1]))
    return out


# ------------------------------------------------------------------------------
# Calcul
# ------------------------------------------------------------------------------
ACTIF = 430                       # jours : sans match ni club depuis plus longtemps, pas de valeur
FRAGILE = 0.45                    # milliers de minutes sur 12 mois sous lesquels l'estimation est annoncée fragile
COMPARABLES_ANS = 6
_W: Any = None                    # (monde, joueurs, modèle, exemples par poste) partagé avec les processus fils (fork)


def dates_serie(auj: int) -> List[int]:
    """1er de chaque mois sur 24 mois, 1er de chaque trimestre avant, puis le dernier lundi (la valeur ne bouge qu'une fois par semaine)."""
    d, out, lundi = date.fromordinal(auj), [], auj - date.fromordinal(auj).weekday()
    y, m = d.year, d.month
    while f"{y:04d}-{m:02d}-01" >= DEBUT:
        j = date(y, m, 1).toordinal()
        if j < lundi - 6 and (auj - j < MOIS_FINS * 30.5 or m in (1, 4, 7, 10)):
            out.append(j)
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1] + [lundi]


def arrondir(v: float) -> int:
    """Deux chiffres significatifs (trois au-delà de 10 M€) : une estimation n'est pas plus précise."""
    n = 10 ** max(int(math.log10(max(v, 1))) - (2 if v >= 1e7 else 1), 3)
    return max(int(round(v / n) * n), 10000)


def estimer(w: Monde, mod: vm.Modele, pid: str, j: int, club: Optional[str] = None) -> Tuple[float, List[float], Optional[float], float]:
    """(ln du prix, variables, années de contrat, effet du contrat) la veille du jour `j`, pour un transfert d'été."""
    x, club = decrire(w, pid, j, club)
    x["hiver"] = 0.0
    vec, ans = vm.vecteur(x), w.contrat(pid, j, club)
    p = mod.brut(vec)
    e = mod.effet_contrat(ans, x["age"], p)
    return p + e, vec, ans, e


def _debut(q: vm.Joueur) -> int:
    d = [t[0] for t in q.tr[:1]] + q.js[:1]
    return max(min(d) if d else 10 ** 9, q.nais + int(15.5 * 365.25))


def calculer_joueur(pid: str, o: Dict[str, Any], dates: List[int]) -> Optional[Dict[str, Any]]:
    w, _, mod, ex = _W
    q, auj = w.joueurs[pid], dates[-1]
    if not (o["clubs"] or (q.js and auj - q.js[-1] < ACTIF)) or (auj - q.nais) / 365.25 > 43:
        return None
    club = w.club(pid, auj)
    if not club and o["clubs"]:
        club = sorted(o["clubs"])[0][1]
    if not club or (club in SANS_CLUB and not o["clubs"]):
        return None
    deb = _debut(q)
    ds = [d for d in dates[:-1] if d > deb] + [auj]
    pts = [estimer(w, mod, pid, d, club if d == auj else None) for d in ds]
    vec, ans, eff = pts[-1][1:]
    v = dict(zip(vm.VARS, vec))
    connu = v["min12"] == v["min12"]
    if not q.tr and not (connu and q.cu[-1][0] >= 90):
        return None                  # aucun transfert ni 90 minutes dans un championnat recensé : l'âge et le club ne suffisent pas
    chocs = [t[0] for t in w.bruts.get(pid, []) if t[4] not in ("pret", "fin_pret")] + [c[0] for c in w.contrats.get(pid, []) if c[0]]
    lisse = vm.lisser(ds, [p[0] for p in pts], chocs)
    val, bas, haut = mod.euros(lisse[-1], v["age"])
    out: Dict[str, Any] = {"v": [arrondir(math.exp(mod.euros(p, (d - q.nais) / 365.25)[0])) // 1000 for d, p in zip(ds, lisse)], "b": arrondir(math.exp(bas)), "h": arrondir(math.exp(haut))}
    f = mod.facteurs(vec)
    if eff:
        f["contrat"] = eff
        out["ct"] = round(ans, 1)
    out["f"] = {k: round(x, 2) for k, x in sorted(f.items(), key=lambda t: -abs(t[1])) if abs(x) >= 0.05}
    if not connu or v["min12"] < FRAGILE:
        out["p"] = 1
    out["c"] = comparables(ex.get(q.g, []), pid, lisse[-1], v)
    return out


def _signature(p: float, v: Dict[str, float]) -> Tuple[float, ...]:
    z = lambda k, d: v[k] if v.get(k) == v.get(k) and v.get(k) is not None else d
    return (p, z("age", 25) / 2.5, z("min12", 1.5) / 1.5, z("achats", 0) / 1.5, z("elo", 0) / 1.2, z("achat", -3) / 1.5, (v["aile"] + 2 * v["lateral"] + 3 * v["def6"] + 4 * v["off10"]) if v else 0)


def comparables(ex: List[Tuple[Any, ...]], pid: str, p: float, v: Dict[str, float], n: int = 3) -> List[int]:
    """Transferts réels les plus proches (même poste ; prix, âge, temps de jeu, club vendeur, dernier achat) : indices dans `comparables.json`."""
    s = _signature(p, v)
    i, k = bisect.bisect_left(ex, (p - 0.45,)), bisect.bisect_right(ex, (p + 0.45,))
    if k - i < 25:
        i, k = max(0, min(i, len(ex) - 25)), max(k, min(len(ex), i + 25))
    ds = sorted((sum((a - b) ** 2 for a, b in zip(s[:6], e[1][:6])) + 0.3 * (s[6] != e[1][6]) + 0.02 * e[4], e[2]) for e in ex[i:k] if e[3] != pid)
    return [x[1] for x in ds[:n]]


def _lot(pids: List[str]) -> List[Tuple[str, Optional[Dict[str, Any]]]]:
    return [(p, calculer_joueur(p, _W[1][p], _DATES)) for p in pids]


_DATES: List[int] = []


def preparer_comparables(w: Monde, mod: vm.Modele, auj: int) -> Tuple[Dict[str, List[Tuple[Any, ...]]], List[List[Any]]]:
    par: Dict[str, List[Tuple[Any, ...]]] = defaultdict(list)
    table: List[List[Any]] = []
    d0 = _iso(auj - COMPARABLES_ANS * vm.AN)
    for j, pid, de, vers, m, x, ans in exemples(w, d0, 1e5):
        if j > auj or not w.noms.get(pid) or not w.nom_club.get(de) or not w.nom_club.get(vers):
            continue
        p = mod.brut(vm.vecteur(x))
        par[w.joueurs[pid].g].append((p + mod.effet_contrat(ans, x["age"], p), _signature(p, {**{k: 0.0 for k in vm.VARS}, **x}), len(table), pid, (auj - j) / vm.AN))
        table.append([w.noms[pid], int(x["age"]), _iso(j), w.nom_fiche.get(de) or w.nom_club[de], w.nom_fiche.get(vers) or w.nom_club[vers], int(m)])
    for l in par.values():
        l.sort(key=lambda e: e[0])
    return par, table


def executer(donnees: str, coupes: Optional[str] = None, cache: Optional[str] = None, auj: Optional[date] = None, forcer: bool = False, sortie: Optional[str] = None,
             lire: Optional[Callable[[str], Iterable[Dict[str, str]]]] = None, minimum: int = 1000) -> bool:
    """Calcule et écrit toutes les valeurs ; une fois par semaine (dernier lundi), ou quand le modèle change. Vrai si les fichiers ont été réécrits."""
    global _W, _DATES
    auj = auj or datetime.now(timezone.utc).date()
    dossier = os.path.join(sortie or donnees, DOSSIER)
    doc = _json(MODELE, None)
    if not doc:
        raise RuntimeError("valeur_modele.json absent")
    dates = dates_serie(auj.toordinal())
    marque = {"regle": REGLE, "modele": f"{doc['appris_le']}-{zlib.crc32(json.dumps(doc, sort_keys=True).encode()):08x}", "jour": _iso(dates[-1])}
    ancien = _json(os.path.join(dossier, "etat.json"), {})
    if not forcer and all(ancien.get(k) == v for k, v in marque.items()):
        print(f"[VALEURS] déjà à jour (semaine du {marque['jour']})")
        return False
    mod = vm.Modele(doc)
    w = Monde()
    w.charger(lire or lecteur(cache))
    nos = ajouter_projet(w, donnees, coupes, auj)
    w.finir()
    ex, table = preparer_comparables(w, mod, dates[-1])
    _W, _DATES = (w, nos, mod, ex), dates
    cles = sorted(nos)
    lots = [cles[i::64] for i in range(64)]
    parts: List[Dict[str, Any]] = [{} for _ in range(PARTS)]
    part = lambda i: zlib.crc32(i.encode()) % PARTS
    n = fragiles = 0
    utiles: Dict[int, int] = {}
    with ProcessPoolExecutor(os.cpu_count() or 2, mp_context=multiprocessing.get_context("fork")) as pool:
        for res in pool.map(_lot, lots):
            for cle, r in res:
                if not r:
                    continue
                r["c"] = [utiles.setdefault(i, len(utiles)) for i in r["c"]]
                ids = sorted(nos[cle]["ids"], key=lambda i: (not i.startswith("espn-"), not i.isdigit(), i))
                parts[part(ids[0])][ids[0]] = r
                for i in ids[1:] + ([] if cle.startswith("x:") else ["tm-" + cle]):
                    parts[part(i)][i] = ids[0]
                n += 1
                fragiles += r.get("p", 0)
    avant = ancien.get("joueurs") or 0
    if n < minimum or n < 0.7 * avant:
        raise RuntimeError(f"{n} valeurs seulement ({avant} auparavant) : fichiers précédents conservés")
    os.makedirs(dossier, exist_ok=True)

    def ecrire(nom: str, contenu: Any) -> None:
        with open(os.path.join(dossier, nom), "w", encoding="utf-8") as f:
            json.dump(contenu, f, ensure_ascii=False, separators=(",", ":"), sort_keys=isinstance(contenu, dict))
    for i, p in enumerate(parts):
        ecrire(f"{i}.json", p)
    ecrire("comparables.json", [table[i] for i in utiles])
    ecrire("etat.json", {**marque, "joueurs": n, "fragiles": fragiles, "maj": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "exemples": doc["exemples"],
                         "controle": doc["controle"]["segments"]["tous"], "parts": PARTS, "dates": [_iso(d) for d in dates]})
    _W = None
    print(f"[VALEURS] {n} joueurs évalués ({fragiles} estimations fragiles), semaine du {marque['jour']}")
    return True


class Valeurs:
    """Lecture des valeurs publiées par les autres modules (flux des transferts, effectifs, compositions)."""

    def __init__(self, donnees: str) -> None:
        self.dossier = os.path.join(donnees, DOSSIER)
        self.etat = _json(os.path.join(self.dossier, "etat.json"), {})
        self.j: Dict[str, Any] = {}
        for i in range(PARTS) if self.etat else ():
            self.j.update(_json(os.path.join(self.dossier, f"{i}.json"), {}))

    def __bool__(self) -> bool:
        return bool(self.j)

    def fiche(self, *ids: Any) -> Optional[Dict[str, Any]]:
        for i in ids:
            r = self.j.get(str(i))
            r = self.j.get(r) if isinstance(r, str) else r
            if r:
                return r
        return None

    def serie(self, *ids: Any) -> List[List[Any]]:
        v = (self.fiche(*ids) or {}).get("v") or []
        return [[d, x * 1000] for d, x in zip(self.etat["dates"][-len(v):], v)] if v else []

    def a(self, jour_iso: str, *ids: Any) -> Optional[int]:
        """Valeur au dernier point connu avant ce jour (compris) ; None si la série commence plus tard ou s'arrête plus de 6 mois avant."""
        s = self.serie(*ids)
        k = bisect.bisect_right([x[0] for x in s], jour_iso)
        return s[k - 1][1] if k and vm.jour(jour_iso) - vm.jour(s[k - 1][0]) <= 185 else None


def _test() -> int:
    """Sans réseau : petit monde fabriqué (données d'essai, pas de vrais joueurs) et modèle réel du dépôt."""
    import tempfile

    def ok(c: Any, m: str) -> None:
        if not c:
            raise AssertionError(m)
    # lissage : un pic isolé est amorti, une marche à un transfert est conservée
    js = [735000 + 30 * i for i in range(12)]
    pic = vm.lisser(js, [10.0] * 6 + [11.0] + [10.0] * 5, [])
    ok(max(pic) < 10.5, "pic isolé non amorti")
    marche = vm.lisser(js, [10.0] * 6 + [11.0] * 6, [js[6] - 3])
    ok(marche[5] < 10.05 and marche[6] > 10.95, "marche de transfert effacée")
    ok(vm.interpoler([1, 2], [3, 5], 1.5) == 4 and vm.interpoler([1, 2], [3, 5], 4) == 7, "interpolation")
    # modèle du dépôt : facteurs additifs, sens des variables, contrat
    mod = vm.Modele(_json(MODELE, None))
    base = {"age": 23.0, "groupe": 3.0, "temps": 6.9, "lateral": 0.0, "aile": 1.0, "def6": 0.0, "off10": 0.0, "hiver": 0.0, "achats": 6.0, "ventes": 6.0, "achats_l": 5.0, "ventes_l": 5.0,
            "prix_v": 1.0, "prix_a": 1.0, "ligue_connue": 1.0, "elo": 1.0, "min12": 2.0, "min34": 1.5, "min6": 1.2, "carriere": 1.5, "europe": 0.3, "niv12": 1.0, "niv34": 0.9, "buts": 0.5, "passes": 0.3,
            "intl": 0.0, "achat": 1.0, "achat_max": 1.0, "achat_age": 1.0, "anciennete": 1.0, "achats_max": 6.0, "prix_max": 1.0, "selections": 2.0, "pays": 4.0}
    p = mod.brut(vm.vecteur(base))
    ok(math.isfinite(mod.temps_max) and all(mod.brut(vm.vecteur({**base, "temps": t})) == mod.brut(vm.vecteur({**base, "temps": mod.temps_max})) for t in (mod.temps_max + 0.05, mod.temps_max + 1)),
       "après le dernier mercato appris, la tendance du marché ne bouge plus")
    ok(abs(sum(mod.facteurs(vm.vecteur(base)).values()) + mod.moyen - p) < 0.02, "les facteurs ne redonnent pas le prix")
    for k, v in (("min12", 3.5), ("elo", 2.5), ("buts", 3.0), ("intl", 4.0)):
        ok(mod.brut(vm.vecteur({**base, k: v})) >= p, f"{k} : plus doit valoir au moins autant")
    ok(mod.brut(vm.vecteur({**base, "age": 34.0})) < p - 0.5, "un joueur de 34 ans vaut moins qu'à 23 ans")
    ok(mod.effet_contrat(0.5, 23, p) < 0 < mod.effet_contrat(5, 23, p) and mod.effet_contrat(None, 23, p) == 0, "effet du contrat")
    v, b, h = mod.euros(p, 23)
    ok(b < v < h, "fourchette")
    ok(0 < mod.payant(12, 25) < 0.35 < 0.8 < mod.payant(17, 25) <= 1 and mod.payant(14, 34) < mod.payant(14, 24), "part de départs payants")
    # prêt, club propriétaire, aucune information future
    d = vm.jour
    tr = _mode_pret([(d("2024-07-01"), "A", "B", 5e6, ""), (d("2025-01-10"), "B", "C", None, ""), (d("2025-06-30"), "C", "B", None, "")])
    ok([t[4] for t in tr] == ["", "pret", "fin_pret"], str(tr))
    noms = [f"c{i}" for i in range(8)]
    jeu: Dict[str, List[Dict[str, str]]] = {t: [] for t in TABLES + ("salimt", "selections")}
    jeu["clubs"] = [{"club_id": str(i), "name": n, "domestic_competition_id": "FR1"} for i, n in enumerate(noms, 1)]
    g = 0
    for s in range(3):
        for t in range(56):
            jj = _iso(d("2023-08-01") + 365 * s + 5 * t)
            for k in range(4):
                g += 1
                a_, b_ = 1 + (k + t) % 8, 1 + (k + t + 4) % 8
                jeu["games"].append({"game_id": str(g), "date": jj, "home_club_id": str(a_), "away_club_id": str(b_), "home_club_goals": "2" if a_ < b_ else "0", "away_club_goals": "1", "competition_type": "domestic_league"})
                for c in (a_, b_):
                    for z in range(2):
                        jeu["appearances"].append({"player_id": str(100 * c + z), "game_id": str(g), "player_club_id": str(c), "date": jj, "minutes_played": "90", "goals": str(z), "assists": "0", "competition_id": "FR1"})
    for c in range(1, 9):
        for z in range(2):
            jeu["players"].append({"player_id": str(100 * c + z), "name": f"Joueur {c}{z}", "sub_position": "Centre-Forward" if z else "Centre-Back", "position": "Attack", "date_of_birth": f"{2000 + z}-03-0{c}",
                                   "current_club_id": str(c), "country_of_citizenship": "France", "contract_expiration_date": "2028-06-30", "current_national_team_id": ""})
            jeu["transfers"].append({"player_id": str(100 * c + z), "transfer_date": "2023-07-01", "from_club_id": str(1 + c % 8), "to_club_id": str(c), "transfer_fee": "4000000", "market_value_in_eur": "999999999"})
    fin_jeu = jeu["games"][-1]["date"]
    w = Monde()
    w.charger(lambda t: iter(jeu[t]))
    w.bruts["100"].append((d("2025-08-10"), "1", "9", None, "pret"))
    w.finir()
    ok(w.club("100", d("2025-09-01")) == "1" and w.club("100", d("2023-06-01")) == "", "club propriétaire pendant un prêt")
    avant, _ = decrire(w, "101", d("2024-06-01"))
    q = w.joueurs["101"]
    q.ap = [a for a in q.ap if a[0] < d("2024-06-01")]
    q.tr = [t for t in q.tr if t[0] < d("2024-06-01")]
    q.finir()
    ok(decrire(w, "101", d("2024-06-01"))[0] == avant, "une information postérieure change la description")
    # passage complet
    with tempfile.TemporaryDirectory() as tmp:
        cl = os.path.join(tmp, "championnats", "clubs")
        os.makedirs(cl)
        for c in range(1, 9):
            with open(os.path.join(cl, f"espn-{c}.json"), "w", encoding="utf-8") as f:
                json.dump({"nom": noms[c - 1], "effectif": [{"id": f"espn-{100 * c + z}", "nom": f"Joueur {c}{z}", "naissance": f"{2000 + z}-03-0{c}", "poste": "FORWARD" if z else "DEFENDER"} for z in range(2)]
                           + [{"id": f"espn-9{c}", "nom": "Sans naissance", "poste": "DEFENDER"}, {"id": f"espn-8{c}", "nom": "Ni match ni transfert", "naissance": "2001-05-05", "poste": "DEFENDER"}]}, f)
        tm = os.path.join(tmp, "championnats", "transfermarkt")
        os.makedirs(os.path.join(tm, "joueurs"))
        with open(os.path.join(tm, "liens.json"), "w", encoding="utf-8") as f:
            json.dump({"j": {f"espn-{100 * c + z}": str(100 * c + z) for c in range(1, 9) for z in range(2)}, "q": {}}, f)
        with open(os.path.join(tm, "joueurs", "00.json"), "w", encoding="utf-8") as f:
            json.dump({str(100 * c + z): {"nom": "x", "transferts": []} for c in range(1, 9) for z in range(2)}, f)
        auj = date.fromisoformat(fin_jeu) + timedelta(days=3)
        kw: Dict[str, Any] = {"coupes": tmp, "auj": auj, "lire": lambda t: iter(jeu[t]), "minimum": 1}
        ok(executer(tmp, **kw), "aucun fichier écrit")
        ok(not executer(tmp, **kw), "recalcul inutile dans la même semaine")
        V = Valeurs(tmp)
        r = V.fiche("espn-101")
        ok(r and r["b"] <= r["v"][-1] * 1000 <= r["h"] and len(r["v"]) > 10, f"valeur de espn-101 : {r}")
        ok(V.fiche("tm-101") is r, "alias du recensement")
        ok(V.serie("espn-101")[-1][0] == V.etat["jour"] and V.a("2010-01-01", "espn-101") is None, "dates de la série")
        ok(V.fiche("espn-91") is None and V.fiche("espn-81") is None, "sans naissance, ou sans match ni transfert : aucune valeur")
        cmp_ = _json(os.path.join(tmp, DOSSIER, "comparables.json"), [])
        ok(all(cmp_[i][0] != "Joueur 11" for i in r["c"]) and cmp_ and cmp_[0][5] == 4000000, "comparables")
    with open(__file__, encoding="utf-8") as f, open(vm.__file__, encoding="utf-8") as g_:
        ok(("market_value" + "_in_eur\"]") not in f.read() + g_.read(), "une valeur marchande est lue")
    print("[OK] valeur_joueurs : tests passés")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--donnees")
    ap.add_argument("--coupes", default=ICI)
    ap.add_argument("--cache")
    ap.add_argument("--jour")
    ap.add_argument("--sortie")
    ap.add_argument("--forcer", action="store_true")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        return _test()
    if not a.donnees:
        ap.error("--donnees obligatoire")
    executer(a.donnees, a.coupes, a.cache, date.fromisoformat(a.jour) if a.jour else None, a.forcer, a.sortie)
    return 0


if __name__ == "__main__":
    sys.exit(main())
