package fr.camelbaggy.football.widgets

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Bitmap
import android.net.Uri
import android.graphics.Typeface
import android.text.SpannableString
import android.text.style.StyleSpan
import android.util.TypedValue
import android.view.View
import android.widget.RemoteViews
import androidx.annotation.RequiresApi
import fr.camelbaggy.football.MainActivity
import fr.camelbaggy.football.R
import java.time.LocalDate

/*
 * Liste d'un widget en `ListView` natif (Android 12 et plus) : contrairement à la liste Glance, elle peut s'ouvrir sur les matchs du jour,
 * les résultats précédents au-dessus. Les hauteurs de ligne sont imposées ici, pour calculer le défilement sans rien mesurer.
 */

private const val ENCRE = 0xFFF1F5F9.toInt()
private const val DISCRET = 0xFF94A3B8.toInt()
private const val ACCENT = 0xFFF5B82E.toInt()
private const val BLEU = 0xFF60A5FA.toInt()
private const val ROUGE = 0xFFEF4444.toInt()

private const val H_JOUR = 28f
private const val H_ENTETE = 26f
private const val H_LIGNE = 44f

object Defilement {
    /** Premier élément à partir d'aujourd'hui ; 0 = rien au-dessus. */
    fun debut(items: List<ItemWidget>, aujourdhui: LocalDate): Int =
        items.indexOfFirst { it is ItemWidget.Jour && !it.date.isBefore(aujourdhui) }.coerceAtLeast(0)

    /**
     * `smoothScrollToPosition` amène l'élément visé en BAS de la liste : pour que `debut` soit en haut, on vise le dernier élément qui tient
     * entier à partir de lui. S'il n'y a pas de quoi remplir la liste, un vide est ajouté en fin et visé. Renvoie (position visée, hauteur du
     * vide) ; position null = pas de défilement.
     */
    fun calculer(hauteurs: List<Float>, debut: Int, visible: Float): Pair<Int?, Float> {
        if (debut <= 0 || debut >= hauteurs.size || visible <= 0f) return Pair(null, 0f)
        val suite = hauteurs.subList(debut, hauteurs.size).sum()
        if (suite < visible) return Pair(hauteurs.size, visible - suite)
        var total = 0f
        var cible = debut
        for (i in debut until hauteurs.size) {
            total += hauteurs[i]
            if (total > visible) break
            cible = i
        }
        return Pair(cible, 0f)
    }
}

private fun hauteur(i: ItemWidget): Float = when (i) {
    is ItemWidget.Jour -> H_JOUR
    is ItemWidget.Comp, is ItemWidget.Sport -> H_ENTETE
    is ItemWidget.Match, is ItemWidget.Course -> H_LIGNE
}

private fun RemoteViews.texte(id: Int, texte: CharSequence, couleur: Int? = null) {
    setTextViewText(id, texte)
    couleur?.let { setTextColor(id, it) }
}

private fun gras(s: String): CharSequence = SpannableString(s).apply { setSpan(StyleSpan(Typeface.BOLD), 0, length, 0) }

private fun RemoteViews.voir(id: Int, visible: Boolean) = setViewVisibility(id, if (visible) View.VISIBLE else View.GONE)

private fun RemoteViews.image(id: Int, images: Map<String, Bitmap>, ref: ImageRef?, sinon: Int = View.INVISIBLE) {
    val b = ref?.let { images[it.cle] }
    if (b != null) setImageViewBitmap(id, b)
    setViewVisibility(id, if (b != null) View.VISIBLE else sinon)
}

private fun RemoteViews.icone(id: Int, dessin: Int) {
    setImageViewResource(id, dessin)
    setInt(id, "setColorFilter", DISCRET)
}

@RequiresApi(31)
private fun vue(c: Context, layout: Int, h: Float, url: String?): RemoteViews = RemoteViews(c.packageName, layout).apply {
    setViewLayoutHeight(R.id.bloc, h, TypedValue.COMPLEX_UNIT_DIP)
    if (url != null) setOnClickFillInIntent(R.id.bloc, Intent().setData(Uri.parse(url)))
}

@RequiresApi(31)
private fun ligneMatch(c: Context, v: RemoteViews, l: Ligne, images: Map<String, Bitmap>, favoris: Set<String>) {
    val m = l.match
    val direct = l.etat == EtatAffiche.DIRECT
    val aScore = l.scoreDom != null && l.scoreExt != null
    val favDom = Selection.favorite(m.dom, favoris)
    val favExt = Selection.favorite(m.ext, favoris)
    val fond = if (favDom || favExt) R.drawable.widget_fond_favori else if (Selection.francais(m)) R.drawable.widget_fond_francais else 0
    v.setInt(R.id.fond, "setBackgroundResource", fond)
    v.image(R.id.logo_dom, images, Images.refEquipe(m.dom))
    v.image(R.id.logo_ext, images, Images.refEquipe(m.ext))
    for ((id, e, fav) in listOf(Triple(R.id.nom_dom, m.dom, favDom), Triple(R.id.nom_ext, m.ext, favExt))) {
        val gras = fav || e.francais
        v.texte(id, if (gras) gras(e.nom) else e.nom, if (fav) ACCENT else if (e.francais) BLEU else ENCRE)
    }
    v.texte(
        R.id.score,
        when {
            aScore -> "${l.scoreDom} - ${l.scoreExt}"
            l.etat == EtatAffiche.A_VENIR -> l.statut
            else -> "–"
        },
        if (direct) ROUGE else if (aScore) ENCRE else DISCRET,
    )
    v.setTextViewTextSize(R.id.score, TypedValue.COMPLEX_UNIT_SP, if (aScore) 15f else 13f)
    val note = m.note.takeIf { l.etat == EtatAffiche.TERMINE }
    v.voir(R.id.note, note != null)
    if (note != null) {
        v.texte(R.id.note, String.format(java.util.Locale.FRANCE, "%.1f", note))
        v.setColorStateList(R.id.note, "setBackgroundTintList", ColorStateList.valueOf(Theme.couleurNote(note)))
    }
    // Avec la note, « Terminé » disparaît : seuls les tirs au but restent
    val statut = when {
        l.etat == EtatAffiche.A_VENIR && !aScore -> ""
        note != null -> l.statut.substringAfter("· ", "")
        else -> l.statut
    }
    v.voir(R.id.statut, statut.isNotEmpty())
    v.texte(R.id.statut, statut, if (direct) ROUGE else DISCRET)
    v.voir(R.id.tele, m.resume && l.etat == EtatAffiche.TERMINE)
}

@RequiresApi(31)
private fun element(
    c: Context, i: ItemWidget, competitions: Map<String, CompAgenda>, images: Map<String, Bitmap>, favoris: Set<String>,
    echelle: Float, largeur: Float,
): RemoteViews {
    val h = hauteur(i) * echelle
    return when (i) {
        is ItemWidget.Jour -> vue(c, R.layout.widget_ligne_jour, h, i.url).apply { texte(R.id.titre, i.titre) }
        is ItemWidget.Comp -> vue(c, R.layout.widget_ligne_comp, h, i.url).apply {
            val comp = competitions[i.cleComp]
            icone(R.id.sport, R.drawable.ic_football)
            image(R.id.logo, images, Images.refCompetition(comp))
            texte(R.id.titre, comp?.nom ?: i.cleComp.uppercase())
        }
        is ItemWidget.Sport -> vue(c, R.layout.widget_ligne_comp, h, i.url).apply {
            icone(R.id.sport, icone(i.sport))
            voir(R.id.logo, false)
            texte(R.id.titre, i.sport.libelle)
        }
        is ItemWidget.Match -> vue(c, R.layout.widget_ligne_match, h, i.ligne.url).apply { ligneMatch(c, this, i.ligne, images, favoris) }
        is ItemWidget.Course -> vue(c, R.layout.widget_ligne_course, h, i.ligne.url).apply {
            val l = i.ligne
            setInt(R.id.bloc, "setBackgroundResource", if (l.favorite) R.drawable.widget_fond_favori else 0)
            texte(R.id.titre, l.titre, if (l.favorite) ACCENT else ENCRE)
            texte(R.id.date, l.date)
            removeAllViews(R.id.segments)
            Velo.tenir(l.segments, largeur - 28f, echelle).forEachIndexed { n, s ->
                val seg = RemoteViews(c.packageName, R.layout.widget_segment)
                seg.voir(R.id.separateur, n > 0)
                seg.image(R.id.maillot, images, s.maillot?.let { ImageRef(it) }, View.GONE)
                seg.image(R.id.drapeau, images, s.drapeau?.let { Images.refDrapeau(it) }, View.GONE)
                seg.texte(R.id.texte, s.texte)
                addView(R.id.segments, seg)
            }
        }
    }
}

/** La liste complète, ouverte sur les matchs du jour. `visible` = hauteur de la liste (dp). */
@RequiresApi(31)
fun listeNative(
    c: Context, items: List<ItemWidget>, competitions: Map<String, CompAgenda>, images: Map<String, Bitmap>, favoris: Set<String>,
    aujourdhui: LocalDate, echelle: Float, largeur: Float, visible: Float,
): RemoteViews {
    val (cible, vide) = Defilement.calculer(items.map { hauteur(it) * echelle }, Defilement.debut(items, aujourdhui), visible)
    val liste = RemoteViews.RemoteCollectionItems.Builder().setHasStableIds(true).setViewTypeCount(6)
    for (i in items) liste.addItem(i.cle.hashCode().toLong(), element(c, i, competitions, images, favoris, echelle, largeur))
    if (vide > 0f) liste.addItem(Long.MIN_VALUE, vue(c, R.layout.widget_ligne_vide, vide, null))
    val modele = Intent(c, MainActivity::class.java).setAction(MainActivity.ACTION_OUVRIR)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
    return RemoteViews(c.packageName, R.layout.widget_liste).apply {
        setPendingIntentTemplate(R.id.liste, PendingIntent.getActivity(c, 0, modele, PendingIntent.FLAG_MUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
        setRemoteAdapter(R.id.liste, liste.build())
        cible?.let { setScrollPosition(R.id.liste, it) }
    }
}
