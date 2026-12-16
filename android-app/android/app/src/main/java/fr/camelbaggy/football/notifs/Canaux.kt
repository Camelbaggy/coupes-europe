package fr.camelbaggy.football.notifs

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build

/** Canaux de notification : `evenements_match` (détaillé : buts, coups d'envoi, résultats…, le rappel 15 min avant y arrive aussi) et `resumes_resultats` (résumé groupé, importance basse). Créés au lancement de l'appli (sans effet visible, aucune permission) : le serveur envoie sur `evenements_match`. */
object Canaux {
    const val EVENEMENTS = "evenements_match"
    const val RESUMES = "resumes_resultats"   // « Nouveaux résultats » groupés : priorité basse, distincts du canal détaillé

    fun creer(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val m = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val evenements = NotificationChannel(EVENEMENTS, "Événements des matchs", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Coups d'envoi, buts, mi-temps, résultats finaux, cartons rouges et compositions de vos équipes et compétitions suivies"
        }
        m.createNotificationChannel(evenements)
        val resumes = NotificationChannel(RESUMES, "Résumés de résultats", NotificationManager.IMPORTANCE_LOW).apply {
            description = "Une notification groupée « Nouveaux résultats » pour les compétitions suivies en résumé"
        }
        m.createNotificationChannel(resumes)
    }
}
