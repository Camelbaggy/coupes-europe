# Valeur des joueurs : notre modèle (22/12/2026)

Demande du propriétaire (22/12/2026) : remplacer les valeurs marchandes Transfermarkt et FotMob par notre propre algorithme, à partir du rapport de recherche
« Modélisation de la valeur marchande » (gradient boosting explicable + filtre de Kalman + transferts comparables). Ce qui suit décrit ce qui est réellement en place.

## Ce que veut dire la valeur

**Ce qu'un club devrait payer aujourd'hui pour le joueur**, risque de départ gratuit compris. Ce n'est ni sa qualité, ni le prix demandé par son club. Un joueur de 29 ans et
plus ou en fin de contrat vaut donc peu, même excellent (Dembélé : 22 M€).

**Aucune valeur marchande n'entre dans le modèle**, ni pour apprendre ni pour calculer. Faits utilisés : indemnités, dates et clubs des transferts (Transfermarkt, FotMob), feuilles de match
des 14 championnats recensées depuis 2012 et des coupes (jeu `transfermarkt-datasets`), matchs collectés par le projet, naissance, poste, contrat, sélections.
Les montants payés restent ceux des sources ; ils ne sont jamais estimés.

## Calcul

1. **Prix en cas de vente** (`valeur_modele.py`) : arbres de décision boostés (34 variables : âge, poste, minutes sur 6 / 12 / 24 mois, niveau Elo des matchs, buts et passes,
   niveau et moyens financiers des clubs, transferts passés, sélections, tendance du marché), monotones là où le sens est connu, transferts récents plus lourds (demi-vie 4 ans).
2. **Contrat** : effet de la durée restante, relatif à la durée habituelle à cet âge et ce prix ; contrat inconnu = effet nul.
3. **Départ payant ou gratuit** : probabilité selon le prix estimé et l'âge, apprise sur 16 790 transferts payants et 11 468 départs libres ; la valeur est multipliée par elle.
   Sans elle, les joueurs jamais vendus étaient très surévalués (clubs de Ligue 3 à 60 M€).
4. **Calage** sur les 570 derniers jours d'estimations faites sans connaître le transfert ; fourchette = quantiles 15 % et 85 % des prix payés.
5. **Courbe** : filtre de Kalman avec retour arrière (un match isolé ne fait pas de pic) ; un transfert ou un nouveau contrat permet une marche nette.
6. **Facteurs** : effet de chaque famille de variables sur le prix estimé (`× 2`, `÷ 1,8`), par rapport au transfert moyen. Associations, pas causes.
7. **Comparables** : les 3 transferts réels les plus proches (information seulement).

**Qui est évalué** : les joueurs qui ont au moins un transfert connu ou 90 minutes dans un championnat recensé. Pour les autres (l'âge et le club ne suffisent
pas) : repli ci-dessous. `p: 1` = **estimation fragile** : matchs récents pas tous recensés ; affichée comme telle.
Les matchs de Ligue 2, Ligue 3… connus depuis peu ne sont pas comptés comme des minutes de première division (le modèle les confondait).

## Repli : Transfermarkt puis FotMob (décision du propriétaire du 22/12/2026)

Un joueur que le modèle n'évalue pas garde sa valeur **Transfermarkt**, puis l'estimation **FotMob** (SciSports) strictement après le dernier point Transfermarkt. La source est toujours
affichée. Fiche joueur : « Valeur marchande », trait bleu à points = Transfermarkt, trait orange **continu, sans points** = FotMob. Listes, effectifs, top : dernier point de moins de
12 mois ; transferts : valeur du mouvement, sinon point le plus proche à 200 jours près ; onze : valeur Transfermarkt à la date du match, joueurs comptés (`valeur_xi[4]`).
Un repli sans fiche n'entre pas dans le top (le même joueur peut y être évalué sous un nom écrit autrement : Kostoulas, Yarmolyuk).
Mesuré : 13 792 joueurs évalués par le modèle, 5 980 par le repli (4 771 FotMob, 1 209 Transfermarkt).

## Mesures (22/12/2026)

Contrôle : 7 793 transferts payants depuis juin 2023, estimés par des modèles qui n'avaient vu que les transferts antérieurs.

| | n | R² (log) | erreur médiane | entre la moitié et le double |
|---|---|---|---|---|
| Tous | 7 793 | 0,63 | 56 % | 53 % |
| Matchs connus | 4 315 | 0,66 | 52 % | 57 % |
| Matchs inconnus | 3 478 | 0,45 | 60 % | 47 % |

- Sur les mêmes transferts, la valeur **Transfermarkt** (témoin, jamais utilisée) fait mieux : R² 0,675 et 61 % entre la moitié et le double. Notre modèle est au niveau sous 2 M€,
  moins bon au-dessus de 20 M€ : la communauté connaît la réputation, les rumeurs, les blessures, pas nous.
- 67 % des prix payés tombent dans la fourchette. Somme attendue / payée : 1,03. Les 100 plus gros : 42,5 M€ attendus en moyenne, 45,1 M€ payés.
- Transferts depuis décembre 2025, départs gratuits compris : 3,88 M€ attendus par départ pour 3,90 M€ payés quand les matchs sont connus ; **environ 30 % de trop** pour les estimations fragiles.
- 13 813 joueurs évalués, dont 9 821 fragiles. Effectifs (avant → maintenant, M€) : Manchester City 1 536 → 1 220, PSG 1 205 → 822, Lyon 301 → 270, Reims 60 → 58, Bastia 8 → 6.

## Écart avec Transfermarkt et FotMob ; tendance du marché figée (22/12/2026)

10 201 joueurs comparés à la même date (surtout mai-juin 2026) : moyenne 5,00 M€ pour nous, 5,04 pour Transfermarkt, 5,45 pour FotMob ; écart absolu moyen par joueur
2,35 M€ (Transfermarkt), 2,32 (FotMob), contre 1,17 entre FotMob et Transfermarkt ; entre la moitié et le double : 52 %, 57 % et 83 %. Par âge, face à Transfermarkt :
+27 % jusqu'à 20 ans, -35 % à 29-31 ans, -61 % à partir de 32 ans.

**Défaut corrigé** : après le 1er septembre 2026, le modèle retirait environ 13 % à tous les joueurs (variable `temps`), d'après une poignée de transferts hors mercato. La tendance du
marché reste désormais celle du dernier mercato appris (`marche_jusqu_au` de `valeur_modele.json`, posé par `tools/entrainer_valeurs.py` ; `Modele.borner`). Écart de la moyenne avec
FotMob en décembre 2026, sur 12 482 joueurs : -19 % avant, -7 % après. Les montants de décembre cités plus haut datent d'avant la correction (PSG 822 -> 933 M€, Manchester City 1 224 -> 1 406).

## Limites

- Blessures, rumeurs, clauses, salaire, réputation : inconnus. Pas de données d'actions détaillées avant 2025 : la qualité de jeu passe par les minutes, le niveau et les buts.
- Le recensement Transfermarkt est figé en juin 2026 : les contrats signés depuis sont inconnus, la suite vient de nos matchs et des transferts FotMob.
- La courbe passée est lissée avec ce qui est connu aujourd'hui, et le modèle a appris sur les transferts affichés : comparer la valeur et le prix d'un ancien transfert ne mesure pas sa précision.

## Exploitation

- **Calcul** : `transferts_fotmob.py` (workflow quotidien `transferts_fotmob.yml` de donnees-football) appelle `valeur_joueurs.executer`, recalculé une fois par semaine (lundi) ou si le
  modèle change ; ~55 s, 1,5 Go de mémoire, bibliothèque standard seulement. Puis `transferts_flux.py` écrit le top, les transferts et les valeurs d'effectif.
- **Sortie** `championnats/valeurs/` (~6 Mo) : `<n>.json` (n = crc32(id) mod 128) `{id: {v (k€, alignée sur la fin de etat.json.dates), b, h, f, ct?, p?, c} | "id principal"}`, `comparables.json`, `etat.json`.
- **Valeur des onze** (`transfermarkt_matchs.py`) : recalculée quand Transfermarkt est relu ; le fichier porte alors `valeurs: "projet"`. La page n'affiche jamais une valeur d'un fichier sans cette marque
  (`VJ_SRC` pour les fichiers de `flux/`) : avant la première publication, ces listes n'ont pas de valeur (la fiche joueur affiche le repli).
- **Réapprentissage** : automatique après chaque mercato (`.github/workflows/entrainer_valeurs.yml`, 12 février et 12 septembre, secours les 13 et 14). Le nouveau modèle n'est publié que si
  `tools/controler_modele.py` l'accepte : pas moins de transferts appris, R² et part « entre la moitié et le double » en recul de 0,04 au plus, somme attendue / payée et somme des valeurs
  nouvelles / anciennes entre 0,8 et 1,25, corrélation avec les valeurs en place d'au moins 0,93. Refus = ancien modèle conservé, alerte ntfy le 14. Essai sans publication : lancer le workflow à la main.
- Repli : `transfermarkt.py` (`valeurs`, relevé Hugging Face compris) et `transferts_fotmob.collecter_valeurs` (`championnats/transferts/valeurs/`, joueurs sans valeur du modèle seulement).
- Essais : `python valeur_joueurs.py --test` ; `node tools/test_valeurs_ui.js <url> <dossier> donnees/`.

## Sources d'indemnités examinées (22/12/2026)

Question du propriétaire : plus complet que FotMob, plus réactif que Transfermarkt (jeu ouvert figé). Conclusion : rien de gratuit et d'accessible ne fait mieux, **FotMob reste la source des nouveaux transferts**.

- **FotMob** : transferts secs de l'été 2026 avec montant : Premier League 121/122, Serie A 91/91, Bundesliga 65/68, Liga 56/59, Ligue 1 55/62 ; plus faible pour l'Arabie saoudite (28/47), la Tchéquie (22/43), les Émirats (13/31).
  Hiver 2025-26, joueurs avec un montant dans au moins une source (689) : 588 chez FotMob, 570 chez Transfermarkt.
- **Wikipédia EN** (« List of … football transfers », CC BY-SA) : montants presque seulement pour l'Angleterre (138 à l'été 2026, dont 16 au plus manquants chez nous ; montants concordants, écart médian 0 %). Italie 6, France / Allemagne / Pays-Bas 0.
- **ESPN** (pages Transfers) : vides pour 2026. **FootballTransfers, Sofascore** : accès automatisé refusé (HTTP 403), non contourné.
- **Jeux ouverts** (Kaggle, Hugging Face) : dérivés de Transfermarkt (`dcaribou` : 155 montants depuis juillet 2026, collecte à l'arrêt) ou de Wikipédia (`kaitoland`).
- **API payantes** (Sportmonks, API-Football) : non essayées (clé requise), couverture des montants inconnue.
