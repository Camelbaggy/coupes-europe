# Note d'intérêt des matchs (`interet.py`)

Demande du propriétaire (30/12/2026), à partir d'un rapport de recherche : une note de 0 à 10 qui dit **l'intérêt que mérite un match**, donc ce qu'il a donné ET
l'importance de l'affiche, par degrés. Ses exemples (0-0 en finale de LDC, 5-4 en fond de Süper Lig, 5-0 à sens unique) illustrent l'idée : ce ne sont PAS des cibles à caler.
Critères mesurables et poids du rapport autant que possible.

## Calcul

`note = 5 + 1,25 × (brut − 4,4)`, bornée à 0-10 ; `brut = 60 % match + 40 % affiche`. Constantes en tête de `interet.py` ; changer l'une d'elles = augmenter `VERSION` (tout est recalculé).
- **Match** = moyenne quadratique de deux composantes (un seul moteur suffit : un festival de buts sans suspense n'est pas écrasé, contrairement au terme géométrique du rapport).
  - *Spectacle* : buts, xG, tirs cadrés, grosses occasions, saturations et poids du rapport ; temps de jeu effectif absent des données, son poids est réparti.
  - *Scénario* : probabilités minute par minute (Poisson), GEI, surprise, suspense (pondéré par les xG : un 0-0 sans occasion n'en a presque pas), égalisations / renversements / buts tardifs, rouges, tirs au but ; élimination
    directe = probabilité de QUALIFICATION, avance de l'aller comprise. Puis *ampleur inattendue* : une large victoire compte selon son improbabilité vu l'écart de niveau (5-0 entre égaux : fort ; contre bien plus faible : peu).
- **Affiche** = 60 % niveau + 40 % √niveau × enjeu.
  - *Niveau* : valeur moyenne des titulaires à la date du match (NOTRE modèle, échelle logarithmique 0,3 à 60 M€), corrigée de l'équilibre (proportion 50 / 20 du rapport).
    Moins de 4 titulaires évalués : voir « Équipe non évaluée » ci-dessous.
  - *Enjeu* : 0,65 importance + 0,25 élimination directe (rapport), rapporté à 1. Importance = P(objectif | victoire) − P(objectif | défaite) d'après le classement au matin du match et les coupures de zones publiées (approximation normale,
    pas de Monte-Carlo) ; à élimination directe, part du titre en jeu (finale 1, demie 1/2, quart 1/4…). Multiplié par le poids de la compétition : sélections = coefficients officiels du classement FIFA (15 à 60) ;
    clubs = échelle ÉDITORIALE `CLUBS` (LDC 1, championnat 0,9, LE 0,7, coupe nationale 0,55, supercoupe 0,3…), à ajuster si le propriétaire le demande.
- **Choix du projet, hors rapport** : 40 % pour l'affiche (le rapport : 30 %), échelle `CLUBS`, étalonnage (match médian = 5), moyenne quadratique.
- Jamais utilisés : cotes, notes des joueurs. Pas de rivalités (aucune liste sourcée).

## Données

Pas de note si le déroulé des buts ne redonne pas le score (demande du propriétaire non faite pour ceux-là : le scénario serait inventé).
- **Sans tirs, le match est noté** (accord du propriétaire, 30/12/2026) : xG et tirs cadrés estimés d'après les buts et penalties (`VOLUME_BUTS`, `CADRES_BUTS`), moins `BIAIS_SANS_TIRS`. Mesuré sur 3 171 matchs complets non utilisés pour l'ajustement : écart moyen 0,29 point, sous 0,7 dans 95 % des cas, 1,5 au plus (avant la correction de biais de 0,12).
- **Équipe non évaluée = niveau faible** (décision du propriétaire, 30/12/2026) : « on peut fixer une note de valeur plancher en fonction de l'importance de la ligue (une équipe de D1 colombienne doit quand même avoir plus de valeur qu'une équipe amateure d'outre-mer) ».
  Ordre : valeur des titulaires (4 au moins) > médiane des autres matchs de l'équipe > amateur de coupe (`niveau`) = 0,3 M€ > `PLANCHERS[compétition]` (0,3 à 3 M€, ÉDITORIAL, calé sur le bas des valeurs connues ; 0,6 M€ = niveau médian mesuré des équipes connues par 1 à 3 titulaires). Un plancher n'est jamais figé dans `etat.json`.
- **Sans xG, le match est noté quand même** (demande du propriétaire, 30/12/2026) : `volume_occasions` estime le volume d'occasions d'après tirs, tirs cadrés, buts et penalties marqués (régression `VOLUME` sur 6 258 matchs qui ont des xG).
  C'est un intermédiaire de calcul : jamais publié ni affiché comme un xG. Écart avec la note à xG réels, mesuré sur la moitié des matchs non utilisée pour la régression : 0,14 point en moyenne, sous 0,4 dans 95 % des cas, 0,7 au plus ; sans grosses occasions non plus : environ 0,2.
  Essayé et écarté : répartir le poids des xG sur le reste (0,21 en moyenne, 1,0 au plus). Quand les xG arrivent, la note est refaite avec eux.
- Avant les planchers (30/12/2026) : 7 448 matchs notés sur 11 534, 3 404 sans valeur d'équipe.

Mesuré sur la première version (xG exigés) : 6 313 matchs notés, médiane 5,0, 5 % sous 3,1 et 5 % au-dessus de 7,1, maximum 9,3
(Paris 4-2 Barcelone) ; écart de buts = 3,2 × écart de niveau + 0,3 (régression, r = 0,36).
- Sortie `championnats/interet/<comp>.json` (donnees-football, coupes d'Europe comprises) `{version, matchs: {id: [note, spectacle, scénario, niveau, enjeu]}}` + `etat.json` (empreinte des fichiers lus, valeurs FIGÉES des équipes : un modèle de valeur réappris ne change pas une note publiée).
- `interet.ecrire` : fin de `run_ligues`, `run_internationales`, `coupes_nationales`, jamais bloquant ; ~13 s si un fichier de jour a changé, < 1 s sinon. Il lui faut `soirees/` (copie partielle du dépôt = rien) : les notes d'une soirée d'Europe
  arrivent donc au passage suivant d'une collecte de championnats, pas au passage du soir.

## Page

Bloc `INTÉRÊT DES MATCHS` d'`index.html` : badge à droite du score (liste du jour, matchs de la compétition) et bloc en tête du Déroulé (note + 4 composantes). Fichier absent ou match non noté = rien d'affiché. Caches dans `actuTable`.
**Section « Matchs du jour »** (`mjAVoirHtml`, demande du propriétaire du 30/12/2026) : en tête de l'onglet Matchs, les matchs terminés du jour notés au moins `MJ_SEUIL_A_VOIR` = 7,0, toutes compétitions, du mieux noté au moins bien ; absente sans match au palier et sous le filtre « En direct ». Le propriétaire pensait à 7,5 « à voir si ça n'écrème pas trop » : 7,5 laissait 88 jours sur 151 sans rien.
Couleurs : `intClasse` (médiane 5), différente de `ratingClass` (notes des joueurs, moyenne 6,9). Essais : `python interet.py --test` ; `node tools/test_interet_ui.js <url> <dossier> donnees/`.
