package fr.camelbaggy.football.widgets

import android.content.Context
import android.content.SharedPreferences
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant

/**
 * Stockage local et réseau des widgets : agenda publié, direct ESPN, réglages. Tout échec réseau est silencieux (la dernière donnée reste),
 * aucune exception ne sort de ces fonctions.
 */
object Donnees {
    const val URL_AGENDA = "https://camelbaggy.github.io/donnees-football/agenda/agenda.json"
    const val URL_JOURS = "https://camelbaggy.github.io/donnees-football/agenda/jours/"
    const val PREFS_PAGE = "reglages"       // copie du localStorage de la page (ReglagesPlugin)
    const val PREFS_WIDGETS = "widgets"     // état propre aux widgets
    private const val CLE_MAJ = "derniere_maj"
    private const val CLE_DIRECT_T = "direct_t"
    private const val UA = "football-android-widgets/1.0 (application personnelle)"

    fun prefsPage(c: Context): SharedPreferences = c.getSharedPreferences(PREFS_PAGE, Context.MODE_PRIVATE)
    private fun prefsW(c: Context): SharedPreferences = c.getSharedPreferences(PREFS_WIDGETS, Context.MODE_PRIVATE)

    fun favoris(c: Context): Favoris = prefsPage(c).let {
        Favoris.lire(it.getString(Favoris.CLE_COMPETITIONS, null), it.getString(Favoris.CLE_EQUIPES, null), it.getString(Favoris.CLE_JOUEURS, null))
    }

    fun favorisVelo(c: Context): FavorisVelo =
        prefsPage(c).let { FavorisVelo.lire(it.getString(FavorisVelo.CLE_COURSES, null), it.getString(FavorisVelo.CLE_COUREURS, null)) }

    fun courses(c: Context): List<Course>? = try {
        Velo.lire(fichier(c, "velo.json").takeIf { it.exists() }?.readText())
    } catch (e: Exception) {
        null
    }

    /**
     * Récupère les courses publiées, au plus toutes les 25 min (passe de 30 min ; jamais au rythme de 5 min du direct). Document illisible : l'ancien
     * reste. Vrai si la donnée gardée est à jour.
     */
    fun rafraichirVelo(c: Context): Boolean {
        val f = fichier(c, "velo.json")
        if (f.exists() && System.currentTimeMillis() - f.lastModified() < 25 * 60_000L) return true
        val texte = telecharger(Velo.URL_EVENEMENTS) ?: return false
        if (Velo.lire(texte) == null) return false
        return try {
            val tmp = fichier(c, "velo.json.tmp")
            tmp.writeText(texte)
            tmp.renameTo(f)
        } catch (e: Exception) {
            false
        }
    }

    fun competitionDuWidget(c: Context, appWidgetId: Int): String? = prefsW(c).getString("comp_$appWidgetId", null)
    fun fixerCompetition(c: Context, appWidgetId: Int, cle: String) = prefsW(c).edit().putString("comp_$appWidgetId", cle).apply()
    fun oublierWidget(c: Context, appWidgetId: Int) = prefsW(c).edit().remove("comp_$appWidgetId").apply()

    private fun fichier(c: Context, nom: String) = File(c.filesDir, nom)

    fun agenda(c: Context): Agenda? = try {
        AgendaJson.lire(fichier(c, "agenda.json").takeIf { it.exists() }?.readText())
    } catch (e: Exception) {
        null
    }

    fun directs(c: Context): List<DirectEvent> = try {
        DirectEvent.listeDepuisJson(fichier(c, "direct.json").takeIf { it.exists() }?.readText())
    } catch (e: Exception) {
        emptyList()
    }

    /** Les événements « en cours » du dernier relevé ESPN sont-ils assez récents pour être affirmés ? */
    fun directsFrais(c: Context, maintenant: Instant = Instant.now()): Boolean {
        val t = prefsW(c).getLong(CLE_DIRECT_T, 0L)
        return t > 0 && maintenant.toEpochMilli() - t <= Selection.PEREMPTION_DIRECT.toMillis()
    }

    fun derniereMaj(c: Context): Long = prefsW(c).getLong(CLE_MAJ, 0L)

    /** Lecture bornée (readNBytes n'existe pas avant Android 13). */
    fun lireBorne(entree: java.io.InputStream, max: Int): ByteArray {
        val sortie = java.io.ByteArrayOutputStream()
        val tampon = ByteArray(8192)
        while (sortie.size() < max) {
            val n = entree.read(tampon, 0, minOf(tampon.size, max - sortie.size()))
            if (n < 0) break
            sortie.write(tampon, 0, n)
        }
        return sortie.toByteArray()
    }

    /** GET texte borné (3 Mo), null en cas d'erreur. */
    fun telecharger(url: String, delaiMs: Int = 10_000): String? = try {
        val cx = URL(url).openConnection() as HttpURLConnection
        cx.connectTimeout = delaiMs
        cx.readTimeout = delaiMs
        cx.setRequestProperty("User-Agent", UA)
        try {
            if (cx.responseCode != 200) null
            else cx.inputStream.use { lireBorne(it, 3_000_000).toString(Charsets.UTF_8) }
        } finally {
            cx.disconnect()
        }
    } catch (e: Exception) {
        null
    }

    /** Récupère l'agenda publié. Un document illisible ou d'une autre version ne remplace JAMAIS l'agenda gardé. */
    fun rafraichirAgenda(c: Context): Boolean {
        val texte = telecharger(URL_AGENDA) ?: return false
        if (AgendaJson.lire(texte) == null) return false
        return try {
            val tmp = fichier(c, "agenda.json.tmp")
            tmp.writeText(texte)
            tmp.renameTo(fichier(c, "agenda.json"))
        } catch (e: Exception) {
            false
        }
    }

    /**
     * Agenda pour un jour donné : l'agenda courant s'il le couvre, sinon le fichier du jour (`agenda/jours/<date>.json`, relu après 30 min ;
     * réseau). Null : jour indisponible (hors saison publiée ou pas de réseau).
     */
    fun agendaDuJour(c: Context, jour: java.time.LocalDate): Agenda? {
        val base = agenda(c)
        if (base != null && base.couvre(jour.toString())) return base
        val dossier = File(c.filesDir, "jours")
        val f = File(dossier, "$jour.json")
        var lu = if (f.exists()) AgendaJson.lire(f.readText()) else null
        if (lu == null || System.currentTimeMillis() - f.lastModified() > 30 * 60_000L) {
            val texte = telecharger("$URL_JOURS$jour.json", 8_000)
            val neuf = AgendaJson.lire(texte)
            if (neuf != null) {
                lu = neuf
                try {
                    dossier.mkdirs()
                    dossier.listFiles()?.filter { System.currentTimeMillis() - it.lastModified() > 7 * 86_400_000L }?.forEach { it.delete() }
                    f.writeText(texte!!)
                } catch (e: Exception) {
                    // disque plein : le jour est montré sans être gardé
                }
            }
        }
        val j = lu ?: return null
        return Agenda(j.maj, base?.competitions ?: emptyMap(), j.matchs, j.du, j.au)
    }

    fun urlScoreboard(slug: String, jour: String) =
        "https://site.web.api.espn.com/apis/site/v2/sports/soccer/$slug/scoreboard?dates=$jour"

    /** Relève le direct des compétitions demandées. Une compétition en échec n'écrase rien (ses anciens événements sont gardés tant qu'ils sont frais). */
    fun rafraichirDirect(c: Context, cibles: Set<Pair<String, String>>): Boolean {
        if (cibles.isEmpty()) {
            // Plus rien à suivre : on garde seulement les résultats (jamais un « en cours » périmé)
            val gardes = directs(c).filter { it.etat == EtatDirect.TERMINE }
            ecrireDirect(c, gardes)
            return true
        }
        val nouveaux = ArrayList<DirectEvent>()
        var tout = true
        for ((slug, jour) in cibles) {
            val texte = telecharger(urlScoreboard(slug, jour), 8_000)
            if (texte == null) tout = false else nouveaux.addAll(EspnScoreboard.lire(texte))
        }
        if (!tout && nouveaux.isEmpty()) return false
        val ids = nouveaux.map { it.espnId }.toSet()
        val anciens = if (tout) emptyList() else directs(c).filter { it.espnId !in ids && it.etat == EtatDirect.TERMINE }
        ecrireDirect(c, nouveaux + anciens)
        return tout
    }

    private fun ecrireDirect(c: Context, l: List<DirectEvent>) {
        try {
            fichier(c, "direct.json").writeText(DirectEvent.listeVersJson(l))
            prefsW(c).edit().putLong(CLE_DIRECT_T, System.currentTimeMillis()).apply()
        } catch (e: Exception) {
            // disque plein : le direct précédent reste
        }
    }

    fun noterMaj(c: Context) = prefsW(c).edit().putLong(CLE_MAJ, System.currentTimeMillis()).apply()
}
