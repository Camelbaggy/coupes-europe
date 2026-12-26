# Fiches de club, couleurs, historique et parcours européens

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

### Historique européen et palmarès (`histoire.py`, `clubs/historique/`, étape 5)

Détail, règles, cas vérifiés et mesures : `docs/histoire_europeenne.md`. En bref : `clubs/historique/<id UEFA>.json` (108 fichiers, 1,40 Mo bruts / 0,43 Mo gzip, 62 octets par
match, chargés à la demande par l'onglet **Histoire** de la fiche de club ; la fiche `clubs/<id>.json` ne grossit pas). Source : `match.uefa.com/v5/matches?teamId=<id>` SANS
`competitionId` (C1, C2, C3, LC, Supercoupe `SCUP`, villes de foires, Intertoto, Coupe intercontinentale `EUSA`). Saison européenne = 20 juin -> 19 juin dérivée de la DATE
(`seasonYear` incohérent, deux exceptions documentées : finales d'été et août 2020). Finale : match rejoué = le rejoué décide, match unique = score puis tirs au but, deux manches
= CUMUL puis tirs au but puis vainqueur donné par l'UEFA, sinon `?` (« non déterminé », jamais deviné) ; `ecarts` consigne tout désaccord avec le vainqueur UEFA (0 sur les 108 clubs).
Titres = C1 / C2 / C3 / LC / Supercoupe ; villes de foires, Intertoto, Coupe intercontinentale à part. Matchs annulés / arrêtés / forfaits : listés, jamais comptés. Toute la logique
(palmarès, bilan, meilleur parcours) est en Python et testée ; `index.html` ne fait que regrouper (décennies) et afficher. **Collecte** : `python clubs.py --historique` (reprenable,
`--cache DIR` garde le JSON brut HORS du dépôt) puis `--historique --saison-courante` (matchs depuis le 20 juin ; résultat identique à une reconstruction complète) ; les deux
tournent dans `clubs.yml` (lundi) sans bloquer la publication. Ne pas committer `clubs/historique/` à la main. Interface : 5e onglet « Histoire » (`attachTabSwipe` inchangé,
`CLUB_VIEWS`), palmarès, liste des finales repliable, bilan par compétition, saisons par décennie repliables (matchs rendus à l'ouverture), info-bulles `infoBtn`, accent `--club-ink` ;
`python tools/test_histoire_ui.js <url> <dossier>` (Playwright). Un glissement CDP vers la droite déclenche le retour arrière du navigateur headless (sans rapport avec la page) :
les tests de glissement utilisent de vrais `TouchEvent` dans la page.

### Fiches de club (`clubs.py`, `clubs/`, étape 3)

Décisions du propriétaire : entraîneur affiché UNIQUEMENT dans la fiche de club (Wikidata `P286` actif unique puis repli Transfermarkt `clubs.json`, jamais dans les fiches de matchs, mis à jour le 13/12/2026) ; historique européen complet = étape 5 (livrée, voir la section ci-dessus) ;
couleurs = étape 4 (§ Couleurs des équipes) ; 5 alias Wikidata validés. Règle cardinale inchangée : valeur absente = absente (pas d'extrait, pas de stade : rien n'est affiché).
- **Fichiers** (JSON compact, jamais édités à la main) : `clubs/index.json` `{saison, maj, clubs[]}` (108 clubs = les 36 du classement de chaque coupe : `id` UEFA, `nom`,
  `nom_officiel`, `nom_court`, `pays`, `code_pays`, `drapeau`, `francais`, `logos{70,240,700}` (liens UEFA, rien n'est copié dans le dépôt), `competitions[]`, `qid` si
  rapproché, `fichier`) et `clubs/<id UEFA>.json` : `stade` (le plus fréquent à domicile : nom, ville, capacité, ouverture, coordonnées, `source: "UEFA"`), `wikidata`
  (`qid`, `preuve` = `P7361` ou `alias`, `fondation_annee`, `ville_siege`, `site`, `surnom`, `entraineur` (`P286` actif et unique seulement), `titre_wikipedia`, `maj`), `wikipedia` (`extrait`, `titre`, `url`, licence CC BY-SA 4.0,
  `maj`), `saison.matchs[]` (tous les matchs UEFA de la saison, tours préliminaires compris : `match_id`, `date`, `heure_utc`, `comp`, `stage`, `tour`, `journee`, `manche`,
  `domicile`, `adversaire{id,nom,logo,pays,drapeau}`, `pour` / `contre` (point de vue du club), `tab`, `resultat` V/N/D calculé, `statut`, `stade`, et `soiree` = date si
  `soirees/<date>.json` existe) + `saison.forme` (5 derniers résultats) + `saison.prochain`, `rang[]` (classement UEFA actuel par coupe, `rang_precedent`, `tendance`),
  `stats{comp}` (`matchs`, `cumul` = cumuls officiels `compstats`, `par_match` CALCULÉ = cumul / matchs (la possession, la précision et la vitesse ne sont pas divisées),
  `vnd` calculé, `moyenne_competition{valeurs, clubs, maj}` CALCULÉE = moyenne simple des valeurs par match des clubs du classement), `effectif[]` (inscrits UEFA : `id`
  = celui des `players` des soirées, numéro, âge, nationalité, photo, poste ; `joue` et `stats{comp}` (matchs, minutes, buts, passes, cartons, gardiens : arrêts / clean sheets)
  seulement pour qui a des minutes ; `matchs[]` = matchs UEFA joués extraits de `soirees/` via `matchs_joueurs_depuis_soirees`, dédoublonnés par `match_id`), `maj`. `alias_clubs_wikidata.json` (racine, MANUEL) : `{id UEFA: {qid, valide_le, note}}` pour les clubs sans P7361 (Como, Sunderland,
  Torreense, Mjällby, Sint-Truidense, validés le 25/11/2026) ; jamais de rapprochement automatique sans P7361 ni alias.
- **Collecte** (`python clubs.py --tous | --clubs id,id | --test`, Python stdlib) : listes de saison UEFA (3 requêtes, `uefa.fetch_season_matches`, cache vidé avant lecture),
  classements, cumuls d'équipe (`compstats team-statistics`, tous les clubs d'une coupe en 1-2 requêtes), effectif inscrit (`comp.uefa.com/v2/players` : le filtre par club est
  IGNORÉ, on lit toute la compétition puis on filtre `clubId` ; seulement en mise à jour complète, sinon l'effectif précédent est gardé), stats des joueurs (`player-statistics`
  par lots de 50). Wikidata : UNE requête SPARQL (P7361 + alias) pour tous les clubs à rafraîchir ; Wikipédia FR : API MediaWiki `action=query&prop=extracts|info|pageprops&exintro&explaintext` par LOTS DE 20 titres (titres lus dans le
  lien Wikidata, redirections suivies, pages d'homonymie écartées ; extrait = paragraphes entiers jusqu'à 250 caractères, 900 au plus). **Ne pas utiliser `rest_v1/page/summary`
  page par page** : mesuré le 25/11/2026, l'API REST répond HTTP 429 quasi systématiquement (4 résumés en 15 min, `Retry-After` qui s'allonge si on redemande trop tôt) alors que
  le lot MediaWiki passe (6 requêtes pour 108 clubs). 2,2 s entre requêtes, `Retry-After` respecté, **3 échecs de suite = on laisse le reste au passage suivant** ;
  fichiers écrits au fur et à mesure (l'index aussi, même si Wikipédia échoue). Cache : `wikidata` / `wikipedia` relus seulement après 30 jours ou s'ils manquent ; un échec ne remplace JAMAIS une valeur obtenue ;
  un fichier n'est réécrit que si son contenu change (hors horodatage `maj`, sauf ceux des blocs Wikidata / Wikipédia qui servent de cache). La fondation = année seulement
  (la précision d'une date Wikidata n'est pas lue : un 1er janvier peut être un défaut). Surnom : 1 club sur 108 en français (rien n'est inventé).
- **Mise à jour** : (1) chaque passage de soirée (`run_pipeline.py`, après `historique.publier_soiree`) appelle `clubs.apres_soiree` : fiches des clubs qui ont joué +
  ceux de `clubs/etat.json` `{a_refaire}` (clubs d'un passage précédent dont la mise à jour a échoué) ; **jamais bloquant** (exception, UEFA illisible : journal, les clubs restent
  « à refaire », la notification part quand même) ; sans `clubs/index.json` (premier remplissage pas encore fait) : ignoré. Les fichiers partent dans le même commit que `data.json`
  (`publier.sh` ajoute `clubs/`). (2) `clubs.yml` : cron lundi 5 h 17 UTC + dispatch, groupe `clubs`, 40 min, `python clubs.py --tous` puis `publier.sh --clubs` (clubs/ seul : jamais
  `data.json`, `soirees/` ni `etat_soirees.json`, donc aucun effet sur le battement / la notification). Sert à rattraper effectifs, prochains matchs, soirées reconstituées depuis
  (champ `soiree`), Wikidata / Wikipédia. La moyenne de compétition d'une fiche date de sa dernière mise à jour (affichée dans l'info-bulle).
- **Interface** (`index.html`) : feuille `#club-sheet` (même tiroir que match / joueur : `attachSheetDrag`, pleine hauteur, fermeture vers le bas) à 4 onglets Aperçu · Matchs · Stats ·
  Effectif, glissement par `attachTabSwipe` (3e usage du composant) ; textes de méthode / sources / crédits dans des `infoBtn` (le crédit Wikipédia CC BY-SA reste visible en une
  ligne). **Empilement dynamique** : `bringToFront(el)` donne un z-index croissant à l'ouverture (club au-dessus du match qui l'ouvre, match ouvert depuis un club au-dessus du club,
  joueur au-dessus de tout), chaque fermeture (bouton, glissement, fond, Échap = `closeTopSheet`) ne ferme que la feuille du dessus ; `syncBodyLock` gère le blocage du défilement
  de la page ; `#info-pop` est à 100000. Points d'entrée (`clubLink(id, html)` : bouton seulement si le club est dans `clubIndex`, sinon texte simple) : noms de l'en-tête de la
  fiche de match, lignes du classement (`tr.clickable`), étiquette de club des cartes françaises, en-têtes des compos, nom du club dans la fiche joueur, adversaires dans l'onglet
  Matchs. **Matchs** : groupés par tour ; un score encadré (`soiree` renseignée) appelle `openMatchFromClub` : charge `soirees/<date>.json` (`soireeCache`) et ouvre
  `openMatchModal(id, data, compKey)` (la soirée affichée en arrière-plan ne change pas). **Effectif** par poste (inscrits avec numéro ou minutes seulement, le reste compté dans
  l'info-bulle) ; un joueur ouvre la fiche complète (`openPlayer(pid, match)`) s'il figure dans la soirée chargée, sinon une fiche RÉDUITE bâtie sur `clubs/<id>.json` (sans note :
  elle se calcule match par match). `dateEnToutesLettres` : « Soirée du 2026-11-04 » devient « Soirée du mercredi 4 novembre » à l'affichage (libellés enregistrés inchangés).
- **Aperçu : prochain match, forme, équipe type de la saison** (17/12/2026) : `saison.prochain` / `saison.forme` des fichiers ne connaissent qu'une source (championnat OU coupes UEFA : un match de Coupe de France de décembre était masqué par la journée de janvier) ; la page les recalcule sur `matchsSaisonClub` (même liste que l'onglet Matchs : `prochainClub`, `formeClub`), et redessine l'Aperçu quand `matchs_nat` / `matchs_intl` / FotMob arrivent (`rafraichirApercuClub`). Équipe type (`equipeTypeClubHtml`, terrain `.et-pitch` des compétitions) : effectif ACTUEL (sans `parti` ni départ FotMob depuis le 1er juillet sans retour, `joueurParti` ; attend `f._ft`), minutes = `stats[comp].minutes_played_official` sinon somme de `matchs[].minutes`, note = moyenne des `matchs[].note` (sinon `note_moyenne` pondérée), formation parmi `EQ_FORMATIONS` (= `stats_competition.FORMATIONS`) qui maximise le total des minutes ; lignes selon les chiffres de la formation (milieux répartis par minutes, ou par profondeur `y` si `pos_moy`), côté gauche / droite d'après `pos_moy` {x, y, n} = position moyenne des compositions de championnat (`fiches_ligues.stats_joueurs`, absent pour les clubs UEFA seuls : ordre par minutes, aucun côté deviné), noms ajustés par `equipeTypeAjuster`, rien sous 11 joueurs ; `tools/test_club_apercu_ui.js`.
- **Coefficients UEFA des pays** (`clubs/coefficients_pays.json` `{source: "UEFA", maj, saison, pays: [{code, nom, rang, points}]}`, écrit par `clubs.mettre_a_jour` -> `mettre_a_jour_coefficients`,
  donc à chaque passage de soirée et par `clubs.yml`) : `comp.uefa.com/v2/coefficients?coefficientRange=OVERALL&coefficientType=MEN_ASSOCIATION&seasonYear=<année de fin>` (`pagesize=60`, 55 pays) ; jamais bloquant, réponse illisible,
  incomplète (< 40 pays) ou à rangs en double = fichier précédent conservé, réécrit seulement si le contenu change (hors `maj`). Le navigateur ne peut pas lire cette API (CORS) : la page lit le fichier publié (tri des championnats de la page Compétitions). Fixture : `tools/fixtures/coefficients_pays.json`.
- **Poids mesuré** : voir la section « Mesures » de `docs/etude_fiches_clubs.md` (étape 3).
- **Premier lancement après fusion** : `gh workflow run clubs.yml --ref main` seulement si `clubs/` n'a pas été commité (il l'est avec cette étape ; le cron du lundi suit).

### Couleurs des équipes (`couleurs.py`, bloc `COULEURS` d'`index.html`, étape 4)

Règle validée par le propriétaire le 25/11/2026 (`docs/etude_fiches_clubs.md`, § Couleurs et § Décisions) : couleur d'une équipe dans un match = (1) maillot PORTÉ
dans ce match (`shirt_color` de `home_team` / `away_team`) ; sinon (2) couleur principale du club (`clubs/index.json` → `couleurs`) ; sinon (3) repli neutre (bleu
`#38bdf8` domicile, rouge `#f43f5e` extérieur, les anciennes couleurs). Jamais de couleur inventée : le repli est une couleur d'interface, pas une donnée.
- **Garde-fou de proximité** : ΔE76 (CIELAB D65) < 25 entre les deux couleurs d'un match : l'équipe à l'EXTÉRIEUR prend sa secondaire (maillot `pl02`), à défaut le repli
  neutre (rouge, puis bleu si le rouge est lui aussi trop proche) ; le domicile ne change jamais. Mesuré : avec les maillots portés le seuil ne se déclenche jamais sur les
  40 soirées ; il sert aux soirées sans `shirt_color` (couleurs « club ») et aux données futures.
- **Lisibilité** (WCAG 2.x, calculée à l'exécution contre les fonds réels `--bg-card` / `--bg-main` / `--bg-elevated`, jamais figée dans le JSON) : `texte` = blanc ou NOIR PUR sur
  l'aplat (le pire fond, luminance 0,179, donne 4,58 : >= 4,5 toujours ; avec `#111` ce serait 4,34) ; `bord` (liseré) seulement pour un aplat quasi blanc (luminance > 0,85) ou
  quasi noir (< 0,04), choisi parmi `#e2e8f0` / `#7c8799` / `#1e293b` pour le meilleur contraste au pire avec l'aplat et la page ; `encre` = la couleur éclaircie (mélange par pas de
  5 % vers le texte de la page) jusqu'à 4,5 sur tous les fonds, pour les chiffres et noms colorés (`--home-ink` / `--away-ink`).
- **UNE fonction JS `couleursMatch(m)`** → `{home, away}` = `{fond, texte, bord, encre, source}` (`source` : `maillot` / `club` / `secondaire` / `neutre`) ; `couleurClub(id)` pour une
  fiche de club. Utilisée PARTOUT où deux équipes sont colorées, par variables CSS `--home-color/-ink/-on/-bord` et `--away-…` posées en ligne (`coulPoserMatch(el, m)` sur
  `#match-modal`, `coulStyleMatch(m)` sur les cartes françaises ; pas de couleurs dans la liste des résultats, choix du propriétaire du 25/11/2026) : pastilles des compos (`.player-dot`, classe `lis` = liseré), momentum (dégradés, traits de but, légende ; trait de
  contour des aires si liseré), barres / valeurs / en-tête des stats, pastilles `.sw-eq` (légende des compos), bandeau `.duo-bar` (en-tête de fiche, cartes françaises).
  Une nouvelle vue à deux équipes lit ces variables, jamais de couleur codée. **Fiche de club** : `coulPoserClub` pose `--club-color/-ink/-on/-bord` sur `#club-sheet`
  (bandeau d'en-tête, soulignement de l'onglet actif, rang, pastille D / E) avec la même règle de lisibilité ; sans couleur : accent bleu de la page.
- **Parité Python / JS** : `couleurs.py` et le bloc `// ===== COULEURS : début / fin =====` d'`index.html` sont deux implémentations de la même règle ; `python couleurs.py --test`
  extrait le bloc, l'exécute avec Node et compare des centaines de couleurs et de matchs. Toute modification se fait des deux côtés.
- **Couleur principale d'un club** (`clubs.py`, `couleurs.couleurs_clubs`) : depuis les compositions UEFA (`lineups`) des matchs TERMINÉS de la saison (tours préliminaires compris) :
  `shirtColor` + code du maillot lu dans `kitImageUrl` (`…/Kits/pl01.png`). `principale` = hex le plus fréquent des maillots `pl01` (à défaut `pl02`, puis `pl03` ; à égalité le
  plus récent), `secondaire` = idem pour `pl02` (seulement si la principale vient de `pl01` ; sinon `pl03`), `maillot` = code d'origine, `nb_matchs` = matchs qui fondent la
  principale, `source: "compositions_uefa"`. Un club sans maillot lisible n'a pas de `couleurs`. Cache `clubs/couleurs.json` `{match_id: {d, e: {club: [maillot|null, hex|null]}}}` :
  chaque composition n'est lue qu'une fois (passage de soirée : 60 au plus, les plus récentes d'abord ; `--tous` / `--couleurs` : toutes). Mises à jour avec les fiches (`apres_soiree`,
  `clubs.yml`) ; `python clubs.py --couleurs` ne touche ni aux fiches ni à Wikidata / Wikipédia. Le hex d'un même maillot varie d'un match à l'autre (saisie manuelle UEFA : Liverpool
  #c63349 puis #ff0000) : on prend le mode, et les maillots rayés restent approximatifs (c'est l'hex déclaré, pas un calcul sur l'image).
- **Vérifié** (Playwright 390 x 844 tactile, 40 soirées) : aucune paire de couleurs d'un match sous ΔE 25, contraste du texte posé sur un aplat >= 4,5, encre >= 4,5 sur la page, 0 erreur
  console, 0 débordement horizontal.

## Parcours européen dans les classements des championnats (26/11/2026)

`clubs/europe.json` `{saison, source: "UEFA", maj, clubs: {id UEFA: {comp, statut, sortie?, parcours[]}}}` écrit par `clubs.mettre_a_jour`
(`europe_saison`, listes de saison UEFA + classements, TOUS les clubs engagés, préliminaires compris). `comp` = coupe du dernier match joué ou
programmé ; `statut` `en_lice` (match à venir, ou phase de ligue finie avec rang <= 24 : attente du tirage ; sans vainqueur lisible : en lice,
jamais d'élimination devinée), `elimine` (`winner.aggregate` d'une confrontation, `winner.match` d'un match sans aller / retour ; rang > 24 en fin
de phase de ligue ; `sortie` = tour), `vainqueur` (finale gagnée). Validé sur 2025-26 : 3 vainqueurs (Paris, Aston Villa, Crystal Palace), tous
les autres éliminés. Page : pastille `.eu-b` LDC / LE / LC (couleurs des coupes) après le nom dans le classement d'un championnat, barrée =
éliminé, 🏆 = vainqueur, légende SEULEMENT dans l'info-bulle ⓘ du titre du classement (`badgeEurope`, `legendeEurope`) ; club relié par `uefa_id` (correspondance prouvée) sinon
`uefa_wd` (index des fiches de championnat : P7361 Wikidata unique, `fiches_ligues.py`, jamais utilisé pour fusionner les fiches) ; seulement
pour la saison européenne du classement (`saisonEuropeDe` : « 2026-27 » -> 2027, Norvège « 2026 » -> 2027). État ACTUEL, quelle que soit la journée.
Menu des journées : les journées à venir sont dans l'ordre inverse (la prochaine juste au-dessus de la dernière jouée).
