#!/usr/bin/env python3
"""Classements mondiaux de la page Équipes (onglet « Classements »).

- Classement mondial FIFA des sélections masculines : API FIFA (accord du 26/11/2026), `api.fifa.com/api/v3/fifarankings/`
  (`rankingschedules/all` -> dernière publication APPROUVÉE, puis `rankings/rankingsbyschedule`). L'ancienne route
  `api.fifa.com/api/v3/rankings` est figée (publication de juillet 2026) : jamais utilisée.
- Coefficients UEFA des CLUBS : `comp.uefa.com/v2/coefficients?coefficientType=MEN_CLUB` (même API que les coefficients des pays,
  écrits par `clubs.mettre_a_jour_coefficients`).

Fichiers (JSON compact, jamais édités à la main) dans `clubs/classements/` : `fifa.json`, `uefa_clubs.json`.
Règle commune : une réponse illisible, incomplète ou incohérente (rangs ou identifiants en double) ne remplace JAMAIS le fichier
précédent ; un fichier n'est réécrit que si son contenu change (hors `maj`). Aucune valeur n'est recalculée : rangs, points et
évolutions sont ceux de la source.

Tests : python classements_mondiaux.py --test (sans réseau).
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from typing import Any, Callable, Dict, List, Optional

from netutil import FLAG_CODES, fetch_json

DOSSIER = os.path.join("clubs", "classements")
FIFA_API = "https://api.fifa.com/api/v3/fifarankings/"
FIFA_MIN = 150          # moins de sélections classées = réponse tronquée
UEFA_CLUBS_MIN = 200    # idem pour les clubs
# codes FIFA absents de FLAG_CODES / ISO_AFC / ISO_OFC (code flagcdn = ISO 3166-1 alpha-2 du territoire)
DRAPEAUX_SUPP = {"SGP": "sg", "VIN": "vc", "MSR": "ms", "DMA": "dm", "CAY": "ky", "TCA": "tc", "VIR": "vi", "BAH": "bs",
                 "VGB": "vg", "AIA": "ai", "SDN": "sd"}


def drapeau(code: str) -> str:
    if FLAG_CODES.get(code):
        return FLAG_CODES[code]
    try:
        from afc import ISO_AFC
        from internationales import ISO_OFC
    except Exception:
        ISO_AFC, ISO_OFC = {}, {}
    return ISO_AFC.get(code) or ISO_OFC.get(code) or DRAPEAUX_SUPP.get(code, "")


def _num(x: Any) -> Optional[float]:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _entier(x: Any) -> Optional[int]:
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def _coherent(lignes: List[Dict[str, Any]], cle: str) -> bool:
    return len({x[cle] for x in lignes}) == len(lignes)


# ------------------------------------------------------------------------------
# FIFA
# ------------------------------------------------------------------------------
def derniere_publication(rep: Any) -> Optional[Dict[str, str]]:
    """{id, date} de la dernière publication APPROUVÉE (une publication en préparation n'a pas de date et n'est pas approuvée)."""
    pubs = [r for r in ((rep or {}).get("Results") or []) if isinstance(r, dict)
            and r.get("RankingApproved") is True and r.get("PublicationDateUTC") and r.get("IdRankingSchedule")]
    if not pubs:
        return None
    p = max(pubs, key=lambda r: r["PublicationDateUTC"])
    return {"id": p["IdRankingSchedule"], "date": p["PublicationDateUTC"][:10]}


def extraire_fifa(rep: Any) -> List[Dict[str, Any]]:
    """Classement FIFA -> [{rang, code, nom, conf, points, rang_prec, points_prec, drapeau}] trié par rang ; liste vide si
    illisible, tronquée ou incohérente."""
    out: List[Dict[str, Any]] = []
    for r in ((rep or {}).get("Results") or []) if isinstance(rep, dict) else []:
        rang, pts, code = _entier(r.get("Rank")), _num(r.get("TotalPoints")), r.get("IdCountry")
        nom = ((r.get("TeamName") or [{}])[0] or {}).get("Description")
        if rang is None or pts is None or not code or not nom:
            continue
        ligne = {"rang": rang, "code": code, "nom": nom, "conf": r.get("ConfederationName") or "", "points": round(pts, 2),
                 "drapeau": drapeau(code)}
        if _entier(r.get("PrevRank")):
            ligne["rang_prec"] = r["PrevRank"]
        if _num(r.get("PrevPoints")) is not None:
            ligne["points_prec"] = round(float(r["PrevPoints"]), 2)
        out.append(ligne)
    out.sort(key=lambda x: (x["rang"], x["nom"]))
    if len(out) < FIFA_MIN or not _coherent(out, "code"):
        return []
    return out


def lire_fifa(get: Callable[[str], Any] = fetch_json) -> Optional[Dict[str, Any]]:
    pub = derniere_publication(get(FIFA_API + "rankingschedules/all?type=0&gender=1&count=20&language=fr"))
    if not pub:
        print("[WARN] classement FIFA : aucune publication approuvée lisible")
        return None
    lignes = extraire_fifa(get(FIFA_API + f"rankings/rankingsbyschedule?rankingScheduleId={pub['id']}&count=300&language=fr"))
    if not lignes:
        print(f"[WARN] classement FIFA {pub['id']} illisible ou incomplet : fichier précédent conservé")
        return None
    return {"source": "FIFA", "publication": pub["date"], "id": pub["id"], "lignes": lignes}


# ------------------------------------------------------------------------------
# UEFA, clubs
# ------------------------------------------------------------------------------
def url_uefa_clubs(saison: int) -> str:
    return ("https://comp.uefa.com/v2/coefficients?coefficientRange=OVERALL&coefficientType=MEN_CLUB"
            f"&seasonYear={saison}&page=1&pagesize=500&language=FR")


def extraire_uefa_clubs(rep: Any, saison: int) -> List[Dict[str, Any]]:
    """Coefficients des clubs -> [{rang, id, nom, pays, drapeau, logo, points, saison_points, tendance}] ; liste vide si illisible."""
    data = ((rep or {}).get("data") or {}) if isinstance(rep, dict) else {}
    out: List[Dict[str, Any]] = []
    for m in data.get("members") or []:
        mb, cl = (m or {}).get("member") or {}, (m or {}).get("overallRanking") or {}
        rang, pts = _entier(cl.get("position")), _num(cl.get("totalValue"))
        if rang is None or pts is None or not mb.get("id") or not mb.get("displayName"):
            continue
        code = mb.get("countryCode") or ""
        ligne = {"rang": rang, "id": str(mb["id"]), "nom": mb["displayName"], "pays": code, "drapeau": drapeau(code),
                 "points": round(pts, 3)}
        if mb.get("mediumLogoUrl") or mb.get("logoUrl"):
            ligne["logo"] = mb.get("logoUrl") or mb.get("mediumLogoUrl")
        sp = [s for s in (m.get("seasonRankings") or []) if s.get("seasonYear") == saison and _num(s.get("totalValue")) is not None]
        if sp:
            ligne["saison_points"] = round(float(sp[0]["totalValue"]), 3)
        if cl.get("trend") in ("UP", "DOWN", "STABLE"):
            ligne["tendance"] = cl["trend"].lower()
        out.append(ligne)
    out.sort(key=lambda x: (x["rang"], x["nom"]))
    if len(out) < UEFA_CLUBS_MIN or not _coherent(out, "id"):
        return []
    return out


def lire_uefa_clubs(saison: int, get: Callable[[str], Any] = fetch_json) -> Optional[Dict[str, Any]]:
    rep = get(url_uefa_clubs(saison))
    lignes = extraire_uefa_clubs(rep, saison)
    if not lignes:
        print("[WARN] coefficients UEFA des clubs illisibles ou incomplets : fichier précédent conservé")
        return None
    maj = (((rep or {}).get("data") or {}).get("lastUpdateDate") or "")[:10]
    return {"source": "UEFA", "saison": saison, "publication": maj, "lignes": lignes}


# ------------------------------------------------------------------------------
# Écriture
# ------------------------------------------------------------------------------
def mettre_a_jour(saison: int, dossier: str = DOSSIER, maintenant: Optional[str] = None,
                  get: Callable[[str], Any] = fetch_json, ecrire: Optional[Callable[[str, Any], bool]] = None) -> Dict[str, bool]:
    """Écrit les classements lisibles ; jamais bloquant. {nom de fichier: réécrit ?}."""
    if ecrire is None:
        from clubs import ecrire as ecrire_clubs
        ecrire = ecrire_clubs
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    res: Dict[str, bool] = {}
    for nom, lire in (("fifa.json", lambda: lire_fifa(get)), ("uefa_clubs.json", lambda: lire_uefa_clubs(saison, get))):
        try:
            d = lire()
            if d is None:
                continue
            d["maj"] = maintenant
            res[nom] = ecrire(os.path.join(dossier, nom), d)
            print(f"[CLASSEMENTS] {nom} : {len(d['lignes'])} ligne(s), publication {d.get('publication')}, "
                  f"fichier {'réécrit' if res[nom] else 'inchangé'}")
        except Exception as e:   # jamais bloquant
            print(f"[WARN] classement {nom} non écrit : {type(e).__name__} : {e}")
    return res


# ------------------------------------------------------------------------------
# Tests (sans réseau)
# ------------------------------------------------------------------------------
def _test() -> None:
    sched = {"Results": [
        {"IdRankingSchedule": "FRS_Male_Football_20261125", "PublicationDateUTC": None, "RankingApproved": False},
        {"IdRankingSchedule": "FRS_Male_Football_20261118", "PublicationDateUTC": "2026-11-25T09:53:16.227Z", "RankingApproved": True},
        {"IdRankingSchedule": "FRS_Male_Football_20261007", "PublicationDateUTC": "2026-11-18T10:01:31.692Z", "RankingApproved": True}]}
    assert derniere_publication(sched) == {"id": "FRS_Male_Football_20261118", "date": "2026-11-25"}
    assert derniere_publication({"Results": []}) is None

    def eq(i: int, code: str, nom: str) -> Dict[str, Any]:
        return {"Rank": i, "IdCountry": code, "TeamName": [{"Description": nom}], "ConfederationName": "UEFA",
                "TotalPoints": 2000 - i + 0.484416, "PrevRank": i + 1, "PrevPoints": 1990 - i}
    rep = {"Results": [eq(1, "ESP", "Espagne"), eq(3, "FRA", "France")] + [eq(10 + i, f"X{i:02d}", f"Équipe {i}") for i in range(160)]}
    l = extraire_fifa(rep)
    assert l[0] == {"rang": 1, "code": "ESP", "nom": "Espagne", "conf": "UEFA", "points": 1999.48, "drapeau": "es",
                    "rang_prec": 2, "points_prec": 1989.0}, l[0]
    assert l[1]["code"] == "FRA" and l[1]["drapeau"] == "fr"
    assert extraire_fifa({"Results": rep["Results"][:100]}) == []                        # tronqué
    assert extraire_fifa({"Results": rep["Results"] + [eq(500, "ESP", "Espagne")]}) == []  # doublon
    pub_vu: List[str] = []

    def get(u: str) -> Any:
        pub_vu.append(u)
        return sched if "rankingschedules" in u else rep
    assert lire_fifa(get)["publication"] == "2026-11-25" and "rankingScheduleId=FRS_Male_Football_20261118" in pub_vu[1]

    def club(i: int, cid: str, nom: str, code: str) -> Dict[str, Any]:
        return {"member": {"id": cid, "displayName": nom, "countryCode": code, "logoUrl": f"https://img/{cid}.png"},
                "overallRanking": {"position": i, "totalValue": 140.25 - i, "trend": "UP"},
                "seasonRankings": [{"seasonYear": 2027, "totalValue": 12.0}, {"seasonYear": 2026, "totalValue": 30.0}]}
    urep = {"data": {"lastUpdateDate": "2026-12-10T22:06:16+0000",
                     "members": [club(1, "50037", "Bayern München", "GER"), club(4, "52747", "Paris", "FRA")]
                     + [club(10 + i, str(90000 + i), f"Club {i}", "ESP") for i in range(250)]}}
    u = extraire_uefa_clubs(urep, 2027)
    assert u[1] == {"rang": 4, "id": "52747", "nom": "Paris", "pays": "FRA", "drapeau": "fr", "points": 136.25,
                    "logo": "https://img/52747.png", "saison_points": 12.0, "tendance": "up"}, u[1]
    assert extraire_uefa_clubs({"data": {"members": urep["data"]["members"][:50]}}, 2027) == []
    d = lire_uefa_clubs(2027, lambda url: urep)
    assert d["publication"] == "2026-12-10" and d["saison"] == 2027

    ecrits: Dict[str, Any] = {}
    r = mettre_a_jour(2027, "x", "2026-12-13T10:00:00Z", get=lambda url: urep if "uefa" in url else (sched if "schedules" in url else rep),
                      ecrire=lambda p, data: ecrits.setdefault(p, data) is data)
    assert r == {"fifa.json": True, "uefa_clubs.json": True} and ecrits[os.path.join("x", "fifa.json")]["maj"] == "2026-12-13T10:00:00Z"
    # source en panne : rien n'est écrit
    ecrits.clear()
    assert mettre_a_jour(2027, "x", get=lambda url: None, ecrire=lambda p, data: ecrits.setdefault(p, data) is data) == {} and not ecrits
    print("[OK] classements_mondiaux : tests passés")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--saison", type=int)
    ap.add_argument("--dossier", default=DOSSIER)
    a = ap.parse_args()
    if a.test:
        _test()
        return 0
    import uefa
    mettre_a_jour(a.saison or uefa.season_year_for(dt.date.today()), a.dossier)
    return 0


if __name__ == "__main__":
    sys.exit(main())
