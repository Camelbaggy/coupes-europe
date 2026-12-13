# Ajouter une nouvelle compétition au dashboard

Guide pas à pas pour intégrer un nouveau championnat national ou une nouvelle coupe nationale de bout en bout (collecte, normalisation, enrichissement interne, fiches clubs/joueurs, historique Wikipédia, interface web et workflows CI) et vérifier le déploiement en production.

---

## Vue d'ensemble des deux dépôts

| Dépôt | Rôle | Règles principales |
|---|---|---|
| [`Camelbaggy/coupes-europe`](https://github.com/Camelbaggy/coupes-europe) | **Tout le code** : scripts Python (bibliothèque standard uniquement, exécutés en **Python 3.11** en CI), [`index.html`](../index.html) (HTML/CSS/JS vanilla inline sans étape de build), tests [`tools/`](../tools). | Lire [`CLAUDE.md`](../CLAUDE.md) avant toute modification. Tout en français (code, journaux, commits, UI). |
| [`Camelbaggy/donnees-football`](https://github.com/Camelbaggy/donnees-football) | **Données uniquement** : JSON servis par GitHub Pages, générés et poussés par les workflows GitHub Actions qui exécutent le code de `coupes-europe`. | Ne jamais committer de données générées à la main ; ne modifier ici que `.github/workflows/*.yml` et `.github/scripts/publier.sh`. |

---

## 1. Choix de la source, règles non négociables et sondes préalables

### Règles non négociables

1. **Zéro valeur inventée** : un champ absent reste absent (`None` / omis). Ne jamais inventer un score, un buteur, une minute, une journée, une statistique ou un classement.
2. **Notes et momentum 100 % internes** :
   - Les notes des joueurs sont calculées par [`ratings.py`](../ratings.py).
   - Le momentum est calculé par [`uefa.compute_momentum`](../uefa.py) (en Python) et par le bloc `MOMENTUM` d'[`index.html`](../index.html) (en JavaScript).
   - **Interdiction absolue** de recopier les notes joueurs ou le momentum calculés par FotMob ou 365Scores. Ces sources servent uniquement à compléter les actions et statistiques détaillées manquantes (ou les xG).
3. **Flux réduit vs flux complet** : si la source principale ne fournit que les actions clés (ou moins de `MIN_ACTIONS_MOMENTUM = 25` actions sans stats détaillées), déclarer `"flux": "reduit"` dans [`ligues.py`](../ligues.py) / [`coupes_nationales.py`](../coupes_nationales.py) et reporter la clé dans `FLUX_REDUIT_CLES` d'[`index.html`](../index.html). L'enrichissement pourra ensuite lever la limite match par match dès que les données détaillées requises sont complètes.
4. **Endpoints autorisés (accords écrits requis)** :
   - **ESPN** (prioritaire s'il couvre la compétition et son calendrier) via `site.api.espn.com`, `site.web.api.espn.com`, `sports.core.api.espn.com`.
   - **FotMob** ([`fotmob_ligues.py`](../fotmob_ligues.py), [`enrichir_matchs.py`](../enrichir_matchs.py), [`photos_joueurs.py`](../photos_joueurs.py)) : uniquement via le SSR HTML (`__NEXT_DATA__` sur les pages `/leagues/<id>/...` et `/teams/<id>/squad/...`) et le CDN `data.fotmob.com/webcl/ltc/gsm/`. **Ne jamais appeler les endpoints `/api/*` de FotMob** ni contourner de contrôle anti-bot / CAPTCHA / WAF.
   - **Compléments** : LFP (compétitions françaises), 365Scores (en repli dans [`enrichir_matchs.py`](../enrichir_matchs.py)), Transfermarkt CC0 + Reep ([`transfermarkt.py`](../transfermarkt.py)), ligues officielles (`lfp`, `pl`, `laliga`, `seriea`) dans [`photos_joueurs.py`](../photos_joueurs.py), Wikipédia / Wikidata pour l'encyclopédie, les journées et l'historique.
5. **Séparation stricte des identifiants** : préfixer tous les identifiants de matchs, clubs et joueurs par la source (`espn-<id>` ou `fm-<id>` via [`prefixe_id`](../ligues.py#L132-L134)). Ne jamais réutiliser un identifiant brut d'une source sur une autre.

### Sondes préalables à mener avant d'écrire le code

Avant d'ajouter une compétition, vérifier sur quelques matchs récents, à venir et passés :

1. **Identifiants et disponibilité** :
   - Slug ESPN (ex. `eng.2`, `bra.1`, `ger.dfb_pokal`), et à défaut (ou en complément) l'ID FotMob (`fm_id`) et l'ID 365Scores (`s365_id`).
2. **Profondeur des données** :
   - Le flux principal donne-t-il les actions Opta complètes (`plays`), les stats joueurs détaillées, les `xG` ? Sinon, quel sous-ensemble manque (`notes`, `momentum`, `mi_temps`, `xg`) et quelle source complémentaire (`fm`, `lfp`, `s365`) les fournit ?
3. **Rythme calendaire** :
   - Saison à cheval sur deux années civiles (`2026-27`, défaut) ou saison sur l'année civile (`"annee_civile": True`, ex. `nor`, `bra`, `arg`, `mls`, `kor`, `ofcpl`, `nzl`) ; transition éventuelle dans l'historique (`"annee_civile_jusqua"` dans [`historique_classements.py`](../historique_classements.py#L160)).
4. **Structure sportive et règlementaire** :
   - Critères officiels de départage au classement (à refléter prudemment dans [`classement_ligue.py`](../classement_ligue.py#L36-L55) : `points`/`gd`/`gf`, `h2h` seulement si documenté et sûr, sinon `["points"]` pour laisser les ex æquo visibles).
   - Présence de plusieurs poules / conférences / tournois Apertura-Clausura (`poules` dans le classement courant et l'historique).
   - Pour une coupe nationale : à quel tour entrent les clubs de 2e division (`tours_inclus` ou `tours_exclus` dans [`coupes_nationales.py`](../coupes_nationales.py#L47-L61)) ?
   - Compétition multi-pays (ex. `ofcpl` en Océanie) : vérifier l'attribution du pays par club.
5. **Sources encyclopédiques et historiques** :
   - Modèles de titres Wikipédia FR (`fr`) et locaux (`local`) pour [`historique_classements.py`](../historique_classements.py), page Wikipédia de palmarès pour [`finales_wiki.py`](../finales_wiki.py), et disponibilité des journées Wikipédia pour [`journees_wiki.py`](../journees_wiki.py) (sinon déduction via [`journees_ordre.py`](../journees_ordre.py)).
6. **Famille de collecte** :
   - Affecter la clé à `SECONDAIRES`, `AMERIQUES`, `MONDE` (jamais à `PRINCIPAUX` sans demande explicite du propriétaire, car `PRINCIPAUX` déclenche notifications et alertes d'échec) ou aux coupes nationales.

---

## 2. Checklist complète dans `Camelbaggy/coupes-europe`

### A. Collecte, calendrier, journées et classement

| Fichier | Modifications à effectuer |
|---|---|
| [`netutil.py`](../netutil.py) | Vérifier `FLAG_CODES` : ajouter tout code pays FIFA/UEFA (équipes ou nationalités de joueurs) manquant avec son code ISO `flagcdn.com`. |
| [`ligues.py`](../ligues.py) | Ajouter le championnat dans `LIGUES` (`slug` ESPN ou `"source": "fotmob"`, `fm_id`, `s365_id` si connus, `name`, `short_name`, `country`, `country_name`, `confederation`, `"annee_civile": True` si applicable, `"flux": "reduit"` si flux partiel). Ajouter la clé dans la liste famille correspondante (`SECONDAIRES`, `AMERIQUES` ou `MONDE`, ou créer une nouvelle entrée dans `FAMILLES`). |
| [`fotmob_ligues.py`](../fotmob_ligues.py) | Si `"source": "fotmob"`, vérifier : le mapping d'identifiant (`_fm_league_id`), la saison (`saison_fotmob`), le parseur de classement (`_parser_bloc_table` / `_parse_table_rows`, notamment pour les tableaux composites ou multi-poules), la résolution pays des clubs multi-pays (`_resoudre_code_pays`) et l'extraction effectif (`effectif`, `meta_equipe`). |
| [`run_ligues.py`](../run_ligues.py) | Vérifier l'ordre des journées (Wikipédia via [`journees_wiki.py`](../journees_wiki.py) ou déduction déterministe via [`journees_ordre.calculer`](../journees_ordre.py#L38)) et le bon appel à `stats_saison` -> [`stats_competition.py`](../stats_competition.py). |
| [`journees_wiki.py`](../journees_wiki.py) & [`journees_ordre.py`](../journees_ordre.py) | Ajouter la page Wikipédia des journées dans `PAGES` / `SECOURS` si elle existe, sinon vérifier que la compétition passe par `journees_ordre.calculer` (compatible `espn_id` et `fm_id` via `_mid`). |
| [`classement_ligue.py`](../classement_ligue.py) | Ajouter la clé dans `CRITERES` selon le règlement officiel vérifié (`["points", "gd", "gf"]`, `["points", "h2h", "gd", "gf"]`, ou `["points"]` si incertain / multi-phases). |
| [`veille_ligues.py`](../veille_ligues.py) | Pour un championnat : `passage_famille` lit automatiquement `ligues.FAMILLES` (vérifier si une nouvelle famille est ajoutée). Pour une coupe nationale : ajouter la clé dans `COUPES_NATIONALES`. |

### B. Coupes nationales et notifications (si applicable)

| Fichier | Modifications à effectuer |
|---|---|
| [`coupes_nationales.py`](../coupes_nationales.py) | Ajouter l'entrée dans `COUPES` (`slug`, `nom`, `court`, `country`, `country_name`, `flux`, `tours_inclus` ou `tours_exclus` pour démarrer au tour d'entrée des clubs de D2, `ligues_pro`, `labels_pro`). Compléter `TOURS` / `TOURS_ORDRE` si ESPN utilise de nouveaux slugs de tour, et `DEBUT_RECONSTITUTION` si la saison démarre à une date particulière. Laisser `COUPES_FR` inchangé (`["cdf", "tdc"]`) sauf demande explicite. |
| [`niveaux_coupes.py`](../niveaux_coupes.py) | Ajouter dans `PAGES_NIVEAUX` / `ELIMINATION` uniquement si Wikipédia FR publie de façon homogène les divisions des petits clubs (sinon ne rien inventer). |
| [`notification_jour.py`](../notification_jour.py) & [`direct_clubs.py`](../direct_clubs.py) | Vérifier que seules les compétitions françaises notifiées (`COUPES_FR` / `PRINCIPAUX`) restent dans le périmètre des notifications quotidiennes et des alertes en direct. |

### C. Enrichissement et statistiques de compétition

| Fichier | Modifications à effectuer |
|---|---|
| [`enrichir_matchs.py`](../enrichir_matchs.py) | Ajouter la clé dans `COMPETITIONS["championnats"]` ou `COMPETITIONS["coupes"]` (ou `"internationales"`) avec les IDs sources autorisés (`fm: [...]`, `s365: [...]`, `lfp: ...`) et `besoins` (`{"notes", "momentum", "mi_temps", "xg"}` ou sous-ensemble réel manquant). Vérifier que l'enrichissement injecte uniquement les actions/stats et lance le recalcul interne via [`_recalculer_notes_liste`](../enrichir_matchs.py) et [`uefa.compute_momentum`](../uefa.py). |
| [`stats_competition.py`](../stats_competition.py) | Vérifier que l'agrégation `stats.json` (classement joueurs, équipes types, moyenne compétition) supporte la famille et les IDs (`espn-*`, `fm-*`). |

### D. Fiches clubs, fiches joueurs, photos, recherche & fil

| Fichier | Modifications à effectuer |
|---|---|
| [`fiches_ligues.py`](../fiches_ligues.py) | Vérifier que la collecte des effectifs et la construction des fiches clubs (`championnats/clubs/<pref><cid>.json`) et de `championnats/clubs/index.json` prennent en charge le préfixe (`espn-` vs `fm-`) et appellent correctement `finales_wiki`, `distinctions`, `palmares_effectifs`, `transfermarkt`, `photos_joueurs`, `recherche_joueurs` et `fil_joueurs` (`championnats/saisons.json` est quant à lui écrit par [`run_ligues.py`](../run_ligues.py)). |
| [`encyclo_ligues.py`](../encyclo_ligues.py) | Ajouter la langue Wikipédia locale dans `LANG_SOURCES` si nécessaire. Vérifier `_resoudre_cid_ligne` (qui accepte `espn-*` et `fm-*`) et `_lignes_saison` (qui agrège `rows` et `poules`) pour relier `liens_historique.json` et `championnats_hist`. |
| [`photos_joueurs.py`](../photos_joueurs.py) | Ajouter la clé dans `LIGUES_ORDRE` et vérifier l'enrichissement des portraits complémentaires (`lfp`, `pl`, `laliga`, `seriea`, `tm`, `fotmob`). |
| [`palmares_joueurs.py`](../palmares_joueurs.py), [`fil_joueurs.py`](../fil_joueurs.py), [`recherche_joueurs.py`](../recherche_joueurs.py) | Vérifier qu'aucun filtre ou drapeau en dur n'écarte les clubs/matchs de la nouvelle compétition (ex. identifiants `fm-*`, compétitions multi-pays, parcours multi-divisions). |

### E. Historique des classements et palmarès des coupes

| Fichier | Modifications à effectuer |
|---|---|
| [`historique_classements.py`](../historique_classements.py) | Ajouter la clé dans `LIGUES` (`slug` ESPN ou `fm_id` FotMob, `nom`, `debut`, `fr`, `local`, `v3`, et selon le cas `"annee_civile": True`, `"annee_civile_jusqua"`, `"autoriser_poules": True`, `"sections_mode": "toutes"`). Tester les saisons anciennes (Wikipédia) et modernes (ESPN/FotMob + transclusions). |
| [`finales_wiki.py`](../finales_wiki.py) | Pour une coupe (nationale ou continentale), ajouter la clé dans `PAGES` (`titre`, `nom`, `section`, `gras`, `sous_sections`, `tous_tableaux`, `saison`, `controle`) et vérifier le parsing sur la page Wikipédia FR actuelle. |

### F. Interface utilisateur (`index.html`) et tests Playwright

Dans [`index.html`](../index.html) :

1. **CSS** : ajouter la variable de couleur `--accent-<cle>` (en veillant au contraste sur fond sombre/clair) et vérifier l'affichage multi-poules (`.hs-poule`, `.comp-conf`).
2. **Registres JS (garder une parité exacte avec Python)** :
   - `COMP_FULL`, `NOM_LIGUE`, `SIGLES_COMP`, `FIL_COURT`, `SLUG_ESPN`.
   - `DRAPEAU_LIGUE` et `drapeauLigue()` (ex. `oceanie.svg` si confédération OFC).
   - Championnats : `LIGUE_CHAMP` / `LIGUE_MAJEURS` / `LIGUE_AUTRES` / `LIGUE_KEYS`, `LIGUES_ANNEE_CIVILE`, `CRITERES_LIGUE`, `CONF_COMP` (ne pas se reposer sur un fallback `'UEFA'` implicite), `CONTINENTS` / `CONT_STYLE` / `ordreChampionnats()`.
   - Coupes nationales : `NAT_MAJEURS` / `NAT_AUTRES` / `NAT_KEYS`, `TOURS_NAT`, `FINALES_NAT`.
   - **Parité obligatoire** : `FLUX_REDUIT_CLES` doit égaler exactement `{k for k in ligues.LIGUES if ligues.flux_reduit(k)}` après `coupes_nationales.enregistrer()` (championnats et coupes nationales à `"flux": "reduit"`).
3. **Logique d'affichage & requêtes** :
   - `estIdClubLigue()` : doit reconnaître `espn-` et `fm-`.
   - `poulesDe()` / `histSaisons()` / `generalLigueHtml()` / `histLigueHtml()` : affichage des conférences / groupes / phases dans l'onglet Général et l'historique.
   - `loadLigueIndex()` : s'assurer que le court-circuit sur `saisons.json` (si non vide et ne contenant pas `k`) empêche les requêtes `404` inutiles au chargement.
   - `loadClub()`, `fm_entraineur`, `nationaliteFr()`, `renderCompetitions()`, `renderHistoire()` : vérifier le rendu de la fiche club, des entraîneurs, des palmarès Wikipédia (`FINALES_NAT`) et du groupement par confédération.
4. **Tests UI Playwright** (`tools/`) :
   - Mettre à jour [`tools/test_recherche_competitions_ui.js`](../tools/test_recherche_competitions_ui.js), [`tools/test_navigation_ui.js`](../tools/test_navigation_ui.js) et, pour les coupes nationales, [`tools/test_coupes_nationales_ui.js`](../tools/test_coupes_nationales_ui.js) (plus [`tools/test_fiche_competition_ui.js`](../tools/test_fiche_competition_ui.js) selon les écrans couverts).

---

## 3. Workflows et publication dans `Camelbaggy/donnees-football`

### Script de publication

- [`.github/scripts/publier.sh`](https://github.com/Camelbaggy/donnees-football/blob/main/.github/scripts/publier.sh) effectue `git add` sur `championnats/`, `internationales/`, `coupes/` et les fichiers d'état (`etat_championnats.json`, `etat_secondaires.json`, `etat_ameriques.json`, `etat_monde.json`, `etat_internationales.json`, `etat_coupes_nationales.json`).
- Si une **nouvelle famille** est ajoutée dans `ligues.FAMILLES`, ajouter son fichier `etat_<famille>.json` dans `publier.sh` et créer le workflow `collecte_<famille>.yml` associé.

### Workflows à mettre à jour et groupes de concurrence

| Workflow | Rôle | Groupe de concurrence (`cancel-in-progress: false`) | À vérifier lors d'un ajout |
|---|---|---|---|
| `collecte_championnats.yml` | Collecte + fiches (`PRINCIPAUX`) | `championnats` | Laisser réservé aux ligues notifiées (`fl1,fl2,pl,liga,sa,bl`). |
| `collecte_secondaires.yml` | Collecte + fiches (`SECONDAIRES`) | `championnats-secondaires` | Mettre à jour le défaut/description `inputs.ligues` et `--ligues` de secours. |
| `collecte_ameriques.yml` | Collecte + fiches (`AMERIQUES`) | `championnats-ameriques` | Mettre à jour `inputs.ligues` et le secours dans le `run:`. |
| `collecte_monde.yml` | Collecte + fiches (`MONDE`) | `championnats-monde` | Mettre à jour `inputs.ligues` et le secours dans le `run:`. |
| `collecte_coupes_nationales.yml` | Collecte + programme + fiches coupes | `coupes-nationales` | Mettre à jour `inputs.coupes` si nécessaire. |
| `battement.yml` / `veille_secours.yml` | Veille (`veille_ligues.py --boucle 330` / `--une-fois`, cron `37 * * * *`) | `battement` / `veille-secours` | Vérifier la liste de clés ou nouvelles familles déclenchées. |
| `reconstitution_championnats.yml` | Reprise des jours passés (`run_ligues.py --reconstituer --budget-min 40`) | **`championnats`** | Mettre à jour description/options `inputs.ligues`. Attention : partage `group: championnats` ! |
| `reconstitution_coupes_nationales.yml` | Reprise coupes (`coupes_nationales.py --reconstituer --budget-min 40`) | `coupes-nationales` | Mettre à jour `inputs.coupes` par défaut. |
| `historique_classements.yml` | Historique Wikipédia + ESPN/FotMob (`--budget-min 40`) | `historique-classements` | Mettre à jour la liste par défaut des ligues dans `inputs.ligues` et le `run:`. |
| `enrichir_matchs.yml` | Complément actions/stats/xG (`enrichir_matchs.py`, cron `45 5 * * 2`) + `fiches_ligues.py` | `enrichissement` | Vérifier les options `famille` / `cibles` et le recalcul des fiches. |
| `photos_joueurs.yml` | `transfermarkt.py` + `photos_joueurs.py` (cron `15 7 * * 1`) | **`championnats`** | Partage `group: championnats` : ne pas lancer en parallèle des reconstitutions championnats. |

> [!TIP]
> Tous les workflows manuels (`workflow_dispatch`) disposent d'un input `ref` (défaut `main`) permettant de tester une branche de `Camelbaggy/coupes-europe` avant son merge, si besoin.

---

## 4. Validation locale complète (avant merge)

Exécuter systématiquement l'ensemble des vérifications ci-dessous depuis la racine de [`Camelbaggy/coupes-europe`](..) (et de [`Camelbaggy/donnees-football`](https://github.com/Camelbaggy/donnees-football) pour les workflows) :

```bash
# 1. Compilation statique (compatibilité Python 3.11)
python3 -m py_compile *.py tools/*.py

# 2. Suites de tests unitaires hors ligne (modules disposant de --test)
for m in fotmob_ligues.py classement_ligue.py veille_ligues.py coupes_nationales.py \
         niveaux_coupes.py notification_jour.py direct_clubs.py enrichir_matchs.py \
         fiches_ligues.py encyclo_ligues.py historique_classements.py finales_wiki.py \
         photos_joueurs.py stats_competition.py fil_joueurs.py recherche_joueurs.py palmares_joueurs.py; do
  python3 "$m" --test
done

# 3. Parité Python / JS du momentum et de FLUX_REDUIT_CLES (avec Node)
python3 tools/test_momentum_parite.py
```

Contrôles complémentaires :

1. **Syntaxe JavaScript inline d'`index.html` et parité `FLUX_REDUIT_CLES`** :
   - Extraire les balises `<script>` d'[`index.html`](../index.html) et les passer dans `new vm.Script(...)` sous Node pour vérifier zéro erreur de syntaxe.
   - Vérifier que `FLUX_REDUIT_CLES` côté JS correspond exactement à `{k for k in ligues.LIGUES if ligues.flux_reduit(k)}` après `coupes_nationales.enregistrer()`.
2. **Validation statique des workflows `donnees-football`** :
   - Vérifier la syntaxe YAML de tous les `.github/workflows/*.yml` (ex. `ruby -ryaml -e 'Dir[".github/workflows/*.yml"].each{|f| YAML.load_file(f)}'`) et `bash -n .github/scripts/publier.sh`.
   - Exécuter `python3 ../coupes-europe/tools/verifier_workflows.py` depuis `donnees-football` pour contrôler chaque bloc `run:` via `bash -n` (nécessite `PyYAML`, sinon extraire les `run:` en script).
3. **Tests Playwright mobile (`390x844`)** :
   - Servir `coupes-europe` avec un serveur HTTP local (lecture seule sur un clone local de `donnees-football` ou fixtures ; **attention** : ne jamais pointer [`tools/serveur_essai.py`](../tools/serveur_essai.py) en écriture sur le dépôt `donnees-football` propre).
   - Exécuter :
     ```bash
     node tools/test_recherche_competitions_ui.js http://127.0.0.1:<PORT> /tmp/caps_rech
     node tools/test_navigation_ui.js http://127.0.0.1:<PORT> /tmp/caps_nav
     node tools/test_coupes_nationales_ui.js http://127.0.0.1:<PORT> /tmp/caps_nat
     ```
   - Ajouter un contrôle ciblé sur les nouvelles compétitions (ouverture des accordéons de confédération, ouverture d'une fiche compétition, classement/poules, onglet Histoire pour les coupes, aucune erreur console ni requête réseau 404 parasite). Arrêter le serveur de test en fin d'exécution.

---

## 5. Séquence de mise en production et audit

Respecter cet ordre strict pour éviter les échecs de branche ou les collisions de concurrence :

1. **Merger la PR dans `Camelbaggy/coupes-europe`** (`main` en premier, car les workflows de `donnees-football` utilisent `ref: main` par défaut).
2. **Merger la PR dans `Camelbaggy/donnees-football`** (`main`).
3. **Lancer `historique_classements.yml`** (`gh workflow run historique_classements.yml --repo Camelbaggy/donnees-football`) : s'auto-relance par tranches de 40 min jusqu'à `0 à reprendre` ; produit `championnats/historique/*.json` et `index.json`.
4. **Lancer les reconstitutions** (séparer les lots de ligues si besoin pour rester lisible) :
   - `reconstitution_championnats.yml` avec l'input `ligues` contenant les nouvelles ligues.
   - `reconstitution_coupes_nationales.yml` avec l'input `coupes` (si des coupes ont été ajoutées).
   - **Attendre la fin complète de toutes les passes auto-relancées** avant de passer à l'étape suivante (`reconstitution_championnats.yml` monopolise `group: championnats` tant que la chaîne continue).
5. **Lancer `enrichir_matchs.yml`** (`famille=tous`, ou ciblé sur les nouvelles clés) pour compléter les actions, stats détaillées, mi-temps, xG et recalculer notes internes + momentum interne + `fiches_ligues`.
6. **Lancer `photos_joueurs.yml`** (`forcer=true`) une fois les reconstitutions terminées (libère `group: championnats`).
7. **Consolidation finale & audit sur `origin/main` de `donnees-football`** :
   - Si les effectifs / historiques / photos ont été publiés en plusieurs vagues, relancer un passage de collecte/fiches afin que `championnats/clubs/index.json`, `championnats_hist`, `palmares`, `fil_joueurs` et `recherche_joueurs` soient synchronisés.
   - Mettre à jour le clone local (`git pull origin main`) et auditer chaque nouvelle compétition :
     - Présence de `championnats/saisons.json`, `championnats/<lg>/<saison>/index.json`, `championnats/<lg>/<saison>/stats.json`, `championnats/historique/<lg>.json` (ou `coupes/<cle>/<edition>/...`).
     - Fiches clubs créées dans `championnats/clubs/` et référencées dans `championnats/clubs/index.json`.
     - Couverture des matchs : pourcentage avec notes joueurs internes, momentum interne, stats par mi-temps, `xG`, et pourcentage de photos joueurs non nulles.
     - Zéro erreur silencieuse dans les journaux GitHub Actions (`conclusion == success`).

---

## 6. Pièges connus et résolution

| Piège observé | Symptôme | Résolution appliquée dans le code |
|---|---|---|
| **Endpoints `/api/*` de FotMob bloqués** | Erreurs HTTP / blocage anti-bot sur appels directs API FotMob. | Passer exclusivement par le HTML SSR (`__NEXT_DATA__` sur `/leagues/...` et `/teams/<tid>/squad/...`) et par `data.fotmob.com/webcl/ltc/gsm/` ([`fotmob_ligues.py`](../fotmob_ligues.py), [`enrichir_matchs.py`](../enrichir_matchs.py)). |
| **Structures FotMob atypiques** | Saison absente, table non trouvée (ex. `kor`), titulaires sans stats (ex. `mar`), mauvais pays d'un club (ex. `ofcpl`). | Lire `pageProps.details.selectedSeason` pour les calendriers, gérer `table[0].data.tables` pour les classements composites, tolérer `playerStats: {}` sur les titulaires présents, et résoudre le code pays par club (`_resoudre_code_pays`) plutôt que le pays de la ligue. |
| **Mélange d'identifiants `espn-*` vs `fm-*`** | Fiche club écrasée ou non reliée, mauvais lien dans l'historique ou les fiches joueurs. | Toujours conserver le préfixe complet `espn-<id>` / `fm-<id>` dans [`fiches_ligues.py`](../fiches_ligues.py) (`_resoudre_cid_ligne` dans [`encyclo_ligues.py`](../encyclo_ligues.py)) et dans `estIdClubLigue()` d'[`index.html`](../index.html). |
| **En-têtes Wikipédia courts & transclusions** | Saisons historiques classées « illisibles » alors que le tableau existe sur Wikipédia FR/EN. | Dans [`historique_classements.py`](../historique_classements.py), `_entete` accepte `"bp"`/`"bc"` (longueur 2) sur `fr`, `_candidats_transclusion` suit les tableaux transclus (pages EN modernes), et `autoriser_poules` + `sections_mode` gèrent Apertura/Clausura et poules multiples. |
| **Rafale de requêtes 404 dans l'UI** | `loadLigueIndex` déclenche des dizaines de `fetch` 404 au chargement quand une ligue n'a pas encore de données. | Dans [`index.html`](../index.html), court-circuiter `loadLigueIndex` dès que `saisons.json` est chargé, non vide et ne contient pas la clé `k`. |
| **Désynchronisation `FLUX_REDUIT_CLES` ou fallback `'UEFA'` hardcodé** | Échec de [`tools/test_momentum_parite.py`](../tools/test_momentum_parite.py) ou mauvaise confédération affichée. | Aligner `FLUX_REDUIT_CLES` avec Python et renseigner explicitement chaque clé dans `CONF_COMP` sans repli `'UEFA'` par défaut. |
| **Collisions de concurrence GitHub Actions** | `photos_joueurs.yml` ou `collecte_championnats.yml` bloqué ou retardé pendant une longue reconstitution. | `reconstitution_championnats.yml`, `collecte_championnats.yml` et `photos_joueurs.yml` partagent `group: championnats` (`cancel-in-progress: false`). Toujours lancer `photos_joueurs.yml` après la fin complète des chaînes de reconstitution. |
