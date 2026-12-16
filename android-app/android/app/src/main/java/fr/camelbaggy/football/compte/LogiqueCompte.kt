package fr.camelbaggy.football.compte

import org.json.JSONException
import org.json.JSONObject

/*
 * Logique PURE du compte (étape 4) : aucune dépendance Android, testée sur la JVM (LogiqueCompteTest).
 * Le plugin natif `Compte` ne transmet au serveur QUE les routes ci-dessous (la page ne choisit jamais l'adresse).
 */
object LogiqueCompte {
    /** Client OAuth « Web » du projet Firebase (public : il identifie l'application auprès de Google, ce n'est pas un secret). */
    const val CLIENT_WEB = "138395357487-v2r73pucvv96dm7fd9ce63dk2stg3nv4.apps.googleusercontent.com"
    const val TAILLE_MAX = 128 * 1024   // = TAILLE_COMPTE_MAX de serveur-notifs/src/compte.js

    /** Routes permises à la page : (méthode, chemin). Rien d'autre ne part vers le serveur avec le jeton d'identité. */
    fun routeAutorisee(methode: String, chemin: String): Boolean = when (chemin) {
        "/compte/donnees" -> methode == "GET" || methode == "PUT"
        "/compte" -> methode == "DELETE"
        else -> false
    }

    /** Contrôle léger avant envoi : objet JSON, version 1, taille bornée. Message d'erreur ou null. */
    fun verifierDonnees(json: String?): String? {
        if (json.isNullOrBlank()) return "données absentes"
        if (json.toByteArray(Charsets.UTF_8).size > TAILLE_MAX) return "données trop volumineuses (128 Ko au plus)"
        return try {
            val o = JSONObject(json)
            if (o.optInt("version", -1) != 1) "version 1 attendue" else if (!o.has("maj")) "horodatage `maj` absent" else null
        } catch (e: JSONException) {
            "données illisibles"
        }
    }

    /** Initiale de l'avatar : première lettre du nom, sinon de l'adresse ; « ? » si rien. */
    fun initiale(nom: String?, email: String?): String {
        val s = (nom?.trim().takeUnless { it.isNullOrEmpty() } ?: email?.trim()).orEmpty()
        val c = s.firstOrNull { it.isLetterOrDigit() } ?: return "?"
        return c.uppercaseChar().toString()
    }

    /** Code d'erreur envoyé à la page selon le statut HTTP du serveur. */
    fun codeErreur(statut: Int): String = when (statut) {
        401 -> "non_authentifie"
        409 -> "conflit"
        413, 422 -> "donnees_invalides"
        503 -> "serveur_occupe"
        else -> "serveur"
    }

    /** Un compte est « lié » seulement si l'appareil connu du serveur et le compte courant sont ceux de la dernière liaison réussie. */
    fun estLie(lieUid: String?, lieAppareil: String?, uid: String?, appareil: String?): Boolean =
        !uid.isNullOrEmpty() && !appareil.isNullOrEmpty() && lieUid == uid && lieAppareil == appareil

    /** Corps JSON de la réponse (objet) ou objet vide si illisible. */
    fun objetOuVide(corps: String): JSONObject = try { JSONObject(corps) } catch (e: JSONException) { JSONObject() }
}
