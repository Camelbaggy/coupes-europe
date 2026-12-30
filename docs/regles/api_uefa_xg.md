# API UEFA, xG, complément des matchs

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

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

## Complément des matchs (`enrichir_matchs.py`, 13/12/2026)

- **Objet** : compléter la Ligue 2 (`fl2`, prioritaire) et toutes les compétitions dépourvues de notes joueurs, de momentum, de stats par mi-temps et/ou de buts attendus (`xG`) : `fl2`, `bel`, `tur`, `aut`, `gre`, `nor`, `por`, `ned` (championnats) ; `tdc`, `cdf` (coupes nationales) ; `ucl`, `uel`, `uecl` (tours préliminaires des soirées) ; `euro`, `ldn`, `cdm`, `cdmc`, `ci`, `can`, `copa`, `lib`, `sud`, `acle`, `acl2`, `cafcl`, `cafcc` (internationales).
- **Sources (accords écrits)** : FotMob SSR (`/leagues/<id>/fixtures/x`, `/match/<id>`) + CDN brut Opta `data.fotmob.com/webcl/ltc/gsm/<id>_en_gen.json.gz`, LFP (`ma-api.ligue1.fr` en repli pour `fl2`/`tdc`) et 365Scores (`webws.365scores.com`, notamment xG pour `sud`/`acle`/`cafcl`/`ci` et stats de `cafcc`). Rapprochement strict match (`±1 j`, score exact, équipes concordantes, candidat unique) et joueurs (conservation des identifiants `espn-*`).
- **Règle impérative (calcul interne uniquement)** : les notes des joueurs sont TOUJOURS calculées en interne par `ratings.rate_matches(...)` à partir des statistiques individuelles brutes converties, et le momentum est TOUJOURS calculé en interne par `uefa.compute_momentum(...)` à partir des tirs (`shotmap`/`ltc`) et actions horodatées (`ltc`, avec polarité inversée des `corner` prise en compte et garde-fou `>= 25` actions et `>= 2` familles d'actions). Aucune note externe ni aucun momentum externe n'est jamais copié.
- **Invariants données & UI (`index.html`)** : `xg*` strictement réservés à `stats["all"]` (jamais dans `1st`/`2nd`) ; les faux `xG = 0.0 / 0.0` ESPN sont remplacés ; `"flux": "reduit"` est levé dès que le match réunit notes internes (`>= 14` joueurs) et momentum interne ; `notes_source`, `momentum_source` et `xg_source` sont affichés dans les info-bulles.
- **Branchements et CI** : appels non bloquants dans `run_ligues.py`, `coupes_nationales.py`, `internationales.py`, et repli `ajouter_xg_soiree` dans `reconstitution.py` (`completer_xg`). Rattrapage QUOTIDIEN (hebdomadaire jusqu'au 30/12/2026 : avec le délai de 4 jours, un match du mardi n'était jamais retenté) et reprenable via `.github/workflows/enrichir_matchs.yml` (`donnees-football`, cache `championnats/enrichissement/cache.json`) ; il refait ensuite les notes d'intérêt (`interet.ecrire`). Une liste de matchs en cache n'est jamais réutilisée pour un match du jour même (`_liste_fraiche`).

**Surveillance des battements (décision 9A, `serveur-notifs/src/declencheur.js`)** : après les notifications et sur leur budget restant, le cron du Worker vérifie un dépôt par minute (chacun toutes les 10 min) et relance son `battement.yml` s'il n'est ni en file ni en cours
(une tentative par 30 min et par dépôt) ; secret facultatif `JETON_GITHUB` du dépôt -> `GITHUB_JETON` du Worker (absent = inactif et silencieux), état dans `/sante` (`declencheur`). Aucune règle métier dans le Worker : elles restent dans les veilles. Mode d'emploi : `docs/application_android.md` § Surveillance des collectes.
