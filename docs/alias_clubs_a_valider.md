# Alias de clubs à valider (historiques des championnats)

État du 22/12/2026. **Aucun alias n'est activé** : `alias_clubs_historique.json` n'applique que les entrées portant `valide_le`. Ce document liste les clubs
restés éclatés faute de preuve automatique (aucun identifiant ESPN / FotMob commun, aucun article Wikipédia ni élément Wikidata commun, aucune
redirection) et, pour chacun, la preuve qu'un humain peut vérifier en moins d'une minute. Les candidats viennent de `tools/mesure_identites_historiques.py` /
`tools/mesure_titres_historiques.py` (noms de champions qui partagent un mot distinctif) ; les « saisons communes » sont les saisons où les DEUX noms
figurent dans le classement d'un même championnat (un même club n'apparaît jamais sous deux noms la même saison : 0 = compatible, > 0 = clubs distincts).
Preuve = ce qui reste à lire ; le critère 0 saison commune est nécessaire, jamais suffisant. Format d'une entrée à activer :
`{"<ligue>": {"<nom publié>": {"vers": "<nom publié canonique>", "source": "<URL>", "valide_le": "AAAA-MM-JJ"}}}` (voir l'en-tête du fichier).

**Réserve** : les pages Wikipédia citées n'ont pas été relues ligne à ligne ici (seul le critère « 0 saison commune » est mesuré) ; les « palmarès » entre parenthèses sont ceux que je connais et doivent être confirmés sur la page. Seuls Anderlecht (34), Genk (4) et l'Espérance (33) recoupent un total connu.

## A. Propositions (même club, changement d'écriture ou de nom)

| Ligue | Noms publiés réunis (titres) | Saisons | Preuve à vérifier | Total obtenu |
|---|---|---|---|---|
| bel | R. SC ANDERLECHTOIS (19), R.SC ANDERLECHTOIS (2), R. SC Anderlechtois (1), R. SC ANDERLECHT (5), RSC Anderlecht (7) | 1935-36 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/Royal_Sporting_Club_Anderlecht (un seul club, matricule 35) | **34** (= palmarès officiel 34 : contrôle indépendant concordant) |
| bel | R. STANDARD CL (6), R. STANDARD DE LIÈGE (2), Standard Liege (1), Standard de Liège (1) | 1957-58 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/Standard_de_Li%C3%A8ge | 10 attendus ; la source en donne 10 si 2008-09 est lisible (voir § C) |
| bel | KRC Genk (2), K. RC GENK (2) | 1998-99 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/KRC_Genk | **4** (= palmarès : 1999, 2002, 2011, 2019) |
| bel | Union Saint-Gilloise (1+1+1+2…), UNION SAINT-GILLOISE (1), UNION SAINT-GILLOISE SR (1), UNION ST-GILLOISE SR (3), Union SG (1) | 1904-05 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/Royale_Union_Saint-Gilloise (« SR » = Société royale, 1re moitié du XXe siècle) | à additionner par la page ; palmarès officiel 12 (les saisons illisibles de la Belgique manquent : 12) |
| bel | Beerschot AC (1), BEERSCHOT AC (2), R. BEERSCHOT AC (4), R. Beerschot AC (1) | 1900-01 → 1967-68, 0 commune | https://fr.wikipedia.org/wiki/Beerschot_VAC (Royal Beerschot AC, dissous 1999 puis club refondé Beerschot-Wilrijk : **seuls les titres d'avant 1999 sont ici, le successeur est distinct**) | **8** par la source ; Wikipédia en annonce 7 : **à contrôler** (§ C) |
| bel | DARING CB (2), DARING CB SR (3), Daring CB (1) | 1904-05 → 1936-37, 0 commune | https://fr.wikipedia.org/wiki/Daring_Club_de_Bruxelles (fusionné en 1973 dans le RWDM : le RWDM reste un club distinct) | 6 (palmarès : 6) |
| bel | CS BRUGEOIS (1), R. CS BRUGEOIS (2) | 1910-11 → 1929-30, 0 commune | https://fr.wikipedia.org/wiki/Cercle_Bruges_KSV (Cercle Brugge, ex « Cercle Sportif Brugeois ») | 3 (palmarès : 3) |
| bel | FC LIEGEOIS (1), R. FC LIÉGEOIS (2) | 1895-96 → 1952-53 | https://fr.wikipedia.org/wiki/Royal_Football_Club_Li%C3%A9geois (**RFC Liège, pas le Standard**) | 3 (palmarès : 3) |
| bel | K. LIERSCHE SK (1), K. Liersche SK (1) | 1931-32 → 1946-47 | https://fr.wikipedia.org/wiki/Lierse_SK | 2 sur les saisons lues (Lierse : 4 titres au total ; saisons manquantes ou non lues, à contrôler) |
| bel | RACING CB (1), Racing CB (2) | 1895-96 → 1920-21 | https://fr.wikipedia.org/wiki/Racing_Club_de_Bruxelles | écriture seule (majuscules) ; voir § B pour « Rés. Racing CB » |
| hon | Olimpia (22) + Club Deportivo Olimpia (10) ; Motagua (9) + FC Motagua (2) ; Marathón (1) + Club Deportivo Marathón (2) | 1967-68 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/Club_Deportivo_Olimpia ; https://fr.wikipedia.org/wiki/Fútbol_Club_Motagua ; https://fr.wikipedia.org/wiki/Club_Deportivo_Marath%C3%B3n | Olimpia 32, Motagua 11, Marathón 3 |
| tun | Espérance de Tunis (25) + Espérance (8) | 1956-57 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/Esp%C3%A9rance_sportive_de_Tunis | **33** (palmarès officiel : 33) |
| gua | CSD Municipal (7) + Municipal (7) | 1942-43 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/CSD_Municipal | 14 |
| gua | Deportivo Suchitepéquez (1) + Suchitepequez (1) | 1961-62 → 2017-18, 0 commune | https://fr.wikipedia.org/wiki/Deportivo_Suchitep%C3%A9quez | 2 |
| pol | Legia Varsovie (4) + Legia Warszawa (3) | 1995-96 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/Legia_Varsovie (même club : nom français / polonais) | 7 sur la période lue |
| ecu | LDU Quito (2) + Liga de Quito (3) | 2005 → 2025, 0 commune | https://fr.wikipedia.org/wiki/Liga_Deportiva_Universitaria_de_Quito | 5 (Liga de Quito = LDU Quito) |
| kor | Jeonbuk Hyundai Motors (3) + Jeonbuk Hyundai Motors FC (6) | 1994 → 2025, 0 commune | https://fr.wikipedia.org/wiki/Jeonbuk_Hyundai_Motors_FC | 9 |
| kor | Ulsan Hyundai (1) + Ulsan HD FC (5) | 1984 → 2025, 0 commune | https://fr.wikipedia.org/wiki/Ulsan_HD_FC (rebaptisé Ulsan HD en 2021) | 6 |
| uae | Sharjah SC (3) + Sharjah Cultural Club (1) | 1974-75 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/Sharjah_Cultural_Club | 4 |
| uae | Al-Ahli Dubaï (4) + Shabab Al-Ahli Dubai FC (4) | 1974-75 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/Shabab_Al-Ahli_Dubai_FC (fusion Al-Ahli + Shabab + Dubai CC en 2017 : **vérifier que la fusion est bien la continuation du club d'origine**, voir § B) | 8 |
| cyp | APOEL (21) + APOEL Nicosia (5) ; Omonia (21) + Omonia Nicosia (2) | 1934-35 / 1953-54 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/APOEL_Nicosie ; https://fr.wikipedia.org/wiki/AC_Omonia_Nicosie | APOEL 26, Omonia 23 |
| nzl | Auckland City (1) + Auckland City FC (10) | 2005 → 2025, 0 commune | https://fr.wikipedia.org/wiki/Auckland_City_Football_Club | 11 |
| bl2 | 1. FC Kaiserslautern (1) + Kaiserslautern (1) | 1996-97 / 2006-07 → 2025-26, 0 commune | https://fr.wikipedia.org/wiki/1._FC_Kaiserslautern | 2 |

## B. Paires écartées (et pourquoi)

- **Ulsan Hyundai / Jeonbuk Hyundai Motors** (kor) et **Jeju United / Incheon United** : noms voisins mais 18 et 11 saisons communes = clubs distincts.
- **LDU Quito / Deportivo Quito** (ecu) : 36 saisons communes, deux clubs distincts.
- **Al-Ahli Dubaï / Al Nasr Dubaï / Al-Shabab** (uae) : 24 et 2 saisons communes, clubs distincts avant 2017. La fusion de 2017 (Shabab Al-Ahli) reste à trancher par le propriétaire : l'entité née de la fusion n'est pas un simple changement de nom.
- **Waitakere United / Birkenhead United** (nzl) : aucun lien de nom ; Waitakere a disparu en 2020 (Birkenhead est un autre club, 2021 →).
- **Widzew Łódź / ŁKS Łódź** (pol), **AEL Limassol / Apollon Limassol**, **Olympiakos / Omonia / APOEL Nicosie**, **EPA / Pezoporikos Larnaca** (cyp) : clubs différents d'une même ville, saisons communes > 0.
- **Union Saint-Gilloise / Racing / Daring** (bel) : trois clubs bruxellois distincts. **Daring CB** et **RWDM / Racing White Daring** : fusion de 1973, JAMAIS réunis. **Rés. Racing CB** (1897-98) : équipe RÉSERVE classée 1re dans la source (ligne probablement mal lue), ni fusionnée ni comptée avec Racing CB ; à signaler à la source.
- **Beerschot AC (avant 1999) / Beerschot-Wilrijk (refondé 2013)** : club refondé = distinct dans Wikidata, jamais réunis.
- **FC Liégeois / Standard de Liège** : deux clubs distincts (le RFC Liège n'est pas le Standard).

## C. Totaux à contrôler par un humain

- **bel / Beerschot : 8 titres** par la source (1921-22, 1923-24, 1924-25, 1925-26, 1927-28, 1928-29, 1937-38, 1938-39) contre 7 annoncés par Wikipédia : une saison (1928-29 ?) est peut-être attribuée à tort ; non corrigé, car la règle est de publier ce que dit la source.
- **bel / Standard** : 9 titres lus sur 10 (2008-09 absent : une des 12 saisons belges illisibles).
- **ecu / Deportivo Quito** et **col** : 24 et 26 saisons à plusieurs tableaux sans poule de titre identifiable = **non départagées**, aucun titre compté (voir `non_departages` de chaque fichier).
- **uru, ll2, arg, crc** : même cas (poules sans mot « finale » / « titre ») ; relire `non_departages` avant d'élargir la règle `_poule_de_titre`.
