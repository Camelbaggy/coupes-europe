# Commandes et essais

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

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
