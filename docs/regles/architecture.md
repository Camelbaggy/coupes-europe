# Architecture, workflows, calculs, data.json, IA, notes

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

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

## Résumés IA (`agents_flash.py`)

- `build_match_dossier` est la **seule** source de faits donnée au modèle : date en toutes lettres, score à la
  pause (seulement si les buts reconstitués égalent le score officiel), actions UEFA traduites, joueurs en vue
  (issus des notes), phases de domination (dérivées du momentum), stats, fil ESPN, classement.
- Rédacteur sur Flash, contrôleur sur Flash-Lite (quotas séparés sur l'offre gratuite) ; 3 essais avec le retour du
  contrôleur ; HTTP 429 → modèle suivant ; budget global `AI_BUDGET_SECONDS` (900 s par défaut) ; sinon
  `build_deterministic_fallback_summary`. Les modèles sont découverts via ListModels (ne pas coder d'identifiant
  en dur).
- Le quota Gemini gratuit s'épuise vite lors de tests répétés : privilégier `[sans-ia]`.

## Notes des joueurs (`ratings.py`)

Méthode détaillée dans la docstring du module et le README (Ball, Huynh & Varley 2025 + Wolf et al. 2020).
Points à préserver lors d'une modification : standardisation et calibrage **par compétition** ; calibrage
appliqué à la seule partie « statistiques » (buts, passes décisives et cartons ajoutés tels quels) ; gardiens sur
échelle fixe ; z-scores bornés à ±3 ; compression au-delà de 9 ; pas de note sous 10 min. Après tout changement,
vérifier dans les logs `[NOTES]` la moyenne (~6,9), l'écart-type (~0,75), l'équilibre entre postes et le taux
d'accord avec l'homme du match UEFA (renseigné pour les matchs de LDC uniquement).
**Homme du match de la page** (30/12/2026, demande du propriétaire) : `hommeDuMatch` d'`index.html` = celui de l'UEFA s'il existe, sinon la meilleure de nos notes (match terminé, 14 notés au moins ; ex aequo : équipe gagnante, minutes, somme des facteurs, identifiant ; jamais buts / passes en départage, ils défavorisaient défenseurs et gardiens, remarque du propriétaire). Calculé à l'affichage, jamais écrit dans les données (la validation des notes compare toujours au seul choix UEFA).
