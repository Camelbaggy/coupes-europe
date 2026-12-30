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

    private fun agenda(hier: Int, jour: Int, demain: Int) {
        val l = ArrayList<String>()
        fun ajoute(n: Int, d: LocalDate, fini: Boolean, p: String) = repeat(n) { i ->
            val score = if (fini) ",\"s\":$i" else ""
            val plus = if (fini) ",\"n\":${3.0 + i % 6},\"v\":${i % 2 == 0}" else ""
            l.add("""{"id":"$p$i","k":"fl1","d":"${d}T${10 + i % 10}:00Z","s":"${if (fini) "F" else "A"}","h":{"n":"$p dom $i"$score},"a":{"n":"$p ext $i"$score}$plus}""")
        }
        ajoute(hier, auj.minusDays(1), true, "Veille")
        ajoute(jour, auj, false, "Jour")
        ajoute(demain, auj.plusDays(1), false, "Demain")
        File(c.filesDir, "agenda.json").writeText("""{"version":2,"competitions":{"fl1":{"nom":"Ligue 1","court":"L1","famille":"ligue"}},"matchs":[${l.joinToString(",")}]}""")
        File(c.filesDir, "resultats.json").delete()
    }

    private fun <T : View> chercher(v: View, classe: Class<T>, out: MutableList<T>): MutableList<T> {
        if (classe.isInstance(v)) out.add(classe.cast(v)!!)
        if (v is ViewGroup) for (i in 0 until v.childCount) chercher(v.getChildAt(i), classe, out)
        return out
    }

    private fun essai(nom: String, hier: Int, jour: Int, demain: Int) {
        shell("appwidget grantbind --package ${c.packageName} --user 0")
        c.getSharedPreferences("reglages", Context.MODE_PRIVATE).edit().putString("favoris-competitions", "[\"fl1\"]").commit()
        agenda(hier, jour, demain)
        ActivityScenario.launch(HoteActivity::class.java).use { scenario ->
            val host = AppWidgetHost(c, 7)
            val mgr = AppWidgetManager.getInstance(c)
            var id = 0
            var vue: View? = null
            scenario.onActivity { a ->
                id = host.allocateAppWidgetId()
                val provider = ComponentName(c, MesMatchsReceiver::class.java)
                assertTrue(mgr.bindAppWidgetIdIfAllowed(id, provider))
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
            fun mesure(etape: String) {
                Thread.sleep(8_000)
                shell("screencap -p /data/local/tmp/$nom-$etape.png")
                scenario.onActivity {
                    val liste = chercher(vue!!, ListView::class.java, ArrayList()).firstOrNull()
                    if (liste == null) { println("ESSAI $nom $etape : pas de liste"); return@onActivity }
                    val textes = chercher(liste, TextView::class.java, ArrayList()).filter { it.isShown }
                    val pos = IntArray(2).also { liste.getLocationOnScreen(it) }
                    val titre = textes.firstOrNull { it.text.toString() == "Aujourd'hui" }
                    val y = titre?.let { t -> IntArray(2).also { t.getLocationOnScreen(it) }[1] - pos[1] }
                    val d = it.resources.displayMetrics.density
                    println("ESSAI $nom $etape : vue=${System.identityHashCode(liste)} premier=${liste.firstVisiblePosition} total=${liste.count} aujourdhui=${y?.div(d)}")
                }
            }
            fun maj() = runBlocking { MesMatchsWidget().update(c, GlanceAppWidgetManager(c).getGlanceIdBy(id)) }
            mesure("pose")
            agenda(hier, jour, demain)
            maj()
            mesure("maj1")
            // Nicolas fait défiler jusqu'en haut, puis le widget se rafraîchit
            scenario.onActivity { chercher(vue!!, ListView::class.java, ArrayList()).firstOrNull()?.setSelection(0) }
            agenda(hier + 1, jour, demain)
            maj()
            mesure("maj2")
            if (nom == "court2") {
                val suivi = inst.addMonitor(fr.camelbaggy.football.MainActivity::class.java.name, null, false)
                scenario.onActivity {
                    val liste = chercher(vue!!, ListView::class.java, ArrayList()).first()
                    val t = chercher(liste, TextView::class.java, ArrayList()).first { it.isShown && it.text.toString().startsWith("Jour dom") }
                    var v: View = t
                    while (!v.hasOnClickListeners() && v.parent is View) v = v.parent as View
                    println("ESSAI toucher : cible=${v.javaClass.simpleName} ${v.performClick()}")
                }
                val a = inst.waitForMonitorWithTimeout(suivi, 8_000)
                println("ESSAI toucher : ouvert=${a != null} url=${a?.intent?.dataString}")
                a?.finish()
            }
            host.stopListening()
            host.deleteAppWidgetId(id)
        }
    }

    @Test fun a_plein() = essai("plein", 8, 4, 8)

    @Test fun b_court() = essai("court", 8, 1, 0)

    @Test fun c_veille() = essai("veille", 20, 6, 0)

    @Test fun d_court() = essai("court2", 8, 1, 0)
}
