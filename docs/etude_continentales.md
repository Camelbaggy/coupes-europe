# Compétitions continentales (nations et clubs) : étude des sources (12/12/2026)

Demande du propriétaire du 12/12/2026 : ajouter les coupes continentales des nations (CAN, Copa América, Gold Cup, Coupe d'Asie, Coupe d'Océanie)
et des clubs (Libertadores, Sudamericana, Ligues des champions CAF / AFC / CONCACAF / OFC). Règle cardinale inchangée : aucune valeur inventée,
aucun contournement de protection, aucune clé récupérée dans une page sans l'accord du détenteur des données.

## 1. ESPN (mesuré le 12/12/2026, un match terminé par compétition)

| Compétition | Slug ESPN | Détail d'un match récent | Historique |
|---|---|---|---|
| CAN | `caf.nations` | buts / cartons / remplacements, compos, 28 stats d'équipe, 14 par joueur, ~200 actions commentées, sans xG | compos dès 2008, stats dès ~2011 |
| Copa América | `conmebol.america` | idem | idem |
| Gold Cup | `concacaf.gold` | idem | idem |
| Coupe d'Asie | `afc.asian.cup` | idem | idem |
| Libertadores / Sudamericana | `conmebol.libertadores` / `conmebol.sudamericana` | idem | depuis ~2008 |
| Ligue des champions de la CONCACAF | `concacaf.champions` | idem (55 actions) | depuis ~2011 |
| Ligue des champions de l'AFC (Elite) | `afc.champions` | **flux Opta complet** (1 314 actions), sans xG | depuis ~2010 |
| Ligue des champions / Coupe de la confédération CAF, AFC Champions League Two | `caf.champions`, `caf.confed`, `afc.cup` | actions clés seules (16-18), 23 stats | récent |
| Océanie | `ofc.*` | absent (HTTP 400) | — |

Sauf l'AFC, flux réduit au sens du projet (moins de 500 actions : ni momentum, ni stats par mi-temps, ni notes).
FIFA (`api.fifa.com`, accord du 26/11/2026) : listes officielles en français (tours, stades) depuis 2019-2021 pour la CAN, la Copa América, la Coupe d'Asie, la
Gold Cup, la Libertadores, la Sudamericana, les Ligues des champions AFC / CONCACAF / OFC, la Coupe AFC, la Coupe de la confédération CAF ; scores, aucun buteur.

## 2. Sites officiels (accord du propriétaire du 12/12/2026 pour les sonder)

- **CAF** (`cafonline.com`) : résultats affichés par des widgets Opta qui exigent une clé client intégrée à la page. Non utilisé.
- **CONMEBOL** (`gol.conmebol.com`) : pages de match vides côté serveur, widgets Opta. Non utilisé.
- **AFC** (`the-afc.com`) : données Sportradar chargées par le navigateur. Non utilisé.
- **Océanie** : site WordPress, rien de structuré.
- CAF, CONMEBOL et AFC « se renseignent » auprès de leurs fournisseurs (12/12/2026) : rien n'est lu tant que leur accord écrit n'est pas arrivé.
- **CAF et CONMEBOL : accord obtenu par le propriétaire le 12/12/2026** (elles déclarent pouvoir autoriser l'usage de leurs données, fournies par Opta,
  et l'accordent pour ce projet : lecture par programme et affichage, avec crédit). AFC : toujours en attente.
  **Accès technique non réglé** : le site de la CAF charge ses données par les widgets Opta v3 (`secure.widget.cloud.opta.net/v3/v3.opta-widgets.js`,
  `opta_settings.subscription_id` dans la page, compétition 741 = Ligue des champions CAF) ; la CONMEBOL aussi (aucun identifiant visible dans la page
  d'accueil). Un abonnement de widgets Opta est en général limité au domaine du site abonné (contrôle du Referer) : l'appeler depuis GitHub Actions
  supposerait de se faire passer pour cafonline.com, ce qui est un contournement (interdit, même avec l'accord). Il n'est pas non plus prévu de
  reconstituer les adresses internes d'Opta en lisant le code des widgets. Il faut donc que la CAF et la CONMEBOL fournissent une voie prévue pour
  un usage serveur : identifiants d'un flux Opta (Stats Perform) autorisant notre usage, liste d'adresses blanche, ou export.

## 3. CONCACAF : accord obtenu par le propriétaire le 12/12/2026

Plateforme de données de la confédération (`api-sdp.concacaf.com/v1/concacaf/football/…`, déclarée dans la configuration publique du site, **sans clé**, réponses JSON
à une simple requête ; données d'origine Opta : `providerId` « opta:… »). Adresses relevées en ouvrant les pages publiques des matchs :

- `competitions/<id compétition>/seasons` -> saisons ; `seasons/<id saison>/matchdays` ; `seasons/<id saison>/matches?matchDayId=` -> tous les matchs (statut,
  date UTC, score, tirs au but `providerPenaltyScoreHome/Away`, `winReason`, `winTeamId`, équipes avec `countryCode`, stade, ville, tour `matchSet.name`) ;
- `seasons/<S>/matches/<M>/header`, `seasons/<S>/match/<M>/matchfacts` (arbitres, stade et coordonnées), `seasons/<S>/match/<M>/summary` ;
- `seasons/<S>/matches/<M>/feed?page=N` : fil d'actions (30 par page ; 125 sur la finale 2026 : tirs cadrés / non cadrés, corners, fautes, buts avec passeur,
  cartons, remplacements, blessures, tirs au but) ;
- `seasons/<S>/matches/<M>/lineups` : compositions (`tacticalFormation`, titulaires `fielded`, remplaçants) ;
- `seasons/<S>/match/<M>/teamstats` : **255 statistiques d'équipe** dont `expected-goals` (xG), possession, tirs, passes, duels, PPDA, distances ;
- `seasons/<S>/match/<M>/playerstats` : **127 statistiques par joueur** (Opta : passes, duels, tacles, récupérations, xG, minutes…) + date de naissance, taille,
  nationalité, poste, numéro, photo.

Identifiants des compétitions : Champions Cup `6430d6c8e51644b49a2c2a9d7e119959` (saisons 2024 à 2027), Gold Cup `f87088fdc8934ca0b5b42a935de73ecc`
(2023, 2025, 2027), Ligue des nations `8f4d0567b7104de7ad50b23af41ee9d8` (2024-25, 2026-27). Gold Cup 2023 : 31 matchs, 231 stats d'équipe, 46 joueurs, compos — même
niveau que 2026. Médias : `media-sdp.concacaf.com/<chemin imagery>` (logos, photos).

Conséquence : pour la CONCACAF, le niveau de détail égale celui des championnats (stats complètes, xG, notes possibles), au-delà d'ESPN. Le fil d'actions (~125
par match) est du niveau du fil UEFA : momentum calculable avec les poids existants (tirs, corners, buts ; pas d'« attaque dangereuse »). Politesse : User-Agent
du projet mentionnant l'accord, une requête par seconde, aucune adresse devinée au-delà de celles relevées ci-dessus.

## 4. Proposition

1. CONCACAF (Champions Cup, Gold Cup, Ligue des nations) depuis la plateforme officielle, au schéma des matchs du projet, dans `internationales/`.
2. Autres confédérations : ESPN (matchs) + FIFA (liste, noms français, tours) en flux réduit, sur le modèle de la Coupe du monde des clubs ; Ligue des champions de
   l'AFC en flux complet ; à remplacer par la source officielle si un accord arrive.
3. Palmarès de toutes les éditions : Wikipédia (`finales_wiki.py`), comme la Coupe de France.
