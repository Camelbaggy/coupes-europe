package fr.camelbaggy.football

import android.content.Intent
import android.os.Bundle
import androidx.activity.OnBackPressedCallback
import com.getcapacitor.BridgeActivity

/**
 * Activité unique : la page du dashboard (chargée à distance, voir capacitor.config.json) dans le WebView de Capacitor.
 * Les plugins locaux doivent être enregistrés AVANT super.onCreate.
 */
class MainActivity : BridgeActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        registerPlugin(ReglagesPlugin::class.java)
        super.onCreate(savedInstanceState)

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
     * Un widget touche une ligne : l'intent porte l'adresse de la page à ouvrir. Seules les adresses de NOTRE page publiée sont suivies
     * (jamais une adresse arbitraire) ; le WebView navigue après le chargement initial de Capacitor.
     */
    private fun ouvrirDepuisIntent(intent: Intent?) {
        if (intent?.action != ACTION_OUVRIR) return
        val url = intent.data?.toString() ?: return
        if (!url.startsWith(BASE_PAGE)) return
        intent.action = null // un seul traitement par intent (rotation, retour au premier plan)
        val webView = bridge?.webView ?: return
        webView.post { webView.loadUrl(url) }
    }

    companion object {
        const val ACTION_OUVRIR = "fr.camelbaggy.football.OUVRIR"
        const val BASE_PAGE = "https://camelbaggy.github.io/coupes-europe/"
    }
}
