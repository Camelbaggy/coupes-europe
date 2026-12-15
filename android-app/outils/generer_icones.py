"""Génère les icônes et l'écran de lancement de l'appli Android : un ballon de football sur le fond sombre de la page
(#0b0f17). Python 3, bibliothèque standard seulement (zlib + struct) ; aucune image tierce. Dessin vectoriel simple
(disque, pentagone central, cinq taches, coutures) rastérisé avec suréchantillonnage 4 x 4.
Usage : python outils/generer_icones.py   (depuis android-app/ ; réécrit android/app/src/main/res/{mipmap-*,drawable*})"""
import math, os, struct, sys, zlib

FOND = (0x0b, 0x0f, 0x17)
BLANC = (0xf1, 0xf5, 0xf9)
ENCRE = (0x0f, 0x17, 0x2a)
ACCENT = (0x38, 0xbd, 0xf8)
RES = os.path.join("android", "app", "src", "main", "res")
SS = 4  # suréchantillonnage par axe


def pentagone(cx, cy, r, rot):
    return [(cx + r * math.cos(rot + k * 2 * math.pi / 5), cy + r * math.sin(rot + k * 2 * math.pi / 5)) for k in range(5)]


def dans_polygone(x, y, p):
    ok = False
    j = len(p) - 1
    for i in range(len(p)):
        xi, yi = p[i]; xj, yj = p[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            ok = not ok
        j = i
    return ok


def dist_segment(x, y, a, b):
    ax, ay = a; bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


def ballon(taille, cx, cy, r):
    """Fonction (x, y) -> couleur RVB ou None (hors ballon), coordonnées en pixels."""
    centre = pentagone(cx, cy, r * 0.30, -math.pi / 2)
    taches = []
    for k in range(5):
        ang = -math.pi / 2 + k * 2 * math.pi / 5 + math.pi / 5
        taches.append(pentagone(cx + r * 0.80 * math.cos(ang), cy + r * 0.80 * math.sin(ang), r * 0.24, ang + math.pi))
    epaisseur = r * 0.045

    def couleur(x, y):
        d = math.hypot(x - cx, y - cy)
        if d > r:
            return None
        if d > r * 0.935:
            return ACCENT                       # liseré
        if dans_polygone(x, y, centre):
            return ENCRE
        for t in taches:
            if dans_polygone(x, y, t):
                return ENCRE
        for k in range(5):                      # coutures : sommet du pentagone central -> tache voisine
            s = centre[k]
            ang = -math.pi / 2 + k * 2 * math.pi / 5
            e = (cx + r * 0.62 * math.cos(ang), cy + r * 0.62 * math.sin(ang))
            if dist_segment(x, y, s, e) < epaisseur:
                return ENCRE
        return BLANC
    return couleur


def rendre(w, h, fond, cx, cy, r, masque_rond=False):
    """Image RGBA (octets) w x h : fond (RVB ou None = transparent) + ballon."""
    f = ballon(min(w, h), cx, cy, r)
    lignes = []
    for j in range(h):
        ligne = bytearray([0])
        for i in range(w):
            acc = [0, 0, 0, 0]
            for sj in range(SS):
                for si in range(SS):
                    x = i + (si + 0.5) / SS; y = j + (sj + 0.5) / SS
                    if masque_rond and math.hypot(x - w / 2, y - h / 2) > min(w, h) / 2:
                        continue
                    c = f(x, y) or fond
                    if c:
                        acc[0] += c[0]; acc[1] += c[1]; acc[2] += c[2]; acc[3] += 1
            n = SS * SS
            a = acc[3]
            if a:
                ligne += bytes((acc[0] // a, acc[1] // a, acc[2] // a, round(255 * a / n)))
            else:
                ligne += bytes(4)
        lignes.append(bytes(ligne))
    return lignes


def ecrire_png(chemin, w, h, lignes):
    def bloc(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    brut = b"".join(lignes)
    with open(chemin, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                 + bloc(b"IDAT", zlib.compress(brut, 9)) + bloc(b"IEND", b""))


def dimensions_png(chemin):
    with open(chemin, "rb") as fh:
        d = fh.read(24)
    return struct.unpack(">II", d[16:24])


DENSITES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}


def main():
    if not os.path.isdir(RES):
        sys.exit("Dossier %s introuvable : lancer depuis android-app/ après `npx cap add android`." % RES)
    for d, k in DENSITES.items():
        dossier = os.path.join(RES, "mipmap-" + d)
        t = round(48 * k)
        ecrire_png(os.path.join(dossier, "ic_launcher.png"), t, t, rendre(t, t, FOND, t / 2, t / 2, t * 0.40))
        ecrire_png(os.path.join(dossier, "ic_launcher_round.png"), t, t, rendre(t, t, FOND, t / 2, t / 2, t * 0.40, True))
        a = round(108 * k)   # icône adaptative : zone sûre = disque de 66 dp au centre
        ecrire_png(os.path.join(dossier, "ic_launcher_foreground.png"), a, a, rendre(a, a, None, a / 2, a / 2, a * 0.30))
    for racine, _, fichiers in os.walk(RES):   # écran de lancement : fond sombre + ballon
        if os.path.basename(racine).startswith("drawable") and "splash.png" in fichiers:
            p = os.path.join(racine, "splash.png")
            w, h = dimensions_png(p)
            ecrire_png(p, w, h, rendre(w, h, FOND, w / 2, h / 2, min(w, h) * 0.13))
    with open(os.path.join(RES, "values", "ic_launcher_background.xml"), "w", encoding="utf-8") as fh:
        fh.write('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n    <color name="ic_launcher_background">#0B0F17</color>\n</resources>\n')
    print("[OK] icônes et écran de lancement générés")


if __name__ == "__main__":
    main()
