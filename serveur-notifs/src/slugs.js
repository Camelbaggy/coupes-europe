// Compétitions connues du serveur. `SLUG_ESPN` est le MIROIR de la table `SLUG_ESPN` d'index.html (bloc « EN DIRECT ») : toute compétition ajoutée
// à la page doit l'être ici (contrôle : `npm test` compare les deux fichiers si le dépôt est complet).
export const SLUG_ESPN = {
  ucl: 'uefa.champions', uel: 'uefa.europa', uecl: 'uefa.europa.conf', fl1: 'fra.1', fl2: 'fra.2', pl: 'eng.1', liga: 'esp.1',
  sa: 'ita.1', bl: 'ger.1', eng2: 'eng.2', bl2: 'ger.2', sb: 'ita.2', ll2: 'esp.2',
  por: 'por.1', ned: 'ned.1', bel: 'bel.1', tur: 'tur.1', aut: 'aut.1', gre: 'gre.1', nor: 'nor.1', den: 'den.1',
  bra: 'bra.1', arg: 'arg.1', col: 'col.1', ecu: 'ecu.1', uru: 'uru.1', mex: 'mex.1', mls: 'usa.1', crc: 'crc.1', hon: 'hon.1', gua: 'gua.1',
  rsa: 'rsa.1', ksa: 'ksa.1', jpn: 'jpn.1',
  cdm: 'fifa.world', euro: 'uefa.euro', ldn: 'uefa.nations', cdmc: 'fifa.cwc', ci: 'fifa.intercontinental_cup',
  ccc: 'concacaf.champions', gold: 'concacaf.gold', cnl: 'concacaf.nations.league',
  cafcl: 'caf.champions', cafcc: 'caf.confed', can: 'caf.nations', lib: 'conmebol.libertadores', sud: 'conmebol.sudamericana', copa: 'conmebol.america',
  acle: 'afc.champions', acl2: 'afc.cup', acup: 'afc.asian.cup',
  cdf: 'fra.coupe_de_france', tdc: 'fra.super_cup', fac: 'eng.fa', dfb: 'ger.dfb_pokal', cit: 'ita.coppa_italia', cdr: 'esp.copa_del_rey',
};

// Compétitions de sélections nationales (équipe identifiée par son code, comme les fiches de nations) ; les autres sont des compétitions de clubs.
export const SELECTIONS = new Set(['cdm', 'euro', 'ldn', 'can', 'copa', 'acup', 'gold', 'cnl']);
// Famille « clubs » des compétitions INTERNATIONALES de clubs relevées chez ESPN (= `competitions[k].famille == "clubs"` de l'agenda publié, hors la Ligue des
// champions de l'OFC que l'agenda seul couvre) : coupes d'Europe, Coupe du monde des clubs, Coupe intercontinentale, coupes continentales des autres confédérations.
// Source UNIQUE de la cible « Clubs français à l'international » (type `francais_continental`, clé conservée) et des compétitions où un club favori est relevé.
export const CLUBS_INTERNATIONAUX = ['ucl', 'uel', 'uecl', 'cdmc', 'ci', 'ccc', 'cafcl', 'cafcc', 'lib', 'sud', 'acle', 'acl2'];
// Famille « sélections » (= `SELECTIONS`) : source de la cible « Équipe de France (toutes compétitions) » (type `equipe_france`) et des compétitions d'une sélection favorite.
export const SELECTIONS_INTERNATIONALES = [...SELECTIONS];
export const CODE_FRANCE = 'FRA';

export const NOMS_COMP = {
  ucl: 'Ligue des champions', uel: 'Ligue Europa', uecl: 'Ligue Conférence', fl1: 'Ligue 1', fl2: 'Ligue 2', pl: 'Premier League', liga: 'Liga',
  sa: 'Serie A', bl: 'Bundesliga', eng2: 'Championship', bl2: '2. Bundesliga', sb: 'Serie B', ll2: 'LaLiga 2', por: 'Liga Portugal', ned: 'Eredivisie',
  bel: 'Pro League', tur: 'Süper Lig', aut: 'Bundesliga (Autriche)', gre: 'Super League', nor: 'Eliteserien', den: 'Superliga',
  cdf: 'Coupe de France', tdc: 'Trophée des champions', fac: 'FA Cup', dfb: 'DFB-Pokal', cit: 'Coppa Italia', cdr: 'Copa del Rey',
  cdm: 'Coupe du monde', euro: 'Euro', ldn: 'Ligue des nations', cdmc: 'Coupe du monde des clubs', ci: 'Coupe intercontinentale',
  mls: 'MLS', bra: 'Brasileirão', arg: 'Liga Profesional', mex: 'Liga MX', ksa: 'Saudi Pro League', jpn: 'J1 League',
  ccc: 'Coupe des champions CONCACAF', gold: 'Gold Cup', cnl: 'Ligue des nations CONCACAF', cafcl: 'Ligue des champions CAF',
  cafcc: 'Coupe de la Confédération', can: "Coupe d'Afrique des nations", lib: 'Copa Libertadores', sud: 'Copa Sudamericana', copa: 'Copa América',
  acle: 'Ligue des champions AFC', acl2: 'AFC Cup', acup: "Coupe d'Asie",
};
// Compétitions que le serveur ne relève PAS chez ESPN (lues sur FotMob ou ailleurs) mais que l'agenda publié couvre : suivables aux niveaux « score final » et
// « résumé » seulement, avec un délai d'environ 30 minutes (aucun direct). Miroir de `COMPS_DIFFERES` d'index.html ; clés = celles de l'agenda (agenda_widgets.py).
export const COMPS_AGENDA = {
  fl3: 'Ligue 3', cze: 'Chance Liga', pol: 'Ekstraklasa', sui: 'Super League (Suisse)', cyp: 'First Division (Chypre)', egy: 'Premier League (Égypte)',
  mar: 'Botola Pro', alg: 'Ligue 1 (Algérie)', tun: 'Ligue 1 (Tunisie)', kor: 'K League 1', uae: 'UAE Pro League', qat: 'Qatar Stars League',
  ofcpl: 'OFC Pro League', nzl: 'National League (Nouvelle-Zélande)', ofccl: "Ligue des champions de l'OFC", ofcn: "Coupe d'Océanie des nations",
};
export const nomComp = (k) => NOMS_COMP[k] || COMPS_AGENDA[k] || String(k).toUpperCase();
export const compConnue = (k) => Object.prototype.hasOwnProperty.call(SLUG_ESPN, k);
/** Compétition relevée par l'agenda seulement (résultats différés). */
export const compAgenda = (k) => Object.prototype.hasOwnProperty.call(COMPS_AGENDA, k);
/** Compétition que l'on peut viser dans une règle : relevée chez ESPN ou couverte par l'agenda. */
export const compSuivable = (k) => compConnue(k) || compAgenda(k);
