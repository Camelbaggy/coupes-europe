package fr.camelbaggy.football

import android.content.Intent
import android.os.Bundle
import androidx.activity.OnBackPressedCallback
import com.getcapacitor.BridgeActivity
import fr.camelbaggy.football.compte.ComptePlugin
import fr.camelbaggy.football.notifs.Canaux
import fr.camelbaggy.football.notifs.Enregistrement
import fr.camelbaggy.football.notifs.LienEnAttente
import fr.camelbaggy.football.notifs.Liens
import fr.camelbaggy.football.notifs.NotifsPlugin

/**
 * Activité unique : la page du dashboard (chargée à distance, voir capacitor.config.json) dans le WebView de Capacitor.
 * Les plugins locaux doivent être enregistrés AVANT super.onCreate.
 */
class MainActivity : BridgeActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        registerPlugin(ReglagesPlugin::class.java)
        registerPlugin(NotifsPlugin::class.java)
        registerPlugin(ComptePlugin::class.java)
        super.onCreate(savedInstanceState)
        LienEnAttente.pageProte = false   // activité (re)créée : le WebView recharge la page, qui se déclarera prête
        Canaux.creer(this)   // canaux (sans permission ; le serveur y envoie)
        Enregistrement.reannoncerSiNouvelleVersion(applicationContext)

        ouvrirDepuisIntent(intent)

        // Retour arrière Android = retour dans l'historique de la page (elle gère ses feuilles et popstate par pushState) ;
        // à la première page de l'historique, on ferme l'appli.
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                val webView = bridge?.webView
                if (webView != null && webView.canGoBack()) {
                    webView.goBack()
                } else {
                    isEnabled = false
                    onBackPressedDispatcher.onBackPressed()
                }
            }
        })
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        ouvrirDepuisIntent(intent)
    }

    /**
     * Ouvre une adresse de la page depuis un widget (action OUVRIR) ou une notification : appli au premier plan = intent OUVRIR posé par
     * ServiceMessages ; appli fermée = le système lance l'activité avec les clés `data` du message FCM en extras (`lien`). Seules les adresses de
     * NOS pages publiées sont suivies (jamais une adresse arbitraire : `Liens.autorise`) ; la page applique l'adresse elle-même (`window.ouvrirLien`, sans rechargement).
     */
    private fun ouvrirDepuisIntent(intent: Intent?) {
        if (intent == null) return
        val url = if (intent.action == ACTION_OUVRIR) intent.data?.toString() else intent.getStringExtra("lien")
        if (intent.action == ACTION_OUVRIR) intent.action = null // un seul traitement par intent (rotation, retour au premier plan)
        if (intent.hasExtra("lien")) intent.removeExtra("lien")
        if (!Liens.autorise(url)) return
        val webView = bridge?.webView ?: return
        LienEnAttente.poser(url)
        // Page prête (elle a appelé lienEnAttente) : elle applique l'adresse SANS recharger. Sinon le lien reste en attente et la page le prend à son démarrage.
        if (!LienEnAttente.pageProte) {
            // Repli : une page qui n'appellerait jamais lienEnAttente (ancienne page publiée) ne doit pas laisser le lien sans effet
            webView.postDelayed({ LienEnAttente.prendre()?.let { webView.loadUrl(it) } }, 15000)
            return
        }
        webView.post {
            // Autre page publiée (football <-> cyclisme) : `ouvrirLien` n'applique que les adresses de sa page, on charge donc la bonne
            if (!Liens.memePage(webView.url, url!!)) {
                LienEnAttente.prendre()
                webView.loadUrl(url)
                return@post
            }
            webView.evaluateJavascript(LienEnAttente.script(url!!)) { r ->
                when {
                    LienEnAttente.appliquee(r) -> LienEnAttente.prendre()
                    LienEnAttente.anciennePage(r) -> { LienEnAttente.prendre(); webView.loadUrl(url) }   // page publiée sans ouvrirLien : repli
                    // autre résultat (page en rechargement) : le lien reste en attente, la page le prendra à son démarrage
                }
            }
        }
    }

    companion object {
        const val ACTION_OUVRIR = "fr.camelbaggy.football.OUVRIR"
        const val BASE_PAGE = Liens.BASE_PAGE
    }
}
