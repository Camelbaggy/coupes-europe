package fr.camelbaggy.football.notifs

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/*
 * Logique PURE des notifications (étape 3b) : aucune dépendance Android, testée sur la JVM (LogiqueTest).
 * Le serveur (serveur-notifs/, Worker Cloudflare) valide lui-même les réglages ; ici on ne vérifie que ce qui évite un aller-retour inutile
 * ou un abus (taille, forme générale) et on construit les en-têtes / corps de requête.
 */

object Liens {
    /** Seules pages ouvertes depuis une notification ou un widget : les deux pages publiées (même règle que MainActivity pour les widgets). */
    const val BASE_PAGE = "https://camelbaggy.github.io/coupes-europe/"
    const val BASE_VELO = "https://camelbaggy.github.io/courses-cyclistes/"
    private val BASES = listOf(BASE_PAGE, BASE_VELO)

    /**
     * Vrai pour une adresse de NOS pages seulement : la base exacte, « index.html » au plus comme chemin (donc aucune remontée « .. »), puis la requête
     * ou l'ancre ; jamais d'espace ni de contre-oblique.
     */
    fun autorise(url: String?): Boolean {
        if (url.isNullOrEmpty() || url.length > 2048) return false
        val base = BASES.firstOrNull { url.startsWith(it) } ?: return false
        val reste = url.removePrefix(base).removePrefix("index.html")
        if (reste.isNotEmpty() && reste[0] != '?' && reste[0] != '#') return false
        return url.none { it.isWhitespace() || it == '\\' || it.isISOControl() }
    }

    /** Les deux adresses sont-elles sur la même page publiée ? Sinon il faut la charger (`ouvrirLien` n'applique que des adresses de sa page). */
    fun memePage(courante: String?, cible: String): Boolean = BASES.any { cible.startsWith(it) && courante?.startsWith(it) == true }

    /** Adresse à ouvrir pour un message FCM (`data.lien` posé par le serveur) ; null si absente ou refusée. */
    fun depuisData(data: Map<String, String>?): String? = data?.get("lien")?.takeIf { autorise(it) }
}

/**
 * Lien de notification / widget à appliquer par la PAGE (sans recharger : un `loadUrl` concurrent du chargement initial de Capacitor était écrasé et
 * l'appli restait sur l'accueil). Logique pure : `MainActivity` pose le lien, la page le prend (`NotifsPlugin.lienEnAttente`, au démarrage) ou le
 * reçoit directement par `window.ouvrirLien` quand elle est prête.
 */
object LienEnAttente {
    private var lien: String? = null
    @Volatile var pageProte: Boolean = false

    @Synchronized fun poser(url: String?) { if (Liens.autorise(url)) lien = url }

    /** Rend le lien en attente et l'efface (null s'il n'y en a pas). */
    @Synchronized fun prendre(): String? { val l = lien; lien = null; return l }

    /** Script à évaluer dans la page : renvoie `true` si `ouvrirLien` existe et a été appelée, sinon `false`. L'adresse est encodée en chaîne JSON. */
    fun script(url: String): String =
        "(function(){try{if(typeof window.ouvrirLien!=='function')return false;window.ouvrirLien(" + org.json.JSONObject.quote(url) + ");return true;}catch(e){return false;}})()"

    /** Résultat d'`evaluateJavascript` : `true` = la page a pris le lien ; `false` = page chargée sans `ouvrirLien` (ancienne page) ; autre = pas de page. */
    fun appliquee(resultat: String?): Boolean = resultat == "true"
    fun anciennePage(resultat: String?): Boolean = resultat == "false"
}

object ApiNotifs {
    const val BASE = "https://football-notifs.omniscore.workers.dev"
    const val TAILLE_REGLAGES_MAX = 64 * 1024   // = TAILLE_MAX de serveur-notifs/src/reglages.js
    const val VERSION_REGLAGES = 2

    fun enteteAppareil(id: String, secret: String) = "Appareil $id.$secret"

    /**
     * Suffixe de `version_appli` : cet APK connaît le canal `cyclisme_resultats` (serveur : cron.js, CANAL_CYCLISME). Un serveur antérieur le
     * garde comme une version ordinaire ; un APK sans suffixe ne reçoit jamais ce canal.
     */
    const val CAPACITES = "+c2"

    fun versionAnnoncee(versionAppli: String?): String = (versionAppli ?: "").take(32 - CAPACITES.length) + CAPACITES

    /** Corps de `POST /appareil` : seuls champs permis par le serveur (jeton_fcm, plateforme, version_appli). */
    fun corpsEnregistrement(jeton: String, versionAppli: String?): String {
        val o = JSONObject().put("jeton_fcm", jeton).put("plateforme", "android")
        o.put("version_appli", versionAnnoncee(versionAppli))
        return o.toString()
    }

    /** Résultat de `POST /appareil` : identifiant, et secret seulement à l'enregistrement. */
    data class Identite(val id: String, val secret: String?)

    fun lireIdentite(corps: String): Identite? = try {
        val o = JSONObject(corps)
        val id = o.optString("appareil_id", "")
        if (id.isEmpty()) null else Identite(id, o.optString("secret", "").ifEmpty { null })
    } catch (e: JSONException) {
        null
    }

    /** Contrôle léger avant envoi : objet JSON, version 1, taille bornée. Renvoie un message d'erreur ou null. */
    fun verifierReglages(json: String?): String? {
        if (json.isNullOrBlank()) return "réglages absents"
        if (json.toByteArray(Charsets.UTF_8).size > TAILLE_REGLAGES_MAX) return "réglages trop volumineux (64 Ko au plus)"
        return try {
            val o = JSONObject(json)
            if (o.optInt("version", -1) != VERSION_REGLAGES) "version $VERSION_REGLAGES attendue" else null
        } catch (e: JSONException) {
            "réglages illisibles"
        }
    }

    /** Détails d'un 422 du serveur (`details`: liste de messages) en une phrase ; vide si illisible. */
    fun detailsErreur(corps: String): String = try {
        val o = JSONObject(corps)
        val d = o.optJSONArray("details") ?: JSONArray()
        (0 until minOf(d.length(), 3)).joinToString(" ; ") { d.optString(it) }.ifEmpty { o.optString("message", "") }
    } catch (e: JSONException) {
        ""
    }

    /** Code d'erreur envoyé à la page selon le statut HTTP du serveur. */
    fun codeErreur(statut: Int): String = when (statut) {
        401 -> "non_authentifie"
        413, 422 -> "reglages_invalides"
        503 -> "capacite_atteinte"
        in 500..599 -> "serveur"
        else -> "serveur"
    }
}
