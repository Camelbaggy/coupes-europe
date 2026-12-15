"""Icône MONOCHROME des notifications d'OmniScore (silhouette blanche sur fond transparent, exigée par Android : le système la teinte lui-même).
Dérivée du logo du propriétaire (outils/omniscore_logo_source.jpg) : on ne garde que les pixels clairs / dorés du soleil de barres et du trophée
(seuil de luminance), on épaissit un peu le trait du trophée (filtre max) pour qu'il reste lisible à 24 dp, puis on réduit.
Écrit android/app/src/main/res/drawable-{m,h,xh,xxh,xxxh}dpi/ic_stat_omniscore.png (24 dp : 24, 36, 48, 72, 96 px).
Outil MANUEL (Pillow requis, pas la CI) : python outils/icone_notification.py   (depuis android-app/)"""
import os
from PIL import Image, ImageFilter

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ICI, "omniscore_logo_source.jpg")
RES = os.path.join(ICI, "..", "android", "app", "src", "main", "res")
CENTRE, RAYON = (1028, 1000), 700     # même disque que icones_omniscore.py, sans la marge de lueur
TAILLES = {"mdpi": 24, "hdpi": 36, "xhdpi": 48, "xxhdpi": 72, "xxxhdpi": 96}


def silhouette():
    im = Image.open(SRC).convert("RGB")
    cx, cy = CENTRE
    c = im.crop((cx - RAYON, cy - RAYON, cx + RAYON, cy + RAYON))
    # pixels dorés : rouge et vert élevés, bleu bas (le fond est un gris foncé quasi neutre)
    r, g, b = c.split()
    masque = Image.eval(r, lambda v: 255 if v > 150 else 0)
    masque = Image.composite(masque, Image.new("L", c.size, 0), Image.eval(b, lambda v: 255 if v < 140 else 0))
    masque = masque.filter(ImageFilter.MaxFilter(15))        # trait du trophée plus épais
    return masque


def main():
    m = silhouette()
    for dens, px in TAILLES.items():
        pts = m.resize((px, px), Image.LANCZOS)
        blanc = Image.new("RGBA", (px, px), (255, 255, 255, 0))
        blanc.putalpha(pts)
        d = os.path.join(RES, f"drawable-{dens}")
        os.makedirs(d, exist_ok=True)
        blanc.save(os.path.join(d, "ic_stat_omniscore.png"), optimize=True)
    print("icônes écrites :", ", ".join(f"{k} {v} px" for k, v in TAILLES.items()))
    # aperçu agrandi sur fond sombre (hors dépôt si demandé par la variable d'environnement)
    ap = os.environ.get("APERCU_ICONE")
    if ap:
        g = m.resize((192, 192), Image.LANCZOS)
        f = Image.new("RGB", (192, 192), (30, 30, 36)); f.paste((255, 255, 255), mask=g); f.save(ap)


if __name__ == "__main__":
    main()
