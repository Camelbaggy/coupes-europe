# Résumés vidéo des matchs (`videos_matchs.py`)

Demande du propriétaire (30/12/2026) : un résumé vidéo sur chaque fiche de match (puis de course), tiré de chaînes OFFICIELLES (télévisions, compétitions, clubs, diffuseurs tiers comme Zack Nani).
- **Langue** : français, puis anglais, puis les autres. **Pays** : vidéo lisible partout ou en France ; une vidéo connue comme bloquée en France n'est jamais affichée.
- **Chaînes non officielles en repli** (décision du propriétaire, 30/12/2026 : « tant qu'on trouve un résumé, c'est le principal » ; la question des droits de la chaîne ne nous concerne pas). L'officielle passe toujours avant.
  Une autre chaîne n'est prise que sur un lien de FotMob (pas de recherche libre) et lisible en France.
- **Ne pas se contenter du mot « résumé »** : Téléfoot et L'Équipe racontent le match (« SCÉNARIO DE DINGUE ! La FOLLE REMONTADA… »). Toute chaîne est jugée sur un faisceau d'indices. Vaut aussi pour le cyclisme.

## Deux voies

1. **FotMob** : `content.matchFacts.highlights.url` de la page de match (celle d'`enrichir_matchs.py`). Chaîne de `CHAINES` ou d'un des deux clubs : officielle ; toute autre : repli. Relu à chaque passage les 2 premiers jours, puis une fois par jour jusqu'à J + 10, puis plus jamais.
2. **Chaînes en français** (`LECTURE`) : dernières vidéos (flux RSS, 15 par chaîne, sans les « shorts » ; avec la clé, liste complète). Une vidéo est retenue si :
   - rien d'exclu (`EXCLUS` : débrief, réaction, conférence, tirage, top buts, archives, féminines, jeunes, autres sports) ; durée de 1 à 30 min si elle est connue ;
   - **résumé annoncé** par le titre OU par la description (paragraphes répétés d'une vidéo à l'autre retirés : « tous les résumés sont sur l'application »), OU forme propre à la chaîne (`souple` : compétition nommée, sans score : chez L'Équipe
     « France 2-1 Turquie : … » est un débrief de plateau), OU, avec la clé, durée plausible + compétition ou score dans le titre ;
   - les deux équipes citées (l'une peut ne l'être que dans la description), score du titre identique, compétition nommée concordante, publiée de J à J + 5, UN seul match possible.

## Pièges mesurés

- **Ligue 1 et Ligue 2** (signalé par le propriétaire, 30/12/2026) : la chaîne de la ligue publie DEUX versions de chaque match. L'anglaise (« Week 14 », celle que donne FotMob) est bloquée en France pour la Ligue 1 ; la française
  (« … | 14ème journée - Ligue 1 McDonald's ») est lue dans `LECTURE`, avec l'affiche et le score de sa description (`AFFICHE`) et `preuve_fr`.
- **Chaînes ajoutées le 30/12/2026** après l'audit, droits vérifiés un à un (Argentine, Colombie, Norvège, Tchéquie, Corée, DFB, etc.).
- **beIN SPORTS France** : le lecteur refuse la vidéo dans notre page (« a bloqué sa diffusion sur ce site »), alors que l'API la dit intégrable. Pas de contournement : `HORS_PAGE` ouvre directement YouTube.
- **Matchs « introuvables » chez FotMob** (586 au 30/12/2026) : ligues B à D de la Ligue des nations et coupes africaines / CONCACAF non déclarées, et surnoms (OB = Odense, Chivas = Guadalajara). `FM_IDS` complété ici ;
  `trouver_fotmob` accepte à défaut score + date + UNE équipe reconnue, un seul candidat. Toute évolution de ce rapprochement augmente `RAPPROCHEMENT` (les anciens sont repris).
- **Pays-Bas** : clubs (`CLUBS_NL`), ESPN NL et la Bundesliga (2. Bundesliga) lus avec `preuve_fr` (les diffuseurs sont souvent bloqués en France). CBS Golazo et TUDN (coupes d'Europe) : États-Unis seulement, écartés.
- **Clubs des coupes d'Europe** (31/12/2026) : `chaines_clubs.json`, lues avec `preuve_fr`, et seulement quand le club a un match européen de moins de 6 jours sans résumé (tout depuis `depuis` en reprise) pour tenir le quota.
- « Manchester », « Paris », « Madrid », « Inter » seuls ne désignent personne (`COMMUNS`). DAZN France publie du basket avec des villes de foot. ZACK publie des réactions « Al Ahli vs Al-Nassr : … » sans résumé.
- FFF, « French Cup : A - B I Round of 64 » : diffusion INTÉGRALE commentée en anglais (la description dit « Watch live coverage »), pas un résumé.
- Pro League belge : chaque résumé existe en français et en néerlandais (« Samenvatting ») ; le français est retenu.
- « Ligue 1 Officiel » (`UC3vTOqc0vQYQA6R0r38xJ4w`) est une fausse chaîne. Les pages de vidéo de YouTube demandent une connexion depuis un serveur : ne pas chercher à contourner, passer par l'API.
- oEmbed : 200 = lisible dans la page, 401 = lecture refusée (chaîne alors inconnue sans clé, vidéo ignorée).

## Clé YouTube (facultative)

Secret `YOUTUBE_API_KEY` de donnees-football (YouTube Data API v3, 10 000 unités par jour ; `videos` et `playlistItems` coûtent 1, `search` n'est jamais appelé). Jamais dans un fichier, une adresse affichée ou un journal.
Apporte : pays bloqués, durée, chaîne des vidéos à lecture refusée, retrait des vidéos supprimées, relecture tous les 25 jours (les conditions imposent moins de 30). Sans elle, tout fonctionne mais le blocage en France n'est PAS contrôlé ;
CANAL+ Sport Afrique (`preuve_fr`) est ignorée tant que la lecture en France n'est pas prouvée.

## Données et workflow

- `championnats/videos/<comp>.json` (donnees-football, coupes d'Europe comprises) : `{version, matchs: {id: [vidéo, chaîne, langue, lisible dans la page 1/0]}}` ; `etat.json` : essais par match et fiches des vidéos.
- `videos.yml` (donnees-football) : lancé par la veille toutes les heures, nuit comprise ; entrée `depuis` = rattrapage de la saison, se relance tant qu'il reste des matchs.
- Essai réel du 30/12/2026 sans clé (219 matchs du 20 au 29/12) : 124 résumés, aucun mauvais match relevé. Rien chez FotMob pour l'Algérie, la Tunisie, la 2. Bundesliga, l'Afrique du Sud, les Ligues Europa et Conférence.

## Page

Bloc `RÉSUMÉS VIDÉO` d'`index.html`, dans le Déroulé entre l'intérêt et le résumé écrit. Aperçu `i.ytimg.com` ; lecteur `youtube-nocookie.com` créé au toucher seulement, sans rien par-dessus (conditions de YouTube), avec `referrerPolicy` (erreur 153 sinon).
**Petite télé `.mj-tv`** (demande du propriétaire, 30/12/2026) : dans les listes de matchs (vue du jour, onglet Matchs), à gauche du score, sur chaque match terminé qui a un résumé (`videoDispo`), même quand la lecture se fait dans YouTube.
Lecture refusée : le bloc ouvre YouTube. Langue écrite si ce n'est pas le français. **Pendant la lecture, un complément qui arrive ne redessine pas le Déroulé** (`videoEnLecture`). Cache dans `actuTable`.
Essais : `python videos_matchs.py --test` ; `node tools/test_videos_ui.js <url> <dossier> donnees/`.
