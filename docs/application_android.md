# Application Android

Demande du propriétaire (15/12/2026) : transformer le dashboard en application Android. Décisions : (1) enveloppe **Capacitor** + code natif **Kotlin**
pour les ajouts ; (2) plus tard, serveur **Cloudflare Workers** + **Firebase Cloud Messaging** pour les notifications, connexion Google par **Firebase Auth** ;
(3) diffusion par **APK signé publié dans les Releases GitHub** (pas de Play Store). Quatre étapes ; la première et le serveur de l'étape 3 (3a) sont livrés.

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
- `capacitor.config.json` : `appId` `fr.camelbaggy.football`, nom « OmniScore », `server.url` = `https://camelbaggy.github.io/coupes-europe/`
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

### Étape 3 : serveur de notifications (3a LIVRÉE : serveur ; 3b LIVRÉE : réglages et réception dans l'appli)

Dossier `serveur-notifs/` : Worker **Cloudflare** (JavaScript, modules ES, aucune dépendance d'exécution ; `wrangler` 4.169.1 épinglé, `package-lock.json` commité) + base **D1** + **FCM HTTP v1**
(projet Firebase `fr-camelbaggy-football`, appli `fr.camelbaggy.football`). Déployé par `.github/workflows/serveur_notifs.yml`. Remplace depuis le 25/12/2026 les notifications ntfy du foot (résultats du jour et direct) ; seules les alertes d'échec de collecte restent sur ntfy.

**Fichiers** : `wrangler.toml` (nom `football-notifs`, cron `* * * * *`, liaison D1 `DB`, variables non secrètes), `migrations/0001_initial.sql` (schéma), `src/index.js` (fetch + scheduled),
`src/api.js` (routes), `src/reglages.js` (modèle et validation), `src/cron.js` (orchestration et budget), `src/suivi.js` (changements, anti-doublon, cadence), `src/decision.js` (qui est notifié),
`src/messages.js` (textes), `src/espn.js` (lecture des réponses), `src/reference.js` (références publiées), `src/fcm.js` (OAuth + envoi), `src/stockage.js` (D1), `src/slugs.js` (`SLUG_ESPN`, miroir de la table d'`index.html` : un test les compare),
`scripts/preparer_d1.mjs` (création idempotente de la base), `test/` (53 tests `node:test`, sans réseau, fixtures ESPN réelles allégées, vraies migrations exécutées sur `node:sqlite`).

**API HTTPS** (JSON ; CORS limité à `https://camelbaggy.github.io` ; une autre origine reçoit 403 ; l'appli native, sans en-tête `Origin`, passe) :

| Route | Rôle |
|---|---|
| `GET /sante` | état, `fcm_configure`, résumé de la dernière exécution du cron, `declencheur` (surveillance des battements) (sans authentification) |
| `POST /appareil` `{jeton_fcm, version_appli?}` | enregistre un appareil -> `201 {appareil_id, secret, cree}` ; avec `Authorization` : change le jeton FCM (200, sans secret) ; même jeton sans secret (données de l'appli effacées) : NOUVEAU secret, réglages conservés |
| `GET /reglages` | réglages de l'appareil (défaut si jamais enregistrés : `enregistre: false`) + `competitions_suivies` |
| `PUT /reglages` | remplace les réglages (validation stricte, 422 + liste d'erreurs, 413 au-delà de 16 Ko) ; recalcule les compétitions à relever |
| `DELETE /appareil` | supprime l'appareil, ses réglages, abonnements et envois |

Authentification des routes protégées : `Authorization: Appareil <appareil_id>.<secret>` (secret de 32 octets aléatoires, renvoyé UNE fois ; D1 ne garde que son SHA-256, comparaison en temps constant). L'étape 4 ajoute
`Bearer <jeton Firebase Auth>` (colonne `compte_uid`) sans changer ces routes : voir § Étape 4. Nombre d'appareils borné (`APPAREILS_MAX`, 2 000) pour rester dans les quotas D1. Aucune clé dans le code.

**Modèle de réglages, version 1** (`src/reglages.js`, un champ inconnu ou mal typé refuse tout le document) :

```json
{ "version": 1,
  "competitions": ["ucl", "fl1"],
  "equipes": ["espn-166", { "id": "50124", "comps": ["liga", "ucl"] }, "FRA"],
  "joueurs": [{ "id": "espn-231828", "comps": ["liga"] }],
  "francais_continental": false,
  "evenements": { "coup_envoi": false, "but": true, "mi_temps": false, "fin": true, "carton_rouge": false, "compositions": false, "rappel": false },
  "resultat_seulement": false,
  "silence": { "debut": "23:00", "fin": "07:00" } }
```

- `competitions` : clés de la page (`SLUG_ESPN`) ; tous les matchs de la compétition. `equipes` : ids de fiche de la page ; `comps` = compétitions où relever l'équipe (le serveur ne sait pas déduire les compétitions d'une équipe : l'appli envoie
  celles de sa fiche ; sans `comps` : seulement `ucl`, `uel`, `uecl`). `joueurs` : mêmes règles ; un joueur suivi déclenche ses BUTS (jamais contre son camp) et ses CARTONS ROUGES. Limites : 60 compétitions, 100 équipes, 200 joueurs.
- `francais_continental` (« Clubs français à l'international ») : AJOUTE aux cibles les clubs français (ids ESPN des clubs `francais: true` de `championnats/clubs/index.json`) dans TOUTES les compétitions internationales de clubs (`CLUBS_INTERNATIONAUX` : `ucl`, `uel`, `uecl`, `cdmc`, `ci`, `ccc`, `cafcl`, `cafcc`, `lib`, `sud`, `acle`, `acl2`). `equipe_france` (« Équipe de France (toutes compétitions) ») : code ESPN `FRA` dans toutes les compétitions de sélections (`SELECTIONS`).
- `evenements` : `coup_envoi`, `but` (chaque but, avec buteur, minute, penalty / contre son camp), `mi_temps`, `fin` (résultat final, tirs au but compris), `carton_rouge`, `compositions` (quand ESPN les publie), `rappel` (15 min avant). `resultat_seulement` = la fin seule, prime sur `evenements`.
- `silence` : heures de Paris, peut passer minuit ; un événement tombé pendant le silence n'est NI envoyé NI reporté.
- Valeurs par défaut : `but` et `fin` cochés, le reste décoché ; un appareil sans cible ne reçoit rien et n'ajoute aucun relevé.

**Rapprochement des équipes (par identifiant, jamais par nom)** : `espn-<n>` = id ESPN de l'équipe, direct ; id UEFA numérique = correspondance PROUVÉE publiée (`championnats/clubs/correspondances.json` et `internationales/fiches/clubs/correspondances.json` de donnees-football,
relues toutes les 6 h : mesuré le 15/12/2026, 73 clubs UEFA reliés à leur id ESPN) ; code de sélection (`FRA`…) = code ESPN de l'équipe, seulement dans une compétition de sélections ; `fm-<n>` (FotMob) : AUCUNE correspondance publiée, donc jamais reconnu.
Un club de coupe d'Europe sans id ESPN prouvé (championnat non couvert) n'est pas reconnu : pas de notification plutôt qu'un rapprochement douteux (la compétition entière reste suivable par `competitions`). Joueurs : seuls les ids `espn-<id>` correspondent
(id ESPN du joueur dans les détails du match) ; un id UEFA ou `fm-` de joueur n'est pas rapproché.

**Cron chaque minute** (`src/cron.js`) :
1. Une requête D1 donne les abonnés par compétition ; sans abonné ni envoi en attente, fin immédiate. Sans secret `FIREBASE_COMPTE_SERVICE` : rien n'est relevé ni marqué (le serveur ne perd aucun événement, il attend le secret).
2. Seules les compétitions avec abonné ET dont le relevé est DÛ sont lues (`competitions_etat.prochain_releve`) : chaque minute pendant un match (ou dès son coup d'envoi), toutes les 5 min dans les 90 min avant un coup d'envoi (compositions), au plus tard 14 min avant (rappel),
   toutes les 30 min sinon (60 min sans match aujourd'hui). Tableau ESPN `.../<slug>/scoreboard?dates=AAAAMMJJ` (jour de Paris ; la veille aussi avant 6 h s'il reste un match non terminé de la veille en base). Hôte `site.web.api.espn.com` (celui de la page).
3. **Les buts, cartons rouges, buteurs et minutes viennent des `details` du tableau** (vérifié le 15/12/2026 : buteur, minute, penalty ; but contre son camp : côté déduit du score du tableau quand il est sans ambiguïté, sinon titre sans score après le but) : aucun `summary?event=`
   (~500 Ko) n'est nécessaire pour un but. Le résumé ne sert qu'aux compositions (au plus un par exécution, relu toutes les 5 min par match tant qu'elles ne sont pas publiées). Un but dont le détail n'est pas publié est annoncé sans buteur après 90 s, et le détail arrivé ensuite n'est pas renvoyé.
4. Comparaison avec `matchs_suivis` : clés d'événements déjà décidés (rappel, coup d'envoi, mi-temps, fin, chaque but, chaque rouge). **Anti-doublon** : (a) la clé est écrite dans la même transaction que la file d'envoi ; (b) `UNIQUE(appareil_id, cle)` sur `envois` ; (c) un match vu pour la première fois
   en cours ou terminé est enregistré SANS notification ; (d) un match terminé depuis plus de 4 h découvert après une panne est traité en silence ; (e) un relevé identique n'écrit rien (économie des écritures D1).
5. Décision par appareil (`src/decision.js`), puis insertion dans `envois` (file persistante). Envoi par FCM HTTP v1 : jeton OAuth obtenu en signant un JWT RS256 (WebCrypto) avec la clé du compte de service, mis en cache ~50 min (mémoire de l'isolat + D1) ;
   message `notification` + `data` (`type`, `comp`, `match_id`, `lien` = `https://camelbaggy.github.io/coupes-europe/?c=<comp>&match=<match_id>` (résumé groupé : accueil ou `?c=<comp>`), équipes, score), canal Android `evenements_match` (À CRÉER par l'appli, étape 3b), priorité haute. Jeton FCM invalide (404 UNREGISTERED, 400 sur le jeton) : appareil supprimé ;
   429 / 5xx : réessayé à la minute suivante, 3 essais, une notification de plus de 10 min est abandonnée.

**Limites de l'offre gratuite et respect** :

| Limite | Valeur | Dans le code |
|---|---|---|
| Sous-requêtes EXTERNES (`fetch`) par exécution | 50 | `Budget` : 45 (marge de 5), compté avant chaque lecture / envoi ; part réservée aux envois en attente (jusqu'à 16) ; relevés en direct d'abord, puis les plus en retard ; ce qui n'est pas fait reprend à la minute suivante (relevé dû, envoi en attente) |
| Appels D1 par exécution | ~1 000 (services internes) | quelques requêtes + un `batch` par compétition (compteur `Budget.d1`) |
| Temps CPU par exécution | 10 ms | analyser 100 Ko de JSON ~ 0,4 ms (mesuré) : budget de 1 Mo lu par exécution (~10 tableaux), résumé (500 Ko) au plus un ; ESPN n'est lu que pour les compétitions dues |
| Écritures D1 par jour | 100 000 | une ligne n'est réécrite que si elle change ; ~1 écriture par minute pour `derniere_execution` ; purge horaire |
| Requêtes Worker par jour | 100 000 | cron 1 440 + API |

Si le CPU gratuit s'avérait insuffisant (nombreux tableaux en direct simultanés), le forfait payant de Workers (5 $/mois) lève la limite sans changer le code (`Budget` à ajuster).

**Secrets et déploiement** (secrets du dépôt) : `CLOUDFLARE_API_TOKEN` (permissions Workers Scripts : Edit et D1 : Edit), `CLOUDFLARE_ACCOUNT_ID`, `FIREBASE_COMPTE_SERVICE` (JSON du compte de service Firebase ; devient le secret du Worker du même nom),
`JETON_GITHUB` (facultatif, devient `GITHUB_JETON` : § Surveillance des collectes).
Le workflow (dispatch + push sur `main` touchant `serveur-notifs/**`) : `npm ci`, tests, `wrangler deploy --dry-run`, puis sur `main` seulement et avec les secrets Cloudflare : base D1 créée au premier passage (`scripts/preparer_d1.mjs`, identifiant écrit dans la copie
du runner de `wrangler.toml`), `wrangler d1 migrations apply DB --remote`, `wrangler deploy` (l'URL `https://football-notifs.<sous-domaine>.workers.dev` est affichée dans le journal et le résumé du run), puis `wrangler secret put FIREBASE_COMPTE_SERVICE` s'il existe
(sinon avertissement : le serveur tourne mais n'envoie rien). Le compte Cloudflare doit avoir un sous-domaine `workers.dev` (créé une fois dans le tableau de bord, Workers et Pages). Premier lancement : `gh workflow run serveur_notifs.yml --ref main`.
Essais locaux : `cd serveur-notifs && npm ci && npm test` ; `npx wrangler dev --local --test-scheduled` avec un `.dev.vars` (ignoré par git) pour exécuter l'API et le cron sur une D1 locale.

### Étape 3b : notifications côté appli (livrée le 15/12/2026, branche `android-p3b`)

**Choix** : service `FirebaseMessagingService` à nous (`notifs/ServiceMessages.kt`) + `firebase-messaging` (BOM 34.4.0, API Java), plutôt que `@capacitor/push-notifications` : une dépendance de moins, pas de `cap sync`,
maîtrise totale du canal, de l'icône, de l'ouverture du lien et du secret. Le plugin Gradle `google-services` est déjà appliqué quand `google-services.json` existe.

**Flux** : page (écran « Notifications ») -> plugin natif `Notifs` (`window.Capacitor.Plugins.Notifs` : `etat`, `activer`, `desactiver`, `lireReglages`, `enregistrerReglages({json})`) -> `HttpURLConnection` -> Worker
`https://football-notifs.omniscore.workers.dev`. Le natif fait les requêtes (pas de CORS : aucun en-tête `Origin` n'est envoyé, et `api.js` n'applique le contrôle d'origine que lorsqu'il y en a un : aucun changement côté serveur).
`activer()` : permission `POST_NOTIFICATIONS` (Android 13+ SEULEMENT, au toucher de l'interrupteur, jamais au lancement) -> jeton FCM -> `POST /appareil` -> `actif = true`. `desactiver()` : `DELETE /appareil`, oubli de l'identité, suppression du jeton.
`onNewToken` : jeton mémorisé et renvoyé (`POST /appareil` avec l'en-tête d'appareil ; 401 = identité oubliée puis réinscription). Le secret (`appareil_id.secret`) vit dans des SharedPreferences PRIVÉES `notifs`, exclues des sauvegardes
(`backup_rules.xml`, `data_extraction_rules.xml`), jamais dans localStorage ni renvoyé à la page. Codes d'erreur rejetés vers la page : `permission_refusee`, `reseau`, `non_authentifie`, `reglages_invalides`, `capacite_atteinte`, `serveur`, `firebase`.

**Réception** : message FCM `notification` + `data` ; application fermée ou en arrière-plan, le système affiche la notification (canal, icône et couleur par défaut déclarés dans le manifeste) et un toucher lance l'activité avec `lien` en extra ; **ouverture du lien (correctif du 17/12/2026)** : le natif ne fait plus `loadUrl` (écrasé par le chargement initial de Capacitor : la notification ramenait à l'accueil). `MainActivity` pose le lien (`LienEnAttente`) ; la page, une fois affichée, appelle `Notifs.lienEnAttente()` (qui la déclare prête et rend le lien posé avant) puis `window.ouvrirLien(url)` ; ensuite chaque lien (onNewIntent, notification au premier plan, widget) est livré par `evaluateJavascript` sans rechargement. Repli `loadUrl` : page sans `ouvrirLien` (résultat `false`) ou lien jamais pris après 15 s. La page ouvre la feuille de `c` puis la fiche de `match` (`espn-<n>` : `ouvrirDirect` ; id déjà chargé : fiche complète ; inconnu : feuille seule) et retire `match` de l'URL. Essai : `node tools/test_lien_match_ui.js <url>` ;
au premier plan `onMessageReceived` construit la même notification. Dans les deux cas `MainActivity.ouvrirDepuisIntent` n'ouvre que les adresses qui commencent par la page publiée (`Liens.autorise`, même règle que les widgets, ACTION_OUVRIR).
Canal unique `evenements_match` (« Événements des matchs », importance haute, créé au démarrage) : c'est le seul que le serveur utilise. Icône monochrome `ic_stat_omniscore` (`android-app/outils/icone_notification.py`, Pillow, dérivée de
`omniscore_logo_source.jpg`), couleur d'accent `#F5B82E`. Permissions : `INTERNET`, `POST_NOTIFICATIONS`.

**Écran** (bloc `// ===== NOTIFICATIONS APPLI : début / fin =====` d'`index.html`, actif SEULEMENT si `Capacitor.isNativePlatform()` et plugin `Notifs` présent) : entrée « Notifications » du menu latéral ☰ (socle `commun/v1`; cloche `#ntf-cloche` dans l'en-tête seulement si le socle ne se charge pas), feuille `#notif-modal`
(`attachSheetDrag`, `bringToFront`, `SHEET_IDS`, Échap via `closeTopSheet`). Sections repliables : interrupteur général ; « Que suivre ? » (favoris cochables un par un, préremplis, + « Seulement les équipes françaises en compétition continentale ») ;
« Quels événements ? » (« Résultat seulement » + 7 cases) ; « Heures de silence » (heure de Paris, 23:00-07:00 par défaut). Préférences (cases décochées, événements, silence) dans localStorage `notifs-prefs` ; les réglages sont modifiables avant
l'activation et envoyés dès qu'elle réussit. Un favori ajouté ou retiré ailleurs (étoiles) renvoie les réglages (1,2 s d'attente, file sérialisée) si les notifications sont actives.

**Déduction des `comps`** (jamais devinée ; une ligne non déductible est grisée avec sa raison et n'est PAS envoyée, car sans `comps` le serveur supposerait les coupes d'Europe) : club = fiche de l'index (`clubIndex`) dont l'id est `espn-<n>`
(ou fiche UEFA fusionnée qui porte `espn`) ; comps = championnat (`ligue`) + coupes de la fiche UEFA liée (`uefa_id` / fusion) ; sans id ESPN prouvé (`fm-…`, club UEFA seul) ou sans compétition : non suivable. Sélection = code de l'index des
nations, comps = ses compétitions de SÉLECTIONS seulement (`cdm-2026` -> `cdm`). Joueur = premier `espn-<n>` de ses ids, comps = celles de son club. Compétition favorite sans relevé direct (`SLUG_ESPN` absent) : grisée.
Limites v1 du serveur (60 / 100 / 200, 12 comps) appliquées et signalées.

**Vérifié** : `./gradlew assembleDebug testDebugUnitTest` (6 tests `LogiqueTest` : adresses autorisées, en-tête d'appareil, corps d'inscription, vérification des réglages, erreurs serveur) ; `node tools/test_android_notifs.js <url>` (faux `Capacitor` +
faux `Notifs`, JSON validé par `serveur-notifs/src/reglages.js`, refus de permission, serveur injoignable, rien dans un navigateur ordinaire, 390 px sans débordement) ; `test_android_pont.js` et `test_navigation_ui.js` sans régression.
**Non vérifié** (aucun appareil / émulateur) : réception réelle d'un push, toucher d'une notification application fermée, boîte de permission Android 13+. À essayer sur un téléphone après `fcm_configure: true` de `GET /sante`
(constaté `false` le 15/12/2026 : le secret `FIREBASE_COMPTE_SERVICE` n'était pas encore pris en compte par le Worker déployé).
Points ouverts : codes de sélection envoyés tels que l'index des nations les donne (à confirmer face aux codes ESPN du serveur) ; coupes nationales non déduites pour les équipes ; dépend de Google Play Services.

### Notifications v2 : règles et niveaux (16/12/2026)

Réglages `version: 2` : liste de règles (cible + niveau Détaillé / Score final / Résumé / Aucune, événements par règle détaillée, phase « finale » pour une compétition) ; la v1 est migrée par le serveur (`resultat_seulement` -> Score final, option française -> règles `francais_continental` + `equipe_france`). Le niveau le plus détaillé des règles qui touchent un match l'emporte ; un match notifié en détail n'entre pas dans le résumé groupé.
Résumé : table D1 `resume_attente` (migration `0002`), envoi quand plus aucun match « Résumé » de l'appareil n'est en cours ni proche (20 min, 3 h au plus, heures calmes respectées), canal Android `resumes_resultats` (importance basse). Cadence de relevé : 1 / 2 / 5 min selon le niveau le plus fin des abonnés. Agenda `version: 2` (`st`, `fr`, `sel`) lu seulement si une règle en a besoin, jamais pour rapprocher par nom.
Écran : suggestions en un toucher, règles avec sélecteur de niveau, ajout (favoris, recherche de compétition, cibles spéciales). Vérifié : `npm test` (75), `wrangler deploy --dry-run`, migrations D1 locales, `./gradlew assembleDebug testDebugUnitTest`, `tools/test_android_notifs.js`. Non vérifié : réception réelle sur appareil.

### Étape 4 : connexion Google et synchronisation (livrée le 16/12/2026, branche `connexion-google`)

Objectif : individualiser favoris et réglages par personne et les retrouver sur un autre téléphone. La page reste utilisable sans connexion ; sur le site web (hors appli) rien ne change.

**Android** (`compte/ComptePlugin.kt`, logique pure `compte/LogiqueCompte.kt`, test `LogiqueCompteTest`) : Credential Manager (`androidx.credentials` 1.5.0 + `credentials-play-services-auth` + `googleid` 1.1.1, option « Se connecter avec Google » =
`GetSignInWithGoogleOption`) avec `serverClientId` = client OAuth Web `138395357487-v2r73pucvv96dm7fd9ce63dk2stg3nv4.apps.googleusercontent.com` (public, ce n'est pas un secret), puis `FirebaseAuth.signInWithCredential` : session persistante dont le SDK rafraîchit le jeton d'identité.
Plugin `Compte` : `etat`, `connecter`, `deconnecter` (délie l'appareil au mieux, `signOut`, efface l'état Credential Manager), `jeton({force})`, `lier`, `lireDonnees`, `ecrireDonnees({json})`, `supprimerDonnees`. La page ne voit JAMAIS le jeton ni l'adresse du serveur : le natif fait les requêtes
(routes de `routeAutorisee` seulement), retente une fois avec un jeton renouvelé sur 401. Codes d'erreur : annule, aucun_compte, google, firebase, reseau, non_authentifie, non_connecte, non_enregistre, conflit, donnees_invalides, serveur_occupe, serveur. Liaison mémorisée dans `Stockage` (`compte_lie_uid` / `compte_lie_appareil`, SharedPreferences `notifs` exclues des sauvegardes).

**Serveur** (`serveur-notifs/src/jeton_firebase.js`, `compte.js`, migration `0003_comptes.sql`) : vérification des jetons d'identité Firebase par WebCrypto (RS256) avec le JWKS de Google
(`https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com`, en mémoire de l'isolat selon `Cache-Control: max-age`, relu au plus une fois par minute si un `kid` est inconnu) ; contrôles : `alg` RS256, signature, `iss` = `https://securetoken.google.com/<FCM_PROJECT_ID>`, `aud` = identifiant du projet, `exp`, `iat` (tolérance 60 s), `sub` non vide ;
clés de Google injoignables = 503 `verification_indisponible` (jamais « jeton invalide »). Table `comptes` (`uid` = `sub`, `email` pour l'afficher, `donnees` JSON, `maj_client`, `maj_le`, `cree_le`) : RIEN d'autre du jeton n'est gardé. Routes :
| Route | Authentification | Effet |
|---|---|---|
| `GET /compte/donnees` | `Authorization: Bearer <jeton>` | `{existe, email, maj, donnees}` |
| `PUT /compte/donnees` | Bearer | remplace les données (validées, 128 Ko au plus) ; 409 `conflit` + état du compte si `maj` < `maj` stocké (dernier écrit gagne, horodatage de l'appareil, ramené à l'heure du serveur + 10 min au plus) ; les réglages v2 inclus sont écrits pour TOUS les appareils liés |
| `POST /compte/lier` | `Authorization: Appareil …` ET `X-Jeton-Compte: Bearer <jeton>` | `appareils.compte_uid` = uid ; l'appareil prend les réglages du compte s'il y en a ; 10 appareils au plus par compte (les moins récemment actifs sont déliés, jamais de refus) |
| `POST /compte/delier` | `Appareil` seul (déconnexion hors ligne : pas besoin d'un jeton valide) | `compte_uid` = NULL |
| `DELETE /compte` | Bearer | supprime la ligne `comptes`, délie les appareils (ils gardent leurs réglages) |
Données (`version: 1`) : `maj`, `favoris {competitions[], equipes[], joueurs[]}` (ordre conservé, doublons retirés ; joueurs = copies légères d'index, champs simples), `notifs` (préférences de la page : règles, exclus, silence ; 48 Ko au plus), `reglages` (document v2 de notification, validé par `reglages.js`, facultatif : absent = les appareils gardent les leurs), `affichage` (états des sections ouvertes, booléens). `COMPTES_MAX` (5 000) borne la table.

**Page** (bloc `COMPTE GOOGLE` d'`index.html`, actif seulement dans l'appli, essai `tools/test_android_compte.js`) : entrée « Compte » du menu latéral ☰ (pastille = initiale de l'avatar ; bouton d'en-tête seulement si le socle ne se charge pas) -> feuille « Compte » (mêmes composants que les autres feuilles) : non connecté = phrase d'explication + « Se connecter avec Google » ; connecté = adresse, état (« Synchronisé à hh:mm », « Modifications en attente d'envoi… », « Hors connexion… »),
« Synchroniser maintenant », « Se déconnecter », « Supprimer mes données en ligne » (confirmation ; elle déconnecte aussi, sinon la modification suivante recréerait le compte). Synchronisation :
- **Première connexion sur l'appareil** : compte vide -> les données locales partent ; appareil vide -> il prend celles du compte ; les deux ont des données -> question « Fusionner » (union : ordre du compte d'abord, puis éléments locaux absents ; règles de notification et silence du compte prioritaires) / « Garder celles du compte » (l'appareil reprend exactement le compte). Rien n'est écrit tant que la réponse manque (un redémarrage repose la question).
- **Ensuite** : chaque modification des clés suivies (`favoris-*`, `notifs-prefs`, sections ouvertes) est envoyée ~2 s plus tard (`dirty` + `modif` dans `compte-sync`, jamais envoyé) ; l'ouverture de l'appli et le retour au premier plan relisent le compte (dernier écrit gagne par `maj`). Hors connexion : l'état local est la file d'attente, rejouée à l'événement `online` ou par reprise espacée (30 s, doublée jusqu'à 5 min).
- **Notifications** : le document de réglages v2 est fourni par le bloc NOTIFICATIONS (`ntfDocReglages`, seulement si elles sont actives) ; un PUT sur le compte met à jour tous les appareils liés ; l'appareil est lié à la connexion, ou plus tard à l'activation des notifications (`compteApresNotifs`).
Limites : les favoris joueurs dont un champ dépasse les bornes (photo > 1 000 caractères) sont envoyés sans ce champ ; un appareil non lié (notifications jamais activées) reçoit ses réglages de notification à l'activation, calculés depuis les préférences reprises du compte.

**Actions requises côté consoles** (non faisables depuis le dépôt) :
1. Firebase, Authentication, Sign-in method : activer le fournisseur **Google** (e-mail d'assistance du projet requis).
2. Google Cloud (projet `fr-camelbaggy-football`), API et services, Écran de consentement OAuth : renseigner le nom de l'appli, l'e-mail d'assistance et les contacts ; publier l'appli (statut « En production ») ou, en test, ajouter les adresses des testeurs ; champs d'application de base seulement (`email`, `profile`, `openid`), aucun domaine à autoriser (la connexion passe par l'appli native, pas par un navigateur).
3. Vérifier que le `google-services.json` du dépôt contient bien le client OAuth Android (type 1, SHA-1 de la clé de SIGNATURE de la release) ET le client Web (type 3) : après l'activation du fournisseur Google, retélécharger le fichier si le client Web manque, puis relancer `android.yml`. La clé de débogage a un autre SHA-1 : l'ajouter aussi pour essayer un APK de débogage.
4. Déployer le serveur (`serveur_notifs.yml` applique la migration `0003`) AVANT de publier l'APK : sans lui, `/compte/*` répond 404 et la page affiche une erreur de serveur.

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

## Alertes de transferts (22/12/2026)

`alertes_transferts.py` (`--test`, fixture `tools/fixtures/transferts_fotmob/ligue_fl1.json`) lit `https://www.fotmob.com/leagues/<id>/transfers/x` (100 derniers mouvements ANNONCÉS d'un championnat, ni rumeurs ni prolongations ; ~45 pages, ~2 min)
-> donnees-football `championnats/transferts/alertes.json` (mouvements vus depuis 48 h : `ids` PROUVÉS des clubs et du joueur, `e` = date d'effet, `m` seulement si publié), `recents.json` (10 jours, ajoutés en tête de la page Transferts par `trAjouterRecents`) et `alertes_vus.json` (mémoire : premier relevé d'un championnat = rien d'annoncé ; mouvement annoncé depuis plus de 7 jours = noté, pas annoncé).
Workflow `transferts_recents.yml` (donnees-football) lancé par `veille_ligues.passage_transferts` : 60 min en mercato, 30 min les derniers jours, sinon 6 h (`delai_min`, fenêtres `MERCATOS` / `FINS`). Serveur : champ FACULTATIF `transferts: {equipes[], joueurs[]}` du document v2 (identifiants de fiche), `src/transferts.js` lit `alertes.json` toutes les 10 min, compare des identifiants (jamais un nom),
clé d'envoi `transfert:<id>` = une seule fois par appareil, silence = reporté à la fin, plus de 4 d'un coup = une notification groupée, mouvement vu plus de 2 h avant le dernier réglage = rien, lien `?p=transferts&club=<fiche>`, canal Android `evenements_match` (aucun nouvel APK). Page : section « Transferts » des réglages (`prefs.transferts {eq, jo}`, suivie par le compte), `ciblesTransferts`.

## Alertes de panne des collectes dans l'appli (25/12/2026)

`serveur-notifs/src/pannes.js`, avec le jeton `GITHUB_JETON` (§ Surveillance des collectes). Réglage facultatif du document v2 : `pannes: true` (absent ou `false` = coupé) ; page : section « Technique » de l'écran Notifications, « Alertes de panne », coupé par défaut, suivi par le compte.
Aucun abonné : aucune requête. Un dépôt par minute au plus, chacun toutes les 10 min, après les matchs et le déclencheur : 20 derniers passages terminés sur `main` + les `failure` des 48 h ; le programme est relu avant toute annonce (sans conclusion possible : rien).
Alerte si l'échec (`failure`, `timed_out`, `startup_failure`) dure depuis 20 min, date de moins de 24 h et qu'aucun passage ultérieur n'a réussi ; une par programme jusqu'à la réussite suivante ; rien d'antérieur à l'activation (ligne `panne:actif` de `envois`, aucune migration ; les clés `panne:` sont gardées 400 jours).
Aussi : jeton refusé (401 / 403 hors limite de débit, une fois par jour), battement encore arrêté 30 min après une relance. Silence : reporté ; plus de 3 d'un coup : groupées. Canal `evenements_match`, lien = la page (aucun nouvel APK). `/sante` : `pannes {derniere_lecture, en_cours}`. ntfy reste inchangé.

## Alertes cyclisme (23/12/2026, serveur et pipeline seulement : aucun écran)

`courses-cyclistes/evenements.py` publie `data/evenements.json` (version 1 : `courses`, `alertes` de 48 h avec faits déjà rédigés, `profils`, `tags`) ; `serveur-notifs/src/velo.js` le lit toutes les 10 min (`VELO_URL`) si un appareil a des règles.
Réglage, facultatif, du document v2 : `"velo": {"regles": [...]}` avec `{cible: "francais", profil: "essentiel"|"francais"|"passionne", niveau}`, `{cible: "course", id: "<clé d'édition>"}`, `{cible: "categorie", id: "grand_tour"|"monument"|"championnat"|"wt"|"pro"|"fdj"}`, `{cible: "coureur", id: "<rider_id>"}` ;
`niveau` = `detail` | `score_final` | `resume` (envoyé à partir de 20 h) | `aucune` ; `faits` facultatif (`resultat`, `victoire_fr`, `podium_fr`, `general_fr`, `maillot_fr`, `final`, `abandon_fr`, `rappel`). Compte : `favoris.velo {courses[], categories[], coureurs[]}`.
Champ absent = valeur conservée (compte et appareil) ; effacement par `velo: {regles: []}` (favoris : listes vides). Une notification par course et par jour, silence = reporté, au-delà de 4 = groupée, canaux `evenements_match` / `resumes_resultats`, lien `?velo=course/<id>/<étape>`.

## Cyclisme dans l'appli (APK « +c2 », 23/12/2026)

- **Widgets** : `widgets/Velo.kt` lit la section `courses` de `courses-cyclistes/data/evenements.json` (version 1), au plus toutes les 25 min (passe de 30 min), seulement avec un favori cycliste
  (`velo-favoris-courses` / `velo-favoris-coureurs`) ou un widget réglé sur une course ; aucun appel ESPN. « Mes favoris » (ex « Mes matchs ») : courses favorites et courses dont un coureur favori
  est dans le résultat, sous leur jour, sous l'en-tête « Cyclisme ». « Compétition » : course (`velo:c:<clé>`) ou catégorie (`velo:t:<tag>`). Ligne de course : « nom · ét. n/N » + date, puis
  résultat (maillot et drapeau) ou « Départ aujourd'hui » / « Départ demain » / « Départ <jour> » / « Pas encore de résultat » / « Étape à venir ». Jamais d'heure ni de direct. Le total d'étapes n'est
  connu qu'en fin de course. Un sport de plus : `Sport` (Velo.kt) et son icône (`WidgetUi.icone`).
- **Liens** : les deux pages publiées (`Liens.autorise`, chemin « index.html » au plus) ; un lien vers l'autre page est chargé (`Liens.memePage`), sinon appliqué par `window.ouvrirLien`.
- **Canaux** : `cyclisme_resultats` (importance normale). L'APK annonce ses capacités par le suffixe `+c2` de `version_appli` (réannoncée après une mise à jour) ; le serveur n'emploie le canal
  cyclisme que pour ces appareils, les autres gardent `evenements_match`. Le résumé groupé reste sur `resumes_resultats`.
- La page cyclisme porte le même pont `Reglages` (même origine que la page football) : un favori posé sur l'une ou l'autre arrive aussitôt aux widgets.
- Ligne de course : l'étape et la date sont à droite ; la deuxième ligne ne garde que ce qui tient (vainqueur, puis coureurs favoris, puis le reste) et les
  hauteurs suivent la taille de police du système.

## Surveillance des collectes par le serveur (jeton GitHub, facultatif)

Les collectes de données sont menées par un « battement » dans chaque dépôt (`battement.yml`, un programme GitHub qui tourne en permanence).
S'il s'arrête, seuls les réveils programmés de GitHub le relancent, et GitHub en saute souvent. Le serveur de notifications peut le faire à leur place :
toutes les 10 minutes il regarde si chaque battement tourne et, sinon, le relance (une fois par demi-heure au plus). Il ne fait rien d'autre.
Sans jeton, il ne fait rien du tout et rien ne change.

Code : `serveur-notifs/src/declencheur.js`. Il passe après les notifications, sur le budget qu'elles laissent (un dépôt par minute, 2 requêtes au plus
sur les 45 comptées). Les réveils programmés de GitHub restent en place.

### 1. Créer le jeton (le propriétaire, une fois)

Le site de GitHub est en anglais : les noms ci-dessous sont ceux de l'écran.

1. En haut à droite, cliquer sur sa photo, puis **Settings**.
2. Dans la colonne de gauche, tout en bas : **Developer settings**.
3. **Personal access tokens**, puis **Fine-grained tokens** (jetons à accès limité), puis **Generate new token**.
4. **Token name** : par exemple `serveur-notifs`.
5. **Expiration** (durée de validité) : un an convient (366 jours au plus, ou sans expiration). Noter la date : passée cette date, la surveillance s'arrête.
6. **Resource owner** : `Camelbaggy`.
7. **Repository access** : **Only select repositories**, puis choisir ces 4 dépôts et eux seuls : `coupes-europe`, `donnees-football`,
   `courses-cyclistes`, `courses-cyclistes-archives`.
8. **Permissions**, partie des dépôts (**Repository permissions**, ou bouton **Add permissions** selon la version de l'écran) : **Actions** = **Read and write**.
   Ne rien ajouter d'autre (GitHub ajoute seul **Metadata** en lecture, c'est normal).
9. **Generate token**, puis copier le jeton : il n'est affiché qu'une fois. Ne l'envoyer à personne et ne l'écrire dans aucun fichier.

### 2. Le coller dans le dépôt

1. Ouvrir le dépôt `coupes-europe`, onglet **Settings**.
2. Colonne de gauche : **Secrets and variables**, puis **Actions**, onglet **Secrets**, bouton **New repository secret**.
3. **Name** : `JETON_GITHUB` (exactement ; GitHub refuse les noms qui commencent par `GITHUB_`).
4. **Secret** : coller le jeton. **Add secret**.
5. Onglet **Actions** du dépôt, **Serveur de notifications (Cloudflare Workers)**, **Run workflow** : le jeton est transmis au serveur.

### 3. Vérifier

Ouvrir l'adresse du serveur suivie de `/sante` (l'adresse est affichée dans le résumé du dernier passage du programme ci-dessus). Après 5 minutes,
la partie `declencheur` doit montrer `"configure": true` et, pour les 4 dépôts, `"etat": "actif"` (le battement tourne). Les dates sont en millisecondes.
Le jeton n'apparaît nulle part.

`actif` prouve seulement que le jeton est lu (les dépôts sont publics). Pour vérifier le droit de relancer : dans un dépôt, onglet **Actions**,
**Battement**, ouvrir le passage en cours, **Cancel workflow** ; sous 10 à 15 minutes, `/sante` doit indiquer pour ce dépôt `"etat": "relance"` (puis `actif`)
et un nouveau passage doit apparaître.

| `erreur` affichée | Cause probable |
|---|---|
| `HTTP 401` | jeton faux, expiré ou supprimé |
| `relance : HTTP 403` ou `404` | le dépôt n'est pas choisi dans le jeton, ou la permission **Actions** n'est pas en écriture |
| `réseau` | panne passagère : un nouvel essai suit |

Renouveler : créer un nouveau jeton (ou **Regenerate token**), remplacer le secret `JETON_GITHUB`, relancer le programme du serveur.
Arrêter : supprimer le jeton sur GitHub (effet immédiat ; `/sante` affiche alors des erreurs 401) ; pour faire taire la fonction, supprimer aussi le secret
`GITHUB_JETON` du Worker dans le tableau de bord Cloudflare (supprimer seulement `JETON_GITHUB` du dépôt ne l'efface pas du serveur).

### Ce que surveillent les battements

| Dépôt | Le battement relance | Restent sur le seul réveil programmé de GitHub |
|---|---|---|
| coupes-europe | soirées, notification du jour, direct des clubs français, classements | fiches de club, rattrapage des résumés, réentraînement du modèle |
| donnees-football | championnats (4 familles), coupes nationales, internationales, agenda, transferts récents | transferts FotMob, enrichissement, photos, résumés internationaux, historique international |
| courses-cyclistes | mise à jour des résultats | rien |
| courses-cyclistes-archives | archives, Wikidata, collectes de sources inachevées | rien |

