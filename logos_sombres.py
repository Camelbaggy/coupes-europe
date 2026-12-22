"""Logos de club peu visibles sur le fond sombre de la page (demande du propriétaire du 15/12/2026).

Mesure déterministe sur l'image publiée par la source (aucun logo n'est copié ni modifié dans les données) :
- pixels opaques (alpha > 128) d'une image réduite à 64 x 64 au plus proche voisin ;
- luminance relative WCAG de chaque pixel ; part de pixels « sombres » (< 0,05) et « clairs » (> 0,18) ;
- saturation moyenne (HSV) des pixels sombres.
Décision (`REGLE`) : sombres >= 60 % ET clairs < 15 % -> « inverse » si les pixels sombres sont peu saturés (< 0,35 : logo noir / gris /
bleu nuit presque monochrome, ex. Juventus, Tottenham : la page inverse la luminosité en gardant la teinte) ; sinon « halo » (logo sombre
mais coloré : la page ajoute un liseré clair, les couleurs restent celles du club).
ESPN : la page affiche la variante officielle `500-dark` (logo prévu par ESPN pour les fonds sombres ; identique quand le club n'en a pas) :
c'est elle qui est mesurée.

Sortie : `championnats/clubs/logos_sombres.json` {regle, logos: {clé: "inverse" | "halo"}, espn_dark: [ids ESPN qui ont une variante `500-dark`
(la page ne l'affiche que pour eux : ailleurs elle répond 404)]} (clé : `espn:<id>`, `fm:<id>`, `uefa:<id>`,
sinon l'adresse) ; cache `championnats/clubs/logos_analyse.json` {adresse mesurée: [sombres, clairs, saturation] | null} : chaque image n'est
lue qu'une fois (null = illisible, retenté après `REGLE` + 1). Décodeur PNG de la bibliothèque standard (zlib) : 8 bits, types 0, 2, 3, 4, 6,
non entrelacé ; autre format = non mesuré (rien n'est décidé).

    python logos_sombres.py --test
    python logos_sombres.py --donnees DIR [--coupes DIR] [--budget-min 5]
"""
import argparse
import glob
import json
import os
import re
import struct
import sys
import time
import urllib.request
import zlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

REGLE = 1
UA = "coupes-europe/1.0 (dashboard personnel ; https://github.com/Camelbaggy/coupes-europe)"
SORTIE = os.path.join("championnats", "clubs", "logos_sombres.json")
CACHE = os.path.join("championnats", "clubs", "logos_analyse.json")
SEUIL_SOMBRE, SEUIL_CLAIR, SEUIL_SAT = 0.60, 0.15, 0.35

RE_ESPN = re.compile(r"teamlogos(?:/|%2F)soccer(?:/|%2F)500(?:-dark)?(?:/|%2F)(\d+)\.png", re.I)
RE_FM = re.compile(r"images\.fotmob\.com/image_resources/logo/teamlogo/(\d+)(?:_small|_xsmall)?\.png")
RE_UEFA = re.compile(r"img\.uefa\.com/imgml/TP/teams/logos/\w+/(\d+)\.png")
RE_TM = re.compile(r"tmssl\.akamaized\.net/images/wappen/(?:head|normal|small|medium|big)/(\d+)\.png")
TM_ECUSSON = "https://tmssl.akamaized.net/images/wappen/head/{}.png"   # même adresse que `TR_TM_ECUSSON` d'index.html


def cle_logo(url: str) -> Optional[str]:
    """Clé commune à toutes les variantes d'un même logo (taille, réduction par le combineur ESPN…). Miroir : `cleLogo` d'index.html."""
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    m = RE_ESPN.search(url)
    if m and "espncdn.com" in url:
        return "espn:" + m.group(1)
    m = RE_FM.search(url)
    if m:
        return "fm:" + m.group(1)
    m = RE_UEFA.search(url)
    if m:
        return "uefa:" + m.group(1)
    m = RE_TM.search(url)
    if m:
        return "tm:" + m.group(1)
    return None


def url_standard_espn(cle: str) -> str:
    return f"https://a.espncdn.com/combiner/i?img=/i/teamlogos/soccer/500/{cle[5:]}.png&w=64&h=64"


def url_mesuree(cle: str, url: str, mes: Optional[Dict[str, Any]] = None) -> str:
    """Image que la page affichera : ESPN = variante `500-dark` si elle existe (sinon le logo standard), FotMob = `_small`."""
    if cle.startswith("espn:"):
        if mes is not None and mes.get(url_mesuree(cle, url)) == "404":
            return url_standard_espn(cle)
        # réduite à 64 px par le combineur d'ESPN (le décodeur en Python pur serait lent sur l'original de 500 px)
        return f"https://a.espncdn.com/combiner/i?img=/i/teamlogos/soccer/500-dark/{cle[5:]}.png&w=64&h=64"
    if cle.startswith("fm:"):
        return f"https://images.fotmob.com/image_resources/logo/teamlogo/{cle[3:]}_small.png"
    return url


# ---------------------------------------------------------------- décodeur PNG minimal
def decoder_png(data: bytes) -> Optional[Tuple[int, int, List[Tuple[int, int, int, int]]]]:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    pos, idat, pal, trns = 8, b"", None, None
    w = h = prof = typ = entrelace = None
    while pos + 8 <= len(data):
        n, nom = struct.unpack(">I4s", data[pos:pos + 8])
        corps = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if nom == b"IHDR":
            w, h, prof, typ, _, _, entrelace = struct.unpack(">IIBBBBB", corps)
        elif nom == b"PLTE":
            pal = [tuple(corps[i:i + 3]) for i in range(0, len(corps) - 2, 3)]
        elif nom == b"tRNS":
            trns = corps
        elif nom == b"IDAT":
            idat += corps
        elif nom == b"IEND":
            break
    if not w or prof != 8 or entrelace or typ not in (0, 2, 3, 4, 6) or (typ == 3 and not pal):
        return None
    cpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[typ]
    brut = zlib.decompress(idat)
    lg = w * cpp
    prec = bytearray(lg)
    lignes = []
    p = 0
    for _ in range(h):
        f = brut[p]
        ligne = bytearray(brut[p + 1:p + 1 + lg])
        p += 1 + lg
        for i in range(lg):
            a = ligne[i - cpp] if i >= cpp else 0
            b = prec[i]
            c = prec[i - cpp] if i >= cpp else 0
            if f == 1:
                ligne[i] = (ligne[i] + a) & 255
            elif f == 2:
                ligne[i] = (ligne[i] + b) & 255
            elif f == 3:
                ligne[i] = (ligne[i] + ((a + b) >> 1)) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                ligne[i] = (ligne[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        lignes.append(bytes(ligne))
        prec = ligne
    pix = []
    for ligne in lignes:
        for x in range(w):
            v = ligne[x * cpp:(x + 1) * cpp]
            if typ == 6:
                pix.append(tuple(v))
            elif typ == 2:
                pix.append((v[0], v[1], v[2], 255))
            elif typ == 0:
                pix.append((v[0], v[0], v[0], 255))
            elif typ == 4:
                pix.append((v[0], v[0], v[0], v[1]))
            else:
                r, g, b_ = pal[v[0]] if v[0] < len(pal) else (0, 0, 0)
                al = trns[v[0]] if trns and v[0] < len(trns) else 255
                pix.append((r, g, b_, al))
    return w, h, pix


def _lin(x: float) -> float:
    x /= 255
    return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4


def mesurer(w: int, h: int, pix: List[Tuple[int, int, int, int]]) -> Optional[List[float]]:
    pas_x, pas_y = max(1, w // 64), max(1, h // 64)
    sombres = clairs = n = 0
    sat = 0.0
    for y in range(0, h, pas_y):
        for x in range(0, w, pas_x):
            r, g, b, a = pix[y * w + x]
            if a <= 128:
                continue
            n += 1
            lum = 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)
            if lum < 0.05:
                sombres += 1
                mx, mn = max(r, g, b), min(r, g, b)
                sat += (mx - mn) / mx if mx else 0.0
            elif lum > 0.18:
                clairs += 1
    if not n:
        return None
    return [round(sombres / n, 3), round(clairs / n, 3), round(sat / sombres, 3) if sombres else 0.0]


def decision(m: Optional[List[float]]) -> Optional[str]:
    if not m:
        return None
    sombres, clairs, sat = m
    if sombres >= SEUIL_SOMBRE and clairs < SEUIL_CLAIR:
        return "inverse" if sat < SEUIL_SAT else "halo"
    return None


# ---------------------------------------------------------------- collecte des adresses
def _logos_objet(o: Any, sortie: set) -> None:
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, str) and (k in ("logo", "70", "240") or k.startswith("logo")):
                if cle_logo(v):
                    sortie.add(v)
            else:
                _logos_objet(v, sortie)
    elif isinstance(o, list):
        for v in o:
            _logos_objet(v, sortie)


def _lire(chemin: str) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def adresses(donnees: str, coupes: Optional[str]) -> Dict[str, str]:
    urls: set = set()
    for ch in [os.path.join(donnees, "championnats", "clubs", "index.json"),
               os.path.join(donnees, "internationales", "fiches", "clubs", "index.json"),
               os.path.join(coupes, "clubs", "index.json") if coupes else ""]:
        _logos_objet(_lire(ch), urls)
    # coupes nationales (clubs amateurs sans fiche) : fichiers de jour et programmes de l'édition la plus récente de chaque coupe
    for cle_dir in glob.glob(os.path.join(donnees, "coupes", "*", "")):
        eds = sorted(d for d in glob.glob(os.path.join(cle_dir, "*", "")) if os.path.isdir(d))
        if eds:
            for f in glob.glob(os.path.join(eds[-1], "*.json")):
                _logos_objet(_lire(f), urls)
    # écussons Transfermarkt (clubs de la page Transferts : identifiant `t` du flux, clés de `clubs_ligues.json`) : la page les affiche par
    # `TR_TM_ECUSSON + id + .png` ; clé `tm:<id>` (miroir à ajouter à `cleLogo` d'index.html)
    flux = _lire(os.path.join(donnees, "championnats", "transferts", "flux", "flux.json"))
    if isinstance(flux, dict):
        for c in flux.get("clubs") or []:
            t = str(c.get("t") or "") if isinstance(c, dict) else ""
            if t.isdigit():
                urls.add(TM_ECUSSON.format(t))
    cl = _lire(os.path.join(donnees, "championnats", "transfermarkt", "clubs_ligues.json"))
    if isinstance(cl, dict):
        for t in (cl.get("clubs") or cl):
            if str(t).isdigit():
                urls.add(TM_ECUSSON.format(t))
    # clubs vus seulement dans les mouvements FotMob de la page Transferts (logos FotMob des clubs sans fiche)
    for f in glob.glob(os.path.join(donnees, "championnats", "transferts", "clubs", "*.json")):
        _logos_objet(_lire(f), urls)
    par_cle: Dict[str, str] = {}
    for u in sorted(urls):
        c = cle_logo(u)
        if c and c not in par_cle:
            par_cle[c] = u
    return par_cle


def ordre_passage(par_cle: Dict[str, str], mes: Dict[str, Any]) -> List[str]:
    """Clés à mesurer dans l'ordre : d'abord celles qui n'ont encore AUCUNE mesure, puis les autres, en alternant les familles
    (espn / fm / uefa / tm…) : sans cela le tri alphabétique des adresses épuisait le budget sur ESPN avant FotMob et l'UEFA."""
    def fait(c: str) -> bool:
        return url_mesuree(c, par_cle[c], mes) in mes
    familles: Dict[str, List[str]] = {}
    for c in par_cle:
        if not fait(c):
            familles.setdefault(c.split(":")[0], []).append(c)
    files = [familles[f] for f in sorted(familles)]
    sortie: List[str] = []
    i = 0
    while i < max((len(f) for f in files), default=0):
        for fl in files:
            if i < len(fl):
                sortie.append(fl[i])
        i += 1
    return sortie


def lire_url(url: str) -> Optional[bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def mettre_a_jour(donnees: str, coupes: Optional[str] = None, budget_min: float = 5.0, lire=lire_url) -> Dict[str, Any]:
    fin = time.time() + budget_min * 60
    cache = _lire(os.path.join(donnees, CACHE)) or {}
    if cache.get("regle") != REGLE:
        cache = {"regle": REGLE, "mesures": {}}
    mes = cache["mesures"]
    par_cle = adresses(donnees, coupes)
    lus = erreurs = suite = 0
    for c in ordre_passage(par_cle, mes):
        u = par_cle[c]
        if time.time() > fin or suite >= 5:
            break
        for _ in range(2):   # ESPN : variante sombre absente (404) -> logo standard
            um = url_mesuree(c, u, mes)
            if um in mes:
                break
            if time.time() > fin or suite >= 5:
                break
            try:
                d = lire(um)
                dec = decoder_png(d) if d else None
                mes[um] = mesurer(*dec) if dec else None
                lus += 1
                suite = 0
            except Exception as e:
                if getattr(e, "code", None) == 404:
                    mes[um] = "404"   # image absente chez la source (pas une panne)
                    suite = 0
                else:
                    erreurs += 1
                    suite += 1   # erreur réseau : rien n'est noté, retenté au passage suivant
            time.sleep(0.3 if lire is lire_url else 0)
        if lus and lus % 100 == 0:   # reprenable même si le passage est interrompu
            _ecrire(os.path.join(donnees, CACHE), cache)
    logos, dark = {}, []
    for c, u in par_cle.items():
        um = url_mesuree(c, u, mes)
        m = mes.get(um)
        if isinstance(m, list):
            d = decision(m)
            if d:
                logos[c] = d
            if c.startswith("espn:") and "500-dark" in um:
                dark.append(c[5:])
    _ecrire(os.path.join(donnees, CACHE), cache)
    _ecrire(os.path.join(donnees, SORTIE), {"regle": REGLE, "logos": dict(sorted(logos.items())), "espn_dark": sorted(dark, key=int)})
    restants = sum(1 for c, u in par_cle.items() if url_mesuree(c, u, mes) not in mes)
    bilan = {"logos": len(par_cle), "lus": lus, "erreurs": erreurs, "restants": restants,
             "inverse": sum(1 for v in logos.values() if v == "inverse"), "halo": sum(1 for v in logos.values() if v == "halo")}
    print(f"[LOGOS] {bilan}")
    return bilan


def _ecrire(chemin: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    try:
        with open(chemin, encoding="utf-8") as f:
            if f.read() == txt:
                return
    except OSError:
        pass
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(txt)


# ---------------------------------------------------------------- tests
def _png(w: int, h: int, pix: List[Tuple[int, int, int, int]], filtre: int = 0) -> bytes:
    lignes = b""
    for y in range(h):
        lignes += bytes([filtre]) + b"".join(bytes(p) for p in pix[y * w:(y + 1) * w])   # filtre 0 seulement pour le générateur
    def bloc(nom, corps):
        return struct.pack(">I", len(corps)) + nom + corps + struct.pack(">I", zlib.crc32(nom + corps) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + bloc(b"IDAT", zlib.compress(lignes)) + bloc(b"IEND", b"")


def _tests() -> None:
    assert cle_logo("https://a.espncdn.com/combiner/i?img=%2Fi%2Fteamlogos%2Fsoccer%2F500%2F111.png&w=40&h=40") == "espn:111"
    assert cle_logo("https://a.espncdn.com/i/teamlogos/soccer/500-dark/367.png") == "espn:367"
    assert cle_logo("https://images.fotmob.com/image_resources/logo/teamlogo/7758_small.png") == "fm:7758"
    assert cle_logo("https://img.uefa.com/imgml/TP/teams/logos/70x70/50139.png") == "uefa:50139"
    assert cle_logo("https://tmssl.akamaized.net/images/wappen/head/583.png") == "tm:583"
    assert cle_logo("https://flagcdn.com/w40/fr.png") is None
    # alternance des familles : les clés non mesurées passent d'abord, ESPN ne monopolise plus le budget
    pc = {"espn:1": "u1", "espn:2": "u2", "espn:3": "u3", "fm:1": "u4", "uefa:1": "u5", "tm:1": "u6"}
    ordre = ordre_passage(pc, {"https://images.fotmob.com/image_resources/logo/teamlogo/1_small.png": [0, 0, 0]})   # fm:1 déjà mesuré
    assert ordre == ["espn:1", "tm:1", "uefa:1", "espn:2", "espn:3"], ordre
    transp = (0, 0, 0, 0)
    noir = [(10, 10, 12, 255)] * 60 + [transp] * 40
    marine = [(15, 20, 60, 255)] * 60 + [transp] * 40
    grenat = [(90, 5, 20, 255)] * 60 + [transp] * 40
    colore = [(200, 30, 30, 255)] * 60 + [transp] * 40
    for pix, att in ((noir, "inverse"), (marine, "halo"), (grenat, "halo"), (colore, None)):
        d = decoder_png(_png(10, 10, pix))
        assert d and len(d[2]) == 100, d
        m = mesurer(*d)
        assert decision(m) == att, (pix[0], m, decision(m))
    assert decoder_png(b"pas un png") is None
    # mise à jour hors ligne
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "championnats", "clubs"))
        json.dump({"clubs": [{"logos": {"70": "https://a.espncdn.com/i/teamlogos/soccer/500/111.png"}},
                             {"logos": {"70": "https://images.fotmob.com/image_resources/logo/teamlogo/9_small.png"}}]},
                  open(os.path.join(t, "championnats", "clubs", "index.json"), "w"))
        images = {"https://a.espncdn.com/combiner/i?img=/i/teamlogos/soccer/500-dark/111.png&w=64&h=64": _png(10, 10, noir),
                  "https://images.fotmob.com/image_resources/logo/teamlogo/9_small.png": _png(10, 10, colore)}
        b = mettre_a_jour(t, lire=lambda u: images[u])
        assert b["lus"] == 2 and b["inverse"] == 1, b
        assert _lire(os.path.join(t, SORTIE))["logos"] == {"espn:111": "inverse"}
        assert _lire(os.path.join(t, SORTIE))["espn_dark"] == ["111"]
        b = mettre_a_jour(t, lire=lambda u: (_ for _ in ()).throw(AssertionError("relu")))
        assert b["lus"] == 0
    print("[OK] logos_sombres : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--donnees")
    ap.add_argument("--coupes")
    ap.add_argument("--budget-min", type=float, default=5.0)
    a = ap.parse_args()
    if a.test:
        _tests()
        sys.exit(0)
    if not a.donnees:
        ap.error("--donnees requis")
    mettre_a_jour(a.donnees, a.coupes, a.budget_min)
