package fr.camelbaggy.football.widgets

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceModifier
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.LocalSize
import androidx.glance.action.clickable
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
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
import java.time.Instant

/** Couleurs de la page (jetons de :root d'index.html). */
object Theme {
    val fond = ColorProvider(Color(0xFF0B0F17))
    val carte = ColorProvider(Color(0xFF151C28))
    val texte = ColorProvider(Color(0xFFF1F5F9))
    val discret = ColorProvider(Color(0xFF94A3B8))
    val accent = ColorProvider(Color(0xFF38BDF8))
    val direct = ColorProvider(Color(0xFF34D399))
}

const val MAX_LIGNES = 8
private const val HAUTEUR_TITRE = 28
private const val HAUTEUR_LIGNE = 40

/** Intent qui ouvre l'appli sur une page (adresse de la page, vérifiée par MainActivity). `data` distingue les PendingIntent. */
fun intentOuvrir(c: Context, url: String): Intent =
    Intent(c, MainActivity::class.java).setAction(MainActivity.ACTION_OUVRIR).setData(Uri.parse(url))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)

fun heureMaj(ms: Long): String =
    if (ms <= 0) "" else Selection.heure(Instant.ofEpochMilli(ms), MajWidgetsWorker.PARIS)

/** Images à précharger pour des lignes : url -> bitmap (cache disque, sinon téléchargement court). */
fun chargerImages(c: Context, lignes: List<Ligne>): Map<String, Bitmap> {
    val res = HashMap<String, Bitmap>()
    for (l in lignes) for (e in listOf(l.match.dom, l.match.ext)) {
        val u = Images.urlEquipe(e) ?: continue
        if (u in res) continue
        Images.charger(c, u)?.let { res[u] = it }
    }
    return res
}

@Composable
fun ContenuWidget(
    contexte: Context,
    titre: String,
    sousTitre: String?,
    urlTitre: String,
    maj: String,
    messageVide: String,
    afficherCompetition: Boolean,
    competitions: Map<String, CompAgenda>,
    images: Map<String, Bitmap>,
    lignesPour: (Int) -> List<Ligne>,
) {
    val hauteur = LocalSize.current.height.value
    val n = ((hauteur - HAUTEUR_TITRE - 6) / HAUTEUR_LIGNE).toInt().coerceIn(1, MAX_LIGNES)
    val lignes = lignesPour(n)
    Column(
        modifier = GlanceModifier.fillMaxSize().background(Theme.fond).cornerRadius(16.dp).padding(horizontal = 8.dp, vertical = 4.dp),
    ) {
        Row(
            modifier = GlanceModifier.fillMaxWidth().height(HAUTEUR_TITRE.dp).clickable(actionStartActivity(intentOuvrir(contexte, urlTitre))),
            verticalAlignment = Alignment.Vertical.CenterVertically,
        ) {
            Text(titre, style = TextStyle(color = Theme.accent, fontSize = 13.sp, fontWeight = FontWeight.Bold), maxLines = 1)
            if (sousTitre != null) {
                Text("  $sousTitre", style = TextStyle(color = Theme.discret, fontSize = 11.sp), maxLines = 1, modifier = GlanceModifier.defaultWeight())
            } else {
                Spacer(GlanceModifier.defaultWeight())
            }
            if (maj.isNotEmpty()) Text(maj, style = TextStyle(color = Theme.discret, fontSize = 10.sp), maxLines = 1)
        }
        if (lignes.isEmpty()) {
            Box(
                modifier = GlanceModifier.fillMaxSize().clickable(actionStartActivity(intentOuvrir(contexte, urlTitre))),
                contentAlignment = Alignment.Center,
            ) {
                Text(messageVide, style = TextStyle(color = Theme.discret, fontSize = 12.sp, textAlign = TextAlign.Center))
            }
        } else {
            for (l in lignes) {
                LigneMatch(contexte, l, afficherCompetition, competitions, images)
            }
        }
    }
}

@Composable
private fun LigneMatch(contexte: Context, l: Ligne, afficherCompetition: Boolean, competitions: Map<String, CompAgenda>, images: Map<String, Bitmap>) {
    val m = l.match
    val score = if (l.scoreDom != null && l.scoreExt != null) "${l.scoreDom} - ${l.scoreExt}" else "–"
    val comp = if (afficherCompetition) competitions[m.cle]?.court?.let { "$it · " } ?: "" else ""
    val couleurStatut = if (l.etat == EtatAffiche.DIRECT) Theme.direct else Theme.discret
    Row(
        modifier = GlanceModifier.fillMaxWidth().height(HAUTEUR_LIGNE.dp).padding(vertical = 2.dp)
            .clickable(actionStartActivity(intentOuvrir(contexte, l.url))),
        verticalAlignment = Alignment.Vertical.CenterVertically,
    ) {
        Logo(images, m.dom)
        Text(m.dom.nom, style = TextStyle(color = Theme.texte, fontSize = 12.sp), maxLines = 1, modifier = GlanceModifier.defaultWeight().padding(start = 4.dp))
        Column(modifier = GlanceModifier.width(92.dp), horizontalAlignment = Alignment.Horizontal.CenterHorizontally) {
            Text(score, style = TextStyle(color = Theme.texte, fontSize = 14.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center), maxLines = 1)
            Text(
                comp + l.statut,
                style = TextStyle(color = couleurStatut, fontSize = 9.sp, textAlign = TextAlign.Center, fontWeight = if (l.etat == EtatAffiche.DIRECT) FontWeight.Bold else FontWeight.Normal),
                maxLines = 1,
            )
        }
        Text(m.ext.nom, style = TextStyle(color = Theme.texte, fontSize = 12.sp, textAlign = TextAlign.End), maxLines = 1, modifier = GlanceModifier.defaultWeight().padding(end = 4.dp))
        Logo(images, m.ext)
    }
}

@Composable
private fun Logo(images: Map<String, Bitmap>, e: Equipe) {
    val b = Images.urlEquipe(e)?.let { images[it] }
    if (b != null) Image(ImageProvider(b), contentDescription = null, modifier = GlanceModifier.size(22.dp))
    else Spacer(GlanceModifier.size(22.dp))
}
