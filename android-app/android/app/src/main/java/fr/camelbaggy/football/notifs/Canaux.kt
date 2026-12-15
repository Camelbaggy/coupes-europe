package fr.camelbaggy.football.notifs

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build

/** Canal de notification (un seul : le rappel 15 min avant arrive aussi sur `evenements_match`, le serveur n'en utilise pas d'autre). Créé au lancement de l'appli (sans effet visible, aucune permission) : le serveur envoie sur `evenements_match`. */
object Canaux {
    const val EVENEMENTS = "evenements_match"

    fun creer(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val m = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val evenements = NotificationChannel(EVENEMENTS, "Événements des matchs", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Coups d'envoi, buts, mi-temps, résultats finaux, cartons rouges et compositions de vos équipes et compétitions suivies"
        }
        m.createNotificationChannel(evenements)
    }
}
