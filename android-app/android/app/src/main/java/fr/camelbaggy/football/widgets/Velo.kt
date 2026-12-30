package fr.camelbaggy.football.widgets

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.temporal.ChronoUnit

/*
 * Cyclisme des widgets : lecture de la section `courses` de data/evenements.json (courses-cyclistes, evenements.py) et composition des lignes « course ».
 * Logique pure, testée sur la JVM (VeloTest). Aucune heure, jamais de « En direct » : la source ne donne que des dates et des résultats publiés.
 */

/** Sports des widgets : un autre sport ajoute une entrée ici et son icône (WidgetUi.icone). */
enum class Sport(val libelle: String) { FOOTBALL("Football"), CYCLISME("Cyclisme") }

/** Personne d'un résultat (coureur, ou équipe d'un contre-la-montre par équipes). `court` = nom de famille publié, `drapeau` flagcdn, `maillot` adresse d'image. */
data class Coureur(val id: String?, val court: String, val drapeau: String?, val maillot: String?, val rang: Int?)

data class Course(
    val cle: String,
    val id: String?,
    val nom: String,
    val du: LocalDate,
    val au: LocalDate,
    val parEtapes: Boolean,
    val tags: Set<String>,
    val jours: List<LocalDate>,
    val etape: String?,
    val jourEtape: LocalDate?,
    val etapes: Int?,
    val maillotLeader: String?,
    val jourResultat: LocalDate?,
    val vainqueur: Coureur?,
    val general: Coureur?,
    val francais: Coureur?,
    val rangs: Map<String, Int>,
    val finalVainqueur: Coureur?,
    val finalFrancais: Coureur?,
    val finalRangs: Map<String, Int>,
    val podium: List<Coureur>,
)

/** Favoris cyclisme de la page (`velo-favoris-courses` : clés « nom|PAYS » ; `velo-favoris-coureurs` : identifiant UCI -> nom). */
data class FavorisVelo(val courses: Map<String, String> = emptyMap(), val coureurs: Map<String, String> = emptyMap()) {
    val vide: Boolean get() = courses.isEmpty() && coureurs.isEmpty()

    companion object {
        const val CLE_COURSES = "velo-favoris-courses"
        const val CLE_COUREURS = "velo-favoris-coureurs"

        private fun entrees(s: String?): Map<String, String> = try {
            val res = LinkedHashMap<String, String>()
            val a = if (s.isNullOrBlank()) JSONArray() else JSONArray(s)
            for (i in 0 until a.length()) {
                val o = a.optJSONObject(i) ?: continue
                val id = o.optString("id")
                if (id.isNotEmpty()) res[id] = o.optString("n").ifEmpty { id }
            }
            res
        } catch (e: Exception) {
            emptyMap()
        }

        fun lire(courses: String?, coureurs: String?) = FavorisVelo(entrees(courses), entrees(coureurs))
    }
}

/** Partie de la deuxième ligne : maillot puis drapeau (s'ils existent) devant le texte. */
data class Segment(val texte: String, val drapeau: String? = null, val maillot: String? = null, val favori: Boolean = false)

data class LigneCourse(
    val course: Course,
    val jour: LocalDate,
    val titre: String,
    /** Étape (« ét. 5/21 », « prologue », « ét. 21/21 · final ») puis date : à droite, jamais coupées par un nom long. */
    val date: String,
    val segments: List<Segment>,
    val url: String,
    /** Course favorite, ou coureur favori dans son résultat. */
    val favorite: Boolean,
)

object Velo {
    const val BASE = "https://camelbaggy.github.io/courses-cyclistes/"
    const val URL_EVENEMENTS = BASE + "data/evenements.json"
    /** Préfixes des choix du widget « Compétition » : une course (clé d'édition) ou une catégorie (tag). */
    const val CHOIX_COURSE = "velo:c:"
    const val CHOIX_CATEGORIE = "velo:t:"
    val CATEGORIES = linkedMapOf(
        "grand_tour" to "Grands tours", "monument" to "Monuments", "championnat" to "Championnats",
        "wt" to "WorldTour", "pro" to "ProSeries", "fdj" to "FDJ United Series",
    )
    private val MOIS = arrayOf("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
    private val JOURS = arrayOf("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")

    private fun texte(o: JSONObject, k: String): String? = if (!o.has(k) || o.isNull(k)) null else o.optString(k).takeIf { it.isNotEmpty() }
    private fun jour(s: String?): LocalDate? = try { s?.let { LocalDate.parse(it) } } catch (e: Exception) { null }

    private fun coureur(o: JSONObject?): Coureur? {
        if (o == null) return null
        val nom = texte(o, "c") ?: texte(o, "n") ?: return null
        return Coureur(
            texte(o, "id"), nom, texte(o, "nat"), texte(o, "m")?.takeIf { it.startsWith("https://") },
            if (o.has("rang")) o.optInt("rang").takeIf { it > 0 } else null,
        )
    }

    private fun rangs(o: JSONObject?): Map<String, Int> {
        if (o == null) return emptyMap()
        val res = HashMap<String, Int>()
        for (k in o.keys()) o.optInt(k).takeIf { it > 0 }?.let { res[k] = it }
        return res
    }

    /** Courses publiées ; null si le document n'est pas un `evenements.json` de version 1 du cyclisme. Une course illisible est ignorée. */
    fun lire(json: String?): List<Course>? {
        if (json.isNullOrBlank()) return null
        return try {
            val racine = JSONObject(json)
            if (racine.optInt("version", 0) != 1 || racine.optString("sport") != "cyclisme") return null
            val tableau = racine.optJSONArray("courses") ?: return null
            (0 until tableau.length()).mapNotNull { course(tableau.optJSONObject(it)) }
        } catch (e: Exception) {
            null
        }
    }

    private fun course(o: JSONObject?): Course? {
        if (o == null) return null
        val nom = texte(o, "n") ?: return null
        val cle = texte(o, "k") ?: return null
        val du = jour(texte(o, "du")) ?: return null
        val au = jour(texte(o, "au")) ?: du
        val tags = o.optJSONArray("tags")?.let { a -> (0 until a.length()).map { a.optString(it) }.toSet() } ?: emptySet()
        val jours = o.optJSONArray("jours")?.let { a -> (0 until a.length()).mapNotNull { jour(a.optString(it)) } } ?: emptyList()
        val etape = o.optJSONObject("etape")
        val fin = o.optJSONObject("fin")
        val podium = o.optJSONArray("podium")?.let { a -> (0 until a.length()).mapNotNull { coureur(a.optJSONObject(it)) } } ?: emptyList()
        return Course(
            cle, texte(o, "id"), nom, du, au, texte(o, "type") == "etapes", tags, jours,
            etape?.let { texte(it, "n") }, etape?.let { jour(texte(it, "d")) },
            if (o.has("etapes")) o.optInt("etapes").takeIf { it > 0 } else null, texte(o, "maillot_leader"),
            jour(texte(o, "dv")), coureur(o.optJSONObject("v")), coureur(o.optJSONObject("gc")), coureur(o.optJSONObject("mfr")),
            rangs(o.optJSONObject("rg")), coureur(fin?.optJSONObject("v")), coureur(fin?.optJSONObject("mfr")), rangs(fin?.optJSONObject("rg")), podium,
        )
    }

    fun dateCourte(d: LocalDate): String = "${if (d.dayOfMonth == 1) "1er" else d.dayOfMonth.toString()} ${MOIS[d.monthValue - 1]}"
    fun rang(n: Int): String = if (n == 1) "1er" else "${n}e"

    fun urlCourse(c: Course): String {
        val id = c.id ?: return BASE
        val etape = c.etape?.takeIf { c.parEtapes && c.jourResultat != null }?.let { "/$it" } ?: ""
        return "${BASE}#course/$id$etape"
    }

    private fun seg(prefixe: String, p: Coureur, suffixe: String = "", maillot: Boolean = false) =
        Segment(prefixe + p.court + suffixe, p.drapeau, if (maillot) p.maillot else null)

    /** Un coureur favori est-il dans le dernier résultat publié de la course ? */
    fun coureurFavori(c: Course, f: FavorisVelo): Boolean =
        f.coureurs.keys.any { it in c.rangs || it in c.finalRangs || c.podium.any { p -> p.id == it } || c.vainqueur?.id == it }

    /** Deuxième ligne d'un résultat : vainqueur (maillot, drapeau), général, puis coureurs favoris classés, à défaut le meilleur Français. */
    private fun resultat(c: Course, f: FavorisVelo): List<Segment> {
        val final = c.finalVainqueur != null
        val res = ArrayList<Segment>()
        val dejaDits = HashSet<String>()
        fun dire(p: Coureur) { p.id?.let(dejaDits::add) }
        if (!final && c.podium.size > 1) {
            c.podium.take(3).forEachIndexed { i, p -> res.add(seg("${i + 1}. ", p, maillot = i == 0)); dire(p) }
        } else {
            val v = if (final) c.finalVainqueur else c.vainqueur
            if (v != null) { res.add(seg("1. ", v, maillot = true)); dire(v) }
            val g = c.general
            if (!final && c.parEtapes && g != null) { res.add(seg("${c.maillotLeader ?: "Général"} : ", g)); dire(g) }
        }
        val classement = if (final) c.finalRangs else c.rangs
        val favoris = f.coureurs.entries.mapNotNull { (id, nom) -> classement[id]?.let { Triple(id, nom, it) } }.sortedBy { it.third }
        val autres = favoris.filter { it.first !in dejaDits }.take(2)
        if (autres.isNotEmpty()) {
            // Le nom publié avec les favoris (complet) ; le drapeau n'est pas dans leur liste
            autres.forEach { res.add(Segment("${it.second} ${rang(it.third)}", favori = true)) }
        } else if (favoris.isEmpty()) {
            val fr = if (final) c.finalFrancais else c.francais
            val r = fr?.rang
            if (fr != null && r != null && fr.id !in dejaDits) res.add(seg("", fr, " ${rang(r)}"))
        }
        return res
    }

    /**
     * Ligne d'une course pour les widgets : le résultat du jour (ou d'après), sinon le prochain jour de course dans la semaine. `dernier` = à défaut,
     * le dernier résultat publié même passé (widget « Compétition »). Null : rien à montrer.
     */
    fun ligne(c: Course, f: FavorisVelo, aujourdhui: LocalDate, dernier: Boolean = false): LigneCourse? {
        val limite = aujourdhui.plusDays((Selection.JOURS_SEMAINE - 1).toLong())
        val dv = c.jourResultat?.takeIf { c.vainqueur != null || c.podium.isNotEmpty() || c.finalVainqueur != null }
        val prochain = c.jours.filter { !it.isBefore(aujourdhui) && !it.isAfter(limite) && (dv == null || it.isAfter(dv)) }.minOrNull()
        val jour: LocalDate
        val segments: List<Segment>
        var etape: String? = null
        var fin = false
        if (dv != null && !dv.isBefore(aujourdhui) && !dv.isAfter(limite)) {
            jour = dv
            segments = resultat(c, f)
            etape = c.etape
            fin = c.finalVainqueur != null
        } else if (prochain != null) {
            jour = prochain
            val texte = when {
                jour == c.du && jour == aujourdhui -> "Départ aujourd'hui"
                jour == c.du && jour == aujourdhui.plusDays(1) -> "Départ demain"
                jour == c.du -> "Départ ${JOURS[jour.dayOfWeek.value - 1]}"
                jour == aujourdhui -> "Pas encore de résultat"
                else -> "Étape à venir"
            }
            segments = listOf(Segment(texte))
            etape = c.etape?.takeIf { c.jourEtape == jour }
        } else if (dernier && dv != null && dv.isBefore(aujourdhui)) {
            jour = dv
            segments = resultat(c, f)
            etape = c.etape
            fin = c.finalVainqueur != null
        } else {
            return null
        }
        var droite = dateCourte(jour)
        if (c.parEtapes && etape != null) {
            val n = etape.toIntOrNull()
            val e = when {
                n == null || n == 0 -> "prologue"
                c.etapes != null -> "ét. $n/${c.etapes}"
                else -> "ét. $n"
            }
            droite = (if (fin) "$e · final" else e) + " · " + droite
        }
        return LigneCourse(c, jour, c.nom, droite, segments, urlCourse(c), c.cle in f.courses || coureurFavori(c, f))
    }

    /**
     * Parties de la deuxième ligne qui tiennent dans `largeurDp` (texte de 11 sp, `echelle` = taille de police du système ; largeur estimée) : la première
     * toujours, puis les coureurs favoris, puis les autres ; l'ordre d'affichage ne change pas.
     */
    fun tenir(segments: List<Segment>, largeurDp: Float, echelle: Float): List<Segment> {
        if (segments.size < 2) return segments
        fun largeur(s: Segment) = s.texte.length * 6f * echelle + 17f * listOfNotNull(s.maillot, s.drapeau).size + 10f * echelle
        val gardes = hashSetOf(0)
        var reste = largeurDp - largeur(segments[0])
        for (i in segments.indices.drop(1).sortedBy { if (segments[it].favori) 0 else 1 }) {
            val l = largeur(segments[i])
            if (l <= reste && gardes.size < 5) { gardes.add(i); reste -= l }
        }
        return segments.filterIndexed { i, _ -> i in gardes }
    }

    private fun trier(l: List<LigneCourse>) = l.sortedWith(compareBy({ it.jour }, { if (it.favorite) 0 else 1 }, { it.course.nom }))

    /** « Mes favoris » : les courses favorites et celles dont un coureur favori figure dans le résultat. Sans favori cycliste : rien. */
    fun mesCourses(courses: List<Course>, f: FavorisVelo, aujourdhui: LocalDate): List<LigneCourse> {
        if (f.vide) return emptyList()
        return trier(courses.filter { it.cle in f.courses || coureurFavori(it, f) }.mapNotNull { ligne(it, f, aujourdhui) })
    }

    /** Widget « Compétition » réglé sur une course ou une catégorie cycliste ; sans course cette semaine : le dernier résultat publié. */
    fun choix(courses: List<Course>, choix: String, f: FavorisVelo, aujourdhui: LocalDate): List<LigneCourse> {
        val voulues = when {
            choix.startsWith(CHOIX_COURSE) -> courses.filter { it.cle == choix.removePrefix(CHOIX_COURSE) }
            choix.startsWith(CHOIX_CATEGORIE) -> courses.filter { choix.removePrefix(CHOIX_CATEGORIE) in it.tags }
            else -> emptyList()
        }
        val semaine = voulues.mapNotNull { ligne(it, f, aujourdhui) }
        if (semaine.isNotEmpty()) return trier(semaine)
        val passees = voulues.mapNotNull { ligne(it, f, aujourdhui, dernier = true) }
        val dernier = passees.maxOfOrNull { it.jour } ?: return emptyList()
        return trier(passees.filter { ChronoUnit.DAYS.between(it.jour, dernier) == 0L })
    }

    /** Titre d'un choix cycliste : la catégorie, sinon le nom de la course (publiée ou favorite). */
    fun titreChoix(choix: String, courses: List<Course>, f: FavorisVelo): String {
        if (choix.startsWith(CHOIX_CATEGORIE)) return CATEGORIES[choix.removePrefix(CHOIX_CATEGORIE)] ?: Sport.CYCLISME.libelle
        val k = choix.removePrefix(CHOIX_COURSE)
        return courses.firstOrNull { it.cle == k }?.nom ?: f.courses[k] ?: Sport.CYCLISME.libelle
    }

    /** Intercale les courses dans la liste des matchs : sous leur jour, après le football, sous l'en-tête « Cyclisme ». */
    fun fusionner(matchs: List<ItemWidget>, courses: List<LigneCourse>, aujourdhui: LocalDate): List<ItemWidget> {
        if (courses.isEmpty()) return matchs
        // Même ordre que les matchs : aujourd'hui, puis les jours passés, puis les jours à venir
        val rang = compareBy<LocalDate> { if (it.isBefore(aujourdhui)) aujourdhui.toEpochDay() * 2 + 1 else it.toEpochDay() * 2 }.thenBy { it }
        val blocs = java.util.TreeMap<LocalDate, MutableList<ItemWidget>>(rang)
        var courant: MutableList<ItemWidget>? = null
        for (i in matchs) {
            if (i is ItemWidget.Jour) courant = blocs.getOrPut(i.date) { ArrayList() }
            courant?.add(i)
        }
        for ((j, lignes) in courses.groupBy { it.jour }) {
            val bloc = blocs.getOrPut(j) { arrayListOf<ItemWidget>(ItemWidget.Jour(j, Selection.titreJour(j, aujourdhui), Selection.urlJour(j))) }
            bloc.add(ItemWidget.Sport(j, fr.camelbaggy.football.widgets.Sport.CYCLISME, BASE))
            lignes.forEach { bloc.add(ItemWidget.Course(it)) }
        }
        return blocs.values.flatten().take(Selection.MAX_ITEMS)
    }
}
