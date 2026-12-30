package fr.camelbaggy.football.widgets

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.ColorFilter
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier

import androidx.glance.ImageProvider
import androidx.glance.LocalSize
import androidx.glance.action.ActionParameters
import androidx.glance.action.clickable
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.lazy.LazyColumn
import androidx.glance.appwidget.lazy.items
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextAlign
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import fr.camelbaggy.football.MainActivity
import fr.camelbaggy.football.R
import java.time.Instant
import java.time.LocalDate

/** Couleurs de la page (jetons de :root d'index.html) et accent de l'appli. */
object Theme {
    val fond = ColorProvider(Color(0xFF0B0F17))
    val texte = ColorProvider(Color(0xFFF1F5F9))
    val discret = ColorProvider(Color(0xFF94A3B8))
    /** Doré de l'appli : équipes FAVORITES (prioritaire sur le bleu), titre. */
    val accent = ColorProvider(Color(0xFFF5B82E))
    /** Bleu des équipes françaises (non favorites). */
    val francais = ColorProvider(Color(0xFF60A5FA))
    /** Score et minute d'un match EN DIRECT. */
    val direct = ColorProvider(Color(0xFFEF4444))
    /** Voiles discrets derrière une ligne : équipe favorite (doré, prioritaire), sinon équipe française (bleu). */
    val voileFavori = ColorProvider(Color(0x1FF5B82E))
    val voileFrancais = ColorProvider(Color(0x1F60A5FA))
    val entete = ColorProvider(Color(0xFF151C28))
    /** Pastille de la note d'intérêt : mêmes couleurs et seuils que la page (`intClasse`). */
    val encreNote = ColorProvider(Color(0xFF0B0F17))
    fun fondNote(n: Double): ColorProvider = ColorProvider(
        Color(if (n >= 8) 0xFF38BDF8 else if (n >= 6.5) 0xFF22C55E else if (n >= 5) 0xFFEAB308 else if (n >= 3.5) 0xFFF97316 else 0xFFEF4444)
    )
}

private const val HAUTEUR_TITRE = 30
private const val HAUTEUR_LIGNE = 44

/** Taille de police du système (1 = normale) : les hauteurs fixes la suivent, sinon la deuxième ligne est coupée. */
private fun echellePolice(c: Context): Float = c.resources.configuration.fontScale.coerceAtLeast(1f)

/** Intent qui ouvre l'appli sur une page (adresse de la page, vérifiée par MainActivity). `data` distingue les PendingIntent. */
fun intentOuvrir(c: Context, url: String): Intent =
    Intent(c, MainActivity::class.java).setAction(MainActivity.ACTION_OUVRIR).setData(Uri.parse(url))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)

fun heureMaj(ms: Long): String =
    if (ms <= 0) "" else Selection.heure(Instant.ofEpochMilli(ms), MajWidgetsWorker.PARIS)

/** Images d'une liste : logos / drapeaux des équipes et logos des en-têtes de compétition, plus celle du titre ; cache disque, sinon téléchargement parallèle court. */
fun chargerImages(c: Context, items: List<ItemWidget>, competitions: Map<String, CompAgenda>, titre: ImageRef?): Map<String, Bitmap> {
    val refs = LinkedHashSet<ImageRef>()
    titre?.let { refs.add(it) }
    for (it in items) when (it) {
        is ItemWidget.Match -> {
            listOf(it.ligne.match.dom, it.ligne.match.ext).forEach { e -> Images.refEquipe(e)?.let(refs::add) }
            if (it.haut) Images.refCompetition(competitions[it.ligne.match.cle])?.let(refs::add)
        }
        is ItemWidget.Comp -> Images.refCompetition(competitions[it.cleComp])?.let(refs::add)
        is ItemWidget.Course -> it.ligne.segments.forEach { s -> refsSegment(s).forEach(refs::add) }
        is ItemWidget.Jour, is ItemWidget.Sport -> Unit
    }
    return Images.chargerTout(c, refs)
}

fun refsSegment(s: Segment): List<ImageRef> =
    listOfNotNull(s.maillot?.let { ImageRef(it) }, s.drapeau?.let { Images.refDrapeau(it) })

fun icone(sport: Sport): Int = when (sport) {
    Sport.FOOTBALL -> R.drawable.ic_football
    Sport.CYCLISME -> R.drawable.ic_velo
}

/** Bouton « actualiser » : relève tout de suite l'agenda et le direct, puis redessine. */
class ActualiserCallback : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        MajWidgetsWorker.maintenant(context)
    }
}

@Composable
fun ContenuWidget(
    contexte: Context,
    titre: String,
    /** Sport du titre ; null = plusieurs sports (icône de l'appli). */
    iconeTitre: Sport?,
    logoTitre: ImageRef?,
    urlTitre: String,
    maj: String,
    messageVide: String,
    items: List<ItemWidget>,
    competitions: Map<String, CompAgenda>,
    images: Map<String, Bitmap>,
    favorisEquipes: Set<String> = emptySet(),
    jour: LocalDate,
    /** Libellé du jour entre les flèches (« Aujourd'hui », « Hier »…). */
    libelleJour: String,
    typeWidget: String,
) {
    val hauteurTitre = (HAUTEUR_TITRE * echellePolice(contexte)).dp
    Column(
        modifier = GlanceModifier.fillMaxSize().background(Theme.fond).cornerRadius(16.dp).padding(horizontal = 8.dp, vertical = 4.dp),
    ) {
        Row(modifier = GlanceModifier.fillMaxWidth().height(hauteurTitre), verticalAlignment = Alignment.Vertical.CenterVertically) {
            Row(
                modifier = GlanceModifier.defaultWeight().height(hauteurTitre).clickable(actionStartActivity(intentOuvrir(contexte, urlTitre))),
                verticalAlignment = Alignment.Vertical.CenterVertically,
            ) {
                Icone(iconeTitre?.let(::icone) ?: R.drawable.ic_stat_omniscore, iconeTitre?.libelle ?: "OmniScore", 16, Theme.accent)
                logoTitre?.let { Vignette(images, it, 18) }
                Text(
                    titre, style = TextStyle(color = Theme.accent, fontSize = 14.sp, fontWeight = FontWeight.Bold), maxLines = 1,
                    modifier = GlanceModifier.padding(start = 6.dp),
                )
            }
            if (maj.isNotEmpty()) Text(maj, style = TextStyle(color = Theme.discret, fontSize = 10.sp), maxLines = 1)
            Box(
                modifier = GlanceModifier.size(30.dp).clickable(actionRunCallback<ActualiserCallback>()),
                contentAlignment = Alignment.Center,
            ) {
                androidx.glance.Image(
                    ImageProvider(R.drawable.ic_actualiser), contentDescription = "Actualiser",
                    colorFilter = ColorFilter.tint(Theme.discret), modifier = GlanceModifier.size(16.dp),
                )
            }
        }
        Row(modifier = GlanceModifier.fillMaxWidth().height(hauteurTitre), verticalAlignment = Alignment.Vertical.CenterVertically) {
            Fleche(R.drawable.ic_gauche, "Jour précédent", typeWidget, -1)
            Box(
                modifier = GlanceModifier.defaultWeight().height(hauteurTitre).clickable(actionRunCallback<JourCallback>(JourCallback.parametres(typeWidget, 0))),
                contentAlignment = Alignment.Center,
            ) {
                Text(libelleJour, style = TextStyle(color = Theme.texte, fontSize = 13.sp, fontWeight = FontWeight.Bold), maxLines = 1)
            }
            Fleche(R.drawable.ic_droite, "Jour suivant", typeWidget, 1)
        }
        if (items.isEmpty()) {
            Box(
                modifier = GlanceModifier.fillMaxWidth().defaultWeight().clickable(actionStartActivity(intentOuvrir(contexte, urlTitre))),
                contentAlignment = Alignment.Center,
            ) {
                Text(messageVide, style = TextStyle(color = Theme.discret, fontSize = 12.sp, textAlign = TextAlign.Center))
            }
        } else {
            LazyColumn(modifier = GlanceModifier.fillMaxWidth().defaultWeight()) {
                items(items, itemId = { "$jour|${it.cle}".hashCode().toLong() }) { item ->
                    when (item) {
                        is ItemWidget.Jour -> EnteteJour(contexte, item)
                        is ItemWidget.Comp -> EnteteCompetition(contexte, item, competitions[item.cleComp], images)
                        is ItemWidget.Match -> LigneMatch(
                            contexte, item.ligne, images, favorisEquipes,
                            if (item.haut) Images.refCompetition(competitions[item.ligne.match.cle]) else null,
                        )
                        is ItemWidget.Sport -> EnteteSport(contexte, item)
                        is ItemWidget.Course -> LigneDeCourse(contexte, item.ligne, images)
                    }
                }
            }
        }
    }
}

@Composable
private fun Fleche(dessin: Int, description: String, typeWidget: String, delta: Int) {
    Box(
        modifier = GlanceModifier.size(36.dp).clickable(actionRunCallback<JourCallback>(JourCallback.parametres(typeWidget, delta))),
        contentAlignment = Alignment.Center,
    ) { Icone(dessin, description, 18, Theme.texte) }
}

@Composable
private fun Icone(dessin: Int, description: String, taille: Int, couleur: ColorProvider) {
    androidx.glance.Image(
        ImageProvider(dessin), contentDescription = description,
        colorFilter = ColorFilter.tint(couleur), modifier = GlanceModifier.size(taille.dp),
    )
}

@Composable
private fun EnteteSport(contexte: Context, s: ItemWidget.Sport) {
    Row(
        modifier = GlanceModifier.fillMaxWidth().padding(vertical = 3.dp, horizontal = 4.dp).background(Theme.entete).cornerRadius(6.dp)
            .clickable(actionStartActivity(intentOuvrir(contexte, s.url))),
        verticalAlignment = Alignment.Vertical.CenterVertically,
    ) {
        Icone(icone(s.sport), s.sport.libelle, 14, Theme.discret)
        Text(
            s.sport.libelle, style = TextStyle(color = Theme.discret, fontSize = 11.sp, fontWeight = FontWeight.Medium), maxLines = 1,
            modifier = GlanceModifier.defaultWeight().padding(start = 5.dp),
        )
    }
}

/** Ligne « course » sur deux lignes, toute la largeur : course et date, puis le résultat (maillot et drapeau devant le nom). */
@Composable
private fun LigneDeCourse(contexte: Context, l: LigneCourse, images: Map<String, Bitmap>) {
    var fond = GlanceModifier.fillMaxWidth().height((HAUTEUR_LIGNE * echellePolice(contexte)).dp).padding(vertical = 3.dp, horizontal = 6.dp)
    if (l.favorite) fond = fond.background(Theme.voileFavori).cornerRadius(6.dp)
    Column(modifier = fond.clickable(actionStartActivity(intentOuvrir(contexte, l.url)))) {
        Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.Vertical.CenterVertically) {
            Text(
                l.titre, style = TextStyle(color = if (l.favorite) Theme.accent else Theme.texte, fontSize = 12.sp, fontWeight = FontWeight.Bold), maxLines = 1,
                modifier = GlanceModifier.defaultWeight().padding(end = 6.dp),
            )
            Text(l.date, style = TextStyle(color = Theme.discret, fontSize = 10.sp), maxLines = 1)
        }
        // Une Row Glance porte 10 éléments au plus : chaque partie est groupée (maillot, drapeau, texte)
        Row(modifier = GlanceModifier.fillMaxWidth().padding(top = 2.dp), verticalAlignment = Alignment.Vertical.CenterVertically) {
            // 28 = marges du widget et de la ligne
            Velo.tenir(l.segments, LocalSize.current.width.value - 28f, echellePolice(contexte)).forEachIndexed { i, s ->
                Row(verticalAlignment = Alignment.Vertical.CenterVertically) {
                    if (i > 0) Text(" · ", style = TextStyle(color = Theme.discret, fontSize = 11.sp), maxLines = 1)
                    refsSegment(s).forEach { ref ->
                        if (images[ref.cle] != null) {
                            Vignette(images, ref, 14)
                            Spacer(GlanceModifier.width(3.dp))
                        }
                    }
                    Text(s.texte, style = TextStyle(color = Theme.discret, fontSize = 11.sp), maxLines = 1)
                }
            }
        }
    }
}

@Composable
private fun Vignette(images: Map<String, Bitmap>, ref: ImageRef?, taille: Int) {
    val b = ref?.let { images[it.cle] }
    if (b != null) androidx.glance.Image(ImageProvider(b), contentDescription = null, modifier = GlanceModifier.size(taille.dp))
    else Spacer(GlanceModifier.size(taille.dp))
}

@Composable
private fun EnteteJour(contexte: Context, j: ItemWidget.Jour) {
    Row(
        modifier = GlanceModifier.fillMaxWidth().padding(top = 8.dp, bottom = 2.dp, start = 2.dp).clickable(actionStartActivity(intentOuvrir(contexte, j.url))),
        verticalAlignment = Alignment.Vertical.CenterVertically,
    ) {
        Text(j.titre, style = TextStyle(color = Theme.texte, fontSize = 13.sp, fontWeight = FontWeight.Bold), maxLines = 1)
    }
}

@Composable
private fun EnteteCompetition(contexte: Context, c: ItemWidget.Comp, comp: CompAgenda?, images: Map<String, Bitmap>) {
    Row(
        modifier = GlanceModifier.fillMaxWidth().padding(vertical = 3.dp, horizontal = 4.dp).background(Theme.entete).cornerRadius(6.dp)
            .clickable(actionStartActivity(intentOuvrir(contexte, c.url))),
        verticalAlignment = Alignment.Vertical.CenterVertically,
    ) {
        Icone(R.drawable.ic_football, Sport.FOOTBALL.libelle, 12, Theme.discret)
        Spacer(GlanceModifier.width(5.dp))
        Vignette(images, Images.refCompetition(comp), 16)
        Text(
            comp?.nom ?: c.cleComp.uppercase(), style = TextStyle(color = Theme.discret, fontSize = 11.sp, fontWeight = FontWeight.Medium), maxLines = 1,
            modifier = GlanceModifier.defaultWeight().padding(start = 5.dp),
        )
    }
}

@Composable
private fun LigneMatch(contexte: Context, l: Ligne, images: Map<String, Bitmap>, favoris: Set<String>, logoComp: ImageRef? = null) {
    val m = l.match
    val direct = l.etat == EtatAffiche.DIRECT
    val aScore = l.scoreDom != null && l.scoreExt != null
    val principal = when {
        aScore -> "${l.scoreDom} - ${l.scoreExt}"
        l.etat == EtatAffiche.A_VENIR -> l.statut
        else -> "–"
    }
    val secondaire = if (l.etat == EtatAffiche.A_VENIR && !aScore) null else l.statut
    var fond = GlanceModifier.fillMaxWidth().height((HAUTEUR_LIGNE * echellePolice(contexte)).dp).padding(vertical = 2.dp, horizontal = 4.dp)
    val favDom = Selection.favorite(m.dom, favoris)
    val favExt = Selection.favorite(m.ext, favoris)
    if (favDom || favExt) fond = fond.background(Theme.voileFavori).cornerRadius(6.dp)
    else if (Selection.francais(m)) fond = fond.background(Theme.voileFrancais).cornerRadius(6.dp)
    Row(
        modifier = fond.clickable(actionStartActivity(intentOuvrir(contexte, l.url))),
        verticalAlignment = Alignment.Vertical.CenterVertically,
    ) {
        Vignette(images, Images.refEquipe(m.dom), 24)
        NomEquipe(m.dom, favDom, TextAlign.Start, GlanceModifier.defaultWeight().padding(start = 6.dp, end = 2.dp))
        Column(modifier = GlanceModifier.width(76.dp), horizontalAlignment = Alignment.Horizontal.CenterHorizontally) {
            Text(
                principal,
                style = TextStyle(
                    color = if (direct) Theme.direct else if (aScore) Theme.texte else Theme.discret,
                    fontSize = if (aScore) 15.sp else 13.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
                ),
                maxLines = 1,
            )
            val note = m.note.takeIf { l.etat == EtatAffiche.TERMINE }
            val resume = m.resume && l.etat == EtatAffiche.TERMINE
            if (note != null || resume) {
                PiedTermine(l.statut, note, resume, images, logoComp)
            } else if (secondaire != null) {
                Text(
                    secondaire,
                    style = TextStyle(
                        color = if (direct) Theme.direct else Theme.discret, fontSize = 9.sp, textAlign = TextAlign.Center,
                        fontWeight = if (direct) FontWeight.Bold else FontWeight.Normal,
                    ),
                    maxLines = 1,
                )
            }
        }
        NomEquipe(m.ext, favExt, TextAlign.End, GlanceModifier.defaultWeight().padding(start = 2.dp, end = 6.dp))
        Vignette(images, Images.refEquipe(m.ext), 24)
    }
}

/** Sous le score d'un match terminé : la note (à la place de « Terminé »), les tirs au but, la petite télé d'un résumé disponible. */
@Composable
private fun PiedTermine(statut: String, note: Double?, resume: Boolean, images: Map<String, Bitmap>, logoComp: ImageRef?) {
    Row(verticalAlignment = Alignment.Vertical.CenterVertically) {
        // Bloc « Matchs du jour » : de quelle compétition vient le match
        if (logoComp != null && images[logoComp.cle] != null) {
            Vignette(images, logoComp, 12)
            Spacer(GlanceModifier.width(3.dp))
        }
        if (note != null) {
            Box(modifier = GlanceModifier.background(Theme.fondNote(note)).cornerRadius(4.dp).padding(horizontal = 4.dp)) {
                Text(
                    String.format(java.util.Locale.FRANCE, "%.1f", note),
                    style = TextStyle(color = Theme.encreNote, fontSize = 9.sp, fontWeight = FontWeight.Bold), maxLines = 1,
                )
            }
        }
        // « Terminé · t.a.b. 4-3 » : avec la note ou la télé, seuls les tirs au but restent
        val texte = if (note == null) statut else statut.substringAfter("· ", "")
        if (texte.isNotEmpty()) {
            Text(texte, style = TextStyle(color = Theme.discret, fontSize = 9.sp), maxLines = 1, modifier = GlanceModifier.padding(start = 3.dp))
        }
        if (resume) {
            Spacer(GlanceModifier.width(3.dp))
            Icone(R.drawable.ic_tele, "Résumé vidéo disponible", 12, Theme.discret)
        }
    }
}

/** Équipe favorite : nom en gras et doré ; sinon équipe française : gras et bleu (la mise en avant ne passe jamais par un drapeau). */
@Composable
private fun NomEquipe(e: Equipe, favorite: Boolean, align: TextAlign, modifier: GlanceModifier) {
    Text(
        e.nom,
        style = TextStyle(
            color = if (favorite) Theme.accent else if (e.francais) Theme.francais else Theme.texte, fontSize = 12.sp, textAlign = align,
            fontWeight = if (favorite || e.francais) FontWeight.Bold else FontWeight.Normal,
        ),
        maxLines = 1, modifier = modifier,
    )
}
