#!/usr/bin/env python3
"""Serveur d'essai pour les tests Playwright : sert le dépôt (index.html, clubs/, soirees/, data.json) et, sous /donnees/, les données
PUBLIÉES de donnees-football (GitHub Pages) récupérées à la demande puis gardées dans un cache disque (dossier d'essai, jamais le dépôt).

Usage : python tools/serveur_essai.py PORT [CACHE_DIR]      puis      node tools/test_xxx_ui.js http://localhost:PORT /tmp/caps donnees/
Sans accès réseau, seuls les fichiers déjà en cache sont servis (le reste : 404, comme une donnée absente)."""
import http.server
import os
import ssl
import sys
import urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = "https://camelbaggy.github.io/donnees-football/"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
CACHE = sys.argv[2] if len(sys.argv) > 2 else "/tmp/donnees_cache"


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=RACINE, **k)

    def log_message(self, *a):
        pass

    def do_GET(self):
        chemin = self.path.split("?")[0]
        if not chemin.startswith("/donnees/"):
            return super().do_GET()
        rel = chemin[len("/donnees/"):]
        local = os.path.join(CACHE, rel)
        if ".." in rel:
            return self.send_error(400)
        if not os.path.isfile(local):
            try:
                req = urllib.request.Request(PAGES + rel, headers={"User-Agent": "essai-local"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                os.makedirs(os.path.dirname(local), exist_ok=True)
                with open(local, "wb") as f:
                    f.write(data)
            except Exception:
                return self.send_error(404)
        with open(local, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if local.endswith(".json") else "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
