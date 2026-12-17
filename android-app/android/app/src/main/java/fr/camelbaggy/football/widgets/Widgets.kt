package fr.camelbaggy.football.widgets

import android.appwidget.AppWidgetManager
import android.content.Context
import android.content.Intent
import androidx.glance.GlanceId
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.provideContent
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.time.Instant

/** Widget « Mes matchs » : la semaine des matchs des favoris (compétitions, équipes, clubs des joueurs), par jour puis par compétition. */
class MesMatchsWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val ag = withContext(Dispatchers.IO) { Donnees.agenda(context) }
        val fav = Donnees.favoris(context)
        val directs = Donnees.directs(context)
        val frais = Donnees.directsFrais(context)
        val maintenant = Instant.now()
        val items = if (ag == null) emptyList() else Selection.mesMatchs(ag, fav, directs, frais, maintenant, MajWidgetsWorker.PARIS)
        val comps = ag?.competitions ?: emptyMap()
        val images = withContext(Dispatchers.IO) { chargerImages(context, items, comps, null) }
        val message = when {
            fav.vide -> "Ajoute des favoris dans l'appli"
            ag == null -> "Agenda indisponible pour l'instant"
            else -> "Aucun match cette semaine pour tes favoris"
        }
        provideContent {
            ContenuWidget(
                contexte = context, titre = "Mes matchs", logoTitre = null, urlTitre = Selection.BASE,
                maj = heureMaj(Donnees.derniereMaj(context)), messageVide = message, items = items, competitions = comps, images = images, favorisEquipes = fav.equipes,
            )
        }
    }
}

class MesMatchsReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = MesMatchsWidget()

    override fun onEnabled(context: Context) {
        super.onEnabled(context)
        MajWidgetsWorker.maintenant(context)
    }
}

/** Widget « Compétition » : la semaine de la compétition choisie à la pose, par jour (à défaut le dernier jour joué). */
class CompetitionWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val appWidgetId = GlanceAppWidgetManager(context).getAppWidgetId(id)
        val ag = withContext(Dispatchers.IO) { Donnees.agenda(context) }
        val fav = Donnees.favoris(context)
        val cle = Donnees.competitionDuWidget(context, appWidgetId) ?: fav.competitions.firstOrNull()
        val directs = Donnees.directs(context)
        val frais = Donnees.directsFrais(context)
        val maintenant = Instant.now()
        val items = if (ag == null || cle == null) emptyList() else Selection.competition(ag, cle, directs, frais, maintenant, MajWidgetsWorker.PARIS)
        val comps = ag?.competitions ?: emptyMap()
        val comp = cle?.let { comps[it] }
        val logoTitre = Images.refCompetition(comp)
        val images = withContext(Dispatchers.IO) { chargerImages(context, items, comps, logoTitre) }
        val titre = comp?.nom ?: cle?.uppercase() ?: "Compétition"
        val message = when {
            cle == null -> "Touche pour choisir une compétition"
            ag == null -> "Agenda indisponible pour l'instant"
            else -> "Aucun match dans les prochains jours"
        }
        provideContent {
            ContenuWidget(
                contexte = context, titre = titre, logoTitre = logoTitre,
                urlTitre = if (cle != null) Selection.urlCompetition(cle) else Selection.BASE,
                maj = heureMaj(Donnees.derniereMaj(context)), messageVide = message, items = items, competitions = comps, images = images, favorisEquipes = fav.equipes,
            )
        }
    }
}

class CompetitionReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = CompetitionWidget()

    override fun onEnabled(context: Context) {
        super.onEnabled(context)
        MajWidgetsWorker.maintenant(context)
    }

    override fun onDeleted(context: Context, appWidgetIds: IntArray) {
        super.onDeleted(context, appWidgetIds)
        appWidgetIds.forEach { Donnees.oublierWidget(context, it) }
    }
}
