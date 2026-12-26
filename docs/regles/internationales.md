# Compétitions internationales et continentales

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

## Compétitions internationales (`internationales.py`, `run_internationales.py`, étapes 1 et 3 livrées le 26/11/2026)

Étude, mesures et décisions du propriétaire : `docs/etude_internationales.md` (§ 7). Deux familles : SÉLECTIONS (Coupe du monde `cdm`, Euro `euro`,
Ligue des nations `ldn`, éliminatoires compris) et CLUBS, monde (Coupe du monde des clubs `cdmc`, Coupe intercontinentale `ci`, compétitions à part
affichées AVEC les coupes d'Europe). Données dans donnees-football, `internationales/<comp>/<édition>/` (jour, `index.json`, `classements.json`,
`programme.json`) + `internationales/index.json` ; jamais dans ce dépôt.
- **Sources par match** : UEFA (`collector.build_match`) pour l'Euro (`3`, éliminatoires compris), la Ligue des nations (`2014`) et les
  éliminatoires de la Coupe du monde (`17`, phase QUALIFYING seulement) ; FIFA (`api.fifa.com/api/v3`, accord du 26/11/2026 : liste officielle,
  noms français, tours, groupes, stades, pays des clubs, tirs au but) + ESPN (`ligues.completer_match` via une clé `int-<comp>` enregistrée dans
  `ligues.LIGUES` du processus) pour la phase finale de la Coupe du monde (l'UEFA l'a, mais sans aucune statistique), la Coupe du monde des clubs
  (FIFA 10005 / 107) et la Coupe intercontinentale (FIFA 107, motif « Intercontinentale »). Rapprochement ESPN -> FIFA strict : sélection par code,
  club par noms concordants (`espn._noms_concordent`), un seul candidat ; match = mêmes équipes, jour ±1 ; sinon nom ESPN, tour `TOURS_ESPN`.
- **Drapeaux partout** (décision du 26/11/2026) : en compétition internationale, jamais de logo de club, même pour les clubs de la CdM des
  clubs / Coupe intercontinentale (`logoEspn` ignore une équipe qui a `fifa_id` ou `intl`). Bloc « En direct » (`paysDirect`) : pays lu dans la fiche du
  club (index des fiches, id ESPN), sinon dans les équipes FIFA déjà chargées de l'édition (code pour une sélection, mot distinctif commun pour un
  club, un seul candidat), sinon par le nom dans toutes les fiches (UEFA et championnats : un mot distinctif commun, tous les candidats du même
  pays) ; sinon aucune image (sélection : l’image ESPN, qui est un drapeau).
- **Flux réduit** : moins de `SEUIL_FLUX_COMPLET` (500) actions ESPN = ancien flux (Euro / CdMC 2025 côté ESPN, Coupe intercontinentale) :
  momentum, mi-temps et notes retirés, `flux: "reduit"`. xG : Coupe du monde 2026 seulement (ESPN n'en a pas pour la Ligue des nations).
- **Match** : schéma des coupes + `phase` (`qualification` / `groupes` / `finale`), `groupe`, `tab` ; `stage` league / qualifying / knockout ;
  `actions` jamais publiées. Notes par jour ET par source (UEFA, ESPN). Match fini depuis moins de 2 h : `en_attente`.
- **Classements** : officiels ACTUELS des groupes (`classements.json` : UEFA, dont `phase=QUALIFYING` à demander à part ; ESPN pour les groupes des
  compétitions FIFA, zones `qualifie` / `meilleur_troisieme` / `elimine`). Pas encore de classement recalculé à une date passée (départages par
  compétition à vérifier, jamais devinés).
- **Édition** = `seasonYear` UEFA (Ligue des nations 2026-27 -> 2027) ou année du tournoi FIFA. `run_internationales.EDITIONS` = éditions
  détaillées (récentes, décision 8). Reconstitution : `reconstitution_internationales.yml` (donnees-football, dispatch `comp` / `edition` / `ref`,
  auto-relance, groupe `internationales`) ; jamais d'état ni de notification.
- **Collecte d'un jour, toutes compétitions** (étape 3, `run_internationales.py --date J --donnees DIR [--etat]` SANS `--comp`, workflow
  `collecte_internationales.yml` de donnees-football : dispatch `date` obligatoire + `ref`, groupe `internationales` = celui de la reconstitution,
  timeout 50 min, `publier.sh` ajoute `etat_internationales.json`) : `editions_candidates` = édition de la date + 1 à 4 années suivantes pour `cdm` /
  `euro` (éliminatoires de l'Euro 2028 joués en 2027, de la Coupe du monde 2030 en 2027-2029) ; une édition est retenue si `liste_edition` a au moins
  un match ce jour-là (heure de Paris) ; pour chacune `collecter` (match fini depuis moins de 2 h = `en_attente`) puis `annexes`. Une liste illisible
  ou une compétition en erreur n'empêche pas les autres (jour `partiel`, entrée précédente de la compétition conservée). **Pas d'alerte ntfy d'échec** à
  cette étape (la veille relance tant que des matchs terminés ne sont pas collectés).
- **État** `etat_internationales.json` (racine de donnees-football, 60 jours, `maj` inchangé si rien d'autre ne change) :
  `{J: {statut: complet|partiel|aucun_match, matchs, termines, maj, comps: {<comp>: {edition, statut, matchs, termines, france, phase_finale}}, alertes?}}`.
  `matchs` = matchs de la LISTE du jour (reportés / annulés exclus : un match pas commencé compte, le jour est « partiel » dès le matin) ; `termines` =
  terminés ET collectés en entier ; `france` = une équipe française (sélection ou club) joue ; `phase_finale` = match de groupes ou à élimination
  directe d'une compétition `majeure` (Coupe du monde, Euro ; jamais la Ligue des nations ni les éliminatoires). Un jour sans match est écrit
  `aucun_match` (la veille sait qu'il est relevé).
- **Veille** (`veille_ligues.py`, famille « internationales » en plus de `ligues.FAMILLES`, workflow `WF_INTER` = `collecte_internationales.yml`) : pour les
  jours de `jours_a_examiner`, état publié + matchs prêts d'après les listes UEFA / FIFA (`run_internationales.editions_du_jour`, terminés, coup d'envoi
  il y a >= 2 h) ; mêmes règles que les championnats (`a_lancer(..., cle="comps")` : premier relevé >= 9 h UTC puis prêts > termines connus ; aucun passage
  en file ou en cours, 15 min d'écart, `lancer_collecte` partagé) SAUF qu'un jour sans AUCUN match international n'est jamais lancé. Listes UEFA relues à
  chaque passage (`_UEFA` vidé), une édition sans match un jour donné retenue 1 h par processus (`_SANS_MATCH`). Le battement et la veille de secours de
  donnees-football appellent déjà `veille_ligues.py` : aucun changement de workflow. Limite : un match terminé que ESPN ne fournit pas (collecte
  `partiel` définitif) est relancé toutes les 15 min tant que le jour est examiné (aujourd'hui, hier jusqu'à 12 h UTC) ; une collecte en attente derrière
  une reconstitution (même groupe) peut être remplacée par une autre : la veille relance au passage suivant.
- **Notification commune** : voir la section Fiabilité (nommées : `cdmc` / `ci` toujours, sélections si `france` ou `phase_finale`).
- **Résumés des clubs français et de l'équipe de France** (`resumes_intl.py`, 17/12/2026, demande du propriétaire : « systématiquement un résumé détaillé par Gemini comme dans les coupes d'Europe ») : pour chaque match TERMINÉ et complet (ni `en_attente`
  ni `detail_manquant`) dont une équipe est française (`is_french` : club de cdmc / ci / continentales, sélection FRA de cdm / euro / ldn / éliminatoires), `run_internationales.collecter` (collecte d'un jour ET reconstitution, jamais bloquant) range une carte
  `french_clubs_focus` dans le bloc du fichier de jour, au schéma des coupes (`ai_summary`, `summary_source` gemini | deterministe, `ia_tentatives`, `ai_verified` ; ni `club_rank` ni `club_zone` : pas de classement de phase de ligue) et passe par le MÊME
  `agents_flash` (rédacteur + contrôleur, `summarize_card`, repli `build_deterministic_fallback_summary`). Dossier (`build_match_dossier`) : `competition` = nom + édition, `tour`, `groupe`, `deroule_publie` (buts / cartons / remplacements du fichier quand il n'y a pas d'actions
  UEFA : matchs ESPN ; sinon `ACTIONS_GARDEES` de `internationales.py` ou actions relues à l'UEFA), fil ESPN (`espn.fetch_commentary(slug=…)`, id du match ou rapprochement strict), `tirs_au_but` orientés domicile - extérieur ; prompts généralisés (compétition internationale, phrase de
  conséquence seulement si le dossier la permet : classement, ou issue d'un match à élimination directe). Une carte Gemini n'est JAMAIS refaite ; une carte déterministe est retentée tant que `ia_tentatives` < `MAX_TENTATIVES_IA` (3 rejets du contrôleur = +1 ; 429 / budget
  épuisé = arrêt propre de l'IA du passage, pas un rejet) ; un match sans déroulé ni statistique (résultat seul) reste déterministe, définitif. **Rattrapage** : `run_internationales.py --rattraper-ia` (`resumes_intl.rattraper_ia`, éditions `EDITIONS_IA` = ci 2026, ldn 2027, cdm 2026, cdmc 2025,
  ldn 2025 depuis le 01/06/2025, du plus récent au plus ancien, `--max-cartes` Gemini par passage, fichier réécrit dès qu'il change, rien d'autre que `french_clubs_focus` modifié) ; workflow `rattrapage_ia_internationales.yml` de donnees-football (cron 2 fois par jour, auto-relance).
  **Secret `GEMINI_API_KEY` à créer dans donnees-football** (passé à la collecte, à la reconstitution et au rattrapage) : sans lui, tout reste en déterministe sans échec. Interface : l'onglet Matchs de la feuille d'une compétition internationale montre les cartes (`frCarteHtml`, « Clubs français » /
  « Équipe de France », pastille de rang absente sans classement, lien d'équipe par `equipeLien(t, html, k)`), et la fiche de n'importe quel match (coupes d'Europe comprises) affiche le résumé en tête du Déroulé (`resumeMatchHtml`, `activeCards`) ; source dans l'infobulle. Les cartes d'un tour viennent des fichiers de jour (`loadTourIntl`).
- **Alertes en direct** (`direct_clubs.py`, mêmes règles et mêmes messages que les clubs, § Alertes en direct) : équipe de France et clubs français de
  `cdmc` / `ci`. UEFA (requête dédiée `fetch_uefa_jour`, `uefa.COMPETITION_IDS` inchangé) : `euro` (3), `ldn` (2014), `cdm` (17, éliminatoires ET phase
  finale) ; ESPN : `cdmc`, `ci` (`matchs_espn_jour` : scoreboard du jour, veille lue avant 6 h UTC, liste FIFA de l'édition lue seulement s'il y a un match
  et gardée par processus ; illisible = club français non reconnu, jamais deviné). `espn_vers_uefa` convertit l'événement au format UEFA (id
  `espn-<id>`, `countryCode` FRA pour un club français rapproché par la FIFA, statut UEFA par `statut_espn`, `score.penalty` = `shootoutScore`) ; les buts
  viennent du `summary` ESPN (`keyEvents` -> `buts_depuis_resume`, même format que `uefa.build_events(...)[1]` ; contre son camp = équipe bénéficiaire,
  tirs au but ignorés ; `buts_uefa` aiguille sur le préfixe `espn-`). Lien `?c=<clé>` (`euro`, `ldn`, `cdm`, `cdmc`, `ci`). Fixtures réelles allégées :
  `tools/fixtures/espn_direct/`. Mesuré le 26/11/2026 : `ldn` 2026-11-15 (France 2-1 Turquie, buts avec buteur et passeur), finale CdMC 2025 (3 buts
  Chelsea, PSG reconnu français) ; ESPN n'a pas encore de match `ci` programmé le 16/12/2026 (la FIFA l'a : 16 h UTC).
- **Historique, étape 4** (`histoire_internationale.py`, décision du 26/11/2026 : RÉSULTATS SEULS, fiches de match complètes réservées aux éditions récentes de
  `EDITIONS` ; règles et mesures : `docs/etude_internationales.md` § 10). Toutes les éditions : Coupe du monde 1930-2026 (FIFA 17, phase finale ; éliminatoires 1934-2026 lus à l'UEFA, compétition 17 phase QUALIFYING (`SOURCES['cdm']['uefa_q']`, `collecter_uefa_q`) : seulement les matchs où joue au moins une équipe de l'UEFA (`confederationType`), car avant 2010 l'UEFA liste aussi les autres zones avec des statuts faux ; « CANCELED » portant un score = statut inconnu `X` ; édition marquée `elim_source`, une édition sans ce champ est relue), Euro 1960-2024
  éliminatoires compris (UEFA 3, `seasonYear` = édition nominale : Euro 2020 -> 2020), Ligue des nations 2019-2027 (UEFA 2014), Coupe du monde des clubs 2000-2025
  (FIFA 107 + 10005), Coupe intercontinentale 2024-2026 (FIFA 107). Dans donnees-football, `internationales/historique/` : `<comp>.json` (éditions, tableaux de matchs
  COMPACTS `[date, phase q|g|f, tour, groupe, dom, ext, sd, se, tabd, tabe, statut, id, dp, rj]`, équipes de l'édition en table), `equipes/<code>.json` (bilans,
  palmarès, matchs de phase finale), `index.json`, `etat.json` (mesuré : 1,4 Mo bruts / 0,5 Mo gzip pour 69 éditions et 5 388 matchs). Code d'équipe : code pays FIFA / UEFA
  d'ÉPOQUE pour les sélections (URS, FRG, GDR, TCH, YUG, SCG, ZAI, INH, CIS : drapeau d'époque `h-<code>` ou vide, jamais celui d'un successeur ; FRG et GER sont deux équipes reliées par `lignee`), `fifa-<IdTeam>`
  pour les clubs. **Vainqueur calculé, jamais deviné** : finale à match unique = score puis tirs au but, match rejoué = le rejoué décide (Euro 1968), égalité sans tirs
  au but = `?` ; le vainqueur de la source (`Winner` FIFA, `winner.match.team` UEFA) CONTRÔLE : désaccord = `ecarts` + `?` (0 sur les 69 éditions). Édition sans finale
  (Coupe du monde 1950) : premier de la poule finale (2 points la victoire avant 1994, aucun départage) seulement s'il est seul en tête (`regle: "poule_finale"`).
  **Classements de groupes historiques** (`classements_groupes_depuis_lignes`, intégrés dans `construire_edition` et complétés hors ligne par `--derives`) : `groupes_pts_v` (2 points la victoire avant CdM 1994 / Euro 1996, 3 points ensuite) et `groupes_classements` (`{idx_groupe: [[code, rang, ex_aequo, j, v, n, d, bp, bc, pts]]}` aux points seuls, `=` si égalité de points), affichés par `histEditionHtml` au-dessus des matchs de chaque groupe.
  `ResultType` FIFA : 1 réglementaire, 2 tirs au but, 3 prolongation, 8 but en or ; `MatchStatus` 9 = forfait (vu une fois). Euro : les huitièmes / quarts à deux manches de
  1960-1976 sont classés « TOURNAMENT » par l'UEFA mais sont des ÉLIMINATOIRES (phase `q`) ; la phase finale n'a que 4 équipes. Défaut de source connu : Coupe du monde
  des clubs 2019 (FIFA : 6 matchs sur 8 à 0-0 sans vainqueur ni tirs au but) : corrigé par `corrections_internationales.json` (ci-dessous).
  Hôte = `HostTeams` FIFA ; UEFA : pays des stades (ci-dessous). Bilans par équipe et compétition
  (`finale` = groupes + élimination directe, `elim` = éliminatoires / barrages) : ed, j, v, n, d, bp, bc, nuls aux tirs au but gagnés / perdus (`ntv` / `ntd`), titres, finales,
  meilleur parcours (`NIVEAUX`, ordre indicatif). Reprenable : une édition finie et écrite n'est plus relue (`--relire`), éditions en cours relues à chaque passage, liste illisible
  ou réduite = rien n'est remplacé, `GITHUB_OUTPUT` `traites` / `restants`. Workflow `historique_internationales.yml` (donnees-football, cron lundi 6 h 23 UTC, auto-relance).
  Fixtures : `python tools/fixtures_histoire_internationale.py <cache brut>`. Mesuré le 26/11/2026 : 77 requêtes, 58 s ; vainqueurs de la Coupe du monde 1930-2022 et de
  l'Euro 1960-2024 conformes à l'histoire (voir l'étude).
  **Décisions du 26/11/2026 (REGLE 2)** : (1) **lignées** `lignees_selections.json` (racine, MANUEL, avec `_sources` et `preuve` par lien) : FRG -> GER, URS -> CIS -> RUS, TCH -> CZE (SVK « issue de »), YUG -> SCG -> SRB (CRO, SVN, BIH, MKD « issues de » ; MNE issue de SCG), ZAI -> COD, INH -> IDN ; RDA sans lien ; équipes restent DISTINCTES (aucun cumul fusionné), champ `lignee` {predecesseurs, successeurs, issue_de, issues, note} dans `equipes/<code>.json` et `index.json`, lien écrit seulement si les deux codes sont dans les données (preuve `id_uefa` = même `homeTeam.id` UEFA avant / après, vérifié : 47, 141, 147). (2) **Corrections sourcées** `corrections_internationales.json` (racine, MANUEL) `{"<comp>/<édition>/<id match>": {score, tab, dp, source, verifie_le, fifa: valeurs d'origine}}` : appliquée SEULEMENT si la source donne exactement les valeurs `fifa` (sinon ignorée + `[WARN]`, `corrections_ignorees`) ; l'édition porte `corrections` + `corrections_source` ; une nouvelle correction rouvre l'édition finie. Coupe du monde des clubs 2019 : 6 matchs corrigés d'après ESPN (scoreboard `fifa.cwc`), 2 déjà concordants ; vainqueur Liverpool, finaliste Flamengo, 3e Monterrey, plus d'`avertissement`. (3) **Hôtes UEFA** = pays des stades de la phase finale (Ligue des nations : tour final à 4), `HOTES_EPOQUE` minimale (Euro 1976 CRO / SRB -> YUG, Euro 1988 GER -> FRG), `hote_source` / `hote_note` ; un hôte peut ne pas participer (Euro 2020 : AZE, ROU). (4) **Drapeaux d'époque** : `drapeau` = `h-<code>` (URS, FRG, GDR, TCH, YUG, SCG, CIS, ZAI ; fichiers Commons du domaine public, licence revérifiée par l'API le 26/11/2026) via `DRAPEAUX_HISTORIQUES` ; INH sans fichier sûr (`a_verifier`) = vide ; `index.html` : `DRAPEAUX_HIST` + `flag()` (`Special:FilePath`, nom d'époque en info-bulle, échec = `img.flag.noimg` masquée) ; parité Python / JS contrôlée par `--test`. (5) Nom UEFA « Russie* » : astérisque retiré (`nom_equipe`).
- **Fiches de nations, de clubs du monde et de joueurs** (`fiches_internationales.py`, 26/11/2026) : étape « Fiches (jamais bloquant) » de `collecte_internationales.yml`
  et `reconstitution_internationales.yml` (12 min au plus, `--budget-joueurs` 3 / 4), sur les fichiers de jour publiés -> `internationales/fiches/` :
  `selections/<code>.json` + `index.json` (matchs, V/N/D et tirs au but calculés, stats d'équipe cumulées par compétition / édition — une stat n'est cumulée que sur
  les matchs qui la portent : `couverture` —, effectif calculé, couleurs, prochain match, Wikidata / Wikipédia), `clubs/<id>.json` + `index.json` + `correspondances.json` (pays d'un club ESPN sans pays : `pays_clubs_espn` = championnat ESPN de l'équipe (`defaultLeague`, `SLUG_PAYS`), sinon Wikidata sur le nom complet ESPN, club unique de pays unique, cache `fiches/cache/pays_clubs.json`, `pays_source` ; table MANUELLE prioritaire `alias_pays_clubs.json` (racine, `{id équipe: {code, nom, preuve}}`, 13 clubs validés le 12/12/2026, preuve = liste FIFA de la compétition : même nom ou mêmes dates et adversaires) ; sinon page Équipes « Pays inconnu »)
  (clubs de la CdM des clubs / Coupe intercontinentale SANS fiche existante ; sinon correspondance par IDENTIFIANT seulement), `joueurs/<NN>.json` (64 fichiers, crc32 de
  l'id) + `index.json` léger + `alias` (id fusionné -> id de fiche), `cache/` (naissances, effectifs UEFA). Règles : sélection -> Wikidata par code FIFA P3441 (KOS -> KVX),
  classe d'équipe nationale masculine (P2094 football masculin, P1532), UN seul candidat sinon `ambigu` / `absent` ; fédération seulement si une seule porte le code ;
  confédération parmi 6 QID fixes ; jamais de sélectionneur. Club créé : Wikidata par nom exact + P31 club de football DIRECT + pays, un seul candidat (`REGLE_CLUBS` 2 :
  Boca Juniors rapproché à tort d'une équipe de beach soccer avant). Joueur : naissances lues sur les inscrits UEFA (`comp.uefa.com/v2/players`, 3 / 2014 / 17) et les
  effectifs ESPN ; fusion UEFA <-> ESPN SEULEMENT par date de naissance + `nom_concorde` + sélection commune + candidat unique, ou même élément Wikidata (P2276 / P3681,
  `encyclo_joueurs.relier`) ; liens vers les fiches de club / de championnat par id identique seulement. Budget : 60 % joueurs, 40 % sélections et clubs ; 429 Wikimedia =
  `Retry-After` puis suite au passage suivant. Mesuré le 26/11/2026 (6 éditions, 1 007 matchs) : 86 nations (86 rapprochées, 0 ambiguë), 22 clubs créés + 12
  correspondances, 4 040 fiches de joueur, 425 fusions prouvées, 0 ambiguë ; 19 Mo bruts (joueurs 15,6 Mo / 2,1 Mo gzip).
- **Interface de l'historique et des fiches (11/12/2026, bloc `INTERNATIONALES` d'`index.html`)** : la page ne fait que lire `internationales/historique/` et `internationales/fiches/`
  (`fcJson`, cache par chemin ; `loadIntlRef` charge l'index des sélections, `historique/index.json` et `clubs/correspondances.json` avec l'index des clubs).
  (A) **Éditions passées** : barre `#intl-nav` « Cette édition | Éditions passées » (mêmes `vueLigue` / `majVueLigue` / `choisirVueLigue` / `renderHistLigue` que les championnats) ;
  `renderHistIntl` -> `histIntlHtml` : choix de l'édition (`?c=cdm&vue=histo&edition=1998`, `histIntlChoix`), palmarès repliable (vainqueur, finaliste, score de la ou des finales
  « Brésil 0-3 France », « 1-1, rejoué 2-0 », hôtes, drapeaux d'époque par `flag()`, « ? non déterminé » tel quel, lignée « … puis … » sans fusion), phase finale (tableau statique `.bracket`
  quand tous les tours sont reconnus par `rangTour`, sinon liste par tour), groupes (LISTE de matchs : les classements de groupe des éditions passées ne sont PAS publiés,
  la page n'en recalcule jamais ; info-bulle), poule finale de 1950 (table publiée), éliminatoires rendus à l'ouverture (`histQToggle`). (B) **Fiche de nation** : `#nation-modal` /
  `#nation-sheet` (mêmes classes `club-*`, `attachSheetDrag`, `attachTabSwipe`, `bringToFront`, dans `SHEET_IDS`), `openNation(code)`, onglets Aperçu (forme, prochain match, bilan, confédération /
  fédération / stade Wikidata, extrait Wikipédia CC BY-SA), Matchs (`matchsIntlHtml` : groupés par compétition / édition, score cliquable -> `openMatchIntl` si le fichier de jour existe), Stats (`statsIntlHtml` :
  `couverture` en « (sur N m.) » + info-bulle), Effectif (calculé, `openJoueurIntl`), Histoire (`nationHistoireHtml` : palmarès, bilans phase finale / éliminatoires, meilleur parcours, lignée) ; une
  équipe sans fiche (RFA, URSS…) n'a que l'onglet Histoire. (C) **Joueur international** : `openJoueurIntl(id)` lit le fichier `joueurs/<NN>.json` (`NN = crc32(id) mod 64`, `crc32` en JS = zlib),
  sinon l'`alias` de `joueurs/index.json` (1,1 Mo, chargé seulement dans ce cas) ; fiche réduite dans `#player-sheet` (équipes, club seulement si `liens` prouvés par identifiant, cumuls, matchs, photo
  Commons avec crédit via `encJoueur`) ; la fiche internationale du MÊME identifiant est fusionnée dans la fiche joueur (§ Fiche joueur). (D) **Regroupement des
  fiches d'équipes** : `equipeLien(t, html)` selon `ctxComp` (compétition du match affiché) : sélection -> `nationLink(code)` ; club du monde -> `cibleClub(t)` = fiche FUSIONNÉE d'après
  `correspondances.json` (ids de fiche publiés, jamais un nom), sinon fiche `clubs/<id>.json` du club du monde (`hasClub` inclut `source: 'intl'`, `loadClub` / `adapterClubIntl`) ; id `fifa-<n>`
  d'un programme ou d'un historique relié à l'id ESPN SEULEMENT par une paire prouvée (`fifa_id` des correspondances, de l'index des clubs ou d'un match qui porte les deux : `noterPaire`,
  `fifaEspn`). Les matchs de CdM des clubs / Coupe intercontinentale s'ajoutent à l'onglet Matchs de la fiche principale (`enrichirClubIntl` : `matchs` de la correspondance, sinon résultats seuls de
  `historique/equipes/fifa-<id>.json`). `fiches_internationales.py` publie `fifa_id`, `espn_id` et `matchs` dans chaque correspondance (la page retombe sur l'historique tant que la passe
  « Fiches » n'a pas été rejouée). Cause du bug PSG d'origine : `correspondances.json` n'était lu nulle part. Essai : `tools/test_histoire_internationale_ui.js` (+ `tools/serveur_essai.py`).
- **Compétitions continentales** (étude `docs/etude_continentales.md`, 12/12/2026) : ESPN mesuré (flux réduit sauf Ligue des champions de l'AFC) ; sites officiels sondés avec l'accord du propriétaire : AFC : accord total obtenu le 12/12/2026 (ci-dessous) ; **CAF et CONMEBOL : accord obtenu le 12/12/2026**, mais leurs données passent par des widgets Opta liés au domaine de leur site : non utilisées tant qu'elles ne fournissent pas une voie d'accès serveur (identifiants de flux, liste blanche ou export) ; **CONCACAF : accord obtenu le 12/12/2026**, plateforme `api-sdp.concacaf.com` sans clé (matchs, fil d'actions, compos, 255 stats d'équipe avec xG, 127 par joueur ; Champions Cup, Gold Cup, Ligue des nations), User-Agent mentionnant l'accord, 1 requête / s.
  **Intégration CONCACAF** (`concacaf.py`, 12/12/2026) : compétitions `ccc` (Coupe des champions, clubs, rangée avec les coupes d'Europe / clubs du monde), `gold` (Gold Cup) et `cnl` (Ligue des nations
  de la CONCACAF, édition = année de fin : « 2026/2027 » -> 2027) dans `internationales.COMPETITIONS` (clé `sdp`) : `liste_edition` lit la saison de la plateforme (`saison` : PREMIÈRE année du nom, dernière
  pour `cnl`), `collecter_jour` détaille chaque match terminé par `concacaf.completer` (fil `matches/<id>/feed` paginé par 30, `lineups`, `teamstats`, `playerstats`, `matchfacts`) au schéma des coupes :
  ids `concacaf-<hex>`, déroulé (buts avec passeur, cartons, remplacements : `player` = entrant, `relatedPlayer` = sortant), actions pour le momentum (`attempt-saved` porte l'équipe qui ARRÊTE : tir cadré
  de l'adversaire si c'est son gardien, contré sinon, + SAVE ; `attempt-missed` = tir non cadré ; faute = équipe fautive + coup franc adverse), stats par mi-temps `uefa.half_stats`, stats d'équipe et
  de joueur = clés Opta ramenées aux noms ESPN (`OPTA_ESPN`, `OPTA_ESPN_EQUIPE`) pour réutiliser `ligues.JOUEUR_CLES` / `construire_stats` (clé en double dans la liste d'un joueur : la première compte),
  but contre son camp : l'équipe du fil (`side`) est la BÉNÉFICIAIRE (vérifié sur 3 matchs ; 112 / 113 scores reconstitués exacts, le dernier = fil vide -> `buts_incomplets`), tours = `traduire_tour` (« League A - Semifinals » -> « Ligue A · Demi-finales », groupes de la Ligue des nations préfixés par la ligue) et, quand la plateforme ne nomme pas les tours à élimination directe (Gold Cup), `nommer_tours` (paliers 8 / 4 / 2 / 1 matchs, sinon vide), classements de groupe = ESPN CONTRÔLÉ (`concacaf.classements`, 12/12/2026 : l'API `standings` de la plateforme répond sans équipes ; le paramètre `season` d'ESPN est mal étiqueté, donc chaque groupe ESPN des saisons voisines est comparé au bilan recalculé sur nos matchs de groupe terminés : mêmes équipes, J / V / N / D / BP / BC / points identiques, sinon groupe NON publié ; codes ESPN différents `CODES_ESPN` GDL / BVI / BOE / USVI ; zone lue dans la note pour la ligue du groupe, « Possible promotion » = aucune ; mesuré : 22 groupes sur 22 concordants, Gold Cup 2025 et Ligue des nations 2024-25 / 2026-27), palmarès de toutes les éditions = Wikipédia (`finales_wiki.py` : `ccc` « Coupe des champions de la CONCACAF », 60 éditions depuis 1962 avec le nom de chaque époque ; `gold` « Gold Cup (CONCACAF) », 28 éditions, Championnat de la CONCACAF 1963-1989 = poule finale (vainqueur et 2e) ; `cnl`, 4 éditions ; sélections lues dans le modèle `{{XXX football}}`, `CODES_WIKI` ESA -> SLV ; onglet Historique : `palmaresWikiHtml` quand il n'y a pas d'historique de matchs), notes par source (`sdp`), compos placées d'après `tacticalX/YPosition`, tirs au but = `providerPenaltyScore…` quand `winReason` = « Penalties ». Drapeau = pays (ISO 2 des clubs -> code FIFA ;
  sélections : `acronymName`), noms français des sélections `PAYS_FR`. Jamais nommées dans la notification commune ; aucune alerte en direct. `run_internationales.EDITIONS` : ccc 2027 / 2026, cnl 2027 / 2025,
  gold 2025. Page : `CLUB_MONDE` / `CLUBS_INTL_KEYS` (ccc), `SEL_KEYS` (gold, cnl), logos ESPN 2298 / 59 / 2406, direct ESPN `concacaf.champions` / `concacaf.gold` / `concacaf.nations.league`.
  Tests : `python concacaf.py --test` (fixtures réelles allégées `tools/fixtures/concacaf/` : finale CC 2026, listes CC 2026 et Gold Cup 2023) ; `python concacaf.py --liste ccc:2026`.
- **CAF et CONMEBOL par la FIFA + ESPN** (demande du propriétaire du 12/12/2026, en attendant un accès serveur aux données Opta des confédérations) : `cafcl` (Ligue des champions de la CAF,
  FIFA `cse5oqqt2pzfcy8uz6yz3tkbj`), `cafcc` (Coupe de la Confédération, `bx57cmq1edfq53ckfk791supi`), `can` (Coupe d'Afrique des nations, 400132623), `lib` (Copa Libertadores, 2000001035),
  `sud` (Copa Sudamericana, 2000001042), `copa` (Copa América, 400125862) dans `internationales.COMPETITIONS` (identifiants FIFA récents = chaînes) ; détail ESPN (`caf.champions`, `caf.confed`,
  `caf.nations`, `conmebol.libertadores`, `conmebol.sudamericana`, `conmebol.america`) : flux réduit (13-300 actions) SAUF la Libertadores (flux Opta complet : momentum, notes). Secondaires : jamais nommées
  dans la notification, aucune alerte en direct. Édition : `cafcl` / `cafcc` = année de FIN (`edition_saison`, saison FIFA « 2026/2027 » cherchée par `AAAA-1/AAAA`, saison ESPN des classements = année de début) ;
  CAN = année du nom (CAN 2025 jouée jusqu'au 18/01/2026 : `run_internationales.ANNEES_PRECEDENTES`). Tours FIFA ramenés aux libellés communs (`TOURS_FIFA_FR`) ; tours préliminaires = phase `qualification`
  (`QUALIF_FIFA`) ; statut FIFA 9 = « Forfait » (jamais compté ni « à venir » ; score attribué gardé à part, `score_forfait`). **Liste FIFA figée** (CAF : plus mise à jour après les tours préliminaires,
  constaté le 12/12/2026) : `espn_liste` -> `entrees_espn` lit ESPN `scoreboard?dates=AAAAMM` (un mois par requête, l'intervalle de dates n'est pas servi ; cache 10 min par processus) et ajoute les matchs
  ABSENTS de la FIFA (`source: "espn"`, tour d'après le slug ESPN, `TOURS_ESPN`) ; un événement rapproché d'un match FIFA (deux équipes, ou une seule + jour ±1 + même score : `meme_match_fifa`, un seul candidat)
  ne crée rien mais complète le match FIFA resté « à venir » (`score_source: "ESPN"`) ; un match FIFA « à venir » depuis plus de 3 jours et absent d'ESPN est retiré. **Classements de groupe** = ESPN CONTRÔLÉ
  (`classement_concorde` : matchs joués / 2 et buts marqués = nos matchs de groupe terminés + forfaits ; sinon non publié). **Palmarès** de toutes les éditions = Wikipédia (`finales_wiki.PAGES` : `cafcl`
  62 éditions depuis 1965, `cafcc` 23, `lib` 67, `sud` 25 ; `can` 35 et `copa` 48 (sélections : drapeau `{{XXX-d}}` + lien « Équipe de … », code d'ÉPOQUE tel quel (UAR, ZAI), code d'un drapeau en image lu sur
  les autres rangées de la page, `CODES_WIKI` NGR / BUR / LBA ; vainqueur en gras obligatoire, édition future ignorée ; score en italique = poule finale ; Copa América 1959 : deux éditions ; époques
  « Championnat sud-américain » jusqu'en 1967)). Page : `CLUB_MONDE` / `CLUBS_INTL_KEYS` (lib, sud, cafcl, cafcc), `SEL_KEYS` (can, copa), logos ESPN (2391, 76, 58, 1208, 83 ; Coupe de la Confédération sans logo).
  Fixture : `tools/fixtures/continentales/` ; palmarès : `tools/fixtures/finales_wiki/{cafcl,cafcc,can,lib,sud,copa}.wiki`.
- **AFC** (`afc.py`, accord TOTAL de l'AFC obtenu par le propriétaire le 12/12/2026, l'AFC ayant confirmé avoir le pouvoir de l'accorder ; crédit « AFC ») : API du site officiel
  `api.the-afc.com/sportdb-connector/api/v1/` (adresse déclarée dans la configuration publique `widgetApiUrl` de the-afc.com ; sans clé, User-Agent mentionnant l'accord, 1 requête / s, réponses compressées
  même sans `Accept-Encoding`) : `fixtures?competitionCodes=<code>&season=<20262027|2027>&locale=en` (liste officielle : statut, date / heure UTC, stade, équipes, buts, cartons, remplacements) et
  `standings?competitionCode=…` (classements OFFICIELS, publiés tels quels, source « AFC »). Le détail d'un match (actions, stats, compos) n'y a pas été trouvé : ESPN (`afc.champions` = flux Opta complet ;
  `afc.cup` = flux réduit). Compétitions `acle` (Ligue des champions Élite, `afc-champions-league-elite`), `acl2` (Ligue des champions Two, `afc-champions-league-two`), `acup` (Coupe d'Asie,
  `afc-asian-cup`, édition 2027) ; clé `afc` de `internationales.COMPETITIONS` : entrées au schéma FIFA (`source: "fifa"`, `origine: "AFC"`, ids `afc-<id Opta>`) donc même rapprochement ESPN que
  la CAF / CONMEBOL. Pièges : score `homeGoals` = après 90 min, prolongation dans `scoreByPeriods.extraTime` (cumulé ; la liste des buts, périodes 1-4, départage : `score_final`, `prolongation`),
  tirs au but `scoreByPeriods.penalty` (buts du tir au but : période « Penalty Shootout ») ; Coupe d'Asie 2027 publiée « postponed » avec des dates fixées : « À venir » si la date est future ;
  noms en capitales (« GAMBA OSAKA ») ramenés en casse normale ; pays traduits par `afc.PAYS_FR`, drapeaux `ISO_AFC` (codes absents de `FLAG_CODES`). Challenge League non intégrée (absente
  d'ESPN). Palmarès Wikipédia : `acle` « Ligue des champions Élite de l'AFC » (43 éditions depuis 1967 ; 1986, 1991, 1995 : deux éditions la même année), `acup` « Coupe d'Asie des nations
  de football » (18 éditions ; « TTR » = poule finale, `{{IRI football}}` = IRN). Page : `CLUB_MONDE` / `CLUBS_INTL_KEYS` (acle, acl2), `SEL_KEYS` (acup), logos ESPN 2200 (acle), 2243 (acup ;
  ESPN le donne aussi à la LdC Two, non repris). Tests : `python afc.py` ; fixtures `tools/fixtures/finales_wiki/{acle,acup}.wiki`.
- **OFC** (12/12/2026, demande du propriétaire « trouver une solution pour l'Océanie ») : ni ESPN ni site officiel exploitable ; la FIFA (accord du 26/11/2026) publie la liste
  officielle mais AUCUN détail (chronologie et compositions vides, `timelines` / `live/football` mesurés sur les finales 2024 / 2026). Compétitions `ofccl` (Ligue des champions de l'OFC,
  FIFA `4y9msam43q5ddjdrhsvd7fo85`, édition = année) et `ofcn` (Coupe d'Océanie des nations, `1aqs3ix3jq4deh7v9zl6n6cph`) avec `resultats_seuls` : `internationales.match_fifa` = match
  RÉSULTAT SEUL (score, tirs au but, tour, groupe, stade ; déroulé / compos / stats vides, `flux: "reduit"`, `detail: "resultat"`, `source: "FIFA"`, id `fifa-<IdMatch>`), jamais d'appel ESPN ;
  classements de groupe RECALCULÉS (`classements_calcules` : 3 / 1 / 0, rang aux POINTS SEULS, égalité = même rang + `ex_aequo`, différence de buts pour l'ordre d'affichage seulement ;
  source « calculé sur les résultats FIFA (points seuls) »). Drapeaux des membres absents de `FLAG_CODES` : `ISO_OFC` (Tahiti = `pf`). Palmarès Wikipédia : `ofccl` « Ligue des champions de
  l'OFC » (23 éditions depuis 1987, clubs sans gras, gras DANS le score retiré par `score`), `ofcn` « Coupe d'Océanie de football » (11 éditions ; `ARTICLES_SEL` : Tahiti / Nouvelle-Calédonie
  portent le drapeau français sur la page). `EDITIONS` : ofccl 2026, ofcn 2024. Page : `CLUB_MONDE` / `CLUBS_INTL_KEYS` (ofccl), `SEL_KEYS` (ofcn), logo = globe de l'Océanie du projet
  (`img/continents/oceanie.svg`), fiche de match : « Résultat seul : la FIFA ne publie ni le déroulé… ». Jamais nommées dans la notification, aucune alerte en direct.
- À faire (étude § 5) : résumés (IA pour les nouveaux matchs de la France, déterministes pour les anciens), classements de groupe des éditions passées (à publier côté Python), éliminatoires de
  l'Euro 2028 / Coupe du monde 2030 dès leur publication.
