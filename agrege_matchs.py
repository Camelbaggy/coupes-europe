#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fichier agrégé de l'onglet Matchs : `championnats/agrege_matchs.json` (donnees-football).

La page lisait un `index.json` et un `programme.json` par compétition (plus de 130 requêtes au démarrage). Ce module réunit ces fichiers,
contenu copié tel quel, avec leur chemin et l'horodatage propre à chacun :
  {"version": 1, "sources": {"championnats/fl1/2026-27/programme.json": {"maj": "…", "d": <contenu>}, …}, "absents": ["coupes/…", …]}
`absents` : fichiers que la page demanderait mais qui ne sont pas publiés (rien à montrer) : elle ne les demande plus (pas de 404).
C'est une pure fonction des fichiers publiés : reconstructible à tout moment sans perte. La page lit une source absente comme avant.
Au-delà de 250 Ko compressés, les plus gros programmes n'y sont plus : la page les lit un par un.

Essais sans réseau : `python agrege_matchs.py --test`. Passage réel : `python agrege_matchs.py --donnees DIR`.
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import os
import sys
from typing import Any, Dict

FICHIER = "championnats/agrege_matchs.json"
VERSION = 1
CIBLE_GZ = 250_000


def _lire(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def chemins(donnees: str) -> list:
    """Les fichiers lus par l'onglet Matchs avant la première ligne (mêmes règles que la page)."""
    lire = lambda rel: _lire(os.path.join(donnees, rel))
    liste = ["championnats/saisons.json", "coupes/index.json", "internationales/index.json"]
    saisons = lire("championnats/saisons.json") or {}
    for lg, saison in sorted(saisons.items()):
        liste += [f"championnats/{lg}/{saison}/index.json", f"championnats/{lg}/{saison}/programme.json"]
    for cle, info in sorted((lire("coupes/index.json") or {}).items()):
        courante = str((info or {}).get("defaut") or "")
        for ed in (info or {}).get("editions") or []:
            liste.append(f"coupes/{cle}/{ed}/index.json")
            if str(ed) == courante:
                liste.append(f"coupes/{cle}/{ed}/programme.json")
    for comp, info in sorted(((lire("internationales/index.json") or {}).get("competitions") or {}).items()):
        for e in (info or {}).get("editions") or []:
            base = f"internationales/{comp}/{e.get('edition')}"
            liste += [f"{base}/index.json", f"{base}/programme.json"]
    return liste


def horodatage(d: Any) -> str:
    """`maj` du fichier, sinon la plus récente de ses lignes (index) ; vide si le contenu n'en porte pas."""
    if isinstance(d, dict):
        return str(d.get("maj") or "")
    if isinstance(d, list):
        return max((str(x.get("maj") or "") for x in d if isinstance(x, dict)), default="")
    return ""


def _encoder(doc: Dict) -> bytes:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"), sort_keys=False).encode("utf-8")


def construire(donnees: str, cible: int = CIBLE_GZ) -> Dict:
    sources: Dict[str, Dict] = {}
    demandes = chemins(donnees)
    for rel in demandes:
        d = _lire(os.path.join(donnees, rel))
        if d is not None:                         # absent ou illisible : pas de source, la page lira (ou non) le fichier elle-même
            sources[rel] = {"maj": horodatage(d), "d": d}
    doc = {"version": VERSION, "sources": sources, "absents": [r for r in demandes if not os.path.exists(os.path.join(donnees, r))]}
    gz = lambda x: len(gzip.compress(_encoder(x), 6))
    total = gz(doc)
    # trop gros : les plus gros programmes sortent de l'agrégé (la page les lit alors un par un, comme avant)
    for rel, _ in sorted(((r, gz(s)) for r, s in sources.items() if r.endswith("/programme.json")), key=lambda x: (-x[1], x[0])):
        if total <= cible:
            break
        total -= gz(sources.pop(rel))
        if total <= cible:
            total = gz(doc)                       # l'estimation par différence est revérifiée sur le fichier entier
    return doc


def ecrire(donnees: str) -> bool:
    """Écrit l'agrégé si son contenu change. Jamais d'exception : un échec ne bloque pas une collecte (fichier précédent gardé)."""
    try:
        chemin = os.path.join(donnees, FICHIER)
        doc = construire(donnees)
        if not doc["sources"]:
            return False
        octets = _encoder(doc)
        try:
            with open(chemin, "rb") as f:
                if f.read() == octets:
                    return False
        except OSError:
            pass
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin + ".tmp", "wb") as f:
            f.write(octets)
        os.replace(chemin + ".tmp", chemin)
        print(f"[AGREGE] {len(doc['sources'])} sources, {len(gzip.compress(octets, 6)) // 1024} Ko compressés")
        return True
    except Exception as e:                        # jamais bloquant
        print(f"[WARN] [AGREGE] fichier de l'onglet Matchs non mis à jour : {e!r}")
        return False


def _tests() -> None:
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        def poser(rel, x):
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            with open(os.path.join(d, rel), "w", encoding="utf-8") as f:
                json.dump(x, f, ensure_ascii=False)
        assert ecrire(d) is False                                    # rien à réunir : rien d'écrit
        poser("championnats/saisons.json", {"fl1": "2026-27", "nor": "2026"})
        poser("championnats/fl1/2026-27/index.json", [{"date": "2026-12-13", "maj": "2026-12-14T03:00:00Z"}, {"date": "2026-12-12", "maj": "2026-12-15T03:00:00Z"}])
        matchs = [{"id": f"espn-{i}", "date": f"2027-{1 + i % 12:02d}-01", "x": os.urandom(40).hex()} for i in range(200)]
        poser("championnats/fl1/2026-27/programme.json", {"maj": "2026-12-20T00:00:00Z", "matchs": matchs})
        poser("coupes/index.json", {"tdc": {"editions": ["2026", "2025"], "defaut": "2026"}})
        poser("coupes/tdc/2025/index.json", [])
        poser("coupes/tdc/2025/programme.json", {"matchs": []})      # édition passée : programme jamais lu par la page
        poser("internationales/index.json", {"competitions": {"cdm": {"editions": [{"edition": 2026}]}}})
        poser("internationales/cdm/2026/index.json", [])
        with open(os.path.join(d, "internationales/cdm/2026/programme.json"), "w") as f:
            f.write("{illisible")
        assert ecrire(d) is True and ecrire(d) is False              # réécrit seulement si le contenu change
        doc = _lire(os.path.join(d, FICHIER))
        s = doc["sources"]
        assert "championnats/nor/2026/index.json" in doc["absents"] and "coupes/tdc/2026/programme.json" in doc["absents"]
        assert "internationales/cdm/2026/programme.json" not in doc["absents"]                  # illisible : pas déclaré absent
        assert s["championnats/fl1/2026-27/index.json"]["maj"] == "2026-12-15T03:00:00Z"
        assert s["championnats/fl1/2026-27/programme.json"]["d"]["matchs"] == matchs        # copié tel quel
        assert "coupes/tdc/2025/index.json" in s and "coupes/tdc/2025/programme.json" not in s
        assert "championnats/nor/2026/index.json" not in s and "internationales/cdm/2026/programme.json" not in s
        # trop gros : le plus gros programme sort, le reste est inchangé
        petit = construire(d, cible=6000)["sources"]
        assert "championnats/fl1/2026-27/programme.json" not in petit and set(s) - set(petit) <= {r for r in s if r.endswith("programme.json")}
        assert "championnats/fl1/2026-27/index.json" in petit and "coupes/index.json" in petit
    print("[OK] agrege_matchs.py : essais réussis")


def main() -> int:
    p = argparse.ArgumentParser(description="Fichier agrégé de l'onglet Matchs")
    p.add_argument("--test", action="store_true")
    p.add_argument("--donnees", help="copie de travail de donnees-football")
    a = p.parse_args()
    if a.test:
        _tests()
    elif a.donnees:
        ecrire(a.donnees)
    else:
        p.error("--test ou --donnees DIR")
    return 0


if __name__ == "__main__":
    sys.exit(main())
