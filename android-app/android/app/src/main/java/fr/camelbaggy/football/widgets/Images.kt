package fr.camelbaggy.football.widgets

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Logos et drapeaux des widgets : Glance n'accepte que des bitmaps. Téléchargés une fois, réduits (48 px) et posés sur un disque clair
 * (les logos sombres restent visibles sur le fond de la page), gardés en cache disque borné (6 Mo, les plus anciens supprimés d'abord).
 */
object Images {
    private const val TAILLE = 48
    private const val LIMITE_CACHE = 6L * 1024 * 1024
    private const val MAX_OCTETS = 600_000

    fun urlEquipe(e: Equipe): String? {
        e.logo?.takeIf { it.startsWith("https://") }?.let { return it }
        // Drapeaux d'époque (« h-urs ») : pas de fichier flagcdn, pas d'image plutôt qu'un faux drapeau
        return e.drapeau?.takeIf { Regex("^[a-z]{2}(-[a-z]{3})?$").matches(it) }?.let { "https://flagcdn.com/w80/$it.png" }
    }

    private fun dossier(c: Context) = File(c.cacheDir, "logos").also { it.mkdirs() }

    private fun nomFichier(url: String): String =
        MessageDigest.getInstance("SHA-1").digest(url.toByteArray()).joinToString("") { "%02x".format(it) } + ".png"

    /** Image en cache seulement (aucun réseau). */
    fun enCache(c: Context, url: String): Bitmap? = try {
        File(dossier(c), nomFichier(url)).takeIf { it.exists() }?.let { BitmapFactory.decodeFile(it.path) }
    } catch (e: Exception) {
        null
    }

    /** Image du cache, sinon téléchargée (délai court). Échec = null (la ligne s'affiche sans image). */
    fun charger(c: Context, url: String): Bitmap? {
        enCache(c, url)?.let { return it }
        return try {
            val cx = URL(url).openConnection() as HttpURLConnection
            cx.connectTimeout = 4_000
            cx.readTimeout = 4_000
            val octets = try {
                if (cx.responseCode != 200) return null
                cx.inputStream.use { Donnees.lireBorne(it, MAX_OCTETS) }
            } finally {
                cx.disconnect()
            }
            val bmp = reduire(octets) ?: return null
            File(dossier(c), nomFichier(url)).outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
            nettoyer(c)
            bmp
        } catch (e: Exception) {
            null
        }
    }

    private fun reduire(octets: ByteArray): Bitmap? {
        val bornes = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(octets, 0, octets.size, bornes)
        if (bornes.outWidth <= 0 || bornes.outHeight <= 0) return null
        val opts = BitmapFactory.Options().apply { inSampleSize = maxOf(1, maxOf(bornes.outWidth, bornes.outHeight) / (TAILLE * 2)) }
        val src = BitmapFactory.decodeByteArray(octets, 0, octets.size, opts) ?: return null
        val sortie = Bitmap.createBitmap(TAILLE, TAILLE, Bitmap.Config.ARGB_8888)
        val cv = Canvas(sortie)
        val p = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        p.color = Color.parseColor("#F1F5F9")
        cv.drawCircle(TAILLE / 2f, TAILLE / 2f, TAILLE / 2f, p)
        val marge = TAILLE * 0.12f
        val zone = TAILLE - 2 * marge
        val echelle = minOf(zone / src.width, zone / src.height)
        val w = src.width * echelle
        val h = src.height * echelle
        val dst = android.graphics.RectF((TAILLE - w) / 2, (TAILLE - h) / 2, (TAILLE + w) / 2, (TAILLE + h) / 2)
        cv.drawBitmap(src, null, dst, p)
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
