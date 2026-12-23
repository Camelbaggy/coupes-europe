package fr.camelbaggy.football.notifs

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LogiqueTest {
    @Test
    fun liensAutorisesSeulementSurLaPagePubliee() {
        assertTrue(Liens.autorise("https://camelbaggy.github.io/coupes-europe/?c=ucl"))
        assertTrue(Liens.autorise("https://camelbaggy.github.io/coupes-europe/"))
        assertFalse(Liens.autorise(null))
        assertFalse(Liens.autorise(""))
        assertFalse(Liens.autorise("http://camelbaggy.github.io/coupes-europe/?c=ucl"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io/autre/?c=ucl"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io.evil.example/coupes-europe/"))
        assertFalse(Liens.autorise("https://evil.example/?u=https://camelbaggy.github.io/coupes-europe/"))
        assertFalse(Liens.autorise("javascript:alert(1)"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io/coupes-europe/?c=ucl\nHost: x"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io/coupes-europe/\\..\\x"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io/coupes-europe/" + "a".repeat(2100)))
    }

    @Test
    fun lienDepuisLesDonneesFcm() {
        val ok = mapOf("lien" to "https://camelbaggy.github.io/coupes-europe/?c=fl1", "type" to "but")
        assertEquals("https://camelbaggy.github.io/coupes-europe/?c=fl1", Liens.depuisData(ok))
        assertNull(Liens.depuisData(mapOf("lien" to "https://evil.example/")))
        assertNull(Liens.depuisData(mapOf("type" to "but")))
        assertNull(Liens.depuisData(null))
    }

    @Test
    fun enTeteEtCorpsDEnregistrement() {
        assertEquals("Appareil a_0123456789abcdef.SECRET", ApiNotifs.enteteAppareil("a_0123456789abcdef", "SECRET"))
        val o = JSONObject(ApiNotifs.corpsEnregistrement("jeton:123", "1.0.4"))
        assertEquals(setOf("jeton_fcm", "plateforme", "version_appli"), o.keys().asSequence().toSet())
        assertEquals("android", o.getString("plateforme"))
        // version absente : la capacité reste annoncée ; version trop longue : tronquée à 32 caractères (limite du serveur)
        assertEquals("+c2", JSONObject(ApiNotifs.corpsEnregistrement("j", null)).getString("version_appli"))
        assertEquals(32, JSONObject(ApiNotifs.corpsEnregistrement("j", "v".repeat(50))).getString("version_appli").length)
    }

    @Test
    fun identiteLueDansLaReponse() {
        val i = ApiNotifs.lireIdentite("""{"appareil_id":"a_00ff00ff00ff00ff","secret":"abc","cree":true}""")
        assertNotNull(i)
        assertEquals("a_00ff00ff00ff00ff", i!!.id)
        assertEquals("abc", i.secret)
        assertNull(ApiNotifs.lireIdentite("""{"appareil_id":"a_00ff00ff00ff00ff","cree":false}""")!!.secret)
        assertNull(ApiNotifs.lireIdentite("pas du json"))
        assertNull(ApiNotifs.lireIdentite("{}"))
    }

    @Test
    fun controleDesReglagesAvantEnvoi() {
        assertNull(ApiNotifs.verifierReglages("""{"version":2,"regles":[{"type":"competition","comp":"ucl","niveau":"resume"}]}"""))
        assertNotNull(ApiNotifs.verifierReglages(null))
        assertNotNull(ApiNotifs.verifierReglages("  "))
        assertNotNull(ApiNotifs.verifierReglages("[1]"))
        assertNotNull(ApiNotifs.verifierReglages("""{"version":1,"competitions":["ucl"]}"""))   // l'appli envoie la version 2 (le serveur migre encore la 1)
        assertNotNull(ApiNotifs.verifierReglages("""{"competitions":[]}"""))
        val gros = """{"version":2,"x":"${"a".repeat(65 * 1024)}"}"""
        assertNotNull(ApiNotifs.verifierReglages(gros))
    }

    @Test
    fun erreursDuServeur() {
        assertEquals("non_authentifie", ApiNotifs.codeErreur(401))
        assertEquals("reglages_invalides", ApiNotifs.codeErreur(422))
        assertEquals("reglages_invalides", ApiNotifs.codeErreur(413))
        assertEquals("capacite_atteinte", ApiNotifs.codeErreur(503))
        assertEquals("serveur", ApiNotifs.codeErreur(500))
        assertEquals("champ inconnu « x » ; version : 1 attendue",
            ApiNotifs.detailsErreur("""{"erreur":"reglages_invalides","message":"m","details":["champ inconnu « x »","version : 1 attendue"]}"""))
        assertEquals("réglages refusés", ApiNotifs.detailsErreur("""{"message":"réglages refusés"}"""))
        assertEquals("", ApiNotifs.detailsErreur("<html>"))
    }

    @Test
    fun lienEnAttentePoseUneFoisEtRefuseLesAdressesEtrangeres() {
        LienEnAttente.prendre()
        LienEnAttente.poser("https://evil.example/")
        assertNull(LienEnAttente.prendre())
        LienEnAttente.poser("https://camelbaggy.github.io/coupes-europe/?c=uecl&match=espn-401915627")
        assertEquals("https://camelbaggy.github.io/coupes-europe/?c=uecl&match=espn-401915627", LienEnAttente.prendre())
        assertNull(LienEnAttente.prendre())
    }

    @Test
    fun scriptOuvrirLienEncodeLAdresseEtResultats() {
        val s = LienEnAttente.script("https://camelbaggy.github.io/coupes-europe/?c=ucl&match=espn-1")
        assertTrue(s.contains("window.ouvrirLien(\"https:\\/\\/camelbaggy.github.io\\/coupes-europe\\/?c=ucl&match=espn-1\")") || s.contains("window.ouvrirLien(\"https://camelbaggy.github.io/coupes-europe/?c=ucl&match=espn-1\")"))
        assertTrue(LienEnAttente.appliquee("true"))
        assertFalse(LienEnAttente.appliquee("null"))
        assertTrue(LienEnAttente.anciennePage("false"))
        assertFalse(LienEnAttente.anciennePage("null"))
    }

    @Test
    fun liensDesDeuxPagesSeulement() {
        assertTrue(Liens.autorise("https://camelbaggy.github.io/courses-cyclistes/"))
        assertTrue(Liens.autorise("https://camelbaggy.github.io/courses-cyclistes/#course/uci-76399/5"))
        assertTrue(Liens.autorise("https://camelbaggy.github.io/coupes-europe/?velo=course/uci-76399"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io/courses-cyclistes-archives/"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io/courses-cyclistes/../autre/"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io/courses-cyclistes/data/evenements.json"))
        assertFalse(Liens.autorise("https://camelbaggy.github.io/coupes-europe/%2e%2e/autre/"))
        assertTrue(Liens.memePage("https://camelbaggy.github.io/coupes-europe/?j=2026-04-12", "https://camelbaggy.github.io/coupes-europe/?c=ucl"))
        assertFalse(Liens.memePage("https://camelbaggy.github.io/coupes-europe/", "https://camelbaggy.github.io/courses-cyclistes/#/"))
        assertFalse(Liens.memePage(null, "https://camelbaggy.github.io/coupes-europe/"))
    }

    @Test
    fun versionAnnonceeAvecCapacites() {
        assertEquals("1.0.42+c2", ApiNotifs.versionAnnoncee("1.0.42"))
        assertEquals(32, ApiNotifs.versionAnnoncee("x".repeat(40)).length)
        assertTrue(ApiNotifs.versionAnnoncee(null).endsWith("+c2"))
    }
}
