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
 * Choix de la compétition du widget « Compétition » à la pose : les compétitions favorites ; sans favori, toutes celles de l'agenda.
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
        for (k in choix) {
            colonne.addView(TextView(this).apply {
                text = noms[k]?.nom ?: k.uppercase()
                setTextColor(texte)
                textSize = 16f
                gravity = Gravity.CENTER_VERTICAL
                minHeight = (52 * dp).toInt()
                setBackgroundColor(Color.parseColor("#151C28"))
                setPadding((12 * dp).toInt(), 0, (12 * dp).toInt(), 0)
                setOnClickListener { choisir(k) }
            }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = (8 * dp).toInt() })
        }
        setContentView(ScrollView(this).apply { setBackgroundColor(fond); addView(colonne) })
    }

    private fun choisir(cle: String) {
        Donnees.fixerCompetition(this, appWidgetId, cle)
        val contexte = applicationContext
        val id = appWidgetId
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val gm = GlanceAppWidgetManager(contexte)
                CompetitionWidget().update(contexte, gm.getGlanceIdBy(id))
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
