package fr.camelbaggy.football.notifs

import android.content.Context
import java.io.IOException

/** Enregistrement de l'appareil auprès du serveur (hors fil principal). */
object Enregistrement {
    class ErreurServeur(val code: String, message: String) : Exception(message)

    private fun versionAppli(ctx: Context): String? = try {
        ctx.packageManager.getPackageInfo(ctx.packageName, 0).versionName
    } catch (e: Exception) { null }

    /**
     * `POST /appareil` avec le jeton FCM. Appareil déjà connu : l'en-tête d'autorisation rafraîchit son jeton ; 401 (supprimé côté serveur) : identité
     * oubliée puis nouvel enregistrement. Renvoie après avoir gardé identifiant et secret (jamais exposés à la page).
     */
    @Throws(IOException::class, ErreurServeur::class)
    fun envoyerJeton(ctx: Context, s: Stockage, jeton: String) {
        var r = Serveur.appeler("POST", "/appareil", s.enteteAutorisation(), ApiNotifs.corpsEnregistrement(jeton, versionAppli(ctx)))
        if (r.statut == 401) {
            s.oublierIdentite()
            r = Serveur.appeler("POST", "/appareil", null, ApiNotifs.corpsEnregistrement(jeton, versionAppli(ctx)))
        }
        if (r.statut !in 200..201) throw ErreurServeur(ApiNotifs.codeErreur(r.statut), "serveur : HTTP ${r.statut}")
        val id = ApiNotifs.lireIdentite(r.corps) ?: throw ErreurServeur("serveur", "réponse du serveur illisible")
        s.appareilId = id.id
        if (id.secret != null) s.secret = id.secret
        s.jeton = jeton
        if (s.secret == null) throw ErreurServeur("serveur", "secret d'appareil absent de la réponse")
    }
}
