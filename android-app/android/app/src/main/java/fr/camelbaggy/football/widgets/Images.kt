package fr.camelbaggy.football.widgets

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffColorFilter
import android.graphics.RectF
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** Image à afficher : adresse + traitement appliqué au bitmap (« inverse », « halo », « detour » ; null = tel quel). */
data class ImageRef(val url: String, val variante: String? = null) {
    val cle: String get() = if (variante == null) url else "$url|$variante"
}

/**
 * Traitements de pixels (ARGB non prémultiplié), miroirs des règles de la page (index.html : classes `logo-inverse`, `detourerLogo`).
 * Logique pure, testée sur la JVM.
 */
object Pixels {
    private fun borne(v: Double): Int = Math.round(v).toInt().coerceIn(0, 255)
    private fun argb(a: Int, r: Int, g: Int, b: Int): Int = (a shl 24) or (r shl 16) or (g shl 8) or b

    /** `filter: invert(1) hue-rotate(180deg)` : luminosité inversée, teinte gardée ; l'opacité ne change pas. */
    fun inverser(argb: Int): Int {
        val r = 255.0 - ((argb shr 16) and 255)
        val g = 255.0 - ((argb shr 8) and 255)
        val b = 255.0 - (argb and 255)
        return argb((argb ushr 24) and 255, borne(-0.574 * r + 1.43 * g + 0.144 * b), borne(0.426 * r + 0.43 * g + 0.144 * b), borne(0.426 * r + 1.43 * g - 0.856 * b))
    }

    /** `detourerLogo` : blanc -> transparent (bords adoucis), texte bleu marine / gris sombre -> clair. Pour le logo FIFA, un PNG sur fond blanc. */
    fun detourer(argb: Int): Int {
        val a = (argb ushr 24) and 255
        val r = (argb shr 16) and 255
        val g = (argb shr 8) and 255
        val b = argb and 255
        val mn = minOf(r, g, b)
        val mx = maxOf(r, g, b)
        return when {
            mn > 200 -> argb(minOf(a, minOf(255, Math.round((255 - mn) * 255 / 55.0).toInt())), r, g, b)
            mx < 110 && mx - mn < 70 -> argb(a, 226, 232, 240)
            else -> argb
        }
    }
}

/**
 * Logos et drapeaux des widgets : Glance n'accepte que des bitmaps. Téléchargés une fois, réduits (64 px), SANS fond (le logo est posé tel quel sur
 * le fond sombre ; les logos illisibles sur fond noir arrivent déjà en variante sombre dans l'agenda, `inverse` / `halo` s'appliquent ici comme
 * dans la page), gardés en cache disque borné (8 Mo, les plus anciens supprimés d'abord).
 */
object Images {
    private const val TAILLE = 64
    private const val LIMITE_CACHE = 8L * 1024 * 1024
    private const val MAX_OCTETS = 800_000
    private const val VERSION_CACHE = "v2"   // v1 : logos posés sur un disque clair
    private const val UA = "football-android-widgets/1.0 (application personnelle)"
    private val RE_DRAPEAU = Regex("^[a-z]{2}(-[a-z]{3})?$")

    private fun drapeau(code: String?): ImageRef? =
        // Drapeaux d'époque (« h-urs ») : pas de fichier flagcdn, pas d'image plutôt qu'un faux drapeau
        code?.takeIf { RE_DRAPEAU.matches(it) }?.let { ImageRef("https://flagcdn.com/w80/$it.png") }

    fun refDrapeau(code: String?): ImageRef? = drapeau(code)

    /** Sélection : son drapeau ; club : son LOGO (jamais un drapeau). Sans image connue : null. */
    fun refEquipe(e: Equipe): ImageRef? {
        val logo = e.logo?.takeIf { it.startsWith("https://") }?.let { ImageRef(it, e.variante) }
        return if (e.selection) drapeau(e.drapeau) ?: logo else logo
    }

    /** Compétition : son logo, sinon le drapeau de son pays si c'est une compétition nationale. */
    fun refCompetition(c: CompAgenda?): ImageRef? {
        if (c == null) return null
        c.logo?.let { return ImageRef(it, c.variante) }
        return drapeau(c.drapeau)
    }

    private fun dossier(c: Context) = File(c.cacheDir, "logos").also { it.mkdirs() }

    private fun nomFichier(r: ImageRef): String =
        MessageDigest.getInstance("SHA-1").digest("$VERSION_CACHE|${r.cle}".toByteArray()).joinToString("") { "%02x".format(it) } + ".png"

    /** Image en cache seulement (aucun réseau). */
    fun enCache(c: Context, r: ImageRef): Bitmap? = try {
        File(dossier(c), nomFichier(r)).takeIf { it.exists() }?.let { BitmapFactory.decodeFile(it.path) }
    } catch (e: Exception) {
        null
    }

    /** Image du cache, sinon téléchargée (délai court). Échec = null (la ligne s'affiche sans image). */
    fun charger(c: Context, r: ImageRef): Bitmap? {
        enCache(c, r)?.let { return it }
        return try {
            val cx = URL(r.url).openConnection() as HttpURLConnection
            cx.connectTimeout = 4_000
            cx.readTimeout = 4_000
            cx.setRequestProperty("User-Agent", UA)
            val octets = try {
                if (cx.responseCode != 200) return null
                cx.inputStream.use { Donnees.lireBorne(it, MAX_OCTETS) }
            } finally {
                cx.disconnect()
            }
            val bmp = reduire(octets, r.variante) ?: return null
            File(dossier(c), nomFichier(r)).outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
            nettoyer(c)
            bmp
        } catch (e: Exception) {
            null
        }
    }

    /** Charge en parallèle (8 fils) les images demandées, dans la limite de `budgetMs` ; une image manquante reste absente (reprise au passage suivant). */
    fun chargerTout(c: Context, refs: Collection<ImageRef>, budgetMs: Long = 12_000): Map<String, Bitmap> {
        val res = HashMap<String, Bitmap>()
        val aTelecharger = ArrayList<ImageRef>()
        for (r in refs.distinctBy { it.cle }) {
            val b = enCache(c, r)
            if (b != null) res[r.cle] = b else aTelecharger.add(r)
        }
        if (aTelecharger.isEmpty()) return res
        val pool = Executors.newFixedThreadPool(8)
        try {
            val futurs = aTelecharger.map { r -> r to pool.submit(Callable { charger(c, r) }) }
            val fin = System.currentTimeMillis() + budgetMs
            for ((r, f) in futurs) {
                try {
                    f.get(maxOf(1L, fin - System.currentTimeMillis()), TimeUnit.MILLISECONDS)?.let { res[r.cle] = it }
                } catch (e: Exception) {
                    f.cancel(true)
                }
            }
        } finally {
            pool.shutdownNow()
        }
        return res
    }

    private fun reduire(octets: ByteArray, variante: String?): Bitmap? {
        val bornes = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(octets, 0, octets.size, bornes)
        if (bornes.outWidth <= 0 || bornes.outHeight <= 0) return null
        val opts = BitmapFactory.Options().apply { inSampleSize = maxOf(1, maxOf(bornes.outWidth, bornes.outHeight) / (TAILLE * 2)) }
        val src = BitmapFactory.decodeByteArray(octets, 0, octets.size, opts) ?: return null
        val sortie = Bitmap.createBitmap(TAILLE, TAILLE, Bitmap.Config.ARGB_8888)   // transparent : aucun fond
        val marge = if (variante == "halo") 5f else 1f
        val zone = TAILLE - 2 * marge
        val echelle = minOf(zone / src.width, zone / src.height)
        val w = src.width * echelle
        val h = src.height * echelle
        val dst = RectF((TAILLE - w) / 2, (TAILLE - h) / 2, (TAILLE + w) / 2, (TAILLE + h) / 2)
        val p = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        val cv = Canvas(sortie)
        cv.drawBitmap(src, null, dst, p)
        when (variante) {
            "detour" -> transformer(sortie, Pixels::detourer)
            "inverse" -> transformer(sortie, Pixels::inverser)
            "halo" -> return halo(sortie)
        }
        return sortie
    }

    private fun transformer(b: Bitmap, f: (Int) -> Int) {
        val px = IntArray(b.width * b.height)
        b.getPixels(px, 0, b.width, 0, 0, b.width, b.height)
        for (i in px.indices) px[i] = f(px[i])
        b.setPixels(px, 0, b.width, 0, 0, b.width, b.height)
    }

    /** Liseré clair autour du logo (page : `drop-shadow(0 0 1px blanc) drop-shadow(0 0 2px blanc 45 %)`) : silhouette blanche décalée de 1 à 2 px. */
    private fun halo(b: Bitmap): Bitmap {
        val sortie = Bitmap.createBitmap(b.width, b.height, Bitmap.Config.ARGB_8888)
        val cv = Canvas(sortie)
        val blanc = Paint(Paint.ANTI_ALIAS_FLAG).apply { colorFilter = PorterDuffColorFilter(Color.WHITE, PorterDuff.Mode.SRC_IN) }
        val decalages = listOf(-1f to 0f, 1f to 0f, 0f to -1f, 0f to 1f, -1f to -1f, 1f to 1f, -1f to 1f, 1f to -1f)
        for ((dx, dy) in decalages) cv.drawBitmap(b, dx * 1.5f, dy * 1.5f, blanc)
        cv.drawBitmap(b, 0f, 0f, null)
        return sortie
    }

    private fun nettoyer(c: Context) {
        val fichiers = dossier(c).listFiles() ?: return
        var total = fichiers.sumOf { it.length() }
        if (total <= LIMITE_CACHE) return
        for (f in fichiers.sortedBy { it.lastModified() }) {
            if (total <= LIMITE_CACHE * 3 / 4) break
            total -= f.length()
            f.delete()
        }
    }
}
