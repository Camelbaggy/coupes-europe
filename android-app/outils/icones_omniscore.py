"""Icônes et écran de lancement d'OmniScore à partir du logo fourni par le propriétaire (outils/omniscore_logo_source.jpg,
16/12/2026 : soleil de barres dorées autour d'un trophée, sur un carré arrondi sombre posé sur fond gris).
On ne garde que le soleil (disque centré sur le trophée), posé sur le dégradé sombre du carré d'origine : l'icône adaptative
d'Android découpe elle-même la forme (cercle, carré arrondi…), le gris et les coins arrondis du fichier ne doivent pas apparaître.
Outil MANUEL (Pillow requis, pas la CI) : python outils/icones_omniscore.py   (depuis android-app/)"""
import os
from PIL import Image, ImageDraw, ImageFilter

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ICI, "omniscore_logo_source.jpg")
RES = os.path.join(ICI, "..", "android", "app", "src", "main", "res")
HAUT, BAS = (40, 39, 45), (21, 22, 27)   # dégradé vertical mesuré dans le carré d'origine
CENTRE, RAYON = (1028, 1000), 760        # disque des rayons (mesuré : x 368-1688, y 336-1664) + marge de lueur


def soleil():
    im = Image.open(SRC).convert("RGB")
    cx, cy = CENTRE
    c = im.crop((cx - RAYON, cy - RAYON, cx + RAYON, cy + RAYON)).convert("RGBA")
    m = Image.new("L", c.size, 0)
    ImageDraw.Draw(m).ellipse((30, 30, c.size[0] - 30, c.size[1] - 30), fill=255)
    c.putalpha(m.filter(ImageFilter.GaussianBlur(28)))
    return c


def degrade(l, h):
    g = Image.new("RGBA", (l, h))
    d = ImageDraw.Draw(g)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (l, y)], fill=tuple(round(HAUT[i] + (BAS[i] - HAUT[i]) * t) for i in range(3)) + (255,))
    return g


def compose(l, h, part):
    """Soleil centré, de diamètre `part` x le plus petit côté, sur le dégradé."""
    fond = degrade(l, h)
    s = soleil()
    d = round(min(l, h) * part)
    s = s.resize((d, d), Image.LANCZOS)
    fond.alpha_composite(s, ((l - d) // 2, (h - d) // 2))
    return fond


def coins(im, r):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.size[0] - 1, im.size[1] - 1), r, fill=255)
    im.putalpha(m)
    return im


def rond(im):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).ellipse((0, 0, im.size[0] - 1, im.size[1] - 1), fill=255)
    im.putalpha(m)
    return im


DENS = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
for nom, k in DENS.items():
    dossier = os.path.join(RES, "mipmap-" + nom)
    fg = round(108 * k)
    compose(fg, fg, 0.66).save(os.path.join(dossier, "ic_launcher_foreground.png"))   # zone sûre = 66/108
    leg = round(48 * k)
    coins(compose(leg, leg, 0.86), round(leg * 0.18)).save(os.path.join(dossier, "ic_launcher.png"))
    rond(compose(leg, leg, 0.80)).save(os.path.join(dossier, "ic_launcher_round.png"))
for racine, _, fichiers in os.walk(RES):
    if "splash.png" in fichiers and os.path.basename(racine).startswith("drawable"):
        p = os.path.join(racine, "splash.png")
        l, h = Image.open(p).size
        compose(l, h, 0.42).save(p)
print("icônes OmniScore écrites")
