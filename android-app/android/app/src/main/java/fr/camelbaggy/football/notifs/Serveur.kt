package fr.camelbaggy.football.notifs

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/**
 * Client HTTP du serveur de notifications (Worker Cloudflare). Le natif fait les requêtes : pas de CORS, aucun en-tête Origin
 * (le serveur l'accepte : il ne refuse que une origine présente et différente). À appeler HORS du fil principal.
 */
object Serveur {
    data class Reponse(val statut: Int, val corps: String)

    /** Lève IOException (réseau, délai) ; un statut HTTP d'erreur est une Reponse normale. */
    @Throws(IOException::class)
    fun appeler(methode: String, chemin: String, autorisation: String?, corps: String?, entetes: Map<String, String> = emptyMap()): Reponse {
        val c = URL(ApiNotifs.BASE + chemin).openConnection() as HttpURLConnection
        try {
            c.requestMethod = methode
            c.connectTimeout = 15_000
            c.readTimeout = 20_000
            c.setRequestProperty("Accept", "application/json")
            if (autorisation != null) c.setRequestProperty("Authorization", autorisation)
            for ((k, v) in entetes) c.setRequestProperty(k, v)
            if (corps != null) {
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                c.outputStream.use { it.write(corps.toByteArray(Charsets.UTF_8)) }
            }
            val statut = c.responseCode
            val flux = if (statut >= 400) c.errorStream else c.inputStream
            val texte = flux?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
            return Reponse(statut, texte)
        } finally {
            c.disconnect()
        }
    }
}
