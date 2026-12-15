import test from 'node:test';
import assert from 'node:assert/strict';
import { createVerify } from 'node:crypto';
import { signerJwt, jetonAcces, envoyerMessage, corpsMessage, lireCompteService, oublierJeton } from '../src/fcm.js';
import { Budget } from '../src/budget.js';
import { compteFactice } from './aide/outils.js';

const decode = (s) => JSON.parse(Buffer.from(s, 'base64url').toString());
const fausseReponse = (statut, corps) => ({ ok: statut >= 200 && statut < 300, status: statut, json: async () => corps, text: async () => JSON.stringify(corps) });

test('JWT RS256 : en-tête, revendications et signature vérifiable avec la clé publique', async () => {
  const { compte, publique } = compteFactice();
  const maintenant = Date.parse('2026-12-09T20:00:00Z');
  const jwt = await signerJwt(compte, maintenant);
  const [e, c, s] = jwt.split('.');
  assert.deepEqual(decode(e), { alg: 'RS256', typ: 'JWT' });
  const rev = decode(c);
  assert.equal(rev.iss, compte.client_email); assert.equal(rev.scope, 'https://www.googleapis.com/auth/firebase.messaging');
  assert.equal(rev.aud, compte.token_uri); assert.equal(rev.exp - rev.iat, 3600);
  const v = createVerify('RSA-SHA256'); v.update(`${e}.${c}`);
  assert.equal(v.verify(publique, Buffer.from(s, 'base64url')), true);
});

test('jeton d\'accès : une sous-requête, puis réutilisé (mémoire, puis D1) pendant ~50 min', async () => {
  oublierJeton();
  const { compte } = compteFactice();
  const magasin = new Map();
  const stock = { lire: async (k) => magasin.get(k) ?? null, ecrire: async (k, v) => { magasin.set(k, v); } };
  let appels = 0;
  const fetchFn = async (url, init) => { appels++; assert.match(init.body, /grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer&assertion=/); return fausseReponse(200, { access_token: 'AT1', expires_in: 3600 }); };
  const t0 = Date.parse('2026-12-09T20:00:00Z');
  const b1 = new Budget();
  assert.equal(await jetonAcces(compte, stock, fetchFn, b1, t0), 'AT1'); assert.equal(b1.fetchs, 1);
  const b2 = new Budget();
  assert.equal(await jetonAcces(compte, stock, fetchFn, b2, t0 + 49 * 60_000), 'AT1'); assert.equal(b2.fetchs, 0); assert.equal(appels, 1);
  oublierJeton();   // nouvel isolat : relu dans D1
  assert.equal(await jetonAcces(compte, stock, fetchFn, new Budget(), t0 + 49 * 60_000), 'AT1'); assert.equal(appels, 1);
  oublierJeton();
  assert.equal(await jetonAcces(compte, stock, fetchFn, new Budget(), t0 + 51 * 60_000), 'AT1'); assert.equal(appels, 2);
  oublierJeton();
});

test('jeton d\'accès refusé : erreur sans fuite du secret ; budget épuisé : null', async () => {
  oublierJeton();
  const { compte } = compteFactice();
  const stock = { lire: async () => null, ecrire: async () => {} };
  await assert.rejects(jetonAcces(compte, stock, async () => fausseReponse(400, { error: 'invalid_grant' }), new Budget(), 1), (e) => !/BEGIN PRIVATE/.test(e.message) && /HTTP 400/.test(e.message));
  const vide = new Budget(); while (vide.reserverFetch(1)); 
  assert.equal(await jetonAcces(compte, stock, async () => { throw new Error('ne doit pas être appelé'); }, vide, 2), null);
  oublierJeton();
});

test('message FCM v1 : notification + données, canal, priorité', () => {
  const c = corpsMessage('JETON', { titre: 'T', corps: 'C', data: { lien: 'x' } }).message;
  assert.equal(c.token, 'JETON'); assert.deepEqual(c.notification, { title: 'T', body: 'C' }); assert.deepEqual(c.data, { lien: 'x' });
  assert.equal(c.android.priority, 'HIGH'); assert.equal(c.android.notification.channel_id, 'evenements_match');
});

test('classement des réponses FCM', async () => {
  const msg = { titre: 'T', corps: 'C', data: {} };
  const essai = (statut, corps) => envoyerMessage(async () => fausseReponse(statut, corps), 'p', 'AT', 'J', msg);
  assert.deepEqual(await essai(200, { name: 'x' }), { ok: true });
  assert.equal((await essai(404, { error: { status: 'NOT_FOUND', details: [{ errorCode: 'UNREGISTERED' }] } })).invalide, true);
  assert.equal((await essai(400, { error: { status: 'INVALID_ARGUMENT', message: 'The registration token is not a valid FCM registration token' } })).invalide, true);
  assert.equal((await essai(400, { error: { status: 'INVALID_ARGUMENT', message: 'Invalid JSON payload' } })).retry, true);
  assert.equal((await essai(401, {})).auth, true);
  assert.equal((await essai(429, {})).retry, true);
  assert.equal((await essai(503, {})).retry, true);
  assert.equal((await envoyerMessage(async () => { throw new Error('réseau'); }, 'p', 'AT', 'J', msg)).retry, true);
});

test('compte de service : lecture stricte du secret', () => {
  const { compte } = compteFactice();
  assert.equal(lireCompteService(JSON.stringify(compte)).client_email, compte.client_email);
  for (const s of [undefined, '', 'pas du json', '{}', JSON.stringify({ client_email: 'a', private_key: 'x' })]) assert.equal(lireCompteService(s), null);
});
