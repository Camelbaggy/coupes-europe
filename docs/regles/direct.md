# Suivi en direct et momentum en direct

> Règles détaillées, sorties de `CLAUDE.md` (sommaire et règles prioritaires). Un renvoi « § X » désigne une section de `docs/regles/` ; « ce fichier » = `CLAUDE.md` + `docs/regles/`.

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
