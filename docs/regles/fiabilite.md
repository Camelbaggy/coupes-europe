# Fiabilité des passages, soirées, reconstitution

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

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
