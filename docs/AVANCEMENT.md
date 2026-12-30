# Avancement du projet Coupes d'Europe + championnats (point de reprise)

Dernière mise à jour : 30 décembre 2026 (**valeurs des joueurs calculées par notre modèle** et chantier d'audit, sections ci-dessous). À lire avec `CLAUDE.md` (essentiel et sommaire) et `docs/regles/` (règles détaillées, un fichier par sujet),
`docs/etude_fiches_clubs.md` (étapes 1 à 5 des coupes), `docs/etude_championnats.md` (championnats), `docs/histoire_europeenne.md`,
`docs/historique_classements.md`, `docs/cahier_des_charges_sources.md` (sources à trouver par le propriétaire).

## Résumés vidéo officiels : foot (30/12/2026)

Fiche de match, Déroulé : résumé YouTube officiel (français, puis anglais, puis autre). Règles, chaînes et mesures : `docs/regles/videos.md`.
- **À vérifier** : lecture dans l'appli Android (plein écran compris) ; pays bloqués, dès que le secret `YOUTUBE_API_KEY` existe dans donnees-football (puis relancer `videos.yml` avec `depuis=2026-07-01`).
- **Reste à faire** : le cyclisme (courses-cyclistes).

## Photos dans les compos de match (30/12/2026)

Pastilles des titulaires et liste des entrés : photo du joueur à la place du numéro, numéro en repli. Règle : `docs/regles/interface.md` (§ Compos).
- Alignement refait le même jour (rangées droites et centrées). Cause des pires cas : `usualPlayingPositionId` de FotMob lu avec un cran de décalage (défenseur = « gardien »), corrigé dans `enrichir_matchs.py`.
- Postes des matchs FotMob déjà publiés : réparés par `enrichir_matchs.reparer_postes_donnees` (1 250 matchs, 12 championnats et la LDC de l'AFC 2), notes et équipes types recalculées. Règle : `docs/regles/championnats.md`.

## Documentation découpée (26/12/2026)

`CLAUDE.md` (260 Ko, chargé à chaque conversation) est réduit à l'essentiel et à un sommaire ; ses sections sont déplacées mot pour mot dans `docs/regles/` (15 fichiers).
Un ancien renvoi « `CLAUDE.md` § X » se retrouve par `grep -rn "X" docs/regles/`. Toute nouvelle règle va dans le fichier du sujet, pas dans `CLAUDE.md`.

## Alertes de transferts des favoris (22/12/2026)

Appli Android, écran Notifications, section « Transferts » : « Mes équipes favorites » et « Mes joueurs favoris » (décochées par défaut). Détail : `CLAUDE.md` (§ Application Android).
- **À vérifier** : première alerte reçue sur un téléphone ; textes ; volume un jour de fin de mercato.
- **Limites** : appli Android seulement ; championnats suivis seulement (Nouvelle-Zélande et Pro League de l'OFC : pas de page de transferts chez FotMob) ; délai d'environ 1 h à 1 h 30 en mercato.

## Valeurs des joueurs : tendance du marché figée au dernier mercato (22/12/2026)

- Baisse artificielle d'environ 13 % depuis septembre 2026 supprimée (`marche_jusqu_au`, `docs/valeur_joueurs.md`). Un réentraînement pose lui-même la date.
- Valeur des onze : seulement arg, bra, mls, nor jusqu'à début juin 2026 (fin du jeu Transfermarkt) ; les matchs d'Europe 2026-27 n'en ont pas.

## Valeurs des joueurs : notre modèle (22/12/2026, fusionné)

Remplace partout les valeurs Transfermarkt / FotMob, gardées en repli (source affichée) pour les joueurs que le modèle n'évalue pas (fiche joueur, Carrière, effectifs, onze, page Transferts). Méthode, mesures et limites : `docs/valeur_joueurs.md`.
- **Après fusion** : lancer `transferts_fotmob.yml` dans donnees-football (sinon passage quotidien de 3 h 23 UTC) ; d'ici là les listes n'ont pas de valeur, la fiche joueur affiche le repli. Valeur des onze : à la relecture suivante de Transfermarkt.
- **À vérifier** : durée et mémoire du premier passage réel ; un joueur de chaque type (star, jeune, fin de contrat, Ligue 2).
- **Réapprentissage** : programmé (`entrainer_valeurs.yml`, 12 février et 12 septembre) ; dès que le recensement Transfermarkt sera rafraîchi, les contrats récents seront connus.

## Où on en est

Tout ce qui suit est fusionné sur `main` et en ligne (https://camelbaggy.github.io/coupes-europe/). Données des championnats : dépôt
`Camelbaggy/donnees-football` (Pages), écrit par ses workflows avec le code de `main` d'ici. Enrichissement rétroactif et continu (`enrichir_matchs.py`, `enrichir_matchs.yml`) : FotMob SSR + `ltc`, LFP et 365Scores sous accords écrits, notes (`ratings.py`) et momentum (`uefa.py`) strictement calculés en interne.

**Coupes d'Europe**
- Mises à jour automatiques fiables (état par soirée, page vérifiée avant notification, alertes d'échec, battement + veille de secours).
- Historique des soirées (41 soirées, menu des journées par coupe), reconstitution, classement recalculé, fiches de club (108), couleurs,
  historique européen et palmarès, xG ESPN (Opta). Rattrapage IA : 21 résumés Gemini faits, 9 restants au 26/11 (2 passages / jour).
- 26/11 : **journées à venir** dans le menu (groupe « À venir », la prochaine juste au-dessus de la dernière jouée) avec le **programme**
  (date, heure de Paris, stade) : `clubs/programme.json` (UEFA).
- 26/11 : **alertes ntfy en direct des clubs français** (`direct_clubs.py`, `direct_clubs.yml` lancé par la veille 20 min avant le coup
  d'envoi) : coup d'envoi, chaque but (buteur, minute, passeur), but annulé, fin. Validé sur des matchs du 25/11 rejoués ; **premier soir réel
  le 26/11** (Marseille, Monaco 17 h 45 UTC ; Lyon, Rennes 20 h UTC).

**Championnats** (big 5 + Ligue 2 = principaux, notifiés ; Portugal, Pays-Bas, Belgique, Turquie, Autriche, Grèce, Norvège = secondaires)
- Collecte quotidienne (battement de donnees-football), reconstitution de la saison faite (principaux et secondaires : 0 restant),
  classement recalculé, fiches de club et de joueur (Wikidata, Wikipédia, historique européen), historique des classements (460/466 saisons),
  vue « Saisons passées », notification commune du jour.
- Journées : Wikipédia FR / IT / ES, pages locales NO et TR (306/306, 240/240) ; **journées DÉDUITES du calendrier** pour Portugal, Pays-Bas,
  Belgique, Grèce (`journees_ordre.py`, idée du propriétaire ; 0 erreur sur 850 matchs joués de contrôle) : toute la saison jouée numérotée.
- Programme des matchs à venir par journée (`programme.json` de chaque saison, ESPN).
- **Pastilles européennes** dans les classements (LDC / LE / LC, en lice / barrée = éliminé / 🏆) : `clubs/europe.json` ; légende dans
  l'info-bulle du classement.
- Encyclopédie : clubs norvégiens et turcs reliés (modèle `{{fk}}` développé ; 13/16 clubs norvégiens avec id UEFA).

**Suivi en direct (page)** : bloc « En direct » (accueil et compétition, ESPN depuis le navigateur), fiche de match provisoire, pastilles
« En direct · N » sur les tuiles et point rouge sur les onglets. Pas encore vu sur un vrai match en cours (premier soir : 26/11).
- 26/11 (améliorations direct & tour du jour) : (1) drapeaux pays obligatoires sur les matchs internationaux/européens en direct (jamais de logo club, logos conservés en championnat, chargement optionnel de `internationales/fiches/clubs/index.json` + résolution renforcée par `espn_id` / nom exact / recoupement sans ambiguïté) ; (2) matchs internationaux impliquant une équipe française remontés en tête du bloc « En direct » (accueil et onglet de compétition) avec `.is-fr` ; (3) `defaultTour` / `defaultTourIntl` ouvrent par défaut la journée ou phase du jour même lorsqu'il y a des matchs programmés ce jour-là (même si > 150 min après coup d'envoi avant collecte) ; (4) masquage immédiat des matchs `Terminé · provisoire` (`directDejaCollecte`) dès que leurs résultats définitifs sont publiés dans le cache ou les index (`soireeIndex`, `ligueIndex`, `intlEds`).
- 11/12 : **momentum en direct** (étape 2 du suivi en direct) : bloc `MOMENTUM` d'`index.html` (port JS de `uefa.compute_momentum` + conversion des actions Opta de `ligues.lire_actions`), actions lues dans l'API core d'ESPN (CORS « * » vérifié, résumé insuffisant : ~100 actions), flux réduit = message ; parité Python / JS `python tools/test_momentum_parite.py` (écart 0), rendu `node tools/test_momentum_ui.js`. À voir sur un vrai match en cours (cache CDN de l'API core ~5 min contourné par un paramètre `t`, effet réel à confirmer).

## Chantier d'audit (22/12/2026, terminé et en ligne)

Rapport d'audit Antigravity relu, puis traité par lots (PR #168 à #177 ici, #22 dans donnees-football) :
- **Faux xG 0,0 / 0,0** retirés partout (0 restant dans les fichiers publiés), jamais réenregistrés.
- **Lots 1, 3 et 4** : interface (feuilles, contrastes, décimales, ex æquo), fiche joueur (logos et liens prouvés), accessibilité, marges d'encoche.
- **Actualisation** : tirer vers le bas sur les pages principales, bouton ↻ dans les feuilles, retour dans l'appli après 10 min.
- **Lot 2 et 2 bis** : clubs réunis par preuve dans les historiques ; champions lus dans le palmarès Wikipédia (`champions_wiki.py`), et non plus d'après le
  1er du tableau (faux avec des play-offs) ; tableaux qui ne sont pas ceux du championnat écartés (`douteux`).
- **Lot 5** : photos Serie A, logos sombres, confédérations, tests automatiques (`tools/lancer_tests.py`, CI `tests.yml`) et 25 essais d'interface remis au vert
  (`tools/tests_ui.sh`).

À vérifier : actualisation et marges d'encoche sur un vrai téléphone ; `championnats/jpn/2025-26/stats.json` après la prochaine journée japonaise ; logos
sombres (analyse au fil des collectes) ; saisons sans champion connu (crc, hon, gua, alg, eng2, nzl, uae…) ; confédération absente pour GLP, GUF, SMN, TUN.

Décisions du propriétaire (22/12/2026) : alias de clubs confirmés ACTIVÉS (41 noms, `alias_clubs_historique.json`), Al-Ahli Dubaï = Shabab Al-Ahli
compris ; zoom à deux doigts laissé bloqué (`user-scalable=no`, ne pas le reproposer) ; légende des zones du classement rangée dans l'info-bulle du titre.
Fiches de club : le bloc « En championnat » lit aussi l'identité prouvée `cle` des lignes (avant : identifiant de source ou article seulement).
Clubs refondés : Burgos (1936-1983 et actuel) et les autres clubs déjà réunis le RESTENT (décision du propriétaire, 22/12/2026).

## Chantier en cours : Coupe de France et Trophée des champions (11/12/2026, collecte et interface livrées)

Décisions du propriétaire (11/12/2026) : périmètre = Coupe de France dès le 7e tour (ce qu'ESPN publie) + Trophée des champions, flux réduit ;
notification commune : 7e / 8e tours nommés seulement si un club de L1 / L2 joue, dès les 32es toujours, Trophée toujours ; alertes en direct :
Coupe de France à partir des quarts, Trophée toujours. Étude et mesures : `docs/etude_coupes_nationales.md` (copie de l'étude ESPN du 11/12).
- **Livré (code d'ici, workflows dans donnees-football)** : `coupes_nationales.py` (collecte d'un jour -> `coupes/<cle>/<édition>/`, index, programme sur
  21 jours, état `etat_coupes_nationales.json`, reconstitution), `veille_ligues.py` (4e famille « coupes nationales »), `notification_jour.py`
  (règle ci-dessus), `direct_clubs.py` (`cdf` dès les quarts, `tdc`), `collecte_coupes_nationales.yml` + `reconstitution_coupes_nationales.yml`.
  Tests : `python coupes_nationales.py --test && python veille_ligues.py --test && python notification_jour.py --test && python direct_clubs.py --test`.
- **À faire avant le 18/12 (32es)** : fusionner ici, puis dans donnees-football ; lancer `gh workflow run reconstitution_coupes_nationales.yml --ref main`
  (donnees-football) ; relancer `battement.yml` (donnees-football) pour qu'il lise la nouvelle veille ; relancer le battement d'ici
  (`.github/scripts/veille_direct.sh` inchangé : `direct_clubs.py` est lu au démarrage). Vérifier le premier relevé du jour, le programme des 32es
  et, le 18/12, le comportement ESPN EN DIRECT (non mesuré : aucun match avant).
- **Interface livrée (branche `interface-cdf`, à fusionner)** : sous-menu « France » (Ligue 1, Ligue 2, Coupe de France, Trophée des champions) dans « Championnats majeurs » (modèle générique `PAYS`),
  pages `?c=cdf` / `?c=tdc` (tours du plus récent au plus ancien, tours à venir depuis `programme.json`, résultats, fiche de match en flux réduit, « Prochains matchs », sans classement ni focus),
  « Cette édition | Éditions passées » (Trophée seulement, 2 éditions), accueil (derniers résultats, prochains matchs) et direct (`SLUG_ESPN`, `FLUX_REDUIT_CLES`). Essai : `node tools/test_coupes_nationales_ui.js`
  (détails dans `CLAUDE.md`, § Coupes nationales et § Menu latéral). Détail non mesuré : le 18/12 (32es), vérifier sur de vrais matchs EN DIRECT les pastilles et la fiche provisoire.
- **Niveau des équipes (11/12/2026, branche `niveaux-cdf`, non poussée)** : `niveaux_coupes.py` ajoute `niveau` (N2, R3, L1…) + `niveau_source` à chaque équipe des fichiers de jour et du programme, d'après le wikitexte de la
  page Wikipédia de l'édition (`?action=raw`) ; L1 / L2 d'après l'identifiant ESPN. Appelé en fin de `--etat` et de `--reconstituer` (aucun workflow à modifier) et par `python coupes_nationales.py --niveaux --donnees DIR`
  (complète les fichiers publiés). Mesuré : 196/200 équipes, 4 matchs non rapprochés (gentilés). **À faire après fusion** : relancer une collecte (ou `--niveaux` sur un clone de donnees-football) pour remplir les fichiers
  existants ; vérifier que `publier.sh` de donnees-football commite `coupes/` en entier (`niveaux.json`, `niveaux_lu.json`). À vérifier : nouvelle page Wikipédia des éditions suivantes (titre `Coupe de France de football AAAA-AAAA`).
- **Racines et score corrigé (11/12/2026, branche `niveaux-gentiles`, non poussée)** : `niveaux_coupes.mots_racine` rapproche gentilés / formes longues / noms tronqués (brest / brestois, bayonne / bayonnais…) : les 4 matchs non
  rapprochés le sont maintenant (197/200 équipes, 0 non rapproché ; aucun autre rapprochement modifié). `corriger_score` : un match terminé de CdF au nul SANS tirs au but chez ESPN prend le score (ou les tirs au but) de Wikipédia s'il est
  rapproché par les deux noms ; `score_source: "Wikipédia"` + `score_espn` ; 1 cas réel (Tefana - Thionville 0-0 -> 0-4). `index.html` n'est pas touché : pas de mention du `score_source` à l'affichage (à décider par le propriétaire).
  À faire après fusion : relancer `python coupes_nationales.py --niveaux --donnees <clone donnees-football>` (ou une collecte) pour réécrire les fichiers publiés.
- **Reste à faire** : fiches MINIMALES des clubs amateurs (nom, ville, niveau, parcours dans la coupe ; pas d'effectif ni de logo, jamais de Wikidata sans preuve ; `niveau` L1 / L2 déjà posé dans les fichiers) ;
  plafonner les blocs « Derniers résultats » de l'accueil les jours de gros tour (32 matchs au 8e tour).

## Chantier en cours : compétitions internationales (26/11/2026)

Étude et décisions du propriétaire : `docs/etude_internationales.md` (§ 6-9). Fait et fusionné :
- Étape 1 : collecteur (`internationales.py` ; UEFA, FIFA + ESPN), `run_internationales.py`, reconstitution des 6 éditions récentes
  (`reconstitution_internationales.yml` de donnees-football, lancée le 26/11, se relance seule).
- Étape 2 : interface (accueil « Coupes de clubs » avec CdM des clubs et Coupe intercontinentale, « Sélections nationales », menu des
  tours par édition, groupes, tableau final, focus France ; `tools/test_internationales_ui.js`).
- Étape 3 : collecte du jour (`collecte_internationales.yml` lancé par la veille de donnees-football), `etat_internationales.json`,
  notification commune (France, phases finales Euro / CdM, toujours CdM des clubs et Coupe intercontinentale), alertes en direct des Bleus
  et des clubs français en CdM des clubs / Coupe intercontinentale (`direct_clubs.py`, ESPN pour ces deux-là).
Reconstitution FINIE le 26/11 (185 jours, 6 éditions ; relancée à 9 h 40 UTC pour les libellés de tour FIFA, quelques minutes) ; page vérifiée
sur les données complètes (tableau final, groupes). Accueil : menu latéral + Prochains matchs (26/11). À vérifier : premier passage réel de la veille
internationale ; **16/12/2026, finale intercontinentale du PSG** : événement ESPN pas encore programmé au 26/11 (alertes à confirmer le jour
même : `python direct_clubs.py --veille` vers 15 h 40 UTC) ; Ligue des nations en mars 2027. Reste à faire : résumés (IA pour les nouveaux
matchs de la France, déterministes pour les anciens), fiches de sélection et historique (FIFA depuis 1930, UEFA depuis 1960), classement
d'un groupe à une date passée, alerte ntfy d'échec de la collecte internationale, éliminatoires Euro 2028 / CdM 2030 quand l'UEFA les publie,
puis autres continents et amicaux.

- **11/12/2026 : interface de l'historique et des fiches internationales** (branche locale, pas encore poussée). (A) Barre « Cette édition | Éditions passées »
  (`#intl-nav`, même mécanique que `#ligue-nav`) dans cdm / euro / ldn / cdmc / ci : `?c=cdm&vue=histo&edition=1998`, palmarès repliable (vainqueur, finaliste, score
  de la finale, hôte, drapeaux d'époque, « ? non déterminé », lignée), puis tableau final / liste par tour, groupes (matchs seulement), éliminatoires (rendus à l'ouverture),
  poule finale de 1950. (B) Fiche de nation `#nation-sheet` (5 onglets, `openNation(code)`). (C) Fiche réduite de joueur international (`openJoueurIntl`, shard crc32 + `alias`).
  (D) Regroupement des fiches de club : cause du bug « PSG de la Coupe intercontinentale non relié » = `correspondances.json` jamais lu par la page, clubs `source: 'intl'`
  exclus de `hasClub` et illisibles par `loadClub`, ids `fifa-<n>` des programmes inconnus de l'index ; corrigé (`cibleClub`, `loadClub` des clubs du monde, `enrichirClubIntl`) ;
  `fiches_internationales.py` publie désormais `fifa_id` / `espn_id` et les `matchs` de chaque correspondance. Test : `tools/test_histoire_internationale_ui.js`.
  À vérifier après la prochaine passe « Fiches » de donnees-football : `correspondances.json` avec `fifa_id` / `matchs` (sinon la page retombe sur l'historique, résultats seuls) ;
  classements de groupes des éditions passées NON publiés (rien n'est recalculé dans la page) ; `tools/test_accueil_ui.js` et `tools/test_histoire_ui.js` échouent déjà sans ces
  changements avec les données du jour (première tuile de championnat sans fiche ouvrable / sélecteur `.hi-pal`), à reprendre séparément.

## Portraits complémentaires des joueurs (13/12/2026)

Accords écrits obtenus par le propriétaire (**`salimt/football-datasets`**, **LFP**, **Premier League / FPL**, **LaLiga**, **Lega Serie A**, **FotMob**) combinés au pont ouvert CC0 **Reep v1** (`reep.football`) pour combler les portraits manquants (4 585 joueurs sans photo au départ sur 20 722, soit 22,13 %) :
- **`transfermarkt.py` (`REGLE = 3`)** : fusion non bloquante des 92 671 profils `salimt/football-datasets` (`charger_salimt`, `fusionner_salimt`, noms locaux `alt_name` pris en compte dans `relier()`).
- **`photos_joueurs.py`** (appelé sans bloquer par `fiches_ligues.construire` et chaque lundi 7 h 15 UTC + dispatch par `photos_joueurs.yml` dans `donnees-football`) : collecte LFP (L1/L2 `ma-api.ligue1.fr` séquentiel keep-alive + 0,15 s, `ligue1.image/players/` hors maillots `image.mpg/`), Premier League (FPL, HEAD 200), LaLiga (clé Apim rafraîchie auto si 401/403, hors `/default/` et `/gk/`), Lega Serie A (Opta UUID Reep puis club prouvé + numéro + `nom_concorde`), sauvetage Transfermarkt/`salimt` via Reep, et CDN FotMob via Reep (HEAD 200). Produit `championnats/photos/{photos,etat,cache}.json`.
- **Interface (`index.html`, `PH`, `photoComplement`, `pjTete`)** : priorité stricte `UEFA/CONCACAF/ESPN > Wikimedia Commons > API ligues (LFP / Premier League / LaLiga / Lega Serie A) > Transfermarkt > FotMob`, avec crédit exact affiché pour chaque source complémentaire.

## À vérifier à la reprise

1. **Soir du 26/11** (FAIT pour la page : direct validé en ligne pendant Kairat-Mjällby, 15 h 30 UTC ; statuts ESPN vus : FIRST_HALF, HALFTIME, SECOND_HALF, IN_PROGRESS (en plein match, traité comme « en cours »), FULL_TIME ; sonde supprimée) (tâches programmées dans cette session : 15 h 35, 17 h 47, 17 h 52, 20 h 02 UTC) : page en direct pendant Mjällby-Kairat,
   puis alertes `direct_clubs.yml` (valeur réelle du statut UEFA « en direct », buts, anti-doublon) ; analyse de `tools/sonde_direct.py`, puis
   SUPPRIMER cette sonde (temporaire) ; proposer l'étape 2 du direct (momentum en direct, port JS avec test de parité) au propriétaire.
2. Week-end du 28-30/11 : notification commune avec les championnats ; journées déduites sur les nouveaux jours (por / ned / bel / gre).
3. Lundi 30/11 : `clubs.yml` (fiches, historique, `programme.json`, `europe.json`).
4. Deux matchs à venir mal placés par la déduction des journées seraient possibles (reports reprogrammés) : rien à faire, ils se recalent une
   fois joués ; à surveiller sur le programme.
5. Reconstitution et collecte partagent le groupe de concurrence `championnats` : une reconstitution qui se relance annule une collecte en
   attente (vu le 26/11 sur des collectes manuelles ; la veille relance la collecte quotidienne). À revoir seulement si une nouvelle
   reconstitution longue est lancée.

## En attente du propriétaire

- API de la LFP (Ligue 2 en flux complet) : adresses `ma-api.ligue1.fr` relevées sur une page de match (Eruda / F12, onglet Réseau, filtre
  « ma-api ») + confirmation de l'accord.
- Secret `NTFY_TOPIC` dans donnees-football (alertes d'échec des championnats ; Claude ne peut pas vérifier les secrets de ce dépôt).
- Renommage des dépôts (coupes-europe -> football, courses-cyclistes -> cyclisme) : prévenir Claude ensuite (liens, workflows,
  `DASHBOARD_URL`, dépôts de redirection).
- Réponses aux demandes d'accord SofaScore / FotMob ; décision sur les API payantes (clés gratuites API-Football / DataSportsAPI à tester,
  puis éventuellement API-Football Pro 16 $/mois, pass Football Charts 49 €) ; football-data.org (gratuit) si besoin d'une 2e source de journées.
- Accord écrit de l'ÖFBL (Autriche) seulement si on veut leurs journées (Wikipédia les donne déjà).
- Décisions : historique de la D2 (36/87 saisons lisibles : chercher une autre source ?), historique des classements des secondaires,
  formules à poules finales (Belgique, Autriche, Grèce) avant le printemps.

## Navigation par barre du bas (11/12/2026, branche `navigation-bas`, non poussée)

- Barre du bas (copie du `.bnav` du cyclisme), page Compétitions (sections, favoris étoilés réorganisables, championnats triés par coefficient UEFA),
  feuille de compétition qui remplace les onglets ; menu latéral, raccourcis de l'accueil et onglets (dont l'onglet France déroulant) supprimés.
  Équipes et Joueurs : « Bientôt disponible ». Détail : CLAUDE.md § Navigation.
- `clubs.py` écrit `clubs/coefficients_pays.json` (généré par `clubs.yml` / passage de soirée : lancer `gh workflow run clubs.yml --ref main` après fusion ; d'ici là la page
  utilise le repli codé du 11/12/2026). Essai : `tools/test_navigation_ui.js` (remplace `test_menu_ui.js`) ; `test_coupes_nationales_ui.js` adapté.
- À vérifier : rendu réel sur téléphone (barre sous les feuilles, geste de retour), fichier de coefficients une fois généré, fusion avec l'app du cyclisme.

## Onglet Matchs par jour (11/12/2026, branche `onglet-matchs`, non poussée)

- Refonte de l'onglet Matchs sur le modèle Sofascore / Fotmob : navigation par jour (‹ Aujourd'hui ›, sélecteur de date sans borne, glissement, `?j=`), une section enroulée par compétition,
  filtre « En direct » (aujourd'hui seulement, superposition ESPN). Détail : CLAUDE.md § Onglet Matchs.
- À vérifier : rendu sur téléphone, rapprochement UEFA / ESPN le soir de coupes d'Europe, fichiers du jour non rechargés pendant la session. Tests périmés à réécrire : `test_accueil_ui`, `test_internationales_ui`, `test_direct_ui`.

## Décisions du propriétaire à retenir

- Une seule notification commune par jour (toutes compétitions jouées), après vérification de la page ; alerte distincte en cas d'échec.
  Les alertes en direct des clubs français (26/11) sont une catégorie à part, demandée explicitement.
- Livraison ntfy instantanée NON activée sur le téléphone (batterie).
- Principaux (notifiés, alertes) = big 5 + Ligue 2 ; tout autre championnat est secondaire (collecté, affiché, jamais notifié).
- Accueil : « Championnats majeurs » puis « Autres championnats » ; drapeau devant le nom de chaque ligue ; « Derniers résultats » sans les
  secondaires ; « Saisons passées » = vue dédiée par championnat.
- Toute légende / aide dans une info-bulle ⓘ, jamais en texte permanent.
- Couleurs des équipes partout où deux équipes s'opposent, SAUF la liste des résultats de l'accueil.
- Résumés IA rattrapés pour la phase de ligue seulement cette saison ; entraîneur affiché UNIQUEMENT sur la fiche de club (jamais dans les matchs) ; 5 alias Wikidata validés.
- Sources : clés jamais dans le chat (formulaire
  sécurisé, secrets du dépôt).

## Pistes possibles (non demandées)

- xG par joueur (ESPN, API core : non exploité).
- Phase finale (février-mai) : vérifier menu des tours, tableau, finale du samedi.

## 13/12/2026 : complétion des données matchs/compétitions et fiches joueurs (Lots 1 à 4, branche `feat/completion-donnees-tm`)

- **Lot 1 (fiches joueurs, entraîneurs, matchs UEFA individuels)** : `transfermarkt.py` (`REGLE = 2`, source/version configurables `TRANSFERMARKT_BASE` / `TRANSFERMARKT_SOURCE` / `version.json`, `nos_joueurs` étendu aux 3 sources — championnats, clubs UEFA seuls, sélections/clubs internationaux —, `profil`, `transfer_type`, `titres` optionnels, photo de dernier repli hors `default.jpg` + métriques dans `etat.json -> photos`), `clubs.py` (coach `P286` actif unique + `matchs` UEFA individuels depuis `soirees/`), `encyclo_ligues.py` (coach `P286` actif unique), `fiches_ligues.py` (`--coupes`).
- **Lot 2 (préparation hors ligne)** : `tools/preparer_transfermarkt.py` (fusion d'exports `dcaribou` et `2scraper`, contrôles anti-régression `--valider`, génération `version.json` / Release GitHub). Outils étudiés et écartés : `worldfootballR` (archivé sept. 2025) et `whoscored-opta-events-scraper` (WhoScored/Tor).
- **Lot 3 (records, clubs et matchs Transfermarkt)** : `transfermarkt_matchs.py` (`records/<comp>.json` depuis 2012-13, `clubs.json` par preuve joueurs + valeur d'effectif + `entraineur` de repli, `matchs/<comp>-<saison>.json` avec arbitre/affluence/formations/`valeur_xi` >= 9/11 + `complement` flux réduit).
- **Lot 4 (secondaires, poules et groupes historiques)** : 7 championnats secondaires ajoutés à `historique_classements.py` ; `groupes_pts_v` et `groupes_classements` précalculés dans `histoire_internationale.py` (dont `--derives` hors ligne) ; `standings_poules` extrait dans `classement_ligue.py` / `ligues.classement_complet` / `run_ligues.py` et affiché dans `index.html`.
- **Interface (`index.html`)** : records historiques dans Historique -> Général ; suppression complète des entraîneurs sur les matchs ; entraîneur (`P286` puis repli TM) et valeur d'effectif sur les fiches de club ; repli photo TM + crédit, `profil`, fusion `j.matchs` + `e.matchs`, titres dédoublonnés et `transfer_type` sur les fiches joueurs.
- **À reporter côté `Camelbaggy/donnees-football` après fusion** : passer `--coupes` à `fiches_ligues.py` dans `collecte_championnats.yml`, exécuter `historique_classements.yml` sur les 7 championnats secondaires et `histoire_internationale.py --derives` (détails dans `docs/integration_transfermarkt.md`).

## 11/12/2026 : statistiques de compétition et équipe type (branche `stats-competition`, non fusionnée)

- `stats_competition.py` : `stats.json` précalculés (classements joueurs / équipes, équipes types par tour terminé) pour coupes d'Europe (`clubs/competitions/`), championnats, internationales, coupes nationales ; branchés (jamais bloquants) dans `clubs.mettre_a_jour`, `run_ligues.collecter` / `reconstituer`,
  `run_internationales.annexes`, `coupes_nationales.traiter_jour` / `reconstituer`. Section « Statistiques de compétition et équipe type » de CLAUDE.md. À faire côté interface : onglets Aperçu / Statistiques de la fiche de compétition.
- **Première génération** : les fichiers n'existent qu'après le prochain passage (ou `python stats_competition.py ...` à la main sur une copie) ; pour les coupes d'Europe un passage de `clubs.yml` (dispatch) suffit.
- `palmares_coupes.py` (nouveau, PAS encore lancé par un workflow) : palmarès de toutes les éditions des coupes d'Europe ; à brancher dans `clubs.yml` (après `clubs.py --historique`, `python palmares_coupes.py --cache`) si le propriétaire valide.
- **Historique « Général » : existant** : championnats `championnats/historique/<ligue>.json` (classement final de chaque saison, publié tel quel, jamais re-trié ni décompté en titres) ; internationales `internationales/historique/` (`<comp>.json`, `equipes/<code>.json` : vainqueurs, finalistes, hôtes, bilans) ;
  coupes d'Europe `clubs/historique/<id UEFA>.json` (finales PAR CLUB seulement, 108 clubs) + `palmares_<comp>.json` (nouveau). **Records historiques** (buteurs, passeurs, apparitions, affluences depuis 2012-13) désormais fournis via `transfermarkt_matchs.py` (`championnats/transfermarkt/records/`).

## Fiche de compétition à 5 onglets (11/12/2026)

`index.html` : la feuille d'une compétition a les onglets Aperçu · Matchs · Classement · Statistiques · Historique (voir CLAUDE.md, § Fiche de compétition). Essai : `tools/test_fiche_competition_ui.js` (fl1, ucl, fl2, cdf, ldn ; captures 390 x 844).
À vérifier : lecture réelle des `stats.json` publiés (ucl / uel / uecl dans `clubs/competitions/`, `championnats/<ligue>/<saison>/stats.json` déjà publiés pour fl1 et fl2 au 11/12) ; `clubs/historique/palmares_<c1|c3|lc>.json` à publier pour l'Historique des coupes d'Europe ; anciens essais Playwright à réécrire.

## Suivi automatique

- **18/12/2026 (06 h 15 UTC)** : aucun échec dans les quatre dépôts ; quatre battements en cours. Coupes d'Europe : soirée du 17/12 (Ligue Conférence) `complet`, 18/18, notifiée ; notification commune du 17/12 partie (uecl). Serveur de notifications : ESPN lu par `site.api.espn.com` depuis le 17/12 au soir (avant : HTTP 403, aucun relevé en direct) ; buts et fin de Monaco - Lincoln et Nordsjælland notifiés ; lien des notifications vers la fiche du match (PR #166, APK 1.0.11). Championnats 16-17/12 `aucun_match`, secondaires et coupes nationales `complet`, Coupe intercontinentale 16/12 `complet`. Rattrapage IA international : 6 résumés restants (429 Gemini, repris par le cron). Agenda des widgets : 41 passages sans échec. Vélo : 16 mises à jour, 6 sources d'archives terminées, 17 saisons complètes, Wikidata le 13/12. Aucune relance.
- **17/12/2026 (06 h 15 UTC)** : aucun échec dans les quatre dépôts, quatre battements en cours. Coupes d'Europe : 15 et 16/12 `aucun_match` ; notification commune du 16/12 envoyée (Coupe intercontinentale). Internationales 16/12 complet (finale CI, PSG 2-0) ; secondaires et coupes nationales 15-16/12 complets. Agenda des widgets 60/60, classements 25/25, transferts 2/2, historique international 2/2 (CI 2026 attribuée au PSG après mise à jour de la FIFA). Rattrapage IA international : 10 résumés Gemini, 20 restants (quota Gemini atteint, reprise par le cron de 6 h 41 / 15 h 41). Vélo : 17 mises à jour, sources d'archives terminées, Wikidata le 13/12.
- **16/12/2026 (06 h 15 UTC)** : aucun échec de collecte. Coupes d'Europe : pas de soirée depuis le 10/12 (15/12 `aucun_match`) ; championnats 14/12 complet, secondaires 14-15/12 complets, coupes nationales 15/12 complet (Coppa Italia, Copa del Rey) ; notification commune jusqu'au 14/12 (15/12 : aucune compétition nommée, normal). agenda_widgets 10/10, transferts_fotmob 17/17, photos 3/3, classements horaires 24/24, android 7/7 ; serveur_notifs 6/7 (échec du 15/12 22:30 = sous-domaine workers.dev pas encore créé, corrigé). Vélo : 17 mises à jour, 6 sources d'archives terminées, aucune saison incomplète, Wikidata le 13/12. Battement des archives tombé deux fois (perte du runner GitHub, 15/12 05:02 et 17:03) : relancé à 06 h 20.
- **15/12/2026 (06 h 30 UTC)** : aucun échec dans les quatre dépôts ; battements en cours partout. Pas de soirée de coupes d'Europe depuis le 10/12 (normal) ;
  notifications communes envoyées jusqu'au 14/12. Championnats principaux et secondaires du 13 et du 14/12 `complet` ; coupes nationales `aucun_match`.
  10 collectes de championnats « annulées » : même cause que la veille (remplacées en attente derrière les reconstitutions du groupe `championnats`), sans erreur.
  Nouveaux : 6 passages de `photos_joueurs.yml` et 6 de `transferts_fotmob.yml` réussis (auto-relance en cours ; 5 065 joueurs sur 22 137 avec série de valeur FotMob,
  13 719 mouvements lus sur 562 clubs) ; 27 passages de `classements.yml`. Vélo : 17 mises à jour réussies, 6 sources terminées, saisons d'archives complètes, Wikidata le 13/12.
- **14/12/2026 (06 h 55 UTC ; relevé retardé de 40 min : authentification GitHub de l'environnement en HTTP 503 de 06 h 15 à ~06 h 50)** : aucun échec dans les
  quatre dépôts ; battements en cours partout. Pas de soirée de coupes d'Europe depuis le 10/12 (aucun passage d'`update_dashboard`, normal). Notifications
  communes envoyées les 11, 12 et 13/12 (championnats ; Coupe intercontinentale le 12/12). Championnats du 12 et du 13/12 `complet` ; internationales du 12/12
  `complet` (ci, cafcc). 9 collectes de championnats « annulées » le 13/12 entre 18 h 19 et 01 h 29 : jamais démarrées (0 job), remplacées en attente derrière la
  reconstitution (même groupe `championnats`) ; la dernière a abouti à 02 h 23. 25 passages de `classements.yml` réussis. Vélo : 16 mises à jour réussies, 6 sources
  terminées, 17 saisons complètes, Wikidata relancé le 13/12 (réussi).
- **13/12/2026 (06 h 30 UTC, 24 h écoulées)** : aucun échec dans les quatre dépôts ; battements en cours partout (courses-cyclistes, archives,
  coupes-europe, donnees-football). Soirées de coupes du 8, 9 et 10/12 : `complet` et notifiées (9, 9, 36 matchs). donnees-football : 24 collectes
  de championnats, 14 de secondaires, 11 reconstitutions internationales réussies. Vélo : 16 mises à jour réussies ; les 6 sources d'archives
  (thesports, mdc, cqranking, museo, cyclingranking, clics) sont terminées, 17 saisons d'archives toutes complètes, dernier Wikidata le 06/12
  (hebdomadaire). Seulement des annulations de concurrence (un battement remplacé, builds Pages), sans erreur.
