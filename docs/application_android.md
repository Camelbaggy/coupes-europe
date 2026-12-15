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

### Étape 2 : widgets (livrée le 15/12/2026, branche `android-p2`)

Deux widgets **Jetpack Glance 1.1.1** (module `app`, paquet `fr.camelbaggy.football.widgets`), alimentés par les favoris du pont (`favoris-competitions`, `favoris-equipes`,
`favoris-joueurs`, lus dans les SharedPreferences `reglages`) et par UN fichier léger publié, l'**agenda**. Même règle cardinale que la page : aucune valeur inventée ; une donnée
absente reste absente (pas de score sans source, pas de minute devinée).

**Pourquoi un agenda** : les favoris de la page sont des identifiants de FICHE (`c:espn-176`, `c:52748`, `c:fm-…`, `n:FRA`) alors que les fichiers de matchs portent d'autres
identifiants (id UEFA, `espn-<id>`, `fifa-<id>`) : un widget ne peut pas, avec les favoris seuls, savoir quels matchs concernent Marseille. Le rapprochement par preuve existe côté
Python (index des fiches `id` <-> `uefa_id`, `correspondances.json`) ; recalculé dans le widget il serait lourd (plusieurs Mo) et dupliqué. `agenda_widgets.py` (stdlib, `--test` sans réseau)
lit les fichiers DÉJÀ publiés et écrit `agenda/agenda.json` dans donnees-football :
`{version: 1, maj, du, au, competitions: {clé: {nom, court, slug?, famille}}, matchs: [{id, k, d (UTC), s (A à venir / F terminé / R reporté / X annulé), t (tour), e (id d'événement ESPN),
tab, h / a: {n, c, l (logo), f (drapeau), s (score), i: [identifiants prouvés]}}]}`. Fenêtre J-3 à J+7 (heure de Paris), 73 compétitions connues. Un score n'est repris que pour un match terminé
du fichier de jour ; le programme n'en a jamais. Un joueur favori a un lien PROUVÉ avec une équipe par le `c` (fiche de son club) de son entrée de favori ; un joueur international (entrée
sans `c`) n'en a aucun : ses matchs ne sont pas affichés (limite documentée, pas de rapprochement par le nom).

**Mesuré sur les données publiées le 15/12/2026** : 478 matchs (283 à venir, 192 terminés, 3 reportés), 43 compétitions avec des matchs, 170 864 octets bruts / **27,5 Ko gzip** (GitHub Pages
compresse), 0 erreur de lecture, 28 s de génération (dont ~25 s de réseau pour les fichiers de coupes-europe). Fixtures réelles allégées : `tools/fixtures/agenda/` (`python tools/fixtures_agenda.py`).

**Fraîcheur (< 30 min)** : workflow DÉDIÉ `agenda_widgets.yml` (donnees-football), lancé par la veille existante (`veille_ligues.passage_agenda`, appelée en fin de chaque passage du battement
toutes les 10 min et du secours horaire) : un passage dès que le dernier a plus de 20 min tant qu'un match commence dans l'heure, est en cours ou a commencé il y a moins de 5 h (`agenda_widgets.delai_min`,
`ACTIF_MIN`), sinon toutes les 3 h ; aucun lancement tant qu'un passage est en file ou en cours. Le fichier n'est réécrit (donc commité) que si son contenu change hors `maj`. Les scores en DIRECT ne passent pas
par l'agenda (la collecte n'écrit un match qu'après 2 h) : le widget lit lui-même le scoreboard ESPN (voir plus bas), l'agenda ne sert que de carnet de rapprochements et de résultats.

**YAML à appliquer dans donnees-football** (je n'y ai rien modifié) :

1. Nouveau fichier `.github/workflows/agenda_widgets.yml` :

```yaml
name: Agenda des widgets Android

# Agenda des matchs de J-3 à J+7 (toutes compétitions suivies) lu par les widgets de l'appli Android : agenda_widgets.py (code de
# Camelbaggy/coupes-europe, branche `ref`) à partir des fichiers DÉJÀ publiés (ce dépôt en local, coupes-europe sur Pages) -> agenda/agenda.json.
# Lancé par la veille (battement.yml / veille_secours.yml -> veille_ligues.py, passage_agenda) : toutes les 20 min autour des matchs, sinon toutes
# les 3 h. Groupe distinct de la collecte : ne gêne ni ne dépend d'elle ; aucune alerte (les widgets gardent leur dernière donnée).
on:
  workflow_dispatch:
    inputs:
      ref:
        description: 'Branche du code (coupes-europe) à utiliser'
        required: false
        default: 'main'
        type: string

permissions:
  contents: write

concurrency:
  group: agenda-widgets
  cancel-in-progress: false

jobs:
  agenda:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/checkout@v4
        with:
          repository: Camelbaggy/coupes-europe
          ref: ${{ inputs.ref || 'main' }}
          path: code
          sparse-checkout: |
            *.py
            /*.json
          sparse-checkout-cone-mode: false
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - name: Agenda
        env:
          PYTHONUNBUFFERED: "1"
        run: |
          mkdir -p agenda
          cd code && python agenda_widgets.py --donnees "$GITHUB_WORKSPACE" --sortie "$GITHUB_WORKSPACE/agenda/agenda.json"
      - name: Publication
        run: |
          .github/scripts/publier.sh "chore: agenda des widgets"
```

2. Dans `.github/scripts/publier.sh`, ajouter après la ligne `[ -d coupes ] && git add coupes` :

```bash
[ -d agenda ] && git add agenda
```

(et mettre `agenda/` dans le commentaire d'en-tête). Aucun changement à `battement.yml` ni à `veille_secours.yml` (ils exécutent déjà `veille_ligues.py` du code de `main`).

3. Après la fusion de `android-p2` dans `main` : relancer `battement.yml` de donnees-football (le code de la veille est lu au démarrage d'un battement), puis, pour ne pas attendre, `gh workflow run agenda_widgets.yml --ref main`.
Variable facultative : `WF_AGENDA` (nom du workflow, défaut `agenda_widgets.yml`).

**Widgets**
- **Mes matchs** (4 x 2 par défaut, redimensionnable) : sélection pure (`Selection.mesMatchs`, testée) = matchs dont la compétition est favorite, ou dont une équipe porte un identifiant d'une équipe favorite, ou
  de l'équipe du club d'un joueur favori. Ordre : en cours, du jour (heure de Paris), prochains, derniers résultats ; les places restantes après ceux du jour sont partagées entre prochains et résultats (une
  petite taille montre donc l'essentiel). Nombre de lignes = hauteur du widget (1 à 8 lignes de 40 dp). Chaque ligne : logo ou drapeau (téléchargé, réduit à 48 px sur un disque clair pour rester visible sur fond sombre),
  noms, score, statut (« 67' », « MT », « Terminé », « Terminé · t.a.b. 4-3 », « 21:00 », « ven. 21:00 », « Reporté », « À confirmer » pour un coup d'envoi passé de plus de 3 h sans donnée) et sigle de la compétition.
  Toucher une ligne ouvre l'appli sur l'onglet Matchs du jour (`?j=AAAA-MM-JJ`), le titre ouvre l'accueil.
- **Compétition** (configurable à la pose : écran `ConfigCompetitionActivity` = compétitions favorites, sinon toutes celles de l'agenda ; reconfigurable) : matchs d'aujourd'hui, sinon du prochain jour
  programmé, sinon du dernier jour joué (titre « Aujourd'hui », « Demain », « ven. 18 déc. » + tour s'il est unique) ; toucher ouvre `?c=<clé>` (la feuille de la compétition).
- **Thème** : couleurs de `:root` d'`index.html` (fond `#0b0f17`, texte `#f1f5f9`, accent `#38bdf8`, direct en vert). **États vides** : « Ajoute des favoris dans l'appli » (aucun favori), « Aucun match à venir pour tes favoris »,
  « Agenda indisponible pour l'instant » (jamais téléchargé). **Hors ligne** : l'agenda, le dernier direct et les images restent sur le disque ; l'heure de dernière mise à jour réussie s'affiche en haut à droite.
- **Ouverture dans l'appli** : l'intent porte l'adresse de la page (`MainActivity.ACTION_OUVRIR` + `data`) ; `MainActivity` ne la suit QUE si elle commence par `https://camelbaggy.github.io/coupes-europe/` puis fait
  `webView.loadUrl` (au démarrage à froid après le chargement initial de Capacitor, ou dans `onNewIntent` si l'appli est déjà ouverte).

**Mise à jour (`MajWidgetsWorker`, WorkManager, aucun service permanent)** : périodique 30 min (réseau requis, `KEEP`) ; tâche de suivi rechaînée toutes les **5 min** tant qu'un match qui nous concerne est en cours
(direct frais) ou commence dans les 10 min / a commencé il y a moins de 2 h 30 sans direct fiable, annulée sinon ; immédiate à la pose d'un widget, à la configuration d'un widget de compétition et quand
`ReglagesPlugin.enregistrer` reçoit une des trois clés de favoris. Un passage : agenda publié (relu s'il a plus de 10 min ; un document illisible ou d'une autre version ne remplace jamais celui gardé), puis scoreboard
ESPN (`site.web.api.espn.com`, comme la page) des SEULES compétitions qui ont un match concerné (favori ou widget) commencé il y a moins de 4 h ou dans l'heure ; événement rapproché du match de l'agenda par id
d'événement ESPN, sinon par les DEUX équipes (`c:espn-<id>`), jamais par le nom ; un « en cours » vieux de plus de 20 min n'est plus affirmé (téléphone hors ligne). Sans widget posé le passage s'arrête et annule ses tâches.
Images : cache disque `cacheDir/logos/` borné à 6 Mo (les plus anciennes supprimées d'abord), 600 Ko par image, délai 4 s, échec = ligne sans image. Limites Android : 15 min minimum pour le périodique (30 choisi), Doze et
économiseurs de batterie peuvent retarder les 5 min (rien n'est garanti à la minute ; la page reste la référence), 8 lignes au plus par widget (limite de taille des RemoteViews).

**Vérifié** : `./gradlew assembleDebug testDebugUnitTest` (APK de débogage de 8 Mo, 20 tests JVM : lecture des favoris et de l'agenda, sélection, ordre, partage des places, joueur favori, direct périmé, équipes inversées, statuts,
scoreboard ESPN, compétitions à interroger, suivi rapproché) et `python agenda_widgets.py --test`, `python veille_ligues.py --test`. **NON vérifié (aucun émulateur ni téléphone dans cet environnement)** : le rendu
réel des widgets (disposition, tailles, coupures de texte, logos), le sélecteur de widgets et l'écran de configuration, l'exécution réelle de WorkManager (cadence de 5 min, Doze), l'ouverture de la page par toucher d'une
ligne (cold start et `onNewIntent`), la lecture du scoreboard ESPN depuis un téléphone. À essayer sur appareil : poser les deux widgets avec et sans favoris, en mode avion, pendant un match.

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
