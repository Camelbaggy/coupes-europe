package fr.camelbaggy.football.compte

import android.os.CancellationSignal
import androidx.credentials.ClearCredentialStateRequest
import androidx.credentials.CredentialManager
import androidx.credentials.CredentialManagerCallback
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.GetCredentialResponse
import androidx.credentials.exceptions.ClearCredentialException
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.google.android.gms.tasks.Tasks
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import com.google.android.libraries.identity.googleid.GoogleIdTokenParsingException
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.GoogleAuthProvider
import fr.camelbaggy.football.notifs.Serveur
import fr.camelbaggy.football.notifs.Stockage
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.Executors

/**
 * Connexion Google (étape 4). Credential Manager (« Se connecter avec Google ») donne un jeton Google, Firebase Auth l'échange contre une session
 * persistante dont le SDK rafraîchit lui-même le jeton d'identité. La page n'appelle JAMAIS le serveur ni ne voit le jeton : ce plugin fait les requêtes
 * (routes de `LogiqueCompte.routeAutorisee` seulement). Méthodes : etat(), connecter(), deconnecter(), jeton(), lier(), lireDonnees(), ecrireDonnees({json}),
 * supprimerDonnees(). Erreurs : `reject(message, code)` avec code = annule | aucun_compte | google | firebase | reseau | non_authentifie | conflit |
 * donnees_invalides | serveur_occupe | serveur | non_connecte | non_enregistre.
 */
@CapacitorPlugin(name = "Compte")
class ComptePlugin : Plugin() {
    private val executeur = Executors.newSingleThreadExecutor()
    private fun stock() = Stockage(context)
    private fun auth(): FirebaseAuth? = try { FirebaseAuth.getInstance() } catch (e: Exception) { null }

    private class Echec(val code: String, message: String) : Exception(message)

    private fun etatJs(): JSObject {
        val u = auth()?.currentUser
        val s = stock()
        val o = JSObject().put("disponible", auth() != null).put("connecte", u != null)
        if (u != null) {
            o.put("uid", u.uid).put("email", u.email).put("nom", u.displayName)
                .put("initiale", LogiqueCompte.initiale(u.displayName, u.email))
                .put("lie", LogiqueCompte.estLie(s.compteLieUid, s.compteLieAppareil, u.uid, s.appareilId))
                .put("appareil_enregistre", s.appareilId != null)
        }
        return o
    }

    private fun traiter(call: PluginCall, corps: () -> Unit) {
        executeur.execute {
            try {
                corps()
            } catch (e: Echec) {
                call.reject(e.message ?: "Erreur", e.code)
            } catch (e: IOException) {
                call.reject("Serveur injoignable : vérifiez la connexion", "reseau")
            } catch (e: Exception) {
                call.reject("Erreur inattendue", "serveur")
            }
        }
    }

    /** Jeton d'identité Firebase (le SDK le renouvelle s'il est périmé) ; à appeler HORS du fil principal. */
    private fun jetonIdentite(force: Boolean): String {
        val u = auth()?.currentUser ?: throw Echec("non_connecte", "Aucun compte connecté")
        try {
            val r = Tasks.await(u.getIdToken(force))
            return r.token ?: throw Echec("firebase", "Jeton d'identité indisponible")
        } catch (e: Echec) {
            throw e
        } catch (e: Exception) {
            val c = e.cause ?: e
            if (c is IOException || c.javaClass.simpleName.contains("Network", ignoreCase = true)) throw IOException("réseau")
            throw Echec("firebase", "Session expirée : reconnectez-vous")
        }
    }

    @PluginMethod
    fun etat(call: PluginCall) = call.resolve(etatJs())

    @PluginMethod
    fun connecter(call: PluginCall) {
        val a = activity
        val fa = auth()
        if (a == null || fa == null) { call.reject("Connexion Google indisponible sur cet appareil", "google"); return }
        val requete = GetCredentialRequest.Builder().addCredentialOption(GetSignInWithGoogleOption.Builder(LogiqueCompte.CLIENT_WEB).build()).build()
        CredentialManager.create(a).getCredentialAsync(a, requete, CancellationSignal(), executeur,
            object : CredentialManagerCallback<GetCredentialResponse, GetCredentialException> {
                override fun onResult(result: GetCredentialResponse) {
                    val c = result.credential
                    val jetonGoogle = try {
                        if (c is CustomCredential && c.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL) GoogleIdTokenCredential.createFrom(c.data).idToken else null
                    } catch (e: GoogleIdTokenParsingException) { null }
                    if (jetonGoogle == null) { call.reject("Réponse de Google illisible", "google"); return }
                    fa.signInWithCredential(GoogleAuthProvider.getCredential(jetonGoogle, null))
                        .addOnSuccessListener { call.resolve(etatJs()) }
                        .addOnFailureListener { call.reject("Connexion refusée par Firebase", "firebase") }
                }

                override fun onError(e: GetCredentialException) {
                    when (e) {
                        is GetCredentialCancellationException -> call.reject("Connexion annulée", "annule")
                        is NoCredentialException -> call.reject("Aucun compte Google sur cet appareil", "aucun_compte")
                        else -> call.reject("Connexion Google impossible", "google")
                    }
                }
            })
    }

    /** Déconnexion : l'appareil est délié du compte (au mieux, sans attendre le réseau), session Firebase fermée, identifiants Credential Manager effacés. */
    @PluginMethod
    fun deconnecter(call: PluginCall) = traiter(call) {
        val s = stock()
        val entete = s.enteteAutorisation()
        if (entete != null && s.compteLieUid != null) {
            try { Serveur.appeler("POST", "/compte/delier", entete, null) } catch (e: IOException) { /* hors ligne : la liaison côté serveur disparaîtra à la suppression du compte ou au prochain lien */ }
        }
        s.compteLieUid = null; s.compteLieAppareil = null
        auth()?.signOut()
        val a = activity
        if (a != null) {
            try {
                CredentialManager.create(a).clearCredentialStateAsync(ClearCredentialStateRequest(), CancellationSignal(), executeur,
                    object : CredentialManagerCallback<Void?, ClearCredentialException> {
                        override fun onResult(result: Void?) {}
                        override fun onError(e: ClearCredentialException) {}
                    })
            } catch (e: Exception) { /* sans effet : la session Firebase est déjà fermée */ }
        }
        call.resolve(etatJs())
    }

    @PluginMethod
    fun jeton(call: PluginCall) {
        val force = call.getBoolean("force", false) == true
        traiter(call) { call.resolve(JSObject().put("jeton", jetonIdentite(force))) }
    }

    /** Lie l'appareil courant au compte (en-têtes Appareil ET jeton Firebase). Sans notifications activées il n'y a pas d'appareil : `non_enregistre`. */
    @PluginMethod
    fun lier(call: PluginCall) = traiter(call) {
        val s = stock()
        val entete = s.enteteAutorisation() ?: throw Echec("non_enregistre", "Activez d'abord les notifications")
        val u = auth()?.currentUser ?: throw Echec("non_connecte", "Aucun compte connecté")
        var r = Serveur.appeler("POST", "/compte/lier", entete, null, mapOf("X-Jeton-Compte" to "Bearer " + jetonIdentite(false)))
        if (r.statut == 401) r = Serveur.appeler("POST", "/compte/lier", entete, null, mapOf("X-Jeton-Compte" to "Bearer " + jetonIdentite(true)))
        if (r.statut == 401) { s.oublierIdentite(); s.actif = false; throw Echec("non_authentifie", "Appareil inconnu du serveur : réactivez les notifications") }
        if (r.statut != 200) throw Echec(LogiqueCompte.codeErreur(r.statut), "serveur : HTTP ${r.statut}")
        s.compteLieUid = u.uid; s.compteLieAppareil = s.appareilId
        val o = LogiqueCompte.objetOuVide(r.corps)
        call.resolve(JSObject().put("lie", true).put("reglages_appliques", o.optBoolean("reglages_appliques")))
    }

    /** Appel d'une route de compte avec le jeton d'identité (un seul nouvel essai avec un jeton renouvelé si le serveur répond 401). */
    private fun appelerCompte(methode: String, chemin: String, corps: String?): Serveur.Reponse {
        if (!LogiqueCompte.routeAutorisee(methode, chemin)) throw Echec("serveur", "route refusée")
        var r = Serveur.appeler(methode, chemin, "Bearer " + jetonIdentite(false), corps)
        if (r.statut == 401) r = Serveur.appeler(methode, chemin, "Bearer " + jetonIdentite(true), corps)
        return r
    }

    /** `{existe, email, maj, donnees}` du serveur. */
    @PluginMethod
    fun lireDonnees(call: PluginCall) = traiter(call) {
        val r = appelerCompte("GET", "/compte/donnees", null)
        if (r.statut != 200) throw Echec(LogiqueCompte.codeErreur(r.statut), "serveur : HTTP ${r.statut}")
        call.resolve(JSObject(r.corps))
    }

    /** `{json: "<données du compte>"}` ; 409 (compte plus récent) = rejet `conflit` avec `donnees` du serveur dans `data`. */
    @PluginMethod
    fun ecrireDonnees(call: PluginCall) {
        val json = call.getString("json")
        val probleme = LogiqueCompte.verifierDonnees(json)
        if (probleme != null) { call.reject(probleme, "donnees_invalides"); return }
        traiter(call) {
            val r = appelerCompte("PUT", "/compte/donnees", json)
            if (r.statut == 409) {
                val o = LogiqueCompte.objetOuVide(r.corps)
                call.reject("Le compte contient une version plus récente", "conflit", JSObject().put("maj", o.optLong("maj")).put("donnees", o.optJSONObject("donnees") ?: JSONObject()))
                return@traiter
            }
            if (r.statut != 200) {
                val d = fr.camelbaggy.football.notifs.ApiNotifs.detailsErreur(r.corps)
                throw Echec(LogiqueCompte.codeErreur(r.statut), if (d.isNotEmpty()) "Données refusées : $d" else "serveur : HTTP ${r.statut}")
            }
            call.resolve(JSObject(r.corps))
        }
    }

    /** Supprime les données du compte sur le serveur (les appareils sont déliés ; la session Google reste ouverte). */
    @PluginMethod
    fun supprimerDonnees(call: PluginCall) = traiter(call) {
        val r = appelerCompte("DELETE", "/compte", null)
        if (r.statut != 200) throw Echec(LogiqueCompte.codeErreur(r.statut), "serveur : HTTP ${r.statut}")
        val s = stock(); s.compteLieUid = null; s.compteLieAppareil = null
        call.resolve(JSObject(r.corps))
    }
}
