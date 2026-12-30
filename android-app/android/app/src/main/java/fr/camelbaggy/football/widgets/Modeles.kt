package fr.camelbaggy.football.widgets

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneOffset

/*
 * Modèles et lecture de l'agenda (`agenda/agenda.json` de donnees-football, voir agenda_widgets.py et docs/application_android.md).
 * Logique pure : aucune dépendance Android hors org.json (testée sur la JVM).
 */

enum class Statut { A_VENIR, TERMINE, REPORTE, ANNULE }

/**
 * Équipe d'un match : `ids` = tous les identifiants PROUVÉS de la page (`c:<fiche>`, `n:<code>`). Agenda v2 : un club n'a qu'un LOGO (`logo`, déjà
 * la variante pour fond sombre ; `variante` = traitement à appliquer en plus : « inverse » / « halo »), le DRAPEAU ne sert que pour une sélection
 * (`selection`) ; `francais` = équipe française prouvée par l'agenda (jamais déduite ici).
 */
data class Equipe(
    val nom: String,
    val sigle: String?,
    val logo: String?,
    val drapeau: String?,
    val score: Int?,
    val ids: Set<String>,
    val variante: String? = null,
    val francais: Boolean = false,
    val selection: Boolean = false,
)

data class MatchAgenda(
    val id: String,
    val cle: String,
    val debut: Instant,
    val statut: Statut,
    val tour: String?,
    val espn: String?,
    val tab: Pair<Int, Int>?,
    val dom: Equipe,
    val ext: Equipe,
    /** `league` / `qualifying` / `knockout` quand la source le donne (agenda v2). */
    val stage: String? = null,
    /** Match terminé : note d'intérêt sur 10 et résumé vidéo, quand ils sont publiés. */
    val note: Double? = null,
    val resume: Boolean = false,
)

/** `logo` : adresse absolue publiée (celle de la page) ; `variante` = « detour » (image FIFA sur fond blanc) ; `drapeau` : pays d'une compétition nationale. */
data class CompAgenda(
    val nom: String,
    val court: String,
    val slug: String?,
    val famille: String,
    val logo: String? = null,
    val variante: String? = null,
    val drapeau: String? = null,
)

data class Agenda(val maj: String?, val competitions: Map<String, CompAgenda>, val matchs: List<MatchAgenda>) {
    /** Ajoute les résultats plus anciens (`agenda/resultats.json`) ; un match déjà dans l'agenda garde l'entrée de l'agenda. */
    fun avecResultats(anciens: Agenda?): Agenda {
        if (anciens == null) return this
        val vus = matchs.mapTo(HashSet()) { it.id }
        return copy(matchs = matchs + anciens.matchs.filter { it.statut == Statut.TERMINE && it.id !in vus })
    }
}

object AgendaJson {
    private fun texte(o: JSONObject, k: String): String? =
        if (!o.has(k) || o.isNull(k)) null else o.getString(k).takeIf { it.isNotEmpty() }

    private fun entier(o: JSONObject, k: String): Int? =
        if (!o.has(k) || o.isNull(k)) null else o.optInt(k)

    /** « 2026-12-12T05:00Z » -> instant UTC ; null si illisible. */
    fun instant(s: String?): Instant? = try {
        if (s == null) null else LocalDateTime.parse(s.removeSuffix("Z")).toInstant(ZoneOffset.UTC)
    } catch (e: Exception) {
        null
    }

    private fun equipe(o: JSONObject?): Equipe? {
        if (o == null) return null
        val nom = texte(o, "n") ?: return null
        val ids = HashSet<String>()
        val liste = o.optJSONArray("i")
        if (liste != null) for (j in 0 until liste.length()) liste.optString(j).takeIf { it.isNotEmpty() }?.let { ids.add(it) }
        return Equipe(
            nom, texte(o, "c"), texte(o, "l"), texte(o, "f"), entier(o, "s"), ids,
            variante = texte(o, "lv")?.takeIf { it == "inverse" || it == "halo" },
            francais = o.optBoolean("fr", false), selection = o.optBoolean("sel", false),
        )
    }

    /** Agenda lu ; null si le document n'est pas un agenda de version 1 ou 2 (la 2 ajoute des champs, rien n'est retiré de ceux que lit ce code). Un match illisible est ignoré (jamais deviné). */
    fun lire(json: String?): Agenda? {
        if (json.isNullOrBlank()) return null
        return try {
            val racine = JSONObject(json)
            if (racine.optInt("version", 0) !in 1..2) return null
            val comps = LinkedHashMap<String, CompAgenda>()
            racine.optJSONObject("competitions")?.let { c ->
                for (k in c.keys()) {
                    val o = c.optJSONObject(k) ?: continue
                    comps[k] = CompAgenda(
                        texte(o, "nom") ?: k, texte(o, "court") ?: k.uppercase(), texte(o, "slug"), texte(o, "famille") ?: "",
                        texte(o, "logo")?.takeIf { it.startsWith("https://") }, texte(o, "lv")?.takeIf { it == "detour" }, texte(o, "f"),
                    )
                }
            }
            val matchs = ArrayList<MatchAgenda>()
            val tableau: JSONArray = racine.optJSONArray("matchs") ?: JSONArray()
            for (i in 0 until tableau.length()) {
                val o = tableau.optJSONObject(i) ?: continue
                val debut = instant(texte(o, "d")) ?: continue
                val dom = equipe(o.optJSONObject("h")) ?: continue
                val ext = equipe(o.optJSONObject("a")) ?: continue
                val statut = when (texte(o, "s")) {
                    "F" -> Statut.TERMINE
                    "R" -> Statut.REPORTE
                    "X" -> Statut.ANNULE
                    else -> Statut.A_VENIR
                }
                val tab = o.optJSONArray("tab")?.let { if (it.length() == 2) Pair(it.optInt(0), it.optInt(1)) else null }
                matchs.add(
                    MatchAgenda(
                        texte(o, "id") ?: continue, texte(o, "k") ?: continue, debut, statut, texte(o, "t"), texte(o, "e"), tab, dom, ext,
                        texte(o, "st"),
                        note = if (o.has("n") && !o.isNull("n")) o.optDouble("n").takeIf { !it.isNaN() } else null,
                        resume = o.optBoolean("v", false),
                    )
                )
            }
            Agenda(texte(racine, "maj"), comps, matchs)
        } catch (e: Exception) {
            null
        }
    }
}

/** Favoris de la page (clés localStorage recopiées par le plugin Reglages). */
data class Favoris(val competitions: List<String>, val equipes: Set<String>, val clubsJoueurs: Set<String>) {
    val vide: Boolean get() = competitions.isEmpty() && equipes.isEmpty() && clubsJoueurs.isEmpty()

    companion object {
        const val CLE_COMPETITIONS = "favoris-competitions"
        const val CLE_EQUIPES = "favoris-equipes"
        const val CLE_JOUEURS = "favoris-joueurs"
        val CLES = setOf(CLE_COMPETITIONS, CLE_EQUIPES, CLE_JOUEURS, FavorisVelo.CLE_COURSES, FavorisVelo.CLE_COUREURS)

        private fun tableau(s: String?): JSONArray = try {
            if (s.isNullOrBlank()) JSONArray() else JSONArray(s)
        } catch (e: Exception) {
            JSONArray()
        }

        /**
         * `favoris-competitions` : tableau de clés ; `favoris-equipes` : tableau de `n:<code>` / `c:<id de fiche>` ;
         * `favoris-joueurs` : entrées `{c: fiche du club, p: id du joueur, …}` ou `{i: fiche internationale}`. Un joueur n'a un lien
         * prouvé avec une équipe que par son `c` : un joueur international (sans `c`) ne donne aucun match.
         */
        fun lire(competitions: String?, equipes: String?, joueurs: String?): Favoris {
            val comps = ArrayList<String>()
            tableau(competitions).let { for (i in 0 until it.length()) it.optString(i).takeIf { s -> s.isNotEmpty() && s !in comps }?.let(comps::add) }
            val eq = HashSet<String>()
            tableau(equipes).let { for (i in 0 until it.length()) it.optString(i).takeIf { s -> s.startsWith("n:") || s.startsWith("c:") }?.let(eq::add) }
            val clubs = HashSet<String>()
            tableau(joueurs).let {
                for (i in 0 until it.length()) {
                    val c = it.optJSONObject(i)?.optString("c").orEmpty()
                    if (c.isNotEmpty() && c != "null") clubs.add("c:$c")
                }
            }
            return Favoris(comps, eq, clubs)
        }
    }
}
