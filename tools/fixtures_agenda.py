#!/usr/bin/env python3
"""Fixtures réelles allégées de `agenda_widgets.py --test` : tools/fixtures/agenda/{donnees,coupes}/ (mêmes chemins que les dépôts publiés).

Relit les fichiers PUBLIÉS (Pages de donnees-football et de coupes-europe) et n'en garde que quelques matchs réels, réduits aux
champs que lit l'agenda. Usage : python tools/fixtures_agenda.py   (réseau ; à relancer seulement si le schéma publié change ;
le test fixe l'heure au 13/12/2026, la fenêtre est donc 10-20/12/2026 : choisir des matchs dans cette fenêtre)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import netutil  # noqa: E402

D = "https://camelbaggy.github.io/donnees-football/"
C = "https://camelbaggy.github.io/coupes-europe/"
RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "agenda")
EQ = ("id", "espn_id", "name", "short", "logo", "flag", "score", "country", "is_french")
MA = ("match_id", "date", "date_utc", "kickoff", "status", "finished", "penalties", "tab", "matchday_short", "phase", "groupe", "stage")


def lire(base, chemin):
    d = netutil.fetch_json(base + chemin)
    if d is None:
        raise SystemExit(f"illisible : {base}{chemin}")
    return d


def ecrire(depot, chemin, data):
    p = os.path.join(RACINE, depot, chemin)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


def equipe(t):
    return {k: t[k] for k in EQ if k in t}


def jour(depot, base, chemin_jour, k, noms):
    """Fichier de jour allégé : les matchs dont une équipe porte un des `noms`."""
    d = lire(base, chemin_jour)
    ms = [m for m in d["competitions"][k]["matches"] if {m["home_team"]["name"], m["away_team"]["name"]} & noms]
    out = []
    for m in ms:
        x = {a: m[a] for a in MA if a in m}
        x["home_team"], x["away_team"] = equipe(m["home_team"]), equipe(m["away_team"])
        out.append(x)
    ecrire(depot, chemin_jour, {"competitions": {k: {"matches": out}}})
    return len(out)


def programme(depot, base, chemin, noms, jours, liste=None):
    d = lire(base, chemin)
    ms = d["matchs"] if liste is None else d["competitions"][liste]
    ms = [m for m in ms if m["date"] in jours and ({m["home_team"]["name"], m["away_team"]["name"]} & noms)]
    for m in ms:
        m["home_team"], m["away_team"] = equipe(m["home_team"]), equipe(m["away_team"])
    ecrire(depot, chemin, {"matchs": ms} if liste is None else {"competitions": {liste: ms}})
    return len(ms)


def main():
    # coupes d'Europe : Marseille / Rennes (Ligue Europa 10/12), programme
    si = [l for l in lire(C, "soirees/index.json") if l["date"] == "2026-12-10"]
    ecrire("coupes", "soirees/index.json", [{"date": l["date"], "competitions": l["competitions"]} for l in si])
    print("uel", jour("coupes", C, "soirees/2026-12-10.json", "uel", {"Marseille", "Rennes"}))
    prog = lire(C, "clubs/programme.json")
    ecrire("coupes", "clubs/programme.json", {"competitions": {"ucl": [], "uel": [], "uecl": []}})
    # championnat : Ligue 1, Lyon - Marseille (13/12), PSG (12/12) et la journée suivante
    ecrire("donnees", "championnats/saisons.json", {"fl1": "2026-27"})
    idx = lire(D, "championnats/fl1/2026-27/index.json")
    ecrire("donnees", "championnats/fl1/2026-27/index.json", [{"date": l["date"], "fichier": l["fichier"]} for l in idx if l["date"] in ("2026-12-12", "2026-12-13")])
    print("fl1 12", jour("donnees", D, "championnats/fl1/2026-27/2026-12-12.json", "fl1", {"PSG"}))
    print("fl1 13", jour("donnees", D, "championnats/fl1/2026-27/2026-12-13.json", "fl1", {"Marseille"}))
    ecrire("donnees", "championnats/fl1/2026-27/programme.json", {"matchs": []})   # pause hivernale : aucun match de Ligue 1 du 14 au 23/12
    ci = lire(D, "championnats/clubs/index.json")["clubs"]
    ecrire("donnees", "championnats/clubs/index.json", {"clubs": [{k: c[k] for k in ("id", "uefa_id", "code_pays", "francais", "logos") if k in c}
                                                                for c in ci if c["id"] in ("espn-176", "espn-160") and c.get("uefa_id")]})
    # logos peu visibles sur fond sombre : seulement les clubs de ces fixtures (Marseille, PSG, Palmeiras, Mamelodi Sundowns)
    ls = lire(D, "championnats/clubs/logos_sombres.json")
    ids = {"176", "160", "2029", "7084"}
    ecrire("donnees", "championnats/clubs/logos_sombres.json", {"regle": ls["regle"], "logos": {k: v for k, v in ls["logos"].items() if k.split(":")[1] in ids},
                                                                 "espn_dark": [i for i in ls["espn_dark"] if i in ids]})
    # coupe de France : Marseille (20/12)
    ecrire("donnees", "coupes/index.json", {"cdf": {"nom": "Coupe de France", "editions": ["2026-27"], "defaut": "2026-27"}})
    ecrire("donnees", "coupes/cdf/2026-27/index.json", [])
    print("cdf prog", programme("donnees", D, "coupes/cdf/2026-27/programme.json", {"Marseille"}, {"2026-12-20"}))
    # Coupe intercontinentale : finale du 12/12 aux tirs au but, finale du 16/12 (identifiants FIFA)
    ii = lire(D, "internationales/index.json")["competitions"]["ci"]
    ecrire("donnees", "internationales/index.json", {"competitions": {"ci": {"nom": ii["nom"], "court": ii["court"], "famille": ii["famille"],
                                                                         "editions": [ii["editions"][0]]}}})
    idx = lire(D, "internationales/ci/2026/index.json")
    ecrire("donnees", "internationales/ci/2026/index.json", [{"date": l["date"], "fichier": l["fichier"]} for l in idx if l["date"] == "2026-12-12"])
    print("ci 12", jour("donnees", D, "internationales/ci/2026/2026-12-12.json", "ci", {"Palmeiras"}))
    print("ci prog", programme("donnees", D, "internationales/ci/2026/programme.json", {"Paris Saint-Germain"}, {"2026-12-16"}))
    # clubs du monde : seules les correspondances du PSG et de Mamelodi Sundowns (fiches de championnat et de coupe, identifiant FIFA de la liste de la Coupe intercontinentale)
    corr = lire(D, "internationales/fiches/clubs/correspondances.json")["correspondances"]
    ecrire("donnees", "internationales/fiches/clubs/correspondances.json",
           {"correspondances": {c: {k: corr[c][k] for k in ("fiches", "fifa_id", "espn_id")} for c in ("espn-160", "espn-7084")}})
    ecrire("donnees", "internationales/fiches/clubs/index.json", {"clubs": []})


if __name__ == "__main__":
    main()
