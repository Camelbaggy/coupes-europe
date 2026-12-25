// Alertes de panne des collectes : détection (20 min, 24 h, réussite, série, annulé), activation, silence, doublons, jeton, battement, budget, /sante.
import test from 'node:test';
import assert from 'node:assert/strict';
import { executerCron } from '../src/cron.js';
import { oublierJeton } from '../src/fcm.js';
import { validerReglages } from '../src/reglages.js';
import { traiterPannes, CLE_PANNES, VERIFICATIONS_MAX } from '../src/pannes.js';
import { DEPOTS, CLE_ETAT } from '../src/declencheur.js';
import { Budget } from '../src/budget.js';
import { ecrireReglages, gererRequete } from '../src/api.js';
import { purger, stockageCache } from '../src/stockage.js';
import { creerD1 } from './aide/d1.js';
import { ENV, compteFactice } from './aide/outils.js';

const MIN = 60_000, H = 3600_000, J = 24 * H;
const T0 = Date.parse('2026-12-23T12:00:00Z');   // 13 h à Paris
const JETON = 'github_pat_SECRET_A_NE_JAMAIS_MONTRER';
const iso = (t) => new Date(t).toISOString();
let suivant = 1000;
/** Passage terminé à l'instant `t` (créé 2 minutes avant). */
const run = (t, conclusion = 'failure', x = {}) => ({ id: ++suivant, workflow_id: 7, name: 'Championnats (collecte d\'un jour)', status: 'completed', head_branch: 'main', conclusion, created_at: iso(t - 2 * MIN), updated_at: iso(t), ...x });

function monde({ jeton = JETON } = {}) {
  oublierJeton();
  const db = creerD1();
  const env = { ...ENV, DB: db, FIREBASE_COMPTE_SERVICE: JSON.stringify(compteFactice().compte), ...(jeton ? { GITHUB_JETON: jeton } : {}) };
  // m.runs[dépôt] : passages ; m.caches : ids absents des listes récentes (liste tronquée) ; m.statut : réponse de l'API GitHub.
  const m = { runs: {}, caches: new Set(), statut: 200, panneReseau: false, programme: null, texte: null }, appels = [], envois = [];
  const rep = (statut, corps) => ({ ok: statut < 300, status: statut, json: async () => corps, text: async () => (typeof corps === 'string' ? corps : JSON.stringify(corps)) });
  const fetchFn = async (url, init = {}) => {
    appels.push({ url, init });
    if (url.startsWith('https://api.github.com/')) {
      if (m.panneReseau) throw new Error('réseau');
      if (url.includes('/battement.yml/')) return init.method === 'POST' ? rep(m.statut === 200 ? 204 : m.statut, '') : rep(m.statut, m.battement ?? { workflow_runs: [{ status: 'in_progress' }] });
      if (m.statut !== 200) return rep(m.statut, m.texte ?? '');
      const depot = url.split('/')[5], tous = [...(m.runs[depot] || [])].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
      const wf = /\/workflows\/(\d+)\/runs/.exec(url);
      if (wf) return m.programme ?? rep(200, { workflow_runs: tous.filter((r) => r.workflow_id === +wf[1]).slice(0, 5) });
      if (url.includes('status=failure')) { const depuis = Date.parse(decodeURIComponent(/created=([^&]+)/.exec(url)[1]).slice(2)); return rep(200, { workflow_runs: tous.filter((r) => r.conclusion === 'failure' && Date.parse(r.created_at) >= depuis).slice(0, 10) }); }
      return rep(200, { workflow_runs: tous.filter((r) => !m.caches.has(r.id)).slice(0, 20) });
    }
    if (url.includes('/clubs/index.json')) return rep(200, { clubs: [] });
    if (url.includes('correspondances.json')) return rep(200, { correspondances: {} });
    if (url === 'https://oauth2.example/token') return rep(200, { access_token: 'AT', expires_in: 3600 });
    if (url.includes('fcm.googleapis.com')) { const x = JSON.parse(init.body).message; envois.push({ jeton: x.token, titre: x.notification.title, corps: x.notification.body, data: x.data, canal: x.android.notification.channel_id }); return rep(200, { name: 'm' }); }
    throw new Error(`URL inattendue : ${url}`);
  };
  const ajouter = async (id, { actif = T0 - J, silence, pannes = true } = {}) => {
    db.base.prepare('INSERT INTO appareils (id, secret_hash, jeton_fcm, cree_le, maj_le, actif_le) VALUES (?,?,?,?,?,?)').run(id, 'h', `jeton-${id}`, 1, 1, 1);
    const v = validerReglages({ version: 2, regles: [], silence, pannes }); assert.ok(v.ok, JSON.stringify(v));
    await ecrireReglages(db, id, v.reglages, actif);
  };
  /** Exécutions à la minute de `de` à `a` (comprises) : renvoie les envois FCM faits pendant ce temps. */
  const tourner = async (de, a = de) => { envois.length = 0; for (let t = de; t <= a; t += MIN) await executerCron(env, { maintenant: t, fetch: fetchFn }); return [...envois]; };
  const api = () => appels.filter((x) => x.url.startsWith('https://api.github.com/') && !x.url.includes('battement.yml'));
  const etat = async () => await stockageCache(db).lire(CLE_PANNES);
  return { db, env, m, ajouter, tourner, appels, api, etat, fetchFn };
}

test('réglages : champ pannes facultatif, booléen, absent ou false = coupé', () => {
  assert.equal(validerReglages({ version: 2, regles: [], pannes: true }).reglages.pannes, true);
  for (const p of [false, null, undefined]) assert.equal('pannes' in validerReglages({ version: 2, regles: [], pannes: p }).reglages, false);
  for (const p of ['oui', 1, {}]) assert.equal(validerReglages({ version: 2, regles: [], pannes: p }).ok, false);
});

test('aucun abonné ou aucun jeton : aucune requête GitHub, aucun état écrit', async () => {
  for (const w of [monde(), monde({ jeton: '' })]) {
    await w.ajouter('a', { pannes: false });
    if (!w.env.GITHUB_JETON) await w.ajouter('b');
    w.m.runs['coupes-europe'] = [run(T0 - H)];
    await w.tourner(T0, T0 + 12 * MIN);
    assert.equal(w.api().length, 0);
    assert.equal(await w.etat(), null);
    assert.equal(w.db.base.prepare("SELECT COUNT(*) AS n FROM envois WHERE cle = 'panne:actif' AND appareil_id = 'a'").get().n, 0);
  }
});

test('un dépôt par minute, chacun toutes les 10 minutes ; deux lectures sur la branche main', async () => {
  const w = monde();
  await w.ajouter('a');
  await w.tourner(T0, T0 + 29 * MIN);
  assert.deepEqual(w.api().map((x) => x.url.split('/')[5]), [0, 1, 2].flatMap(() => DEPOTS.flatMap((d) => [d, d])));
  assert.ok(w.api().every((x) => x.url.includes('branch=main') && x.init.redirect === 'manual'));
});

test('échec : annoncé après 20 minutes, une seule fois pour toute la série, de nouveau après une réussite', async () => {
  const w = monde();
  await w.ajouter('a');
  w.m.runs['donnees-football'] = [run(T0 - 5 * MIN)];
  assert.equal((await w.tourner(T0, T0 + 9 * MIN)).length, 0);   // moins de 20 minutes
  const e = await w.tourner(T0 + 10 * MIN, T0 + 29 * MIN);
  assert.equal(e.length, 1);
  assert.equal(e[0].titre, 'Collecte en panne : football');
  assert.equal(e[0].corps, 'Championnats (collecte d\'un jour) · échec à 12\u00a0h\u00a055');
  assert.deepEqual([e[0].canal, e[0].data.type, e[0].data.lien], ['evenements_match', 'panne', ENV.LIEN_PAGE]);
  w.m.runs['donnees-football'].push(run(T0 + 30 * MIN, 'timed_out'), run(T0 + 45 * MIN, 'startup_failure'));
  assert.equal((await w.tourner(T0 + 46 * MIN, T0 + 90 * MIN)).length, 0);   // même série
  w.m.runs['donnees-football'].push(run(T0 + 100 * MIN, 'success'), run(T0 + 110 * MIN, 'timed_out'));
  assert.equal((await w.tourner(T0 + 111 * MIN, T0 + 160 * MIN)).length, 1);
});

test('programme qui échoue sans cesse : annoncé, même si le dernier échec a moins de 20 minutes', async () => {
  const w = monde();
  await w.ajouter('a');
  w.m.runs['coupes-europe'] = [];
  let n = 0;
  for (let i = 0; i < 6; i++) { w.m.runs['coupes-europe'].push(run(T0 + i * 10 * MIN)); n += (await w.tourner(T0 + i * 10 * MIN, T0 + i * 10 * MIN + 9 * MIN)).length; }
  assert.equal(n, 1);
});

test('rien : réussite ultérieure, annulé, sauté, plus de 24 h, autre branche, en cours', async () => {
  const w = monde();
  await w.ajouter('a', { actif: T0 - 3 * J });
  w.m.runs['coupes-europe'] = [run(T0 - H), run(T0 - 30 * MIN, 'success'),
    run(T0 - H, 'cancelled', { workflow_id: 8 }), run(T0 - H, 'skipped', { workflow_id: 9 }),
    run(T0 - 25 * H, 'failure', { workflow_id: 10 }), run(T0 - H, 'failure', { workflow_id: 11, head_branch: 'ccr-x' })];
  assert.equal((await w.tourner(T0, T0 + 20 * MIN)).length, 0);
});

test('liste tronquée : le programme est relu ; réparé hors de la page = rien ; relecture impossible = rien', async () => {
  const w = monde();
  await w.ajouter('a');
  const ok = run(T0 - 40 * MIN, 'success');
  w.m.runs['coupes-europe'] = [run(T0 - H), ok];
  w.m.caches.add(ok.id);   // la réussite n'apparaît pas dans la liste récente
  assert.equal((await w.tourner(T0, T0 + 20 * MIN)).length, 0);
  assert.equal((await w.etat()).suivis['coupes-europe/7'].ok, T0 - 42 * MIN);
  const x = monde();
  await x.ajouter('a');
  x.m.runs['coupes-europe'] = [run(T0 - H)];
  x.m.programme = { ok: false, status: 502, text: async () => '' };
  assert.equal((await x.tourner(T0, T0 + 20 * MIN)).length, 0);
  x.m.programme = null;
  assert.equal((await x.tourner(T0 + 21 * MIN, T0 + 30 * MIN)).length, 1);
});

test('échec ancien dans la liste (programme long) : vu par la lecture des échecs', async () => {
  const w = monde();
  await w.ajouter('a');
  const long = run(T0 - 30 * MIN);
  w.m.runs['coupes-europe'] = [long, ...Array.from({ length: 20 }, (_, i) => run(T0 - 25 * MIN + i * MIN, 'success', { workflow_id: 99 }))];
  w.m.caches.add(long.id);
  assert.equal((await w.tourner(T0, T0 + MIN)).length, 1);
});

test('réussite passée inaperçue puis nouvel échec : nouvelle alerte', async () => {
  const w = monde();
  await w.ajouter('a');
  w.m.runs['coupes-europe'] = [run(T0 - H)];
  assert.equal((await w.tourner(T0, T0 + 5 * MIN)).length, 1);
  const ok = run(T0 + 20 * MIN, 'success'), ko = run(T0 + 2 * H);
  const autres = Array.from({ length: 20 }, (_, i) => run(T0 + H + i * MIN, 'success', { workflow_id: 99 }));
  w.m.runs['coupes-europe'].push(ok, ko, ...autres);
  w.m.caches.add(ok.id);
  assert.equal((await w.tourner(T0 + 2 * H + 25 * MIN, T0 + 2 * H + 50 * MIN)).length, 1);
});

test('activation : rien d\'antérieur ; enregistrer de nouveau les réglages ne change pas la date', async () => {
  const w = monde();
  await w.ajouter('tot', { actif: T0 - J });
  await w.ajouter('tard', { actif: T0 - 30 * MIN });
  await ecrireReglages(w.db, 'tot', validerReglages({ version: 2, regles: [], pannes: true }).reglages, T0);
  w.m.runs['coupes-europe'] = [run(T0 - H)];
  assert.deepEqual((await w.tourner(T0, T0 + 20 * MIN)).map((e) => e.jeton), ['jeton-tot']);
});

test('silence : reporté à sa fin ; panne réparée entre-temps : rien', async () => {
  const w = monde();
  await w.ajouter('a', { silence: { debut: '12:00', fin: '14:00' } });   // 12 h à 14 h à Paris = 11 h à 13 h UTC
  w.m.runs['coupes-europe'] = [run(T0 - H)];
  w.m.runs['donnees-football'] = [run(T0 - H)];
  assert.equal((await w.tourner(T0, T0 + 30 * MIN)).length, 0);
  w.m.runs['donnees-football'].push(run(T0 + 40 * MIN, 'success'));
  const e = await w.tourner(T0 + H, T0 + H + 30 * MIN);
  assert.equal(e.length, 1);
  assert.match(e[0].corps, /échec à 12/);
  assert.equal((await w.tourner(T0 + 2 * H, T0 + 2 * H + 30 * MIN)).length, 0);
});

test('plus de 3 pannes d\'un coup : une notification groupée, puis plus rien', async () => {
  const w = monde();
  await w.ajouter('a', { silence: { debut: '12:00', fin: '14:00' } });
  for (const d of DEPOTS) w.m.runs[d] = [run(T0 - H)];
  await w.tourner(T0, T0 + 20 * MIN);
  const e = await w.tourner(T0 + H, T0 + H + 30 * MIN);
  assert.equal(e.length, 1);
  assert.equal(e[0].titre, 'Collectes en panne : football et cyclisme');
  assert.equal(e[0].corps.split('\n').length, 4);
});

test('purge : une panne qui dure n\'est pas réannoncée', async () => {
  const w = monde();
  await w.ajouter('a');
  w.m.runs['coupes-europe'] = [run(T0 - H)];
  assert.equal((await w.tourner(T0, T0 + 5 * MIN)).length, 1);
  await purger(w.db, T0 + 10 * J);
  assert.equal(w.db.base.prepare("SELECT COUNT(*) AS n FROM envois WHERE cle >= 'panne:' AND cle < 'panne;'").get().n, 2);   // annonce + activation
  w.m.runs['coupes-europe'].push(run(T0 + 10 * J - H));
  assert.equal((await w.tourner(T0 + 10 * J, T0 + 10 * J + 20 * MIN)).length, 0);
  await purger(w.db, T0 + 500 * J);
  assert.deepEqual(w.db.base.prepare('SELECT cle FROM envois').all().map((r) => r.cle), ['panne:actif']);
});

test('jeton refusé : une alerte par jour au plus ; limite de débit, 5xx et réseau : rien', async () => {
  const w = monde();
  await w.ajouter('a');
  w.m.statut = 502;
  assert.equal((await w.tourner(T0, T0 + 30 * MIN)).length, 0);
  w.m.statut = 403; w.m.texte = '{"message":"API rate limit exceeded"}';
  w.m.battement = { message: 'API rate limit exceeded' };
  assert.equal((await w.tourner(T0 + 31 * MIN, T0 + 60 * MIN)).length, 0);
  w.m.statut = 200; w.m.panneReseau = true;
  assert.equal((await w.tourner(T0 + 61 * MIN, T0 + 90 * MIN)).length, 0);
  w.m.panneReseau = false; w.m.statut = 401; w.m.texte = '{"message":"Bad credentials"}'; delete w.m.battement;
  const e = await w.tourner(T0 + 2 * H, T0 + 25 * H);
  assert.deepEqual(e.map((x) => x.titre), ['Le jeton GitHub ne fonctionne plus']);
  assert.equal((await w.tourner(T0 + 26 * H + MIN, T0 + 27 * H)).length, 1);   // le lendemain, toujours refusé
  const tout = JSON.stringify([w.db.base.prepare('SELECT * FROM cache_ref').all(), w.db.base.prepare('SELECT * FROM envois').all(), w.db.base.prepare('SELECT * FROM journal').all(), e]);
  assert.ok(!tout.includes(JETON));
});

test('battement toujours arrêté 30 minutes après la relance : une alerte ; relancé à temps : rien', async () => {
  const arrete = { workflow_runs: [{ status: 'completed' }] };
  const w = monde();
  await w.ajouter('a');
  w.m.battement = arrete;
  assert.equal((await w.tourner(T0, T0 + 29 * MIN)).length, 0);
  const e = await w.tourner(T0 + 30 * MIN, T0 + 2 * H);
  assert.equal(e.length, DEPOTS.length);   // une par dépôt (ils franchissent les 30 minutes à une minute d'écart), jamais répétée
  assert.equal(e[0].corps, 'Battement arrêté (coupes-europe) depuis 13\u00a0h\u00a000');
  const x = monde();
  await x.ajouter('a');
  x.m.battement = arrete;
  await x.tourner(T0, T0 + 5 * MIN);
  delete x.m.battement;
  assert.equal((await x.tourner(T0 + 6 * MIN, T0 + 2 * H)).length, 0);
  assert.equal((await stockageCache(x.db).lire(CLE_ETAT)).depots['coupes-europe'].arret_depuis, undefined);
});

test('budget : épuisé = rien et le dépôt reste dû ; vérifications limitées', async () => {
  const w = monde();
  await w.ajouter('a');
  const devices = [{ id: 'a', maj: T0 - J, reglages: { silence: null, pannes: true } }];
  const passer = (budget, t = T0) => traiterPannes({ env: w.env, db: w.db, devices, fetchFn: w.fetchFn, budget, maintenant: t });
  const plein = new Budget(); plein.reserverFetch(plein.fetchRestants - 1);
  assert.equal(await passer(plein), null);
  const lourd = new Budget(); lourd.noterOctets(lourd.octetsRestants - 1000);
  assert.equal(await passer(lourd), null);
  assert.equal(w.api().length, 0);
  w.m.runs['coupes-europe'] = Array.from({ length: 9 }, (_, i) => run(T0 - H, 'failure', { workflow_id: 100 + i }));
  await passer(new Budget());
  assert.equal(w.api().length, 2 + VERIFICATIONS_MAX);
  const juste = monde(); await juste.ajouter('a');
  juste.m.runs['coupes-europe'] = [run(T0 - H)];
  const b = new Budget(); b.reserverFetch(b.fetchRestants - 2);
  await traiterPannes({ env: juste.env, db: juste.db, devices, fetchFn: juste.fetchFn, budget: b, maintenant: T0 });
  assert.equal(juste.api().length, 2);   // plus de quoi vérifier : rien n'est annoncé
  assert.equal(juste.db.base.prepare("SELECT COUNT(*) AS n FROM envois WHERE etat = 'attente'").get().n, 0);
});

test('publication des pages : nom lisible', async () => {
  const w = monde();
  await w.ajouter('a');
  w.m.runs['courses-cyclistes'] = [run(T0 - H, 'failure', { name: 'pages build and deployment' })];
  const e = await w.tourner(T0, T0 + 5 * MIN);
  assert.deepEqual([e[0].titre, e[0].corps], ['Collecte en panne : cyclisme', 'Publication de la page · échec à 12\u00a0h\u00a000']);
});

test('/sante : dernière lecture et nombre en cours, rien d\'autre ; réglages relus tels quels', async () => {
  const w = monde();
  await w.ajouter('a');
  w.m.runs['coupes-europe'] = [run(T0 - H)];
  await w.tourner(T0);
  const s = await (await gererRequete(new Request('https://w.example/sante'), w.env)).json();
  assert.deepEqual(s.pannes, { derniere_lecture: T0, en_cours: 1 });
});
