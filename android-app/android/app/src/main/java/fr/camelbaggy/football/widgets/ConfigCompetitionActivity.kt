package fr.camelbaggy.football.widgets

import android.app.Activity
import android.appwidget.AppWidgetManager
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.glance.appwidget.GlanceAppWidgetManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Choix du widget « Compétition » à la pose : les compétitions favorites (sans favori, toutes celles de l'agenda), puis le cyclisme (courses
 * favorites, courses publiées, catégories).
 * Écran simple (vues natives) au thème sombre de la page.
 */
class ConfigCompetitionActivity : Activity() {
    private var appWidgetId = AppWidgetManager.INVALID_APPWIDGET_ID

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setResult(RESULT_CANCELED)
        appWidgetId = intent?.extras?.getInt(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID) ?: AppWidgetManager.INVALID_APPWIDGET_ID
        if (appWidgetId == AppWidgetManager.INVALID_APPWIDGET_ID) {
            finish()
            return
        }
        dessiner()
        // Courses jamais lues (aucun favori cycliste jusqu'ici) : les lire une fois, puis redessiner la liste
        if (Donnees.courses(this) == null) {
            val contexte = applicationContext
            CoroutineScope(Dispatchers.IO).launch {
                if (Donnees.rafraichirVelo(contexte)) withContext(Dispatchers.Main) { if (!isFinishing && !isDestroyed) dessiner() }
            }
        }
    }

    private fun dessiner() {
        val ag = Donnees.agenda(this)
        val fav = Donnees.favoris(this)
        val noms = ag?.competitions ?: emptyMap()
        val choix: List<String> = if (fav.competitions.isNotEmpty()) fav.competitions
        else noms.keys.filter { k -> ag?.matchs?.any { it.cle == k } == true }.sortedBy { noms[it]?.nom ?: it }

        val fond = Color.parseColor("#0B0F17")
        val texte = Color.parseColor("#F1F5F9")
        val dp = resources.displayMetrics.density
        val colonne = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(fond)
            setPadding((16 * dp).toInt(), (24 * dp).toInt(), (16 * dp).toInt(), (16 * dp).toInt())
        }
        colonne.addView(TextView(this).apply {
            text = if (fav.competitions.isNotEmpty()) "Compétition du widget (tes favorites)" else "Compétition du widget"
            setTextColor(texte)
            textSize = 18f
        })
        if (choix.isEmpty()) {
            colonne.addView(TextView(this).apply {
                text = "Aucune compétition disponible pour l'instant : ouvre l'appli, ajoute des favoris, puis recommence."
                setTextColor(Color.parseColor("#94A3B8"))
                setPadding(0, (16 * dp).toInt(), 0, 0)
            })
        }
        val courses = LinkedHashMap<String, String>()
        Donnees.favorisVelo(this).courses.forEach { (k, n) -> courses[Velo.CHOIX_COURSE + k] = n }
        (Donnees.courses(this) ?: emptyList()).forEach { courses.putIfAbsent(Velo.CHOIX_COURSE + it.cle, it.nom) }
        Velo.CATEGORIES.forEach { (t, n) -> courses[Velo.CHOIX_CATEGORIE + t] = n }
        val libelles = choix.map { it to (noms[it]?.nom ?: it.uppercase()) } + courses.toList()
        for ((i, paire) in libelles.withIndex()) {
            val (k, libelle) = paire
            if (i == choix.size) colonne.addView(TextView(this).apply {
                text = Sport.CYCLISME.libelle
                setTextColor(texte)
                textSize = 15f
                setPadding(0, (20 * dp).toInt(), 0, 0)
            })
            colonne.addView(TextView(this).apply {
                text = libelle
                setTextColor(texte)
                textSize = 16f
                gravity = Gravity.CENTER_VERTICAL
                minHeight = (52 * dp).toInt()
                setBackgroundColor(Color.parseColor("#151C28"))
                setPadding((12 * dp).toInt(), 0, (12 * dp).toInt(), 0)
                setOnClickListener { choisir(k) }
            }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = (8 * dp).toInt() })
        }
        // Plein écran (Android 15) : la liste ne passe pas sous les barres du système
        setContentView(ScrollView(this).apply { setBackgroundColor(fond); fitsSystemWindows = true; clipToPadding = false; addView(colonne) })
    }

    private fun choisir(cle: String) {
        Donnees.fixerCompetition(this, appWidgetId, cle)
        val contexte = applicationContext
        val id = appWidgetId
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val gm = GlanceAppWidgetManager(contexte)
                redessiner(contexte, CompetitionWidget(), gm.getGlanceIdBy(id))
            } catch (e: Exception) {
                // le passage de mise à jour suivant redessinera le widget
            }
            MajWidgetsWorker.maintenant(contexte)
            withContext(Dispatchers.Main) {
                setResult(RESULT_OK, Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id))
                finish()
            }
        }
    }
}
