package essai

import android.appwidget.AppWidgetHost
import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Context
import android.os.Bundle
import android.util.SizeF
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ListView
import android.widget.TextView
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.camelbaggy.football.widgets.MesMatchsReceiver
import fr.camelbaggy.football.widgets.MesMatchsWidget
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.time.LocalDate
import java.time.ZoneId

@RunWith(AndroidJUnit4::class)
@org.junit.FixMethodOrder(org.junit.runners.MethodSorters.NAME_ASCENDING)
class WidgetTest {
    private val inst = InstrumentationRegistry.getInstrumentation()
    private val c: Context get() = inst.targetContext
    private val auj = LocalDate.now(ZoneId.of("Europe/Paris"))

    private fun shell(s: String) {
        android.os.ParcelFileDescriptor.AutoCloseInputStream(inst.uiAutomation.executeShellCommand(s)).use { it.readBytes() }
    }

    private fun agenda(score: Int) {
        val l = ArrayList<String>()
        fun ajoute(n: Int, d: LocalDate, p: String, k: String, fini: Boolean, note: Double, h: String = "\"c\":\"X\"") = repeat(n) { i ->
            val s = if (fini) ",\"s\":$score" else ""
            val plus = if (fini) ",\"n\":$note,\"v\":true" else ""
            l.add("""{"id":"$p$i","k":"$k","d":"${d}T1$i:00Z","s":"${if (fini) "F" else "A"}","h":{"n":"$p dom $i",$h$s},"a":{"n":"$p ext $i"$s}$plus}""")
        }
        ajoute(2, auj.minusDays(1), "Hier", "fl1", true, 5.5)
        ajoute(1, auj.minusDays(1), "Note", "pl", true, 8.4)
        ajoute(1, auj, "Fav", "fl1", false, 0.0, "\"i\":[\"c:espn-160\"]")
        ajoute(1, auj, "Fr", "fl1", false, 0.0, "\"fr\":true")
        ajoute(2, auj.plusDays(1), "Demain", "fl1", false, 0.0)
        File(c.filesDir, "agenda.json").writeText("""{"version":2,"du":"${auj.minusDays(3)}","au":"${auj.plusDays(7)}","competitions":{"fl1":{"nom":"Ligue 1","court":"L1","famille":"ligue","logo":"https://camelbaggy.github.io/coupes-europe/img/logos/fl1.png"},"pl":{"nom":"Premier League","court":"PL","famille":"ligue"}},"matchs":[${l.joinToString(",")}]}""")
    }

    private fun <T : View> chercher(v: View, classe: Class<T>, out: MutableList<T>): MutableList<T> {
        if (classe.isInstance(v)) out.add(classe.cast(v)!!)
        if (v is ViewGroup) for (i in 0 until v.childCount) chercher(v.getChildAt(i), classe, out)
        return out
    }

    @Test
    fun navigationParJour() {
        shell("appwidget grantbind --package ${c.packageName} --user 0")
        c.getSharedPreferences("reglages", Context.MODE_PRIVATE).edit()
            .putString("favoris-competitions", "[\"fl1\"]").putString("favoris-equipes", "[\"c:espn-160\"]").commit()
        agenda(1)
        ActivityScenario.launch(HoteActivity::class.java).use { scenario ->
            val host = AppWidgetHost(c, 7)
            val mgr = AppWidgetManager.getInstance(c)
            var id = 0
            var vue: View? = null
            scenario.onActivity { a ->
                id = host.allocateAppWidgetId()
                assertTrue(mgr.bindAppWidgetIdIfAllowed(id, ComponentName(c, MesMatchsReceiver::class.java)))
                mgr.updateAppWidgetOptions(id, Bundle().apply {
                    putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 360); putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH, 360)
                    putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT, 320); putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 320)
                    putParcelableArrayList(AppWidgetManager.OPTION_APPWIDGET_SIZES, arrayListOf(SizeF(360f, 320f)))
                })
                host.startListening()
                val h = host.createView(a, id, mgr.getAppWidgetInfo(id))
                h.setPadding(0, 0, 0, 0)
                val d = a.resources.displayMetrics.density
                a.setContentView(FrameLayout(a).apply { addView(h, FrameLayout.LayoutParams((360 * d).toInt(), (320 * d).toInt())) })
                vue = h
            }
            fun textes(): List<String> {
                var r = emptyList<String>()
                scenario.onActivity { r = chercher(vue!!, TextView::class.java, ArrayList()).filter { it.isShown }.map { it.text.toString() } }
                return r
            }
            fun toucher(cle: String) {
                scenario.onActivity {
                    val v0 = chercher(vue!!, View::class.java, ArrayList()).firstOrNull {
                        it.isShown && (it.contentDescription?.toString() == cle || (it is TextView && it.text.toString() == cle))
                    }
                    if (v0 == null) { println("ESSAI : introuvable $cle"); return@onActivity }
                    var v: View = v0
                    while (!v.hasOnClickListeners() && v.parent is View) v = v.parent as View
                    v.performClick()
                }
                Thread.sleep(2_000)
            }
            fun etape(nom: String) {
                Thread.sleep(6_000)
                shell("screencap -p /data/local/tmp/$nom.png")
                println("ESSAI $nom : ${textes().joinToString(" | ")}")
            }
            etape("aujourdhui")
            toucher("Jour précédent"); etape("hier")
            toucher("Jour suivant"); toucher("Jour suivant"); etape("demain")
            toucher("Demain"); etape("retour")
            // jour hors de l'agenda, sans réseau : message, jamais une liste d'un autre jour
            repeat(10) { toucher("Jour suivant") }
            etape("loin")
            host.stopListening()
            host.deleteAppWidgetId(id)
        }
    }
}
