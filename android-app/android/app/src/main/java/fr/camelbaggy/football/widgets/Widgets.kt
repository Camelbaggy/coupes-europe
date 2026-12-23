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

/** Widget « Mes favoris » : la semaine des matchs et des courses des favoris, par jour, puis par compétition ou par sport. */
class MesMatchsWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val ag = withContext(Dispatchers.IO) { Donnees.agenda(context) }
        val fav = Donnees.favoris(context)
        val directs = Donnees.directs(context)
        val frais = Donnees.directsFrais(context)
        val maintenant = Instant.now()
        val matchs = if (ag == null) emptyList() else Selection.mesMatchs(ag, fav, directs, frais, maintenant, MajWidgetsWorker.PARIS)
        val favVelo = Donnees.favorisVelo(context)
        val aujourdhui = maintenant.atZone(MajWidgetsWorker.PARIS).toLocalDate()
        val courses = if (favVelo.vide) null else withContext(Dispatchers.IO) { Donnees.courses(context) }
        val items = Velo.fusionner(matchs, Velo.mesCourses(courses ?: emptyList(), favVelo, aujourdhui), aujourdhui)
        val comps = ag?.competitions ?: emptyMap()
        val images = withContext(Dispatchers.IO) { chargerImages(context, items, comps, null) }
        val message = when {
            fav.vide && favVelo.vide -> "Ajoute des favoris dans l'appli"
            ag == null && !fav.vide -> "Agenda indisponible pour l'instant"
            !favVelo.vide && courses == null -> "Courses indisponibles pour l'instant"
            favVelo.vide -> "Aucun match cette semaine pour tes favoris"
            else -> "Rien cette semaine pour tes favoris"
        }
        provideContent {
            ContenuWidget(
                contexte = context, titre = "Mes favoris", iconeTitre = null, logoTitre = null, urlTitre = Selection.BASE,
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

/** Widget « Compétition » : la semaine de la compétition, de la course ou de la catégorie cycliste choisie (à défaut le dernier jour joué). */
class CompetitionWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val appWidgetId = GlanceAppWidgetManager(context).getAppWidgetId(id)
        val ag = withContext(Dispatchers.IO) { Donnees.agenda(context) }
        val fav = Donnees.favoris(context)
        val cle = Donnees.competitionDuWidget(context, appWidgetId) ?: fav.competitions.firstOrNull()
        if (cle != null && cle.startsWith("velo:")) {
            cyclisme(context, cle, fav)
            return
        }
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
                contexte = context, titre = titre, iconeTitre = Sport.FOOTBALL, logoTitre = logoTitre,
                urlTitre = if (cle != null) Selection.urlCompetition(cle) else Selection.BASE,
                maj = heureMaj(Donnees.derniereMaj(context)), messageVide = message, items = items, competitions = comps, images = images, favorisEquipes = fav.equipes,
            )
        }
    }

    private suspend fun cyclisme(context: Context, choix: String, fav: Favoris) {
        val courses = withContext(Dispatchers.IO) { Donnees.courses(context) }
        val favVelo = Donnees.favorisVelo(context)
        val aujourdhui = Instant.now().atZone(MajWidgetsWorker.PARIS).toLocalDate()
        val lignes = Velo.choix(courses ?: emptyList(), choix, favVelo, aujourdhui)
        val items = ArrayList<ItemWidget>()
        for ((j, l) in lignes.groupBy { it.jour }.toSortedMap()) {
            items.add(ItemWidget.Jour(j, Selection.titreJour(j, aujourdhui), Velo.BASE))
            l.forEach { items.add(ItemWidget.Course(it)) }
        }
        val images = withContext(Dispatchers.IO) { chargerImages(context, items, emptyMap(), null) }
        val message = if (courses == null) "Courses indisponibles pour l'instant" else "Aucune course dans les prochains jours"
        provideContent {
            ContenuWidget(
                contexte = context, titre = Velo.titreChoix(choix, courses ?: emptyList(), favVelo), iconeTitre = Sport.CYCLISME, logoTitre = null,
                urlTitre = items.filterIsInstance<ItemWidget.Course>().singleOrNull()?.ligne?.url ?: Velo.BASE,
                maj = heureMaj(Donnees.derniereMaj(context)), messageVide = message, items = items, competitions = emptyMap(), images = images,
                favorisEquipes = fav.equipes,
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
