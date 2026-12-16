package fr.camelbaggy.football

import android.content.Intent
import android.os.Bundle
import androidx.activity.OnBackPressedCallback
import com.getcapacitor.BridgeActivity
import fr.camelbaggy.football.compte.ComptePlugin
import fr.camelbaggy.football.notifs.Canaux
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
        Canaux.creer(this)   // canal `evenements_match` (sans permission ; le serveur y envoie)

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
     * NOTRE page publiée sont suivies (jamais une adresse arbitraire : `Liens.autorise`) ; le WebView navigue après le chargement initial de Capacitor.
     */
    private fun ouvrirDepuisIntent(intent: Intent?) {
        if (intent == null) return
        val url = if (intent.action == ACTION_OUVRIR) intent.data?.toString() else intent.getStringExtra("lien")
        if (intent.action == ACTION_OUVRIR) intent.action = null // un seul traitement par intent (rotation, retour au premier plan)
        if (intent.hasExtra("lien")) intent.removeExtra("lien")
        if (!Liens.autorise(url)) return
        val webView = bridge?.webView ?: return
        webView.post { webView.loadUrl(url!!) }
    }

    companion object {
        const val ACTION_OUVRIR = "fr.camelbaggy.football.OUVRIR"
        const val BASE_PAGE = Liens.BASE_PAGE
    }
}
