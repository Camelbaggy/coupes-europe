# Historique des classements finaux des championnats (big 5)

Demande du propriétaire (25/11/2026) : « pour les saisons précédentes, seul l'historique du classement des clubs
m'intéresse » ; « Wikipédia devrait avoir l'historique complet, une page par saison ; prendre les pages locales si les
données FR ne sont pas complètes ». Module : `historique_classements.py` (Python 3.11, bibliothèque standard).
Workflow : `historique_classements.yml` du dépôt **donnees-football** (dispatch, entrées `ligues` et `ref`, budget 40 min,
auto-relance tant qu'il reste des saisons ET que le passage a progressé, groupe `historique-classements`).

## Sources, par saison

| Période | Source | Lecture |
|---|---|---|
| 2002-03 → dernière saison terminée | ESPN `site.api.espn.com/apis/v2/sports/soccer/<slug>/standings?season=<année de début>` | classement final, pénalités comprises (Serie A 2005-06 = Inter 76 pts) ; `espn_id` du club |
| avant 2002-03 | Wikipédia FR, page de la saison (« Championnat de France de football 1933-1934 »…) | modèle `{{Foot classement|rang|club|pts|j|g|n|p|bp|bc}}` ou `wikitable` à en-têtes |
| secours (page FR illisible) | page LOCALE : IT « Serie A 1934-1935 », ES « Primera División de España 1929-30 », DE « Fußball-Bundesliga 1971/72 » | `wikitable` (en-têtes `{{Descrizione comando|Pt|…}}`, clubs `{{Calcio X}}`) ; DE : modèle `{{Fußballtabelle/Zeile|Rang=|S=|U=|N=|ET=|GT=|Siegpunkte=|Abzug=|Verein=}}` |

Angleterre : secours EN « 1911–12 Football League » (siècle complet au passage : « 1899–1900 »), d'abord l'article propre
« … Football League First Division » s'il existe, puis la page de saison (seul le tableau `section=First Division` est gardé) ;
ES / EN : module Lua `{{#invoke:Sports table}}` / `{{#invoke:Football table}}` (paramètres `win_X` / `ganados_X`…, points
AFFICHÉS par le module = V x victoires + nuls + ajustement publié, refaits ici : `pts_calcule: true` ; un paramètre de points
inconnu = tableau refusé). Ligue 1 : la page FR est la page locale. Une saison ESPN illisible (Serie A 2007-08 : 970 buts
marqués, 972 encaissés) passe aussi par Wikipédia.

Début des séries (championnat à poule unique) : Ligue 1 1933-34 (1932-33 = deux poules + finale : illisible, à dessein),
première division anglaise 1888-89, Liga 1929 (libellé « 1929 »), Serie A 1929-30, Bundesliga 1963-64.
Saisons sans championnat officiel (`SAISONS_ABSENTES`) : France 1939-40 → 1944-45 ; Angleterre 1915-16 → 1918-19 et
1939-40 → 1945-46 ; Espagne 1936-37 → 1938-39 ; Italie 1943-44 et 1944-45.

## Contrôles (rien n'est corrigé ni inventé)

- `j = g + n + p` pour chaque club, somme des buts marqués = somme des buts encaissés, rangs croissants, au moins 6 clubs :
  sinon `illisible` (avec `controles.erreur`) ;
- matchs joués inégaux : noté (`controles.matchs_inegaux`), pas bloquant ;
- points = g × V + n selon le barème de l'époque (3 points : Ligue 1 1994-95, Angleterre 1981-82, Liga 1995-96,
  Serie A 1994-95, Bundesliga 1995-96 ; 2 avant) : un écart est CONSERVÉ tel que publié et listé dans
  `controles.ecarts_points = [{club, publie, bareme}]`, statut `ecarts_points` (pénalités, bonus offensif français
  1973-1976, points retirés…) ;
- plusieurs tableaux sains différents (poules) : `illisible`, on ne choisit jamais.
- Allemand : la page ne publie pas les points, le modèle `Fußballtabelle` les AFFICHE en calculant
  `S × Siegpunkte + U − Abzug` ; on refait ce calcul (ligne marquée `pts_calcule: true`, `penalite` = Abzug). Exemple :
  Bielefeld 1971-72, Abzug 19 (points retirés après le scandale de 1971) → 0 point, écart listé.

Reprise : une saison lisible n'est plus relue (sauf la dernière saison terminée, relue à chaque passage) ; une saison
`illisible` porte `essai` (date) et n'est retentée qu'après 30 jours (`RETENTE_JOURS`) : pas de relance sans fin.
Un échec ne remplace jamais une saison lue. `GITHUB_OUTPUT` : `traites` (saisons lues hors dernière), `restants`.

## Format des fichiers (`championnats/historique/` de donnees-football, servi par Pages)

`<ligue>.json` (`fl1`, `pl`, `liga`, `sa`, `bl`) :

```json
{"ligue": "fl1", "nom": "Ligue 1", "maj": "2026-11-25T17:00:00Z",
 "saisons": {
   "1992-93": {"source": "Wikipédia FR", "titre": "Championnat de France de football 1992-1993",
               "url": "https://fr.wikipedia.org/wiki/…", "statut": "ok",
               "controles": {"clubs": 20, "points_victoire": 2, "buts": 812},
               "rows": [{"rang": 1, "club": "Olympique de Marseille", "club_wiki": "Olympique de Marseille",
                         "mention": "… déclassé …", "pts": 53, "j": 38, "g": 22, "n": 9, "p": 7, "bp": 71, "bc": 36,
                         "espn_id": "176"}]},
   "2005-06": {"source": "ESPN", "url": "https://site.api.espn.com/…", "statut": "ok", "controles": {…},
               "rows": [{"rang": 1, "club": "…", "espn_id": "…", "pts": …, "j": …, "g": …, "n": …, "p": …, "bp": …, "bc": …,
                         "penalite": 0}]},
   "1971-72": {"source": "Wikipédia DE", "statut": "ecarts_points", "rows": [{…, "pts_calcule": true, "penalite": 19}]},
   "1932-33": {"source": "Wikipédia FR", "statut": "illisible", "controles": {"erreur": "…"}, "rows": [], "essai": "2026-11-25"}}}
```

- clé de saison : `"AAAA-AA"` (Liga 1929 : `"1929"`) ; triées ;
- `rows` dans l'ordre publié ; `rang` tel que publié (ex æquo possibles : Serie A 1934-35, trois 7es) ;
- `club` = nom affiché par la source ; `club_wiki` = cible du lien Wikipédia (identifiant de rapprochement possible avec
  les fiches) ; `espn_id` seulement quand il est SÛR : ligne ESPN, ou nom Wikipédia normalisé IDENTIQUE à un nom ESPN du même
  championnat (`index_noms_espn`) ; jamais de rapprochement approché ;
- `mention` = texte hors lien de la cellule du club (« déclassé », (P), (M), (N)…), tel quel.

`index.json` : `{maj, ligues: {lg: {nom, fichier, saisons, lisibles, premiere, derniere, ok, ecarts_points, illisibles[],
sources[], maj}}}`.

## Titres contestés (documentés, jamais tranchés)

- **Marseille 1992-93** : la page FR publie l'OM 1er avec une mention de titre retiré (« déclassé ») ; la ligne est gardée
  telle quelle, l'interface peut afficher `mention`.
- **Juventus 2004-05 et 2005-06, Inter 2005-06** (Calciopoli) : saisons ESPN, gardées telles que publiées.
  2004-05 : Juventus 1re, 86 pts, aucune marque (titre révoqué en 2006, non réattribué : ESPN ne le signale pas).
  2005-06 : Inter 1er (76 pts) ; Juventus classée 20e avec 91 points (relégation administrative), sans champ de pénalité ;
  Milan 58 (pénalité 30), Fiorentina 44 (30), Lazio 32 (30) → statut `ecarts_points`. L'interface doit donc afficher le
  RANG publié (pas un tri par points) et peut signaler « rang ≠ ordre des points ».
- Autres écarts notables (tous gardés tels que publiés) : Ligue 1 1973-74 → 1975-76 (bonus offensif), 1988-89 (les 20 clubs au-dessus du
  barème, ex. OM 73 au lieu de 53, RC Lens 17 au lieu de 14 : règle de points de la saison NON vérifiée ici), Portsmouth 2009-10 (−9), Everton / Nottingham
  Forest 2023-24, Juventus 2022-23 (−10), Bielefeld 1971-72 (DE, 0 point après Abzug 19).

## Commandes

```bash
python historique_classements.py --test                        # sans réseau, 10 fixtures réelles (tools/fixtures/historique_classements/)
python historique_classements.py --donnees DIR [--ligues bl] [--budget-min 40]
python historique_classements.py --valider [--ligues …]       # ESPN vs Wikipédia FR, 2002-2010 (réseau)
```

## Mesures (passages réels du 25/11/2026, donnees-football)

1er passage (tout à faire) : 461 saisons traitées en 160 s, 42 requêtes Wikipédia + 120 ESPN, aucun 429 depuis Actions.
Deux passages `retenter` ensuite (lecteurs EN / ES / DE / IT ajoutés), quelques secondes chacun.

| Championnat | Saisons | Lisibles | ok | écarts de points | Sources (lisibles) | Illisibles |
|---|---|---|---|---|---|---|
| Ligue 1 | 87 (1933-34 → 2025-26) | 86 | 79 | 7 | FR 62, ESPN 24 | 1961-62 (page FR : 1137 buts pour, 1132 contre) |
| Angleterre | 127 (1888-89 →) | 127 | 116 | 11 | FR 76, EN 27, ESPN 24 | — |
| Liga | 94 (1929 →) | 90 | 86 | 4 | FR 57, ES 9, ESPN 24 | 1929 (FR incohérente, pas de page ES à ce titre) ; 1950-51, 1951-52, 1954-55 (deux tableaux : championnat + poule de promotion, jamais choisis) |
| Serie A | 95 (1929-30 →) | 94 | 79 | 15 | FR 63, IT 8, ESPN 23 | 1945-46 (vraies poules Nord / Sud + tour final) |
| Bundesliga | 63 (1963-64 →) | 63 | 59 | 4 | FR 38, DE 1, ESPN 24 | — |

Total : 460 classements finaux lisibles sur 466 saisons. Poids : 1,2 Mo bruts (pl.json 300 Ko, 43 Ko gzip).
`--valider` (recouvrement ESPN / Wikipédia 2002-2010) n'a pas été lancé : le conteneur de développement reçoit des 429 de Wikipédia.

## Nettoyage et identité des clubs (22/12/2026, Lot 2 de l'audit)

**Problème** : la page regroupait les titres par `espn_id` / `fm_id`, sinon par le lien d'article, sinon par le NOM. Un même club écrit de
plusieurs façons (« Al-Hilal FC », « Al Hilal SFC », « Al Hilal » ESPN ; « R. SC ANDERLECHTOIS »…) apparaissait sur plusieurs lignes du palmarès
(847 lignes de palmarès mesurées sur 45 championnats, 717 après : 105 clubs fragmentés réunis par le code ci-dessous, dont une partie par redirection de nom nu).

**Nettoyage** (`assainir_fichier`, idempotent, appliqué aux fichiers publiés à chaque collecte) : `\xa0`, `&nbsp` (avec ou sans `;`), doubles espaces,
`[[a|b]]`, `}}`, flèches de promotion / relégation (déplacées du nom vers la mention : « ASPTT Rabat ↓ »), `{{1er}}` (→ « 1er »), liens d'image pris pour
le club (nzl 2014 : `club: "12px"`, `club_wiki: "Fichier:…"`). Les vraies mentions (P, T, C, R, ↓, « déclassé », −3…) restent telles quelles. Une ligne
qui n'est pas un club (« se retire du championnat… » : note de bas de page) est retirée du tableau et listée dans `controles.lignes_ecartees` de la saison.

**Identité** (`identifier_fichier`) : chaque ligne reçoit `cle` (`espn-<id>` > `fm-<id>` > `Q…` > `wiki:<langue>:<article>` > `nom:<nom>`) et `qid` ; le
fichier reçoit `clubs` = `{cle: {nom (le plus récent), noms[] s'il y en a plusieurs, id?, qid?, wiki[]?, titres}}` pour les clubs classés 1er. Preuves de
réunion : identifiant de source identique ; élément Wikidata identique (`championnats/clubs/wiki_qid.json`, complété par MediaWiki : lots de 50,
`redirects=1`, `prop=pageprops`, Retry-After) ; même article ; `liens_historique.json` ; redirection d'un nom nu vers un club déjà établi (elle ne crée
jamais un nouvel élément ; `qid_preuve: "redirection"`) ; `alias_clubs_historique.json` (manuel, entrée sans `valide_le` ignorée). Garde-fous : un
élément porté par deux lignes d'un même tableau (page de ville, article commun) n'est pas utilisé ; une réunion qui donnerait deux identifiants de
source ou deux éléments au même club est REFUSÉE et listée (`conflits`). Les successeurs / clubs refondés (éléments distincts) restent distincts.
Les lignes gardent le nom, le rang et l'ordre de la source ; seul l'identité s'ajoute.

**Ce que la page lit** : `r.cle` (repli : ancien calcul `idClub` / `'w'+club_wiki` / `'n'+club`), `clubs[cle].nom` pour le nom du palmarès (les lignes
du classement affichent toujours `r.club`), `clubs[cle].id` pour le lien (sinon l'ancien `liens_historique.json`). Ancienne page + nouvelles données :
les champs en plus sont ignorés. Nouvelle page + anciennes données : repli sur l'ancien calcul.

**Éléments Wikidata hors `journees_wiki.PAGES`** : `championnats/clubs/qid_historique.json` (`encyclo_ligues.qids_prouves`) = élément d'un club dont la fiche
n'en a pas, prouvé par une ligne qui porte à la fois l'identifiant de source et l'article, élément unique des deux côtés et vérifié « club de football »
(SPARQL). Il alimente `par_qid` (liens de l'historique, parcours dans tous les championnats, palmarès des joueurs). `_resoudre_cid_ligne` accepte
`espn_id` / `fm_id` quelle que soit la source de la saison.

**Palmarès des coupes nationales** (`finales_wiki.unifier_titres`) : un seul titre d'article par élément Wikidata (le plus récent), `cle` = élément ;
`fiches_ligues.palmares_effectifs` relie aussi les clubs de `internationales/fiches/clubs/`.

Commandes : `python historique_classements.py --donnees DIR --identifier [--sans-reseau]` ; mesure : `python tools/mesure_identites_historiques.py --donnees DIR
[--noms-resolus fichier]`. Limite : les clubs sans article ni identifiant écrits différemment (Anderlecht en MAJUSCULES, Standard, Beerschot de la
page belge) restent séparés : aucune preuve ; `alias_clubs_historique.json` (entrée avec `valide_le` et source) est la seule voie.

## Titres : jamais d'office (22/12/2026)

`historique_classements.attribuer_titres` décide saison par saison (le fichier publié porte `champions` [{s, cle, club, p?, mention?, retire?}], `clubs[cle].titres`, `non_departages`, `illisibles` {n, total, saisons}) :
- **Égalité au rang 1** dans un tableau : aucun titre d'office. Seule la table MANUELLE `departages_titres.json` (`{ligue: {saison: {champions: [noms publiés], source, verifie_le}}}`, remplie après lecture de la page Wikipédia de la saison) attribue ; sinon la saison est listée dans `non_departages`. Renseignés le 22/12/2026 : arg 1932 (River Plate, barrage), arg 1951 (Racing, barrage), sa 1963-64 (Bologne, match d'appui : plus de titre pour l'Inter), sb 1935-36 / 1937-38 / 1986-87 (titres partagés, les deux clubs).
- **Plusieurs poules** : `_poule_de_titre` ne compte que la poule que son NOM désigne (« finale », « titre », « championship group », « final standings »…) ; sinon la seule poule restante après avoir écarté relégation / qualification / groupes / phases préalables ; sinon, si ce ne sont que des tournois (Apertura / Clausura, Ouverture / Clôture, Invierno / Verano), un titre par tournoi (le classement cumulé n'est pas un titre) ; sinon `non_departages` (raison = noms des poules). Le rang publié ne change jamais.
- **Saisons illisibles** : nombre, total et liste publiés (`illisibles`) ; la page affiche « 39 saisons lues sur 52 » et détaille dans l'info-bulle ⓘ (saisons non lues, titres non attribués, règle de réunion des noms).
Mesure : `python tools/mesure_titres_historiques.py --donnees DIR [--ligues …] [--detail]`. Alias à valider (non activés) : `docs/alias_clubs_a_valider.md`. Essai de la page : `node tools/test_general_ligue_ui.js`.

## Champions : palmarès Wikipédia (`champions_wiki.py`, lot 2 bis, 22/12/2026)

Le rang 1 d'un tableau n'est pas le champion quand le titre se joue en play-offs, en finale ou en barrage (Belgique, Autriche, Danemark, Mexique, MLS, Grèce…).
Source indépendante : le palmarès PAR SAISON des pages de Wikipédia FR (`PAGES`, tableaux, listes à puces, tournois Apertura / Clausura ; CC BY-SA 4.0), limité aux
saisons de l'historique de la ligue (le même championnat). Sortie `championnats/historique/champions/<ligue>.json` {source, page, url, licence, maj, periode,
saisons{s: [{club, titre, qid, tournoi?, retire?} | {statut, texte}]}, officiels[{club, officiel, calcule, calcule_periode}]}.

Ordre de décision par saison (`historique_classements.attribuer_titres`) : palmarès ; `departages_titres.json` ; 1er du tableau seulement pour `SANS_PLAYOFFS`
(pl, liga, bl, fl1, sa, por, ned, eng2) ; sinon « non départagé ». 2e division à groupes avec plusieurs clubs au palmarès : pas de champion d'office.
Identité : élément Wikidata de l'article du palmarès, relié aux lignes par leur article ou par l'élément de la fiche du club (`lire_qid_fiches`) ; jamais par le nom.

Contrôle : `champions_source.controle` compare le total recompté saison par saison (toute la page, ou le seul périmètre) au décompte « titres par club » écrit sur la
même page. La page affiche la période à côté de « Clubs les plus titrés », « à vérifier » si moins de la moitié des clubs concordent, et les écarts dans l'ⓘ.
Limites mesurées : arg (plusieurs tournois par an non tous lus), tun et ned / rsa (la page compte des titres antérieurs à la période), pages sans tableau par saison
(pl, pol, alg : années du tableau par club, donc aucun contrôle indépendant), palmarès incomplets (crc, gua, hon, nzl, uae, bl2, eng2).
`ecarts_champion` = saisons où le champion du palmarès n'est pas le 1er du tableau.

Parcours et joueurs : `encyclo_ligues._ligne_parcours` ajoute le nombre de titres de la saison en 6e valeur ; `palmares_joueurs.resultats_saison` n'attribue
« Champion » que d'après elle. Une ligne de tableau sans identifiant ni article n'est pas reliée au champion (aucun titre de joueur d'office).


### Preuve « champion », tableaux écartés et contrôle (22/12/2026, relecture du lot 2 bis)

- **Preuve « champion »** (dernière preuve d'`identifier_fichier`) : même championnat, même saison, un seul champion au palmarès (ou un par tournoi, un par un), ligne 1re du tableau (ou de la poule du tournoi), noms concordants (`noms_concordants` : tous les mots distinctifs du nom le plus court, égaux ou préfixe de 4 lettres et des trois quarts) et aucune autre ligne concordante. Éléments ou identifiants différents, ou deux lignes d'un même tableau : refus, listé. Journal `[CHAMPION]` ; ligne et champion portent `preuve: "champion"`.
- **Champion relié à aucune ligne** : la ligne qui pourrait être la sienne (1re ou nom concordant, sans élément prouvé différent) porte `titre_inconnu` ; le parcours publie `None` (inconnu), jamais 0.
- **Élément partagé** (deux clubs fusionnés depuis, ex. Pezoporikos et EPA Larnaca -> AEK Larnaca) : l'élément ne réunit rien, le champion est relié par le nom que cite le palmarès.
- **Tableau écarté** (`statut: "douteux"`, raison dans `douteux`, lignes gardées dans `rows_douteux`) : champion du palmarès absent (identité et nom) ET soit moins de 70 % des clubs des saisons voisines fiables, soit toutes les lignes sont d'autres clubs (une sans élément tolérée sur 10 clubs ou plus sans continuité avec les voisines). Le champion reste affiché ; records, « Saisons passées » et parcours ignorent le tableau. Jugement refait à chaque identification ; saison relue après 30 jours.
- **Liga 1952-53** : le classement à 16 clubs, refusé pour une seule coquille (matchs joués), prime sur la poule de promotion ; publié tel quel avec `controles.matchs_incoherents`.
- **Deux champions la même année** (deux fédérations : Argentine 1932, Brésil 1968, Costa Rica 1961) : les deux sont gardés.
- **`controle.hors_periode`** : toutes les saisons connues et aucun club au-dessus du décompte de la page : les écarts viennent de titres antérieurs, sans mention « à vérifier ».
