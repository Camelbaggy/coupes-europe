package fr.camelbaggy.football.widgets

import android.appwidget.AppWidgetManager
import android.content.Context
import android.content.Intent
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionParametersOf
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.state.getAppWidgetState
import androidx.glance.appwidget.state.updateAppWidgetState
import androidx.glance.currentState
import androidx.glance.state.PreferencesGlanceStateDefinition
import androidx.glance.GlanceId
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.provideContent
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.time.Instant
import java.time.LocalDate

/*
 * Les deux widgets montrent UN jour, comme l'onglet Matchs : aujourd'hui par défaut, les flèches changent de jour. Le jour choisi est dans l'état
 * Glance du widget ; une session Glance vivante ne rejoue pas `provideGlance`, d'où la lecture des données dans la composition.
 */

internal val CLE_JOUR = stringPreferencesKey("jour")
internal val CLE_TIC = longPreferencesKey("tic")

/** Tout ce qu'un widget dessine pour le jour affiché. */
private data class Vue(
    val jour: LocalDate, val libelle: String, val titre: String, val icone: Sport?, val logo: ImageRef?, val url: String, val message: String,
    val items: List<ItemWidget>, val competitions: Map<String, CompAgenda>, val images: Map<String, android.graphics.Bitmap>,
    val favoris: Set<String>, val maj: String,
)

private fun jourChoisi(p: Preferences): Pair<LocalDate, LocalDate> {
    val maintenant = Instant.now()
    val aujourdhui = maintenant.atZone(MajWidgetsWorker.PARIS).toLocalDate()
    return Pair(Selection.jourAffiche(p[CLE_JOUR], maintenant, aujourdhui), aujourdhui)
}

private fun vueFavoris(context: Context, p: Preferences): Vue {
    val (jour, aujourdhui) = jourChoisi(p)
    val ag = Donnees.agendaDuJour(context, jour)
    val fav = Donnees.favoris(context)
    val matchs = if (ag == null) emptyList() else Selection.jour(
        ag, jour, fav, null, Donnees.directs(context), Donnees.directsFrais(context), Instant.now(), MajWidgetsWorker.PARIS,
    )
    val favVelo = Donnees.favorisVelo(context)
    val courses = if (favVelo.vide) null else Donnees.courses(context)
    val items = Velo.fusionner(matchs, Velo.mesCourses(courses ?: emptyList(), favVelo, jour, aujourdhui), jour)
    val comps = ag?.competitions ?: emptyMap()
    val message = when {
        ag == null -> "Matchs indisponibles pour ce jour"
        fav.vide && favVelo.vide -> "Ajoute des favoris dans l'appli"
        else -> "Rien ce jour-là pour tes favoris"
    }
    return Vue(
        jour, Selection.titreJour(jour, aujourdhui), "Mes favoris", null, null, Selection.urlJour(jour), message, items, comps,
        chargerImages(context, items, comps, null), fav.equipes, heureMaj(Donnees.derniereMaj(context)),
    )
}

private fun vueCompetition(context: Context, p: Preferences, appWidgetId: Int): Vue {
    val (jour, aujourdhui) = jourChoisi(p)
    val fav = Donnees.favoris(context)
    val maj = heureMaj(Donnees.derniereMaj(context))
    val libelle = Selection.titreJour(jour, aujourdhui)
    val cle = Donnees.competitionDuWidget(context, appWidgetId) ?: fav.competitions.firstOrNull()
    if (cle != null && cle.startsWith("velo:")) {
        val courses = Donnees.courses(context)
        val favVelo = Donnees.favorisVelo(context)
        val items = Velo.choix(courses ?: emptyList(), cle, favVelo, jour, aujourdhui).map { ItemWidget.Course(it) }
        return Vue(
            jour, libelle, Velo.titreChoix(cle, courses ?: emptyList(), favVelo), Sport.CYCLISME, null, items.singleOrNull()?.ligne?.url ?: Velo.BASE,
            if (courses == null) "Courses indisponibles pour l'instant" else "Pas de course ce jour-là",
            items, emptyMap(), chargerImages(context, items, emptyMap(), null), fav.equipes, maj,
        )
    }
    val ag = Donnees.agendaDuJour(context, jour)
    val items = if (ag == null || cle == null) emptyList() else Selection.jour(
        ag, jour, fav, cle, Donnees.directs(context), Donnees.directsFrais(context), Instant.now(), MajWidgetsWorker.PARIS,
    )
    val comps = ag?.competitions ?: emptyMap()
    val comp = cle?.let { comps[it] }
    val logo = Images.refCompetition(comp)
    val message = when {
        cle == null -> "Touche pour choisir une compétition"
        ag == null -> "Matchs indisponibles pour ce jour"
        else -> "Aucun match ce jour-là"
    }
    return Vue(
        jour, libelle, comp?.nom ?: cle?.uppercase() ?: "Compétition", Sport.FOOTBALL, logo,
        if (cle != null) Selection.urlCompetition(cle) else Selection.BASE, message, items, comps,
        chargerImages(context, items, comps, logo), fav.equipes, maj,
    )
}

@Composable
private fun Dessiner(context: Context, initiale: Vue, type: String, lire: (Preferences) -> Vue) {
    val prefs = currentState<Preferences>()
    val v by produceState(initiale, prefs) { value = withContext(Dispatchers.IO) { lire(prefs) } }
    ContenuWidget(
        contexte = context, titre = v.titre, iconeTitre = v.icone, logoTitre = v.logo, urlTitre = v.url, maj = v.maj, messageVide = v.message,
        items = v.items, competitions = v.competitions, images = v.images, favorisEquipes = v.favoris, jour = v.jour, libelleJour = v.libelle,
        typeWidget = type,
    )
}

/** Widget « Mes favoris » : les « Matchs du jour » puis les matchs et les courses des favoris, jour par jour. */
class MesMatchsWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val etat = getAppWidgetState(context, PreferencesGlanceStateDefinition, id)
        val initiale = withContext(Dispatchers.IO) { vueFavoris(context, etat) }
        provideContent { Dessiner(context, initiale, JourCallback.FAVORIS) { vueFavoris(context, it) } }
    }
}

class MesMatchsReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = MesMatchsWidget()

    override fun onEnabled(context: Context) {
        super.onEnabled(context)
        MajWidgetsWorker.maintenant(context)
    }
}

/** Widget « Compétition » : la compétition, la course ou la catégorie cycliste choisie, jour par jour. */
class CompetitionWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val appWidgetId = GlanceAppWidgetManager(context).getAppWidgetId(id)
        val etat = getAppWidgetState(context, PreferencesGlanceStateDefinition, id)
        val initiale = withContext(Dispatchers.IO) { vueCompetition(context, etat, appWidgetId) }
        provideContent { Dessiner(context, initiale, JourCallback.COMPETITION) { vueCompetition(context, it, appWidgetId) } }
    }
}

/** Redessine un widget : le « tic » change son état, ce qui fait relire les données même si une session Glance est vivante. */
suspend fun redessiner(context: Context, widget: GlanceAppWidget, id: GlanceId) {
    updateAppWidgetState(context, id) { it[CLE_TIC] = System.currentTimeMillis() }
    widget.update(context, id)
}

/** Flèches et libellé du jour : `delta` en jours, 0 = retour à aujourd'hui. */
class JourCallback : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val delta = parameters[DELTA] ?: 0
        val maintenant = Instant.now()
        val aujourdhui = maintenant.atZone(MajWidgetsWorker.PARIS).toLocalDate()
        updateAppWidgetState(context, glanceId) { p ->
            val jour = if (delta == 0) aujourdhui else Selection.jourAffiche(p[CLE_JOUR], maintenant, aujourdhui).plusDays(delta.toLong())
            p[CLE_JOUR] = Selection.choixJour(jour, maintenant, aujourdhui)
        }
        redessiner(context, if (parameters[TYPE] == COMPETITION) CompetitionWidget() else MesMatchsWidget(), glanceId)
    }

    companion object {
        const val FAVORIS = "favoris"
        const val COMPETITION = "competition"
        private val DELTA = ActionParameters.Key<Int>("delta")
        private val TYPE = ActionParameters.Key<String>("type")

        fun parametres(type: String, delta: Int): ActionParameters = actionParametersOf(TYPE to type, DELTA to delta)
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
