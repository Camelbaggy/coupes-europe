package fr.camelbaggy.football.notifs

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.getcapacitor.JSObject
import com.getcapacitor.PermissionState
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.getcapacitor.annotation.Permission
import com.getcapacitor.annotation.PermissionCallback
import com.google.firebase.messaging.FirebaseMessaging
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.Executors

/**
 * Pont page -> notifications (étape 3b). La page n'appelle JAMAIS le serveur : c'est ce plugin qui le fait (aucun CORS), et le secret d'appareil reste ici.
 * Méthodes : etat(), activer(), desactiver(), lireReglages(), enregistrerReglages({json}). Erreurs : `reject(message, code)` avec code =
 * permission_refusee | reseau | non_authentifie | reglages_invalides | capacite_atteinte | serveur | firebase | inactif.
 * La permission POST_NOTIFICATIONS (Android 13+) n'est demandée que dans activer(), jamais au lancement.
 */
@CapacitorPlugin(
    name = "Notifs",
    permissions = [Permission(strings = [Manifest.permission.POST_NOTIFICATIONS], alias = "notifications")],
)
class NotifsPlugin : Plugin() {
    private val executeur = Executors.newSingleThreadExecutor()
    private fun stock() = Stockage(context)

    private fun permission(): String {
        if (!NotificationManagerCompat.from(context).areNotificationsEnabled()) {
            return if (Build.VERSION.SDK_INT >= 33 && !stock().permissionDemandee) "a_demander" else "refusee"
        }
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return if (stock().permissionDemandee) "refusee" else "a_demander"
        return "accordee"
    }

    private fun etatJs(): JSObject {
        val s = stock()
        return JSObject()
            .put("disponible", true)
            .put("actif", s.actif && s.appareilId != null && permission() == "accordee")
            .put("enregistre", s.appareilId != null)
            .put("permission", permission())
    }

    private fun echec(call: PluginCall, code: String, message: String) = call.reject(message, code)

    private fun traiter(call: PluginCall, corps: () -> Unit) {
        executeur.execute {
            try {
                corps()
            } catch (e: IOException) {
                echec(call, "reseau", "Serveur injoignable : vérifiez la connexion")
            } catch (e: Enregistrement.ErreurServeur) {
                echec(call, e.code, e.message ?: "Erreur du serveur")
            } catch (e: Exception) {
                echec(call, "serveur", "Erreur inattendue")
            }
        }
    }

    /**
     * Appelée par la page à son démarrage (une fois `window.ouvrirLien` définie) : la page est prête à recevoir les liens directement ;
     * renvoie le lien posé avant (notification touchée appli fermée), une seule fois.
     */
    @PluginMethod
    fun lienEnAttente(call: PluginCall) {
        LienEnAttente.pageProte = true
        val l = LienEnAttente.prendre()
        val vue = bridge?.webView
        if (l == null || vue == null) { call.resolve(JSObject().put("lien", l)); return }
        vue.post {
            // Lien d'une AUTRE page publiée (cyclisme) : la charger ; la page qui demande ne reçoit rien
            if (Liens.memePage(vue.url, l)) call.resolve(JSObject().put("lien", l))
            else { vue.loadUrl(l); call.resolve(JSObject().put("lien", null as String?)) }
        }
    }

    @PluginMethod
    fun etat(call: PluginCall) = call.resolve(etatJs())

    @PluginMethod
    fun activer(call: PluginCall) {
        if (Build.VERSION.SDK_INT >= 33 && getPermissionState("notifications") != PermissionState.GRANTED) {
            stock().permissionDemandee = true
            requestPermissionForAlias("notifications", call, "apresPermission")
        } else {
            enregistrer(call)
        }
    }

    @PermissionCallback
    private fun apresPermission(call: PluginCall) {
        if (permission() != "accordee") echec(call, "permission_refusee", "Permission de notification refusée : autorisez-la dans les réglages d'Android")
        else enregistrer(call)
    }

    private fun enregistrer(call: PluginCall) {
        if (permission() != "accordee") {
            echec(call, "permission_refusee", "Notifications bloquées : autorisez-les dans les réglages d'Android")
            return
        }
        Canaux.creer(context)
        FirebaseMessaging.getInstance().token.addOnCompleteListener { t ->
            val jeton = t.result
            if (!t.isSuccessful || jeton.isNullOrEmpty()) {
                echec(call, "firebase", "Jeton de notification indisponible (Google Play Services ?)")
                return@addOnCompleteListener
            }
            traiter(call) {
                val s = stock()
                Enregistrement.envoyerJeton(context, s, jeton)
                s.actif = true
                call.resolve(etatJs())
            }
        }
    }

    @PluginMethod
    fun desactiver(call: PluginCall) = traiter(call) {
        val s = stock()
        val auth = s.enteteAutorisation()
        if (auth != null) {
            val r = Serveur.appeler("DELETE", "/appareil", auth, null)
            if (r.statut !in 200..204 && r.statut != 401) throw Enregistrement.ErreurServeur(ApiNotifs.codeErreur(r.statut), "serveur : HTTP ${r.statut}")
        }
        s.oublierIdentite()
        s.actif = false
        try { FirebaseMessaging.getInstance().deleteToken() } catch (e: Exception) { /* sans effet : le serveur a supprimé l'appareil */ }
        call.resolve(etatJs())
    }

    /** Réglages du serveur si l'appareil est enregistré (copie locale mise à jour), sinon la dernière copie locale (ou null). */
    @PluginMethod
    fun lireReglages(call: PluginCall) = traiter(call) {
        val s = stock()
        val res = JSObject()
        val auth = s.enteteAutorisation()
        if (auth != null && s.actif) {
            val r = Serveur.appeler("GET", "/reglages", auth, null)
            if (r.statut == 401) { s.oublierIdentite(); s.actif = false; throw Enregistrement.ErreurServeur("non_authentifie", "Appareil inconnu du serveur : réactivez les notifications") }
            if (r.statut != 200) throw Enregistrement.ErreurServeur(ApiNotifs.codeErreur(r.statut), "serveur : HTTP ${r.statut}")
            val o = JSONObject(r.corps)
            if (o.optBoolean("enregistre")) s.reglages = o.getJSONObject("reglages").toString()
            res.put("enregistre", o.optBoolean("enregistre"))
            res.put("reglages", if (o.optBoolean("enregistre")) JSObject(o.getJSONObject("reglages").toString()) else null)
            res.put("competitions_suivies", o.optJSONArray("competitions_suivies"))
        } else {
            val local = s.reglages
            res.put("enregistre", false)
            res.put("reglages", if (local != null) JSObject(local) else null)
        }
        call.resolve(res)
    }

    /** `{json: "<document de réglages v1>"}` : gardé localement, puis envoyé (PUT) si les notifications sont actives. */
    @PluginMethod
    fun enregistrerReglages(call: PluginCall) {
        val json = call.getString("json")
        val probleme = ApiNotifs.verifierReglages(json)
        if (probleme != null) { echec(call, "reglages_invalides", probleme); return }
        traiter(call) {
            val s = stock()
            s.reglages = json
            val auth = s.enteteAutorisation()
            if (auth == null || !s.actif) { call.resolve(JSObject().put("enregistre", false)); return@traiter }
            val r = Serveur.appeler("PUT", "/reglages", auth, json)
            if (r.statut == 401) { s.oublierIdentite(); s.actif = false; throw Enregistrement.ErreurServeur("non_authentifie", "Appareil inconnu du serveur : réactivez les notifications") }
            if (r.statut != 200) {
                val d = ApiNotifs.detailsErreur(r.corps)
                throw Enregistrement.ErreurServeur(ApiNotifs.codeErreur(r.statut), if (d.isNotEmpty()) "Réglages refusés : $d" else "serveur : HTTP ${r.statut}")
            }
            val o = JSONObject(r.corps)
            call.resolve(JSObject().put("enregistre", true).put("competitions_suivies", o.optJSONArray("competitions_suivies")))
        }
    }
}
