package fr.camelbaggy.football.notifs

import android.content.Context

/**
 * État natif des notifications : SharedPreferences PRIVÉES « notifs » (bac à sable de l'appli, exclues des sauvegardes : voir backup_rules.xml).
 * Le secret d'appareil ne passe JAMAIS par la page (ni localStorage ni retour de plugin).
 */
class Stockage(context: Context) {
    private val p = context.applicationContext.getSharedPreferences(NOM, Context.MODE_PRIVATE)

    var appareilId: String?
        get() = p.getString("appareil_id", null)
        set(v) { p.edit().putString("appareil_id", v).apply() }
    var secret: String?
        get() = p.getString("secret", null)
        set(v) { p.edit().putString("secret", v).apply() }
    var jeton: String?
        get() = p.getString("jeton", null)
        set(v) { p.edit().putString("jeton", v).apply() }
    /** `version_appli` annoncée au serveur au dernier enregistrement (réannoncée après une mise à jour de l'APK). */
    var versionAnnoncee: String?
        get() = p.getString("version_annoncee", null)
        set(v) { p.edit().putString("version_annoncee", v).apply() }
    /** Dernier document de réglages envoyé (copie locale : préremplissage si le serveur est injoignable). */
    var reglages: String?
        get() = p.getString("reglages", null)
        set(v) { p.edit().putString("reglages", v).apply() }
    /** L'utilisateur a activé les notifications dans l'écran de réglages. */
    var actif: Boolean
        get() = p.getBoolean("actif", false)
        set(v) { p.edit().putBoolean("actif", v).apply() }
    /** La permission POST_NOTIFICATIONS a déjà été demandée (distingue « à demander » de « refusée »). */
    var permissionDemandee: Boolean
        get() = p.getBoolean("perm_demandee", false)
        set(v) { p.edit().putBoolean("perm_demandee", v).apply() }

    /** Compte et appareil de la dernière liaison réussie (étape 4) : sert seulement à savoir s'il faut relier (voir LogiqueCompte.estLie). */
    var compteLieUid: String?
        get() = p.getString("compte_lie_uid", null)
        set(v) { p.edit().putString("compte_lie_uid", v).apply() }
    var compteLieAppareil: String?
        get() = p.getString("compte_lie_appareil", null)
        set(v) { p.edit().putString("compte_lie_appareil", v).apply() }

    fun enteteAutorisation(): String? {
        val i = appareilId
        val s = secret
        return if (i != null && s != null) ApiNotifs.enteteAppareil(i, s) else null
    }

    fun oublierIdentite() { p.edit().remove("appareil_id").remove("secret").apply() }

    companion object { const val NOM = "notifs" }
}
