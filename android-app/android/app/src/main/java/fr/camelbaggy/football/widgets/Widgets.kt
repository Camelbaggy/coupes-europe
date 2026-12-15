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

/** Widget « Mes matchs » : matchs des favoris (compétitions, équipes, clubs des joueurs). */
class MesMatchsWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val ag = withContext(Dispatchers.IO) { Donnees.agenda(context) }
        val fav = Donnees.favoris(context)
        val directs = Donnees.directs(context)
        val frais = Donnees.directsFrais(context)
        val maintenant = Instant.now()
        val zone = MajWidgetsWorker.PARIS
        // Lignes possibles pour toutes les hauteurs (1 à MAX_LIGNES) : les images de leur union sont préchargées
        val candidats = if (ag == null) emptyList() else (1..MAX_LIGNES).flatMap { Selection.mesMatchs(ag, fav, directs, frais, maintenant, zone, it) }.distinctBy { it.match.id }
        val images = withContext(Dispatchers.IO) { chargerImages(context, candidats) }
        val message = when {
            fav.vide -> "Ajoute des favoris dans l'appli"
            ag == null -> "Agenda indisponible pour l'instant"
            else -> "Aucun match à venir pour tes favoris"
        }
        provideContent {
            ContenuWidget(
                contexte = context, titre = "Mes matchs", sousTitre = null, urlTitre = Selection.BASE,
                maj = heureMaj(Donnees.derniereMaj(context)), messageVide = message, afficherCompetition = true,
                competitions = ag?.competitions ?: emptyMap(), images = images,
                lignesPour = { n -> if (ag == null) emptyList() else Selection.mesMatchs(ag, fav, directs, frais, maintenant, zone, n) },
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

/** Widget « Compétition » : matchs du jour (ou du prochain / dernier jour joué) de la compétition choisie à la pose. */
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
        val zone = MajWidgetsWorker.PARIS
        val vue = if (ag == null || cle == null) VueCompetition(null, "", null, emptyList())
        else Selection.competition(ag, cle, directs, frais, maintenant, zone, MAX_LIGNES)
        val images = withContext(Dispatchers.IO) { chargerImages(context, vue.lignes) }
        val comp = cle?.let { ag?.competitions?.get(it) }
        val titre = comp?.court ?: cle?.uppercase() ?: "Compétition"
        val sous = listOfNotNull(vue.titreJour.takeIf { it.isNotEmpty() }, vue.tour).joinToString(" · ").ifEmpty { null }
        val message = when {
            cle == null -> "Touche pour choisir une compétition"
            ag == null -> "Agenda indisponible pour l'instant"
            else -> "Aucun match dans les prochains jours"
        }
        provideContent {
            ContenuWidget(
                contexte = context, titre = titre, sousTitre = sous, urlTitre = if (cle != null) Selection.urlCompetition(cle) else Selection.BASE,
                maj = heureMaj(Donnees.derniereMaj(context)), messageVide = message, afficherCompetition = false,
                competitions = ag?.competitions ?: emptyMap(), images = images,
                lignesPour = { n -> vue.lignes.take(n) },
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
