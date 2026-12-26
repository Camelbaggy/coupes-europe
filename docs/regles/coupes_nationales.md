# Coupe de France et Trophée des champions

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

## Coupes nationales : Coupe de France et Trophée des champions (`coupes_nationales.py`, 11/12/2026)

Étude et mesures ESPN : `docs/etude_coupes_nationales.md`. Décisions du propriétaire du 11/12/2026 : Coupe de France (`cdf`, ESPN `fra.coupe_de_france`) à partir du 7e tour
(rien avant chez ESPN ; la FFF répond HTTP 403 à nos requêtes) + Trophée des champions (`tdc`, `fra.super_cup`) ; **flux réduit**
(`flux: "reduit"`, `source: "ESPN"` : ni momentum, ni stats par mi-temps, ni notes, ni xG). Données dans donnees-football (jamais dans ce dépôt).
- **Mesuré** : 7e / 8e tours 2026-27 = score, statut, tirs au but, stade, heure SEULEMENT (136 matchs sur 137 sans événement, compo ni stat : `buts_incomplets` quand les buts
  reconstitués ne retrouvent pas le score, jamais de valeur inventée) ; dès les 32es : buts, cartons, remplacements (`plays` clés), compos, stats d'équipe sur ~10 % des matchs.
  Les 32es de finale (64 équipes) sont `round-of-64` chez ESPN, les 16es `round-of-32`, les 8es `round-of-16`.
- **Collecte** : `coupes_nationales.collecter(cle, jour, donnees)` ; `cdf` / `tdc` sont enregistrés DANS `ligues.LIGUES` À LA DEMANDE (`enregistrer`, ce processus seulement, comme
  `int-<comp>`) : `ligues.completer_match` est réutilisé tel quel (404 des stats / plays vides tolérés) sans que `run_ligues`, `fiches_ligues` ou `classement_ligue` (qui itèrent
  `ligues.LIGUES`) voient ces coupes. Jour = heure de Paris (scoreboard de la veille et du jour) ; match fini depuis < 2 h après le coup d'envoi = `en_attente` ; match complet
  jamais recollecté (sauf `buts_incomplets` d'un tour détaillé, 48 h). Tour = `season.slug` traduit (`TOURS` : 7e tour, 8e tour, 32es / 16es / 8es de finale, quarts, demi-finales,
  finale ; Trophée = « Finale ») ; slug inconnu = tour vide, jamais deviné ; `stage: "knockout"`, `phase: "finale"`, `tab: [h, a]` + `penalties` (`shootoutScore`, `STATUS_FINAL_PEN`).
  `niveau: "L1"` / `"L2"` posé sur une équipe dont l'id ESPN figure dans les classements `fra.1` / `fra.2` de la saison (`coupes/clubs_pro.json`, relus une fois par jour ; jamais par nom ;
  absent = club hors L1 / L2 OU liste inconnue).
- **Disposition** : `coupes/<cle>/<édition>/<AAAA-MM-JJ>.json` (une compétition `cle`, `standings_source: "absent"`), `index.json` (`date, matchs, termines, par_tour, tours` (slugs),
  `pro`), `programme.json` (matchs à venir connus d'ESPN : un scoreboard par jour sur 21 jours, une fois par jour ; tour d'après le slug, vide si inconnu ; programme périmé vidé ;
  une lecture en erreur ne remplace rien), `coupes/index.json` `{cle: {nom, editions, defaut}}`. **Édition = libellé de la SOURCE** (`season.year` ESPN) : Coupe de France
  « 2026-27 » ; Trophée « 2025 » pour le match du 8 janvier 2026 (PSG - Marseille 2-2, 4-1 aux t.a.b.), « 2026 » pour celui du 16 août 2026 (Lens 1-0 PSG).
- **État** `etat_coupes_nationales.json` (racine de donnees-football, 60 jours) : `{J: {statut, coupes: {cle: {edition, statut, matchs, termines, tours, pro}}, maj}}` ; seules les
  coupes qui ont des matchs y figurent ; un jour sans match est écrit `aucun_match`. **Veille** (`veille_ligues.py`, 4e famille, `WF_COUPES` = `collecte_coupes_nationales.yml`,
  `passage_famille(..., cle="coupes")`) : premier relevé du jour >= 9 h UTC MÊME SANS MATCH (il rafraîchit le programme : un tirage est ainsi visible le lendemain), puis prêts > termines,
  15 min d'écart, aucun passage en cours ; pas d'alerte d'échec. **Reconstitution** (`--reconstituer`, `reconstitution_coupes_nationales.yml`, auto-relance, même groupe que la collecte) : jours
  terminés sans fichier, Coupe de France depuis le 1er août de la saison, Trophée depuis le 1er août 2025 ; `reconstituee: true`, jamais d'état.
- **Notification commune** (`notification_jour.comps_coupes_nationales`) : Trophée toujours nommé ; Coupe de France nommée si un tour est au-delà du 8e (32es et suivants) ou si un club
  de L1 / L2 joue (`pro` vrai ou INCONNU) aux tours 1 à 8 ; sinon ignorée (ne bloque ni ne déclenche). Vérification de publication : `coupes/<cle>/<édition>/index.json`. Libellés
  « Coupe de France », « Trophée des champions », placés après les championnats.
- **Alertes en direct** (`direct_clubs.py`, `matchs_cn_jour`, `cn_vers_uefa`) : `tdc` toujours, `cdf` à partir des quarts de finale (`coupes_nationales.TOURS_DIRECT`, `season.slug`) ; tous les clubs
  sont français (`countryCode` FRA fixe, pas de liste FIFA) ; buts lus dans le `summary` ESPN (`buts_depuis_resume`) ; lien `?c=cdf` / `?c=tdc`. Comportement ESPN EN DIRECT non mesuré (aucun match avant le 18/12/2026).
- **Interface (11/12/2026, `index.html`)** : `cdf` / `tdc` (`NAT_KEYS`, `estNat`) sont traités comme des championnats pour les DONNÉES (`estLigue` vrai : pas de focus ni de surlignage français, logo ESPN seulement,
  `loadLigueIndex` / `loadJourLigue` / `programmeLigue`, accueil, « Prochains matchs », direct) mais SANS journées ni classement. `ligueBase(k)` = `<DONNEES>coupes/<cle>/<édition>/` ; `coupes/index.json` lu une fois
  (`chargerCoupesNat`, `editionsNat`) ; l'édition courante (`saisonDe[k]`) = `defaut`, jamais une chaîne qui ne ressemble pas à une édition (`EDITION_OK`). **Tours** (`toursNatDe` / `buildToursNat`) = `par_tour` de
  l'index (id = slug du libellé : `7e-tour`, `32es-de-finale`), groupe « Tours », du plus récent au plus ancien (`TOURS_NAT` = miroir de `coupes_nationales.TOURS` en cas d'égalité de date) ; matchs d'un jour
  sans tour connu (`matchs` > somme de `par_tour`) = « Autres matchs » ; `loadTour` garde les matchs dont `tour_court || tour_slug` = le tour ; tours à venir = `programme.json` (même `ajouterAvenir` que les coupes
  d'Europe : tour + stade, `stage: "knockout"`). `natSansDrapeau` : un club sans logo ESPN n'a aucune image (le drapeau « fr » des fichiers n'est pas un repli). **Onglets** : supprimés le 11/12/2026 (page Compétitions + feuille, § Navigation) ; la Coupe de France et le Trophée sont en bas de la section Championnats. **Éditions** : barre `#intl-nav` « Cette édition | Éditions passées » SEULEMENT s'il y a plusieurs éditions
  (Trophée : 2026 et 2025) ; « Éditions passées » = `renderHistNat` (liste déroulante des éditions passées, un `<details>` par tour, matchs chargés à l'ouverture par `jourNatEd`, fiche via `ouvrirMatchNat`) ;
  URL `?c=tdc&vue=histo&edition=2025` (`histNatChoix`), ignorée pour une coupe à une seule édition. **Fiche de match en flux réduit** : tour + tirs au but sous le score (`#modal-round`), stade / tirs au but / spectateurs
  toujours affichés ; sans déroulé : « ESPN ne publie pas le déroulé de ce match » ; `buts_incomplets` avec un déroulé partiel : note « liste incomplète » ; Compos « indisponibles », Stats : message de flux réduit.
  **Direct** : `SLUG_ESPN.cdf = 'fra.coupe_de_france'`, `.tdc = 'fra.super_cup'`, les deux dans `FLUX_REDUIT_CLES` (pas d'appel à l'API core ; la parité Python / JS de `tools/test_momentum_parite.py` enregistre
  `cdf` / `tdc` via `coupes_nationales.enregistrer()` avant de comparer). Essai : `node tools/test_coupes_nationales_ui.js <url> <dossier> [donnees/]` (serveur : `python tools/serveur_essai.py 8801`).
- **Niveau des équipes** (`niveaux_coupes.py`, demande du propriétaire du 11/12/2026 : « N2 » / « R3 », sans la région) : `niveau` + `niveau_source` (`"Wikipédia"` ou `"ESPN"`) sur `home_team` / `away_team` des fichiers de jour
  ET du `programme.json`. ESPN ne donne pas le niveau : source = wikitexte brut de la page FR de l'édition (`PAGES_NIVEAUX["cdf"]` = « Coupe de France de football 2026-2027 », `fr.wikipedia.org/wiki/<titre>?action=raw` ;
  l'API `w/api.php` répond souvent HTTP 429), User-Agent du projet, pause 2 s, une lecture par jour et par édition (marqueur `coupes/niveaux_lu.json`, édition la plus récente seulement), rencontres analysées gardées dans
  `coupes/<cle>/<édition>/niveaux.json` (copie de repli si Wikipédia est en panne). Modèles `{{Feuille de match}}` : date `{{Date|j|m|a}}`, `équipe 1/2` = `[[Article|Libellé]] <small>(N2)</small>`, `score` ; code gardé par le motif strict
  `^(L[1-3]|N[1-3]|R[1-9]|D[1-9])\b` (« R1 La Réunion » -> R1 ; Tahiti, Super Ligue, Mayotte, un nombre : aucun niveau). Rapprochement avec un match ESPN : même jour (heure de Paris, ±1 jour : matchs ultramarins) ET (les deux noms
  concordent OU un nom concorde + score identique), UN SEUL candidat (plusieurs = rien) ; concordance = `espn._words` / `_norm` moins `GENERIQUES` (football, association, saint…), nom ESPN comparé au libellé ET au titre d'article.
  **Concordance par RACINE** (`mots_racine`, décision du 11/12/2026 « effectue les rapprochements quand ils sont logiques ») : deux mots distinctifs normalisés concordent si l'un est préfixe de l'autre avec >= 4 lettres (brest / brestois,
  lyon / lyonnais, pontivy / pontivyen, plabennec / plabennecois, chateaubrian / chateaubriant, nom tronqué par ESPN) ou s'ils partagent un préfixe >= 6 lettres couvrant >= 80 % du plus court (bayonne / bayonnais) ; les autres garde-fous restent
  (jour ±1, deux noms ou un nom + score, UN SEUL candidat). Mesuré sur les fichiers publiés : la règle ajoute exactement 4 rapprochements (Pontivy - Plabennec, Bayonne - Angers, Châteaubriant - Brest, Lyon - Nancy), tous contrôlés justes, aucun changé.
  **Score corrigé d'après Wikipédia** (`corriger_score`, décision du 11/12/2026 : « on ne peut pas avoir de pur 0-0 en CdF ») : pour un match TERMINÉ (`finished`) d'une coupe à élimination directe (`ELIMINATION` = cdf ; jamais le programme) dont le score ESPN est un nul
  SANS tirs au but (`tab` / `penalties` absents), si la rencontre Wikipédia rapprochée par LES DEUX NOMS (domicile / extérieur alignés par les noms, `inv`) donne un score non nul, ou un nul avec `score tab` lisible et inégal, `home_team.score` / `away_team.score`
  (+ `tab` / `penalties`) sont remplacés et le match porte `score_source: "Wikipédia"` + `score_espn: "0-0"` ; déroulé ESPN intact ; `buts_incomplets` recalculé (vrai si les buts publiés ne retrouvent pas le nouveau score, retiré sinon). Rien si un seul nom concorde,
  si Wikipédia donne aussi un nul sans tirs au but ou un score illisible. Idempotent (le score n'est plus un nul) ; réappliqué après une recollecte (`completer_niveaux` suit toujours la collecte). Cas réel : Tefana - Thionville (7e tour, 14/11/2026) ESPN 0-0 -> 0-4.
  Le journal écrit `[NIVEAUX]   score corrigé : …`. L1 / L2 : identifiant ESPN de `coupes/clubs_pro.json` (prioritaire, `niveau_source: "ESPN"` ; désaccord = `[WARN]`).
  Un niveau déjà écrit n'est jamais effacé (`coupes_nationales.reporter_niveaux` quand une collecte refait un match ou réécrit le programme ; page illisible = rien ne change). Appel : fin de `traiter_jour` (donc `--etat`) et de `reconstituer` (`completer_niveaux`,
  jamais bloquant) + `python coupes_nationales.py --niveaux --donnees DIR` ; aucun workflow à changer dans donnees-football (`publier.sh` doit seulement ajouter `coupes/`, déjà le cas pour les fichiers de jour). Journal
  `[NIVEAUX] cdf 2026-27 : x/y équipes renseignées, z matchs non rapprochés` + liste. Mesuré le 11/12/2026 sur les fichiers publiés : avant les racines 196/200 équipes et 4 matchs non rapprochés (gentilés) ; avec les racines
  197/200 (les 3 autres : Tahiti, Nouvelle-Calédonie, Mayotte = pas de niveau), 0 match non rapproché, 1 score corrigé (Tefana - Thionville). Interface : `niv(t)` = badge atténué `.niv` après le nom (tuiles de résultats, programme, prochains matchs, accueil, bloc direct via `NIV_EQ`
  [id ESPN -> niveau des équipes déjà chargées], en-tête de la fiche de match, éditions passées) ; info-bulle de la section Résultats (`NIVEAU_INFO`, crédit CC BY-SA). Tests : `python niveaux_coupes.py --test` (fixtures réelles allégées `niveaux_wiki.wiki` / `niveaux_espn.json`).
- **6e tour de la Coupe de France (FotMob, 15/12/2026)** : le 6e tour (24-25/10/2026, plus quelques matchs d'outre-mer) n'existe pas chez ESPN ; FotMob (id 134, page SSR `fixtures.allMatches`, `round` « 6 », `FOTMOB_COUPES`) le publie en RÉSULTAT SEUL :
  `match_fotmob` -> match du schéma des coupes, id `fm-<id>`, `source: "FotMob"`, `flux: "reduit"`, `detail: "resultat"`, tour « 6e tour » (slug `sixth-round`), `stage: "knockout"`, aucun événement / compo / stat. Jour = heure de Paris, matchs
  Terminé / Annulé seulement (reporté, score illisible, équipe ou date illisible = rien d'écrit) ; l'annulé garde son statut, SANS score, et n'est pas compté. Tirs au but : FotMob ne donne PAS leur score, seulement `eliminatedTeamId` ->
  `tab_vainqueur` (`home` / `away`) + `aux_tirs_au_but`, jamais de `tab` inventé (la page affiche « (t.a.b.) » sous le vainqueur ; fiche de club : V / D). Jamais de doublon : si ESPN publie un match du même tour (slug) un jour donné, rien n'est
  repris de FotMob ce jour-là (`fotmob_du_jour`). Niveau : `niveaux_fotmob` = L1 (FotMob 53) / L2 (110) / L3 (8970) PAR IDENTIFIANT FotMob (classements relus une fois par jour, cache `coupes/clubs_pro.json` clés `fm_L1`…) ; Wikipédia ne liste pas
  le 6e tour ; `pro` = L1 / L2 seulement (un club de L3 ne compte pas), donc le 6e tour (tour régional) n'est jamais nommé dans la notification. Reconstitution : `a_reconstituer` ajoute les jours FotMob sans fichier OU dont le fichier ne porte pas
  encore leurs matchs FotMob (jours d'outre-mer qui ont aussi des matchs ESPN). Veille : `veille_ligues.matchs_espn` compte aussi ces matchs (lecture FotMob en erreur = rien d'ajouté). `niveaux_coupes.corriger_score` ne touche jamais un match
  `tab_vainqueur`. Tests : `python coupes_nationales.py --test` (fixture réelle `tools/fixtures/coupes_nationales/fotmob_cdf_6e_tour.json`). Mesuré le 15/12/2026 : 164 matchs listés = 162 terminés (127 au temps réglementaire, 35 aux t.a.b.) + 2 non
  joués (Sporting BM : même affiche listée deux fois, annulée contre Arsenal puis reprogrammée contre L'Eclair) ; 156 sur 24-25/10, 6 terminés ailleurs (23/10, 28/10, 31/10 x3, 1/11) ; aucun doublon d'identifiant ni de paire ; 160 des 162 vainqueurs
  retrouvés au 7e tour. Les 155 matchs annoncés par Wikipédia ne sont pas retrouvés (écart de 7 sur les matchs joués : non expliqué, la page n'a pas de section « 6e tour »).
- **À faire** : fiches minimales des clubs amateurs (nom, ville, niveau, parcours : aucune fiche pour l'instant, les noms ne sont pas des liens), blocs « Derniers résultats » très longs les jours de gros tour (32 matchs, non plafonnés).
