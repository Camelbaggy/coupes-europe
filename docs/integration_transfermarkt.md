# Intégrer les données Transfermarkt au dashboard

Guide destiné à l'agent chargé de préparer et brancher les données Transfermarkt (tables CC0 historiques et compléments locaux préparés hors ligne avec [dcaribou/transfermarkt-scraper](https://github.com/dcaribou/Transfermarkt-scraper) / [2scraper/transfermarkt-scraper](https://github.com/2scraper/transfermarkt-scraper)), puis de les afficher dans le dashboard.
Accord de Transfermarkt obtenu par le propriétaire le 12/12/2026 ; crédit « Transfermarkt » obligatoire à l'affichage.

## 1. Les deux dépôts concernés

| Dépôt | Rôle |
|---|---|
| `Camelbaggy/coupes-europe` | **Tout le code** : collecteurs Python (bibliothèque standard seulement, Python 3.11), page `index.html` (CSS + JS inline, sans build). Lire son `CLAUDE.md` avant toute modification. |
| `Camelbaggy/donnees-football` | **Données seulement** (JSON servis par GitHub Pages : `https://camelbaggy.github.io/donnees-football/`). Écrites uniquement par ses workflows, qui exécutent le code de `main` de coupes-europe. Ne jamais y committer de données à la main. |

Règles du projet à respecter : tout en français (code, journaux, commits, interface) ; aucune valeur inventée (champ absent = absent) ;
aucun contournement de CAPTCHA, WAF ou contrôle d'accès (Tor, solveurs, proxies anti-bot interdits) ; aucun secret dans le code ni dans les données ;
ne pas committer `data.json`, `soirees/` ni `clubs/` à la main.

## 2. Architecture et tables lues (`transfermarkt.py` & `transfermarkt_matchs.py`)

`transfermarkt.py` (`REGLE = 2`) et `transfermarkt_matchs.py` lisent des tables CSV compressées (format **transfermarkt-datasets**, UTF-8, gzip) et produisent les fichiers lus par la page. L'ensemble est appelé en fin de `fiches_ligues.construire` (`--coupes`), jamais bloquant.

- **Source configurable** : variables d'environnement `TRANSFERMARKT_BASE` (défaut R2 `https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/data/`, figé en juin 2026) et `TRANSFERMARKT_SOURCE`.
- **Détection de version** (`version_distante`) : lit en priorité `<BASE>version.json` (`{version, source, fige}`), sinon se replie sur l'en-tête HTTP `Last-Modified` (et conserve `fige: "2026-06"` pour le miroir R2 figé).

### Colonnes lues (CSV UTF-8 compressé gzip)

| Table | Colonnes utilisées | Usage |
|---|---|---|
| `players.csv.gz` | `player_id`, `name`, `date_of_birth`, `url`, `sub_position`, `foot`, `height_in_cm`, `contract_expiration_date`, `international_caps`, `international_goals`, `city_of_birth`, `country_of_birth`, `image_url`, `current_club_id` | Lien joueur, `profil`, photo de dernier repli (hors `default.jpg`), vote club |
| `player_valuations.csv.gz` | `player_id`, `date`, `market_value_in_eur` | Historique joueur, valeur d'effectif, valeur comparée des XI |
| `transfers.csv.gz` | `player_id`, `transfer_date`, `transfer_season`, `from_club_name`, `to_club_name`, `transfer_fee`, `market_value_in_eur`, `transfer_type` (optionnelle) | Historique des transferts (`pret`, `fin_pret`, `libre`, `transfert`) |
| `appearances.csv.gz` | `player_id`, `game_id`, `date`, `competition_id`, `player_club_id`, `player_name`, `minutes_played`, `goals`, `assists`, `yellow_cards`, `red_cards` | Saisons passées + records historiques depuis 2012-13 |
| `clubs.csv.gz` | `club_id`, `name`, `url`, `coach_name` (optionnelle) | Nom des clubs + entraîneur de repli (fiche club uniquement) |
| `competitions.csv.gz` | `competition_id`, `name` | Traduit via `COMPS_FR` |
| `games.csv.gz` (optionnelle) | `game_id`, `competition_id`, `season`, `date`, `home_club_id`, `away_club_id`, `home_club_name`, `away_club_name`, `home_club_goals`, `away_club_goals`, `stadium`, `attendance`, `referee`, `home_club_formation`, `away_club_formation` | Affluences records + rapprochement matchs (`arbitre`, `affluence`, `formations`) |
| `game_lineups.csv.gz` (optionnelle) | `game_id`, `club_id`, `type`, `player_id`, `player_name`, `number`, `position` | `valeur_xi` (>= 9 titulaires valorisés par équipe) + compos flux réduit |
| `game_events.csv.gz` (optionnelle) | `game_id`, `club_id`, `minute`, `type`, `player_id`, `player_name`, `description` | Compléments événements sur matchs en flux réduit incomplets |
| `player_titles.csv.gz` (optionnelle) | `player_id`, `season`, `title`, `club_name` | Titres complémentaires fusionnés sans doublon dans `pjPalmares` |

## 3. Outil hors ligne et mise à jour sans contournement (`tools/preparer_transfermarkt.py`)

Le propriétaire n'ayant pas d'accès technique direct avec Transfermarkt et tout contournement anti-bot / CAPTCHA étant strictement interdit :
- Aucun scraping automatique protégé n'est exécuté en CI ; `dcaribou/transfermarkt-datasets` est en pause depuis juillet 2026 (blocage IP des runners et `/ceapi` interdit par `robots.txt`).
- `tools/preparer_transfermarkt.py` (Python stdlib uniquement) permet de **préparer et publier localement** une mise à jour propre à partir de fichiers légitimement collectés ou fournis :
  - Lecture d'exports `dcaribou` (`*.csv` / `*.jsonl`) et de sorties `2scraper/transfermarkt-scraper` (`club-squad`, `player`, `transfers` avec conversion `fee_type` -> `transfer_type`).
  - Fusion incrémentale sur les tables CC0 de référence (`--base`).
  - Contrôles anti-régression (`--valider` : en-têtes obligatoires, seuils minimaux de lignes).
  - Génération de `version.json` (`{version, source, fige: null}`) et publication sur une Release GitHub (`--publier-release <tag>` via `gh`), réutilisable immédiatement par `TRANSFERMARKT_BASE`.

### Sources externes étudiées et écartées (13/12/2026)

| Outil étudié | Décision | Raison |
|---|---|---|
| [JaseZiv/worldfootballR](https://jaseziv.github.io/worldfootballR/) (`worldfootballR_data`) | **Écarté** | Dépôt archivé et figé en septembre 2025, plus maintenu. |
| [moosterwegel/whoscored-opta-events-scraper](https://github.com/moosterwegel/whoscored-opta-events-scraper) | **Écarté** | Repose sur Chrome headless + Tor pour contourner les blocages WhoScored (exclu par les règles du projet). |

## 4. Rapprochements par preuve (aucune supposition)

- **Joueurs** (`transfermarkt.py -> relier`, étendu aux **3 sources** de `nos_joueurs` : championnats `espn-*.json`, clubs UEFA seuls `coupes/clubs/`, fiches internationales `internationales/fiches/`) :
  1. Identifiant Wikidata `P2446`, refusé si la date de naissance le contredit ;
  2. sinon date de naissance exacte au jour + nom concordant (`nom_concorde`), candidat unique.
- **Clubs** (`transfermarkt_matchs.py -> relier_clubs`) : au moins 3 joueurs reliés pointant vers le même `current_club_id` TM (>= 50 % des joueurs reliés du club), sans ex aequo.
- **Matchs** (`transfermarkt_matchs.py -> relier_matchs`) : date (±1 jour), deux clubs rapprochés par preuve, score identique, candidat unique dans `games.csv.gz`.

## 5. Fichiers produits (`championnats/transfermarkt/`)

- `liens.json` : `{source, version, fige?, regle: 2, q: {QID: id TM}, j: {id joueur: id TM}}`
- `joueurs/<NN>.json` (`NN = id TM % 64`) : `{id TM: {nom, url, photo?, profil?, valeurs, transferts, saisons, titres?}}`
- `records/<comp>.json` + `records/index.json` : top 20 `buteurs`, `passeurs`, `apparitions` et top 5 `affluences` depuis 2012-13 (`periode: {debut, fin, matchs}`).
- `clubs.json` : `{source, version, fige?, clubs: {id fiche: {tm_id, nb_preuves, total_relies, url?, entraineur?, valeur? [somme, n_val, n_eff, max_date]}}}`
- `matchs/<comp>-<saison>.json` : `{source, version, fige?, matchs: {match_id: {arbitre?, affluence?, formations?, valeur_xi? [v_dom, v_ext, n_dom, n_ext], complement?}}}`
- `etat.json` (inclut `photos`: `total`, `avec_photo_avant`, `ajoutees_tm`, `sans_photo_apres`, `pct_sans_photo_avant`, `pct_sans_photo_apres`, `par_source`), `etat_matchs.json`, `cache_wikidata.json`.

## 6. Affichage dans `index.html`

- **Entraîneur** (décision du propriétaire du 13/12/2026) : affiché **uniquement** dans la fiche de club (`clubApercuHtml` : `wikidata.entraineur` `P286` en priorité, sinon repli `f._tm.entraineur`) ; **jamais** dans les fiches de matchs (ligne `Entraîneurs` des compositions supprimée).
- **Records historiques** : `tmRecords` / `tmRecordsHtml` dans Historique -> Général (championnats, coupes d'Europe, compétitions internationales), avec mention explicite de la période (`depuis 2012-13`) et info-bulle `tmInfoHtml`.
- **Matchs** : `tmMatch` enrichit `openMatchModal` (`arbitre`, `affluence` complémentaire, `valeur_xi` dans Compos si >= 9/11 valorisés, `complement` sur matchs en flux réduit incomplets).
- **Fiche joueur** (`FICHE JOUEUR`) : photo TM en **dernier repli** après UEFA / ESPN / Wikimedia Commons (avec crédit `Photo : Transfermarkt`), `profil` détaillé dans Aperçu, titres TM dédoublonnés dans Palmarès, libellés précis de `transfer_type` dans Carrière, infobulles dynamiques `tmInfoHtml`.

## 7. Ajustements attendus sur les workflows de `Camelbaggy/donnees-football`

Le dépôt `donnees-football` gère les workflows GitHub Actions qui exécutent le code de `main` de `coupes-europe` :
1. **`collecte_championnats.yml`** : passer `--coupes <chemin-vers-coupes-europe>` à `fiches_ligues.py` (pour inclure les 39+ clubs UEFA seuls et `soirees/` dans `transfermarkt.py` / `transfermarkt_matchs.py`) ; renseigner `TRANSFERMARKT_BASE` (et `TRANSFERMARKT_SOURCE`) en variables d'environnement ou variables de dépôt si une Release personnalisée est publiée.
2. **`collecte_secondaires.yml` / `reconstitution_championnats.yml`** : transmettre `TRANSFERMARKT_BASE` / `TRANSFERMARKT_SOURCE` si `transfermarkt.py` y est appelé ; conserver `standings_poules` produit automatiquement par `run_ligues.py`.
3. **`historique_classements.yml`** : étendre l'exécution aux 7 championnats secondaires (`por,ned,bel,tur,aut,gre,nor`) pris en charge par `historique_classements.py`.
4. **`historique_internationales.yml` (ou passage manuel `--derives`)** : lors du premier passage après fusion (ou via `python histoire_internationale.py --donnees . --derives`), les éditions existantes reçoivent `groupes_pts_v` et `groupes_classements` sans appel réseau.

## 8. Vérification locale

```bash
python3 transfermarkt.py --test && python3 transfermarkt_matchs.py --test && python3 tools/preparer_transfermarkt.py --test
python3 transfermarkt.py --donnees /tmp/donnees --coupes . --forcer
python3 tools/serveur_essai.py 8809 /tmp/donnees
```
