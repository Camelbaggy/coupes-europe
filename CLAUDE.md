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

## Mode d'emploi de cette documentation

Ce fichier est chargé au début de CHAQUE conversation : il ne contient que l'essentiel. Le détail (décisions du propriétaire, règles, pièges
mesurés, essais) est dans `docs/regles/`, un fichier par sujet.
- **Avant de modifier un sujet, lire EN ENTIER son fichier `docs/regles/`** (tableau ci-dessous), puis seulement coder. Une tâche qui touche
  deux sujets = deux fichiers. Ne pas tout charger « au cas où ».
- **Toute nouvelle règle, décision ou piège s'écrit dans le fichier du sujet**, jamais ici. N'ajouter ici qu'une règle valable partout, en une
  ou deux lignes. Limite : moins de 200 lignes et 15 Ko. Nouveau sujet = nouveau fichier + une ligne du tableau.
- Un renvoi « `CLAUDE.md` § X » (code, docs, autres dépôts) désigne la section X, à chercher par `grep -rn "X" docs/regles/`.

| Avant de toucher à… | Lire |
|---|---|
| Lancer un module, un essai, un serveur local, tester en CI (`[test]`, `[sans-ia]`) | `docs/regles/commandes.md` |
| Collecte des coupes d'Europe, workflows et secrets, momentum, mi-temps, notes (`ratings.py`), résumés Gemini, schéma de `data.json` | `docs/regles/architecture.md` |
| État des soirées, notification commune du jour, battement, veilles, `soirees/`, reconstitution, rattrapage IA | `docs/regles/fiabilite.md` |
| Fiches de club, couleurs des équipes, historique européen (`histoire.py`), coefficients, pastilles LDC / LE / LC des classements | `docs/regles/clubs.md` |
| `uefa.py`, `espn.py`, xG, `enrichir_matchs.py` (FotMob, LFP, 365Scores) | `docs/regles/api_uefa_xg.md` |
| Championnats : collecte, journées, classements, historique, champions, Ligue 2 / Ligue 3, championnats secondaires | `docs/regles/championnats.md` |
| Joueurs : fiche, page Joueurs, recherche, fil, palmarès, finales Wikipédia, photos, distinctions | `docs/regles/joueurs.md` |
| Page Transferts, Transfermarkt, transferts FotMob, valeur des joueurs | `docs/regles/transferts.md` |
| Sélections, Coupe du monde des clubs, CONCACAF, CAF, CONMEBOL, AFC, OFC, fiches de nations | `docs/regles/internationales.md` |
| Coupe de France, Trophée des champions, niveau des équipes | `docs/regles/coupes_nationales.md` |
| `android-app/`, widgets, `serveur-notifs/`, écran Notifications, compte Google, alertes en direct / transferts / cyclisme / pannes | `docs/regles/application_android.md` |
| Suivi en direct et momentum en direct (bloc `EN DIRECT`) | `docs/regles/direct.md` |
| Barre du bas, pages Compétitions, Équipes, Classements, onglet Matchs par jour, agrégé, logos de compétition, programme | `docs/regles/navigation.md` |
| Feuille de compétition (5 onglets), `stats.json`, équipe type | `docs/regles/fiche_competition.md` |
| Toute modification visuelle d'`index.html` : fiche de match, gestes, info-bulles, logos sombres, accessibilité, socle `commun/v1/`, retour Android, actualisation | `docs/regles/interface.md` |
| Note d'intérêt des matchs (`interet.py`, badge et bloc de la fiche) | `docs/regles/interet.md` |
| Résumés vidéo des matchs (`videos_matchs.py`, chaînes officielles, lecteur de la fiche) | `docs/regles/videos.md` |
| Ajouter une compétition | `docs/ajouter_competition.md` |

Études, mesures et modes d'emploi longs : les autres fichiers de `docs/` (cités dans les fichiers de règles).

## Règles valables partout

- **Python** : bibliothèque standard seulement, compatible 3.11. **Page** : `index.html` seul, sans dépendance ni étape de build ; toute donnée
  insérée dans le HTML passe par `esc()` ; lisible à 390 px.
- **Rapprochements** (club, joueur, match entre deux sources) : seulement sur identifiant ou preuve, UN seul candidat, sinon rien. Un logo ou un
  lien n'est jamais posé d'après le nom seul. Vainqueur, titre, journée, niveau : jamais devinés.
- **Jamais bloquant** : une source en panne garde le fichier précédent ; elle n'efface ni ne remplace jamais une valeur obtenue.
- **Ne jamais committer à la main** `data.json`, `soirees/`, `clubs/` (écrits par les workflows). Les données de championnats, coupes nationales
  et compétitions internationales vont dans le dépôt `Camelbaggy/donnees-football`, jamais ici ; ses workflows prennent le code de `main` d'ici.
- **Info-bulles ⓘ : strict minimum** (décision du 23/12/2026) : aucune pour une source, une méthode ou un mode d'emploi. Prime sur toute mention
  d'info-bulle dans `docs/regles/` ; liste permise dans `docs/regles/interface.md`. Sources et crédits : `SOURCES_HTML`.
- **ntfy coupé** pour les résultats et les pannes du foot (25/12/2026) : tout passe par l'appli. Prime sur toute mention de push ntfy.
- **Valeur des joueurs = notre modèle** ; Transfermarkt puis FotMob seulement en repli, avec leur source affichée (22/12/2026).
- **Règles en double Python / JS** (couleurs, momentum, `ftDoublon`, périodes de mercato) : modifier les DEUX côtés, puis lancer l'essai de parité s'il existe.
- **ESPN dans la page** : `site.web.api.espn.com`, jamais `site.api.espn.com` (l'inverse
  dans le Worker). Accords obtenus auprès des sources : voir le fichier du sujet.
- Tout nouveau cache de la page va dans `actuTable()` ; toute feuille qui s'ouvre a son entrée d'historique (bouton retour d'Android).
- Une fusion sur `main` touchant `android-app/` publie un APK ; modifier `index.html` n'en demande aucun.
- Après modification d'un script de veille ou de battement : relancer `battement.yml` (il lit les scripts à son démarrage).

## Architecture en bref

```
run_pipeline.py        coupes d'Europe : collector.py (uefa.py, espn.py, ratings.py) -> agents_flash.py (Gemini) -> historique.py -> data.json, soirees/
run_ligues.py          championnats (ligues.py, journees_wiki.py, fotmob_ligues.py)      -> donnees-football
coupes_nationales.py   Coupe de France, Trophée des champions                            -> donnees-football
run_internationales.py sélections et clubs du monde (internationales.py, concacaf.py, afc.py) -> donnees-football
fiches_ligues.py       fiches de club et de joueur, puis encyclopédie, photos, recherche, fil, distinctions, Transfermarkt
index.html             la page (GitHub Pages) ; commun/v1/ = socle partagé avec courses-cyclistes
android-app/           enveloppe Android de la page ; serveur-notifs/ = Worker Cloudflare des notifications
```

## Commandes essentielles

```bash
python tools/lancer_tests.py [--seulement MOT]          # TOUS les essais sans réseau (à lancer avant chaque commit de code)
bash tools/tests_ui.sh [filtre …]                       # essais Playwright 390 x 844 (~6 à 8 min sans filtre)
python tools/serveur_essai.py 8795 [cache]              # le dépôt + /donnees/ ; ouvrir avec ?donnees=donnees/
python run_pipeline.py --date 2026-11-05 --no-notify    # une soirée, sans notification
python <module>.py --test                               # essais d'un module
cd serveur-notifs && npm ci && npm test                 # serveur de notifications
```

`AI_BUDGET_SECONDS=0` = aucun appel Gemini. Toutes les autres commandes : `docs/regles/commandes.md`.
