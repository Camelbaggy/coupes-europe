import test from 'node:test';
import assert from 'node:assert/strict';
import { gererRequete } from '../src/api.js';
import { CLUBS_INTERNATIONAUX } from '../src/slugs.js';
import { creerD1 } from './aide/d1.js';
import { ENV, compteFactice } from './aide/outils.js';

const JETON = 'f'.repeat(60) + ':APA91b' + 'x'.repeat(100);
function monde() {
  const db = creerD1();
  const env = { ...ENV, DB: db };
  const appeler = (methode, chemin, { corps, entetes = {}, brut } = {}) => gererRequete(new Request(`https://w.example${chemin}`, {
    method: methode, headers: { ...(corps !== undefined || brut !== undefined ? { 'content-type': 'application/json' } : {}), ...entetes }, body: brut ?? (corps !== undefined ? JSON.stringify(corps) : undefined) }), env, { maintenant: 1_000_000 });
  return { db, env, appeler };
}
const auth = (r) => ({ authorization: `Appareil ${r.appareil_id}.${r.secret}` });

test('santé : sans authentification, indique si FCM est configuré', async () => {
  const { appeler, env } = monde();
  let r = await appeler('GET', '/sante'); let j = await r.json();
  assert.equal(r.status, 200); assert.equal(j.ok, true); assert.equal(j.fcm_configure, false); assert.equal(j.derniere_execution, null);
  env.FIREBASE_COMPTE_SERVICE = JSON.stringify(compteFactice().compte);
  j = await (await appeler('GET', '/sante')).json(); assert.equal(j.fcm_configure, true);
});

test('enregistrement : identifiant + secret, seule l\'empreinte du secret est stockée', async () => {
  const { appeler, db } = monde();
  const r = await appeler('POST', '/appareil', { corps: { jeton_fcm: JETON, version_appli: '1.0.3' } });
  assert.equal(r.status, 201);
  const j = await r.json();
  assert.match(j.appareil_id, /^a_[0-9a-f]{16}$/); assert.match(j.secret, /^[A-Za-z0-9_-]{43}$/); assert.equal(j.cree, true);
  const ligne = db.base.prepare('SELECT * FROM appareils').get();
  assert.notEqual(ligne.secret_hash, j.secret); assert.equal(ligne.secret_hash.length, 64);
  assert.equal(JSON.stringify(ligne).includes(j.secret), false);
});

test('rafraîchissement du jeton avec le secret ; même jeton sans secret = nouveau secret, réglages gardés', async () => {
  const { appeler, db } = monde();
  const a = await (await appeler('POST', '/appareil', { corps: { jeton_fcm: JETON } })).json();
  await appeler('PUT', '/reglages', { corps: { version: 1, competitions: ['ucl'] }, entetes: auth(a) });
  const nouveau = JETON.replace(/x/g, 'y');
  const r = await appeler('POST', '/appareil', { corps: { jeton_fcm: nouveau }, entetes: auth(a) });
  assert.equal(r.status, 200); const j = await r.json(); assert.equal(j.appareil_id, a.appareil_id); assert.equal(j.secret, undefined);
  assert.equal(db.base.prepare('SELECT jeton_fcm FROM appareils').get().jeton_fcm, nouveau);
  const b = await (await appeler('POST', '/appareil', { corps: { jeton_fcm: nouveau } })).json();   // données de l'appli effacées
  assert.equal(b.appareil_id, a.appareil_id); assert.notEqual(b.secret, a.secret);
  assert.equal((await appeler('GET', '/reglages', { entetes: auth(a) })).status, 401);               // l'ancien secret ne marche plus
  const g = await (await appeler('GET', '/reglages', { entetes: auth(b) })).json(); assert.deepEqual(g.reglages.regles.map((x) => x.comp), ['ucl']);   // document v1 migré
});

test('réglages : authentification obligatoire, validation stricte, abonnements dérivés', async () => {
  const { appeler, db } = monde();
  assert.equal((await appeler('GET', '/reglages')).status, 401);
  assert.equal((await appeler('PUT', '/reglages', { corps: { version: 1 }, entetes: { authorization: 'Appareil a_0000000000000000.' + 'A'.repeat(43) } })).status, 401);
  const a = await (await appeler('POST', '/appareil', { corps: { jeton_fcm: JETON } })).json();
  let g = await (await appeler('GET', '/reglages', { entetes: auth(a) })).json();
  assert.equal(g.enregistre, false); assert.equal(g.reglages.version, 2); assert.deepEqual(g.reglages.regles, []);
  const mauvais = await appeler('PUT', '/reglages', { corps: { version: 1, competitions: ['nimporte'] }, entetes: auth(a) });
  assert.equal(mauvais.status, 422); assert.equal((await mauvais.json()).erreur, 'reglages_invalides');
  const ok = await appeler('PUT', '/reglages', { corps: { version: 1, competitions: ['fl1'], equipes: [{ id: 'espn-166', comps: ['ucl'] }], evenements: { but: true } }, entetes: auth(a) });
  assert.equal(ok.status, 200); const rep = await ok.json();
  const suivies = [...new Set(['fl1', ...CLUBS_INTERNATIONAUX])].sort();   // fl1 + l'équipe suivie dans toutes les compétitions internationales de clubs
  assert.deepEqual(rep.competitions_suivies, suivies); assert.equal(rep.reglages.version, 2);   // v1 acceptée, renvoyée en v2
  assert.deepEqual(rep.reglages.regles.map((x) => [x.type, x.niveau]), [['competition', 'detail'], ['equipe', 'detail']]);
  assert.deepEqual(db.base.prepare('SELECT competition FROM abonnements_comp ORDER BY 1').all().map((x) => x.competition), suivies);
  await appeler('PUT', '/reglages', { corps: { version: 1, competitions: ['pl'] }, entetes: auth(a) });   // remplace
  assert.deepEqual(db.base.prepare('SELECT competition FROM abonnements_comp').all().map((x) => x.competition), ['pl']);
  g = await (await appeler('GET', '/reglages', { entetes: auth(a) })).json(); assert.equal(g.enregistre, true); assert.deepEqual(g.reglages.regles.map((x) => x.comp), ['pl']);
  // version 2 directe
  const v2 = await appeler('PUT', '/reglages', { corps: { version: 2, regles: [{ type: 'competition', comp: 'ucl', phase: 'finale', niveau: 'resume' }, { type: 'francais_continental', niveau: 'detail' }] }, entetes: auth(a) });
  assert.equal(v2.status, 200); assert.deepEqual((await v2.json()).competitions_suivies, [...CLUBS_INTERNATIONAUX].sort());
  // ancien enregistrement v1 resté en base : migré à la lecture
  db.base.prepare('UPDATE reglages SET version = 1, json = ? WHERE appareil_id = ?').run(JSON.stringify({ version: 1, competitions: ['fl1'], resultat_seulement: true }), a.appareil_id);
  g = await (await appeler('GET', '/reglages', { entetes: auth(a) })).json();
  assert.deepEqual(g.reglages.regles, [{ type: 'competition', comp: 'fl1', phase: 'toutes', niveau: 'score_final' }]);
});

test('tailles et formats : corps trop gros, type, JSON, jeton invalide, champs inconnus', async () => {
  const { appeler } = monde();
  const a = await (await appeler('POST', '/appareil', { corps: { jeton_fcm: JETON } })).json();
  const gros = await appeler('PUT', '/reglages', { brut: JSON.stringify({ version: 2, x: 'a'.repeat(70000) }), entetes: auth(a) });
  assert.equal(gros.status, 413);
  const type = await gererRequete(new Request('https://w.example/reglages', { method: 'PUT', headers: { ...auth(a), 'content-type': 'text/plain' }, body: '{}' }), monde().env);
  assert.ok([401, 415].includes(type.status));
  assert.equal((await appeler('PUT', '/reglages', { brut: '{pas du json', entetes: auth(a) })).status, 400);
  assert.equal((await appeler('POST', '/appareil', { corps: { jeton_fcm: 'trop court' } })).status, 422);
  assert.equal((await appeler('POST', '/appareil', { corps: { jeton_fcm: JETON, admin: true } })).status, 422);
  assert.equal((await appeler('POST', '/appareil', { corps: [] })).status, 422);
  assert.equal((await appeler('POST', '/appareil', { brut: 'x'.repeat(5000) })).status, 413);
});

test('capacité maximale d\'appareils', async () => {
  const { appeler } = monde();
  for (let i = 0; i < 5; i++) assert.equal((await appeler('POST', '/appareil', { corps: { jeton_fcm: JETON + i } })).status, 201);
  assert.equal((await appeler('POST', '/appareil', { corps: { jeton_fcm: JETON + 'z' } })).status, 503);
});

test('suppression de l\'appareil et de ses données', async () => {
  const { appeler, db } = monde();
  const a = await (await appeler('POST', '/appareil', { corps: { jeton_fcm: JETON } })).json();
  await appeler('PUT', '/reglages', { corps: { version: 1, competitions: ['ucl'] }, entetes: auth(a) });
  assert.equal((await appeler('DELETE', '/appareil')).status, 401);
  assert.equal((await appeler('DELETE', '/appareil', { entetes: auth(a) })).status, 200);
  for (const t of ['appareils', 'reglages', 'abonnements_comp']) assert.equal(db.base.prepare(`SELECT COUNT(*) n FROM ${t}`).get().n, 0);
});

test('CORS : origine de la page seulement ; autre origine refusée ; préalable OPTIONS ; méthodes et routes', async () => {
  const { appeler } = monde();
  const ok = await appeler('GET', '/sante', { entetes: { origin: 'https://camelbaggy.github.io' } });
  assert.equal(ok.headers.get('access-control-allow-origin'), 'https://camelbaggy.github.io');
  assert.equal((await appeler('GET', '/sante')).headers.get('access-control-allow-origin'), null);
  const autre = await appeler('GET', '/sante', { entetes: { origin: 'https://exemple.org' } });
  assert.equal(autre.status, 403); assert.equal(autre.headers.get('access-control-allow-origin'), null);
  const pre = await appeler('OPTIONS', '/reglages', { entetes: { origin: 'https://camelbaggy.github.io', 'access-control-request-method': 'PUT' } });
  assert.equal(pre.status, 204); assert.match(pre.headers.get('access-control-allow-methods'), /PUT/); assert.match(pre.headers.get('access-control-allow-headers'), /Authorization/);
  assert.equal((await appeler('POST', '/sante')).status, 405);
  assert.equal((await appeler('GET', '/inconnu')).status, 404);
  assert.equal((await appeler('GET', '/sante')).headers.get('content-type'), 'application/json; charset=utf-8');
});
