# Application Android

Demande du propriétaire (15/12/2026) : transformer le dashboard en application Android. Décisions : (1) enveloppe **Capacitor** + code natif **Kotlin**
pour les ajouts ; (2) plus tard, serveur **Cloudflare Workers** + **Firebase Cloud Messaging** pour les notifications, connexion Google par **Firebase Auth** ;
(3) diffusion par **APK signé publié dans les Releases GitHub** (pas de Play Store). Quatre étapes ; seule la première est livrée.

## Architecture d'ensemble

```
index.html (GitHub Pages) ──charge──▶ WebView Capacitor ──pont `Reglages`──▶ SharedPreferences ──▶ widgets / notifications (natif)
                                                                                      ▲
Cloudflare Workers (cron 1 min, D1) ──FCM HTTP v1──▶ service de messages Firebase ────┘ (étape 3)
```

Principe : l'appli ne contient PAS la page. Elle charge l'adresse publiée (`server.url`), donc toute modification d'`index.html` est visible
au prochain lancement sans reconstruire l'APK. Un nouvel APK n'est nécessaire que pour changer l'enveloppe native (plugins, icône, permissions, widgets…).

### Étape 1 : application de base (LIVRÉE)

- Dossier `android-app/` : projet Capacitor 8.7.1 (`@capacitor/core`, `@capacitor/cli`, `@capacitor/android`, versions exactes, `package-lock.json` commité).
  Capacitor 9.2.0 existe mais exige Node 24 ; la ligne 8 (Node >= 22, Java 21) a été retenue.
- `capacitor.config.json` : `appId` `fr.camelbaggy.football`, nom « Football », `server.url` = `https://camelbaggy.github.io/coupes-europe/`
  (page publiée du dépôt ; les données de donnees-football sont sur le même hôte), `allowNavigation` = `camelbaggy.github.io` seulement (ESPN, flagcdn…
  ne sont que des requêtes `fetch` / images de la page, pas des navigations ; les liens externes s'ouvrent dans le navigateur), barre d'état sombre
  (`SystemBars` style DARK), fond `#0b0f17`.
- **Page de secours hors ligne** : `www/index.html` (« Pas de connexion », bouton Réessayer, même thème sombre), affichée par `server.errorPath` quand la
  page publiée ne se charge pas ; elle recharge seule au retour du réseau. L'adresse y est répétée (garder identique à `server.url`).
- **Icône et écran de lancement** : `android-app/outils/generer_icones.py` (Python stdlib seulement, aucune image tierce) dessine un ballon sur le fond sombre de
  la page et écrit les `mipmap-*` (icône classique, ronde, premier plan adaptatif) et les `splash.png`. Environ 2 min ; à relancer seulement pour changer le dessin :
  `cd android-app && python outils/generer_icones.py`.
- **Retour arrière** : `MainActivity.kt` rappelle `WebView.goBack()` tant que l'historique de la page n'est pas vide (la page gère ses feuilles et `popstate` avec `pushState`),
  sinon ferme l'appli.
- **Pont `Reglages`** (Kotlin, `ReglagesPlugin.kt`, enregistré dans `MainActivity`) : `enregistrer({cle, valeur})` écrit une chaîne dans les SharedPreferences `reglages`
  (`valeur: null` supprime la clé), `lire({cle})` renvoie `{valeur}` (`null` si absente). Côté page : bloc `// ===== APPLI ANDROID : début / fin =====` d'`index.html`.
  Seulement si `window.Capacitor.isNativePlatform()` est vrai, il recopie vers le plugin TOUT ce que la page garde dans localStorage (`favoris-competitions`,
  `favoris-equipes`, `favoris-joueurs`, `transferts-filtres`, sections ouvertes…) au lancement puis à chaque `setItem` / `removeItem` / `clear` (enveloppe de
  `Storage.prototype`, original appelé d'abord, doublons ignorés, erreurs du pont avalées). Hors de l'appli : aucun effet. Les valeurs sont les chaînes JSON de la page :
  les parties natives les relisent telles quelles.
- Versions : `versionCode` = numéro du run, `versionName` = `1.0.<run>` (propriétés Gradle `versionCodeApp` / `versionNameApp`) ; développement : 1 / `1.0.0-dev`.
- Workflow `.github/workflows/android.yml` : dispatch + push sur `main` touchant `android-app/**` ; Node 22, Java 21, `npm ci`, `npx cap sync android`, `./gradlew assembleRelease`
  (signé) ou `assembleDebug` (secrets absents : avertissement dans le journal, publié en pré-version) ; Release GitHub `android-v1.0.<run>` avec l'APK (`gh release create`, API REST),
  seulement sur `main` ; l'APK est aussi gardé 30 jours comme artefact du run (utile sur une branche).
- Essais : `node tools/test_android_pont.js http://localhost:8812` (Playwright, faux `window.Capacitor` ; serveur `python tools/serveur_essai.py 8812`) ; contrôle des workflows
  `python tools/verifier_workflows.py`.

### Étape 2 : widgets (à faire)

Widgets **Jetpack Glance** alimentés par les réglages du pont (favoris : équipes, compétitions, joueurs) : prochain match / dernier résultat de l'équipe favorite, matchs du jour.
Rafraîchissement par **WorkManager** (périodique, 15 à 30 min, le minimum d'Android est 15) qui lit les mêmes fichiers publiés que la page (pas de donnée recopiée dans l'appli),
plus des mises à jour poussées pendant les matchs (message de données FCM de l'étape 3 : score, minute) pour ne pas attendre le cycle de WorkManager. Même règle cardinale que la page :
aucune valeur inventée, un champ absent reste vide.

### Étape 3 : serveur de notifications (à faire)

- **Cloudflare Workers**, déclencheur planifié (cron) **chaque minute**, base **D1** (abonnements : jeton FCM, réglages, filtres, dernier état connu par match).
- Le Worker ne sonde que les compétitions qui ont **un match du jour ET au moins un abonné concerné** ; sinon il sort sans requête. **Limite de 50 sous-requêtes par exécution** sur
  l'offre gratuite : budget compté dans le code (un scoreboard par compétition active, un `summary` seulement pour les matchs suivis qui ont changé), priorité aux matchs
  de clubs favoris, reste reporté à la minute suivante ; D1 comptée comme sous-requêtes aussi.
- Envoi par **FCM HTTP v1** (jeton OAuth du compte de service, mis en cache) ; messages de notification pour les événements, messages de données pour les widgets.
- **Réglages de notification** (par abonné) : coup d'envoi, chaque but, mi-temps, résultat final, carton rouge, compositions ; **filtres** : équipes, joueurs, compétitions ;
  option « **seulement les équipes françaises en compétition continentale** » (clubs `countryCode == "FRA"` en LDC / LE / LC, comme `direct_clubs.py`).
- Cohabite avec les alertes ntfy actuelles (`direct_clubs.py`, notification commune du jour) sans les remplacer tant que l'appli n'est pas adoptée.

### Étape 4 : connexion et synchronisation (à faire)

**Firebase Auth** avec connexion Google ; les réglages (favoris, filtres, abonnements) sont synchronisés entre appareils côté serveur (D1) en plus des SharedPreferences locales ;
le jeton FCM est rattaché au compte. La page reste utilisable sans connexion.

## Installer l'APK

1. Sur GitHub, ouvrir les **Releases** du dépôt, dernière version `android-v1.0.<n>`, télécharger `football-1.0.<n>.apk` (une pré-version `-debug` = construction sans signature).
2. Sur le téléphone, ouvrir le fichier ; autoriser l'installation d'applications depuis cette source (Chrome / Fichiers) si Android le demande.
3. Mise à jour : installer le nouvel APK par-dessus (même signature et `versionCode` plus grand). Une pré-version de débogage ne se met pas à jour par-dessus une version signée :
   désinstaller d'abord. La page elle-même se met à jour seule.

## Secrets et signature

Secrets du dépôt (Settings > Secrets and variables > Actions) :

| Secret | Contenu |
|---|---|
| `ANDROID_KEYSTORE_B64` | keystore au format JKS / PKCS12 encodé en base64 (`base64 -w0 football.keystore`) |
| `ANDROID_KEYSTORE_MDP` | mot de passe du keystore |
| `ANDROID_CLE_ALIAS` | alias de la clé |
| `ANDROID_CLE_MDP` | mot de passe de la clé |

Création : `keytool -genkeypair -v -keystore football.keystore -alias football -keyalg RSA -keysize 2048 -validity 10000`. **Garder une sauvegarde du keystore hors du dépôt** :
sans lui, les mises à jour ne s'installent plus par-dessus (il faudrait désinstaller). Il n'est jamais commité (décodé dans le dossier temporaire du runner). Étapes suivantes :
fichier `google-services.json` de Firebase (pas un secret, mais propre au projet) et compte de service FCM / jeton Cloudflare, à ajouter alors comme secrets dédiés.

## Construire en local

```bash
cd android-app && npm ci && npx cap sync android
export ANDROID_HOME=<SDK avec platforms;android-36 et build-tools>   # puis android/local.properties : sdk.dir=…
cd android && ./gradlew assembleDebug        # android/app/build/outputs/apk/debug/app-debug.apk
```
