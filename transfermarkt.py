#!/usr/bin/env python3
"""
Transfermarkt : valeur marchande, transferts et statistiques des saisons passées des joueurs (décision du propriétaire du 12/12/2026).

Accord de Transfermarkt obtenu par le propriétaire le 12/12/2026 pour exploiter ses données au moyen de deux outils :
- `dcaribou/transfermarkt-scraper` : son projet frère `transfermarkt-datasets` PUBLIE les données collectées (licence CC0) en fichiers
  CSV compressés (`pub-e682421888d945d684bcae8890b0ec20.r2.dev/data/<table>.csv.gz`) : c'est la source utilisée ici. Jeu de données ARRÊTÉ :
  la collecte de l'auteur s'est interrompue mi-juillet 2026 (valeurs jusqu'au 12/06/2026, matchs jusqu'au 28/06/2026, aucun transfert
  de l'été 2026) ; il est relu quand son fichier change (`Last-Modified`).
- `2scraper/transfermarkt-scraper` : NON utilisé : il résout les CAPTCHA (2Captcha), imite l'empreinte d'un navigateur et fait tourner
  des proxys, c'est-à-dire un contournement anti-robot, exclu même avec un accord (règle du projet).
Le site lui-même n'est pas lu : il est derrière un pare-feu AWS (CAPTCHA, HTTP 405, mesuré le 12/12/2026 dès la 3e page avec un
User-Agent honnête) et `/ceapi` (valeurs, transferts) est interdit par son robots.txt. Une collecte à jour suppose que Transfermarkt
laisse passer le robot « coupes-europe » ou fournisse un export.

Rapprochement d'un joueur de nos fiches (effectifs des championnats, `championnats/clubs/*.json`) avec un joueur Transfermarkt :
1. identifiant Transfermarkt P2446 de son élément Wikidata (`wd.qid`), refusé si la date de naissance le contredit ;
2. sinon : MÊME date de naissance + nom concordant (`encyclo_joueurs.nom_concorde`), UN SEUL candidat.
Jamais de rapprochement par le nom seul.

Ce que les tables ne disent pas : un prêt n'est pas distingué d'un transfert libre (indemnité 0 dans les deux cas) : la page écrit
« libre ou prêt » et ne déduit rien ; indemnité vide = non communiquée. Aucun palmarès dans le jeu de données.

Sortie (dépôt de données) : `transfermarkt/liens.json` {source, version, maj, q: {QID: id TM}, j: {id de fiche: id TM}, preuves},
`transfermarkt/joueurs/<NN>.json` (NN = id TM mod 64) {id TM: {nom, url, valeurs: [[date, eur]], transferts: [[date, saison, de, vers,
indemnite|null, valeur|null]], saisons: [[saison, comp, club, matchs, minutes, buts, passes, jaunes, rouges]]}}, `transfermarkt/etat.json`.
"""
import argparse
import csv
import gzip
import io
import json
import os
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

BASE = "https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/data/"
UA = "coupes-europe/1.0 (accord Transfermarkt ; https://github.com/Camelbaggy/coupes-europe)"
SOURCE = "Transfermarkt (jeu de données transfermarkt-datasets, CC0)"
DOSSIER = os.path.join("championnats", "transfermarkt")   # publié avec championnats/ (publier.sh de donnees-football)
PARTS = 64
REGLE = 1
LOT_SPARQL = 200
RELIRE_LIENS_H = 20

# Compétitions : noms français des principales ; sinon nom du jeu de données en casse de titre (« liga-portugal » -> « Liga Portugal »)
COMPS_FR = {"FR1": "Ligue 1", "FR2": "Ligue 2", "GB1": "Premier League", "ES1": "Liga", "IT1": "Serie A", "L1": "Bundesliga",
            "PO1": "Liga Portugal", "NL1": "Eredivisie", "BE1": "Jupiler Pro League", "TR1": "Süper Lig", "GR1": "Super League (Grèce)",
            "A1": "Bundesliga (Autriche)", "NO1": "Eliteserien", "SC1": "Premiership (Écosse)", "CL": "Ligue des champions",
            "CLQ": "Ligue des champions (qualifications)", "EL": "Ligue Europa", "ELQ": "Ligue Europa (qualifications)",
            "UCOL": "Ligue Conférence", "ECLQ": "Ligue Conférence (qualifications)", "USC": "Supercoupe de l'UEFA",
            "FRCH": "Trophée des champions", "FAC": "FA Cup", "CDR": "Coupe du Roi", "CIT": "Coupe d'Italie", "DFB": "Coupe d'Allemagne",
            "SUC": "Supercoupe d'Espagne", "SCI": "Supercoupe d'Italie", "DFL": "Supercoupe d'Allemagne", "GBCS": "Community Shield",
            "NLP": "Coupe des Pays-Bas", "POSU": "Supercoupe du Portugal", "FIWC": "Coupe du monde", "EURO": "Euro",
            "COPA": "Copa América", "AFCN": "Coupe d'Afrique des nations", "AFAC": "Coupe d'Asie"}


# ------------------------------------------------------------------------------
# Lecture du jeu de données
# ------------------------------------------------------------------------------
def _ouvrir(url: str, tete: bool = False, essais: int = 3) -> Tuple[Optional[bytes], Dict[str, str]]:
    for k in range(essais):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA}, method="HEAD" if tete else "GET")
            with urllib.request.urlopen(req, timeout=180) as r:
                return (b"" if tete else r.read()), {k2.lower(): v for k2, v in r.headers.items()}
        except Exception as e:
            print(f"[WARN] Transfermarkt : {url} : {e}")
            time.sleep(3 * (k + 1))
    return None, {}


def version_distante() -> Optional[str]:
    """Version du jeu de données = `Last-Modified` de players.csv.gz (toutes les tables sont publiées ensemble)."""
    b, h = _ouvrir(BASE + "players.csv.gz", tete=True)
    return h.get("last-modified") if b is not None else None


def table(nom: str, lire: Optional[Callable[[str], Optional[bytes]]] = None) -> Optional[Iterable[Dict[str, str]]]:
    brut = lire(nom) if lire else _ouvrir(BASE + nom + ".csv.gz")[0]
    if brut is None:
        return None
    return csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(brut)), encoding="utf-8"))


# ------------------------------------------------------------------------------
# Règles pures
# ------------------------------------------------------------------------------
def _num(v: str) -> Optional[float]:
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def _entier(v: Any) -> Optional[int]:
    x = _num(v) if isinstance(v, str) else v
    return int(round(x)) if x is not None else None


def saison_de(jour: str) -> str:
    """« 2025-08-17 » -> « 2025-26 » (saison juillet -> juin)."""
    a, m = int(jour[:4]), int(jour[5:7])
    d = a if m >= 7 else a - 1
    return f"{d}-{(d + 1) % 100:02d}"


def nom_comp(cid: str, slug: str) -> str:
    return COMPS_FR.get(cid) or " ".join(w.capitalize() for w in (slug or cid).split("-"))


def relier(nos: List[Dict[str, Any]], tm_joueurs: Dict[str, Dict[str, str]], p2446: Dict[str, str],
           nom_concorde: Callable[[str, str], bool]) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, int]]:
    """(par QID, par id de fiche, compteurs). `nos` = [{id, nom, naissance, qid}] ; `tm_joueurs` = {id TM: ligne de players.csv}."""
    par_date: Dict[str, List[str]] = defaultdict(list)
    for tid, p in tm_joueurs.items():
        d = (p.get("date_of_birth") or "")[:10]
        if d:
            par_date[d].append(tid)
    q, j, n = {}, {}, {"wikidata": 0, "naissance_nom": 0, "contredit": 0, "ambigu": 0, "absent": 0}
    for x in nos:
        nais = (x.get("naissance") or "")[:10]
        tid = p2446.get(x.get("qid") or "")
        if tid and tid in tm_joueurs:
            dtm = (tm_joueurs[tid].get("date_of_birth") or "")[:10]
            if nais and dtm and dtm != nais:
                n["contredit"] += 1
                tid = None
            else:
                q[x["qid"]] = tid
                n["wikidata"] += 1
                continue
        if not nais:
            n["absent"] += 1
            continue
        cand = [t for t in par_date.get(nais, []) if nom_concorde(x.get("nom") or "", tm_joueurs[t].get("name") or "")]
        if len(cand) == 1:
            j[x["id"]] = cand[0]
            n["naissance_nom"] += 1
        else:
            n["ambigu" if cand else "absent"] += 1
    return q, j, n


def construire_donnees(ids: set, valuations, transfers, appearances, clubs_noms: Dict[str, str], comps: Dict[str, str],
                       tm_joueurs: Dict[str, Dict[str, str]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {t: {"nom": tm_joueurs[t].get("name") or "", "url": tm_joueurs[t].get("url") or "",
                                          "valeurs": [], "transferts": [], "saisons": []} for t in ids if t in tm_joueurs}
    for v in valuations:
        o = out.get(v["player_id"])
        e = _entier(v.get("market_value_in_eur"))
        if o is not None and e is not None and v.get("date"):
            o["valeurs"].append([v["date"][:10], e])
    for t in transfers:
        o = out.get(t["player_id"])
        if o is None or not t.get("transfer_date"):
            continue
        # indemnité : nombre (0 = libre OU prêt, la source ne les distingue pas) ; vide = non communiquée (null)
        o["transferts"].append([t["transfer_date"][:10], t.get("transfer_season") or "", t.get("from_club_name") or "",
                                t.get("to_club_name") or "", _entier(t.get("transfer_fee")), _entier(t.get("market_value_in_eur"))])
    agg: Dict[Tuple[str, str, str, str], List[int]] = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for a in appearances:
        if a["player_id"] not in out or not a.get("date"):
            continue
        k = (a["player_id"], saison_de(a["date"]), a.get("competition_id") or "", a.get("player_club_id") or "")
        s = agg[k]
        s[0] += 1
        for i, c in enumerate(("minutes_played", "goals", "assists", "yellow_cards", "red_cards"), 1):
            s[i] += _entier(a.get(c)) or 0
    for (pid, sa, cid, club), s in agg.items():
        out[pid]["saisons"].append([sa, nom_comp(cid, comps.get(cid, "")), clubs_noms.get(club, ""), *s])
    for o in out.values():
        o["valeurs"].sort()
        o["transferts"].sort()
        o["saisons"].sort(key=lambda r: (r[0], r[1]), reverse=True)
    return out


# ------------------------------------------------------------------------------
# Mise à jour du dépôt de données
# ------------------------------------------------------------------------------
def _lire_json(chemin: str) -> Dict[str, Any]:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _ecrire(chemin: str, obj: Any) -> bool:
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    t = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    try:
        with open(chemin, encoding="utf-8") as f:
            if f.read() == t:
                return False
    except FileNotFoundError:
        pass
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(t)
    return True


def nos_joueurs(donnees: str) -> List[Dict[str, Any]]:
    d = os.path.join(donnees, "championnats", "clubs")
    vus: Dict[str, Dict[str, Any]] = {}
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not f.endswith(".json") or f in ("index.json", "correspondances.json") or not f.startswith("espn-"):
            continue
        for e in (_lire_json(os.path.join(d, f)).get("effectif") or []):
            if e.get("id") and e["id"] not in vus:
                vus[e["id"]] = {"id": e["id"], "nom": e.get("nom") or "", "naissance": e.get("naissance") or "",
                                "qid": ((e.get("wd") or {}).get("qid") or "")}
    return list(vus.values())


def p2446_wikidata(qids: List[str], cache: Dict[str, Any], maintenant: datetime, sparql) -> Dict[str, str]:
    """{QID: id Transfermarkt} (P2446 UNIQUE) ; cache 30 jours par QID (`null` = aucun ou plusieurs)."""
    jour = maintenant.date().isoformat()
    def perime(q: str) -> bool:
        c = cache.get(q)
        if not c or not c.get("lu"):
            return True
        return (maintenant.date() - datetime.fromisoformat(c["lu"]).date()).days > 30
    a_lire = [q for q in qids if q and perime(q)]
    for i in range(0, len(a_lire), LOT_SPARQL):
        lot = a_lire[i:i + LOT_SPARQL]
        r = sparql("SELECT ?j ?tm WHERE { VALUES ?j { " + " ".join(f"wd:{q}" for q in lot) + " } ?j wdt:P2446 ?tm . }")
        if r is None:
            print("[WARN] Transfermarkt : SPARQL illisible, reste au passage suivant")
            break
        vals: Dict[str, set] = defaultdict(set)
        for b in r:
            vals[b["j"]["value"].rsplit("/", 1)[-1]].add(b["tm"]["value"])
        for q in lot:
            v = vals.get(q, set())
            cache[q] = {"tm": next(iter(v)) if len(v) == 1 else None, "lu": jour}
        time.sleep(1.0)
    return {q: c["tm"] for q, c in cache.items() if c.get("tm")}


def mettre_a_jour(donnees: str, maintenant: Optional[datetime] = None, forcer: bool = False, sparql=None,
                  lire: Optional[Callable[[str], Optional[bytes]]] = None, version: Optional[str] = None) -> Dict[str, Any]:
    """Liens joueurs -> Transfermarkt et fichiers de données. Jamais bloquant pour l'appelant (il attrape les exceptions)."""
    maintenant = maintenant or datetime.now(timezone.utc)
    base = os.path.join(donnees, DOSSIER)
    etat = _lire_json(os.path.join(base, "etat.json"))
    version = version or (lire and "essai") or version_distante()
    if not version:
        print("[WARN] Transfermarkt : jeu de données injoignable, rien ne change")
        return {"ecrit": False}
    if not forcer and etat.get("version") == version and etat.get("liens_le") and \
            (maintenant - datetime.fromisoformat(etat["liens_le"].replace("Z", "+00:00"))).total_seconds() < RELIRE_LIENS_H * 3600:
        return {"ecrit": False, "saute": True}
    if sparql is None:
        import encyclo_joueurs
        sparql = encyclo_joueurs.sparql
    from encyclo_joueurs import nom_concorde
    nos = nos_joueurs(donnees)
    tp = table("players", lire)
    if tp is None:
        return {"ecrit": False}
    tm_joueurs = {p["player_id"]: p for p in tp}
    cache = _lire_json(os.path.join(base, "cache_wikidata.json"))
    p2446 = p2446_wikidata(sorted({x["qid"] for x in nos if x["qid"]}), cache, maintenant, sparql)
    _ecrire(os.path.join(base, "cache_wikidata.json"), cache)
    q, j, n = relier(nos, tm_joueurs, p2446, nom_concorde)
    ids = set(q.values()) | set(j.values())
    print(f"[TM] {len(nos)} joueurs : {n['wikidata']} par Wikidata, {n['naissance_nom']} par naissance + nom, {n['ambigu']} ambigus, "
          f"{n['contredit']} contredits par la naissance, {n['absent']} sans correspondant")
    deja = set(etat.get("ids") or [])
    horo = maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")
    ecrit = _ecrire(os.path.join(base, "liens.json"), {"source": SOURCE, "version": version, "regle": REGLE, "q": dict(sorted(q.items())),
                                                       "j": dict(sorted(j.items()))})
    if forcer or etat.get("version") != version or not ids <= deja:
        comps = {c["competition_id"]: c.get("name") or "" for c in (table("competitions", lire) or [])}
        clubs_noms = {c["club_id"]: c.get("name") or "" for c in (table("clubs", lire) or [])}
        tv, tt, ta = table("player_valuations", lire), table("transfers", lire), table("appearances", lire)
        if tv is None or tt is None or ta is None:
            print("[WARN] Transfermarkt : une table est illisible, données précédentes gardées")
            return {"ecrit": ecrit}
        donnees_tm = construire_donnees(ids, tv, tt, ta, clubs_noms, comps, tm_joueurs)
        parts: Dict[int, Dict[str, Any]] = defaultdict(dict)
        for t, o in donnees_tm.items():
            parts[int(t) % PARTS][t] = o
        for k in range(PARTS):
            ecrit |= _ecrire(os.path.join(base, "joueurs", f"{k:02d}.json"), dict(sorted(parts.get(k, {}).items())))
        deja = ids
    _ecrire(os.path.join(base, "etat.json"), {"version": version, "liens_le": horo, "ids": sorted(deja, key=int),
                                              "joueurs": len(nos), "relies": len(ids), "detail": n})
    return {"ecrit": ecrit, "relies": len(ids), **n}


def _test() -> None:
    from encyclo_joueurs import nom_concorde
    tm = {"342229": {"player_id": "342229", "name": "Kylian Mbappé", "date_of_birth": "1998-12-20 00:00:00", "url": "u"},
          "1": {"player_id": "1", "name": "Jean Dupont", "date_of_birth": "1990-01-01 00:00:00"},
          "2": {"player_id": "2", "name": "Jean Dupont", "date_of_birth": "1990-01-01 00:00:00"},
          "3": {"player_id": "3", "name": "Paul Martin", "date_of_birth": "1995-05-05 00:00:00"}}
    nos = [{"id": "espn-1", "nom": "Kylian Mbappé", "naissance": "1998-12-20", "qid": "Q1"},
           {"id": "espn-2", "nom": "Jean Dupont", "naissance": "1990-01-01", "qid": ""},          # deux candidats : rien
           {"id": "espn-3", "nom": "Paul Martin", "naissance": "1995-05-05", "qid": ""},          # naissance + nom
           {"id": "espn-4", "nom": "Paul Martin", "naissance": "1995-05-06", "qid": "Q4"},        # P2446 contredit par la naissance
           {"id": "espn-5", "nom": "Pierre Durand", "naissance": "1995-05-05", "qid": ""}]        # même jour, autre nom : rien
    q, j, n = relier(nos, tm, {"Q1": "342229", "Q4": "3"}, nom_concorde)
    assert q == {"Q1": "342229"} and j == {"espn-3": "3"} and n["ambigu"] == 1 and n["contredit"] == 1, (q, j, n)
    assert saison_de("2025-08-17") == "2025-26" and saison_de("2026-05-30") == "2025-26" and nom_comp("XX9", "liga-portugal-2") == "Liga Portugal 2"
    d = construire_donnees({"342229"},
                           [{"player_id": "342229", "date": "2018-06-01", "market_value_in_eur": "120000000"},
                            {"player_id": "342229", "date": "2015-12-02", "market_value_in_eur": "50000"}],
                           [{"player_id": "342229", "transfer_date": "2024-07-01", "transfer_season": "24/25", "from_club_name": "PSG",
                             "to_club_name": "Real Madrid", "transfer_fee": "0.000", "market_value_in_eur": "180000000.000"},
                            {"player_id": "342229", "transfer_date": "2016-01-01", "transfer_season": "15/16", "from_club_name": "Monaco U19",
                             "to_club_name": "Monaco", "transfer_fee": "", "market_value_in_eur": ""}],
                           [{"player_id": "342229", "date": "2025-08-19", "competition_id": "ES1", "player_club_id": "418", "minutes_played": "90",
                             "goals": "1", "assists": "0", "yellow_cards": "0", "red_cards": "0"},
                            {"player_id": "342229", "date": "2025-08-24", "competition_id": "ES1", "player_club_id": "418", "minutes_played": "80",
                             "goals": "2", "assists": "1", "yellow_cards": "1", "red_cards": "0"}],
                           {"418": "Real Madrid"}, {"ES1": "laliga"}, tm)["342229"]
    assert d["valeurs"] == [["2015-12-02", 50000], ["2018-06-01", 120000000]]
    assert d["transferts"][0] == ["2016-01-01", "15/16", "Monaco U19", "Monaco", None, None] and d["transferts"][1][4] == 0
    assert d["saisons"] == [["2025-26", "Liga", "Real Madrid", 2, 170, 3, 1, 1, 0]]
    print("[OK] transfermarkt : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Transfermarkt (jeu de données CC0) : liens et données des joueurs")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--donnees", help="dossier du dépôt de données")
    ap.add_argument("--forcer", action="store_true")
    a = ap.parse_args()
    if a.test or not a.donnees:
        _test()
    else:
        print(mettre_a_jour(a.donnees, forcer=a.forcer))
