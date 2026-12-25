# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Projet

Dashboard mobile des soirées de Coupes d'Europe (LDC, Ligue Europa, Ligue Conférence) centré sur les clubs
français : collecte de données → résumés IA → `data.json` → page statique GitHub Pages → push ntfy.
Spécification fonctionnelle : `Projet_foot.md`. Point de reprise (état, décisions, à vérifier) : `docs/AVANCEMENT.md`, à mettre à jour en fin de session. Tout est en français : interface, logs, messages de commit,
commentaires.

**Règle cardinale : zéro hallucination sur les chiffres.** Scores, buteurs, minutes, statistiques et classements
viennent uniquement des API. Les seules valeurs dérivées (momentum, stats par mi-temps, notes des joueurs) sont
calculées de façon déterministe et documentées. Un champ absent reste vide : on n'invente jamais de valeur de
substitution (une ancienne version simulait un momentum, c'est précisément ce qui est proscrit).

## Commandes

Python 3 bibliothèque standard uniquement (aucune dépendance) ; la CI tourne en **Python 3.11**, donc pas de
syntaxe 3.12+ (ex. guillemets identiques imbriqués dans une f-string).

```bash
python run_pipeline.py --date 2026-11-05 --no-notify   # une soirée, sans push ntfy
python run_pipeline.py --week --save-raw raw            # mardi→jeudi de la semaine courante, JSON bruts sauvegardés
python collector.py --date 2026-11-05                   # collecte seule -> data_raw.json
python agents_flash.py                                  # résumés seuls : data_raw.json -> data.json
python tools/inspect_data.py data.json                  # résumé lisible (notes, momentum, drapeaux manquants…)
python run_pipeline.py --reconstituer --dossier-soirees /tmp/soirees --du 2026-11-04 --au 2026-11-04   # reconstitution locale d'une soirée passée (sans Gemini)
python run_pipeline.py --rattraper-ia --max-cartes 10   # remplace par Gemini des résumés déterministes de la phase de ligue (clé requise)
python run_pipeline.py --completer-xg [--du … --au …] --dossier-soirees DIR   # ajoute les xG (ESPN / Opta) aux soirées existantes (reprenable ; tester sur une COPIE de soirees/ ET lancer depuis le dossier de cette copie : le data.json du dossier COURANT est suivi)
python tools/test_momentum_parite.py                    # momentum EN DIRECT : parité Python / JS (bloc MOMENTUM d'index.html exécuté avec Node, actions ESPN réelles de tools/fixtures/momentum/, écart <= 1e-6)
node tools/test_momentum_ui.js http://localhost:8771 /tmp/caps_momentum   # Playwright 390 x 844 : fiche en direct simulée (ESPN intercepté), graphique, actualisation, flux réduit (servir la racine du dépôt)
python espn.py --test                                   # xG : rapprochement strict, valeurs, panne, incohérence (réponses ESPN réelles allégées : tools/fixtures/espn/)
node tools/test_accueil_ui.js http://localhost:8767 /tmp/caps donnees/   # Playwright 390 x 844 : accueil, championnats, anciens liens des coupes (servir index.html + soirees/ + clubs/ + data.json + donnees/championnats/)
node tools/test_xg_ui.js http://localhost:8766 /tmp/xg  # Playwright 390 x 844 de l'onglet Stats avec / sans xG (servir un dossier index.html + data.json avec xG)
python -m http.server 8000                              # voir index.html (il lit data.json et soirees/ via fetch)
python -m py_compile *.py tools/*.py                    # contrôle statique
python soirees.py --test && python publication.py --test && bash tools/test_veille.sh && python tools/verifier_workflows.py   # tests locaux : état / notification unique, veille.sh (faux gh), `bash -n` de chaque bloc `run:` des workflows
python clubs.py --test                                  # fiches de club : extraction, agrégats, alias, valeur absente = absente (sans réseau)
python clubs.py --tous                                  # mise à jour complète de clubs/ (UEFA + Wikidata + Wikipédia, ~10 min)
python clubs.py --clubs 52747,52277                     # certains clubs seulement (identifiants UEFA)
python histoire.py --test                               # historique européen : saison depuis la date, finales / titres (cumul, tirs au but, match rejoué), 7 fixtures réelles, fusion de la saison courante
python clubs.py --historique [--clubs id,…] [--cache DIR]   # historique européen complet (clubs/historique/<id>.json ; reprenable ; ~11 min, 818 Mo téléchargés une fois) ; --saison-courante = mise à jour hebdomadaire
python clubs.py --couleurs                              # couleurs des clubs seules (compositions UEFA -> clubs/couleurs.json + champ `couleurs` de clubs/index.json)
node tools/test_couleurs_ui.js http://localhost:8765 /tmp/caps   # Playwright 390 x 844 : 40 soirées (ΔE, contrastes), rendu compos / stats / momentum / fiche de club, captures (serveur : python -m http.server 8765)
python couleurs.py --test                               # règle des couleurs : ΔE76, contraste, choix, agrégation + parité Python / JS (Node) du bloc COULEURS d'index.html
python classement.py --test && python historique.py --test && python reconstitution.py --test   # classement recalculé (cas réel LDC), soirees/ + index + data.json, reconstitution et rattrapage IA (doublures, sans réseau)
python run_ligues.py --date 2026-11-22 --donnees /tmp/donnees [--ligues fl1,pl] [--sans-journees]   # championnats : un jour -> dossier de données (ESPN + Wikipédia)
python ligues.py --date 2026-11-22 --ligues fl1 --max-matchs 1 --sortie /tmp/l1.json   # collecteur ESPN seul (sans écriture dans le dépôt de données)
python journees_ordre.py && python journees_wiki.py --test && python tools/inspect_ligues.py /tmp/donnees    # journées Wikipédia (sans réseau) ; résumé des données de championnats
python notification_jour.py --test && python veille_ligues.py --test && python classement_ligue.py --test && python fiches_ligues.py --test && python encyclo_ligues.py --test && python encyclo_joueurs.py --test && python historique_classements.py --test && python champions_wiki.py --test   # notification commune du jour ; veille de la collecte quotidienne des championnats
python alertes_transferts.py --test                     # transferts récents pour les alertes de l'appli (sans réseau) ; réel (~2 min) : --donnees DIR [--ligues fl1,pl]
python agenda_widgets.py --test                         # agenda des widgets Android (sans réseau ; fixtures tools/fixtures/agenda/) ; réel : --donnees DIR --sortie F
python direct_clubs.py --test                           # alertes en direct des clubs français (sans réseau) ; --veille : code 0 si un suivi doit tourner
python notification_jour.py --veille                    # jours prêts à notifier d'après les fichiers PUBLIÉS (lecture seule)
python run_ligues.py --date J --donnees DIR --etat      # + etat_championnats.json (collecte quotidienne) ; --alerte J --cause X : alerte d'échec
python coupes_nationales.py --date 2026-11-15 --donnees /tmp/donnees [--coupes cdf,tdc] [--etat]   # Coupe de France / Trophée des champions : UN jour -> coupes/ (+ programme, + etat_coupes_nationales.json avec --etat)
python coupes_nationales.py --reconstituer --donnees DIR [--budget-min 40] [--du AAAA-MM-JJ]   # jours passés sans fichier (jamais d'état ni de notification)
python coupes_nationales.py --niveaux --donnees DIR [--coupes cdf]   # niveau (N2, R3…) des équipes d'après Wikipédia, ajouté aux fichiers DÉJÀ publiés (sans ESPN ; idempotent)
python coupes_nationales.py --test                       # coupes nationales (+ niveaux_coupes.py --test) (sans réseau ; fixtures réelles allégées : tools/fixtures/coupes_nationales/, tools/fixtures/espn_direct/summary_cdf_*, summary_tdc_*, 6e tour FotMob : fotmob_cdf_6e_tour.json)
python fotmob_effectifs.py --test                       # effectifs FotMob des championnats ESPN : rapprochement club / joueur strict (sans réseau ; fixtures tools/fixtures/fotmob_effectifs/)
python transferts_fotmob.py --test                      # transferts FotMob (sans réseau ; fixtures réelles allégées tools/fixtures/transferts_fotmob/) ; passage réel : --donnees DIR --budget-min 40 (puis valeurs du modèle et page Transferts)
python valeur_joueurs.py --test                         # valeurs des joueurs, NOTRE modèle (sans réseau) ; réel (~55 s) : --donnees DIR [--cache DIR] [--forcer] [--sortie DIR]
python tools/entrainer_valeurs.py --donnees DIR --cache DIR   # réapprentissage de valeur_modele.json (scikit-learn ; fait seul après chaque mercato par `entrainer_valeurs.yml`)
python tools/controler_modele.py --test                 # contrôles avant de remplacer le modèle ; réel : --ancien F --nouveau F --donnees DIR --cache DIR
node tools/test_valeurs_ui.js http://localhost:8821 /tmp/caps_val donnees/   # Playwright 390 x 844 : valeurs dans les fiches joueur / club, top, transferts, anciens fichiers ignorés
python transferts_flux.py --test                           # fichiers de la page Transferts (sans réseau) ; réel : --donnees DIR [--sortie DIR] (lit les fichiers publiés de championnats/transferts/ et transfermarkt/)
node tools/test_transferts_ui.js http://localhost:8811 /tmp/caps_tr donnees/   # Playwright 390 x 844 : page Transferts (serveur : python tools/serveur_essai.py 8811 <cache avec championnats/transferts/flux/>)
python fotmob_effectifs.py --test                       # effectifs FotMob des championnats ESPN : rapprochement club / joueur strict (sans réseau ; fixtures tools/fixtures/fotmob_effectifs/)
python logos_sombres.py --test                          # logos peu visibles sur fond sombre (décodeur PNG stdlib, sans réseau) ; passage réel : --donnees DIR [--coupes .] [--budget-min 5]
python lfp_matchs.py                                     # Ligue 3 : rapprochement strict FotMob <-> LFP, stats sans xG ni note, compos (sans réseau ; fixtures réelles : tools/fixtures/lfp_l3/)
node tools/test_matchs_ui.js http://localhost:8803 /tmp/caps_matchs donnees/   # Playwright 390 x 844 : onglet Matchs par jour (horloge fixée, ESPN simulé ; serveur : python tools/serveur_essai.py 8803 [cache])
node tools/test_coupes_nationales_ui.js http://localhost:8801 /tmp/caps_cdf donnees/   # Playwright 390 x 844 : coupes nationales sur la page Compétitions, feuilles cdf / tdc, éditions passées, direct simulé (serveur : python tools/serveur_essai.py 8801)
python internationales.py --test && python run_internationales.py --test && python resumes_intl.py --test && python concacaf.py --test && python afc.py   # compétitions internationales ; résumés des clubs français / de la France (sans réseau, Gemini simulé)
python run_internationales.py --rattraper-ia --donnees DIR [--comp ci --edition 2026] [--max-cartes 10] [--depuis 2025-06-01]   # résumés (Gemini, sinon déterministes) des fichiers internationaux déjà publiés ; AI_BUDGET_SECONDS=0 = déterministes seuls
python internationales.py --comp cdm --edition 2026 --liste             # liste d'une édition (UEFA / FIFA), sans écriture
python run_internationales.py --comp euro --edition 2024 --date 2024-06-17 --donnees /tmp/donnees   # un jour -> internationales/
python run_internationales.py --liste --donnees DIR      # jours restant à reconstituer par édition (EDITIONS)
python run_internationales.py --date 2026-11-15 --donnees /tmp/donnees --etat   # UN jour, TOUTES les compétitions qui jouent ce jour-là (+ etat_internationales.json)
python veille_ligues.py --test                           # veille des championnats ET des compétitions internationales (sans réseau)
python recherche_joueurs.py --test                    # index de recherche de l'onglet Joueurs (fusions prouvées, sans réseau)
python fil_joueurs.py --test && python fil_joueurs.py --donnees DIR --coupes . [--date AAAA-MM-JJ]   # fil de l'onglet Joueurs (sans réseau)
python distinctions.py --test && python distinctions.py --donnees DIR --coupes . [--forcer]   # distinctions individuelles (Wikipédia, cache 7 jours) + Soulier d'or calculé
python classements_distinctions.py --test              # classements complets des distinctions (toutes langues, contrôle par le palmarès ; sans réseau)
python fiches_internationales.py --test                 # fiches de nations / clubs du monde / joueurs internationaux (sans réseau ; fixtures réelles : tools/fixtures/fiches_internationales/)
python fiches_internationales.py --donnees DIR [--coupes DIR] [--budget-joueurs 6] [--sans-wiki]   # internationales/fiches/ d'après les fichiers de jour de DIR (reprenable)
node tools/test_histoire_internationale_ui.js http://127.0.0.1:8795 /tmp/caps_histo   # Playwright 390 x 844 : onglet Historique (cdm 1998 / 1950 / 2022, euro 1968, ci, cdmc), fiche de nation (5 onglets), joueur international, PSG -> fiche fusionnée
node tools/test_menu_ui.js http://localhost:8871 /tmp/caps_menu donnees/   # Playwright 390 x 844 : menu latéral ☰ (socle commun/v1), appli simulée, socle en 404
node tools/test_android_pont.js http://localhost:8812   # Playwright : pont de l'appli Android (faux window.Capacitor : un favori posé appelle `enregistrer` ; sans Capacitor, aucun appel ; serveur : python tools/serveur_essai.py 8812)
python tools/lancer_tests.py [--seulement MOT] [--jobs 4]  # TOUS les essais sans réseau en parallèle (découverte des modules à `--test`, compile, verifier_workflows, parité momentum, veille.sh ; Node absent = parité sautée) ; lancé par `.github/workflows/tests.yml` (push `ccr-*`, PR vers main)
bash tools/tests_ui.sh [-t S] [-p PORT] [-o DOSSIER] [filtre …]   # TOUS les essais Playwright (tools/test_*_ui.js, test_android_*.js), 2 à la fois, serveur lancé et arrêté par le script ; données : DONNEES_DIR ou ../donnees(-football) ; ~6 à 8 min
python tools/serveur_essai.py 8795 [cache]             # serveur d'essai : le dépôt + /donnees/ = Pages de donnees-football (cache disque) ; `?donnees=donnees/`
python histoire_internationale.py --test               # historique des compétitions internationales : finales / poule finale / hôte / bilans sur 19 fixtures réelles (sans réseau)
python histoire_internationale.py --donnees DIR [--comps cdm,euro,ldn,cdmc,ci] [--budget-min 45] [--cache DIR] [--relire]   # résultats de TOUTES les éditions -> DIR/internationales/historique/ (reprenable, ~77 requêtes, ~1 min) ; --derives : equipes/ + index.json seuls (sans réseau)
```

`AI_BUDGET_SECONDS=0` désactive tout appel Gemini (résumés de repli déterministes). Sans `GEMINI_API_KEY`, même
effet.

### Tester sur de vraies données

Les API (UEFA, ESPN, Gemini) sont joignables depuis GitHub Actions ; un environnement de développement peut ne pas
y avoir accès. Le workflow `test_pipeline.yml` rejoue tout le pipeline sur la semaine du 3 au 5 novembre 2026 (sans
push ntfy ni commit) quand un commit poussé sur une branche `ccr-*` contient `[test]` (avec Gemini) ou `[sans-ia]`
(sans Gemini, pour ne pas consommer le quota gratuit). Lire ensuite les logs du job : `tools/inspect_data.py` y
affiche les résultats. Pour découvrir la forme d'une réponse d'API inconnue, écrire une petite sonde dans `tools/` +
un workflow temporaire déclenché sur la branche, puis les supprimer.

## Architecture

```
run_pipeline.py ─┬─ collector.py ── uefa.py   (source principale, officielle)
                 │                ├ espn.py   (fil de commentaires texte pour l'IA ; xG de tous les matchs terminés)
                 │                ├ ratings.py (notes des joueurs, appelée après la collecte, par compétition)
                 │                └ netutil.py (fetch_json avec reprises, normalize, fr(), to_number, FLAG_CODES)
                 ├─ agents_flash.py (dossier factuel → Gemini rédacteur → Gemini contrôleur, repli déterministe)
                 ├─ historique.py (soirees/<date>.json + soirees/index.json ; data.json = soirée la plus récente)
                 ├─ classement.py (classement de phase de ligue RECALCULÉ depuis les scores, pour une soirée passée)
                 ├─ clubs.py (fiches de club clubs/<id UEFA>.json + clubs/index.json : UEFA, Wikidata, Wikipédia FR ; couleurs principales)
                 ├─ histoire.py (historique européen clubs/historique/<id UEFA>.json : tous les matchs UEFA du club, bilans, palmarès calculé ; `clubs.py --historique`)
                 ├─ couleurs.py (règle des couleurs d'équipe, fonctions pures ; jumeau du bloc COULEURS d'index.html)
                 ├─ reconstitution.py (--reconstituer : soirées passées ; --rattraper-ia : résumés Gemini par lots)
                 └─ notify.py (publication JSON ntfy)
index.html  : page unique (CSS + JS inline), lit soirees/index.json + soirees/<date>.json (repli : data.json) + clubs/ ; aucune étape de build
```

- `update_dashboard.yml` tourne mardi/mercredi/jeudi à 22h30 UTC (et le samedi en mai-juin pour la finale de LDC) et **commit `data.json` directement sur `main`** (GitHub retarde ce cron de plusieurs heures, passages réels vers 2 h-4 h UTC : sans `--date`, `run_pipeline.date_soiree_par_defaut` vise la soirée de la VEILLE avant 12 h UTC)
  (commits « chore: mise à jour automatique… »). Une branche de travail se retrouve donc vite derrière `main` ;
  ne pas committer `data.json`, `soirees/` ni `clubs/` à la main.
- `data_raw.json` (sortie collecteur, avec `raw_comments_for_llm` et `matches[].actions`) n'est pas versionné ;
  `agents_flash` retire ces champs avant d'écrire `data.json`.

### Vue d'ensemble : sources, workflows, secrets

| Donnée | Source | Module |
|---|---|---|
| Matchs, scores, actions, compositions, stats d'équipe et de joueur, classements | UEFA (API publique d'uefa.com, sans clé) | `uefa.py`, `collector.py` |
| xG / xGOT / xA (tous les matchs terminés) | ESPN, modèle Opta | `espn.py` (§ Buts attendus) |
| Fil de commentaires (matchs de clubs français, matière de l'IA seulement) | ESPN | `espn.py` |
| Résumés des matchs des clubs français | Gemini (rédacteur + contrôleur), sinon repli déterministe | `agents_flash.py` |
| Fiches de club : stade, effectif, cumuls | UEFA | `clubs.py` |
| Fondation, ville, site, surnom ; extrait encyclopédique | Wikidata (P7361 ou alias manuel) ; Wikipédia FR (CC BY-SA) | `clubs.py` |
| Historique européen complet | UEFA (`matches?teamId=`) | `histoire.py` |
| Couleurs d'équipe | UEFA (maillot porté, compositions) | `couleurs.py`, `clubs.py` |
| Drapeaux | flagcdn.com (code pays UEFA) | `index.html` |

| Workflow | Déclencheur | Groupe | Écrit sur main |
|---|---|---|---|
| `update_dashboard.yml` | cron mar-mer-jeu 22 h 30 UTC (+ sam. mai-juin) et dispatch du battement | `update-dashboard` | data.json, soirees/, clubs/, etat_soirees.json ; ntfy |
| `battement.yml` | dispatch, se relance seul (~330 min) | `battement` | rien (relance update_dashboard) |
| `veille_secours.yml` | cron horaire :52 | `veille-secours` | rien (relance battement / update_dashboard) |
| `historique_soirees.yml` | dispatch, auto-relance | `historique-soirees` | soirees/, data.json (reconstitution) |
| `rattrapage_ia.yml` | cron 6 h 17 et 15 h 17 UTC + dispatch | `rattrapage-ia` | soirees/, data.json (résumés Gemini) |
| `completer_xg.yml` | dispatch, auto-relance | `completer-xg` | soirees/, data.json (xG) |
| `clubs.yml` | cron lundi 5 h 17 UTC + dispatch | `clubs` | clubs/ (fiches, couleurs, historique) |
| `classements.yml` | dispatch de la veille (toutes les heures, `veille_classements.sh`) + cron de secours 6 h | `classements` | clubs/classements/, clubs/coefficients_pays.json |
| `entrainer_valeurs.yml` | cron 12-14 février et septembre 13 h 37 UTC + dispatch (`publier`) | `entrainer-valeurs` | valeur_modele.json, seulement s'il passe `tools/controler_modele.py` (13 et 14 = secours) ; alerte ntfy si le 14 échoue |
| `test_pipeline.yml` | push sur `ccr-*` avec `[test]` / `[sans-ia]` | — | rien (pipeline de la semaine du 3 au 5/11/2026) |
| `notification_jour.yml` | dispatch (veille du battement / secours) | `notification-jour` | etat_notifications.json ; ntfy (notification commune du jour) |
| `direct_clubs.yml` | dispatch (veille du battement / secours, 20 min avant un match d'un club français) | `direct-clubs` | rien (ntfy : coup d'envoi, buts, fin) |
| (donnees-football) `rattrapage_ia_internationales.yml` | cron 6 h 41 et 15 h 41 UTC + dispatch, auto-relance | `internationales` | french_clubs_focus des fichiers internationales/ (dans donnees-football) ; secret GEMINI_API_KEY ; ni état ni ntfy |
| `test_ligues.yml` | push sur `ccr-*` avec `[test-ligues]` | — | rien (championnats d'un jour) |
| (donnees-football) `collecte_championnats.yml` / `battement.yml` / `veille_secours.yml` | dispatch de la veille des championnats / se relance / cron :37 | `championnats` / `battement` / `veille-secours` | championnats/, etat_championnats.json (dans donnees-football) ; alerte ntfy |
| (donnees-football) `collecte_internationales.yml` / `reconstitution_internationales.yml` | dispatch de la veille (`date` obligatoire) / dispatch + auto-relance | `internationales` (les deux) | internationales/ (+ internationales/fiches/), etat_internationales.json (dans donnees-football) ; pas d'alerte ntfy |
| (donnees-football) `collecte_coupes_nationales.yml` / `reconstitution_coupes_nationales.yml` | dispatch de la veille (`date` facultative) / dispatch + auto-relance | `coupes-nationales` (les deux) | coupes/, etat_coupes_nationales.json (dans donnees-football) ; pas d'alerte ntfy |
| (donnees-football) `historique_internationales.yml` | cron lundi 6 h 23 UTC + dispatch (`comps`, `relire`, `ref`), auto-relance | `internationales` | internationales/historique/ (dans donnees-football) ; ni état ni ntfy |

Secrets / variables : `GEMINI_API_KEY` (facultatif : sans clé, résumés déterministes), `NTFY_TOPIC` (topic ntfy ; absent = simulation),
`DASHBOARD_URL` (page publique, sert à vérifier la publication avant la notification), `AI_BUDGET_SECONDS` (budget Gemini, 900 s ; 0 = pas d'IA).

### Collecte d'une soirée, pas à pas (`collector.collect_dates_data`)

1. Pour chaque coupe (LDC 1, LE 14, LC 2019) : liste des matchs du jour (`uefa.fetch_matches`, une liste illisible = soirée `partiel`) ; classement
   choisi par `choisir_classement` (officiel le soir, recalculé ensuite, § Classement).
2. Pour chaque match commencé (`build_match`) : événements (`events?filter=ALL`, paginé par 500) -> déroulé affiché, buts reconstitués (score après
   chaque but, contrôlé contre le score officiel : écart = `[WARN]`), actions ; `player-statistics` (clés `PLAYER_STAT_KEYS` seulement) ; compositions
   (positions, maillot porté) ; `team-statistics` (23 clés `TEAM_STATS`, associées par `teamId`) ; momentum et stats par mi-temps calculés (ci-dessous).
3. Matchs de clubs français terminés : fil ESPN (si trouvé) et une carte `french_clubs_focus` par club français (rang et zone du classement).
4. Tous les matchs terminés : xG ESPN (`espn.ajouter_xg`, jamais bloquant).
5. Notes des joueurs par compétition (`ratings.rate_matches`), compteurs `matchs` / `termines` / `incomplet` pour l'état de soirée -> `data_raw.json`.
6. `agents_flash` : résumés -> `data.json` (sans `raw_comments_for_llm` ni `actions`) ; `historique.publier_soiree` -> `soirees/` ; `clubs.apres_soiree` ->
   fiches des clubs qui ont joué ; le workflow publie, vérifie la page, notifie (§ Fiabilité).

### Méthodes de calcul (valeurs dérivées, toutes déterministes)

- **Momentum** (`uefa.compute_momentum`) : chaque action officielle est créditée à l'équipe qui ATTAQUE avec un poids (`MOMENTUM_WEIGHTS`) : but 6,
  tir cadré 4, tir non cadré 3, tir contré 2,5, attaque dangereuse 2, corner 2, arrêt 1,5 (acteur = défenseur ou gardien : crédité à l'ADVERSAIRE),
  hors-jeu 1, coup franc obtenu 0,5. Différence domicile - extérieur par minute (temps additionnel inclus), lissage gaussien σ = 2 min (noyau ± 6 min)
  période par période (jamais à travers la mi-temps), normalisation par le maximum absolu du match -> `value` ∈ [-100, 100]. Les phases de domination
  du dossier IA en sont dérivées.
- **Stats par mi-temps** (`uefa.half_stats`) : l'UEFA ne donne que des cumuls du match ; on COMPTE les actions officielles de chaque période pour 4
  stats seulement : tirs (but, cadré, non cadré, contré), tirs cadrés (but + cadré), corners, cartons jaunes. Pas d'xG par mi-temps.
- **Notes des joueurs** (`ratings.py`, docstring et README) : >= 10 min jouées ; joueurs de champ = stats UEFA standardisées PAR COMPÉTITION (z bornés à
  ±3) pondérées par les coefficients de Ball, Huynh & Varley (2025) ; partie « statistiques » calibrée (moyenne 6,8, écart-type 0,55) ; puis ajouts
  bruts : buts, passes décisives, cartons ; résultat pendant le temps de jeu (Wolf et al. 2020) et clean sheet des défenseurs ; gardiens sur échelle
  fixe (arrêts, buts encaissés, clean sheet, jeu au pied) ; entrées tardives ramenées vers la moyenne ; compression au-delà de 9. Contrôle dans les
  logs `[NOTES]` (moyenne ~6,9, écart-type ~0,75, accord avec l'homme du match UEFA).
- **Classement recalculé** (`classement.py`), **palmarès européen** (`histoire.py`), **couleurs** (`couleurs.py`), **moyennes de compétition et stats
  par match des fiches club** (`clubs.py`), **xG** (lus, contrôlés xG / xGC) : voir leurs sections.

### Fiabilité des passages : état par soirée, notification unique, battement

**ntfy coupé pour les résultats du foot (demande du propriétaire, 25/12/2026)** : ni notification commune du jour, ni alertes en direct (`veille_direct.sh` ne lance plus `direct_clubs.yml` sans `DIRECT_NTFY=oui`) ; `NTFY_TOPIC` n'est plus passé
à ces étapes, les états (`notifie`, `etat_notifications.json`) sont tenus comme avant. Les alertes d'ÉCHEC de collecte sont elles aussi coupées sur ntfy depuis le 25/12/2026 : le serveur les annonce dans l'appli (`serveur-notifs/src/pannes.js`), le bilan quotidien est `bilan.yml` de courses-cyclistes. Cette règle prime sur les mentions de push ntfy ci-dessous.

GitHub retarde ou saute les crons ; plusieurs mécanismes garantissent une mise à jour sans intervention.
- **État par soirée** `etat_soirees.json` (racine, commité avec `data.json` par `update_dashboard.yml`, 60 jours gardés ; logique pure dans
  `soirees.py`) : `{"AAAA-MM-JJ": {statut, notifie, maj, matchs, termines}}`, `statut` = `complet` (≥ 1 match, tous terminés) / `partiel`
  (matchs non terminés ou liste UEFA illisible) / `aucun_match`. Écrit par `run_pipeline.py` à chaque passage, jamais avec `--week` ni
  `--no-notify`. Un état `complet` n'est écrit qu'après la réussite de `data.json`.
- **Notification après publication vérifiée** (`publication.py`, `python run_pipeline.py --notifier [SOIRÉE] [--renotifier]`) : `run_pipeline.py`
  ne notifie plus (hors `--week`) : il écrit `data.json` + `etat_soirees.json` (`notifie` inchangé, faux pour une nouvelle soirée). Le workflow
  enchaîne collecte -> `.github/scripts/publier.sh` (commit + push robuste, échec = job en échec, aucune notification) -> `--notifier`
  (`if: success()`) -> republication de `etat_soirees.json` (`publier.sh --etat-seul`). `--notifier` : (a) `origin/main:data.json` doit avoir un
  `last_updated` >= celui du local et la soirée dans `target_dates` ; (b) la page publique `<DASHBOARD_URL sans index.html>/data.json?t=…` est
  sondée toutes les 20 s pendant 10 min max jusqu'au même critère ; (c) seulement alors `soirees.doit_notifier` puis push ; (d) `notifie: true`.
  Page non à jour : pas de push, `notifie` reste faux, sortie en erreur (le battement relance). Sans `DASHBOARD_URL` : erreur si `NTFY_TOPIC`
  est défini, vérification ignorée en simulation. `--week` / `--no-notify` : ni état ni vérification. Les passages sur une soirée `complet` déjà
  dans `data.json` mais non notifiée sautent la collecte (`soirees.a_notifier_sans_collecte`, aucun Gemini) et vont à la vérification +
  notification. La soirée visée est calculée une seule fois par le workflow (étape `cible`) et passée à toutes les étapes.
- **Notification COMMUNE du jour** (étape 3 des championnats, décision du 25/11/2026 ; `notification_jour.py`, `docs/etude_championnats.md` § 13) :
  UNE notification par jour où des matchs ont été joués, toutes compétitions : « Nouveaux résultats disponibles en LDC et Ligue 1 » (lien = accueil).
  La chaîne des coupes ne pousse plus elle-même : `publication.notifier` vérifie la page puis REMET la soirée (`notifie: true` dans
  `etat_soirees.json` = remise) et tente `notification_jour.notifier`. Le push part quand toutes les compétitions jouées ce jour-là sont prêtes :
  coupes remises ; chaque championnat `complet` dans `etat_championnats.json` (donnees-football) ET publié (index.json de Pages) ; partiel accepté
  à partir de 12 h UTC le lendemain ; famille sans état attendue jusqu'à 13 h UTC le lendemain. Une seule fois par jour : `etat_notifications.json`
  (publié par `publier.sh --etat-seul`). La veille du battement (`veille_notification.sh` -> `notification_jour.py --veille`, fichiers PUBLIÉS) relance
  `notification_jour.yml` pour un jour prêt (refait la décision sur main). Tests : `python notification_jour.py --test`.
  **Compétitions internationales** (décision du 26/11/2026, § Compétitions internationales) : lues dans `etat_internationales.json` (donnees-football) ;
  nommées seulement la Coupe du monde des clubs et la Coupe intercontinentale (rangées avec les coupes d'Europe, toujours) et les sélections (Coupe du
  monde, Euro, Ligue des nations) les jours où la France joue ou en phase finale d'Euro / de Coupe du monde ; les autres ne bloquent ni ne déclenchent rien ;
  un jour sans état international n'est jamais attendu.
- **Notification unique (règles historiques, désormais = règle de REMISE de la soirée)** : push ntfy seulement si la soirée est `complet` et non notifiée ; une soirée restée `partiel` est notifiée une fois
  à partir de 12 h UTC le lendemain ; `aucun_match` jamais ; `--renotifier` force. Un passage sur une soirée `complet` + notifiée + déjà dans
  `data.json` s'arrête avant toute collecte (sans Gemini) sauf `--forcer`. Sans `NTFY_TOPIC` (simulation), la soirée est marquée notifiée.
  Limite connue : si le push de l'état « notifié » échoue après l'envoi, le passage suivant renotifie (job en échec, alerte).
- **Alerte d'échec** (`python run_pipeline.py --alerte SOIRÉE --cause collecte|push|page_non_a_jour|workflow`, étape `if: failure()` du workflow
  déclenchée par TOUT échec du job, étape préparatoire comprise (soirée recalculée si l'étape `cible` n'a rien produit), jamais pour
  la semaine de test ni une soirée `aucun_match`) : ntfy distinct « Échec de mise à jour Coupes d'Europe » (priorité 4, tag `rotating_light`) avec la soirée,
  l'étape en cause et le lien du run. Une seule alerte par soirée et par cause, mémorisée dans le champ `alertes` (`{cause: horodatage}`) de
  `etat_soirees.json` (`soirees.doit_alerter` / `marquer_alerte`, conservé par `enregistrer`) et publiée au mieux (`publier.sh --etat-seul || true`) ;
  une cause différente déclenche une nouvelle alerte. Tests : `python publication.py --test`.
- **Battement** `battement.yml` (dispatch seul, job ~330 min, se relance lui-même, groupe `battement` sans annulation, même modèle que
  courses-cyclistes) exécute toutes les 10 min `.github/scripts/veille.sh` : pour les soirées de match (mar-mer-jeu, samedi en mai-juin) entre
  22 h 15 UTC et 13 h UTC le lendemain, si `etat_soirees.json` (lu sur main via `gh api`) n'est pas `aucun_match` / notifié, qu'aucun passage
  d'`update_dashboard.yml` n'est en file ou en cours et que le dernier a démarré il y a ≥ 25 min :
  `gh workflow run update_dashboard.yml --ref main -f mode_test_semaine=false -f date_specifique=<soirée>`. Les scripts sont lus au
  démarrage d'un battement : après modification, relancer `battement.yml`. **Secours** : `veille_secours.yml` (cron horaire à :52) exécute le
  même `veille.sh` et relance `battement.yml` s'il ne tourne pas ; le cron 22 h 30 de `update_dashboard.yml` est conservé. Premier lancement
  (ou après arrêt) : `gh workflow run battement.yml --ref main`.

### Historique des soirées, reconstitution, rattrapage IA

Décisions du propriétaire du 25/11/2026 : `docs/etude_fiches_clubs.md` (§ Décisions). Ordre de livraison : soirées + menu, reconstitution,
fiches club, couleurs, historique européen.
- **`soirees/`** (jamais purgé ; `etat_soirees.json` garde 60 jours mais n'est lu que par le battement, qui ignore `soirees/`) :
  `soirees/<AAAA-MM-JJ>.json` = même contenu que `data.json` pour UNE soirée (JSON compact, `last_updated` / `target_dates` en tête) et
  `soirees/index.json` = liste LÉGÈRE triée par date décroissante (`date`, `statut`, `matchs`, `termines`, `competitions.{ucl,…}.{matchs,
  stage, tour}` avec `tour` = `J5` / `T2 aller` / `Barrages retour`, `francais[]` = matchs de clubs français avec score, `resumes.{gemini,
  deterministe,a_rattraper}`, `reconstituee`, `maj`, `fichier`). L'index se dérive des fichiers (`historique.reindexer`).
  `run_pipeline.py` (passage normal, hors `--week`) appelle `historique.publier_soiree` : amorçage éventuel (data.json d'une seule soirée
  sans fichier = conservé dans `soirees/` avant d'être remplacé), écriture de la soirée + ligne d'index, puis `data.json` = copie de la soirée
  SI elle est la plus récente de l'index et de data.json (`doit_remplacer_data_json` : une soirée plus ancienne ne le remplace jamais ; une
  reconstitution non plus, même à date égale). État / notification / alerte INCHANGÉS : `--notifier` vérifie toujours `data.json` (origin, puis
  page publique) ; `deja_traitee` regarde data.json ET l'index (`dates_connues`). `publier.sh` ajoute `soirees/` au commit de data.json ;
  `--soirees` (reconstitution, rattrapage) ajoute `soirees/` + data.json mais JAMAIS `etat_soirees.json` ; après un `pull --rebase -X theirs`
  il reconstruit l'index et rétablit data.json (`historique.py --reindexer` : deux passages concurrents ont pu perdre la ligne de l'autre).
- **Classement d'une soirée** (`classement.py`, `collector.choisir_classement`) : l'API UEFA ne donne que le classement ACTUEL. Passage du
  soir (avant 13 h UTC le lendemain, `classement.officiel_valable`) : officiel, `standings_source: "officiel"`. Plus tard (relance tardive,
  reconstitution) : RECALCULÉ depuis les scores des matchs de phase de ligue terminés jusqu'à la date, `calcule` ; aucun match de phase de ligue
  terminé = `absent` (rien pour les préliminaires). Départage appliqué : points, différence de buts, buts marqués, buts à l'extérieur, victoires,
  victoires à l'extérieur, puis points / différence de buts / buts marqués des adversaires affrontés. NON appliqués (données absentes par date) :
  points disciplinaires, coefficient. Égalité résiduelle = même rang + `ex_aequo`. Pas de zone. Validé : sur les matchs réels le calcul égale
  le classement UEFA (108 clubs, 0 écart ; fixture `tools/fixtures/classement_ldc_2027.json`). Si la liste de saison est illisible, aucune
  soirée n'est écrite (jamais de classement sur une liste tronquée).
- **Reconstitution** (`historique_soirees.yml`, dispatch seul, groupe `historique-soirees` distinct de `update-dashboard`, 55 min, auto-relance
  tant qu'il reste des soirées ET que le passage a progressé ; à lancer sur main) : `run_pipeline.py --reconstituer [--du --au]
  --budget-min 40 --publier-tous 4`. Dates = listes de saison UEFA (3 requêtes, pas de liste codée), phase de ligue ET tours préliminaires,
  du plus récent au plus ancien, seulement si le créneau normal de la soirée est fini (13 h UTC le lendemain : avant, la soirée appartient au
  workflow du soir) et si `soirees/<date>.json` n'existe pas (reprenable ; un échec reste « à faire »). Même pipeline que le soir (notes,
  momentum, stats, classement calculé) mais SANS Gemini ni ESPN (résumés déterministes : `summary_source: "deterministe"`), `reconstituee: true`.
  Ne touche JAMAIS à `etat_soirees.json` ni à ntfy : le battement (qui lit l'état et ne relance que `update_dashboard.yml`) l'ignore.
  Le résumé déterministe n'invente pas de zone : sans `zone`, il ne parle pas de zone de classement.
- **Rattrapage IA** (`rattrapage_ia.yml`, cron 6 h 17 et 15 h 17 UTC + dispatch, groupe `rattrapage-ia`) : `run_pipeline.py --rattraper-ia
  --max-cartes 10` remplace par un résumé Gemini contrôlé (même rédacteur + contrôleur) les cartes de clubs français de PHASE DE LIGUE encore en
  `deterministe`, de la soirée la plus récente à la plus ancienne ; actions UEFA et fil ESPN sont relus pour le dossier (data.json ne les
  garde pas). Jamais les tours préliminaires de cette saison (aux saisons suivantes ils sont traités en direct). Reprenable (carte enregistrée
  aussitôt, data.json suivi si c'est la même soirée), HTTP 429 / budget épuisé = arrêt propre, 3 rejets du contrôleur = `ia_tentatives` + 1
  (3 essais au plus, `MAX_TENTATIVES_IA`). Sans carte à rattraper le passage ne fait rien ; le cron peut rester en place.
- **Premier lancement après fusion** : (1) `gh workflow run historique_soirees.yml --ref main` (puis il se relance seul), (2) `gh workflow run
  rattrapage_ia.yml --ref main` (puis le cron, 2 passages par jour), (3) relancer `battement.yml` seulement si `.github/scripts/veille.sh` a changé
  (ce n'est pas le cas ici).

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

### Schéma de `data.json` (ce que lit `index.html`)

`competitions.{ucl,uel,uecl}` → `matches[]`, `standings[]` (36 lignes, `zone` = top8 / playoff / eliminated ; absente d'un
classement `calcule`), `standings_source` (`officiel` : classement UEFA actuel, défaut si absent ; `calcule` : recalculé par
`classement.py`, avec `standings_at` = date de calcul, lignes sans `zone` ni `trend`, `ex_aequo` ; `absent` : aucun classement, tours
préliminaires), `french_clubs_focus[]` (une carte par club français, avec `ai_summary`, `summary_source` = `gemini` / `deterministe`
et `ia_tentatives` pour le rattrapage). Niveau soirée : `reconstituee` / `reconstituee_le` (soirée rejouée a posteriori),
`amorcee` (data.json conservé tel quel dans `soirees/`).
Chaque match porte aussi `stage` (`league` / `qualifying` / `knockout`), `round` (`name`, `type` UEFA), `matchday_short`, `leg`, et, dans
`home_team` / `away_team`, `shirt_color` (hex du maillot PORTÉ dans ce match, compositions UEFA) et `kit_image` quand l'UEFA les donne
(utilisés par la règle des couleurs, § Couleurs des équipes ; absents = absents).
Chaque match terminé peut porter `xg_source` / `xg_espn_id` / `xg_note` / `xg_statut` / `xg_essai` et des clés `xg`, `xgot`, `xg_sans_penalty`, `xa` dans `stats.all` seulement (§ Buts attendus).
Chaque match : `home_team`/`away_team` (`flag`, `is_french`, `formation`…), `events[]` et `goals[]` (avec
`player_id`, `scorer_id`, `assist_id`), `momentum[]` (un point par minute : `minute`, `label`, `phase`, `home`,
`away`, `value` ∈ [-100, 100]), `stats.{all,1st,2nd}`, `lineups` (positions x/y en %, `id` des joueurs) et
`players` (dictionnaire par id : stats UEFA brutes sélectionnées, `rating`, `factors`, minutes, entrée/sortie,
nationalité, photo). La compo et le déroulé référencent les joueurs par `id` ; la fiche joueur lit `players[id]`.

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
- **Palmarès des joueurs** (`palmares_joueurs.py`, `fiches_ligues.palmares_effectifs`, fin de `construire`, jamais bloquant ; décision du propriétaire du 12/12/2026 : « saisons sûres
  + rapprochements logiques ») : champ `palm` {regle, titres[], honneurs[], saisons[{s, club, fiche?, en_cours?, r[{comp, nom, lib, rang?, cl titre|honneur|resultat}]}], fiches {qid: id de fiche}}
  de chaque joueur relié à Wikidata. Saisons attribuées d'après la carrière (passage « 2017–2023 » = 2017-18 à 2022-23 ; arrivée janvier-avril = saison en cours comptée ; départ
  janvier-avril = saison non comptée ; deux clubs sur une saison : le passage le plus court (prêt) l'emporte, même durée = écartée ; saison en cours : le club où il a joué d'après nos
  matchs). Résultats = classement final de championnat (`championnats_hist`, mention = ni titre ni place d'honneur) + parcours européen (historique UEFA) des clubs dont l'élément
  Wikidata est celui d'une fiche (élément porté par deux fiches = rien). Titres : champion, C1, C2, C3, LC, Supercoupe, Coupe intercontinentale (UEFA / FIFA), Coupe de France, Trophée des champions, CdM des clubs ; places d'honneur : 2e / 3e, finale perdue
  (`REGLE` 2). Mesuré le 12/12/2026 : 2 828 joueurs, 1 984 titres (Marquinhos : 11 Ligue 1, 8 Coupes de France, contrôlés).
- **Palmarès Wikipédia des finales** (`finales_wiki.py`, demande du 12/12/2026 ; `python finales_wiki.py --test`, fixtures `tools/fixtures/finales_wiki/`) : tableau « Palmarès par édition » des pages FR
  « Coupe de France de football » (seule source : la FFF refuse les robots), « Trophée des champions (football) » (`sous_sections` : un tableau par période, Challenge des champions 1955-1973 compris ; édition AAAA = saison AAAA-(AA+1), même jouée en janvier ; « 2 - 2 <small>(4-1)</small> » = tirs au but), « Coupe du monde des clubs de la FIFA », « Coupe intercontinentale de la FIFA » (wikitexte `?action=raw`) ->
  donnees-football `coupes/palmares/<cdf|tdc|cdmc|ci>.json` {comp, nom, source, page, url, licence, controle?, maj, editions[{annee, saison, vainqueur{nom, titre, qid, fiche?}, finaliste?, score?}]}. Édition annulée / sans
  vainqueur ignorée ; club = article cité -> élément Wikidata (`encyclo_ligues.qids_articles`) ; `fiche` = fiche dont l'élément est le même (`relier_fiches`, fin de `palmares_effectifs`). CdM des clubs / Coupe
  intercontinentale CONTRÔLÉES par `internationales/historique/<c>.json` (vainqueur discordant = édition écartée, finaliste discordant = retiré ; saison = date de la finale FIFA : août ou plus tard = saison qui commence,
  sinon saison qui s'achève : CdMC 2025 du 13/07 -> 2024-25) ; Coupe de France : édition AAAA = saison (AAAA-1)-AA. Relu tous les 7 jours par `fiches_ligues.construire` (avec l'encyclopédie, jamais bloquant ;
  lecture illisible ou réduite de plus de 20 % = fichier précédent gardé). Mesuré : 108 + 21 + 2 éditions, tous les vainqueurs reliés à Wikidata, 23/23 éditions FIFA concordantes. Page : onglet Historique de la Coupe
  de France (« Général » : clubs les plus titrés + palmarès repliable ; l'onglet existe dès que le fichier est publié), fiche de club, onglet Histoire : menus « Coupe de France » / « Trophée des champions » (finales du club ; l'onglet Historique du Trophée a aussi « Général ») et finales dans
  « Coupes mondiales » (`chargerFinales`, `finalesLignes`, `finalesClubHtml`, élément `wikidata.qid` de la fiche ; crédit CC BY-SA dans l'info-bulle) ; fiche joueur : automatique (`palm`).
- **Transfermarkt** (`transfermarkt.py`, `transfermarkt_matchs.py`, `tools/preparer_transfermarkt.py`, accord de Transfermarkt obtenu par le propriétaire le 12/12/2026 et accord `salimt/football-datasets` le 13/12/2026 ; fin de `fiches_ligues.construire` quand l'encyclopédie tourne, jamais bloquant) :
  - *Outil hors ligne / préparation* : `tools/preparer_transfermarkt.py` fusionne des exports locaux (`dcaribou` CSV/JSONL et sorties `2scraper/transfermarkt-scraper` `club-squad`, `player`, `transfers` avec `fee_type` -> `transfer_type`), applique des contrôles anti-régression (`--valider`) et publie sur une Release GitHub (`version.json` + tables `*.csv.gz`), sans aucun contournement CAPTCHA/WAF (`--test`). Source configurable via `TRANSFERMARKT_BASE` (défaut R2 `transfermarkt-datasets`, CC0, figé en juin 2026), `TRANSFERMARKT_SOURCE`, `version.json` puis repli `Last-Modified` (`--coupes` passé par `fiches_ligues.py`).
  - *Joueurs* (`transfermarkt.py`, `REGLE = 3`) : collecte `nos_joueurs` étendue aux **3 sources** (championnats `espn-*.json` et `fm-*.json` (championnats FotMob, depuis le 15/12/2026), clubs UEFA seuls `coupes/clubs/`, fiches internationales `internationales/fiches/`), complétée hors blocage par les profils `salimt/football-datasets` (`player_profiles.csv`, 92 671 lignes normalisées par `charger_salimt` / `fusionner_salimt`, noms locaux `alt_name`, portraits hors `default.jpg`, compteur `salimt_ajoutes` dans `etat.json`). Rapprochement par P2446 Wikidata (refusé si la naissance le contredit), sinon naissance au jour + `nom_concorde` (`name` ou `alt_name`), UN seul candidat. Extraction de `profil` (`poste` via `SOUS_POSTES_FR`, `pied` via `PIED_FR`, `taille`, `contrat`, `sel_m`/`sel_b`, `naissance_ville`/`naissance_pays`), `transfer_type` en 7e colonne des transferts (`pret`, `fin_pret`, `libre`, `transfert`), `titres` optionnels (`player_titles.csv.gz`), photo de dernier repli `photo` (silhouette `default.jpg` exclue) et mesure exacte avant/après dans `etat.json -> photos` (`statistiques_photos`). Sortie dans `championnats/transfermarkt/` (`liens.json`, `joueurs/<NN>.json`, `etat.json`, `cache_wikidata.json`).
  - *Records, clubs et matchs* (`transfermarkt_matchs.py`, appelé en fin de `transfermarkt.mettre_a_jour`, jamais bloquant) : `records/<comp>.json` + `index.json` (top 20 buteurs, passeurs, apparitions, top 5 affluences depuis 2012-13, période explicite) ; `clubs.json` (rapprochement par preuve >= 3 joueurs reliés et >= 50 % des preuves, valeur d'effectif, `entraineur` de repli `coach_name`) ; `matchs/<comp>-<saison>.json` (rapprochement par date ±1 j + deux clubs rapprochés + score identique et candidat unique -> `arbitre`, `affluence`, `formations`, `valeur_xi` si >= 9 titulaires valorisés par équipe, `complement` sur matchs en flux réduit incomplets). Tests : `python transfermarkt.py --test && python transfermarkt_matchs.py --test && python tools/preparer_transfermarkt.py --test`.
  - *Interface (`index.html`)* : helpers partagés `TM`, `tmInfoHtml` (source/version/figé dynamiques), `tmRecords` / `tmRecordsHtml` (Historique -> Général des ligues, coupes d'Europe et internationales), `tmClubs` / `tmClubDe` (fiche club : `Entraîneur` P286 puis repli TM, `Valeur d'effectif`, jamais d'entraîneur sur les fiches de matchs), `tmMatch` (arbitre, affluence, `valeur_xi`, complément flux réduit), et `FICHE JOUEUR` (`profil`, titres fusionnés sans doublon, `transfer_type`, photo TM après ligues / avant FotMob).
- **Valeur des joueurs = NOTRE modèle (22/12/2026, demande du propriétaire ; méthode, mesures, limites : `docs/valeur_joueurs.md`)** : le modèle ne lit AUCUNE valeur marchande. **Repli** (décision du propriétaire du 22/12/2026) : un joueur que le modèle n'évalue pas garde Transfermarkt, puis FotMob (SciSports) strictement après le dernier point Transfermarkt, TOUJOURS avec sa source affichée (`vs` / `vd` des fichiers `flux/` ; `valeur_actuelle`, `serie_mixte` de `transferts_flux.py` ; page : `tmValeurHtml`, trait bleu à points = Transfermarkt, trait orange CONTINU sans points = FotMob, `vjSource`, `VJ_REPLI`) ; dans le top, un repli n'entre que si le joueur a une fiche. Cette règle remplace toute mention contraire plus bas. `valeur_modele.py` (exécution stdlib du modèle), `valeur_modele.json` (appris hors ligne sur les indemnités payées), `valeur_joueurs.py` -> donnees-football `championnats/valeurs/` (`<crc32(id) mod 128>.json`, `comparables.json`, `etat.json`), une fois par semaine depuis `transferts_fotmob.executer` ; lecture Python : `valeur_joueurs.Valeurs(donnees)` (`fiche`, `serie`, `a(jour, *ids)`). Page : `vjJoueur` / `vjHtml` (courbe, fourchette ; facteurs et transferts comparables NON affichés, décision du propriétaire du 23/12/2026 : trop lourd, ne pas les remettre ; ils restent dans les données), `vjA` (Carrière), `VJ_METHODE` (texte commun des ⓘ) ; un fichier sans `source` / `valeurs` = `VJ_SRC` (ou `projet` pour `transfermarkt/matchs/`) a ses valeurs IGNORÉES (listes seulement, la fiche joueur passe au repli). Joueur sans transfert ni 90 minutes recensées = repli ; `p` = « Estimation fragile ».
- **Transferts et valeurs FotMob, jeu Hugging Face (15/12/2026, branche `transferts-valeurs`)** :
  - *Valeurs Hugging Face* (depuis le 22/12/2026 : affichées seulement en repli ; `transfermarkt.py`, `REGLE = 4`) : jeu `minmaxxxer/transfermarkt-player-market-values-2026-11` (CSV, CC BY 4.0, relevé du 19/11/2026, 2 611 joueurs des 5 grands championnats avec valeur, `player_id` = identifiant Transfermarkt ; adresse surchargeable par `TRANSFERMARKT_HF_URL`, `off` = désactivé), lu UNE fois (`hf_en_cache` -> `championnats/transfermarkt/hf_valeurs.json`, fichier figé ; moins de 100 lignes = ignoré, réessayé). Deux points par joueur (valeur précédente et valeur actuelle, avec leur date). Rapprochement : par identifiant (déjà relié) ; un joueur de nos fiches NON relié est rapproché par naissance au jour + `nom_concorde`, candidat unique, profil HF revendiqué par un seul de nos joueurs (`relier_hf`). `ajouter_points_hf` ajoute un point SEULEMENT s'il est strictement plus récent que le dernier point de la série (`valeurs_hf` = date du premier point issu de HF, affichée dans l'info-bulle). Mesuré sur les shards publiés : 2 504 profils HF déjà reliés à nos fiches, 1 121 séries prolongées.
  - *Transferts et valeurs FotMob* (`transferts_fotmob.py`, `python transferts_fotmob.py --test`, fixtures réelles allégées `tools/fixtures/transferts_fotmob/` ; pages SSR `__NEXT_DATA__` seulement, jamais `/api/*`, UA du projet, pause 1,6 s, 5 erreurs de suite = arrêt, budget en minutes, reprenable) : (1) `teams/<id>/transfers/x` (~1,5 Mo bruts / ~180 Ko compressés, fenêtre ~12 mois ; prolongations ignorées) pour les équipes dont le lien est PROUVÉ (fiches `fm-<id>`, `fm_effectifs.json`, sinon résultats concordants `fotmob_effectifs.relier_clubs` sur la page de la ligue, cache `clubs_fm.json`) ; mouvement = `{date, de, vers {id, nom, logo, fiche si prouvée}, type (pret | libre | transfert | fin_pret, seulement ce que dit FotMob : fin_pret si un texte parle d'un retour, sinon absent), montant (EUR de `fee.value` ; l'estimation `amountEuroEstimated` n'est JAMAIS utilisée), source: "FotMob"}` ; les mouvements déjà publiés ne sont jamais supprimés (la fenêtre glisse) ; cache 7 jours par équipe ; **doublons** (`dedoublonner`, 16/12/2026) : un même mouvement vu sur la page du club de départ et sur celle du club d'arrivée à 1-3 jours d'écart (même joueur, mêmes clubs, type et montant égaux ou absents d'un côté) = UN mouvement (date la plus ancienne, champs réunis) ; types ou montants contradictoires = les deux restent. (2) `players/<id>/x` -> `marketValues.values` (estimation SciSports), depuis le 22/12/2026 SEULEMENT pour les joueurs que notre modèle n'évalue pas (`collecter_valeurs`, cache 30 jours, refus si la naissance diffère ; rien tant que `championnats/valeurs/` n'existe pas) -> `valeurs/<NN>.json`. Sortie `championnats/transferts/` : `clubs/<id>.json`, `joueurs/<NN>.json` (id % 64), `index.json` (`fiches` : id de fiche -> id équipe), `liens.json`, `clubs_fm.json`, `etat.json`. Options : `--donnees DIR --budget-min N [--sortie DIR] [--equipes-max N] [--equipes 9847,8650]`.
  - *Interface* : Carrière = transferts Transfermarkt + FotMob, dédoublonnés (`ftDoublon` : date à 3 jours près ET noms de clubs concordants d'au moins un côté, mots distinctifs / racine / sigle), badge et crédit « FotMob » ; fiche de club (Aperçu) = section « Transferts » (arrivées / départs, montants communiqués, `ftClub`), nom de club cliquable seulement si sa fiche est prouvée (`hasClub`).
  - *Valeur d'effectif d'un club* : `transferts_flux.valeurs_clubs` -> `championnats/transferts/flux/valeurs_clubs.json` `{source, jour, clubs: {fiche: [somme, joueurs évalués, effectif, dont Transfermarkt, dont FotMob]}}` = somme des valeurs de notre modèle, sinon repli de moins de 12 mois ; effectif = fiche de championnat (sinon UEFA, sans `parti`) ; fichier d'une autre source ou absent = aucune valeur affichée. Drapeau d'un adversaire sans `drapeau` dans l'historique des clubs du monde : celui de sa fiche prouvée (`drapeauAdv`, Atlético / Real Madrid non rapprochés par la FIFA).
  - *Changements de club sur la courbe de valeur (16/12/2026)* : `tmMouvements` (mêmes transferts / prêts / fins de prêt et même `ftDoublon` que la liste Carrière) -> `tmMouvementsCourbe` : boutons HTML `.tm-mv` (logo 18 px dans une pastille de 22 px, superposés au graphique en %, donc traités par LOGOS SOMBRES) posés à la valeur INTERPOLÉE entre deux relevés à la date du mouvement ; logo = club d'arrivée (écusson Transfermarkt par `tc`, sinon FotMob : fiche prouvée > logo > id ; sans logo : rond avec initiale, `tmLogoKo`) ; début de courbe = arrivée du dernier mouvement <= premier relevé, mouvements hors période ignorés ; logos à moins de 26 unités fusionnés en un seul (badge du nombre, tous listés dans la bulle `.tm-mv-bulle`).tm-dot`, creux pour FotMob). Essai : Barcola, Dani Silva (3 prêts).
- **Photos complémentaires des joueurs** (`photos_joueurs.py`, `PH = 'championnats/photos/'`, accords écrits obtenus le 13/12/2026 avec LFP, Premier League / FPL, LaLiga, Lega Serie A, Transfermarkt / `salimt`, FotMob + pont CC0 Reep v1 ; appelé sans bloquer en fin de `fiches_ligues.construire` et par `photos_joueurs.yml` dans `donnees-football` chaque lundi 7 h 15 UTC + dispatch) :
  - *Ordre par couverture (règle 2, demande du propriétaire du 15/12/2026, « uniformité maximum des photos »)* : pour CHAQUE joueur on retient toutes les sources qui ont une photo valide (primaires par hôte : `uefa` `img.uefa.com`, `espn` `espncdn.com`, `concacaf`, `primaire` = autre hôte https, `fotmob` si la source du match est FotMob ; `commons` = `wd.photo.url` ; ligues `lfp` `pl` `laliga` `seriea` ; `tm` ; `fotmob` via Reep + HEAD 200), la **couverture** d'une source = nombre de joueurs pour qui elle a une photo valide, l'ordre = couverture décroissante (égalité : `ORDRE_FIXE` = primaires, Commons, LFP, PL, LaLiga, Serie A, TM, FotMob) et chaque joueur reçoit la photo de la PREMIÈRE source de cet ordre qui l'a (`choisir_photos`). `photos.json` = `{regle, maj, ordre, couverture, sources (libellés : UEFA, ESPN, CONCACAF, Source du match, LFP…), b, s, p}` avec `p` pour TOUS les joueurs qui ont une photo (plus seulement les sans-photo ; `decompresser` / `charger_photos` = lecture côté Python). Règles de validité, accords et caches (30 j) inchangés ; coût ajouté : vérifications HTTP HEAD FotMob pour les joueurs qui ont déjà une autre photo (après les joueurs sans aucune photo, par lots de 60, budget revérifié entre deux lots, cache 30 jours, reprise au passage suivant ; `etat.json` `fotmob_non_verifies` = photos pas encore comptées dans la couverture) ; Transfermarkt / ligues = aucune requête de plus (fichiers uniques). Une source qu'on ne peut pas interroger pour tous les joueurs n'est comptée que sur ce qui est connu (documenté ici et dans `etat.json`).
  - *Affichage (`index.html`, un seul principe partout)* : si `photos.json` a un `ordre`, la photo choisie a la PRIORITÉ sur la photo primaire (`phUrl` / `avatarJoueur` / `[data-ph-id]` / `etPhotos` / effectifs des fiches de club et internationales / `pjTete`) ; la primaire ne sert que sans entrée. Sans fichier ou au format ancien (sans `ordre`) : comportement d'avant (primaire d'abord, `photos.json` en complément). `phCharger()` est lancé au démarrage ; une image posée avant son chargement porte `data-ph-id` et est remplacée par `phHydrater`. Crédit de la fiche joueur (`pjTete`) = source réellement affichée : Commons = auteur + licence (`encJoueur.commonsCredit`), autres = « Photo : <libellé> » (y compris UEFA / ESPN).
  - *Effectifs FotMob, joueurs partis, images vérifiées (15/12/2026, `fotmob_effectifs.py`, `python fotmob_effectifs.py --test`, fixtures réelles allégées `tools/fixtures/fotmob_effectifs/`)* : (1) **Photo FotMob = candidate VÉRIFIÉE, jamais comptée d'office** : une photo `images.fotmob.com/.../playerimages/<id>.png` déclarée par un match / un effectif n'entre plus dans « avec photo » ni dans les candidats tant que son HEAD n'a pas répondu 200 (403 = pas d'image : ~12 % des joueurs FotMob ; mesuré sur la Ligue 3 : 678 photos déclarées / 743 joueurs, 533 seulement répondent 200) ; l'id `fm-<id>` d'un joueur (y compris un joueur PARTI vu seulement dans les matchs, sans `photo`) donne le candidat `fotmob` (HEAD 200 requis, cache 30 jours, clé `fotmob:<id>`) ; (2) **championnats lus sur ESPN** : `fotmob_effectifs.collecter` lit la page SSR `/leagues/<id>/table/x` (une fois par ligue tant que des clubs ne sont pas rapprochés : équipes + `fixtures.allMatches`) puis `/teams/<id>/squad/x` (membres id, nom, `dateOfBirth`, `shirtNumber`) des clubs qui ont des joueurs sans photo ; `fm_id` = `ligues.LIGUES[..]["fm_id"]` sinon `FM_SUPPL` (fl1 53, pl 47, liga 87, sa 55, bl 54, fl2 110, nor 59, bel 40, tur 71, aut 38, gre 135, por 61, ned 57 ; vérifiés le 15/12/2026 sur la page de la ligue : id, nom ET pays = ceux de `ligues.LIGUES[..]["country"]`, contrôle refait à chaque lecture). **Club** ESPN <-> FotMob prouvé par les RÉSULTATS (même jour de Paris, même côté, même score ; >= 3 matchs et >= 80 % du plus petit côté ; unique et injectif), sinon par noms concordants (`espn._noms_concordent`) avec une seule équipe libre. **Joueur** : règle A = naissance EXACTE + au moins un mot distinctif commun (>= 3 lettres, hors particules), unique dans les effectifs lus de la ligue ; règle B = même club rapproché + même numéro + au moins DEUX mots distinctifs communs, unique ; naissances connues différentes = refus ; A et B en conflit = refus ; deux de nos joueurs sur le même membre FotMob = les deux écartés (numéro + UN seul mot refusé : 1 faux positif sur 25 mesuré). La naissance FotMob ne comble qu'une naissance VIDE (jamais d'écrasement). Reep et rapprochement d'effectif en désaccord : Reep gagne (`conflits_reep`). Cache `championnats/photos/fm_effectifs.json` (effectifs relus au plus tous les 30 jours, écrit au fur et à mesure, reprise au passage suivant, 5 erreurs de suite = arrêt) ; budget = 40 % du budget de `mettre_a_jour`. **Coût réseau par passage** : 1 page ligue + 1 page par club avec joueurs sans photo (~1,6 Mo chacune, une page par seconde, UA « coupes-europe/1.0 (dashboard personnel) », jamais `/api/*`) ; premier remplissage = plusieurs passages hebdomadaires, régime établi = presque rien (cache 30 jours) ; les HEAD d'images (CDN) restent par lots de 60, 6 en parallèle. `etat.json` : `effectifs_fotmob` {relies, par_regle, conflits_reep, ligues, pages, arret_budget}. Mesuré (essai réel 15/12/2026, 3 clubs par ligue) : Argentine 81 joueurs reliés (A 77, B 4), 78 images 200 ; Ligue 2 49 reliés (A 44, B 5), 46 images 200 (le taux 53 % de l'audit portait sur tous les joueurs, partis compris ; les effectifs actuels répondent presque tous). **Page** : toute image de joueur en échec retombe sur les initiales (équipe type, listes) ou un espace neutre (effectifs, fiche), jamais d'image cassée.
  - *Sorties (`championnats/photos/`)* : `photos.json` (index léger `{id: [url, src]}` + `ordre` / `couverture`), `etat.json` (bilan global, par pool et par ligue avant / repli par source / restants sans photo ; `ordre`, `couverture`, `par_source_choisie`, `fotmob_non_verifies`) et `cache.json` (30 j pour fiches LFP et vérifications HTTP HEAD 200/403/404, jamais sur erreur réseau). Tests : `python photos_joueurs.py --test`.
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

## Logos sombres et vainqueur mis en avant (15/12/2026, demande du propriétaire)

- **Logos peu visibles sur fond sombre** (`logos_sombres.py`, fin de `fiches_ligues.construire` quand l'encyclopédie tourne, budget 4 min, jamais bloquant) : chaque logo de club
  (index des fiches de championnat, des clubs du monde, des coupes d'Europe, fichiers de l'édition courante des coupes nationales) est mesuré UNE fois sur l'image de la source
  (ESPN : variante officielle `500-dark` réduite à 64 px par le combineur, logo standard si elle répond 404 ; FotMob `_small` ; UEFA) : part de pixels opaques sombres
  (luminance < 0,05) / clairs (> 0,18) et saturation des sombres. Sombres >= 60 % et clairs < 15 % : « inverse » (saturation < 0,35, logo noir / gris presque monochrome)
  sinon « halo ». Sortie donnees-football `championnats/clubs/logos_sombres.json` {regle, logos {clé: inverse|halo}, espn_dark [ids ESPN qui ont la variante sombre]} + cache
  `logos_analyse.json` (une image jamais relue ; 404 noté ; panne réseau = retentée). Page (bloc `LOGOS SOMBRES`) : écouteur `load` en capture sur toute image ; ESPN
  -> `500-dark` si l'id est dans `espn_dark` (Juventus, Tottenham, Vérone, Swansea…), classes `logo-inverse` (`invert(1) hue-rotate(180deg)`) / `logo-halo` (liseré clair).
  Clé commune (`cleLogo` JS = `logos_sombres.cle_logo`) : `espn:<id>`, `fm:<id>`, `uefa:<id>`. Aucun logo n'est copié ni modifié dans les données.
- **Lot 5 (22/12/2026)** : `logos_sombres.ordre_passage` répartit le budget entre `espn:` / `fm:` / `tm:` (écussons tmssl) / `uefa:` (non mesurés d'abord, familles en alternance ; `cleLogo` JS doit gagner la clé `tm:<id>` pour que la page en profite). `photos_joueurs` : l'identifiant Opta de Reep est sous `fifa` / `person` (plus de fournisseur `opta`). `fiches_internationales` `REGLE_SELECTIONS` 2 : confédération par la fédération unique qui porte le code FIFA, sinon l'unique propriétaire P127 de classe fédération. `run_ligues.stats_saisons_passees` : `stats.json` des 2 saisons précédentes sans fichier. Alias de clubs : `docs/alias_clubs_a_valider.md` (pages Wikipédia lues, entrées confirmées toutes activées le 22/12/2026).
- **Vainqueur mis en avant** (`vainqueurMatch` : score, puis tirs au but `tab` / `penalties`, puis `tab_vainqueur` ; nul sans départage = aucun) : dans `mjLigneHtml` (onglet Matchs,
  matchs de la feuille de compétition) et les tuiles des éditions passées, nom et score du vainqueur en gras clair, perdant atténué ; « (t.a.b.) » devant le score du qualifié
  quand le score des tirs au but n'est pas publié (FotMob).
## Page Transferts (`transferts_flux.py`, bloc `PAGE TRANSFERTS` d'`index.html`, 15/12/2026)

5e entrée de la barre du bas (`?p=transferts&vue=valeurs|records&club=<id de fiche>`), onglets Transferts | Top valeurs | Records (`.eq-seg.n3`, `attachTabSwipe`, `trChoisirVue`). Lecture seule de fichiers LÉGERS produits par
`transferts_flux.py` (appelé en fin de `transferts_fotmob.executer`, jamais bloquant ; aucun changement de workflow : `publier.sh` ajoute déjà `championnats/`) dans donnees-football `championnats/transferts/flux/`.
- **Fichiers** : `flux.json` (les 2 saisons de transferts les plus récentes, tables `clubs` / `joueurs` + `rows[{d, j, de, a, s, t, m, v, vs, vd}]` triées par date décroissante, ~2,7 Mo bruts / 0,53 Mo gz pour 21 084 mouvements), `saison-<AAAA-AA>.json` (saisons plus anciennes, chargées à
  la demande par la liste déroulante des périodes ; 0,2 Mo gz au plus), `valeurs_top.json` (300 premières valeurs actuelles, 6 Ko gz), `records.json` (30 Ko gz). Mesuré le 15/12/2026 sur les fichiers publiés : 112 548 mouvements au total (102 686 lignes Transfermarkt, 10 213 FotMob).
- **Règles** : doublon Transfermarkt / FotMob = port fidèle de `ftDoublon` (même joueur, date à 3 jours, clubs concordants) ; montant = celui d'une source (jamais `amountEuroEstimated`), absent = absent (type `transfert` sans `m` = « Montant non communiqué » ;
  `libre_ou_pret` = 0 € Transfermarkt sans type) ; valeur du joueur `v` = notre modèle à la date du mouvement (sans `vs`), sinon repli Transfermarkt / FotMob (`vs`) ; mouvements annoncés à plus de 31 jours ignorés, plus proches marqués « annoncé ».
  Mercato d'été = 1er juin - 30 sept., d'hiver = 1er oct. - 31 mars (`periode` Python = `trPeriode` JS). Championnat d'un club = fiche -> `clubs/index.json`, sinon nom EXACT et unique d'un club FotMob (filtre et agrégats seulement, jamais un lien de fiche).
- **Top valeurs** : valeur de la semaine de notre modèle et sa fourchette (`v`, `b`, `h`) ; joueur relié à Transfermarkt par son seul élément Wikidata (`liens.json` `q`) : fiche = celle dont l effectif de championnat (`championnats/clubs/espn-*.json`, `wd.qid`) porte CE MÊME élément, ajoutée aux liens `j` avant la fusion des deux sources ; sinon sans photo ni club (essai du 15/12/2026 : 1 joueur sur 300 sans fiche).
- **Records** (`records.json`, `definition` incluse) : transferts les plus chers (tous temps, joueurs de nos fiches + FotMob), dépensiers / vendeurs / soldes par mercato et par saison SEULEMENT pour les périodes entièrement couvertes par FotMob (Transfermarkt ne couvre que les joueurs de nos fiches),
  plus-values (achat puis revente consécutive par le même club, deux montants connus, prêts exclus), records par championnat ; les transferts sans montant sont comptés à côté, jamais comme 0.
- **Interface** : filtres (chips Mes équipes `favoris-equipes` / Joueurs français / pastille Championnat, panneau repliable : montant et valeur minimum 1-100 M€, type, période), mémorisés dans `localStorage` (`transferts-filtres`, try/catch, valeurs validées) ; 50 lignes puis « Afficher plus » ; info-bulles = méthode + crédits Transfermarkt / FotMob (montants).
  Fiche de club : bilan du mercato (dépenses / recettes / solde, montants connus) + bouton « Tous les transferts du club » (`trVoirClub` -> `?p=transferts&club=<id>`). Essais : `node tools/test_transferts_ui.js`, `tools/test_navigation_ui.js` (5 entrées, 5 colonnes).
- **V2 (15/12/2026 : drapeaux, logos, championnat)** : (1) **Drapeau de nationalité devant le nom du joueur** partout (liste, Top, records ; `trFlagJ`) : champ `d` du joueur = fiche, sinon `profil.nationalite` de Transfermarkt (`country_of_citizenship`, nom anglais) converti par la table `NATS` de `transferts_flux.py` (nom absent de la table = pas de drapeau, jamais deviné). `transfermarkt.py` (`REGLE` 5) publie `profil.nationalite`, `tc` (ids Transfermarkt des deux clubs de chaque transfert, liste parallèle à `transferts`) et `championnats/transfermarkt/clubs_ligues.json` {club TM: {n, c = domestic_competition_id}}. **A publier une fois** : lancer le workflow Transfermarkt (donnees-football) avec le code de `main` avant `transferts_fotmob`, sinon `tc` / nationalité / championnat TM manquent (le flux marche sans, avec moins de liens). Le drapeau du club du Top (nationalité) est déplacé devant le nom ; le club a son logo. (2) **Logo devant TOUT club**, dans l'ordre : fiche prouvée (index des fiches) -> logo FotMob du mouvement -> écusson Transfermarkt `tmssl.akamaized.net/images/wappen/head/<id>.png` (vérifié HTTP 200 image/png sur Barcelone 131, PSG 583, Monaco 162 ; accord Transfermarkt) -> rien ; `onerror` retire une image en échec. (3) **Club TM -> fiche** par `championnats/transfermarkt/clubs.json` (écrit par `transfermarkt_matchs.py` : >= 3 joueurs reliés et >= 50 %), avant les replis (`D["tm_fiche"]`, id `espn-…` préféré). Mesuré sur les fichiers publiés + CSV réels (20 053 mouvements de `flux.json`) : deux clubs avec fiche 23,2 % -> 34,1 %, au moins un 50,9 % -> 82,3 %. Contrôlés dans records.json (fiche, championnat, id TM des deux côtés) : Neymar Barcelona -> PSG 222 M€, Mbappé Monaco -> PSG 180 M€, Dembélé Dortmund -> Barcelona 148 M€. (4) **Championnat = UNE pastille** (`trChipLigue` : pastille + `<select>` natif transparent par-dessus ; remplace « Départs de Ligue 1 » et le menu du panneau) dans les trois onglets (`trF.lg`, `trTopF.lg`, `trRecF.lg`), clés dans l'ordre de la page Compétitions (`ordreChampionnats`) ; **un mouvement est gardé si AU MOINS UN des deux clubs (départ OU arrivée) est du championnat**. Championnat d'un club = celui de sa fiche, sinon sa compétition nationale ACTUELLE chez Transfermarkt (`domestic_competition_id` -> clés via l'inverse de `transfermarkt_matchs.TM_VERS_COMP`, `COMP_TM_VERS_LIGUE`) : c'est le championnat actuel, pas celui de l'époque du transfert (documenté dans les info-bulles). Records : `par_championnat[g].plus_chers` (10, départ ou arrivée) en plus des achats / ventes ; sans championnat choisi les listes sont globales. Limites : le bilan de mercato de la fiche de club (mouvements bruts FotMob) n'a ni drapeau ni écusson TM ; un club sans id Transfermarkt ni FotMob ni fiche n'a pas de logo ; un joueur sans fiche ni nationalité Transfermarkt n'a pas de drapeau (3 043 joueurs sur 13 006 de `flux.json`).

## Application Android (`android-app/`, étape 1 livrée le 15/12/2026)

Enveloppe Capacitor (8.7.1) + Kotlin du dashboard ; l'appli CHARGE la page publiée (`server.url` = `https://camelbaggy.github.io/coupes-europe/`) : modifier `index.html` ne demande aucun nouvel APK.
Pont natif `Reglages` (SharedPreferences) alimenté par le bloc `// ===== APPLI ANDROID : début / fin =====` d'`index.html` (actif seulement si `window.Capacitor.isNativePlatform()`, recopie tout localStorage).
APK signé publié en Release GitHub par `.github/workflows/android.yml` (secrets `ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_MDP`, `ANDROID_CLE_ALIAS`, `ANDROID_CLE_MDP` ; sans eux : APK de débogage). **Étape 2 (widgets Glance « Mes matchs » / « Compétition », 15/12/2026)** : lisent l'**agenda** `agenda/agenda.json` de donnees-football (`agenda_widgets.py`, matchs J-3..J+7 avec TOUS les identifiants prouvés de
chaque équipe, ~170 Ko / 27 Ko gzip, workflow `agenda_widgets.yml` lancé par `veille_ligues.passage_agenda` : 20 min autour des matchs, 3 h sinon) + le scoreboard ESPN pour le direct (WorkManager 30 min, 5 min tant qu'un
match favori est en cours) ; tests : `python agenda_widgets.py --test`, `cd android-app/android && ./gradlew assembleDebug testDebugUnitTest` (fixtures : `python tools/fixtures_agenda.py`). Étapes 3 (serveur Cloudflare Workers + FCM) et 4 (Firebase Auth) : voir ci-dessous.
**Widgets v2 (16/12/2026, modèle Sofascore)** : liste Glance (`LazyColumn`) PAR JOUR (« Aujourd'hui », « Demain », « jeudi 17/12 », aujourd'hui + 6 jours ; un direct de la veille reste à aujourd'hui), sous-en-tête par compétition ([⚽] logo + nom complet, toucher = `?c=`) dans « Mes matchs »
(groupes avec club français d'abord), une équipe à chaque extrémité, score EN DIRECT et minute en rouge, « Terminé » discret, bouton actualiser (`ActualiserCallback`) ; club = TOUJOURS son logo sans fond (`Images`, 64 px, cache `v2`), drapeau seulement pour une sélection ; équipe FAVORITE (identifiant prouvé dans `favoris-equipes`, `Selection.favorite`) = nom doré gras `#F5B82E` + voile doré, prioritaire ; sinon équipe française (`fr`) = nom bleu gras `#60A5FA` + voile bleu (17/12/2026).
**Agenda v2** (`agenda_widgets.py`, `version: 2`, champs v1 inchangés) : match `st` (stage de la source, absent si inconnu) ; équipe `fr` (pays FRA du fichier / fiche liée par identifiant prouvé, jamais deviné), `sel` + `f` (sélection seulement, plus de `f` pour un club), `l` = logo de club DÉJÀ en variante sombre (ESPN `500-dark` si `espn_dark` de `logos_sombres.json`, même règle que la page) et `lv` `inverse` / `halo` (appliqués au bitmap par le widget, `Pixels`),
logo ESPN de l'identifiant prouvé quand le fichier n'en a pas (compétitions internationales de clubs : PSG - Mamelodi montre deux logos) ; compétition `logo` (LOGO_COMP / LOGO_NAT lus dans `index.html`, source unique), `lv: "detour"` (image FIFA sur fond blanc, détourée comme `detourerLogo`), `f` (drapeau d'une compétition nationale). Un match du programme déjà dans un fichier de jour n'est plus listé deux fois. Architecture, installation et secrets : `docs/application_android.md`.
**Cyclisme dans l'appli (23/12/2026, `docs/application_android.md` § Cyclisme)** : les deux widgets montrent les courses (`widgets/Velo.kt`, `evenements.json`, jamais d'heure ni de direct), liens vers les deux pages publiées, canal `cyclisme_resultats` réservé aux APK qui annoncent `+c2` dans `version_appli`. Une fusion sur `main` touchant `android-app/` publie une Release.
**Étape 3a (serveur de notifications, `serveur-notifs/`)** : ESPN lu par `site.api.espn.com` (site.web.api et sports.core.api répondent 403 aux Workers, mesuré le 17/12/2026 ; avant ce correctif AUCUN relevé en direct ne passait) ; Worker Cloudflare (cron chaque minute) + D1 + FCM HTTP v1 ; API `POST /appareil`, `GET` / `PUT /reglages`, `DELETE /appareil`, `GET /sante` ; relève ESPN seulement les compétitions
ayant un abonné et un relevé dû (buts, rouges et buteurs lus dans les `details` du tableau ESPN), budget de 50 sous-requêtes compté, anti-doublon strict, équipes rapprochées par identifiant prouvé seulement (jamais par nom) ; `SLUG_ESPN` y est recopié (`src/slugs.js`, miroir testé).
Déploiement : `.github/workflows/serveur_notifs.yml` (secrets `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `FIREBASE_COMPTE_SERVICE`). Tests : `cd serveur-notifs && npm ci && npm test` (sans réseau), `npx wrangler deploy --dry-run`, `python tools/verifier_workflows.py`.
Modèle de réglages, rapprochement, limites gratuites : `docs/application_android.md` § Étape 3.
**Lien des notifications (17/12/2026)** : `data.lien` = `?c=<comp>&match=<match_id>` (résumés groupés : accueil / `?c=`) ; la page ouvre la feuille puis la fiche (`route` -> `ouvrirMatchLien`, `espn-<n>` = `ouvrirDirect`, `match` retiré de l'URL) et expose `window.ouvrirLien(url)` (sans rechargement). Android : plus de `loadUrl` (écrasé par le chargement de Capacitor) ; `LienEnAttente` + `Notifs.lienEnAttente()` + `evaluateJavascript`, repli `loadUrl`. Essai : `node tools/test_lien_match_ui.js <url>`.
**Étape 3b (notifications côté appli, 15/12/2026)** : plugin natif `Notifs` (`notifs/`, `FirebaseMessagingService` à nous + BOM Firebase 34.4.0 ; les requêtes au Worker sont faites par le natif, secret d'appareil en SharedPreferences privées) et bloc
`// ===== NOTIFICATIONS APPLI : début / fin =====` d'`index.html` (entrée « Notifications » du menu latéral, § Socle commun ; feuille `#notif-modal`, actif seulement dans l'appli ; `comps` déduits des fiches, jamais devinés). Essai : `node tools/test_android_notifs.js <url>` ; icône : `python android-app/outils/icone_notification.py`.

**Notifications v2 : règles et niveaux (16/12/2026, retour du propriétaire : « suivre en détail certains matchs, être prévenu seulement des résultats pour d'autres »)** : réglages `version: 2` = `regles[]` (cible + `niveau` `detail` / `score_final` / `resume` / `aucune`, `evenements` choisis PAR règle détaillée parmi les 7) + `silence`.
Cibles : `equipe` / `joueur` (id ESPN + `comps`, comme avant), `competition` (`comp`, `phase` `toutes` | `finale` = matchs `st: "knockout"`), `francais_continental`, `equipe_france` ; une cible une seule fois, un joueur = `detail` | `aucune` (buts, rouges). Le serveur accepte aussi la v1 et la MIGRE (`reglages.migrerV1`, à la lecture et à l'écriture ; il ne renvoie que du v2 ; plafond 64 Ko, `Logique.kt` en version 2).
Priorité (`decision.js`) : pour un match, niveau le plus détaillé des règles qui le touchent (Détaillé > Score final > Résumé), événements = union des règles Détaillé ; au niveau Résumé seul l'événement « fin » est retenu, et un match notifié à un niveau supérieur n'entre PAS dans le résumé
(ex. « LDC en Résumé » + « clubs français en Détaillé » = LDC hors Français en résumé). **Résumé groupé** : table D1 `resume_attente` (clé appareil / comp / match = anti-doublon, migration `0002_niveaux_resumes.sql`, aussi `matchs_suivis.phase / dom_fr / ext_fr / sel`) ; envoi d'UNE notification « Nouveaux résultats · Ligue des champions (9), Ligue 1 (2) »
(`messages.composerResume`, corps = scores, lien = accueil ou `?c=<comp>` si une seule) quand plus aucun match Résumé de l'appareil n'est en cours ni ne commence dans 20 min (au plus tard 3 h après le premier retenu) ; heures calmes : envoyé à leur fin ; canal Android `resumes_resultats` « Résumés de résultats » (importance basse, `data.type == "resume"`).
Budget : cadence de relevé par niveau (`PAS_RELEVE` : détaillé 1 min, score final 2, résumé 5 ; la plus fine des abonnés d'une compétition ; un nouvel abonné détaillé n'accélère qu'au relevé suivant, 5 min au plus) ; limite de 45 sous-requêtes inchangée (testée avec 100 appareils). **Agenda v2** (`src/agenda.js`, contrat `st` par match, `fr` / `sel` par équipe, publié par un autre agent ; marche avec et sans) : lu une fois toutes les 30 min
**Résultats différés par l'agenda** (`src/agenda.js` `chargerAgenda` / `niveauAgenda`, `cron.traiterAgenda`, `reglages.regleAgenda` / `cibleEnDirect`, `slugs.COMPS_AGENDA` = `COMPS_DIFFERES` d'index.html) : compétitions lues sur FotMob / hors ESPN (fl3, cze, pol, sui, cyp, egy, mar, alg, tun, kor, uae, qat, ofcpl, nzl, ofccl, ofcn), équipes `fm-<n>` et clubs « UEFA seuls » (id UEFA numérique) suivables en Score final / Résumé SEULEMENT, via les matchs de l'agenda passés à `s: "F"` avec scores (rapprochement par `i[]` prouvés, jamais le nom ; délai 30 à 60 min, dit dans l'écran) ; `detail` sur une telle cible est abaissé à `score_final` avec `avertissements` (PUT /reglages), un `detail` qui coche `fin` vaut `score_final` côté agenda ; anti-doublon : clés D1 de la voie ESPN (`<comp>:<id ESPN `e`>:fin`, `resume_attente`) + fin déjà décidée dans `matchs_suivis` + `vus` de l'agenda ; premier relevé, match fini depuis > 6 h ou avant le dernier réglage de l'appareil (-4 h) : aucune notification ; pseudo-abonnement `agenda` dans `abonnements_comp` ; relevé 30 min, 8 min si un match suivi est en cours. Tests : `npm test` (`test/agenda_resultats.test.js`), `node tools/test_android_notifs.js`.
SEULEMENT si une règle en a besoin (phase finale, Français, équipe de France), match retrouvé par `<comp>:<id ESPN>` (jamais par nom) ; sans agenda, phase par `season.slug` ESPN (table prudente : phase inconnue = la règle « phase finale » ne se déclenche pas) et Français par la référence existante. L'agenda enrichit les matchs ESPN, il n'est pas une source de remplacement.
Interface (bloc NOTIFICATIONS d'`index.html`) : section « Suggestions » (6 réglages en un toucher : équipes favorites -> Détaillé, clubs français à l'international -> Détaillé, Équipe de France (toutes compétitions) -> Détaillé, championnats majeurs `ligues.PRINCIPAUX` -> Résumé, Ligue des champions -> Résumé, Europa + Conférence à partir de la phase finale -> Résumé), section « Mes règles » (sélecteur segmenté de niveau, dépliage : événements, phase, favoris concernés ;
**Cibles internationales (17/12/2026)** : `francais_continental` (clé inchangée, libellé « Clubs français à l'international ») = TOUTES les compétitions de la famille « clubs » (`slugs.CLUBS_INTERNATIONAUX` : coupes d'Europe, `cdmc`, `ci`, CONCACAF / CAF / CONMEBOL / AFC), `equipe_france` = toutes les compétitions de sélections (`SELECTIONS`) ; une équipe ou un joueur suivi est relevé en plus dans toutes les compétitions internationales (`reglages.compsEquipe`) ; les compétitions d'un appareil sont DÉRIVÉES de ses réglages à chaque lecture (`stockage.lireAbonnes`, plus lues dans `abonnements_comp`) : un élargissement s'applique aux réglages déjà enregistrés. Cause du 16/12 (PSG - Sundowns en CI, score final seul) : un favori seul n'était relevé que dans les compétitions de sa fiche (jamais `ci` / `cdmc`) et le résultat ne venait que de l'agenda différé. Éliminatoires et amicaux : aucun slug ESPN dans `SLUG_ESPN`, donc non suivis.
« Ajouter une règle » : cibles spéciales, favoris, recherche de compétition) ; groupes dynamiques `g:equipes` / `g:joueurs` / `g:competitions` développés à l'envoi (un nouveau favori est suivi tout de suite, `exclus` conservé), cibles non suivables grisées avec la raison ; anciennes préférences `notifs-prefs` migrées au premier affichage.
Limites : le serveur doit être déployé AVEC la page (un ancien serveur refuse la version 2) ; lignes D1 v1 migrées à la volée, pas par SQL ; réception push non essayée sur appareil. Essai : `node tools/test_android_notifs.js <url> <dossier>` (règles, migration, JSON validé par `reglages.js`), `cd serveur-notifs && npm test` (75 tests).

**Alertes de transferts des favoris (22/12/2026, demande du propriétaire)** : `alertes_transferts.py` (`--test`, fixture `tools/fixtures/transferts_fotmob/ligue_fl1.json`) lit `https://www.fotmob.com/leagues/<id>/transfers/x` (100 derniers mouvements ANNONCÉS d'un championnat, ni rumeurs ni prolongations ; ~45 pages, ~2 min)
-> donnees-football `championnats/transferts/alertes.json` (mouvements vus depuis 48 h : `ids` PROUVÉS des clubs et du joueur, `e` = date d'effet, `m` seulement si publié), `recents.json` (10 jours, ajoutés en tête de la page Transferts par `trAjouterRecents`) et `alertes_vus.json` (mémoire : premier relevé d'un championnat = rien d'annoncé ; mouvement annoncé depuis plus de 7 jours = noté, pas annoncé).
Workflow `transferts_recents.yml` (donnees-football) lancé par `veille_ligues.passage_transferts` : 60 min en mercato, 30 min les derniers jours, sinon 6 h (`delai_min`, fenêtres `MERCATOS` / `FINS`). Serveur : champ FACULTATIF `transferts: {equipes[], joueurs[]}` du document v2 (identifiants de fiche), `src/transferts.js` lit `alertes.json` toutes les 10 min, compare des identifiants (jamais un nom),
clé d'envoi `transfert:<id>` = une seule fois par appareil, silence = reporté à la fin, plus de 4 d'un coup = une notification groupée, mouvement vu plus de 2 h avant le dernier réglage = rien, lien `?p=transferts&club=<fiche>`, canal Android `evenements_match` (aucun nouvel APK). Page : section « Transferts » des réglages (`prefs.transferts {eq, jo}`, suivie par le compte), `ciblesTransferts`.

**Alertes cyclisme (23/12/2026, sans écran)** : `src/velo.js` (modèle de `transferts.js`) lit `data/evenements.json` de courses-cyclistes (`VELO_URL`) ; champ facultatif `velo` des réglages v2 et `favoris.velo` du compte, ABSENT = conservé (`ecrireReglages`, PUT du compte), effacé par `{regles: []}` ; détail : `docs/application_android.md` § Alertes cyclisme.

**Alertes de panne des collectes (25/12/2026)** : réglage v2 facultatif `pannes: true` (absent = coupé, section « Technique » de l'écran Notifications) ; `serveur-notifs/src/pannes.js` lit avec `GITHUB_JETON` les passages en échec des 4 dépôts (après les matchs et `declencheur.js`), relit le programme avant d'annoncer, alerte aussi sur jeton refusé ou battement resté arrêté. Règles : `docs/application_android.md` § Alertes de panne. Tests : `npm test` (`test/pannes.test.js`).

**Étape 4 : connexion Google et synchronisation (16/12/2026, `docs/application_android.md` § Étape 4)** : favoris (compétitions, équipes, joueurs, avec leur ordre), règles de notification de la page, réglages de notification v2 et états d'affichage suivent le compte Google sur tous les téléphones. Natif : plugin `Compte` (`compte/`,
Credential Manager + `googleid` « Se connecter avec Google », `serverClientId` = client Web du projet Firebase, puis Firebase Auth `signInWithCredential` ; la page ne voit jamais le jeton, le natif fait les requêtes, routes en liste blanche `LogiqueCompte.routeAutorisee`). Serveur : `src/jeton_firebase.js` (JWT RS256 vérifié par WebCrypto avec le JWKS de Google mis en cache selon Cache-Control ;
iss / aud = projet, exp, iat, sub) et `src/compte.js` (table D1 `comptes` : uid + e-mail + données, migration `0003`) ; routes `GET|PUT /compte/donnees` (Bearer ; 409 si plus ancien : dernier écrit gagne par `maj`), `POST /compte/lier` (`Authorization: Appareil` + `X-Jeton-Compte: Bearer`), `POST /compte/delier` (Appareil seul), `DELETE /compte` ;
un PUT du compte avec `reglages` met à jour TOUS les appareils liés (`compte_uid`, 10 au plus). Page : bloc `// ===== COMPTE GOOGLE : début / fin =====` (entrée « Compte » du menu latéral, feuille « Compte », fusion « Fusionner » / « Garder celles du compte » à la première connexion, envoi différé ~2 s, état local `compte-sync` = file d'attente hors connexion,
relecture à l'ouverture) ; points d'accès du bloc NOTIFICATIONS : `ntfDocReglages`, `ntfRelirePrefs`, rappel `compteApresNotifs`. Essais : `npm test` (compte : 96 tests au total), `./gradlew assembleDebug testDebugUnitTest`, `node tools/test_android_compte.js <url> <dossier>`. **Actions de console requises** (fournisseur Google dans Firebase Auth, écran de consentement OAuth, clients OAuth du `google-services.json`) : liste dans la doc. Non vérifié : connexion réelle sur appareil.

**Cyclisme (étape 5)** : section « Cyclisme » du même écran (`prefs.velo` = `{profil, courses, coureurs}`, null = jamais réglé : champ `velo` non envoyé ; tout coupé = `velo: {regles: []}` ; « Les Français » proposé, rien sans un toucher). « Mes courses » / « Mes coureurs » développés à l'envoi d'après `velo-favoris-courses` / `velo-favoris-coureurs` (page Cyclisme, mêmes motifs d'identifiant que le serveur) ;
la page Cyclisme n'envoie rien elle-même : au retour ici, `renvoyerVelo` (réglages) et `tirer` (compte) reprennent les changements. Compte : `favoris.velo` = identifiants, rapprochés à trois (base = dernière synchronisation) ; un appareil qui ne connaît pas une entrée tire son nom de l'identifiant, sans drapeau.

## Fiche joueur : logos, liens et sélections (déc. 2026)

Logo ou lien de club SEULEMENT sur identifiant prouvé (`pjClubHtml`, `logoFiche`) : fiche (index), élément Wikidata d'une ligne de carrière = `qid` de l'index des fiches (`ficheDeQid` ; `qid` désormais publié dans `championnats/clubs/index.json` et `selections/index.json`, repli `palm.fiches` / fiche de nation du joueur tant que non régénéré), identifiant Transfermarkt rapproché par `clubs.json` (`tmFicheMap`) ou écusson de l'id de la ligne ; jamais le nom. En-tête et Aperçu : logo + club cliquable (`pjClubIdent`).
Carrière > Transferts : deux lignes par transfert (départ / → arrivée). Sélections (`pjSelectionsHtml`) : une liste fusionnant la carrière Wikidata et les matchs collectés (`selParse` : libellé reconnu en entier, « Brésil U23 » sans lien vers l'équipe A) ; nationalités en français par ICU (`nationFr`).
Non fait : logo de compétition des saisons Transfermarkt (aucun identifiant de compétition publié). Essai : `node tools/test_fiche_joueur_ui.js <url> <dossier> donnees/`.

## Suivi en direct (`index.html`, bloc `EN DIRECT`, 26/11/2026)

La page interroge ELLE-MÊME ESPN pendant les matchs (aucun serveur, aucun workflow ; GitHub Actions serait trop lent : 2 à 5 min par
mise à jour) : `site.web.api.espn.com/.../<slug>/scoreboard?dates=AAAAMMJJ` (jour de Paris) et `.../summary?event=<id>` ; en-tête CORS
« * ». **Ne pas utiliser `site.api.espn.com`** dans la page : il répond « Access Denied » à certains navigateurs (constaté le 26/11/2026).
`SLUG_ESPN` (coupes : `uefa.champions` / `uefa.europa` / `uefa.europa.conf` ; championnats : slugs de `ligues.py`) ; `directDemarrer` (appelé
par `afficherAccueil` et `renderCompetition`) : accueil = coupes + championnats majeurs, compétition = elle seule ; toutes les 60 s s'il y a un
match en cours ou à moins de 20 min de son coup d'envoi, sinon 5 min, jamais page cachée. Bloc `#direct-section` (feuille de compétition ; l'ancien `#direct-accueil` a disparu le 11/12/2026, l'onglet Matchs lit `directEtat.listes` / `directEtat.pret` via `mjMajDirect`) : matchs
en cours + terminés depuis moins de 165 min après le coup d'envoi (`directVisible`), « Terminé · provisoire ». Pastilles (`marquerDirect`, `directEtat.live` = matchs en cours par compétition) : « En direct · N » sur les lignes de la page Compétitions (`.menu-ligne[data-k]`) ; l'accueil et la page Compétitions interrogent toutes les compétitions, une feuille ouverte la sienne seule, mais le bloc détaillé reste coupes + majeurs / compétition affichée. `ouvrirDirect(k, id)` :
`directVersMatch` convertit le résumé ESPN au format des fiches (déroulé depuis `keyEvents` : buts / penalty / csc, cartons, remplacements
[entrant, sortant] ; compos placées par `placerDirect` = port JS de `ligues.placer` ; `stats.all` depuis `boxscore` via `STATS_DIRECT`) et
l'ouvre dans `openMatchModal` ; rafraîchie toutes les 30 s tant qu'elle est ouverte (rendu refait seulement si quelque chose a changé, défilement
gardé). `m.direct` : bandeau « En direct (ESPN) · provisoire », momentum en direct (voir plus bas), pas de note ni de résumé (calculés après le match par la collecte
habituelle, qui remplace tout). Rien n'est enregistré.
**Momentum en direct (étape 2, livrée le 11/12/2026)** : `m.direct` affiche maintenant le graphique de la fiche (`momentumHtml` / `bindMomentum` inchangés ; info-bulle
« provisoire, calculé en direct sur les actions ESPN (Opta), recalculé après le match »). Bloc `// ===== MOMENTUM : début / fin =====` d'`index.html` = port JS FIDÈLE de
`uefa.compute_momentum` et de la conversion des actions Opta de `ligues.lire_actions` (`TYPES`, BOX_ENTRY, faute -> coup franc adverse, « Own Goal » = équipe bénéficiaire, SAVE
crédité à l'adversaire, arrondi `round` de Python) ; **toute modification des deux côtés** : `python tools/test_momentum_parite.py` compare actions et points (écart 0 mesuré sur 10 cas :
match complet, 60 % et 25 % du flux, prolongation, équipes inversées) et vérifie que `FLUX_REDUIT_CLES` (JS) = `ligues.flux_reduit`. **Source des actions** : le résumé
(`site.web.api.espn.com`) n'en donne que ~100 (`commentary`) ; les ~1 400 actions Opta ne viennent que de l'API core `sports.core.api.espn.com/v2/sports/soccer/leagues/<slug>/events/<id>/competitions/<id>/plays`
(`ESPN_CORE`), dont l'en-tête CORS « access-control-allow-origin: * » a été vérifié le 11/12/2026 (même flux pour les coupes d'Europe : 1 398 actions sur Arsenal-Real Madrid).
Le CDN la met en cache ~5 min : paramètre `t` (change toutes les 30 s). `playsDirect` : 1er appel `limit=1000` (~2 Mo), puis seulement la fin (pages de 100 avec recouvrement, `id` de l'action = clé),
relecture complète toutes les 10 actualisations ; erreur = graphique précédent gardé. `momentumTronquer` retire les minutes pas encore jouées (le calcul de Python remplit toute la mi-temps) ;
les dernières minutes, lissées sur moins d'actions, peuvent bouger. **Flux réduit** : `FLUX_REDUIT_CLES` (fl2, bel, tur, aut, gre, nor) = message explicite sans appel core ; ailleurs `momentumFluxReduit` (match
terminé : < 500 actions ; en cours : plus de 20 min jouées et < 3 actions par minute). Pas de stats par mi-temps ni de note en direct (inchangé). Fixtures : `tools/fixtures_momentum.py`.

## Programme des matchs à venir (menu des journées, 26/11/2026)

Le menu des journées / tours de chaque compétition montre aussi les journées À VENIR (groupe « À venir » en tête, la plus lointaine
en haut, la prochaine juste au-dessus de la dernière jouée, pastille « à venir ») ; choisir l'une d'elles affiche la section « Programme » (date, heure de Paris, stade, statut « Reporté »)
et le classement actuel, sans focus ni résultats. Une journée en partie jouée garde ses résultats et ajoute « À venir dans cette journée ».
- **Coupes** : `clubs/programme.json` `{source: "UEFA", maj, competitions: {ucl: [match]}}` écrit par `clubs.mettre_a_jour`
  (`programme_coupes`, listes de saison UEFA déjà lues : chaque passage de soirée via `apres_soiree` + `clubs.yml`) ; `tour` =
  `historique.tour_court` (même sigle que `soirees/index.json` : la journée à venir rejoint le bon tour une fois jouée) ;
  placeholders de tirage (`isPlaceHolder`) marqués `a_determiner`. Les affiches à élimination directe n'existent qu'après le tirage.
- **Championnats** : `championnats/<ligue>/<saison>/programme.json` (donnees-football) `{ligue, source: "ESPN", maj, matchs}` écrit par
  `run_ligues.journees_saison` (une fois par jour, même lecture du calendrier ESPN `ligues.saison`, qui garde désormais `equipes` et
  `stade`) via `ligues.programme` ; journée = `journees.json` (Wikipédia, ou déduite du calendrier pour por / ned / bel / gre, `journees_ordre.py`) : sans journée, regroupement par semaine
  (« Semaine du … », id `sem-<lundi>`).
- Match = `{id, debut (UTC), date, tour | journee, stage, home_team, away_team (schéma des équipes des matchs), statut, stade, ville}`.
  Exclus : terminés, annulés, coup d'envoi passé de plus de 3 h (fichier) / 150 min (page, `progVisibles`) ; reportés gardés.
- Page : `ajouterAvenir(k, matchs)` (fin de `buildTours` / `buildToursLigue`), `t.futur` / `t.avenir`, `loadTour` d'un tour futur = classement
  du dernier tour joué, `renderProgramme` (`#prog-section`), `#results-section` masquée pour un tour futur ; URL `?c=uel&tour=j6`.

## Socle commun multi-sport (`commun/v1/`, 23/12/2026)

OmniScore = une page par sport (foot ici, vélo dans courses-cyclistes), même origine, sans étape de build. `commun/v1/commun.css` + `commun.js` (script classique, `window.Commun`, aucune dépendance) fournissent le **registre `Commun.SPORTS`** et le **menu latéral** (bouton ☰ à gauche de l'en-tête) ; le vélo les charge en `../coupes-europe/commun/v1/`. Contrat complet en tête de `commun.js`. Classes `cm-`, jetons `--cm-…` (valeurs du foot) ; rien de propre à un sport hors du registre.
- `Commun.menu({sport, bouton, base, entrees})` rend `true` si le menu est en place ; `entrees()` (recalculées à chaque ouverture) = `{id, nom, picto, action, pastille?, libelle?}`. `Commun.ouvrirMenu()` / `fermerMenu()` / `menuOuvert()`.
- Fermeture : voile, ✕, Échap, glissement vers la gauche, retour ; pas d'ouverture depuis le bord (geste retour d'Android).
- **Retour (bouton d'Android)** : l'appli fait `webView.goBack()` puis se ferme : TOUT ce qui s'ouvre doit avoir une entrée d'historique (`CloseWatcher` n'est jamais appelé). `Commun.retour.garder(fermer)` -> `liberer()` : une entrée par niveau (`history.state.cmGarde`), popstate intercepté en capture ; `pret()` avant un `pushState` qui suit des fermetures, `reculer()` au lieu de `history.back()`. Le menu l'utilise d'office ; la page foot l'applique à toutes les `SHEET_IDS` (bloc `RETOUR` : observateur de la classe `open`, la compétition ouverte par `entrer()` garde sa propre entrée `feuille`). Tout `replaceState` doit repasser `history.state`. Essai : `tools/test_retour_ui.js`.
- **Résilience** : le ☰ est `hidden` dans le HTML à côté d'un lien simple (`#lien-sport`) ; socle en 404 = lien visible, et dans l'appli la cloche et le bouton compte restent dans l'en-tête. Menu en place = ils sont des entrées du menu (`window.menuEntrees.compte / notifs`) et quittent l'en-tête. Le tirage vers le bas et `ouvrirLien` tiennent compte du menu.
- **Ajouter un sport** : une ligne dans `SPORTS` (`id, nom, url` du dossier publié, `couleur`, `picto` SVG au trait 24 px), puis la page du sport charge le socle et appelle `Commun.menu`.
- **Version** : ajout compatible = modifier v1 ; toute rupture de l'interface (noms, signature, classes utilisées par les pages) = nouveau dossier `commun/v2/`, v1 conservé (pages en cache ou pas encore migrées).
- **Composants (étape 3, 23/12/2026)** : `Commun.feuille` / `.feuilles` (tiroirs empilables, gestes de `attachSheetDrag`), `.glisserOnglets` / `.animerOnglet`, `.tirer`, `.message`, `.favoris` ; portage des composants du foot, seuils compris (contrat en tête de `commun.js`). Chaque feuille a son entrée de retour (option `retour: false` si la page gère elle-même l'historique). Le foot garde son propre code : un seuil changé dans `index.html` se reporte dans le socle, et inversement.
  `--cm-composants` (CSS) garde contre une ancienne feuille de style en cache ; essai : `node tools/test_commun_ui.js <url> <dossier>` (page d'essai interceptée, vrais `TouchEvent`).

## Actualisation (bloc `ACTUALISATION` d'`index.html`, 22/12/2026)

**Cache des JSON (23/12/2026)** : `fetchJsonBrut` demande en `cache: 'no-cache'` (requête conditionnelle : 304 si inchangé ; un CDN peut répondre avec une copie de 10 min au plus). Pendant les 10 min qui suivent une actualisation demandée (gardé dans `sessionStorage` `actu-frais`), `?t=` unique + `no-store` : toujours la dernière version. `photos.json` est chargé après le premier affichage.
`actualiser({source})` recharge les DONNÉES sans recharger la page : tirage vers le bas d'une page principale (scrollY 0, aucune feuille, 70 px, jamais sur champ / élément défilé / `data-noswipe` / balayage horizontal), bouton ↻ des feuilles match / club / nation / joueur / compétition (onglet, défilement et empilement conservés ; pas sur tours, notifications, compte), badge « MàJ » (bouton), retour dans l'appli après 10 min cachée (silencieux, différé pendant une saisie).
Un seul passage à la fois ; UNE table des caches en mémoire `actuTable()` : tout nouveau cache doit y figurer. Ordre : contrôle du réseau AVANT de vider (panne = rien ne change, toast « Actualisation impossible ») ; caches vidés avec copie rétablie au moindre échec ; index rechargés, page de fond puis feuilles redessinées ; `directDemarrer()` relancé. Photos rechargées seulement si la vue les utilise. `overscroll-behavior-y: contain` (pas de tirage natif en plus).
Nouvelle version de la page : HEAD sur index.html (ETag, sinon Last-Modified) comparé à la signature du chargement ; `location.reload()` seulement sans feuille ni saisie, au plus une fois par 10 min (`sessionStorage`). Essai : `node tools/test_actualisation_ui.js <url> <dossier> donnees/`.

## Navigation : barre du bas, page Compétitions et feuille de compétition (11/12/2026)

Demande du propriétaire : menu inférieur identique à celui du dashboard des courses cyclistes (les deux seront réunis dans une même app), menu latéral supprimé.
- **Barre du bas** `<nav class="bnav" id="bnav">` : copie du `.bnav` de courses-cyclistes (fixe, grille 4 colonnes, `--bnav-h` 58 px + `safe-area-inset-bottom`, icônes SVG 24 px trait 1,9, libellé 0,68 rem 600 ;
  jetons `--nav-bg` / `--nav-line` / `--nav-tx` / `--nav-accent` définis sur `:root`), visible à toutes les largeurs, 4 entrées : Matchs (`./`), Compétitions (`?p=competitions`), Équipes (`?p=equipes`),
  Joueurs (`?p=joueurs`) ; Équipes : § Page Équipes ; Joueurs : § Page Joueurs. `body` a un `padding-bottom` qui dégage la barre ; les feuilles (match, club, joueur, tours, compétition) passent AU-DESSUS.
  `vue` = vue de fond (`accueil` / `competitions` / `equipes` / `joueurs`), `afficherVue`, `majBarre`, `navBas`, `allerPage` (pushState `{nav:1}`). Onglet actif = celui de la VUE DE FOND (une compétition ouverte depuis Compétitions garde Compétitions actif).
- **Matchs** = vue par jour (§ Onglet Matchs : navigation par jour, 11/12/2026) ; l'ancien accueil (en direct, derniers résultats, prochains matchs) n'existe plus.
- **Page Compétitions** (`afficherCompetitions`, `renderCompetitions` ; réorganisée le 15/12/2026, demande du propriétaire « menus et sous-menus déroulants ») : sections repliables par confédération (`compSectionHtml`, `aria-expanded`, état dans
  `localStorage` `competitions-sections-ouvertes`, try/catch) : Favoris (seulement s'il y en a), Mondial (cdm, cdmc, ci), Europe (UEFA, ouverte), CONMEBOL, CONCACAF, CAF, AFC, OFC (repliées). Dans un continent (`groupesContinent`) :
  sous-menu « Compétitions continentales » (clubs puis sélections, ouvert par défaut), puis UN SOUS-MENU PAR PAYS qui a au moins deux compétitions suivies (`compSousMenuHtml`, drapeau + nombre, état mémorisé sous la clé
  `g:<id>` du même stockage, `compGrpBascule` ; ordre interne de `PAR_PAYS` : championnat, 2e division, coupe, supercoupe), puis les pays à une seule compétition sous un intertitre (« Autres championnats » en Europe,
  « Championnats nationaux » ailleurs). Europe : France en tête (son sous-menu ouvert par défaut), puis les pays par coefficient UEFA (`ordreChampionnats` : rang lu dans `clubs/coefficients_pays.json`, `chargerCoefficients`,
  utilisé seulement si les 12 pays de `PAYS_UEFA` y figurent, sinon repli `RANG_UEFA_REPLI` relevé le 11/12/2026) ; info-bulle `infoChampionnats`. Toute nouvelle compétition nationale : `PAR_PAYS` (Europe) ou la liste
  nationale de son continent dans `renderCompetitions`, et `DRAPEAU_LIGUE` (procédure : `docs/ajouter_competition.md`). Ligne (`compLigneHtml`) = drapeau / logo (masqué dans un sous-menu de pays), nom, sous-titre (`menuSousTitre` : tour + dates), pastille « En direct · N »
  (`marquerDirect`, `.menu-ligne[data-k]`) et, à droite, étoile (`.star`, 44 px, `aria-pressed`, SVG vide / pleine jaune) ; toucher la ligne ouvre la compétition (`competitionAller`), l'étoile ne navigue pas.
  **Favoris** : `localStorage` `favoris-competitions` (tableau ordonné de clés, valeurs inconnues et doublons ignorés, try/catch : `lireFavoris` / `ecrireFavoris` / `favBascule`) ; « Réorganiser » (en-tête de Favoris, si >= 2) passe en mode
  édition : boutons ↑ / ↓ (44 px, désactivés aux extrémités, `aria-label` explicites), « Terminé », ordre enregistré à chaque déplacement, focus gardé (`favEditer`, `favDeplacer`). Recherche : sous-menus sans ligne visible masqués,
  les autres ouverts pendant la recherche sans changer leur état mémorisé.
- **Feuille de compétition** (les onglets de compétitions ont disparu : plus de `#tabs-bar`, de `#pays-pop`, de glissement horizontal entre compétitions) : `#comp-modal` / `#comp-sheet`, pleine hauteur comme les autres feuilles
  (`attachSheetDrag`, poignée, fond, ✕, Échap = `closeTopSheet`, `bringToFront`, `syncBodyLock`, dans `SHEET_IDS`), en-tête = drapeau / logo + nom complet (`nomCompetition`) ; `#comp-view` (5 onglets : voir § Fiche de compétition) vit dans `#comp-body`. Ouverte depuis Compétitions ou depuis l'accueil (« Voir tout ») : `entrer(k, tour)` (pushState `{feuille:1}`) ; fermée par ✕ / glissement /
  Échap / retour arrière (`closeComp` : `history.back()` si l'entrée est la nôtre, sinon URL de la vue de fond ; `fermerFeuilleComp`) ; la vue de fond et son défilement sont conservés. `?c=…` / `?soiree=` restent partageables : ouverture
  directe = page Compétitions + feuille par-dessus (`route`). Les feuilles match / club / joueur / tours ouvertes depuis la feuille passent au-dessus et la fermeture de l'une ne ferme pas l'autre.
- **Essai** : `node tools/test_navigation_ui.js <url> <dossier> [donnees/] [url du cyclisme]` (Playwright 390 x 844 tactile : barre, comparaison de mesures avec celle du cyclisme, page Compétitions, favoris, ordre, feuille, retour arrière,
  stockage corrompu ; serveur `python tools/serveur_essai.py 8801 [cache]` + éventuellement `python -m http.server 8802` dans courses-cyclistes avec `?data=tools/fixtures/data`).

**Page Équipes** (`afficherEquipes`, bloc `PAGE ÉQUIPES`, 12/12/2026) : toutes les équipes qui ont une fiche (index des clubs UEFA + championnats + clubs du monde, `clubIndex` ; sélections, `nationIdx`),
un club des deux mondes une seule fois (ligne ESPN ; nom ESPN réduit à un sigle, « PSG » = nom officiel UEFA ; tous les noms servent à la recherche). Menus `<details class="eq-d">` imbriqués : continent (= confédération : `confederation`
de l'index des sélections, écrit par `fiches_internationales.py` d'après Wikidata ; à défaut les compétitions jouées par la sélection ou par les clubs du pays, `CONF_COMP` ; inconnue = « Autres ») -> « Sélections nationales » + un
menu par pays (Europe : ordre du coefficient UEFA, sinon alphabétique) -> un menu par championnat suivi (ordre de la page Compétitions) + « Autres clubs ». État des menus : `localStorage` `equipes-menus-ouverts`. Recherche
`#eq-rech` (mots en début de mot : nom, noms courts, pays, championnat ; liste plate, 80 lignes au plus). Favoris `favoris-equipes` (clés `c:<id>` / `n:<code>`, section repliable en tête, « Réorganiser » ↑ ↓ comme les compétitions).
Une ligne ouvre `openClub` / `openNation`.
Présentation (demande du 12/12/2026, modèle Sofascore) : chaque continent a une couleur (`CONT_STYLE` : bordure gauche, dégradé, liseré des lignes et des sous-menus) et un globe
`img/continents/<europe|amerique-sud|amerique-nord|afrique|asie|oceanie|monde>.svg` (projection orthographique, continent en vert, dessinée pour le projet d'après Natural Earth 1:110m,
domaine public ; Russie en gris sur le globe de l'Europe).

**Onglet Classements de la page Équipes** (demande du 13/12/2026, bloc `CLASSEMENTS` d'`index.html`, `classements_mondiaux.py`) : barre « Équipes | Classements » (`eqSegHtml`, `eqVue`, URL `?p=equipes&vue=classements&cl=<id>` ; onglets soulignés comme les feuilles, glissement gauche / droite par `attachTabSwipe` sur `#page-aux`, `eqChoisirVue(v, slide)`),
types « Sélections | Pays | Clubs », puis une pastille par confédération (couleur et globe de `CONT_STYLE`) quand un type a plusieurs classements ; tableau rang / évolution / nom (fiche de club ou de nation si elle existe) / points de la saison / points,
50 lignes puis « Afficher tout », filtre. `CLASSEMENTS` = liste des classements et de leurs fichiers ; un fichier absent = classement masqué. Données publiées TELLES QUELLES (rangs, points, évolutions de la source) :
FIFA = `clubs/classements/fifa.json` (API FIFA, accord du 26/11/2026 : `fifarankings/rankingschedules/all` -> dernière publication APPROUVÉE -> `fifarankings/rankings/rankingsbyschedule` ; l'ancienne route `api/v3/rankings` est figée en juillet 2026),
coefficients UEFA des clubs = `clubs/classements/uefa_clubs.json` (`coefficientType=MEN_CLUB`), des pays = `clubs/coefficients_pays.json` (+ `tendance`, `saison_points`, `equipes` [en lice, engagés], `drapeau`). AFC (accord total) = `afc_pays.json` / `afc_clubs.json` (`api.the-afc.com/sportdb-connector/api/v1/rankings?type=menNation|menClub&season=202627`, la route `v2/sportsData/rankings` de la page répond toujours vide ; associations = points pondérés sur plusieurs saisons, clubs = points de la saison ; id `afc-<id Opta>` lu dans l'URL du logo, logos non repris : bloqués par les navigateurs (ORB) ; `rankDiff` non affiché, sens non vérifié). CONCACAF (accord) = `concacaf_clubs.json` / `concacaf_ligues.json` : tableaux HTML du prestataire de la CONCACAF intégrés à concacaf.com/rankings (`hypercube.nl/CCR/ranking.php?type=Club|League`, « As of » = publication ; pays anglais -> code FIFA par `PAYS_CONCACAF`, inconnu = sans code ; « +/- » = évolution des POINTS). CONMEBOL (accord) = `conmebol_clubs.json` : « Ranking de Clubes » publié seulement en PDF annuel (décembre, article `conmebol.com/noticias/ranking-de-clubes-conmebol-<année>/`, éditions année suivante / en cours / précédente cherchées) lu par `pdftotext -layout` (poppler-utils, installé par `classements.yml` ; absent = fichier précédent gardé), PDF relu seulement si son adresse change ; ligne gardée seulement si Total = Histórico + Performance, « S/R » comptés (`sans_rang`) jamais classés, pays espagnols -> code FIFA (`PAYS_CONMEBOL`) ; pas d'identifiant de club : rapprochement avec les fiches de club publiées (`internationales/fiches/clubs/index.json`, `relier_clubs`, refait à chaque passage ; décision du 13/12/2026 « rapprochements logiques ») = MÊME pays + noms concordants (`noms_concordent` : tous les mots distinctifs du nom le plus court retrouvés dans l'autre, égaux, préfixe de 4 lettres, abréviation « Ind. » / `ABREVIATIONS`, initiale « N Potosí » / sigle « LDU » ; au moins deux vrais mots concordants, jamais une abréviation seule) ; plusieurs candidats = identiques d'abord puis le plus de mots retrouvés ; une ligne et une fiche uniques (deux fiches du même club : celle d'ESPN) ; table MANUELLE prioritaire `alias_clubs_classements.json` (`nom|pays` -> id + preuve : Atlético Mineiro, Independiente Petrolero) ; `id` + `logo` (logo de la fiche) + `lien` (`nom` / `alias`) ; mesuré : 92 clubs reliés (90 + 2), 0 ambigu, 15 rapprochements non identiques contrôlés à la main ; fixture `tools/fixtures/classements/conmebol_2026.txt` (302 clubs mesurés). CAF, OFC : aucun classement public lisible. **Fraîcheur** : `classements.yml` (dispatch + cron de secours toutes les 6 h, groupe `classements`, `python classements_mondiaux.py --coefficients` puis `publier.sh --clubs`) est relancé toutes les heures par `.github/scripts/veille_classements.sh` (battement + `veille_secours.yml` ; rien si un passage est en file / en cours ou a démarré il y a moins de 60 min ; tests dans `tools/test_veille.sh`) ; chaque passage relit toutes les sources (~12 requêtes) et ne publie que les fichiers changés. Aussi écrits par `clubs.mettre_a_jour`
(chaque passage de soirée et `clubs.yml`), jamais bloquant, fichier précédent gardé si la réponse est illisible, tronquée (< 150 sélections, < 200 clubs) ou incohérente. Tests : `python classements_mondiaux.py --test`.

**Page Joueurs** (bloc `PAGE JOUEURS` d'`index.html`, `recherche_joueurs.py`, étape 1 du 13/12/2026 ; décisions du propriétaire : priorité aux Français, fil sur 7 jours glissants ;
ordre : recherche + favoris, puis fil « Les Français / équipe type de la semaine / en forme / classements de la saison », puis onglet des distinctions) : recherche `#j-rech` + section « Mes joueurs »
(`favoris-joueurs` = copies légères des entrées de l'index, ordre ↑ ↓ comme les équipes) ; étoile `#ps-star` dans l'en-tête de la fiche joueur (`favJFiche`, `favJDeFiche` : entrée retrouvée par un
identifiant commun, sinon bâtie depuis la fiche ouverte). **Index** donnees-football `championnats/recherche_joueurs/<lettre>.json` (une entrée sous la première lettre de CHAQUE mot du nom ; la page lit le
fichier du mot le plus long ; chaque mot saisi doit commencer un mot du nom ; tri : mots exacts, puis Français, puis nom ; 50 lignes) + `etat.json`, écrit par `recherche_joueurs.construire` en fin de
`fiches_ligues.construire` (toutes les 6 h au plus, jamais bloquant ; source incomplète = fichiers précédents gardés). Entrée `{n, c + p | i, ids, cn, d, po, fr, ph}` : joueurs des effectifs de championnat
(ESPN) et des fiches UEFA des coupes (club des deux mondes fusionné comme `fusionnerFiches`) + joueurs internationaux sans fiche de club (index des fiches internationales, naissances lues dans `joueurs/<NN>.json`).
Doublons fusionnés seulement par rapprochement logique (`REGLE` 2, demande du 13/12/2026 ; jamais deux naissances connues différentes, jamais deux nationalités différentes) : même identifiant ou `alias` ;
club commun + mot du nom ; même naissance au jour + tous les mots du nom le plus court dans l'autre, candidat unique (`fusion_naissance`) ; même fiche de club + nom identique, naissance inconnue d'un côté ou
décalée de 2 jours au plus (`fusion_meme_club`) ; nom identique (au moins deux mots) + club commun (identifiant, ou noms de club concordants : « Toluca » / « Toluca FC », sigles CONCACAF « LAF » / « LAFC »),
partenaire unique (`fusion_equipe`) ; nom identique + même nationalité (drapeau ; celui d'une sélection déduit de ses joueurs) et SEULEMENT deux joueurs de ce nom et de ce pays (`fusion_nationalite`).
`REGLE` 3 (13/12/2026, cas Benlahlou, prêté par Lyon à Montpellier, ESPN sans naissance ni nationalité) : nom identique porté par exactement deux entrées dont un mot de 4 lettres ou plus n'apparaît chez aucun autre joueur, rien de contradictoire (`fusion_nom_rare` ; un nom courant ne suffit jamais). Entrée gardée : club de championnat, puis club UEFA, puis fiche internationale avec naissance (`_rang`). Index d'une règle plus ancienne reconstruit sans attendre 6 h. Photo `ph` (décision du 15/12/2026, `REGLE` 4) : la photo CHOISIE par `photos.json` (ordre de couverture, cherchée par les ids de l'entrée ; `appliquer_photos`, photos construit juste avant, sinon dernier photos.json du dossier), à défaut n'importe quelle photo https de l'entrée (primaire UEFA / ESPN / CONCACAF ou Commons `wd.photo.url`) ; les sources et crédits sont dans la fiche joueur. Même règle dans le fil (`fil_joueurs._entree`). Ouverture : `joueurOuvrir`
(fiche internationale, sinon `loadClub` + `openPlayerFromClub`, sinon effectif du club). Mesuré le 13/12/2026 : 18 243 joueurs (909 français), 27 fichiers, 4,1 Mo bruts (« m » : 430 Ko, 110 Ko gzip) ;
avec la règle 3, 17 924 joueurs, ~230 noms en double restants (homonymes aux naissances différentes, ou rien ne prouve que c'est le même joueur). Tests : `python recherche_joueurs.py --test` ; essai réel : `python recherche_joueurs.py --donnees DIR --forcer --coupes .`.
**Fil de l'onglet Joueurs** (étape 2, 13/12/2026 ; `fil_joueurs.py`, appelé en fin de `fiches_ligues.construire` après l'index de recherche, jamais bloquant ; index de recherche réduit (< 1 000 ids) = fil précédent gardé) :
donnees-football `championnats/fil_joueurs/fil.json` {du, au (7 derniers jours glissants, heure de Paris), saison_du, francais [{k, matchs[]}] (TOUS les Français qui ont joué, triés par meilleure note du match, puis buts + passes,
puis nom), equipe / equipe_fr (équipes types de la semaine : `stats_competition.equipe_type` sur la note MOYENNE de chaque joueur sur la période, candidats passés par `candidats=`), forme / jeunes (note moyenne sur 30 jours, >= 3 matchs
notés de 45 min ou plus ; jeunes = 21 ans ou moins), buteurs / passeurs (cumul de la saison EN COURS : saison de `championnats/saisons.json` pour chaque championnat, Norvège en année civile ; autres compétitions = matchs
depuis le 1er juillet d'une édition commencée depuis le 1er juillet, donc pas la Coupe du monde de juin-juillet ; compté match par match, buts du déroulé), joueurs {clé: entrée de l'index de recherche}, regles, saisons}
+ `derniers/<NN>.json` (NN = crc32(clé) mod 32 : 3 derniers matchs de chaque joueur qui a joué depuis 30 jours ; ligne « Dernier match » de « Mes joueurs »). Clé = celle de l'index (`c:<club>:<id>` / `i:<id>`), sinon `x:<id>`
(joueur absent de l'index : affiché, pas cliquable). Match compacté {d, c, m, adv, dom, mn, s, r V/N/D, n note, b buts, pd passes}. Fichiers réécrits seulement si le contenu change (hors `maj`). Mesuré le 13/12/2026 : 831 fichiers
de jour, 92 588 performances, 2,2 s ; fil.json 140 Ko, derniers 2,6 Mo ; 400 Français sur la semaine. Page (`filJAfficher`, `chargerFilJ`, `derniersDe`, `filEquipeHtml` = terrain `.et-pitch` de la fiche de compétition) :
sous « Mes joueurs » (ordre du 23/12/2026) : « Équipe type de la semaine », « Équipe type française de la semaine » (`equipe_fr` : mêmes règles sur les seuls joueurs de `francais` ; absente sans onze ou sans gardien), « Les Français · 7 derniers jours » (10 lignes puis « Voir plus »), « En forme » (30 jours, jeunes talents), « Saison » (buteurs, passeurs) ; toucher un joueur = `joueurOuvrir`. Dans toutes les listes de la page, drapeau accolé au NOM du joueur (`trFlagJ`) et logo du club devant l'équipe (`jEquipe` / `jLogo`, jamais par nom : fiche `c` de l'entrée ; `ci` = fiche du club du monde d'un joueur international, `recherche_joueurs.py` ; `lo` = logo de la feuille de match d'un club sans fiche, `fil_joueurs.py` ; Soulier d'or : `cid`, club des statistiques, `distinctions.py`). Sans logo : 149 clubs de coupes d'Afrique / d'Asie / d'Océanie, qu'ESPN ne fournit pas.
**Distinctions** (étape 3, 13/12/2026 ; `distinctions.py`, appelé avec l'encyclopédie par `fiches_ligues.construire`, jamais bloquant) : palmarès des trophées individuels lus dans le wikitexte des pages FR (`DISTINCTIONS` :
Ballon d'or, The Best, Kopa, Yachine, Gerd Müller, Golden Boy, Soulier d'or [groupe Mondial] ; joueur de l'année UEFA, joueur africain de l'année CAF [Continents] ; meilleur joueur, espoir, gardien UNFP [France]) ->
donnees-football `championnats/distinctions/<id>.json` {id, nom, groupe, source, page, url, licence, maj, info?, unite?, editions[{annee, saison?, laureats[{rang, nom, titre, d, club, valeur?, qid?, cle?}] | non_attribue}]}
+ `index.json` {distinctions[{id, nom, groupe, editions, derniere}], par_qid {qid: [[id, année, rang]]}, par_cle {clé de l'index de recherche: …}} + `soulier.json`. Publiés TELS QUELS (rien de deviné ; « Non attribué » gardé) ;
lauréat relié à un joueur seulement si l'élément Wikidata de son article (`encyclo_ligues.qids_articles`) est celui d'un joueur de l'index (effectifs ESPN `wd.qid`, fiches internationales), un seul. Relu tous les 7 jours (`REGLE`), lecture
réduite de plus de 20 % ou éléments Wikidata illisibles = fichier précédent gardé. **Soulier d'or calculé** (`soulier_calcule`, seul classement calculé) : buts de championnat de la saison en cours (`stats.json` de chaque championnat
suivi, hors Ligue 2 et Norvège ; Danemark, Tchéquie, Pologne, Chypre, Suisse ajoutés le 15/12/2026) × coefficient du barème ESM d'après le rang du pays au coefficient UEFA (`clubs/coefficients_pays.json` : 1-5 ×2, 6-21 ×1,5, sinon ×1), top 20. Page : barre « Joueurs | Distinctions » (`jSegHtml`,
`jVue`, `?p=joueurs&vue=distinctions&d=<id>`, glissement `attachTabSwipe`), groupes + pastilles par trophée, « Les plus titrés », éditions (25 puis « Toutes »), carte « Soulier d'or · saison en cours » marquée « calculé » ;
fiche joueur, onglet Palmarès : « Distinctions individuelles » (`pjDistinctions` : `par_qid` puis `par_cle`). Mesuré le 13/12/2026 : 12 distinctions, 637 lauréats (Ballon d'or 1956-2026, 71 éditions), 261 reliés à une fiche.
**Classements complets** (`classements_distinctions.py`, demande du 13/12/2026 : « classements complets pour tous les trophées et toutes les éditions ; vérifier les autres langues ») : `SOURCES[id]` = pages lues
dans PLUSIEURS langues (FR d'abord : « Ballon d'or AAAA » ; EN : « AAAA Ballon d'Or », « AAAA FIFA Ballon d'Or », « AAAA FIFA World Player of the Year », « The Best FIFA Football Awards AAAA », sous-sections
« 2022–23 » de « UEFA Men's Player of the Year Award » = édition 2023, sections « CAF award » / « AFC award » / « El Mundo » / « El País »). Tableau reconnu par ses EN-TÊTES (rang + joueur ; nationalité,
club, points, pourcentage), plusieurs tableaux qui se suivent par le rang = un seul classement (podium puis autres candidats), en-tête à `rowspan` sans seconde ligne réparé (`reparer`), nationalité lue dans
un modèle de drapeau (`nation`, `PAYS` FR + EN -> code d'époque ; « Allemagne » avant 1990 = RFA), rien de deviné. **Contrôle** : un classement n'est retenu que si son 1er (et son 2e si le palmarès en a un)
est celui du palmarès (même QID, sinon mêmes mots du nom) ; entre sources concordantes, la plus longue, le FR à égalité ; publié (`classement`, `classement_source` {langue, page, url}) seulement s'il a
plus de lignes que le podium ; 2e / 3e absents du palmarès FR repris (`source_rang`) ; points / pourcentage du podium recopiés. Nouvelles distinctions SANS palmarès FR (`classements_seuls`) : `asie` (AFC award,
EN ; rang 1 seul depuis 2019 : les autres finalistes ne sont pas classés) et `amsud` (El Mundo 1971-1985 + El País depuis 1986). Golden Boy, Soulier d'or, UNFP : aucune langue ne publie de classement complet.
Cache `championnats/distinctions/cache/pages.json` (analyse par page ET par distinction : une page sert au Ballon d'or, au Kopa, au Yachine, au Gerd Müller ; édition passée jamais relue, année en cours et
précédente 7 jours, page introuvable 30 jours) + `cache/qids.json` (élément Wikidata des articles cités, PAR LANGUE) ; budget 6 min par passage, reprise au suivant. `par_qid` inclut les places des classements
(fiche joueur : « 28e place »). Page : « Classement complet (N) » repliable par édition (`dClOuvrir`, rendu à l'ouverture, « = » pour un ex æquo, source et langue sous le tableau). Mesuré le 13/12/2026 (pages
réelles) : Ballon d'or 70 / 71 classements (52 FR, 18 EN : 1977-1982, 1991, 2010-2015…), 2 034 lignes ; The Best 30 ; UEFA 13 ; Kopa 8 ; Yachine 7 ; 96 places d'honneur ajoutées (CAF, sud-américain…).
Tests : `python classements_distinctions.py --test` (fixtures réelles `tools/fixtures/distinctions/classements/`).

**Logos et recherche** (demande du 11/12/2026) : les compétitions internationales ont leur LOGO (`LOGO_COMP`, `marqueComp`) dans la page Compétitions, l'en-tête de
la feuille et les blocs de l'accueil ; les compétitions nationales gardent le drapeau du pays. Logos = liens publiés par l'API ESPN (`leagues[0].logos`, variante
« dark », redimensionnés par `a.espncdn.com/combiner`) ; la Coupe intercontinentale n'en a pas chez ESPN : image de l'édition 2026 de l'API FIFA (`PictureUrl`, saison
292989, PNG sur fond blanc seulement : détouré au chargement par `detourerLogo`, canevas, blanc -> transparent, bleu marine -> clair). Rien n'est copié dans le dépôt ; une image en échec est retirée. **Compléments du 15/12/2026** : Coupe de la Confédération CAF = logo du site de la CAF (accord), Ligue des champions Two = `squareLogoWhite` de la configuration de l'AFC (accord), Ligue des champions / Pro League / Coupe des nations de l'OFC = logos des articles Wikipédia EN (`WIKI_LOGO`, vignette 120 px ; échec = globe de l'Océanie, `LOGO_REPLI`) ; top 5 européen (`LOGO_NAT` : ESPN `leagues[0].logos` sauf Ligue 1 / Ligue 2 = logos actuels fournis par le propriétaire, `img/logos/fl1.png` / `fl2.png` en blanc, dont l'identifiant de LOGO diffère de celui de la ligue ; Trophée des champions = article Wikipédia FR) affichés SEULEMENT dans les sous-menus de pays de la page Compétitions (classe `logo-nat`, le drapeau y est masqué), drapeau ailleurs. Recherche en tête de la page Compétitions (`#comp-rech`, `filtrerCompetitions`,
`compCorrespond`, `SIGLES_COMP`) : chaque mot saisi, sans accents ni casse, doit commencer un mot du nom, du pays ou d'un sigle (LDC, C1, L1…) ; sections ouvertes
pendant la recherche sans toucher à leur état mémorisé, sections vides masquées, message « Aucune compétition ne correspond », ✕ et Échap effacent ; le filtre
survit à un changement de favori. Essai : `node tools/test_recherche_competitions_ui.js <url> <dossier> [donnees/]`.

## Onglet Matchs : navigation par jour (11/12/2026)
**Agrégé de démarrage** (`agrege_matchs.py`, `--test`, 23/12/2026) : `championnats/agrege_matchs.json` (donnees-football) réunit, copiés tels quels avec leur `maj`, les `index.json` / `programme.json` lus au démarrage (146 sources, ~210 Ko gzip ; `absents` = fichiers non publiés que la page ne demande plus ; au-delà de 250 Ko les plus gros programmes en sortent). Reconstruit à la fin de `run_ligues`, `run_internationales`, `coupes_nationales` et `agenda_widgets` (jamais bloquant, écrit seulement si le contenu change) ; deux collectes simultanées peuvent le laisser en retard jusqu'au passage suivant de l'une d'elles ou de l'agenda. Page : bloc « AGRÉGÉ » (`lireSrc`) ; absent, source manquante ou plus ancienne qu'une lecture précédente = fichier lu seul. Un essai qui simule un de ces fichiers doit aussi répondre 404 à l'agrégé. Essai : `tools/test_agrege_ui.js`.

Demande du propriétaire (modèle Sofascore / Fotmob) : l'onglet Matchs (vue `accueil`, `afficherAccueil`) n'est plus qu'une vue PAR JOUR, sans limite dans le passé ni le futur.
- **Barre collante** `#mj-barre` (sous l'en-tête, `top: var(--hdr-h)` posé par `syncAppHeight`) : pastille rouge cerclée « En direct » `#mj-direct` (bascule `aria-pressed`, nombre de matchs en cours,
  visible SEULEMENT sur aujourd'hui) + ‹ libellé › : « Aujourd'hui » / « Hier » / « Demain » / « ven. 11 déc. » (année si autre année), `mjLibelle`. Toucher le libellé = `<input type="date">` `#mj-input`
  (`showPicker()` sinon focus + clic, aucune borne) ; `aria-live="polite"` sur le texte du libellé. Jour = date de Paris (`mjJour`, `jourValide` : aller-retour ISO). URL `?j=AAAA-MM-JJ` (absent = aujourd'hui,
  `replaceState`, aucune entrée d'historique par jour) ; re-toucher « Matchs » revient à aujourd'hui. Glissement horizontal : `attachTabSwipe` avec trois onglets virtuels (précédent / courant / suivant).
- **Contenu** (`mjCharger`, `mjSources`, cache `mjCache` par jour, jeton `mjJeton` : un chargement dépassé est ignoré, squelette `.mj-sk` + `aria-busy`) : toutes les compétitions ayant au moins un match ce jour-là
  (heure de Paris), via les chargeurs existants : coupes d'Europe (`soirees/index.json` + `loadSoiree` ; programme `clubs/programme.json`), championnats majeurs ET secondaires (`loadJourLigue`, `programmeLigue`),
  internationales (éditions, `loadJourIntl`, programmes), coupes nationales (éditions passées comprises). Jour des coupes d'Europe = date de la SOIRÉE (limite : un match après minuit de Paris reste dans la soirée).
  Jour sans fichier ni programme : « Aucun match ce jour-là ». Les fichiers du jour ne sont pas rechargés pendant la session (seule la superposition ESPN se rafraîchit).
- **Sections** `.mj-comp` : une par compétition, ENROULÉES à chaque arrivée sur un jour (`mjOuvert` gardé seulement en restant sur le jour) ; en-tête-bouton `aria-expanded` = `marqueComp`, `nomCompetition`
  (+ pays pour les homonymes : Bundesliga DE / AT), tour, nombre de matchs, pastille « En direct · N », chevron ; « Voir la compétition › » ouvre la feuille. Ordre `mjOrdre` : favoris, puis ordre de la page Compétitions.
- **Ligne** `.mj-m` : heure de Paris (à venir : `div`, aucun lien) ou statut / minute ; équipes (`flag()` / logos, `niv`, surlignage français selon les règles existantes), score, tirs au but `(4) 1`. Match terminé d'un fichier :
  bouton -> `ouvrirMatchAccueil` / `ouvrirMatchNat` / `openMatchIntl` ; match en cours -> `ouvrirDirect`.
- **Aujourd'hui + EN DIRECT** : `directEtat.listes` (relevé ESPN par compétition) est superposé aux lignes par `mjLignes` : rapprochement par identifiant (`espn-<id>`, `espn_id`) ; coupes d'Europe (UEFA) = deux équipes
  concordantes + coup d'envoi à ± 30 min, UN SEUL candidat ; sinon le match ESPN est AJOUTÉ à part (jamais deviné). Le filtre « En direct » ne garde que les matchs en cours, sections dépliées, message
  « Aucun match en cours » sinon ; mémorisé mais appliqué seulement aujourd'hui. L'actualisation du module direct (`directDemarrer` -> `mjMajDirect` -> `mjDessiner`, comparaison du HTML pour éviter le scintillement)
  garde états dépliés, défilement et focus.
- Supprimé : `derniereDate`, `accLigneMatch`, ancien `afficherAccueil`, `prochainsAccueil`, `#direct-accueil`, CSS `.acc-bloc*` / `.direct-comp`. `prochainsMatchs` de la feuille et le module direct restent.
- Essai : `node tools/test_matchs_ui.js <url> <dossier> donnees/` (horloge Playwright fixée au 11/12/2026, ESPN simulé).

**Autres sports du jour** (bloc `AUTRES SPORTS DU JOUR`) : `MJ_FOURNISSEURS[id]` = `charger(jour, sport)` -> `{lignes, resume, favori}` | null, pour les sports de `Commun.SPORTS` ; lu APRÈS le football (`mjSportsCharger`), jamais bloquant. Cyclisme : `/courses-cyclistes/data/jours-<année>.json`, année passée absente = dépôt d'archives, rien avant 2009 ; maillots PCM Mod au nom exact seulement. Bloc replié si plus de 2 compétitions de football ; placé après la dernière compétition majeure, ou après les favoris si une course / un coureur suivi y figure ; absent du filtre « En direct ». Course suivie reconnue par `courses[r].k` (clé canonique d'une course renommée), sinon par la clé calculée du nom.
Départ vers la page Cyclisme (`mjPartir`) : `history.state.mjRetour` = date, position, sections, repris par `afficherAccueil`. Essai : `tools/test_multisport_ui.js` (données réelles réduites `tools/fixtures/multisport/`).

## Prochains matchs (onglet de compétition ; l'accueil n'a plus cette section depuis le 11/12/2026, 26/11/2026)

Demande du propriétaire : section « Prochains matchs » sous « Derniers résultats » (accueil) et sous le classement (onglet de chaque compétition ;
masquée sur un tour futur, dont le programme est déjà affiché, et en « Saisons passées »). Jour = aujourd'hui (Paris) s'il reste des matchs à jouer,
sinon le prochain jour programmé ; matchs déjà commencés exclus (bloc « En direct ») ; tri : équipe française d'abord (championnats compris, sans
surlignage), puis heure, puis compétition ; 10 lignes puis « Voir plus (N) » / « Voir moins ». Accueil : coupes d'Europe, internationales et championnats
majeurs (pas les secondaires). Sources = programmes déjà chargés (`programmeDe` : `clubs/programme.json`, `programme.json` des championnats et des éditions
internationales). Fonctions : `prochainsMatchs`, `pmLigne`, `prochainsListe`, `pmBascule`, `prochainsAccueil`, `renderProchains` (`#next-section`).
Essai : `node tools/test_prochains_ui.js <url> <dossier>`.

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

## Alertes en direct des clubs français (`direct_clubs.py`, 26/11/2026)

Demande du propriétaire : être prévenu sans sélectionner les matchs. Tout match de LDC / LE / LC du jour (UTC) dont une équipe a
`countryCode == "FRA"` est suivi par `direct_clubs.yml` (lancé par `.github/scripts/veille_direct.sh`, appelé par le battement et
`veille_secours.yml`, 20 min avant le premier coup d'envoi ; arrêt quand tous les matchs français sont finaux ou commencés depuis 200 min).
Relevé de la liste UEFA du jour toutes les 30 s (statut + `score.total`) ; à chaque changement de score, événements `GOAL`
(`uefa.build_events` : buteur, minute, penalty / csc, passeur sauf csc) ; événement pas encore publié : attente de 75 s puis but envoyé
« buteur pas encore publié » (seul le dernier score est alors sûr). Notifications ntfy (même `NTFY_TOPIC`, distinctes de la notification
commune du jour) : « 🟢 Coup d'envoi », « ⚽ But de <club> : score » (priorité 4 si le club français marque), « ❌ But annulé » (le score
baisse), « 🏁 Fin du match » (tirs au but), « ⚠️ Match arrêté » ; lien `?c=<coupe>`. Anti-doublon : titres uniques (score dedans), relus sur
le topic depuis 12 h au démarrage (`?poll=1&since=12h`). Un match déjà fini au premier relevé n'est pas annoncé. Statut « en direct » de
l'UEFA : toute valeur hors UPCOMING / FINISHED / POSTPONED / CANCELLED / ABANDONED (valeur exacte vérifiée au premier soir réel).
**Étendu le 26/11/2026** à l'équipe de France (Euro, Ligue des nations, Coupe du monde via l'UEFA) et aux clubs français de la Coupe du monde des clubs
et de la Coupe intercontinentale (via ESPN, convertis au format UEFA) : voir § Compétitions internationales.

## API UEFA : pièges vérifiés sur les données réelles

Endpoints et identifiants dans `uefa.py` (compétitions 1 = LDC, 14 = EL, 2019 = ECL ; `seasonYear` = année de fin
de saison, ex. 2027 pour 2026-27).

- `events?filter=ALL` : `limit` > 500 renvoie HTTP 400 → pagination par 500.
- `GOAL.totalScore` contient le **score final**, pas le score au moment du but : la chronologie se reconstruit avec
  l'équipe du buteur + `playerEvents.scorers[].goalType` (même `id` que l'événement GOAL) pour penalty / csc.
- `GOAL.secondaryActor` = gardien battu ; le passeur est dans un événement `ASSIST` séparé.
- `SUBSTITUTION` : `primaryActor` = joueur qui **sort**, `secondaryActor` = joueur qui entre.
- `SAVE` : `primaryActor` = défenseur ou gardien (créditer l'adversaire pour le momentum) ; `FOUL` : acteur = fautif.
- `VAR` : la plupart sont des vérifications silencieuses ; ne garder que `varInfo.status` CHANGED / CONFIRMED.
- `team-statistics` n'est **pas** ordonné domicile/extérieur : associer par `teamId`.
- `player-statistics` pèse ~4,7 Mo par match ; on n'en conserve que `PLAYER_STAT_KEYS`. Pas de touches,
  d'interceptions ni de duels aériens au niveau joueur.
- Clubs français = `countryCode == "FRA"` (Monaco inclus) ; aucune liste de noms.

ESPN sert (1) au fil de commentaires (anglais, Opta) des matchs de clubs français, rapproché du match UEFA par
date + score + recouvrement de mots du nom d'équipe (`espn.find_espn_event`) ; (2) aux **buts attendus (xG)** de TOUS les matchs
terminés (l'UEFA n'en publie aucun : 430 clés `team-statistics`, rien dans `player-statistics`).

### Buts attendus (xG, `espn.py`)

- **Source** : ESPN (modèle Opta), API core `sports.core.api.espn.com/v2/sports/soccer/leagues/<uefa.champions|uefa.europa|uefa.europa.conf>/events/<ev>/competitions/<ev>/competitors/<équipe ESPN>/statistics`
  (une requête par équipe ; la réponse porte directement `splits.categories[].stats[]`, pas de `$ref` à suivre). Les identifiants viennent du scoreboard
  `site.api.espn.com/apis/site/v2/sports/soccer/<ligue>/scoreboard?dates=AAAAMMJJ` (ligue principale, puis `uefa.champions_qual` / `uefa.europa_qual` / `uefa.europa.conf_qual` pour les tours préliminaires et barrages : mêmes statistiques ; `xg_espn_ligue` garde la ligue retenue) (le `summary` ne contient PAS l'xG). Stats lues : `expectedGoals` (xG),
  `expectedGoalsOnTarget` (xGOT), `expectedGoalsNonPenalty` (gardé seulement s'il diffère de l'xG), `expectedAssists` (xA) ; `expectedGoalsConceded` ne sert qu'au contrôle.
- **Rapprochement STRICT** (`trouver_evenement_strict`) : événement terminé, jour UTC à ±1, score identique, les DEUX équipes reconnues (mot distinctif commun, noms
  normalisés égaux, translittération ø æ ł ß…, alias courts `_ALIAS_MOTS` : Crvena Zvezda / Red Star, Copenhagen / København), UN SEUL candidat ; domicile / extérieur
  inversé géré (terrain neutre). Sinon pas d'xG (jamais de rapprochement douteux). xG des deux équipes obligatoires.
- **Stockage** : `stats.all` gagne les entrées `xg`, `xgot`, `xg_sans_penalty`, `xa` (`{key, label, home, away}`, 3 décimales de la source) ; `1st` / `2nd` n'en ont JAMAIS (ESPN n'en donne
  pas). Au niveau du match : `xg_source: "ESPN (Opta)"`, `xg_espn_id`, `xg_note` si l'xG d'une équipe diffère de l'xG encaissé de l'adversaire de plus de 0,05 (valeurs propres conservées).
  Rapprochement ou xG impossible : `xg_statut` (`non_trouve` / `absent`) + `xg_essai` (jour) ; retenté par le rattrapage tant que l'essai date de moins de 3 jours après le match, puis définitif.
  Panne réseau : rien n'est écrit (jamais bloquant, un xG déjà enregistré n'est jamais détruit) ; 6 erreurs de suite = plus aucune requête xG pendant le passage.
- **xG 0,0 / 0,0 = ABSENT, toujours** (décision du 22/12/2026) : ESPN publie `expectedGoals = 0.0` pour les DEUX équipes quand Opta ne couvre pas le match (mesuré : 223 matchs sur 693 de `soirees/`, 155 dans les championnats / coupes / internationales, tous avec des tirs). `espn.lire_xg` renvoie alors `(None, "absent")`, `ligues.construire_stats` n'écrit aucune clé xG (pas de `xg_source`), `enrichir_matchs._injecter_xg` refuse déjà un xG nul ; un seul côté à 0 reste valide. Fonctions partagées dans `netutil.py` : `xg_est_nul`, `sans_faux_xg` (agrégats `stats_competition`, `fiches_ligues`, `fiches_internationales`, dossier IA : un vieux fichier 0 / 0 n'entre jamais dans une moyenne), `retirer_faux_xg(match)` (retire xg / xgot / xg_sans_penalty / xa + `xg_source` / `xg_note`, pose `xg_statut: "absent"` et `xg_essai` = date du match : UN nouvel essai, puis l'essai du jour est définitif ; `xg_espn_id` gardé). `espn.xg_a_faire` considère un xG 0 / 0 comme à refaire. Les xG de joueurs ne sont pas touchés (une valeur nulle n'y est jamais stockée ; 10 matchs de championnat ont des xG de joueurs réels avec une équipe à 0 / 0 : conservés, notes inchangées, `ratings.py` n'utilise pas l'xG).
- **Nettoyage des données déjà publiées** (sans réseau, idempotent) : `python run_pipeline.py --nettoyer-xg --dossier-soirees soirees [--du --au]` (`reconstitution.nettoyer_xg`, data.json suit) et `python enrichir_matchs.py --nettoyer-xg --donnees DIR [--famille --cibles]` (`nettoyer_xg_donnees`, recalcule `stats.json` des dossiers touchés). Lancés d'office au début de `completer_xg` (`completer_xg.yml`) et d'`enrichir_donnees` (`enrichir_matchs.yml`, qui déclenche aussi `fiches_ligues.py` si des championnats changent). `clubs/competitions/*.json` et les fiches internationales se recalculent au passage suivant (`clubs.apres_soiree` / `clubs.yml`, passe « Fiches »).
- **Collecte** : `collector.collect_dates_data(avec_xg=True)` appelle `espn.ajouter_xg` pour chaque match terminé (passage du soir ET reconstitution, indépendamment de `avec_espn`) ;
  journal `[xG] n/m match(s)… + requêtes`. Coût mesuré : 1 requête scoreboard par coupe et par jour (déjà faite pour le fil des clubs français) + 2 par match terminé (0,3 s de pause).
- **Rattrapage** : `run_pipeline.py --completer-xg [--du --au --budget-min --publier-tous N]` (`reconstitution.completer_xg`) ajoute les xG aux matchs terminés des soirées de `soirees/` sans toucher
  au reste (data.json suivi si c'est la même soirée) ; reprenable ; workflow `completer_xg.yml` (dispatch seul, groupe `completer-xg`, publie par `publier.sh --soirees`, jamais d'état ni de ntfy, se relance tant
  que des matchs restent ET que le passage a progressé). Premier lancement : `gh workflow run completer_xg.yml --ref main`.
- **Interface** : bloc « Buts attendus (xG) » juste sous la possession (grand, 2 décimales, virgule, couleurs `--home-ink` / `--away-ink`, `infoBtn` définition + source) ; xGOT / xG hors penalty dans Tirs,
  xA dans Construction ; masqué sur 1re / 2e mi-temps. **IA** : `agents_flash.build_match_dossier` donne `buts_attendus_xg` comme ESTIMATION (avertissement dans le dossier, une incise au plus) ; les clés xG sortent de `statistiques`.

SofaScore et le scraping HTML de FotMob ne sont pas utilisés (leurs protections bloquent les requêtes simples depuis GitHub Actions ; seul le CDN de portraits FotMob via le pont CC0 Reep v1 est interrogé avec l'accord écrit obtenu par le propriétaire le 13/12/2026).

## Résumés IA (`agents_flash.py`)

- `build_match_dossier` est la **seule** source de faits donnée au modèle : date en toutes lettres, score à la
  pause (seulement si les buts reconstitués égalent le score officiel), actions UEFA traduites, joueurs en vue
  (issus des notes), phases de domination (dérivées du momentum), stats, fil ESPN, classement.
- Rédacteur sur Flash, contrôleur sur Flash-Lite (quotas séparés sur l'offre gratuite) ; 3 essais avec le retour du
  contrôleur ; HTTP 429 → modèle suivant ; budget global `AI_BUDGET_SECONDS` (900 s par défaut) ; sinon
  `build_deterministic_fallback_summary`. Les modèles sont découverts via ListModels (ne pas coder d'identifiant
  en dur).
- Le quota Gemini gratuit s'épuise vite lors de tests répétés : privilégier `[sans-ia]`.

## Statistiques de compétition et équipe type (`stats_competition.py`, 11/12/2026)

Demande du propriétaire : fiche de compétition en 5 onglets (Aperçu, Matchs, Classement, Statistiques, Historique). Le navigateur ne peut pas charger toutes les journées d'une saison :
UN fichier PRÉCALCULÉ `stats.json` par compétition et par saison (JSON compact, réécrit seulement si le contenu change hors `maj`). Fonctions pures + `python stats_competition.py --test`
(sans réseau ; fixtures réelles allégées `tools/fixtures/stats_competition/` : L1 J12-J13, LDC J5). **Règle cardinale** : seules des sommes, moyennes et classements des fichiers de jour ; un champ absent reste absent
(statistiques détaillées `st` : seulement les clés données par la source ; buts / passes / cartons / pénaltys absents = 0 pour un joueur qui a des matchs) ; une catégorie sans donnée n'est pas écrite
(flux réduit : pas de note, pas d'xG ; Coupe de France : seulement buteurs / passeurs du déroulé).
- **Fichiers** : coupes d'Europe `clubs/competitions/<ucl|uel|uecl>.json` (depuis `soirees/*.json` de la saison courante, `clubs.stats_coupes` appelée en fin de `clubs.mettre_a_jour`, donc à chaque passage de soirée via
  `apres_soiree` ET par `clubs.yml`) ; championnats `championnats/<ligue>/<saison>/stats.json` (`run_ligues.stats_saison`, fin de `collecter` ; en reconstitution UNE passe par championnat à la fin) ; internationales
  `internationales/<comp>/<édition>/stats.json` (fin de `run_internationales.annexes`) ; coupes nationales `coupes/<cle>/<édition>/stats.json` (`coupes_nationales.stats_coupes`, fin de `traiter_jour` et `reconstituer`).
  Toujours jamais bloquant : exception = journal `[STATS]`, fichier précédent gardé. `publier.sh` des deux dépôts publie déjà ces dossiers.
- **Schéma** : `{comp, edition, source, version, maj, matchs, derniere_date, equipes, joueurs, classements, tours, equipes_type}`.
  `equipes` = `{id: {nom, court?, logo?, drapeau?, matchs, v, n, d, bp, bc, cs, moy{clé stats.all: moyenne par match}, tot{somme (hors possession, précision, ppda, vitesse)}, couv{clé: nb de matchs porteurs si < matchs}}}`.
  `joueurs` = `{id du fichier: {nom, court, club (id d'`equipes`), poste (G/D/M/A, le plus fréquent), matchs, titu, min, buts, pen, passes, note (moyenne des matchs notés, 2 décimales), notes (nb), jaunes, rouges, cs (gardien), st{tirs, tirs_cadres, xg, xgot, xa, passes_cles, passes_reussies, dribbles_reussis, tacles, interceptions, recuperations, arrets, …}}}` ;
  buts / passes d'après le déroulé (`goals` : buteur, passeur, `pen` ; contre son camp ignoré), à défaut les stats du joueur ; cartons = max(stats du joueur, événements avec `player_id`).
  `classements` = liste ORDONNÉE par importance `{cle, libelle, unite, ordre, cible: joueurs|equipes, seuil?, tri?: "croissant", lignes: [top 20 {rang (ex æquo partagés), id, nom, club?, valeur, matchs?, min?, …}]}` :
  joueurs = note (seuil : >= 40 % des matchs de l'équipe ET >= 3 notes, réduit au plus grand nombre de matchs d'une équipe si la compétition est plus courte), buts, passes, buts + passes, xG, xA, tirs cadrés, tirs, passes clés,
  dribbles, tacles, interceptions, récupérations, arrêts et clean sheets (gardiens), minutes, jaunes, rouges ; équipes = attaque, défense (croissant), clean sheets, possession, xG, tirs, tirs cadrés, passes, précision, corners, pressing (PPDA, croissant), jaunes, fautes.
  `tours` = `[{id, tour, libelle, matchs, termines, date_debut, date_fin, complet}]` chronologique ; `equipes_type` = `[{tour, id, libelle, date_fin, matchs, formation, note_moyenne, postes, lignes_milieu?, lignes}]`.
- **Identifiants de tour = ceux de l'interface** : coupes d'Europe `slug(historique.tour_court)` (`j5`, `t3-retour`, `barrages-aller`) ; championnats `j<n>` ; coupes nationales `slug(tour_court)` (`7e-tour`) ; internationales `<édition>-slug(tour_court)`.
- **Équipe type** (`equipe_type`) : joueurs NOTÉS du tour (>= 10 min), poste = `pos` du fichier (UEFA et ESPN : GOALKEEPER / DEFENDER / MIDFIELDER / FORWARD ; sans poste = exclu), un gardien + 10 joueurs ; formation parmi 4-4-2, 4-3-3, 4-2-3-1, 4-1-4-1, 3-5-2, 3-4-3, 5-3-2, 5-4-1, 4-2-4 qui
  MAXIMISE la somme des notes ; départage = ordre de la liste, sauf entre 4-2-3-1 et 4-1-4-1 (mêmes 11 joueurs : coupure des milieux au plus grand écart de profondeur `y` de la composition). Milieux dédoublés par `y` moyen (vue de leur propre but) ; un milieu sans `y` (remplaçant) = une seule ligne
  (`lignes_milieu: "unique"`). `x` réparti régulièrement dans la ligne, ordre = x moyen de la composition. Une journée n'a d'équipe type que si elle est TERMINÉE : tous ses matchs terminés et collectés, aucun match du tour au programme (`programme.json`), nombre attendu atteint (`journees.json` pour les championnats, 18 pour la phase de ligue à 36 équipes).
- **Palmarès des coupes d'Europe** : `palmares_coupes.py` (`clubs/historique/palmares_<c1|c2|c3|lc|se|ic>.json`, vainqueur / finaliste de toutes les éditions d'après les finales UEFA, règle de `histoire.resoudre_finale`, jamais deviné) ; voir `docs/AVANCEMENT.md`.

## Fiche de compétition : 5 onglets (`index.html`, bloc `FICHE DE COMPÉTITION`, 11/12/2026)

Demande du propriétaire : la feuille `#comp-sheet` a 5 onglets glissants (`attachTabSwipe`, barre collante `#comp-tabs` sous l'en-tête) : **Aperçu · Matchs · Classement · Statistiques · Historique**. Plus de `#ligue-nav` /
`#intl-nav` / `#tour-bar` / `vueLigue` / `renderTourBar` / `renderProgramme` / `renderProchains` (remplacés par les onglets). `showTour(k, id)` charge toujours le tour de référence (classement, groupes, tableau final) puis appelle
`ficheOuvrir(k, token)`.
- **Disponibilité décidée d'après les FICHIERS** : Aperçu = `stats.json` avec `equipes_type` OU une catégorie `note` (donc absent en flux réduit : fl2, bel, tur, aut, gre, nor, cdf, tdc) ; Statistiques = `classements` non vide ;
  Classement = un tableau, des groupes ou un tableau final affiché ; Historique = fichier d'historique publié (`loadHistLigue` / palmarès C1-C3-LC / `internationales/historique/<k>.json` / éditions passées d'une coupe nationale) ; Matchs toujours.
  Onglet par défaut = Aperçu s'il existe, sinon Matchs. URL `?c=fl1&onglet=stats` (`syncUrl`, `replaceState` ; `saison` / `edition` seulement sur Historique) ; l'ancien `?vue=histo` ouvre l'onglet Historique (`ongletUrl`).
  `stats.json` : une lecture par compétition / édition (`chargerStats`, `statsCache`, chemins dans `statsUrl`), 404 = page sans Aperçu ni Statistiques, les autres onglets restent.
- **Aperçu** : équipe type de la journée (`etHtml`) = terrain vertical (gardien en bas, rangées de `equipes_type[].lignes`, `x` en %), pastille (initiales ; photo lue dans le fichier de jour du tour par `etPhotos`, sinon initiales),
  badge de note (`ratingClass`), écusson (`ecusson` : logo UEFA pour les coupes d'Europe, drapeau pour les sélections, logo ESPN ailleurs ; jamais d'image de remplacement), nom court ; `‹ [Journée N ▾] ›` (`etAller`, `etMenu` -> `openTourMenu(ids, cur, pick, origine)`,
  le menu des tours est généralisé) ; info-bulle de méthode ; un joueur ouvre la fiche de son match (`ouvrirMatchTour`) puis le joueur. Cartes « Meilleures notes / buteurs / passes » (3 lignes, `resumeStatsHtml`, « Tous » -> `ficheStatsVers(cle)`),
  « Prochains matchs » (5, `prochainsCompetition`, `pmLigne`, « Voir plus » -> `ficheAllerMatchs`).
- **Matchs** : une section repliable par tour (`mtTours` chronologique : passé au-dessus, avenir en dessous ; `mtRendre`, `mtBascule`, `mtCharger` = `loadTour` + `mjLigneHtml`), toutes repliées sauf `defaultTour` (ou le tour de l'URL), onglet positionné dessus ;
  bouton flottant `#mt-flot` (`IntersectionObserver`, « ↑ / ↓ Journée N », `mtRevenir`) ; bloc « en direct » `#direct-section` en tête ; cartes des clubs français (coupes d'Europe) DANS la section de leur tour (choix : même regroupement que les matchs). 
- **Classement** : inchangé (tableau, zones, pastilles européennes, `calcule` / `officiel`, groupes et tableau final des internationales). **Statistiques** : toutes les catégories de `classements` dans l'ordre du fichier, « Joueurs » puis « Équipes », carte par catégorie
  (top 5 + « Voir les 20 », `csCarte`, `csBascule`), seuil de la note et source dans des `infoBtn`, valeurs formatées par `fmtStatC` (virgule, % avec une décimale, xG / note / xA à 2 décimales), ex æquo = même rang suivi de « = ».
- **Fiche de club, onglet Matchs (12/12/2026)** : `clubMatchsHtml` = un menu déroulant `.clm-comp` par compétition (championnat, coupes UEFA, Coupe du monde des clubs / Coupe intercontinentale, Coupe de France, Trophée ; ouvert : celle du prochain match, sinon du dernier joué ; résumé V/N/D), saison = depuis le 1er juillet (`debutSaisonClub`). Sources : `saison.matchs` (UEFA + ESPN fusionnées), `matchs_nat` (`enrichirClubNat` : `coupes/<cle>/<édition>/clubs.json` écrit par `coupes_nationales.ecrire_matchs_clubs`, identifiant ESPN seulement, deux éditions les plus récentes), `matchs_intl` de la saison + `matchs_intl_prog` (programme publié `internationales/<cdmc|ci>/<édition>/programme.json`, équipe reconnue par l'identifiant FIFA de la correspondance ou l'id ESPN) ; éditions internationales PASSÉES : onglet Histoire (`matchsSaisonClub` = liste commune). Onglet Stats : « Bilan de la saison » CALCULÉ sur tous les matchs joués de `matchsSaisonClub` (coupes nationales et mondiales comprises), puis un menu par compétition pour les statistiques détaillées (UEFA / ESPN seulement). Onglet Histoire : trois menus (`menuClm`) « Championnat » (`championnats_hist`, fiches_ligues, `encyclo_ligues.parcours_toutes_ligues` : un bloc par championnat traversé, club relégué : Ligue 1 puis Ligue 2), « Coupes européennes », « Coupes mondiales » (`mondialesClub`). Fiche de nation (12/12/2026) : Matchs et Stats = DERNIÈRE édition de chaque compétition seulement (`derniereEdition`), un menu par compétition ; Histoire = lignée, palmarès, puis un menu par compétition (bilans, meilleur parcours = libellé (édition), puis `editionsNationHtml` : une ligne repliable par édition, la plus récente d'abord, aboutissement = palmarès V / F / 3e, « 4e place » si le match pour la 3e place est perdu, sinon dernier tour joué ; matchs de phase finale de `historique/equipes/<code>.json`, score cliquable si le match est dans la fiche (même compétition, jour, adversaire) ; sous-menu « Éliminatoires » replié dans chaque édition (`chargerElimNation` / `elimEditionHtml` : Euro = phase « q » de `historique/euro.json`, toutes les éditions ; Coupe du monde = phase « q » de `historique/cdm.json` (UEFA, équipes européennes, 1934-2026) + matchs « Éliminatoires » de la fiche, dédoublonnés par identifiant UEFA) ; une édition sans phase finale = « Non qualifiée » ; chevrons : `.clm-comp[open] > summary .clm-chev`, jamais un sélecteur descendant).
- **Liens des classements** (12/12/2026) : équipes -> `equipeStatLien` (fiche de club, de nation pour une sélection : `equipes[id].pays` ou nom court) ; joueurs -> `joueurStatLien` / `ouvrirJoueurStat` (sélection : `openJoueurIntl` ; sinon effectif de la fiche du club -> `openPlayerFromClub`, joueur absent -> fiche internationale ou onglet Effectif du club). Photos : `photo` des lignes de `classements` et de l'équipe type (`avatarJoueur`).
- **Historique** : `renderHistLigue(k)` aiguille vers championnat / `renderHistIntl` / `renderHistNat` / `renderHistCoupes` ; entrée **« Général »** en tête du choix (`GENERAL`), CALCULÉE dans la page : championnats = champions (rang 1 de la source), clubs les plus titrés,
  records de points (saisons à 3 points par victoire seulement, `controles.points_victoire`), meilleure attaque / défense PAR MATCH (saisons d'au moins 10 matchs) ; internationales = palmarès + équipes les plus titrées (`equipes[*].titres`) ; coupes d'Europe =
  `clubs/historique/palmares_<c1|c3|lc>.json` (`PALMARES_COUPE`, `chargerPalmares` ; fichier absent = pas d'Historique) ; coupes nationales = éditions disponibles seulement. Aucun meilleur buteur historique (aucune source).
- Essai : `node tools/test_fiche_competition_ui.js <url> <dossier> [donnees/]` (Playwright 390 x 844 ; lit les `stats.json` publiés). Tous les essais d'interface : `bash tools/tests_ui.sh`.

## Notes des joueurs (`ratings.py`)

Méthode détaillée dans la docstring du module et le README (Ball, Huynh & Varley 2025 + Wolf et al. 2020).
Points à préserver lors d'une modification : standardisation et calibrage **par compétition** ; calibrage
appliqué à la seule partie « statistiques » (buts, passes décisives et cartons ajoutés tels quels) ; gardiens sur
échelle fixe ; z-scores bornés à ±3 ; compression au-delà de 9 ; pas de note sous 10 min. Après tout changement,
vérifier dans les logs `[NOTES]` la moyenne (~6,9), l'écart-type (~0,75), l'équilibre entre postes et le taux
d'accord avec l'homme du match UEFA (renseigné pour les matchs de LDC uniquement).

## Interface (`index.html`)

Page autonome sans dépendance : toute donnée insérée dans le HTML passe par `esc()`. Drapeaux via flagcdn.com
(`flag()` attend un objet avec `flag` / `country_name`). Liens joueurs via `plink(id, texte)` et `openPlayer(id)`
(nécessitent `activeMatch.players`). La page doit rester lisible sur mobile (~390 px) ; vérifier le rendu avec le
Chromium/Playwright préinstallé et un `data.json` de test servi en local.

### Accueil : menu des soirées, glissement entre coupes

- **Menu des journées / tours, un par coupe** (plus de menu global des soirées) : en tête du contenu de chaque onglet LDC / LE / LC, bouton `#tour-btn` (`renderTourBar`,
  titre court « Journée 5 » + sous-titre « 24-25 nov. · 18 matchs ») qui ouvre une feuille du bas `#tour-modal` (`openTourMenu` / `closeTourMenu` / `chooseTour`, poignée +
  `attachSheetDrag`, tour courant surligné `aria-selected`, `role=dialog` / `listbox` / `option`, flèches / Début / Fin, Tab piégé, Échap, focus rendu au bouton ; elle est dans
  `SHEET_IDS`, donc `closeTopSheet` et le verrou de défilement la gèrent). Les tours viennent de `soirees/index.json` (`buildTours` : paire `competitions.<clé>.{stage, tour}`
  regroupée sur toutes les soirées ; id = slug du `tour`, ex. `j5`, `barrages-retour`, `t3-retour`). Groupes (`GROUPES`, du plus récent au plus ancien) : Phase finale (`knockout`),
  Phase de ligue, Barrages (`qualifying` dont le tour commence par « Barrages »), Tours préliminaires ; dans un groupe, date de fin décroissante. Libellés `tourTitre` : `J5` ->
  « Journée 5 », `T3 retour` -> « 3e tour retour ». Défaut = tour le plus récent dont une soirée a des matchs terminés (`defaultTour`).
  `showTour(coupe, id, slide)` charge les `soirees/<date>.json` du tour (`loadSoiree` : data.json pour la plus récente, cache `soireeCache`) et les fusionne (`loadTour`, cache
  `tourCache`) : matchs par soirée puis heure (`_soiree` posé sur chaque match / carte, sans doublon de `match_id`), intertitres de date `.date-sep` si le tour a plusieurs
  soirées (`_multi`), cartes des clubs français = celles de ces soirées, classement / `standings_source` / `standings_at` = ceux de la soirée la plus récente du tour. `appData` n'est
  plus une soirée mais une vue `{competitions: {clé: fusion}}` : `openMatchModal`, `openPlayerFromClub` etc. continuent de lire `appData.competitions[clé]`. Chaque coupe garde son
  tour (`tourChoice`) quand on rouvre la compétition. Badge d'en-tête « Reconstituée » + info-bulle discrète (`RECONSTITUEE_INFO`, à côté du bouton)
  si au moins une soirée du tour est reconstituée. URL partageable : `?c=ucl&tour=j5` (`syncUrl`, `replaceState`) ; l'ancien `?soiree=AAAA-MM-JJ` (ou `#soiree=` / `#AAAA-MM-JJ`)
  reste lu : il ouvre la coupe (`c` si la soirée la joue, sinon la première) et le tour de cette soirée ; tour inconnu = défaut ; pas d'index (404) = `data.json` seul, sans menu.
- **Classement** (`renderCompetition`) : `standings_source` `officiel` (ou absent) = tableau, légende des zones UNIQUEMENT dans l'info-bulle du titre (`blocZones`, 22/12/2026) ; `calcule` = titre « Classement
  Phase de Ligue · calculé » + info-bulle (`standingsInfoHtml` : critères appliqués / non appliqués, date de calcul), sans légende ni zones, `=` après le rang d'un
  ex æquo ; `absent` = section masquée. Sans `zone`, la pastille de rang des cartes est neutre (`rank-pill none`, rang seul). Badge d'en-tête « Reconstituée »
  (voir ci-dessus).
- **Glissement entre onglets : composant UNIQUE `attachTabSwipe({zone, stop, tabs, current, go})` + `slideIn(el, 'slide-l' | 'slide-r')`**, utilisé par l'accueil
  (ancien usage `#main-zone` supprimé le 11/12/2026) et par la fiche de match (`#modal-body-content`, Déroulé / Compos / Stats,
  `switchModalView`). Toute nouvelle feuille à onglets (fiche club) l'appelle avec sa zone, sa liste d'onglets et sa fonction de changement. Règles communes :
  seuil 56 px, |dx| >= 1,5 |dy| (le défilement vertical n'est jamais gêné : écoute en fin de geste, aucun `preventDefault`), pas de boucle aux extrémités, ignoré sur
  un élément défilant en X, `data-noswipe` et les champs de saisie (le menu des tours est dans la zone mais son bouton ne gêne pas : un toucher n'est pas un geste ; sa feuille est hors de `<main>`), `touchcancel` annule, `prefers-reduced-motion`
  supprime la transition (`.slide-l` / `.slide-r`). `html, body { overscroll-behavior-x: none }` empêche le retour arrière du navigateur par-dessus un balayage.
  `main` a une hauteur minimale (`--app-h`) pour que la zone de glissement couvre l'écran. Les feuilles (fiche de match, fiche joueur) sont hors de `<main>` : un geste
  dans une feuille ne change jamais la coupe de l'accueil.

### Fiche joueur : 5 onglets (bloc `FICHE JOUEUR`, 12/12/2026)

Demande du propriétaire : même modèle que les fiches d'équipe. `#player-sheet` = `#player-head` (en-tête : photo — UEFA/CONCACAF/ESPN, puis Commons, puis API ligues LFP/PL/LaLiga/Lega Serie A, puis Transfermarkt, puis FotMob via Reep CC0, avec crédit de source obligatoire dès Commons —, nom, nationalité, âge, note du match ou note moyenne) + `#player-tabs` +
`#player-body`, onglets **Aperçu · Matchs · Stats · Carrière · Palmarès** (`attachTabSwipe`, un onglet sans donnée n'est pas affiché : `pjVues`). UN modèle (`pjOuvrir(M)`) bâti par chaque entrée :
`openPlayer(pid, match)` (fiche de match : bloc « Ce match » de l'Aperçu = note, facteurs, statistiques du match), `openPlayerFromClub` / `ficheJoueurSaison` (effectif), `openJoueurIntl` (fiche
internationale) ; puis `pjCompleter` ajoute sans bloquer la fiche du club (joueur de l'effectif au MÊME identifiant, `ids` des fiches fusionnées), la fiche internationale (même identifiant
ou alias publié, identifiant canonique ajouté à `M.ids`), les données Transfermarkt (`tmJoueur` avec métadonnées dynamiques `tmInfoHtml`) et les portraits complémentaires (`photoComplement`, `championnats/photos/photos.json`). Aperçu : club, identité + compléments `profil` Transfermarkt (sous-poste précis, pied, taille, lieu de naissance, fin de contrat, sélections), saison CALCULÉE sur les matchs collectés (championnat + coupes d'Europe depuis `soirees/` + sélection depuis le 1er juillet), 5 derniers matchs, nombre de titres, extrait Wikipédia ;
Matchs : un menu par compétition ; Stats : tableau par compétition (cumuls UEFA des coupes d'Europe, sélection calculée sur ses matchs de la saison), éditions internationales et saisons passées Transfermarkt ;
Carrière : transferts Transfermarkt (`transfer_type` Prêt / Fin de prêt / Libre quand disponible) + clubs et sélections Wikidata (club cliquable si `palm.fiches` relie son élément à une fiche) ; Palmarès : titres puis places d'honneur groupés (club nommé une fois s'il est
unique), sélection (édition où il a JOUÉ un match collecté ET palmarès publié de la sélection : V / F / 3e, `pjPalmIntl`), titres complémentaires Transfermarkt dédoublonnés (`pjTitresTmUniques`), puis « Saison par saison ». `fusionnerFiches` reporte `palm` et fusionne `j.matchs` + `e.matchs` sans doublon.

### Fiche de match : onglets, compos, stats, gestes

- Onglets **Déroulé · Compos · Stats** (le momentum est le premier bloc de Stats, `momentumHtml` / `bindMomentum`). Les DEUX feuilles (match et joueur) ont la même hauteur fixe quel que soit l'onglet : `calc(var(--app-h) - var(--sheet-gap))`, `--sheet-gap` = 10 px + `env(safe-area-inset-top)` (mince espace laissant deviner la feuille), `.modal-body` / `.player-body` défilent. `--app-h` = `100vh` puis `100dvh` (`@supports`), recalée en px par `syncAppHeight` à chaque `resize` / `visualViewport.resize` (hauteur réellement visible, barre d'adresse mobile comprise) ; les fonds (`.modal-backdrop`, `.player-backdrop`) utilisent aussi `--app-h`, jamais `inset: 0` / `vh`.
- **Info-bulles ⓘ : STRICT MINIMUM (décision du propriétaire du 23/12/2026 : « toutes les explications superflues ça dégage »).** Un ⓘ (`infoBtn(html, label)` + `#info-pop`) n'est permis que si l'écran est incompréhensible sans lui, en une ou deux phrases. Liste COMPLÈTE : légende du classement (zones, pastilles LDC / LE / LC ; groupes internationaux), compositions (© ⭐ ↓), momentum (sens de lecture), valeur estimée (fourchette ; couleurs des deux courbes d'un repli mixte), niveaux de l'écran Notifications. Ne jamais en ajouter pour une source, une méthode, un critère, une règle de tri ou un mode d'emploi, et ne pas les remplacer par un paragraphe permanent : cette règle PRIME sur toute mention d'info-bulle ailleurs dans ce fichier.
  Crédits (accords, licences) et méthodes : réunis dans `SOURCES_HTML` (« Sources et méthode », repliable, en bas de la page Compétitions) ; toute nouvelle source s'y ajoute. Restent visibles sur place : la ligne « Source : Wikipédia, CC BY-SA » (`creditPalm`, `creditWiki`), le crédit photo de la fiche joueur, et les mots d'honnêteté (« calculé », « provisoire », « Estimation fragile », « N champions connus sur M saisons », « x/11 évalués »). La mention « Reconstituée » n'est plus affichée. Composant : bulle bornée à l'écran, fermée en touchant ailleurs, Échap ou au début d'un glissement.
- **Compos** (`lineupRows` + `layoutPitch`) : une ligne par nombre de la formation UEFA (gardien d'abord) ; les joueurs sont triés par profondeur `y` UEFA puis découpés selon la formation (si la somme ne colle pas aux 10 joueurs de champ : regroupement par écart de `y`), répartis régulièrement dans la ligne dans l'ordre de leur `x` UEFA (un joueur seul garde son `x`). Pas de joueur déplacé d'une ligne à l'autre. Positions en px, puis passe anti-collision sur les boîtes mesurées dans le DOM (pastille, nom, note, minute de sortie) ; si un chevauchement subsiste, la hauteur du terrain augmente. Nom : nom court, puis initiale + nom, puis réduction de police, ellipse en dernier recours. Note = badge accroché au coin haut-droit de la pastille, minute de sortie en pastille sous le nom.
- **Stats** (`statsHtml`) : bascule Match complet / 1re / 2e mi-temps, en-tête collant des deux équipes, possession en grand (barre partagée), puis bloc xG (même style, sous la possession, absent sans xG et sur les mi-temps), puis rubriques `STAT_GROUPS` (Tirs, Construction / passes, Attaque, Défense / gardien, Discipline, Physique, « Autres » pour toute clé inconnue : aucune donnée perdue). Ligne : valeurs aux extrémités, libellé centré, valeur dominante en gras et couleur `--home-ink` / `--away-ink`, barre divergente depuis le centre (part de chaque équipe dans le total de la ligne, côté minoritaire atténué). `(%)` du libellé devient un « % » sur les valeurs.
- **Gestes** (écouteurs passifs, sauf `touchmove` de `attachSheetDrag`) : glissement horizontal entre onglets par `attachTabSwipe` (règles ci-dessus ; `data-noswipe` sur le graphique momentum) ; fermeture des feuilles par glissement vers le bas via `attachSheetDrag` (fiche de match et fiche joueur, poignée `.sheet-handle` ou en-tête, ou contenu à `scrollTop = 0` ; suit le doigt, ferme au-delà de 25 % de la hauteur ou geste rapide, sinon retour animé ; la fiche joueur, au-dessus, se ferme seule). **Propriété du geste** : dès que le geste est reconnu comme un glissement de feuille, il le possède jusqu'au relâchement : `touchmove` non passif avec `preventDefault()` (seulement pendant un glissement actif), `overflow-y: hidden` posé sur le conteneur et `scrollTop` rétabli à chaque mouvement, translateY bornée à >= 0 ; remonter le doigt pour annuler ne fait donc pas défiler le contenu. Un geste qui ne devient pas un glissement (défilement vers le haut, horizontal) reste natif. `prefers-reduced-motion` désactive les transitions.
- **Lot 1 d'audit (22/12/2026)** : `fetchJsonBrut` (404 / 410 = `null`, panne = exception) + `cachePromesses` : une absence avérée reste en cache, une panne non (dCache, palmaresCache, statsCache…) ; `fcJsonE` = `fcJson` qui rejette sur panne. `closePlayer` / `pjOuvrir` appellent `syncBodyLock`, Échap ferme aussi `compte-modal` (`window.cptFermer`) ; `routeBase` compare les sous-paramètres (`sousParamsChanges`).
  Règles typographiques communes : `nfx(v, 1)` pour toute note affichée, `premier()` (« 1er ») sur les dates, `plu(n)` (pluriel dès 2), espace insécable U+00A0 devant `%`, `€`, `M€`, `k€` (`euros`, `fmtStatC`), et UNE règle d'ex æquo `classerEx` / `rangsEx` / `departagerEx` (valeur strictement identique = rang du premier + « = », ordre alphabétique) pour toutes les listes classées.
  Contrastes : texte `#0b0f17` sur les aplats `--c-accent` (tous >= 5,1) ; titres à ⓘ en flex (`.gn-bloc h4`, `.ps-section h4`, `h3.cs-grp`, `h2.section-title`) ; `equipeTypeAjuster` couvre tous les `.et-pitch` (observateur) ; fondu `defilFondu` sur `.tr-chips` / `.cl-chips` ; en-tête et barre du bas alignés sur la colonne de 680 px. Essai : `node tools/test_lot1_ui.js <url> <dossier> [donnees/]`.

## Complément des matchs (`enrichir_matchs.py`, 13/12/2026)

- **Objet** : compléter la Ligue 2 (`fl2`, prioritaire) et toutes les compétitions dépourvues de notes joueurs, de momentum, de stats par mi-temps et/ou de buts attendus (`xG`) : `fl2`, `bel`, `tur`, `aut`, `gre`, `nor`, `por`, `ned` (championnats) ; `tdc`, `cdf` (coupes nationales) ; `ucl`, `uel`, `uecl` (tours préliminaires des soirées) ; `euro`, `ldn`, `cdm`, `cdmc`, `ci`, `can`, `copa`, `lib`, `sud`, `acle`, `acl2`, `cafcl`, `cafcc` (internationales).
- **Sources autorisées (accords écrits)** : FotMob SSR (`/leagues/<id>/fixtures/x`, `/match/<id>`) + CDN brut Opta `data.fotmob.com/webcl/ltc/gsm/<id>_en_gen.json.gz` (jamais `/api/*`), LFP (`ma-api.ligue1.fr` en repli pour `fl2`/`tdc`) et 365Scores (`webws.365scores.com`, notamment xG pour `sud`/`acle`/`cafcl`/`ci` et stats de `cafcc`). Rapprochement strict match (`±1 j`, score exact, équipes concordantes, candidat unique) et joueurs (conservation des identifiants `espn-*`).
- **Règle impérative (calcul interne uniquement)** : les notes des joueurs sont TOUJOURS calculées en interne par `ratings.rate_matches(...)` à partir des statistiques individuelles brutes converties, et le momentum est TOUJOURS calculé en interne par `uefa.compute_momentum(...)` à partir des tirs (`shotmap`/`ltc`) et actions horodatées (`ltc`, avec polarité inversée des `corner` prise en compte et garde-fou `>= 25` actions et `>= 2` familles d'actions). Aucune note externe ni aucun momentum externe n'est jamais copié.
- **Invariants données & UI (`index.html`)** : `xg*` strictement réservés à `stats["all"]` (jamais dans `1st`/`2nd`) ; les faux `xG = 0.0 / 0.0` ESPN sont remplacés ; `"flux": "reduit"` est levé dès que le match réunit notes internes (`>= 14` joueurs) et momentum interne ; `notes_source`, `momentum_source` et `xg_source` sont affichés dans les info-bulles.
- **Branchements et CI** : appels non bloquants dans `run_ligues.py`, `coupes_nationales.py`, `internationales.py`, et repli `ajouter_xg_soiree` dans `reconstitution.py` (`completer_xg`). Rattrapage hebdomadaire et reprenable via `.github/workflows/enrichir_matchs.yml` (`donnees-football`, cache `championnats/enrichissement/cache.json`).

**Surveillance des battements (décision 9A, `serveur-notifs/src/declencheur.js`)** : après les notifications et sur leur budget restant, le cron du Worker vérifie un dépôt par minute (chacun toutes les 10 min) et relance son `battement.yml` s'il n'est ni en file ni en cours
(une tentative par 30 min et par dépôt) ; secret facultatif `JETON_GITHUB` du dépôt -> `GITHUB_JETON` du Worker (absent = inactif et silencieux), état dans `/sante` (`declencheur`). Aucune règle métier dans le Worker : elles restent dans les veilles. Mode d'emploi : `docs/application_android.md` § Surveillance des collectes.

## Lot 4 d'audit : logos, liens, accessibilité (22/12/2026, `tools/test_lot4_ui.js`)

- **Logos et liens seulement sur identifiant PROUVÉ** : `pjClubHtml` (option `drapeau` : en compétition internationale le club garde le drapeau de son pays), `finaleClub` (palmarès Général), `ligneeHtml` / `drapeauNation` (lignées de nations), `advIdent` (adversaire du prochain match, « Journée » sans numéro masquée), `clubTransfertsHtml` (joueur lié par `liens.json` / préfixe `fm-`), `tmRecLier` (records Transfermarkt : nom lié si `liens.json` + index de recherche le prouvent), écusson `.et-club` de l'équipe type. Distinctions, Soulier d'or, compositions Transfermarkt : noms seuls dans les données = aucun logo ni lien (jamais par nom).
- **Zones sûres** : `viewport-fit=cover` ; `--sai-t/b/l/r = max(env(...), var(--safe-area-inset-*))` (variable injectée par Capacitor OU env, jamais la somme) ; utiliser ces variables, plus `env(safe-area-inset-*)` en direct. **Zones tactiles** : `::after` invisibles de 44 px sur `.btn-close` (vertical seulement : ↻ collé à gauche), `.info-btn`, `.tm-mv` (logos fusionnés sous 44 px).
- **Feuilles** : `role=dialog aria-modal` sur toutes, onglets `tablist/tab/aria-selected` posés par le bloc `ACCESSIBILITÉ DES FEUILLES` (piège de Tab sur la feuille du dessus ↻ compris, retour du focus au déclencheur, `:focus-visible`, `prefers-reduced-motion` global). `tmRevProm` est dans `actuTable()`. Légende `.tm-leg` rangée dans l'ⓘ.
