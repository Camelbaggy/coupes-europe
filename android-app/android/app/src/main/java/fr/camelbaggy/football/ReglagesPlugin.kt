package fr.camelbaggy.football

import android.content.Context
import fr.camelbaggy.football.widgets.Favoris
import fr.camelbaggy.football.widgets.MajWidgetsWorker
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin

/**
 * Pont page -> code natif : la page recopie ici ses favoris et réglages (gardés dans localStorage) pour que les
 * parties natives (étapes suivantes : widgets, notifications) puissent les lire sans passer par le WebView.
 * Stockage : SharedPreferences « reglages » (clé -> chaîne JSON telle que la page l'a écrite).
 */
@CapacitorPlugin(name = "Reglages")
class ReglagesPlugin : Plugin() {

    private fun prefs() = context.getSharedPreferences(NOM_PREFS, Context.MODE_PRIVATE)

    @PluginMethod
    fun enregistrer(call: PluginCall) {
        val cle = call.getString("cle")
        if (cle.isNullOrEmpty()) {
            call.reject("cle manquante")
            return
        }
        val valeur = call.getString("valeur")
        val editeur = prefs().edit()
        // valeur absente ou null = clé supprimée côté page (removeItem)
        if (valeur == null) editeur.remove(cle) else editeur.putString(cle, valeur)
        editeur.apply()
        // Favoris modifiés : les widgets se mettent à jour tout de suite (sans effet s'il n'y en a pas : la tâche s'arrête d'elle-même)
        if (cle in Favoris.CLES) {
            try {
                MajWidgetsWorker.maintenant(context)
            } catch (e: Exception) {
                // WorkManager indisponible : le passage périodique prendra le relais
            }
        }
        call.resolve()
    }

    @PluginMethod
    fun lire(call: PluginCall) {
        val cle = call.getString("cle")
        if (cle.isNullOrEmpty()) {
            call.reject("cle manquante")
            return
        }
        val resultat = JSObject()
        val valeur = prefs().getString(cle, null)
        resultat.put("valeur", valeur) // null si la clé n'existe pas
        call.resolve(resultat)
    }

    companion object {
        const val NOM_PREFS = "reglages"
    }
}
