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
     * Après une mise à jour de l'APK, le jeton FCM ne change pas forcément : un appareil déjà enregistré réannonce sa version (dont les canaux
     * connus) une fois. Sans effet si les notifications sont inactives ou la version déjà annoncée ; échec = réessayé au lancement suivant.
     */
    fun reannoncerSiNouvelleVersion(ctx: Context) {
        val s = Stockage(ctx)
        val jeton = s.jeton ?: return
        if (!s.actif || s.appareilId == null || s.versionAnnoncee == ApiNotifs.versionAnnoncee(versionAppli(ctx))) return
        Thread { try { envoyerJeton(ctx, Stockage(ctx), jeton) } catch (e: Exception) { /* au prochain lancement */ } }.start()
    }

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
        s.versionAnnoncee = ApiNotifs.versionAnnoncee(versionAppli(ctx))
        if (s.secret == null) throw ErreurServeur("serveur", "secret d'appareil absent de la réponse")
    }
}
