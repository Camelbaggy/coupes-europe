package fr.camelbaggy.football.widgets

import org.json.JSONArray
import org.json.JSONObject
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/*
 * Logique PURE des widgets : direct ESPN superposé à l'agenda, sélection des matchs à partir des favoris, libellés de statut.
 * Testée sur la JVM (SelectionTest). Aucune valeur inventée : sans donnée de direct, un match reste « à venir » (heure) ou « terminé » (score de l'agenda).
 */

enum class EtatDirect { PRE, EN_COURS, TERMINE }

/** Un événement du scoreboard ESPN (`ids` = `c:espn-<id d'équipe ESPN>`, comme les identifiants de fiche de la page). */
data class DirectEvent(
    val espnId: String,
    val etat: EtatDirect,
    val miTemps: Boolean,
    val horloge: String?,
    val tirsAuBut: Boolean,
    val scoreDom: Int?,
    val scoreExt: Int?,
    val idDom: String,
    val idExt: String,
) {
    fun toJson(): JSONObject = JSONObject().put("e", espnId).put("s", etat.name).put("mt", miTemps).put("h", horloge ?: JSONObject.NULL)
        .put("tab", tirsAuBut).put("sd", scoreDom ?: JSONObject.NULL).put("se", scoreExt ?: JSONObject.NULL).put("d", idDom).put("x", idExt)

    companion object {
        fun depuisJson(o: JSONObject): DirectEvent? = try {
            DirectEvent(
                o.getString("e"), EtatDirect.valueOf(o.getString("s")), o.optBoolean("mt"),
                if (o.isNull("h")) null else o.getString("h"), o.optBoolean("tab"),
                if (o.isNull("sd")) null else o.getInt("sd"), if (o.isNull("se")) null else o.getInt("se"),
                o.getString("d"), o.getString("x"),
            )
        } catch (e: Exception) {
            null
        }

        fun listeVersJson(l: List<DirectEvent>): String = JSONArray().also { a -> l.forEach { a.put(it.toJson()) } }.toString()

        fun listeDepuisJson(s: String?): List<DirectEvent> = try {
            if (s.isNullOrBlank()) emptyList() else JSONArray(s).let { a -> (0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::depuisJson) } }
        } catch (e: Exception) {
            emptyList()
        }
    }
}

enum class EtatAffiche { DIRECT, TERMINE, A_VENIR, REPORTE }

data class Ligne(
    val match: MatchAgenda,
    val etat: EtatAffiche,
    val scoreDom: Int?,
    val scoreExt: Int?,
    /** Libellé court : « 67' », « MT », « Terminé », « 21:00 »… (le jour est donné par l'en-tête de jour) */
    val statut: String,
    val url: String,
)

/** Éléments d'un widget en liste : en-tête de jour, en-tête de compétition (avec son logo), ligne de match. */
sealed interface ItemWidget {
    /** Identifiant stable de l'élément dans la liste (Glance en exige un). */
    val cle: String

    data class Jour(val date: LocalDate, val titre: String, val url: String) : ItemWidget {
        override val cle get() = "j$date"
    }

    data class Comp(val jour: LocalDate, val cleComp: String, val url: String) : ItemWidget {
        override val cle get() = "c$jour|$cleComp"
    }

    /** `haut` : ligne du bloc « Matchs du jour » (le logo de la compétition y est ajouté). */
    data class Match(val ligne: Ligne, val haut: Boolean = false) : ItemWidget {
        override val cle get() = (if (haut) "t" else "m") + ligne.match.id
    }

    /** En-tête d'un sport sous son jour (autre que le football, groupé par compétition). */
    data class Sport(val jour: LocalDate, val sport: fr.camelbaggy.football.widgets.Sport, val url: String) : ItemWidget {
        override val cle get() = "s$jour|$sport"
    }

    data class Course(val ligne: LigneCourse) : ItemWidget {
        override val cle get() = "v${ligne.jour}|${ligne.course.id ?: ligne.course.cle}"
    }
}

object Selection {
    const val BASE = "https://camelbaggy.github.io/coupes-europe/"
    /** Un match « en cours » d'ESPN plus ancien que cela n'est plus affirmé (téléphone hors ligne, tâche suspendue). */
    val PEREMPTION_DIRECT: Duration = Duration.ofMinutes(20)
    /** Note à partir de laquelle un match entre dans « Matchs du jour » (`MJ_SEUIL_A_VOIR` d'index.html). */
    const val SEUIL_MATCHS_DU_JOUR = 7.0
    /** Un jour choisi avec les flèches revient à aujourd'hui après ce délai. */
    val RETOUR_AUJOURDHUI: Duration = Duration.ofMinutes(30)
    /** Garde-fou : la liste d'un widget ne dépasse jamais cette taille (limite de RemoteViews). */
    const val MAX_ITEMS = 160
    private val JOURS = arrayOf("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
    private val JOURS_LONGS = arrayOf("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
    private val MOIS = arrayOf("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")

    fun heure(i: Instant, zone: ZoneId): String = i.atZone(zone).let { "%02d:%02d".format(it.hour, it.minute) }

    fun jourCourt(d: LocalDate): String = "${JOURS[d.dayOfWeek.value - 1]} ${d.dayOfMonth} ${MOIS[d.monthValue - 1]}"

    /** « Aujourd'hui », « Demain », puis « jeudi 17/12 ». */
    fun titreJour(d: LocalDate, aujourdhui: LocalDate): String = when (d) {
        aujourdhui -> "Aujourd'hui"
        aujourdhui.plusDays(1) -> "Demain"
        aujourdhui.minusDays(1) -> "Hier"
        else -> "${JOURS_LONGS[d.dayOfWeek.value - 1]} %02d/%02d".format(d.dayOfMonth, d.monthValue)
    }

    fun urlJour(d: LocalDate): String = "$BASE?j=$d"
    fun urlCompetition(k: String): String = "$BASE?c=$k"

    /** Fiche d'un match (la page l'ouvre par-dessus la feuille de sa compétition). */
    fun urlMatch(m: MatchAgenda, jour: LocalDate): String =
        "$BASE?c=${m.cle}&match=${java.net.URLEncoder.encode(m.id, "UTF-8")}&jour=$jour" + (m.espn?.let { "&e=$it" } ?: "")

    /** Événement ESPN du match : par id d'événement, sinon les DEUX équipes reconnues par un identifiant de fiche `c:espn-…`. */
    fun directDe(m: MatchAgenda, directs: List<DirectEvent>): DirectEvent? {
        m.espn?.let { e -> directs.firstOrNull { it.espnId == e }?.let { return it } }
        return directs.firstOrNull {
            (it.idDom in m.dom.ids && it.idExt in m.ext.ids) || (it.idDom in m.ext.ids && it.idExt in m.dom.ids)
        }?.let { ev ->
            // Équipes inversées (terrain neutre) : les scores suivent les équipes, pas les côtés
            if (ev.idDom in m.dom.ids) ev else ev.copy(scoreDom = ev.scoreExt, scoreExt = ev.scoreDom, idDom = ev.idExt, idExt = ev.idDom)
        }
    }

    /** Horloge ESPN telle quelle (« 67' », « 90'+4' ») ; pas de chiffre = pas de minute. */
    fun libelleMinute(ev: DirectEvent): String = when {
        ev.tirsAuBut -> "t.a.b."
        ev.miTemps -> "MT"
        ev.horloge != null && ev.horloge.any { it.isDigit() } -> ev.horloge.trim()
        else -> "En direct"
    }

    /**
     * Ligne d'affichage d'un match : agenda + direct éventuel. `directsFrais` = les événements « en cours » sont-ils assez récents pour être affirmés ?
     */
    fun ligne(m: MatchAgenda, directs: List<DirectEvent>, directsFrais: Boolean, maintenant: Instant, zone: ZoneId, url: String): Ligne {
        val ev = directDe(m, directs)
        if (m.statut == Statut.ANNULE) return Ligne(m, EtatAffiche.REPORTE, null, null, "Annulé", url)
        if (m.statut == Statut.REPORTE) return Ligne(m, EtatAffiche.REPORTE, null, null, "Reporté", url)
        if (m.statut == Statut.TERMINE) {
            val tab = m.tab?.let { "Terminé · t.a.b. ${it.first}-${it.second}" } ?: "Terminé"
            return Ligne(m, EtatAffiche.TERMINE, m.dom.score, m.ext.score, tab, url)
        }
        if (ev != null && ev.etat == EtatDirect.EN_COURS && directsFrais) {
            return Ligne(m, EtatAffiche.DIRECT, ev.scoreDom, ev.scoreExt, libelleMinute(ev), url)
        }
        if (ev != null && ev.etat == EtatDirect.TERMINE) {
            // Résultat ESPN, provisoire tant que la collecte n'est pas passée (2 h après le coup d'envoi)
            return Ligne(m, EtatAffiche.TERMINE, ev.scoreDom, ev.scoreExt, "Terminé", url)
        }
        val texte = heure(m.debut, zone)
        // Coup d'envoi passé de plus de 3 h sans donnée : on ne devine rien
        val enRetard = Duration.between(m.debut, maintenant) > Duration.ofHours(3)
        return Ligne(m, EtatAffiche.A_VENIR, null, null, if (enRetard) "À confirmer" else texte, url)
    }

    fun pertinent(m: MatchAgenda, f: Favoris): Boolean =
        m.cle in f.competitions || m.dom.ids.any { it in f.equipes || it in f.clubsJoueurs } || m.ext.ids.any { it in f.equipes || it in f.clubsJoueurs }

    /** Équipe française mise en avant : l'agenda l'affirme (`fr`), jamais déduit du nom ou du drapeau. */
    fun francais(m: MatchAgenda): Boolean = m.dom.francais || m.ext.francais

    /** Équipe favorite : un de ses identifiants prouvés (`c:` / `n:`) figure dans les équipes favorites. */
    fun favorite(e: Equipe, equipesFavorites: Set<String>): Boolean = e.ids.any { it in equipesFavorites }

    /** Valeur gardée pour le jour choisi : « date|moment du choix|aujourd'hui au moment du choix ». */
    fun choixJour(jour: LocalDate, maintenant: Instant, aujourdhui: LocalDate): String = "$jour|${maintenant.toEpochMilli()}|$aujourdhui"

    /** Jour à montrer : celui choisi, tant que le choix est récent et du même jour ; sinon aujourd'hui. */
    fun jourAffiche(choix: String?, maintenant: Instant, aujourdhui: LocalDate): LocalDate {
        val p = choix?.split("|") ?: return aujourdhui
        if (p.size != 3 || p[2] != aujourdhui.toString()) return aujourdhui
        val t = p[1].toLongOrNull() ?: return aujourdhui
        if (maintenant.toEpochMilli() - t > RETOUR_AUJOURDHUI.toMillis()) return aujourdhui
        return try {
            LocalDate.parse(p[0])
        } catch (e: java.time.format.DateTimeParseException) {
            aujourdhui
        }
    }

    /**
     * Liste d'un widget pour UN jour (heure de Paris), présentée comme l'onglet Matchs de la page. Widget « Mes favoris » (`cle` null) : le bloc
     * « Matchs du jour » (terminés notés 7 ou plus HORS favoris, du mieux noté au moins bien), puis les matchs des favoris par compétition
     * (groupes avec une équipe française d'abord). Widget d'une compétition : ses seuls matchs. Un direct commencé la veille reste à aujourd'hui.
     */
    fun jour(
        ag: Agenda, date: LocalDate, f: Favoris, cle: String?, directs: List<DirectEvent>, directsFrais: Boolean, maintenant: Instant, zone: ZoneId,
    ): List<ItemWidget> {
        val aujourdhui = maintenant.atZone(zone).toLocalDate()
        val url = if (cle != null) urlCompetition(cle) else urlJour(date)
        val duJour = ag.matchs.filter { it.statut != Statut.ANNULE }
            .map { ligne(it, directs, directsFrais, maintenant, zone, url) }
            .filter { l ->
                val j = l.match.debut.atZone(zone).toLocalDate()
                date == if (l.etat == EtatAffiche.DIRECT && j.isBefore(aujourdhui)) aujourdhui else j
            }
            // Toucher un résultat ou un match en cours ouvre sa fiche
            .map { l ->
                if (l.etat != EtatAffiche.TERMINE && l.etat != EtatAffiche.DIRECT) l
                else l.copy(url = urlMatch(l.match, l.match.debut.atZone(zone).toLocalDate()))
            }
        val res = ArrayList<ItemWidget>()
        if (cle != null) {
            duJour.filter { it.match.cle == cle }.sortedBy { it.match.debut }.forEach { res.add(ItemWidget.Match(it)) }
        } else {
            // Seulement les matchs que les favoris ne montrent pas déjà
            val hauts = duJour.filter { !pertinent(it.match, f) && it.etat == EtatAffiche.TERMINE && (it.match.note ?: 0.0) >= SEUIL_MATCHS_DU_JOUR }
                .sortedByDescending { it.match.note }
            if (hauts.isNotEmpty()) {
                res.add(ItemWidget.Jour(date, "Matchs du jour", urlJour(date)))
                hauts.forEach { res.add(ItemWidget.Match(it, haut = true)) }
            }
            val groupes = duJour.filter { pertinent(it.match, f) }.groupBy { it.match.cle }.values
                .sortedWith(compareBy({ g -> if (g.any { francais(it.match) }) 0 else 1 }, { g -> g.minOf { it.match.debut } }))
            for (g in groupes) {
                res.add(ItemWidget.Comp(date, g[0].match.cle, urlCompetition(g[0].match.cle)))
                g.sortedBy { it.match.debut }.forEach { res.add(ItemWidget.Match(it)) }
            }
        }
        return if (res.size > MAX_ITEMS) res.take(MAX_ITEMS) else res
    }

    /**
     * Compétitions ESPN à interroger : (slug, jour de Paris AAAAMMJJ) pour les matchs pertinents « à venir » dont le coup d'envoi est dans l'heure
     * qui vient ou a eu lieu il y a moins de 4 h (ceux déjà terminés pour l'agenda n'ont plus de direct à suivre).
     */
    fun aInterroger(
        ag: Agenda, f: Favoris, competitionsWidgets: Set<String>, maintenant: Instant, zone: ZoneId,
    ): Set<Pair<String, String>> {
        val res = LinkedHashSet<Pair<String, String>>()
        for (m in ag.matchs) {
            if (m.statut != Statut.A_VENIR) continue
            if (!(pertinent(m, f) || m.cle in competitionsWidgets)) continue
            val slug = ag.competitions[m.cle]?.slug ?: continue
            val ecart = Duration.between(maintenant, m.debut)
            if (ecart > Duration.ofMinutes(60) || ecart < Duration.ofHours(-4)) continue
            res.add(Pair(slug, m.debut.atZone(zone).toLocalDate().toString().replace("-", "")))
        }
        return res
    }

    /** Faut-il rechaîner une mise à jour dans 5 min ? Oui si un match qui nous concerne est en cours ou commence dans les 10 min. */
    fun suivreDeProche(
        ag: Agenda, f: Favoris, competitionsWidgets: Set<String>, directs: List<DirectEvent>, directsFrais: Boolean, maintenant: Instant,
    ): Boolean = ag.matchs.any { m ->
        m.statut == Statut.A_VENIR && (pertinent(m, f) || m.cle in competitionsWidgets) && run {
            val ev = directDe(m, directs)
            when {
                ev != null && ev.etat == EtatDirect.TERMINE -> false
                ev != null && ev.etat == EtatDirect.EN_COURS && directsFrais -> true
                // Pas (ou plus) de direct fiable : on surveille de 10 min avant le coup d'envoi jusqu'à 2 h 30 après
                else -> Duration.between(maintenant, m.debut).let { it <= Duration.ofMinutes(10) && it >= Duration.ofMinutes(-150) } &&
                    ag.competitions[m.cle]?.slug != null
            }
        }
    }
}

/** Lecture du JSON du scoreboard ESPN (`events[].status.type.state` pre / in / post). */
object EspnScoreboard {
    fun lire(json: String?): List<DirectEvent> {
        if (json.isNullOrBlank()) return emptyList()
        return try {
            val events = JSONObject(json).optJSONArray("events") ?: return emptyList()
            (0 until events.length()).mapNotNull { i -> evenement(events.optJSONObject(i)) }
        } catch (e: Exception) {
            emptyList()
        }
    }

    private fun evenement(e: JSONObject?): DirectEvent? {
        if (e == null) return null
        val id = e.optString("id").takeIf { it.isNotEmpty() } ?: return null
        val type = e.optJSONObject("status")?.optJSONObject("type")
        val etat = when (type?.optString("state")) {
            "in" -> EtatDirect.EN_COURS
            "post" -> EtatDirect.TERMINE
            else -> EtatDirect.PRE
        }
        val nom = type?.optString("name").orEmpty()
        val comps = e.optJSONArray("competitions")?.optJSONObject(0)?.optJSONArray("competitors") ?: return null
        var dom: JSONObject? = null
        var ext: JSONObject? = null
        for (j in 0 until comps.length()) {
            val c = comps.optJSONObject(j) ?: continue
            when (c.optString("homeAway")) {
                "home" -> dom = c
                "away" -> ext = c
            }
        }
        if (dom == null || ext == null) return null
        fun score(c: JSONObject): Int? = c.optString("score").toIntOrNull()
        fun equipe(c: JSONObject): String? = c.optJSONObject("team")?.optString("id")?.takeIf { it.isNotEmpty() }?.let { "c:espn-$it" }
        val horloge = e.optJSONObject("status")?.optString("displayClock")?.takeIf { it.isNotBlank() && it != "0'" }
        return DirectEvent(
            id, etat, nom == "STATUS_HALFTIME", horloge, nom == "STATUS_SHOOTOUT",
            score(dom), score(ext), equipe(dom) ?: return null, equipe(ext) ?: return null,
        )
    }
}
