package fr.camelbaggy.football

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
}
