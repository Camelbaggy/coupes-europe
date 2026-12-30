package fr.camelbaggy.football.widgets

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneId

class SelectionTest {
    private val paris = ZoneId.of("Europe/Paris")
    // Dimanche 13/12/2026 12:00 UTC = 13:00 à Paris
    private val maintenant = Instant.parse("2026-12-13T12:00:00Z")

    private fun eq(nom: String, vararg ids: String, score: Int? = null) = Equipe(nom, null, null, null, score, ids.toSet())

    private fun match(
        id: String, cle: String, debut: String, statut: Statut = Statut.A_VENIR, d: Equipe, e: Equipe, espn: String? = null,
        tab: Pair<Int, Int>? = null, tour: String? = null,
    ) = MatchAgenda(id, cle, AgendaJson.instant(debut)!!, statut, tour, espn, tab, d, e)

    private val marseille = eq("Marseille", "c:52748", "c:espn-176")
    private val psg = eq("PSG", "c:52747", "c:espn-160")
    private val lens = eq("Lens", "c:espn-175")
    private val nice = eq("Nice", "c:espn-2502")

    private val matchs = listOf(
        match("m1", "fl1", "2026-12-12T20:00Z", Statut.TERMINE, marseille.copy(score = 2), nice.copy(score = 1)),                 // hier, terminé
        match("m2", "fl1", "2026-12-13T11:00Z", Statut.A_VENIR, psg, lens, espn = "900"),                                         // aujourd'hui 12:00, en cours d'après ESPN
        match("m3", "fl1", "2026-12-13T19:45Z", Statut.A_VENIR, marseille, lens),                                                  // aujourd'hui soir
        match("m4", "fl1", "2026-12-20T20:00Z", Statut.A_VENIR, nice, psg),                                                        // semaine suivante
        match("m5", "pl", "2026-12-13T15:00Z", Statut.A_VENIR, eq("Arsenal", "c:espn-359"), eq("Chelsea", "c:espn-363")),         // autre compétition
        match("m6", "fl1", "2026-12-14T20:00Z", Statut.ANNULE, nice, lens),
    )
    private val agenda = Agenda("2026-12-13T11:50Z", mapOf("fl1" to CompAgenda("Ligue 1", "L1", "fra.1", "ligue"), "pl" to CompAgenda("Premier League", "PL", "eng.1", "ligue")), matchs)

    private val direct = DirectEvent("900", EtatDirect.EN_COURS, false, "67'", false, 2, 1, "c:espn-160", "c:espn-175")

    @Test
    fun equipeFavoriteParIdentifiantProuve() {
        val psg = eq("PSG", "c:espn-160", "c:52747")
        assertTrue(Selection.favorite(psg, setOf("c:52747")))
        assertFalse(Selection.favorite(psg, setOf("c:espn-273")))
        assertFalse(Selection.favorite(psg, emptySet()))
    }

    @Test
    fun favorisSansEquipeNiCompetitionDonnentUneListeVide() {
        val f = Favoris.lire(null, null, null)
        assertTrue(f.vide)
        assertTrue(Selection.mesMatchs(agenda, f, emptyList(), true, maintenant, paris).isEmpty())
    }

    @Test
    fun lectureDesFavorisDeLaPage() {
        val f = Favoris.lire(
            """["fl1","fl1","ucl"]""", """["c:espn-176","n:FRA","x:inconnu"]""",
            """[{"n":"Mbappé","c":"espn-160","p":"123"},{"n":"Intl","i":"77"},{"n":"Sans","c":null}]""",
        )
        assertEquals(listOf("fl1", "ucl"), f.competitions)
        assertEquals(setOf("c:espn-176", "n:FRA"), f.equipes)
        assertEquals(setOf("c:espn-160"), f.clubsJoueurs) // le joueur international n'a pas de lien prouvé
        assertFalse(Favoris.lire("pas du json", "[", null).let { !it.vide })
    }

    private fun matchsDe(items: List<ItemWidget>) = items.filterIsInstance<ItemWidget.Match>().map { it.ligne }

    @Test
    fun equipeFavoriePrendSesMatchsParTousSesIdentifiants() {
        // Favori écrit avec l'id UEFA ; le match de championnat ne porte que l'id ESPN : l'agenda les relie par preuve
        val f = Favoris.lire(null, """["c:52748"]""", null)
        val l = matchsDe(Selection.mesMatchs(agenda, f, emptyList(), true, maintenant, paris))
        assertEquals(listOf("m1", "m3"), l.map { it.match.id })   // le résultat d'hier, puis aujourd'hui
    }

    @Test
    fun semaineParJourPuisParCompetition() {
        val f = Favoris.lire("""["fl1","pl"]""", null, null)
        val items = Selection.mesMatchs(agenda, f, listOf(direct), true, maintenant, paris)
        // Aujourd'hui : Ligue 1 (m2 direct, m3, groupe du club en direct d'abord par l'heure) puis Premier League (m5)
        assertEquals(
            listOf("j12/12", "cfl1", "m1", "jAujourd'hui", "cfl1", "m2", "m3", "cpl", "m5"),   // m4 (20/12) est le 8e jour : hors de la semaine
            items.map {
                when (it) {
                    is ItemWidget.Jour -> "j" + (if (it.titre == "Aujourd'hui") it.titre else "%02d/%02d".format(it.date.dayOfMonth, it.date.monthValue))
                    is ItemWidget.Comp -> "c" + it.cleComp
                    is ItemWidget.Match -> it.ligne.match.id
                    is ItemWidget.Sport, is ItemWidget.Course -> "velo"
                }
            },
        )
        val avecM4 = Selection.mesMatchs(agenda, f, listOf(direct), true, Instant.parse("2026-12-15T12:00:00Z"), paris)
        assertEquals(listOf("Hier", "Aujourd'hui"), items.filterIsInstance<ItemWidget.Jour>().map { it.titre })
        assertTrue(matchsDe(avecM4).any { it.match.id == "m4" })           // le 20/12 entre dans la semaine du 15/12
        assertEquals(EtatAffiche.DIRECT, matchsDe(items)[1].etat)
        assertEquals("20:45", matchsDe(items)[2].statut)           // 19:45 UTC = 20:45 à Paris
    }

    @Test
    fun titresDeJour() {
        val j = java.time.LocalDate.of(2026, 12, 15)
        assertEquals("Aujourd'hui", Selection.titreJour(j, j))
        assertEquals("Demain", Selection.titreJour(j.plusDays(1), j))
        assertEquals("jeudi 17/12", Selection.titreJour(j.plusDays(2), j))
    }

    @Test
    fun francaisPrioritairesDansLeJour() {
        val fr = match("a", "pl", "2026-12-13T12:00Z", Statut.A_VENIR, eq("Arsenal", "c:espn-359"), eq("Chelsea", "c:espn-363"))
        val frMatch = match("b", "fl1", "2026-12-13T18:00Z", Statut.A_VENIR, psg.copy(francais = true), lens)
        val items = Selection.semaine(listOf(fr, frMatch), emptyList(), true, maintenant, paris, true) { "u" }
        assertEquals(listOf("fl1", "pl"), items.filterIsInstance<ItemWidget.Comp>().map { it.cleComp })   // compétition avec un club français d'abord
        assertTrue(Selection.francais(frMatch))
        assertFalse(Selection.francais(fr))
    }

    @Test
    fun directDeLaVeilleResteAujourdhuiSousLesResultatsDHier() {
        val hier = match("h", "fl1", "2026-12-12T22:00Z", Statut.A_VENIR, psg, lens, espn = "900")
        val items = Selection.semaine(listOf(hier, matchs[0]), listOf(direct), true, maintenant, paris, false) { "u" }
        assertEquals(listOf("m1", "h"), matchsDe(items).map { it.match.id })
        assertEquals("Aujourd'hui", (items[2] as ItemWidget.Jour).titre)
    }

    @Test
    fun joueurFavoriSuitLeClubDeSaFiche() {
        val f = Favoris.lire(null, null, """[{"n":"Joueur","c":"52747","p":"9"}]""")
        val l = matchsDe(Selection.mesMatchs(agenda, f, emptyList(), true, maintenant, paris))
        assertEquals(listOf("m2"), l.map { it.match.id })
    }

    @Test
    fun matchAnnuleOuHorsFavorisAbsent() {
        val f = Favoris.lire("""["fl1"]""", null, null)
        val ids = matchsDe(Selection.mesMatchs(agenda, f, emptyList(), true, maintenant, paris)).map { it.match.id }
        assertFalse("m6" in ids)
        assertFalse("m5" in ids)
    }

    @Test
    fun widgetCompetitionMontreLaSemaineSansEnteteDeCompetition() {
        val v = Selection.competition(agenda, "fl1", emptyList(), true, maintenant, paris)
        assertTrue(v.none { it is ItemWidget.Comp })
        assertEquals(listOf("m1", "m2", "m3"), matchsDe(v).map { it.match.id })
        assertEquals("https://camelbaggy.github.io/coupes-europe/?c=fl1", matchsDe(v)[1].url)
        // Plus rien dans la semaine : dernier jour avec des résultats
        val tard = Instant.parse("2026-12-30T12:00:00Z")
        val v3 = Selection.competition(agenda, "fl1", emptyList(), true, tard, paris)
        assertEquals(listOf("m1"), matchsDe(v3).map { it.match.id })
        assertTrue(Selection.competition(agenda, "zzz", emptyList(), true, maintenant, paris).isEmpty())
    }

    @Test
    fun laListeSOuvreSurAujourdhui() {
        val h = listOf(28f, 44f, 28f, 44f, 44f, 44f)
        // Assez de lignes sous « Aujourd'hui » (indice 2) : on vise la dernière qui tient entière
        assertEquals(Pair<Int?, Float>(4, 0f), Defilement.calculer(h, 2, 120f))
        // Pas assez : un vide complète la liste et c'est lui qu'on vise
        assertEquals(Pair<Int?, Float>(6, 40f), Defilement.calculer(h, 2, 200f))
        // Rien au-dessus : pas de défilement
        assertEquals(Pair<Int?, Float>(null, 0f), Defilement.calculer(h, 0, 120f))
        val items = Selection.competition(agenda, "fl1", emptyList(), true, maintenant, paris)
        assertEquals(2, Defilement.debut(items, maintenant.atZone(paris).toLocalDate()))
    }

    @Test
    fun notesResumesEtResultatsPlusAnciens() {
        fun doc(vararg m: String) = AgendaJson.lire("""{"version":2,"matchs":[${m.joinToString(",")}]}""")!!
        fun un(id: String, d: String, reste: String = "") =
            """{"id":"$id","k":"fl1","d":"$d","s":"F","h":{"n":"A","s":1},"a":{"n":"B","s":0}$reste}"""
        val agenda = doc(un("1", "2026-12-12T20:00Z", ""","n":7.5,"v":true"""))
        val tout = agenda.avecResultats(doc(un("1", "2026-12-12T20:00Z"), un("0", "2026-11-01T20:00Z")))
        assertEquals(listOf("1", "0"), tout.matchs.map { it.id })
        assertEquals(7.5, tout.matchs[0].note!!, 0.0)
        assertTrue(tout.matchs[0].resume)
        assertNull(tout.matchs[1].note)
        assertFalse(tout.matchs[1].resume)
    }

    @Test
    fun logosDeClubJamaisDeDrapeauEtVariantes() {
        val club = Equipe("PSG", "PSG", "https://a/160.png", "fr", null, emptySet(), variante = "inverse", francais = true)
        assertEquals(ImageRef("https://a/160.png", "inverse"), Images.refEquipe(club))
        assertNull(Images.refEquipe(club.copy(logo = null)))                       // un club sans logo n'a pas de drapeau
        val nation = Equipe("France", null, "https://a/x.png", "fr", null, setOf("n:FRA"), selection = true)
        assertEquals(ImageRef("https://flagcdn.com/w80/fr.png"), Images.refEquipe(nation))
        assertNull(Images.refEquipe(nation.copy(drapeau = "h-urs", logo = null)))  // drapeau d'époque : rien plutôt qu'un faux drapeau
        assertEquals(ImageRef("https://x/l.png", "detour"), Images.refCompetition(CompAgenda("Coupe", "CI", null, "clubs", "https://x/l.png", "detour")))
        assertEquals(ImageRef("https://flagcdn.com/w80/gb-eng.png"), Images.refCompetition(CompAgenda("PL2", "PL2", null, "ligue", null, null, "gb-eng")))
        assertNull(Images.refCompetition(CompAgenda("X", "X", null, "clubs")))
    }

    @Test
    fun traitementsDePixels() {
        // inverse : noir -> blanc, blanc -> noir, opacité gardée
        assertEquals(0x80FFFFFF.toInt(), Pixels.inverser(0x80000000.toInt()))
        assertEquals(0xFF000000.toInt(), Pixels.inverser(0xFFFFFFFF.toInt()))
        // detour : blanc -> transparent, bleu marine -> clair, couleur vive inchangée
        assertEquals(0, Pixels.detourer(0xFFFFFFFF.toInt()) ushr 24)
        assertEquals(0xFFE2E8F0.toInt(), Pixels.detourer(0xFF1B2A4A.toInt()))
        assertEquals(0xFFE30613.toInt(), Pixels.detourer(0xFFE30613.toInt()))
    }

    @Test
    fun lectureAgendaV2() {
        val json = """{"version":2,"competitions":{"ci":{"nom":"Coupe intercontinentale","court":"CI","famille":"clubs","logo":"https://api.fifa.com/x","lv":"detour"},
          "fl1":{"nom":"Ligue 1","court":"L1","famille":"ligue","logo":"http://pas-https","f":"fr"}},
          "matchs":[{"id":"1","k":"ci","d":"2026-12-16T16:00Z","s":"A","st":"knockout",
            "h":{"n":"PSG","l":"https://a/160.png","lv":"inverse","fr":true,"i":["c:espn-160"]},"a":{"n":"Mamelodi","l":"https://a/7084.png","lv":"bizarre"}}]}"""
        val a = AgendaJson.lire(json)!!
        val m = a.matchs[0]
        assertEquals("knockout", m.stage)
        assertTrue(m.dom.francais)
        assertEquals("inverse", m.dom.variante)
        assertNull(m.ext.variante)             // traitement inconnu ignoré
        assertFalse(m.ext.francais)
        assertEquals("detour", a.competitions["ci"]?.variante)
        assertNull(a.competitions["fl1"]?.logo)
        assertEquals("fr", a.competitions["fl1"]?.drapeau)
    }

    @Test
    fun directPerimeNEstPasAffirme() {
        val f = Favoris.lire("""["fl1"]""", null, null)
        val m2 = matchsDe(Selection.mesMatchs(agenda, f, listOf(direct), false, maintenant, paris)).first { it.match.id == "m2" }
        assertEquals(EtatAffiche.A_VENIR, m2.etat)
        assertEquals("12:00", m2.statut)
        assertNull(m2.scoreDom)
    }

    @Test
    fun statutsDeDirect() {
        fun ev(h: Boolean = false, horloge: String? = null, tab: Boolean = false) = direct.copy(miTemps = h, horloge = horloge, tirsAuBut = tab)
        assertEquals("MT", Selection.libelleMinute(ev(h = true, horloge = "45'")))
        assertEquals("90'+4'", Selection.libelleMinute(ev(horloge = "90'+4'")))
        assertEquals("En direct", Selection.libelleMinute(ev(horloge = null)))
        assertEquals("En direct", Selection.libelleMinute(ev(horloge = "-")))
        assertEquals("t.a.b.", Selection.libelleMinute(ev(tab = true, horloge = "120'")))
    }

    @Test
    fun resultatTerminePorteLesTirsAuBut() {
        val m = match("t", "fl1", "2026-12-12T20:00Z", Statut.TERMINE, psg.copy(score = 1), lens.copy(score = 1), tab = Pair(4, 3))
        val l = Selection.ligne(m, emptyList(), true, maintenant, paris, "u")
        assertEquals("Terminé · t.a.b. 4-3", l.statut)
        assertEquals(1, l.scoreDom)
    }

    @Test
    fun statutsReporteEtAConfirmer() {
        val r = Selection.ligne(match("r", "fl1", "2026-12-13T19:00Z", Statut.REPORTE, psg, lens), emptyList(), true, maintenant, paris, "u")
        assertEquals("Reporté", r.statut)
        val vieux = Selection.ligne(match("v", "fl1", "2026-12-13T07:00Z", Statut.A_VENIR, psg, lens), emptyList(), true, maintenant, paris, "u")
        assertEquals("À confirmer", vieux.statut)
        assertNull(vieux.scoreDom)
        val autreJour = Selection.ligne(match("j", "fl1", "2026-12-18T20:00Z", Statut.A_VENIR, psg, lens), emptyList(), true, maintenant, paris, "u")
        assertEquals("21:00", autreJour.statut)   // le jour est dans l'en-tête de jour
    }

    @Test
    fun directTermineDEspnDonneUnResultatProvisoire() {
        val ev = direct.copy(etat = EtatDirect.TERMINE, scoreDom = 3, scoreExt = 0)
        val l = Selection.ligne(matchs[1], listOf(ev), false, maintenant, paris, "u")
        assertEquals(EtatAffiche.TERMINE, l.etat)
        assertEquals(3, l.scoreDom)
    }

    @Test
    fun directRapprocheParLesDeuxEquipesSansIdDEvenement() {
        val m = match("x", "fl1", "2026-12-13T11:00Z", Statut.A_VENIR, psg, lens)
        assertNotNull(Selection.directDe(m, listOf(direct)))
        val autre = direct.copy(idExt = "c:espn-999")
        assertNull(Selection.directDe(m, listOf(autre)))   // une seule équipe reconnue : pas de rapprochement
    }

    @Test
    fun equipesInverseesDansLeDirectSuiventLesEquipes() {
        val m = match("x", "fl1", "2026-12-13T11:00Z", Statut.A_VENIR, lens, psg)
        val ev = Selection.directDe(m, listOf(direct.copy(espnId = "inconnu")))!!
        assertEquals(1, ev.scoreDom)   // Lens (domicile de l'agenda) = extérieur d'ESPN
        assertEquals(2, ev.scoreExt)
    }

    @Test
    fun competitionsAInterrogerSeulementCellesQuiConcernent() {
        val f = Favoris.lire(null, """["c:espn-160"]""", null)
        // m2 (PSG) a commencé il y a 1 h : à interroger ; m5 (Premier League) n'est pas un favori
        val c = Selection.aInterroger(agenda, f, emptySet(), maintenant, paris)
        assertEquals(setOf(Pair("fra.1", "20261213")), c)
        // Un widget sur la Premier League l'ajoute (coup d'envoi 15:00 UTC dans 3 h : hors de l'heure à venir)
        assertEquals(setOf(Pair("fra.1", "20261213")), Selection.aInterroger(agenda, f, setOf("pl"), maintenant, paris))
        val plus = Instant.parse("2026-12-13T14:30:00Z")
        assertTrue(Pair("eng.1", "20261213") in Selection.aInterroger(agenda, f, setOf("pl"), plus, paris))
    }

    @Test
    fun suiviRapproche() {
        val f = Favoris.lire(null, """["c:espn-160"]""", null)
        assertTrue(Selection.suivreDeProche(agenda, f, emptySet(), listOf(direct), true, maintenant))
        // Direct périmé : on continue de surveiller (match commencé il y a moins de 2 h 30 sans résultat)
        assertTrue(Selection.suivreDeProche(agenda, f, emptySet(), listOf(direct), false, maintenant))
        // Équipe qui ne joue pas : rien à suivre
        assertFalse(Selection.suivreDeProche(agenda, Favoris.lire(null, """["c:espn-2502"]""", null), emptySet(), emptyList(), true, maintenant))
    }

    @Test
    fun scoreboardEspn() {
        val json = """{"events":[{"id":"900","status":{"displayClock":"67'","type":{"name":"STATUS_SECOND_HALF","state":"in"}},
          "competitions":[{"competitors":[{"homeAway":"home","score":"2","team":{"id":"160"}},{"homeAway":"away","score":"1","team":{"id":"175"}}]}]},
          {"id":"901","status":{"displayClock":"45'","type":{"name":"STATUS_HALFTIME","state":"in"}},
          "competitions":[{"competitors":[{"homeAway":"home","score":"0","team":{"id":"1"}},{"homeAway":"away","score":"0","team":{"id":"2"}}]}]},
          {"id":"902","status":{"type":{"name":"STATUS_SCHEDULED","state":"pre"}},
          "competitions":[{"competitors":[{"homeAway":"home","score":"0","team":{"id":"3"}},{"homeAway":"away","score":"0","team":{"id":"4"}}]}]},
          {"id":"903","competitions":[]}]}"""
        val l = EspnScoreboard.lire(json)
        assertEquals(3, l.size)
        assertEquals(DirectEvent("900", EtatDirect.EN_COURS, false, "67'", false, 2, 1, "c:espn-160", "c:espn-175"), l[0])
        assertTrue(l[1].miTemps)
        assertEquals(EtatDirect.PRE, l[2].etat)
        assertTrue(EspnScoreboard.lire("nimporte quoi").isEmpty())
        // Aller-retour du stockage local
        assertEquals(l, DirectEvent.listeDepuisJson(DirectEvent.listeVersJson(l)))
    }

    @Test
    fun lectureAgenda() {
        val json = """{"version":1,"maj":"2026-12-13T11:50Z","competitions":{"fl1":{"nom":"Ligue 1","court":"L1","slug":"fra.1","famille":"ligue"}},
          "matchs":[{"id":"espn-1","k":"fl1","d":"2026-12-13T19:45Z","s":"F","t":"J16","e":"1","tab":[4,3],
            "h":{"n":"Paris","c":"PSG","l":"https://a/l.png","f":"fr","s":1,"i":["c:espn-160","c:52747"]},
            "a":{"n":"Lens","i":["c:espn-175"]}},{"id":"mauvais","k":"fl1","d":"pas une date","h":{"n":"A"},"a":{"n":"B"}}]}"""
        val a = AgendaJson.lire(json)!!
        assertEquals(1, a.matchs.size)
        val m = a.matchs[0]
        assertEquals(Statut.TERMINE, m.statut)
        assertEquals(Pair(4, 3), m.tab)
        assertEquals(1, m.dom.score)
        assertNull(m.ext.score)
        assertEquals(setOf("c:espn-160", "c:52747"), m.dom.ids)
        assertEquals("fra.1", a.competitions["fl1"]?.slug)
        assertNull(AgendaJson.lire("""{"version":3,"matchs":[]}"""))
        assertNull(AgendaJson.lire("<html>"))
        assertNull(AgendaJson.lire(null))
    }

    @Test
    fun adressesOuvertesDansLAppli() {
        assertEquals("https://camelbaggy.github.io/coupes-europe/?j=2026-12-13", Selection.urlJour(java.time.LocalDate.of(2026, 12, 13)))
    }
}
