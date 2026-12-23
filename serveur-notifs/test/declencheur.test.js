import test from 'node:test';
import assert from 'node:assert/strict';
import { declencher, DEPOTS, CLE_ETAT } from '../src/declencheur.js';
import { Budget } from '../src/budget.js';
import { executerCron } from '../src/cron.js';
import { gererRequete } from '../src/api.js';
import { stockageCache } from '../src/stockage.js';
import { creerD1 } from './aide/d1.js';
import { ENV } from './aide/outils.js';

const MIN = 60_000;
const T0 = Date.parse('2026-12-23T12:00:00Z');
const JETON = 'github_pat_SECRET_A_NE_JAMAIS_MONTRER';

function monde({ jeton = JETON } = {}) {
  const db = creerD1();
  const env = { ...ENV, DB: db, ...(jeton ? { GITHUB_JETON: jeton } : {}) };
  const m = { passages: {}, lecture: 200, relance: 204, panne: false, appels: [] };
  const fetchFn = async (url, init = {}) => {
    m.appels.push({ url, init });
    const depot = url.split('/')[5];
    if (m.panne) throw new Error(`panne avec ${init.headers.authorization}`);
    if (init.method === 'POST') return { ok: m.relance < 300, status: m.relance, text: async () => '' };
    const corps = { workflow_runs: m.passages[depot] ?? [{ status: 'in_progress' }] };
    return { ok: m.lecture < 300, status: m.lecture, text: async () => JSON.stringify(corps) };
  };
  const passer = (t, budget = new Budget()) => declencher({ env, stock: stockageCache(db), fetchFn, budget, maintenant: t });
  const etat = async () => (await stockageCache(db).lire(CLE_ETAT))?.depots || {};
  const sante = async () => (await (await gererRequete(new Request('https://w.example/sante'), env)).json());
  const relances = () => m.appels.filter((a) => a.init.method === 'POST');
  return { db, env, m, fetchFn, passer, etat, sante, relances };
}
const ARRETE = [{ status: 'completed' }, { status: 'completed' }];

test('sans jeton : aucune requête, aucune écriture, /sante le dit', async () => {
  const w = monde({ jeton: '' });
  assert.equal(await w.passer(T0), null);
  await executerCron(w.env, { maintenant: T0, fetch: w.fetchFn });
  assert.equal(w.m.appels.length, 0);
  assert.deepEqual(await w.etat(), {});
  assert.deepEqual((await w.sante()).declencheur, { configure: false });
});

test('un dépôt par exécution, les 4 à tour de rôle, chacun au plus toutes les 10 minutes', async () => {
  const w = monde();
  for (let i = 0; i < 30; i++) await w.passer(T0 + i * MIN);
  const lus = w.m.appels.map((a) => a.url.split('/')[5]);
  assert.equal(lus.length, 12);                                   // 4 dépôts x 3 (minutes 0, 10, 20)
  assert.deepEqual(lus.slice(0, 8), [...DEPOTS, ...DEPOTS]);
  assert.equal(w.relances().length, 0);                           // tous en cours : rien à relancer
  assert.match(w.m.appels[0].url, /^https:\/\/api\.github\.com\/repos\/Camelbaggy\/coupes-europe\/actions\/workflows\/battement\.yml\/runs\?per_page=5/);
  assert.equal(w.m.appels[0].init.redirect, 'manual');
});

test('battement arrêté : une relance sur main, puis pas avant 30 minutes ; en file = il tourne', async () => {
  const w = monde();
  w.m.passages['coupes-europe'] = ARRETE;
  w.m.passages['donnees-football'] = [{ status: 'queued' }, { status: 'completed' }];
  for (let i = 0; i < 30; i++) await w.passer(T0 + i * MIN);
  assert.equal(w.relances().length, 1);
  assert.match(w.relances()[0].url, /coupes-europe\/actions\/workflows\/battement\.yml\/dispatches$/);
  assert.deepEqual(JSON.parse(w.relances()[0].init.body), { ref: 'main' });
  assert.equal((await w.etat())['donnees-football'].etat, 'actif');
  assert.equal((await w.etat())['coupes-europe'].etat, 'arrete_en_attente');
  await w.passer(T0 + 30 * MIN);
  assert.equal(w.relances().length, 2);
  const s = (await w.sante()).declencheur;
  assert.equal(s.configure, true);
  assert.equal(s.depots['coupes-europe'].derniere_relance, T0 + 30 * MIN);
  assert.equal(s.depots['courses-cyclistes'].derniere_relance, null);
});

test('budget laissé par les notifications insuffisant : rien, et le dépôt reste dû', async () => {
  const w = monde();
  const plein = new Budget(); plein.reserverFetch(plein.fetchRestants - 1);
  assert.equal(await w.passer(T0, plein), null);
  const lourd = new Budget(); lourd.noterOctets(lourd.octetsRestants - 1000);
  assert.equal(await w.passer(T0, lourd), null);
  assert.equal(w.m.appels.length, 0);
  assert.equal((await w.passer(T0 + MIN)).depot, 'coupes-europe');
});

test('erreurs : code HTTP mémorisé sans le jeton ni le message ; échec de relance compté dans les 30 minutes', async () => {
  const w = monde();
  w.m.passages['coupes-europe'] = ARRETE;
  w.m.relance = 403;
  await w.passer(T0);
  assert.equal((await w.etat())['coupes-europe'].erreur, 'relance : HTTP 403');
  for (let i = 1; i <= 29; i++) await w.passer(T0 + i * MIN);
  assert.equal(w.relances().length, 1);
  assert.equal((await w.etat())['coupes-europe'].erreur, 'relance : HTTP 403');   // reste visible tant que rien n'a réussi
  w.m.lecture = 401;
  await w.passer(T0 + 31 * MIN);
  w.m.lecture = 200; w.m.panne = true;
  await w.passer(T0 + 32 * MIN);
  const s = await w.sante();
  assert.ok(Object.values(s.declencheur.depots).some((d) => d.erreur === 'lecture : HTTP 401'));
  assert.ok(Object.values(s.declencheur.depots).some((d) => d.erreur === 'lecture : réseau ou réponse illisible'));
  assert.ok(!JSON.stringify(s).includes(JETON));
  assert.ok(!JSON.stringify(w.db.base.prepare('SELECT * FROM cache_ref').all()).includes(JETON));
  w.m.panne = false; w.m.relance = 204; delete w.m.passages['coupes-europe'];
  for (let i = 40; i < 44; i++) await w.passer(T0 + i * MIN);
  assert.ok(Object.values((await w.sante()).declencheur.depots).every((d) => d.erreur === null && d.etat === 'actif'));
});

test('le cron le lance même sans secret FCM ni abonné', async () => {
  const w = monde();
  w.m.passages['coupes-europe'] = ARRETE;
  const bilan = await executerCron(w.env, { maintenant: T0, fetch: w.fetchFn });
  assert.match(bilan.inactif, /FIREBASE_COMPTE_SERVICE/);
  assert.equal(w.relances().length, 1);
});
