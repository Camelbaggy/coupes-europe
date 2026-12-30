# Championnats nationaux

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

## Championnats nationaux (big 5 + Ligue 2 + 7 secondaires : étapes 1-5 livrées)

Étude, mesures, décisions du propriétaire et plan par étapes : `docs/etude_championnats.md` (§ 10-11). Données dans le dépôt SÉPARÉ
**Camelbaggy/donnees-football** (`championnats/<ligue>/<saison>/<AAAA-MM-JJ>.json` + `index.json` + `journees.json`, servi par GitHub Pages,
écrit par ses propres workflows qui prennent le code de `main` ici) ; jamais de données de championnat dans ce dépôt.
- `ligues.py` : ESPN (flux Opta : ~1 500 actions par match, ~110 stats par joueur, xG), matchs AU SCHÉMA des coupes (ids `espn-<id>`) ;
  momentum (`BOX_ENTRY` = entrée dans la surface, poids 2, à la place de l'attaque dangereuse), 14 stats par mi-temps comptées, notes
  (`ratings.py` via `JOUEUR_CLES`), positions des compos depuis le poste Opta, maillot porté, classement ESPN. Pièges : « Own Goal » porte
  l'équipe BÉNÉFICIAIRE ; « Foul » porte l'équipe FAUTIVE ; « Save » inclut les contres des joueurs de champ (arrêts du gardien = acteur gardien).
- `journees_wiki.py` : numéro de journée (absent chez ESPN) lu sur Wikipédia FR (tableau `{{Foot résultat}}`, cases `Jnn` des matchs non
  joués) et IT (Serie A, § Calendario) ; matchs joués : révisions anciennes ; clubs rapprochés par les noms puis par les scores ; contrôle
  « un club une fois par journée » ; jamais de journée devinée.
- `run_ligues.py` : un jour (heure de Paris) par championnat, sans recollecter un match déjà complet ; classement officiel seulement tant
  qu'aucun match postérieur n'a commencé. Essai réel : commit `[test-ligues]` sur une branche `ccr-*` (`test_ligues.yml`).
- **Score final ESPN faux** (`run_ligues.corriger_score_wiki`, 23/12/2026) : `journees.json` garde les `ecarts` de score avec Wikipédia ; le score n'est remplacé
  QUE si les buts du déroulé redonnent exactement celui de Wikipédia (même match, même journée) : `score_source` / `score_espn`, `buts_incomplets` retiré, fichiers
  déjà écrits et classement `calcule` compris ; le classement officiel ESPN n'est jamais touché.
- **Interface** (étude § 12) : une seule application ; sans paramètre = ACCUEIL (`afficherAccueil` : en direct, derniers résultats, prochains matchs ; plus de tuiles depuis le 26/11/2026 : les compétitions sont dans la page Compétitions, § Navigation) ;
  `?c=ucl|uel|uecl` / `?soiree=` = coupes (inchangé) ; `?c=fl1|pl|liga|sa|bl&tour=jN` = championnat (mêmes composants, `LIGUE_KEYS`,
  `buildToursLigue`, `loadJourLigue`, `DONNEES` = Pages de donnees-football ou `?donnees=`). `entrer` (pushState) / `goAccueil` / `route`
  (popstate). En championnat : logo du club à la place du drapeau (`flag()` / `logoEspn`), pas de focus ni de surlignage français, légende des zones ESPN (`legendeLigue`), sources « ESPN (Opta) »
  selon `m.source`. Essai : `node tools/test_accueil_ui.js <url> <dossier> [donnees/]` ; les autres essais Playwright ouvrent `index.html?c=ucl`.
- **Collecte quotidienne** (étape 3, étude § 13) : dans donnees-football, `battement.yml` (~330 min, se relance) et `veille_secours.yml` (cron :37)
  exécutent `veille_ligues.py` (code d'ici) toutes les 10 min : relance `collecte_championnats.yml -f date=J` pour le premier relevé du jour (>= 9 h
  UTC) puis dès qu'ESPN compte plus de matchs « prêts » (terminés, coup d'envoi il y a >= 2 h) que `etat_championnats.json` ; 15 min au moins entre
  deux passages, aucun en cours. `run_ligues.py --etat` : un match terminé depuis moins de 2 h après le coup d'envoi n'est pas collecté (`en_attente`) ;
  reportés / annulés ne bloquent pas un jour. Échec du workflow : alerte ntfy (secret `NTFY_TOPIC` de donnees-football). Notification : section Fiabilité.
- **Classement recalculé et reconstitution** (étape 4, étude § 14) : `classement_ligue.py` (départage par championnat, validé = ESPN sur 96 clubs ;
  `--test`, `--valider`) ; `run_ligues.py --reconstituer --budget-min 40` (jours passés sans fichier, `reconstituee: true`, classement `calcule`,
  jamais d'état ni de notification) lancé par `reconstitution_championnats.yml` (donnees-football, auto-relance). Liga : journées manquantes lues sur
  Wikipédia ES (`journees_wiki.SECOURS`, `calendrier_es`), adoptées seulement si elles concordent avec la page FR.
- **Fiches de club et de joueur communes** (étape 5, étude § 15) : `fiches_ligues.py` (donnees-football `championnats/clubs/`, schéma des fiches
  UEFA ; correspondance ESPN <-> UEFA prouvée par un match de coupe) ; page : index commun, `fusionnerFiches` (une fiche pour un club des deux
  mondes ; joueurs rapprochés par date de naissance + nom), `ficheJoueurSaison`. Tests : `python fiches_ligues.py --test`.
- **Encyclopédie des clubs de championnat** (`encyclo_ligues.py`, appelé par `fiches_ligues.construire`, jamais bloquant) : club ESPN -> article
  Wikipédia cité par la page de la saison (`journees.json` `correspondances`, vérifiées par les scores ; Serie A : tableau « Squadre partecipanti »
  IT, nom du calendrier = `{{Calcio <nom>}}` de la même ligne) ; pages locales : titres lus dans le calendrier TR (liens d'article des boîtes de match), NO = modèle `{{fk|Nom}}` développé par l'API `expandtemplates` (`MODELE_NOMS`, `developper_modele` : un seul lien rendu, sinon rien) -> élément Wikidata (`pageprops.wikibase_item`, doit être un club de football
  P31/P279* Q476028) -> `wikidata` (fondation, siège, site, surnom, `uefa_id` P7361 et stade P115 seulement s'ils sont UNIQUES, `preuve: "article"`)
  + `wikipedia` (extrait FR) ; cache 30 jours. Stade : celui d'ESPN reste ; capacité / ville / ouverture Wikidata ajoutées (`complement`) seulement si
  le nom ESPN partage un mot distinctif avec le nom ou un autre nom (libellés, alias) du stade Wikidata ; sans stade ESPN : stade Wikidata
  (`source: "Wikidata"`). Historique européen des clubs sans fiche UEFA : `histoire.py` -> `championnats/clubs/historique/<id UEFA>.json`
  (donnees-football, budget `--budget-historique` 8 min par passage, reprenable, refait après 180 jours), champ `histoire` {uefa_id, ou, fichier}
  lu par l'onglet Histoire. Mesuré le 25/11/2026 : 96/96 clubs reliés, 86 avec id UEFA (0 désaccord avec les correspondances prouvées), stade
  complété 89/94 (les 5 autres : le club joue ailleurs cette saison ou Wikidata est en retard).
- **Joueurs de championnat** (`encyclo_joueurs.py`, même étape, jamais bloquant) : bloc `wd` de chaque joueur de l'effectif (photo Commons avec
  auteur / licence lisible, taille, lieu de naissance, `carriere` P54 avec années / matchs / buts quand Wikidata les donne, `selection` pour les
  équipes nationales) + `wp` (extrait FR). Rapprochement : `P3681` (id ESPN, refusé si la date de naissance le contredit), sinon footballeur né le
  MÊME JOUR (P569 à précision 11 : une date à l'année, stockée au 1er janvier, ne compte pas) dont un libellé / alias contient tous les mots du nom
  le plus court ; UN seul candidat. Cache 30 jours, `qid: null` retenté après 30 jours. Les photos Commons ne sont affichées que sur la fiche
  joueur, avec leur crédit (pas dans la liste de l'effectif).
  Carrière (`REGLE_CARRIERE` 2, 12/12/2026) : chaque passage porte aussi `qid` (élément du club) et `debut_mois` / `fin_mois` quand la date Wikidata est précise au mois ;
  une entrée d'une règle plus ancienne est relue.

- **Historique des classements** (`historique_classements.py`, `docs/historique_classements.md`, workflow `historique_classements.yml` de
  donnees-football) : classement FINAL de chaque saison de première division des **13 championnats** (principaux + secondaires `por`, `ned`, `bel`, `tur`, `aut`, `gre`, `nor` en année civile ; ESPN depuis 2002-03, Wikipédia FR puis page locale `pt`/`nl`/`tr`/`no`/`it`/`es`/`de`/`en` avant ;
  `championnats/historique/<ligue>.json` + `index.json`), publié tel quel (rang de la source, mentions, pénalités ; jamais re-trié ni décompté en
  titres). `encyclo_ligues.parcours_championnat` rattache les lignes aux clubs actuels (ligne ESPN : `espn_id` ; ligne Wikipédia : `club_wiki` ->
  élément Wikidata = élément de la fiche ; cache `championnats/clubs/wiki_qid.json`) -> `championnat_hist` des fiches (onglet Histoire,
  « En championnat ») et `championnats/clubs/liens_historique.json` (clubs cliquables de la vue « Saisons passées »).
  **Liens vers les autres championnats** (`encyclo_ligues.liens_toutes_ligues`, fin de `fiches_ligues.construire`, 12/12/2026) : une ligne Wikipédia d'un classement passé dont l'élément Wikidata est celui de la fiche d'un club d'un AUTRE
  championnat (relégué, division inférieure, tout championnat futur) est reliée à cette fiche (élément porté par deux fiches = aucun lien ; lien existant jamais remplacé) ; mesuré : 47 liens (fl1 35 -> 60, fl2 23 -> 45).
  Interface : barre `#ligue-nav` « Cette saison | Saisons passées » en tête de chaque championnat (`vueLigue`, `choisirVueLigue`, `majVueLigue`) ;
  « Saisons passées » = vue DÉDIÉE (`#comp-view.histo` masque journées, résultats et classement actuel) : choix de la saison, classement final,
  palmarès repliable ; URL `?c=fl1&vue=histo&saison=1992-93` ; la vue est gardée en passant d'un championnat à l'autre, une coupe la quitte.
  **Titres (22/12/2026)** : `attribuer_titres` n'attribue JAMAIS un titre d'office : égalité au rang 1 = `non_departages` sauf entrée sourcée de `departages_titres.json` (manuel : arg 1932 / 1951, sa 1963-64, sb 1935-36 / 1937-38 / 1986-87) ; saisons à plusieurs poules = seule la poule désignée par son nom compte (sinon `non_departages`, Apertura / Clausura = un titre chacun) ; `illisibles` {n, total, saisons} publié. La page (`generalLigueHtml`) lit `champions` / `clubs` / `illisibles` / `non_departages` (repli sur l'ancien calcul sans ces champs), affiche « N saisons lues sur M » et détaille dans l'info-bulle. Alias (activés / écartés / douteux) : `docs/alias_clubs_a_valider.md`.
- **Champions = palmarès Wikipédia** (`champions_wiki.py`, 22/12/2026, `docs/historique_classements.md` § Champions) : avec des play-offs le 1er du tableau n'est que le leader de la saison régulière. Palmarès par saison (FR, `action=raw`) -> `championnats/historique/champions/<ligue>.json` (relu tous les 7 jours par `historique_classements.collecter`, jamais bloquant) ; `attribuer_titres` : palmarès d'abord, puis départage manuel, puis tableau SEULEMENT pour `SANS_PLAYOFFS` ; publié : `champions`, `champions_source` (dont `controle` contre le décompte par club de la même page), `ecarts_champion`. Parcours des clubs et palmarès des joueurs : 6e valeur d'une ligne `championnat_hist` = titres de la saison (0 / 1 / 2, None = inconnu : jamais de titre d'après le rang). La page lit les fichiers anciens comme avant. Test : `python champions_wiki.py --test`.
  Saison gagnée dont le tableau est illisible ou douteux (23/12/2026) : ajoutée au parcours du club sans rang ni points `[saison, None, None, None, "", titres]` (`_ajouter_titres_sans_tableau`, club reconnu par `cle` / QID), affichée « champion · classement non disponible » ; contrôle : titres de chaque fiche = `clubs[cle].titres` (0 écart).
  Relecture : preuve « champion » (saison, 1er, noms concordants, jamais contre un élément différent) ; champion non relié = titres None (`titre_inconnu`) ; tableau qui n'est pas celui du championnat = `statut: douteux` (`rows_douteux`, hors records / parcours, champion affiché) ; `controle.hors_periode`.
- **Identité des clubs dans les historiques** (22/12/2026, `docs/historique_classements.md` § Nettoyage et identité) : `historique_classements.assainir_fichier`
  (scories `\xa0` / `&nbsp` / `}}` / flèches / lignes non-clubs) puis `identifier_fichier` pose `cle` + `qid` sur chaque ligne et `clubs` {cle: {nom récent, id, titres}} dans
  chaque fichier ; réunion SEULEMENT sur preuve (espn_id / fm_id / élément Wikidata de l'article, redirections MediaWiki suivies / alias validé `alias_clubs_historique.json`),
  jamais sur le nom ; `encyclo_ligues.qids_prouves` -> `championnats/clubs/qid_historique.json` (éléments des clubs hors `PAGES`) ; `finales_wiki.unifier_titres`. La page doit lire `r.cle` / `clubs[cle]`. Les fiches aussi (`_resoudre_cid_ligne`, repli sur `cle`, 22/12/2026 : +926 saisons pour 53 clubs). Décision du propriétaire (22/12/2026) : un club refondé déjà réuni à son prédécesseur le reste (Burgos, Shabab Al-Ahli / Al-Ahli Dubaï…) ; ne pas les séparer.
- **Ligue 2** (`fl2`, ESPN `fra.2`, décision du 26/11/2026) : ESPN n'en publie que les actions CLÉS (buts, cartons, remplacements : 15-22 par match),
  ~33 stats d'équipe sans xG, ~12 stats par joueur. `ligues.LIGUES["fl2"]["flux"] = "reduit"` (`flux_reduit`) : ni momentum, ni stats par
  mi-temps, ni notes (valeurs calculées sur ces données = fausses) ; le match porte `flux: "reduit"` et `source: "ESPN"`, la fiche l'explique.
  Zones ESPN : montée directe (`promotion`), barrages d'accession (`barrage_promo`), barrage de relégation, relégation. Journées et historique :
  pages FR « Championnat de France de football de deuxième division AAAA-AAAA » (toutes les saisons depuis 1933-34 ; « Ligue 2 », « D2 »,
  « Division 2 » sont des redirections). En attente de l'accord du propriétaire : l'API du site de la LFP (`ma-api.ligue1.fr`, publique, sans clé ;
  actions et stats Opta probables, non vérifiées).
- **Championnats principaux / secondaires** (décision du 26/11/2026) : `ligues.PRINCIPAUX` (big 5 + Ligue 2, = `notification_jour.LIGUES`, contrôlé par
  `notification_jour.py --test`) entrent dans la notification commune du jour ; tout championnat ajouté ensuite est secondaire : collecté et affiché,
  jamais nommé dans la notification (et à collecter par un workflow sans alerte d'échec).
- **Championnats secondaires** (décision du 26/11/2026 : hors big 5, pays représentés en LDC 2026-27) : `ligues.SECONDAIRES` = `por` (Liga Portugal),
  `ned` (Eredivisie) : flux Opta complet SANS xG (momentum, mi-temps, notes) ; `bel`, `tur`, `aut`, `gre`, `nor` : flux réduit (comme la Ligue 2).
  Sans source ESPN : Tchéquie (`cze.1` vide), Slovaquie, Ukraine, Azerbaïdjan (HTTP 400). Norvège : saison sur l'ANNÉE CIVILE (`annee_civile`,
  `ligues.saison_de(jour, ligue)` / `libelle_saison` -> dossier `championnats/nor/2026/`) ; `run_ligues` écrit `championnats/saisons.json` {ligue: libellé}
  que la page lit (`chargerSaisons`, `saisonDe`, `ligueBase`). Familles (`ligues.FAMILLES`) : principaux = `collecte_championnats.yml` +
  `etat_championnats.json` (alerte, notification) ; secondaires = `collecte_secondaires.yml` + `etat_secondaires.json` (`run_ligues.fichier_etat`),
  ni alerte ni notification ; `veille_ligues.un_passage` traite les deux familles. Classement recalculé : `points, gd, gf` pour ned / nor / aut, points
  SEULS pour por / bel / tur / gre (règlements non vérifiés : égalité de points = même rang + « = », jamais de départage deviné). **Poules de play-offs** (Belgique, Autriche, Grèce) : lorsque l'endpoint `/standings` ESPN expose plusieurs `children`, `ligues.classement_complet` / `classement_ligue.extraire_poules_espn` extrait `standings_poules` sans modifier les points publiés et `index.html` affiche chaque poule dans l'onglet Classement. Journées : pages FR
  de saison (`journees_wiki.PAGES`) ; pages LOCALES quand la page FR ne donne pas les journées : Norvège = Wikipédia NO « Eliteserien i fotball
  for menn AAAA » (`calendrier_no`, sections « N. serierunde »), Turquie = modèle TR « Şablon:AAAA-AA Süper Lig maçları/maçlar »
  (`calendrier_boites`, fiches de match `tur` / `round` ; lit aussi les « Football box » EN). Alias manuel `alias_equipes_wiki.json` (justifié dans
  `_preuves`) : HamKam = Hamarkameratene. Mesuré le 26/11/2026 : Turquie 306/306, Norvège 240 matchs ; pas de page locale exploitable pour le
  Portugal, les Pays-Bas (page vide), la Belgique et la Grèce : journées DÉDUITES du calendrier ESPN (`journees_ordre.py`, `run_ligues.JOURNEES_DEDUITES`, idée et décision du propriétaire du 26/11/2026 ; date de référence de la journée k = médiane des k-ièmes matchs de tous les clubs, match rangé dans la journée la plus proche seulement si ses DEUX clubs n'y ont qu'un match, complément « journée manquante commune unique » pour les matchs joués seulement, fenêtre de 2 jours pour les matchs à venir ; mesuré sur les 8 championnats à journées Wikipédia : 0 erreur sur 850 matchs joués, 2 sur 1 634 à venir (reports reprogrammés) ; Wikipédia garde la priorité ; inapplicable à la Norvège, dont les journées officielles ne suivent pas l'ordre des dates). Sites officiels vérifiés le 26/11/2026 : Autriche (journées lisibles, mais AGB : publication sur un autre site soumise à accord écrit de l'ÖFBL), Portugal et Pays-Bas (reprise / robots interdits par les conditions), Belgique (accès refusé, HTTP 403), Grèce (robots d'IA exclus) : aucun utilisé. **Cinq secondaires de plus (15/12/2026, sonde du même jour)** : `den` Danemark (ESPN `den.1`, flux réduit : 15-18 actions par match, pas d'xG ; enrichi par FotMob 46 comme `aut` ; journées déduites du calendrier), `cze` Tchéquie (FotMob 122), `pol` Pologne (FotMob 196), `sui` Suisse (FotMob 69), flux Opta complet ; `cyp` Chypre (FotMob 136, flux réduit : le CDN gsm répond HTTP 403 pour ce championnat, aucune action). Journées = `round` FotMob (`cze` / `pol` / `sui` / `cyp`). Départages : `pol` points / confrontations directes / différence / buts, `den` points / différence / buts, `cze` / `cyp` / `sui` points seuls. Ordre de la page Compétitions : rangs UEFA 11-16 (`PAYS_UEFA` compte désormais 17 pays pour la règle « fichier complet »). Aucun n'est dans la notification ni l'alerte d'échec.
  **Postes FotMob** (30/12/2026) : `usualPlayingPositionId` va de 0 (gardien) à 3 (attaquant) ; lu avec un cran de décalage jusqu'au 30/12/2026, il faisait des défenseurs des « gardiens ». Les titulaires sont listés dans l'ordre de la formation (gardien, puis chaque ligne de droite à gauche) : `_placer_formation`. Les matchs corrects portent `postes_v: 2`. `reparer_postes_donnees` (début de `enrichir_donnees`, sans réseau, idempotent ; seul : `python enrichir_matchs.py --donnees DIR --reparer-postes`) répare les anciens : gardien seulement si PROUVÉ (premier d'un onze complet, arrêts, effectif du club), notes du jour et `stats.json` recalculés. Mesuré : poste identique à celui de l'effectif dans 91 % des cas, contre 10 % avant ; le reste = joueurs utilisés à un autre poste.
  **Ligue 3** (`fl3`, 15/12/2026, décision du propriétaire ; ex-National, 18 clubs, 34 journées) : ESPN n'a pas ce championnat. Base = FotMob 8970 (`fotmob_ligues`, comme `cyp` : calendrier, journées = `round`, classement OFFICIEL avec zones,
  14-18 événements + listes de joueurs ; le CDN gsm répond HTTP 403 : aucune action détaillée) en `flux: "reduit"` (ni momentum, ni mi-temps, ni notes : 3 stats par joueur chez la LFP ne suffisent pas à `ratings.py`), famille `secondaires`
  (collectée et affichée, jamais notifiée ni alertée), `ligues.LIGUES["fl3"]["lfp"] = 11`. **Complément LFP** (`lfp_matchs.py`, appelé par `fotmob_ligues.completer_match`, jamais bloquant ; API `ma-api.ligue1.fr`, accord écrit du propriétaire,
  `championshipId` 11, `enrichir_matchs._lfp_fixtures` / `_lfp_get`) : rapprochement STRICT (même jour ±1, les deux clubs reconnus par leurs NOMS, jamais le pays, score identique, UN seul candidat, score du détail = score du match) puis stade,
  arbitre (`referee`), 19 stats d'équipe (`stats_source: "LFP (Opta)"`, mi-temps vides), compositions avec formation et poste Opta (`compos_note` : profondeur exacte, ordre gauche / droite indicatif car non publié), buts / passes /
  cartons / remplacements SEULEMENT si les types sont connus et le score final retrouvé (sinon ceux de FotMob restent) ; joueurs reliés aux ids `fm-` par numéro + nom, sinon `lfp-<shortOptaId>`. JAMAIS : `expectedGoals` (vaut 0 =
  valeur non fournie, pas un xG), `rating`, points `fl1`. Affluence : non publiée pour la Ligue 3 (reste vide). Pourquoi pas la LFP en base : FotMob donne le classement avec zones, les journées, les ids stables `fm-` et les effectifs que le
  reste du code (fiches, recherche, photos) lit déjà ; le mécanisme LFP existant d'`enrichir_matchs` (`"lfp": 4`) n'est qu'un repli de stats de joueurs. Classement recalculé : points seuls. Historique (`historique_classements.py`) :
  pages FR « Championnat de France de football de troisième division AAAA-AAAA » depuis 1993-94 (règle des points : 2 avant 1995, 3 ensuite) ; seules les saisons dont le tableau passe le parseur sont publiées (les autres restent « à
  reprendre », jamais devinées). Photos : la source `lfp` ne s'applique pas à la Ligue 3 (fiches LFP = image par défaut) ; `fl3` est dans `photos_joueurs.LIGUES_ORDRE`. Logo fourni par le propriétaire (`img/logos/fl3.png`, `LOGO_NAT.fl3`). **Logos des clubs** (15/12/2026) : les fichiers publiés portent des logos FotMob (`https://images.fotmob.com/image_resources/logo/teamlogo/<id>_small.png`) mais `logoEspn` ne reconnaissait que `a.espncdn.com` : la page retombait sur le drapeau (`flag()`, `natSansDrapeau` le vide pour les coupes nationales). `logoEspn` accepte maintenant `LOGO_FOTMOB` (motif strict `teamlogo/<id>[_small|_xsmall].png`), donc fl3, cyp, cze, pol, sui, egy… et la Coupe de France (6e tour) affichent le logo du club ; aucun fichier de données à régénérer.
  Tests : `python lfp_matchs.py` (fixtures réelles `tools/fixtures/lfp_l3/`).
  Interface : accueil « Championnats majeurs » (`LIGUE_MAJEURS`) puis « Autres championnats » (`LIGUE_AUTRES`,
  espace `autres`, 7 onglets `n7`) ; les « Derniers résultats » de l'accueil ne montrent que coupes + majeurs.
