package fr.camelbaggy.football.widgets

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/** Lignes « course » sur des extraits réels de data/evenements.json (saison 2026, produits par evenements.py à la date indiquée). */
class VeloTest {
    private fun courses(nom: String) = Velo.lire(javaClass.getResource("/velo/$nom.json")!!.readText())!!
    private fun jour(s: String) = LocalDate.parse(s)
    private val aucun = FavorisVelo()
    private fun texte(l: LigneCourse) = l.titre + " | " + l.date + " | " + l.segments.joinToString(" · ") { it.texte }
    private fun lignes(nom: String, date: String, f: FavorisVelo = aucun) = courses(nom).mapNotNull { Velo.ligne(it, f, jour(date)) }.map(::texte)

    @Test
    fun courseDUnJour() {
        assertEquals(listOf("Paris-Roubaix Hauts-de-France | 12 avr. | 1. Van Aert · Laporte 5e"), lignes("roubaix", "2026-04-12"))
        val l = Velo.ligne(courses("roubaix")[0], aucun, jour("2026-04-12"))!!
        assertTrue(l.segments[0].maillot!!.startsWith("https://pcmmod.com/") && l.segments[0].drapeau == "be")
        assertEquals("https://camelbaggy.github.io/courses-cyclistes/#course/uci-76380", l.url)
        // lendemain : la course n'est plus dans « Mes favoris » ; le widget réglé sur elle garde le dernier résultat
        assertNull(Velo.ligne(courses("roubaix")[0], aucun, jour("2026-04-13")))
        assertEquals(1, Velo.choix(courses("roubaix"), "velo:c:paris roubaix|FRA", aucun, jour("2026-04-13")).size)
        assertEquals(1, Velo.choix(courses("roubaix"), "velo:t:monument", aucun, jour("2026-04-12")).size)
        assertTrue(Velo.choix(courses("roubaix"), "velo:t:grand_tour", aucun, jour("2026-04-12")).isEmpty())
    }

    @Test
    fun etapesGeneralEtClassementFinal() {
        assertEquals(listOf("Paris-Nice | ét. 4/8 · 11 mars | 1. Vingegaard Hansen · Général : Vingegaard Hansen · Vauquelin 6e"), lignes("paris-nice", "2026-03-11"))
        assertEquals(listOf("Paris-Nice | 12 mars | Pas encore de résultat"), lignes("paris-nice", "2026-03-12"))
        assertEquals(listOf("Tour de France | ét. 5/21 · 8 juil. | 1. Kooij · Jaune : Træen · Turgis 9e"), lignes("tour-5", "2026-07-08"))
        assertEquals(listOf("Tour de France | ét. 21/21 · final · 26 juil. | 1. Pogačar · Seixas 4e"), lignes("tour-21", "2026-07-26"))
    }

    @Test
    fun avantLeDepart() {
        val c = courses("paris-nice")[0].copy(jourResultat = null, vainqueur = null, etape = null)
        assertEquals("Paris-Nice | 8 mars | Départ aujourd'hui", texte(Velo.ligne(c, aucun, jour("2026-03-08"))!!))
        assertEquals("Paris-Nice | 8 mars | Départ demain", texte(Velo.ligne(c, aucun, jour("2026-03-07"))!!))
        assertEquals("Paris-Nice | 8 mars | Départ dimanche", texte(Velo.ligne(c, aucun, jour("2026-03-05"))!!))
        assertNull(Velo.ligne(c, aucun, jour("2026-02-01")))
    }

    @Test
    fun podiumDeChampionnat() {
        val l = lignes("championnats", "2026-06-28")
        assertEquals(listOf("Championnats de France · course en ligne | 28 juin | 1. Gregoire · 2. Lapeira · 3. Delbove"), l)
    }

    @Test
    fun coureurFavoriRemplaceLeMeilleurFrancais() {
        val f = FavorisVelo.lire(null, """[{"id":"turgis-anthony-19940516","n":"Anthony Turgis"}]""")
        assertEquals(listOf("Tour de France | ét. 5/21 · 8 juil. | 1. Kooij · Jaune : Træen · Anthony Turgis 9e"), lignes("tour-5", "2026-07-08", f))
        // au classement final, le rang est celui du général ; la course apparaît dans « Mes favoris » grâce au coureur
        val s = FavorisVelo.lire(null, """[{"id":"seixas-paul-20060924","n":"Paul Seixas"}]""")
        val mes = Velo.mesCourses(courses("tour-21"), s, jour("2026-07-26"))
        assertEquals("1. Pogačar · Paul Seixas 4e", mes.single().segments.joinToString(" · ") { it.texte })
        assertTrue(mes.single().favorite)
    }

    @Test
    fun sansFavoriCyclisteRienNeChange() {
        assertTrue(Velo.mesCourses(courses("roubaix"), aucun, jour("2026-04-12")).isEmpty())
        val matchs = listOf<ItemWidget>(ItemWidget.Jour(jour("2026-04-12"), "Aujourd'hui", "u"))
        assertTrue(Velo.fusionner(matchs, emptyList(), jour("2026-04-12")) === matchs)
    }

    @Test
    fun coursesSousLeurJourApresLeFootball() {
        val f = FavorisVelo.lire("""[{"id":"paris roubaix|FRA","n":"Paris-Roubaix"}]""", null)
        val auj = jour("2026-04-11")
        val matchs = listOf<ItemWidget>(ItemWidget.Jour(auj, "Aujourd'hui", "u"), ItemWidget.Comp(auj, "fl1", "u"))
        val items = Velo.fusionner(matchs, Velo.mesCourses(courses("roubaix"), f, auj), auj)
        assertEquals(listOf("Jour", "Comp", "Jour", "Sport", "Course"), items.map { it.javaClass.simpleName })
        assertEquals("Demain", (items[2] as ItemWidget.Jour).titre)
        assertEquals(items.size, items.map { it.cle }.toSet().size)
    }

    @Test
    fun ligneEtroiteOuGrandePoliceGardeVainqueurEtFavori() {
        val s = listOf(Segment("1. Pogačar", "si", "https://m"), Segment("Jaune : Vingegaard Hansen", "dk"), Segment("Anthony Turgis 9e", favori = true))
        assertEquals(s, Velo.tenir(s, 600f, 1f))
        assertEquals(listOf(s[0], s[2]), Velo.tenir(s, 260f, 1f))
        assertEquals(listOf(s[0]), Velo.tenir(s, 150f, 1.5f))
    }

    @Test
    fun documentIllisibleOuAutreSport() {
        assertNull(Velo.lire("{"))
        assertNull(Velo.lire("""{"version":2,"sport":"cyclisme","courses":[]}"""))
        assertNull(Velo.lire("""{"version":1,"sport":"tennis","courses":[]}"""))
        assertEquals(0, Velo.lire("""{"version":1,"sport":"cyclisme","courses":[{"n":"sans date"}]}""")!!.size)
        assertTrue(FavorisVelo.lire("[3", null).vide)
    }
}
