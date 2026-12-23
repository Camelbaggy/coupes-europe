package fr.camelbaggy.football.notifs

import android.Manifest
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import fr.camelbaggy.football.MainActivity
import fr.camelbaggy.football.R
import java.util.concurrent.Executors

/**
 * Réception FCM. Appli fermée ou en arrière-plan, le SYSTÈME affiche le message `notification` du serveur (canal `evenements_match` ou `resumes_resultats` selon `channel_id` du message, icône et couleur par défaut
 * déclarées dans le manifeste) et un toucher lance MainActivity avec les clés de `data` en extras (`lien`). Appli au premier plan, FCM n'affiche rien : on
 * construit ici la même notification. Jeton rafraîchi : renvoyé au serveur (appareil déjà enregistré seulement).
 */
class ServiceMessages : FirebaseMessagingService() {

    override fun onNewToken(jeton: String) {
        val s = Stockage(this)
        s.jeton = jeton
        if (s.actif && s.appareilId != null) {
            val ctx = applicationContext
            executeur.execute { try { Enregistrement.envoyerJeton(ctx, Stockage(ctx), jeton) } catch (e: Exception) { /* réessayé à la prochaine ouverture des réglages */ } }
        }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val n = message.notification ?: return   // les messages du serveur portent toujours `notification` ; le reste est ignoré
        if (!Stockage(this).actif) return
        afficher(this, n.title ?: "OmniScore", n.body ?: "", Liens.depuisData(message.data), message.data["match_id"], message.data["type"])
    }

    companion object {
        private val executeur = Executors.newSingleThreadExecutor()

        fun afficher(ctx: android.content.Context, titre: String, corps: String, lien: String?, matchId: String?, type: String?) {
            if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
            Canaux.creer(ctx)
            val intent = Intent(ctx, MainActivity::class.java).apply {
                if (lien != null) { action = MainActivity.ACTION_OUVRIR; data = Uri.parse(lien) }
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            }
            val id = ((matchId ?: "") + (type ?: "") + titre).hashCode()
            val pi = PendingIntent.getActivity(ctx, id, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
            val resume = type == "resume"
            val canal = when { resume -> Canaux.RESUMES; type == "velo" -> Canaux.CYCLISME; else -> Canaux.EVENEMENTS }
            val notif = NotificationCompat.Builder(ctx, canal)
                .setSmallIcon(R.drawable.ic_stat_omniscore)
                .setColor(ContextCompat.getColor(ctx, R.color.accent_notification))
                .setContentTitle(titre)
                .setContentText(corps)
                .setStyle(NotificationCompat.BigTextStyle().bigText(corps))
                .setPriority(if (resume) NotificationCompat.PRIORITY_LOW else NotificationCompat.PRIORITY_HIGH)
                .setCategory(if (resume) NotificationCompat.CATEGORY_STATUS else NotificationCompat.CATEGORY_EVENT)
                .setAutoCancel(true)
                .setContentIntent(pi)
                .build()
            try { NotificationManagerCompat.from(ctx).notify(id, notif) } catch (e: SecurityException) { /* permission retirée entre-temps */ }
        }
    }
}
