# Intégrer les données Transfermarkt au dashboard

Guide destiné à l'agent chargé de collecter les données Transfermarkt avec
[dcaribou/transfermarkt-scraper](https://github.com/dcaribou/Transfermarkt-scraper) et/ou
[2scraper/transfermarkt-scraper](https://github.com/2scraper/transfermarkt-scraper), puis de les brancher sur le dashboard.
Accord de Transfermarkt obtenu par le propriétaire le 12/12/2026 ; crédit « Transfermarkt » obligatoire à l'affichage.

## 1. Les deux dépôts concernés

| Dépôt | Rôle |
|---|---|
| `Camelbaggy/coupes-europe` | **Tout le code** : collecteurs Python (bibliothèque standard seulement, Python 3.11), page `index.html` (CSS + JS inline, sans build). Lire son `CLAUDE.md` avant toute modification. |
| `Camelbaggy/donnees-football` | **Données seulement** (JSON servis par GitHub Pages : `https://camelbaggy.github.io/donnees-football/`). Écrites uniquement par ses workflows, qui exécutent le code de `main` de coupes-europe. Ne jamais y committer de données à la main. |

Règles du projet à respecter : tout en français (code, journaux, commits, interface) ; aucune valeur inventée (champ absent = absent) ;
aucun secret dans le code ni dans les données (clés éventuelles en secrets GitHub Actions) ; ne pas committer `data.json`, `soirees/` ni `clubs/` à la main.

## 2. Ce qui existe déjà

`transfermarkt.py` (coupes-europe) lit six tables CSV compressées au format du projet **transfermarkt-datasets** (le pipeline de dcaribou)
et produit les fichiers lus par la page. Il est appelé à la fin de `fiches_ligues.construire` (collecte des championnats, workflow
`collecte_championnats.yml` de donnees-football), jamais bloquant.

Source actuelle : `https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/data/<table>.csv.gz` (constante `BASE`), version = en-tête
`Last-Modified` (fonction `version_distante`). **La façon la plus simple d'intégrer une collecte fraîche est de produire les mêmes
tables, aux mêmes colonnes, et de faire pointer `BASE` dessus** : tout le reste (rapprochement, fichiers, page) fonctionne sans changement.

### Colonnes lues (noms exacts, CSV UTF-8 avec en-tête, compressé gzip)

| Table | Colonnes utilisées |
|---|---|
| `players.csv.gz` | `player_id`, `name`, `date_of_birth` (`AAAA-MM-JJ` ou `AAAA-MM-JJ 00:00:00`), `url` |
| `player_valuations.csv.gz` | `player_id`, `date` (`AAAA-MM-JJ`), `market_value_in_eur` (entier) |
| `transfers.csv.gz` | `player_id`, `transfer_date`, `transfer_season` (`24/25`), `from_club_name`, `to_club_name`, `transfer_fee` (entier ; vide = non communiqué), `market_value_in_eur` |
| `appearances.csv.gz` | `player_id`, `date`, `competition_id`, `player_club_id`, `minutes_played`, `goals`, `assists`, `yellow_cards`, `red_cards` (une ligne par joueur et par match) |
| `clubs.csv.gz` | `club_id`, `name` |
| `competitions.csv.gz` | `competition_id`, `name` (les codes connus sont traduits par `COMPS_FR`) |

`player_id` = identifiant Transfermarkt (le nombre de l'URL `/spieler/<id>`). Les autres colonnes éventuelles sont ignorées.

## 3. Marche à suivre

1. **Collecter** avec les outils ci-dessus (voir leurs README pour l'installation et les paramètres). Périmètre utile : les joueurs des
   effectifs suivis par le dashboard, c'est-à-dire les clubs des championnats (`ligues.LIGUES` : Ligue 1, Ligue 2, Premier League, Liga,
   Serie A, Bundesliga, Portugal, Pays-Bas, Belgique, Turquie, Autriche, Grèce, Norvège) et des coupes d'Europe ; la liste des joueurs
   attendus est dans `championnats/clubs/espn-*.json` (champ `effectif`) de donnees-football, avec leur date de naissance et leur élément Wikidata.
2. **Convertir** la sortie des outils (JSON lines pour dcaribou : crawlers `players`, `clubs`, `games`, `appearances`, `transfers`…)
   vers les six tables du § 2. Le dépôt `dcaribou/transfermarkt-datasets` contient déjà le pipeline de préparation qui fait exactement
   cette conversion : le réutiliser plutôt que la réécrire.
3. **Héberger** les six fichiers `*.csv.gz` à une adresse HTTPS stable (par exemple un dossier `sources/transfermarkt/` de donnees-football
   écrit par un workflow dédié, ou une release GitHub). Le serveur doit renvoyer un `Last-Modified` qui change à chaque nouvelle collecte
   (sinon, adapter `version_distante` pour lire un fichier de version).
4. **Brancher** : dans `transfermarkt.py`, rendre `BASE` configurable (variable d'environnement, par exemple `TRANSFERMARKT_BASE`, avec
   l'adresse actuelle par défaut) et la renseigner dans `collecte_championnats.yml` de donnees-football (et `reconstitution_championnats.yml`).
5. **Vérifier en local** :
   ```bash
   python transfermarkt.py --test
   python transfermarkt.py --donnees /tmp/donnees --forcer      # /tmp/donnees = copie de donnees-football (au moins championnats/clubs/)
   python tools/serveur_essai.py 8809 /tmp/donnees               # puis ouvrir http://127.0.0.1:8809/index.html?donnees=donnees/
   ```
   Le journal `[TM]` donne le nombre de joueurs reliés ; ouvrir une fiche joueur (Compétitions → Ligue 1 → un club → Effectif → un joueur).
6. **Publier** : PR sur coupes-europe (branche dédiée, tests ci-dessus + `python -m py_compile *.py`), fusion, puis
   `gh workflow run collecte_championnats.yml --repo Camelbaggy/donnees-football --ref main -f date=<AAAA-MM-JJ>` ; contrôler
   `https://camelbaggy.github.io/donnees-football/championnats/transfermarkt/etat.json` (`version`, `relies`).

## 4. Rapprochement des joueurs (déjà codé, `relier`)

1. Identifiant Transfermarkt (Wikidata P2446) de l'élément Wikidata du joueur, refusé si la date de naissance le contredit ;
2. sinon même date de naissance au jour + nom concordant (`encyclo_joueurs.nom_concorde`), un seul candidat.

Jamais par le nom seul. Si la collecte fournit d'autres identifiants fiables, les ajouter comme preuve supplémentaire, pas en remplacement.

## 5. Fichiers produits (donnees-football, `championnats/transfermarkt/`)

- `liens.json` : `{source, version, regle, q: {QID Wikidata: id TM}, j: {id de joueur du dashboard: id TM}}`
- `joueurs/<NN>.json` (NN = id TM modulo 64, sur deux chiffres) : `{id TM: {nom, url, valeurs: [[date, €]], transferts: [[date, saison, de, vers, indemnité|null, valeur|null]], saisons: [[saison, compétition, club, matchs, minutes, buts, passes, jaunes, rouges]]}}`
- `etat.json`, `cache_wikidata.json` (interne)

Les fichiers ne sont réécrits que si leur contenu change. Toute nouvelle donnée doit rester compacte (la page charge un seul fichier
`joueurs/<NN>.json` par fiche ouverte).

## 6. Affichage (index.html, bloc `FICHE JOUEUR`)

- `tmJoueur(M)` : lit `liens.json` puis le fichier `joueurs/<NN>.json` du joueur.
- Aperçu : `tmValeurHtml` (valeur actuelle, maximum, courbe SVG avec survol, tableau des valeurs).
- Carrière : `tmTransfertsHtml` (date, clubs, indemnité, valeur au moment du transfert).
- Stats : `tmSaisonsHtml` (saisons passées par compétition).
- Textes de source / méthode dans `TM_INFO` et les info-bulles (`infoBtn`) ; toute donnée insérée passe par `esc()` ; vérifier le rendu à
  390 px de large (Playwright préinstallé ou navigateur mobile).

## 7. Enrichissements possibles

Si la collecte les fournit, ils s'ajoutent sans casser le format (ajouter un élément en FIN de liste, ou une clé) :

- **Type de transfert** (prêt, fin de prêt, transfert définitif, libre) : colonne `transfer_type` dans `transfers.csv.gz`, ajoutée en 7e
  élément de chaque transfert ; dans `tmTransfertsHtml`, afficher « Prêt » / « Fin de prêt » / « Libre » à la place de l'indemnité nulle.
- **Palmarès Transfermarkt** (titres par saison et par club) : nouvelle table (`player_titles` : `player_id`, `season`, `title`, `club_name`),
  nouvelle clé `titres` dans `joueurs/<NN>.json`, à fusionner dans l'onglet Palmarès (`pjPalmares`) sans dédoubler les titres déjà calculés (`palm`).
- **Statistiques de résultats d'équipes** (`games.csv.gz` : `game_id`, `date`, `competition_id`, `home_club_id`, `away_club_id`, scores) :
  utiles pour compléter les classements historiques ; à rapprocher des matchs existants par date + équipes, un seul candidat.

Après toute modification : mettre à jour la section Transfermarkt du `CLAUDE.md` de coupes-europe.
