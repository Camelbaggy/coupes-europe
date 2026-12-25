// Alertes de PANNE des collectes (25/12/2026) : les échecs des programmes GitHub des 4 dépôts arrivent dans l'appli (réglage facultatif `pannes: true`), avec le
// même jeton que le déclencheur. Sans jeton ou sans appareil abonné : aucune requête GitHub, aucune écriture.
// Un dépôt au plus par exécution (celui qui attend depuis le plus longtemps), chacun au plus toutes les 10 minutes, après les notifications de matchs et le
// déclencheur, sur le budget qu'ils laissent. Deux lectures : les 20 derniers passages terminés de la branche main (échecs `failure`, `timed_out`,
// `startup_failure` et réussites) et les `failure` des dernières 48 h (un programme long, ancien dans la liste, ne doit pas en sortir sans être vu ; réponse
// presque vide hors panne). Avant toute annonce, le programme concerné est relu (liste tronquée : sans conclusion possible, rien n'est annoncé).
// Règles : panne commencée depuis 20 minutes au moins et dernier échec depuis moins de 24 h, aucun passage ultérieur réussi ; une alerte par programme jusqu'à
// la réussite suivante ; rien d'antérieur à l'activation de l'appareil ; silence = reporté (la panne réparée entre-temps n'est pas annoncée) ; plus de 3 d'un
// coup = une notification groupée. Aussi : jeton refusé (401 / 403), une fois par jour ; battement toujours arrêté 30 minutes après une relance.
// L'état (cache_ref `pannes`) ne contient ni jeton ni message d'erreur ; aucun corps de réponse n'est conservé.
import * as S from './stockage.js';
import { enSilence } from './decision.js';
import { jourParis, minutesParis, veilleDe } from './temps.js';
import { PROPRIETAIRE, DEPOTS, CLE_ETAT, jetonGithub, entetes, limiteDeDebit } from './declencheur.js';

export const CLE_PANNES = 'pannes';
export const PAS_LECTURE_MS = 10 * 60_000;
export const ANCIENNETE_MIN_MS = 20 * 60_000;
export const ANCIENNETE_MAX_MS = 24 * 3600_000;
export const FENETRE_ECHECS_MS = 48 * 3600_000;
export const BATTEMENT_ARRETE_MS = 30 * 60_000;
export const GROUPE_AU_DELA = 3;
export const VERIFICATIONS_MAX = 5;
export const TAILLE_PASSAGES_RECENTS = 300_000;   // 20 passages (~13 Ko chacun, mesuré le 25/12/2026)
export const TAILLE_UN_PROGRAMME = 80_000;
const ECHECS = new Set(['failure', 'timed_out', 'startup_failure']);   // `cancelled`, `skipped`, `neutral`… ne disent rien
const SPORT = { 'coupes-europe': 'football', 'donnees-football': 'football', 'courses-cyclistes': 'cyclisme', 'courses-cyclistes-archives': 'cyclisme' };
const PUBLICATION = { 'coupes-europe': 'Publication de l’application', 'donnees-football': 'Publication des données', 'courses-cyclistes': 'Publication de la page', 'courses-cyclistes-archives': 'Publication des archives' };

const adresse = (depot, suite) => `https://api.github.com/repos/${PROPRIETAIRE}/${depot}/actions/${suite}`;
const conclu = (p) => p.conclusion === 'success' || ECHECS.has(p.conclusion);

/** Passage terminé de la liste GitHub, réduit à l'utile ; null s'il est illisible. */
function lirePassage(x, depot) {
  if (!x || x.status !== 'completed' || (x.head_branch && x.head_branch !== 'main')) return null;
  const cree = Date.parse(x.created_at), fin = Date.parse(x.updated_at);
  if (!Number.isFinite(cree) || !Number.isFinite(fin) || !Number.isInteger(x.id) || !Number.isInteger(x.workflow_id)) return null;
  let nom = String(x.name || x.path || 'programme').trim();
  if (nom === 'pages build and deployment') nom = PUBLICATION[depot] || 'Publication des pages';
  else if (nom.startsWith('.github/')) nom = nom.split('/').pop();
  return { id: x.id, wf: x.workflow_id, nom: nom.slice(0, 80), conclusion: x.conclusion, cree, fin };
}

const nouvelleSerie = (depot, p) => ({ depot, wf: p.wf, nom: p.nom, serie: p.id, premier: p.cree, debut: p.fin, cree: p.cree, fin: p.fin });

/**
 * Reporte les passages lus dans l'état (`suivis` : une entrée par programme en panne, ou réparé depuis peu). `vuDepuis` = date du plus ancien passage de la
 * liste récente : au-delà, une réussite a pu passer inaperçue, l'entrée est marquée à vérifier.
 */
export function integrer(suivis, depot, passages, vuDepuis) {
  for (const p of [...passages].sort((a, b) => a.cree - b.cree)) {
    if (!conclu(p)) continue;
    const cle = `${depot}/${p.wf}`, e = suivis[cle];
    if (p.conclusion === 'success') { if (e && !e.ok && p.cree >= e.cree) { e.ok = p.cree; delete e.verifier; } continue; }
    if (!e || (e.ok && p.cree > e.ok)) suivis[cle] = nouvelleSerie(depot, p);
    else if (!e.ok && p.cree > e.cree) {
      if (e.cree < vuDepuis) e.verifier = true;
      Object.assign(e, { cree: p.cree, fin: p.fin, nom: p.nom });
    }
  }
}

/** Relecture d'un programme (passages terminés, récents d'abord) : met l'entrée à jour. Faux : impossible de conclure, rien ne doit être annoncé. */
export function conclure(e, passages) {
  const l = passages.filter(conclu).sort((a, b) => b.cree - a.cree);
  if (!l.length) return false;
  if (l[0].conclusion === 'success') { if (l[0].cree < e.cree) return false; e.ok = l[0].cree; delete e.verifier; return true; }
  if (l[0].cree < e.cree) return false;
  const i = l.findIndex((p) => p.conclusion === 'success');
  if (i > 0 && l[i].cree >= e.premier) Object.assign(e, nouvelleSerie(e.depot, l[i - 1]));   // réussite passée inaperçue : nouvelle série
  Object.assign(e, { cree: l[0].cree, fin: l[0].fin });
  delete e.verifier;
  return true;
}

const heure = (ms) => { const m = minutesParis(ms); return `${Math.floor(m / 60)}\u00a0h\u00a0${String(m % 60).padStart(2, '0')}`; };
export function quand(ms, maintenant) {
  const j = jourParis(ms), auj = jourParis(maintenant);
  return j === auj ? `à ${heure(ms)}` : j === veilleDe(auj) ? `hier à ${heure(ms)}` : `le ${j.slice(8)}/${j.slice(5, 7)} à ${heure(ms)}`;
}

const message = (titre, corps, cle, lienPage) => ({ titre, corps, data: { type: 'panne', match_id: cle, lien: lienPage } });
export const composerPanne = (p, lienPage) => message(`Collecte en panne : ${SPORT[p.depot]}`, p.texte, p.cle, lienPage);
export function composerGroupe(liste, lienPage) {
  const sports = ['football', 'cyclisme'].filter((s) => liste.some((p) => SPORT[p.depot] === s));
  const l = liste.slice(0, 6).map((p) => p.texte);
  if (liste.length > 6) l.push(`et ${liste.length - 6} ${liste.length - 6 > 1 ? 'autres' : 'autre'}`);
  return message(`Collectes en panne : ${sports.join(' et ')}`, l.join('\n'), `groupe-${liste[0].cle}`, lienPage);
}
export const composerJeton = (maintenant, lienPage) => message('Le jeton GitHub ne fonctionne plus',
  `Les collectes ne sont plus surveillées ni relancées. Refus constaté ${quand(maintenant, maintenant)}.`, 'panne-jeton', lienPage);

/** Le dépôt à lire maintenant (null : aucun n'est dû). */
export function depotALire(lus, maintenant) {
  const dus = DEPOTS.filter((d) => maintenant - (lus[d] || 0) >= PAS_LECTURE_MS);
  return dus.sort((a, b) => (lus[a] || 0) - (lus[b] || 0))[0] || null;
}

/** Une lecture de l'API : { passages } ou { refus: true } (jeton) ou {} (panne passagère : rien à en conclure). */
async function demander({ fetchFn, budget, jeton, depot }, suite) {
  if (!budget.reserverFetch(1)) return {};
  try {
    const r = await fetchFn(adresse(depot, suite), { headers: entetes(jeton), redirect: 'manual' });
    const texte = await r.text();
    if (!r.ok) return (r.status === 401 || r.status === 403) && !limiteDeDebit(r, texte) ? { refus: true } : {};
    budget.noterOctets(texte.length);
    const l = JSON.parse(texte).workflow_runs;
    return Array.isArray(l) ? { passages: l.map((x) => lirePassage(x, depot)).filter(Boolean) } : {};
  } catch { return {}; }
}

/** Lecture d'un dépôt et annonces. `devices` = appareils qui ont `pannes`. */
export async function traiterPannes({ env, db, devices, fetchFn, budget, maintenant }) {
  const jeton = jetonGithub(env);
  if (!jeton || !devices.length) return null;
  const stock = S.stockageCache(db);
  const etat = (await stock.lire(CLE_PANNES)) || {};
  const lus = etat.depots || {}, suivis = etat.suivis || {};
  const depot = depotALire(lus, maintenant);
  if (!depot || budget.fetchRestants < 2 || !budget.peutLire(TAILLE_PASSAGES_RECENTS)) return null;
  lus[depot] = maintenant;
  const garder = () => stock.ecrire(CLE_PANNES, { depots: lus, suivis, lu: etat.lu || null });
  const api = { fetchFn, budget, jeton, depot };

  // 1. Lecture du dépôt.
  const recents = await demander(api, 'runs?branch=main&status=completed&per_page=20&exclude_pull_requests=true');
  let refus = !!recents.refus;
  if (recents.passages) {
    const depuis = new Date(maintenant - FENETRE_ECHECS_MS).toISOString().slice(0, 19) + 'Z';
    const anciens = await demander(api, `runs?branch=main&status=failure&created=${encodeURIComponent('>=' + depuis)}&per_page=10&exclude_pull_requests=true`);
    refus = refus || !!anciens.refus;
    const tous = new Map([...(anciens.passages || []), ...recents.passages].map((p) => [p.id, p]));
    integrer(suivis, depot, [...tous.values()], recents.passages.length ? Math.min(...recents.passages.map((p) => p.cree)) : 0);
    etat.lu = maintenant;
  }
  for (const [k, e] of Object.entries(suivis)) if (maintenant - (e.ok || e.fin) > (e.ok ? 3 : 60) * 86_400_000) delete suivis[k];

  // Relecture d'un programme, au plus VERIFICATIONS_MAX par exécution ; vrai si on peut conclure.
  let verifications = 0;
  const verifier = async (e) => {
    if (e.controle === maintenant) return true;
    if (verifications >= VERIFICATIONS_MAX || !budget.peutLire(TAILLE_UN_PROGRAMME)) return false;
    verifications++;
    const r = await demander({ ...api, depot: e.depot }, `workflows/${e.wf}/runs?branch=main&status=completed&per_page=5&exclude_pull_requests=true`);
    if (!r.passages || !conclure(e, r.passages)) return false;
    e.controle = maintenant;
    return true;
  };
  // Réussite peut-être passée inaperçue (liste tronquée, ou panne ancienne qui n'apparaît plus) : relecture sans attendre une annonce.
  const ancienne = Object.values(suivis).find((e) => !e.ok && e.depot === depot && maintenant - e.fin > ANCIENNETE_MAX_MS && maintenant - (e.controle || 0) > 6 * 3600_000);
  for (const e of [...Object.values(suivis).filter((x) => !x.ok && x.verifier), ...(ancienne ? [ancienne] : [])]) await verifier(e);

  // 2. Annonces (rien pendant le silence : reprises à un passage suivant).
  const minutes = minutesParis(maintenant);
  const prets = devices.filter((d) => !enSilence(d.reglages.silence, minutes));
  if (!prets.length) { await garder(); return { depot }; }
  const battements = (await stock.lire(CLE_ETAT))?.depots || {};
  const jetonRefuse = refus || Object.values(battements).some((d) => /HTTP 40[13]$/.test(d.erreur || '') && maintenant - (d.erreur_le || 0) < 40 * 60_000);
  const arretes = DEPOTS.flatMap((n) => {
    const d = battements[n];
    if (!d || !d.arret_depuis || d.arret_vu - d.arret_depuis < BATTEMENT_ARRETE_MS || maintenant - d.arret_vu > BATTEMENT_ARRETE_MS) return [];
    return [{ cle: `panne:battement:${n}:${d.arret_depuis}`, depot: n, depuis: d.arret_vu, texte: `Battement arrêté (${n}) depuis ${heure(d.arret_depuis)}` }];
  });
  const candidats = Object.values(suivis).filter((e) => !e.ok && maintenant - e.debut >= ANCIENNETE_MIN_MS && maintenant - e.fin < ANCIENNETE_MAX_MS);
  if (!jetonRefuse && !arretes.length && !candidats.length) { await garder(); return { depot }; }

  const annonces = await S.lirePannesAnnoncees(db); budget.noterD1();
  const clePanne = (e) => `panne:${e.depot}:${e.wf}:${e.serie}`;
  const activation = (d) => annonces.get(d.id)?.get('panne:actif') ?? d.maj ?? 0;
  const inedit = (d, cle, depuis) => depuis >= activation(d) && !annonces.get(d.id)?.has(cle);
  const confirmees = [];
  for (const e of candidats) {
    if (!prets.some((d) => inedit(d, clePanne(e), e.fin))) continue;
    if (!await verifier(e)) continue;
    if (!e.ok && maintenant - e.debut >= ANCIENNETE_MIN_MS && maintenant - e.fin < ANCIENNETE_MAX_MS) confirmees.push({ cle: clePanne(e), depot: e.depot, depuis: e.fin, texte: `${e.nom} · échec ${quand(e.fin, maintenant)}` });
  }

  const ecritures = [];
  for (const d of prets) {
    const jetonDejaDit = [...(annonces.get(d.id) || [])].some(([k, t]) => k.startsWith('panne:jeton:') && maintenant - t < ANCIENNETE_MAX_MS);
    if (jetonRefuse && !jetonDejaDit) ecritures.push(S.requeteEnvoi(db, d.id, `panne:jeton:${maintenant}`, 2, composerJeton(maintenant, env.LIEN_PAGE), maintenant));
    const liste = [...confirmees, ...arretes].filter((p) => inedit(d, p.cle, p.depuis));
    if (liste.length <= GROUPE_AU_DELA) for (const p of liste) ecritures.push(S.requeteEnvoi(db, d.id, p.cle, 2, composerPanne(p, env.LIEN_PAGE), maintenant));
    else {
      ecritures.push(S.requeteEnvoi(db, d.id, `panne-groupe:${maintenant}`, 2, composerGroupe(liste, env.LIEN_PAGE), maintenant));
      for (const p of liste) ecritures.push(S.requeteEnvoiGroupe(db, d.id, p.cle, maintenant));
    }
  }
  for (let i = 0; i < ecritures.length; i += 100) await db.batch(ecritures.slice(i, i + 100));
  await garder();
  return { depot, annonces: ecritures.length };
}

/** Vue publique pour /sante : dernière lecture et nombre de programmes en panne. Rien d'autre. */
export const pannesPublic = (etat) => ({ derniere_lecture: etat?.lu || null, en_cours: Object.values(etat?.suivis || {}).filter((e) => !e.ok).length });
