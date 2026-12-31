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
        assertTrue(Selection.jour(agenda, java.time.LocalDate.of(2026, 12, 13), f, null, emptyList(), true, maintenant, paris).isEmpty())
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

    private val auj = java.time.LocalDate.of(2026, 12, 13)

    private fun liste(f: Favoris, d: java.time.LocalDate = auj, frais: Boolean = true, ag: Agenda = agenda) =
        Selection.jour(ag, d, f, null, listOf(direct), frais, maintenant, paris)

    private fun favoris(comps: String? = null, equipes: String? = null, joueurs: String? = null) = Favoris.lire(comps, equipes, joueurs)

    private fun resume(items: List<ItemWidget>) = items.map {
        when (it) {
            is ItemWidget.Jour -> it.titre
            is ItemWidget.Comp -> "c" + it.cleComp
            is ItemWidget.Match -> (if (it.haut) "^" else "") + it.ligne.match.id
            is ItemWidget.Sport, is ItemWidget.Course -> "velo"
        }
    }

    @Test
    fun unJourParCompetitionFavorite() {
        val items = liste(favoris("""["fl1","pl"]"""))
        assertEquals(listOf("cfl1", "m2", "m3", "cpl", "m5"), resume(items))
        assertEquals(EtatAffiche.DIRECT, matchsDe(items)[0].etat)
        assertEquals("20:45", matchsDe(items)[1].statut)           // 19:45 UTC = 20:45 à Paris
        assertEquals(listOf("cfl1", "m1"), resume(liste(favoris("""["fl1"]"""), auj.minusDays(1))))
        assertEquals(listOf("cfl1", "m4"), resume(liste(favoris("""["fl1"]"""), auj.plusDays(7))))   // plus de limite de 7 jours
        assertTrue(liste(favoris("""["fl1"]"""), auj.plusDays(2)).isEmpty())
        assertTrue(liste(favoris("""["fl1"]"""), auj.plusDays(1)).isEmpty())                          // annulé
    }

    @Test
    fun equipeFavoriteHorsDeSesCompetitionsEtClubDUnJoueur() {
        assertEquals(listOf("cfl1", "m3"), resume(liste(favoris(equipes = """["c:52748"]"""))))      // id UEFA relié à l'id ESPN par l'agenda
        assertEquals(listOf("cfl1", "m2"), resume(liste(favoris(joueurs = """[{"n":"Joueur","c":"52747","p":"9"}]"""))))
    }

    @Test
    fun matchsDuJourEnTeteDeToutesCompetitions() {
        fun note(id: String, cle: String, n: Double?) =
            match(id, cle, "2026-12-12T18:00Z", Statut.TERMINE, psg.copy(score = 1), lens.copy(score = 0)).copy(note = n)
        // « f » (compétition favorite) est noté 9 mais déjà montré dessous : il n'entre pas dans le bloc
        val ag = agenda.copy(matchs = listOf(note("a", "pl", 7.0), note("b", "pl", 8.5), note("c", "pl", 6.9), note("d", "fl1", null), note("f", "fl1", 9.0)))
        val items = liste(favoris("""["fl1"]"""), auj.minusDays(1), ag = ag)
        assertEquals(listOf("Matchs du jour", "^b", "^a", "cfl1", "d", "f"), resume(items))
        assertEquals("https://camelbaggy.github.io/coupes-europe/?c=pl&match=b&jour=2026-12-12", matchsDe(items)[0].url)
        assertEquals(items.size, items.map { it.cle }.toSet().size)
    }

    @Test
    fun jourChoisiRevientAAujourdhui() {
        val choix = Selection.choixJour(auj.plusDays(3), maintenant, auj)
        assertEquals(auj.plusDays(3), Selection.jourAffiche(choix, maintenant.plusSeconds(600), auj))
        assertEquals(auj, Selection.jourAffiche(choix, maintenant.plusSeconds(3600), auj))             // choix ancien
        assertEquals(auj.plusDays(1), Selection.jourAffiche(choix, maintenant, auj.plusDays(1)))        // le jour a changé
        assertEquals(auj, Selection.jourAffiche(null, maintenant, auj))
        assertEquals(auj, Selection.jourAffiche("n'importe quoi", maintenant, auj))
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
        val items = liste(favoris("""["pl","fl1"]"""), ag = agenda.copy(matchs = listOf(fr, frMatch)))
        assertEquals(listOf("fl1", "pl"), items.filterIsInstance<ItemWidget.Comp>().map { it.cleComp })   // compétition avec un club français d'abord
        assertTrue(Selection.francais(frMatch))
        assertFalse(Selection.francais(fr))
    }

    @Test
    fun directDeLaVeilleResteAujourdhui() {
        val hier = match("h", "fl1", "2026-12-12T22:00Z", Statut.A_VENIR, psg, lens, espn = "900")
        val ag = agenda.copy(matchs = listOf(hier))
        assertEquals(listOf("cfl1", "h"), resume(liste(favoris("""["fl1"]"""), ag = ag)))
        assertTrue(liste(favoris("""["fl1"]"""), auj.minusDays(1), ag = ag).isEmpty())
    }

    @Test
    fun widgetCompetitionSansEnteteNiAutresCompetitions() {
        val v = Selection.jour(agenda, auj, favoris(), "fl1", emptyList(), true, maintenant, paris)
        assertEquals(listOf("m2", "m3"), resume(v))
        assertEquals("https://camelbaggy.github.io/coupes-europe/?c=fl1", matchsDe(v)[0].url)
        assertTrue(Selection.jour(agenda, auj, favoris(), "zzz", emptyList(), true, maintenant, paris).isEmpty())
    }

    @Test
    fun notesResumesEtPeriodeCouverte() {
        val a = AgendaJson.lire("""{"version":2,"du":"2026-12-10","au":"2026-12-20","matchs":[
            {"id":"1","k":"fl1","d":"2026-12-12T20:00Z","s":"F","n":7.5,"v":true,"h":{"n":"A","s":1},"a":{"n":"B","s":0}}]}""")!!
        assertEquals(7.5, a.matchs[0].note!!, 0.0)
        assertTrue(a.matchs[0].resume)
        assertTrue(a.couvre("2026-12-10"))
        assertFalse(a.couvre("2026-12-21"))
        assertFalse(AgendaJson.lire("""{"version":2,"matchs":[]}""")!!.couvre("2026-12-12"))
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
        val m2 = matchsDe(liste(f, frais = false)).first { it.match.id == "m2" }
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
