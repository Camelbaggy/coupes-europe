package fr.camelbaggy.football.compte

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LogiqueCompteTest {
    @Test
    fun seulesLesRoutesDeCompteSontPermises() {
        assertTrue(LogiqueCompte.routeAutorisee("GET", "/compte/donnees"))
        assertTrue(LogiqueCompte.routeAutorisee("PUT", "/compte/donnees"))
        assertTrue(LogiqueCompte.routeAutorisee("DELETE", "/compte"))
        assertFalse(LogiqueCompte.routeAutorisee("DELETE", "/compte/donnees"))
        assertFalse(LogiqueCompte.routeAutorisee("POST", "/compte/donnees"))
        assertFalse(LogiqueCompte.routeAutorisee("GET", "/reglages"))
        assertFalse(LogiqueCompte.routeAutorisee("GET", "/compte/donnees/../reglages"))
        assertFalse(LogiqueCompte.routeAutorisee("GET", "https://evil.example/compte/donnees"))
        assertFalse(LogiqueCompte.routeAutorisee("GET", ""))
    }

    @Test
    fun controleDesDonneesAvantEnvoi() {
        assertNull(LogiqueCompte.verifierDonnees("""{"version":1,"maj":1800000000000,"favoris":{}}"""))
        assertNotNull(LogiqueCompte.verifierDonnees(null))
        assertNotNull(LogiqueCompte.verifierDonnees("  "))
        assertNotNull(LogiqueCompte.verifierDonnees("pas du json"))
        assertNotNull(LogiqueCompte.verifierDonnees("""{"version":2,"maj":1}"""))
        assertNotNull(LogiqueCompte.verifierDonnees("""{"version":1}"""))
        assertNotNull(LogiqueCompte.verifierDonnees("""{"version":1,"maj":1,"x":"${"a".repeat(130 * 1024)}"}"""))
    }

    @Test
    fun initialeDeLAvatar() {
        assertEquals("A", LogiqueCompte.initiale("alice Martin", "x@y.fr"))
        assertEquals("X", LogiqueCompte.initiale(null, "x@y.fr"))
        assertEquals("É", LogiqueCompte.initiale("  émilie", null))
        assertEquals("?", LogiqueCompte.initiale(null, null))
        assertEquals("?", LogiqueCompte.initiale("  ", ""))
        assertEquals("X", LogiqueCompte.initiale("", "x@y.fr"))
    }

    @Test
    fun liaisonValableSeulementPourLeMemeCompteEtLeMemeAppareil() {
        assertTrue(LogiqueCompte.estLie("u1", "a_1", "u1", "a_1"))
        assertFalse(LogiqueCompte.estLie("u1", "a_1", "u2", "a_1"))   // autre compte
        assertFalse(LogiqueCompte.estLie("u1", "a_1", "u1", "a_2"))   // notifications réactivées : nouvel appareil
        assertFalse(LogiqueCompte.estLie(null, null, "u1", "a_1"))
        assertFalse(LogiqueCompte.estLie("u1", "a_1", "u1", null))
        assertFalse(LogiqueCompte.estLie("", "", "", ""))
    }

    @Test
    fun codesDErreur() {
        assertEquals("non_authentifie", LogiqueCompte.codeErreur(401))
        assertEquals("conflit", LogiqueCompte.codeErreur(409))
        assertEquals("donnees_invalides", LogiqueCompte.codeErreur(422))
        assertEquals("serveur_occupe", LogiqueCompte.codeErreur(503))
        assertEquals("serveur", LogiqueCompte.codeErreur(500))
        assertTrue(LogiqueCompte.objetOuVide("n'importe quoi").length() == 0)
    }
}
