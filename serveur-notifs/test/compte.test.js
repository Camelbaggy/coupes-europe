import test from 'node:test';
import assert from 'node:assert/strict';
import { gererRequete } from '../src/api.js';
import { verifierJetonFirebase, reinitialiserCacheJwks, JWKS_URL } from '../src/jeton_firebase.js';
import { validerDonneesCompte } from '../src/compte.js';
import { creerD1 } from './aide/d1.js';
import { ENV } from './aide/outils.js';

const PROJET = ENV.FCM_PROJECT_ID;
const MAINTENANT = 1_800_000_000_000;                       // ms
const b64u = (x) => Buffer.from(typeof x === 'string' ? x : JSON.stringify(x)).toString('base64url');

async function paireDeCles(kid) {
  const p = await crypto.subtle.generateKey({ name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' }, true, ['sign', 'verify']);
  const jwk = await crypto.subtle.exportKey('jwk', p.publicKey);
  return { privee: p.privateKey, jwk: { kty: 'RSA', n: jwk.n, e: jwk.e, alg: 'RS256', use: 'sig', kid } };
}
async function signer(cles, claims, entete = {}) {
  const e = b64u({ alg: 'RS256', typ: 'JWT', kid: cles.jwk.kid, ...entete }), c = b64u(claims);
  const sig = Buffer.from(await crypto.subtle.sign('RSASSA-PKCS1-v1_5', cles.privee, new TextEncoder().encode(`${e}.${c}`))).toString('base64url');
  return `${e}.${c}.${sig}`;
}
const claimsOk = (plus = {}) => ({ iss: `https://securetoken.google.com/${PROJET}`, aud: PROJET, sub: 'uid-alice', email: 'alice@example.org', iat: MAINTENANT / 1000 - 10, exp: MAINTENANT / 1000 + 3000, auth_time: MAINTENANT / 1000 - 10, ...plus });
function faussesCles(liste, appels = { n: 0 }, cacheControl = 'public, max-age=21600, must-revalidate') {
  return async (url) => {
    appels.n++;
    assert.equal(url, JWKS_URL);
    return new Response(JSON.stringify({ keys: liste.map((c) => c.jwk) }), { status: 200, headers: { 'content-type': 'application/json', 'cache-control': cacheControl } });
  };
}

test('jeton : un jeton valide est accepté (uid + e-mail), clés mises en cache selon Cache-Control', async () => {
  reinitialiserCacheJwks();
  const cles = await paireDeCles('k1'), appels = { n: 0 }, f = faussesCles([cles], appels);
  const t = await signer(cles, claimsOk());
  const r = await verifierJetonFirebase(t, PROJET, f, MAINTENANT);
  assert.deepEqual(r, { ok: true, uid: 'uid-alice', email: 'alice@example.org' });
  await verifierJetonFirebase(t, PROJET, f, MAINTENANT + 3600_000);       // < 6 h : pas de nouvelle lecture
  assert.equal(appels.n, 1);
  await verifierJetonFirebase(await signer(cles, claimsOk({ iat: MAINTENANT / 1000 + 6 * 3600 - 10, exp: MAINTENANT / 1000 + 7 * 3600 })), PROJET, f, MAINTENANT + 6 * 3600_000 + 1);
  assert.equal(appels.n, 2);                                              // max-age dépassé : relue
});

test('jeton : refus (signature, algorithme, iss, aud, exp, iat, sub, forme)', async () => {
  reinitialiserCacheJwks();
  const cles = await paireDeCles('k1'), autre = await paireDeCles('k1'), f = faussesCles([cles]);
  const verif = async (t) => (await verifierJetonFirebase(t, PROJET, f, MAINTENANT));
  assert.equal((await verif(await signer(cles, claimsOk()))).ok, true);
  assert.equal((await verif(await signer(autre, claimsOk()))).raison, 'signature');                     // signé par une autre clé, même kid
  assert.equal((await verif(await signer(cles, claimsOk(), { alg: 'HS256' }))).raison, 'algorithme');
  assert.equal((await verif(await signer(cles, claimsOk(), { alg: 'none' }))).raison, 'algorithme');
  assert.equal((await verif(await signer(cles, claimsOk({ iss: 'https://securetoken.google.com/autre' })))).raison, 'iss');
  assert.equal((await verif(await signer(cles, claimsOk({ aud: 'autre' })))).raison, 'aud');
  assert.equal((await verif(await signer(cles, claimsOk({ exp: MAINTENANT / 1000 - 120 })))).raison, 'expire');
  assert.equal((await verif(await signer(cles, claimsOk({ exp: undefined })))).raison, 'expire');
  assert.equal((await verif(await signer(cles, claimsOk({ iat: MAINTENANT / 1000 + 3600 })))).raison, 'iat');
  assert.equal((await verif(await signer(cles, claimsOk({ sub: '' })))).raison, 'sub');
  assert.equal((await verif(await signer(cles, claimsOk({ sub: 42 })))).raison, 'sub');
  assert.equal((await verif(await signer(cles, claimsOk(), { kid: 'inconnu' }))).raison, 'kid_inconnu');
  assert.equal((await verif('abc.def')).raison, 'forme');
  assert.equal((await verif('a'.repeat(5000))).raison, 'forme');
  assert.equal((await verif('')).raison, 'forme');
  const t = await signer(cles, claimsOk());
  assert.equal((await verif(t.slice(0, -4) + 'AAAA')).ok, false);                                      // signature altérée
  const [e, , s] = t.split('.');
  assert.equal((await verif(`${e}.${b64u(claimsOk({ sub: 'uid-bob' }))}.${s}`)).raison, 'signature');   // charge utile modifiée
  assert.equal((await verif(await signer(cles, claimsOk({ email: 'pas une adresse' })))).email, null);
});

test('jeton : rotation des clés (kid inconnu = une relecture, au plus une par minute) ; JWKS injoignable = exception', async () => {
  reinitialiserCacheJwks();
  const k1 = await paireDeCles('k1'), k2 = await paireDeCles('k2'), appels = { n: 0 };
  let liste = [k1];
  const f = async (u) => faussesCles(liste, appels)(u);
  assert.equal((await verifierJetonFirebase(await signer(k1, claimsOk()), PROJET, f, MAINTENANT)).ok, true);
  liste = [k1, k2];
  const t2 = await signer(k2, claimsOk());
  assert.equal((await verifierJetonFirebase(t2, PROJET, f, MAINTENANT + 5_000)).raison, 'kid_inconnu');   // < 1 min depuis la dernière lecture : pas de relecture
  assert.equal((await verifierJetonFirebase(t2, PROJET, f, MAINTENANT + 61_000)).ok, true);
  reinitialiserCacheJwks();
  await assert.rejects(() => verifierJetonFirebase(t2, PROJET, async () => new Response('x', { status: 500 }), MAINTENANT));
});

// ---------- routes ----------
const JETON_FCM = 'f'.repeat(60) + ':APA91b' + 'x'.repeat(100);
async function monde() {
  reinitialiserCacheJwks();
  const db = creerD1(), env = { ...ENV, DB: db, APPAREILS_MAX: '50' }, cles = await paireDeCles('k1');
  const fetchJwks = faussesCles([cles]);
  const appeler = (methode, chemin, { corps, entetes = {}, maintenant = MAINTENANT } = {}) => gererRequete(new Request(`https://w.example${chemin}`, {
    method: methode, headers: { ...(corps !== undefined ? { 'content-type': 'application/json' } : {}), ...entetes }, body: corps !== undefined ? JSON.stringify(corps) : undefined }), env, { maintenant, fetch: fetchJwks });
  const bearer = async (uid = 'uid-alice', plus = {}) => ({ authorization: `Bearer ${await signer(cles, claimsOk({ sub: uid, email: `${uid}@example.org`, ...plus }))}` });
  const appareil = async (jeton = JETON_FCM) => { const r = await (await appeler('POST', '/appareil', { corps: { jeton_fcm: jeton } })).json(); return { id: r.appareil_id, entete: `Appareil ${r.appareil_id}.${r.secret}` }; };
  const lier = async (a, uid = 'uid-alice') => appeler('POST', '/compte/lier', { entetes: { authorization: a.entete, 'x-jeton-compte': (await bearer(uid)).authorization } });
  return { db, env, cles, appeler, bearer, appareil, lier };
}
const DONNEES = (maj, plus = {}) => ({ version: 1, maj, favoris: { competitions: ['ucl', 'fl1'], equipes: ['c:espn-166', 'n:FRA'], joueurs: [{ i: 'espn-1', n: 'Kylian Mbappé', d: 'fr', po: 'A' }] },
  notifs: { v: 2, regles: [{ t: 'francais', n: 'detail', ev: ['but', 'fin'] }], exclus: [], silence: null },
  reglages: { version: 2, regles: [{ type: 'francais_continental', niveau: 'detail', evenements: ['but', 'fin'] }, { type: 'competition', comp: 'fl1', phase: 'toutes', niveau: 'resume' }] },
  affichage: { 'competitions-sections-ouvertes': { europe: true } }, ...plus });

test('routes /compte : jeton obligatoire et vérifié', async () => {
  const { appeler, bearer } = await monde();
  for (const [m, c] of [['GET', '/compte/donnees'], ['PUT', '/compte/donnees'], ['DELETE', '/compte']]) {
    const r = await appeler(m, c, m === 'PUT' ? { corps: DONNEES(1) } : {});
    assert.equal(r.status, 401); assert.equal((await r.json()).erreur, 'jeton_manquant');
  }
  const mauvais = await appeler('GET', '/compte/donnees', { entetes: { authorization: 'Bearer abc.def.ghi' } });
  assert.equal(mauvais.status, 401); assert.equal((await mauvais.json()).erreur, 'jeton_invalide');
  const expire = await appeler('GET', '/compte/donnees', { entetes: await bearer('uid-alice', { exp: MAINTENANT / 1000 - 3600 }) });
  assert.equal(expire.status, 401);
  assert.equal((await appeler('POST', '/compte/donnees', { entetes: await bearer() })).status, 405);
  assert.equal((await appeler('GET', '/compte/inconnu')).status, 404);
  const sans = await appeler('GET', '/compte/donnees', { entetes: await bearer() });
  assert.equal(sans.status, 200); assert.deepEqual(await sans.json(), { existe: false, email: 'uid-alice@example.org' });
});

test('routes /compte : JWKS injoignable = 503 (pas « jeton invalide »)', async () => {
  const m = await monde();
  const r = await gererRequete(new Request('https://w.example/compte/donnees', { headers: await m.bearer() }), m.env, { maintenant: MAINTENANT, fetch: async () => { throw new Error('réseau'); } });
  assert.equal(r.status, 503); assert.equal((await r.json()).erreur, 'verification_indisponible');
});

test('données : PUT puis GET, e-mail et uid seulement, dernier écrit gagne (409 si plus ancien)', async () => {
  const { appeler, bearer, db } = await monde();
  const h = await bearer();
  const put = await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT - 1000), entetes: h });
  assert.equal(put.status, 200); const pj = await put.json(); assert.equal(pj.enregistre, true); assert.equal(pj.maj, MAINTENANT - 1000);
  const g = await (await appeler('GET', '/compte/donnees', { entetes: h })).json();
  assert.equal(g.existe, true); assert.equal(g.email, 'uid-alice@example.org'); assert.equal(g.maj, MAINTENANT - 1000);
  assert.deepEqual(g.donnees.favoris.competitions, ['ucl', 'fl1']); assert.equal(g.donnees.favoris.joueurs[0].n, 'Kylian Mbappé');
  assert.equal(g.donnees.reglages.version, 2);
  const l = db.base.prepare('SELECT * FROM comptes').get();
  assert.deepEqual(Object.keys(l).sort(), ['cree_le', 'donnees', 'email', 'maj_client', 'maj_le', 'uid']);   // rien d'autre que uid, e-mail et les données
  assert.equal(l.uid, 'uid-alice');
  // plus récent : accepté ; plus ancien : 409 avec l'état du compte
  assert.equal((await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT - 500, { favoris: { competitions: ['pl'] } }), entetes: h })).status, 200);
  const vieux = await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT - 2000), entetes: h });
  assert.equal(vieux.status, 409); const vj = await vieux.json(); assert.equal(vj.erreur, 'conflit'); assert.deepEqual(vj.donnees.favoris.competitions, ['pl']);
  // un autre compte est isolé
  const bob = await (await appeler('GET', '/compte/donnees', { entetes: await bearer('uid-bob') })).json(); assert.equal(bob.existe, false);
});

test('données : validation stricte (champs inconnus, tailles, réglages v2 invalides)', async () => {
  const { appeler, bearer } = await monde();
  const h = await bearer();
  const refus = async (corps, motif) => { const r = await appeler('PUT', '/compte/donnees', { corps, entetes: h }); assert.equal(r.status, 422, JSON.stringify(corps).slice(0, 80)); const j = await r.json(); assert.equal(j.erreur, 'donnees_invalides'); if (motif) assert.match(JSON.stringify(j.details), motif); };
  await refus({ ...DONNEES(1), secret: 'x' }, /champ inconnu/);
  await refus({ ...DONNEES(1), maj: 'hier' }, /maj/);
  await refus({ ...DONNEES(1), version: 9 }, /version/);
  await refus(DONNEES(1, { favoris: { competitions: ['<script>'] } }), /favoris.competitions/);
  await refus(DONNEES(1, { favoris: { competitions: Array.from({ length: 201 }, (_, i) => `c${i}`) } }), /200/);
  await refus(DONNEES(1, { favoris: { joueurs: [{ n: 'Sans id' }] } }), /joueurs/);
  await refus(DONNEES(1, { favoris: { joueurs: [{ i: 'x', n: 'A', z: { profond: 1 } }] } }), /joueurs/);
  await refus(DONNEES(1, { favoris: { joueurs: Array.from({ length: 301 }, (_, i) => ({ i: `espn-${i}`, n: 'J' })) } }), /300/);
  await refus(DONNEES(1, { favoris: { x: [] } }), /champ inconnu/);
  await refus(DONNEES(1, { notifs: { regles: 'non' } }), /notifs/);
  await refus(DONNEES(1, { notifs: { regles: [], gros: 'x'.repeat(50_000) } }), /Ko/);
  await refus(DONNEES(1, { reglages: { version: 2, regles: [{ type: 'competition', comp: 'nimporte', niveau: 'detail' }] } }), /reglages/);
  await refus(DONNEES(1, { affichage: { 'autre-cle': { a: true } } }), /affichage/);
  await refus(DONNEES(1, { affichage: { 'equipes-menus-ouverts': { a: 'oui' } } }), /booléens/);
  const gros = await appeler('PUT', '/compte/donnees', { corps: DONNEES(1, { notifs: { regles: [], x: 'y'.repeat(200_000) } }), entetes: h });
  assert.equal(gros.status, 413);
  const brut = await gererRequete(new Request('https://w.example/compte/donnees', { method: 'PUT', headers: { ...h, 'content-type': 'text/plain' }, body: '{}' }), { ...ENV, DB: creerD1() }, { maintenant: MAINTENANT, fetch: async () => { throw new Error('non appelé'); } });
  assert.ok([401, 415, 503].includes(brut.status));
  const v = validerDonneesCompte({ maj: 5 });                                    // champs facultatifs
  assert.equal(v.ok, true); assert.deepEqual(v.donnees.favoris, { competitions: [], equipes: [], joueurs: [] }); assert.equal(v.donnees.reglages, null);
});

test('liaison : l\'appareil prend les réglages du compte ; un PUT du compte met à jour tous les appareils liés', async () => {
  const { appeler, bearer, appareil, lier, db } = await monde();
  const h = await bearer();
  await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT - 100), entetes: h });
  const a1 = await appareil(), a2 = await appareil(JETON_FCM.replace(/x/g, 'y'));
  const sans = await appeler('POST', '/compte/lier', { entetes: { authorization: a1.entete } });                       // sans jeton Firebase
  assert.equal(sans.status, 401);
  const nonLie = await appeler('POST', '/compte/lier', { entetes: { authorization: 'Appareil a_0000000000000000.' + 'A'.repeat(43), 'x-jeton-compte': h.authorization } });
  assert.equal(nonLie.status, 401);
  const r = await lier(a1); assert.equal(r.status, 200); const rj = await r.json();
  assert.equal(rj.lie, true); assert.equal(rj.reglages_appliques, true);
  assert.equal(db.base.prepare('SELECT compte_uid FROM appareils WHERE id = ?').get(a1.id).compte_uid, 'uid-alice');
  const reg1 = await (await appeler('GET', '/reglages', { entetes: { authorization: a1.entete } })).json();
  assert.equal(reg1.enregistre, true); assert.deepEqual(reg1.reglages.regles.map((x) => x.type).sort(), ['competition', 'francais_continental']);
  assert.ok(reg1.competitions_suivies.includes('ucl') && reg1.competitions_suivies.includes('fl1'));
  await lier(a2);
  // PUT sur le compte : les deux appareils changent
  const put = await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT, { reglages: { version: 2, regles: [{ type: 'competition', comp: 'pl', phase: 'toutes', niveau: 'score_final' }] } }), entetes: h });
  assert.equal((await put.json()).appareils_mis_a_jour, 2);
  for (const a of [a1, a2]) {
    const g = await (await appeler('GET', '/reglages', { entetes: { authorization: a.entete } })).json();
    assert.deepEqual(g.reglages.regles.map((x) => [x.comp, x.niveau]), [['pl', 'score_final']]);
  }
  assert.deepEqual(db.base.prepare('SELECT DISTINCT competition FROM abonnements_comp').all().map((x) => x.competition), ['pl']);
  // un appareil non lié (autre compte) n'est pas touché
  const autre = await appareil(JETON_FCM.replace(/x/g, 'z'));
  await appeler('PUT', '/reglages', { corps: { version: 2, regles: [{ type: 'competition', comp: 'sa', niveau: 'detail' }] }, entetes: { authorization: autre.entete } });
  await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT + 1), entetes: h });
  const g = await (await appeler('GET', '/reglages', { entetes: { authorization: autre.entete } })).json(); assert.equal(g.reglages.regles[0].comp, 'sa');
  // PUT sans `reglages` : les appareils gardent les leurs
  await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT + 2, { reglages: null }), entetes: h });
  assert.equal((await (await appeler('GET', '/reglages', { entetes: { authorization: a1.entete } })).json()).reglages.regles.length, 2);
});

test('liaison : au plus 10 appareils par compte (les moins récemment actifs sont déliés) ; déliaison par l\'appareil seul', async () => {
  const { appeler, appareil, lier, db } = await monde();
  const ids = [];
  for (let i = 0; i < 12; i++) {
    const a = await appareil(`${'f'.repeat(60)}:APA91b${String(i).padStart(2, '0')}${'x'.repeat(98)}`);
    db.base.prepare('UPDATE appareils SET actif_le = ? WHERE id = ?').run(1000 + i, a.id);
    assert.equal((await lier(a)).status, 200); ids.push(a);
  }
  const liés = db.base.prepare('SELECT id FROM appareils WHERE compte_uid = ?').all('uid-alice').map((x) => x.id);
  assert.equal(liés.length, 10); assert.ok(liés.includes(ids[11].id)); assert.ok(!liés.includes(ids[0].id));
  const r = await appeler('POST', '/compte/delier', { entetes: { authorization: ids[11].entete } });
  assert.equal(r.status, 200); assert.equal(db.base.prepare('SELECT compte_uid FROM appareils WHERE id = ?').get(ids[11].id).compte_uid, null);
  assert.equal((await appeler('POST', '/compte/delier')).status, 401);
});

test('suppression : données effacées, appareils déliés (et conservés avec leurs réglages), autres comptes intacts', async () => {
  const { appeler, bearer, appareil, lier, db } = await monde();
  const alice = await bearer(), bob = await bearer('uid-bob');
  await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT), entetes: alice });
  await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT), entetes: bob });
  const a = await appareil(), b = await appareil(JETON_FCM.replace(/x/g, 'y'));
  await lier(a); await lier(b, 'uid-bob');
  const r = await appeler('DELETE', '/compte', { entetes: alice });
  assert.equal(r.status, 200); assert.deepEqual(await r.json(), { supprime: true, appareils_delies: 1 });
  assert.equal(db.base.prepare('SELECT COUNT(*) AS n FROM comptes WHERE uid = ?').get('uid-alice').n, 0);
  assert.equal(db.base.prepare('SELECT compte_uid FROM appareils WHERE id = ?').get(a.id).compte_uid, null);
  assert.equal(db.base.prepare('SELECT compte_uid FROM appareils WHERE id = ?').get(b.id).compte_uid, 'uid-bob');
  assert.equal(db.base.prepare('SELECT COUNT(*) AS n FROM appareils').get().n, 2);                        // l'appareil lui-même reste
  assert.equal((await (await appeler('GET', '/compte/donnees', { entetes: alice })).json()).existe, false);
  assert.equal((await (await appeler('GET', '/compte/donnees', { entetes: bob })).json()).existe, true);
  assert.equal((await appeler('DELETE', '/compte', { entetes: alice })).status, 200);                      // idempotent
});

test('fusion côté serveur : capacité de comptes et horloge en avance bornée', async () => {
  const { appeler, bearer, env, db } = await monde();
  env.COMPTES_MAX = '1';
  assert.equal((await appeler('PUT', '/compte/donnees', { corps: DONNEES(5), entetes: await bearer() })).status, 200);
  assert.equal((await appeler('PUT', '/compte/donnees', { corps: DONNEES(5), entetes: await bearer('uid-bob') })).status, 503);
  const r = await (await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT + 10 * 24 * 3600_000), entetes: await bearer() })).json();
  assert.ok(r.maj <= MAINTENANT + 10 * 60_000 + 1);                                                        // jamais un horodatage lointain qui bloquerait les écritures futures
  assert.ok(db.base.prepare('SELECT maj_client FROM comptes').get().maj_client <= MAINTENANT + 10 * 60_000);
});

test('CORS : l\'en-tête X-Jeton-Compte est autorisé pour la page', async () => {
  const { env } = await monde();
  const r = await gererRequete(new Request('https://w.example/compte/lier', { method: 'OPTIONS', headers: { origin: env.ORIGINE_AUTORISEE } }), env, { maintenant: MAINTENANT });
  assert.match(r.headers.get('access-control-allow-headers'), /X-Jeton-Compte/);
});

test('cyclisme : un écran qui ne connaît pas `velo` n\'efface rien (compte et appareils) ; listes vides = effacé', async () => {
  const { appeler, bearer, appareil, lier } = await monde();
  const h = await bearer(), a = await appareil();
  const velo = { regles: [{ cible: 'francais', niveau: 'detail' }] };
  await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT - 100, { favoris: { velo: { courses: ['tour de france|FRA'] } }, reglages: { version: 2, regles: [], velo } }), entetes: h });
  await lier(a);
  await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT - 50), entetes: h });   // ancien écran
  let c = await (await appeler('GET', '/compte/donnees', { entetes: h })).json();
  assert.deepEqual(c.donnees.favoris.velo.courses, ['tour de france|FRA']);
  assert.equal(c.donnees.reglages.velo.regles.length, 1);
  await appeler('PUT', '/reglages', { corps: { version: 2, regles: [] }, entetes: { authorization: a.entete } });
  const g = await (await appeler('GET', '/reglages', { entetes: { authorization: a.entete } })).json();
  assert.equal(g.reglages.velo.regles.length, 1);
  await appeler('PUT', '/compte/donnees', { corps: DONNEES(MAINTENANT, { favoris: { velo: {} }, reglages: { version: 2, regles: [], velo: { regles: [] } } }), entetes: h });
  c = await (await appeler('GET', '/compte/donnees', { entetes: h })).json();
  assert.deepEqual([c.donnees.favoris.velo.courses, c.donnees.reglages.velo.regles], [[], []]);
});
