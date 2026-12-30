package fr.camelbaggy.football.widgets

import android.content.Context
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.time.Instant
import java.time.ZoneId
import java.util.concurrent.TimeUnit

/**
 * Mise à jour des widgets. Pas de service permanent :
 *  - périodique toutes les 30 min (réseau requis) ;
 *  - tant qu'un match qui nous concerne est en cours ou va commencer : une tâche unique rechaînée toutes les 5 min (arrêtée sinon) ;
 *  - immédiate quand le plugin Reglages reçoit un changement de favoris, à la pose d'un widget et à la configuration d'un widget de compétition.
 * Chaque passage : agenda publié (si > 10 min), scoreboard ESPN des SEULES compétitions concernées, puis redessin des widgets.
 */
class MajWidgetsWorker(contexte: Context, params: WorkerParameters) : CoroutineWorker(contexte, params) {

    override suspend fun doWork(): Result {
        val c = applicationContext
        try {
            if (!widgetsPresents(c)) {
                arreterTout(c)
                return Result.success()
            }
            val suivre = withContext(Dispatchers.IO) { passage(c) }
            val gm = GlanceAppWidgetManager(c)
            MesMatchsWidget().let { w -> gm.getGlanceIds(MesMatchsWidget::class.java).forEach { redessiner(c, w, it) } }
            CompetitionWidget().let { w -> gm.getGlanceIds(CompetitionWidget::class.java).forEach { redessiner(c, w, it) } }
            // Dernier geste du passage : le remplacement d'une tâche de suivi en cours est sans effet sur ce qui précède
            if (suivre) planifierSuivi(c) else WorkManager.getInstance(c).cancelUniqueWork(SUIVI)
        } catch (e: kotlin.coroutines.cancellation.CancellationException) {
            throw e
        } catch (e: Exception) {
            // Jamais d'échec visible : les widgets gardent leur dernier affichage
        }
        return Result.success()
    }

    /** Un passage réseau ; vrai s'il faut rechaîner dans 5 min. */
    private suspend fun passage(c: Context): Boolean {
        var reussi = false
        val ancien = File(c.filesDir, "agenda.json")
        if (!ancien.exists() || System.currentTimeMillis() - ancien.lastModified() > 10 * 60_000L) {
            if (Donnees.rafraichirAgenda(c)) reussi = true
        } else {
            reussi = true
        }
        val fav = Donnees.favoris(c)
        val compsWidgets = competitionsDesWidgets(c)
        // Cyclisme : une lecture, seulement s'il y a un favori cycliste ou un widget réglé sur une course ; aucun appel ESPN
        if (!Donnees.favorisVelo(c).vide || compsWidgets.any { it.startsWith("velo:") }) {
            if (Donnees.rafraichirVelo(c)) reussi = true
        }
        val ag = Donnees.agenda(c) ?: return false
        val maintenant = Instant.now()
        val cibles = Selection.aInterroger(ag, fav, compsWidgets, maintenant, PARIS)
        if (Donnees.rafraichirDirect(c, cibles) && cibles.isNotEmpty()) reussi = true
        if (reussi) Donnees.noterMaj(c)
        return Selection.suivreDeProche(ag, fav, compsWidgets, Donnees.directs(c), Donnees.directsFrais(c), maintenant)
    }

    companion object {
        val PARIS: ZoneId = ZoneId.of("Europe/Paris")
        const val PERIODIQUE = "widgets-periodique"
        const val IMMEDIAT = "widgets-immediat"
        const val SUIVI = "widgets-suivi"

        fun planifierPeriodique(c: Context) {
            val req = PeriodicWorkRequestBuilder<MajWidgetsWorker>(30, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build()
            WorkManager.getInstance(c).enqueueUniquePeriodicWork(PERIODIQUE, ExistingPeriodicWorkPolicy.KEEP, req)
        }

        /** Mise à jour tout de suite (favoris modifiés, widget posé) ; la tâche en attente est remplacée. */
        fun maintenant(c: Context) {
            planifierPeriodique(c)
            WorkManager.getInstance(c).enqueueUniqueWork(IMMEDIAT, ExistingWorkPolicy.REPLACE, OneTimeWorkRequestBuilder<MajWidgetsWorker>().build())
        }

        private fun planifierSuivi(c: Context) {
            val req = OneTimeWorkRequestBuilder<MajWidgetsWorker>().setInitialDelay(5, TimeUnit.MINUTES).build()
            WorkManager.getInstance(c).enqueueUniqueWork(SUIVI, ExistingWorkPolicy.REPLACE, req)
        }

        fun arreterTout(c: Context) {
            val wm = WorkManager.getInstance(c)
            wm.cancelUniqueWork(PERIODIQUE)
            wm.cancelUniqueWork(SUIVI)
        }

        suspend fun widgetsPresents(c: Context): Boolean {
            val gm = GlanceAppWidgetManager(c)
            return gm.getGlanceIds(MesMatchsWidget::class.java).isNotEmpty() || gm.getGlanceIds(CompetitionWidget::class.java).isNotEmpty()
        }

        suspend fun competitionsDesWidgets(c: Context): Set<String> {
            val gm = GlanceAppWidgetManager(c)
            return gm.getGlanceIds(CompetitionWidget::class.java)
                .mapNotNull { Donnees.competitionDuWidget(c, gm.getAppWidgetId(it)) }.toSet()
        }
    }
}
