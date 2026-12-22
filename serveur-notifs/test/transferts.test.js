// Alertes de transferts des clubs et joueurs favoris : réglages, rapprochement par identifiant, cadence, silence, doublons, groupement.
import test from 'node:test';
import assert from 'node:assert/strict';
import { executerCron } from '../src/cron.js';
import { oublierJeton } from '../src/fcm.js';
import { validerReglages } from '../src/reglages.js';
import { composerTransfert, montant, lireMouvements } from '../src/transferts.js';
import { creerD1 } from './aide/d1.js';
import { ENV, compteFactice } from './aide/outils.js';

const MIN = 60_000, H = 3600_000;
const T0 = Date.parse('2026-12-22T10:04:00Z');
const URL_T = 'championnats/transferts/alertes.json';
const mvt = (x = {}) => ({ id: '729988:9748:6580', vu: new Date(T0 - 5 * MIN).toISOString(), d: '2026-12-22', e: '2027-01-01', t: 'pret',
  j: { n: 'Matt Turner', ids: ['fm-729988', 'espn-303794'] }, de: { n: 'Lyon', ids: ['50075', 'espn-167', 'fm-9748'], f: 'espn-167' }, a: { n: 'New England', ids: ['espn-189', 'fm-6580'], f: 'espn-189' }, ...x });

function monde() {
  oublierJeton();
  const db = creerD1();
  const env = { ...ENV, DB: db, FIREBASE_COMPTE_SERVICE: JSON.stringify(compteFactice().compte) };
  const m = { fichier: { v: 1, mouvements: [] }, statut: 200 }, appels = [], envois = [];
  const rep = (statut, corps) => ({ ok: statut < 300, status: statut, json: async () => corps, text: async () => JSON.stringify(corps) });
  const fetchFn = async (url, init = {}) => {
    appels.push(url);
    if (url.includes(URL_T)) return rep(m.statut, m.fichier);
    if (url.includes('/clubs/index.json')) return rep(200, { clubs: [] });
    if (url.includes('correspondances.json')) return rep(200, { correspondances: {} });
    if (url === 'https://oauth2.example/token') return rep(200, { access_token: 'AT', expires_in: 3600 });
    if (url.includes('fcm.googleapis.com')) { const x = JSON.parse(init.body).message; envois.push({ jeton: x.token, titre: x.notification.title, corps: x.notification.body, data: x.data }); return rep(200, { name: 'm' }); }
    throw new Error(`URL inattendue : ${url}`);
  };
  const ajouter = (id, transferts, { maj = T0 - 24 * H, silence } = {}) => {
    const v = validerReglages({ version: 2, regles: [], silence, transferts }); assert.ok(v.ok, JSON.stringify(v));
    db.base.prepare('INSERT INTO appareils (id, secret_hash, jeton_fcm, cree_le, maj_le, actif_le) VALUES (?,?,?,?,?,?)').run(id, 'h', `jeton-${id}`, 1, 1, 1);
    db.base.prepare('INSERT INTO reglages (appareil_id, version, json, maj_le) VALUES (?,?,?,?)').run(id, 2, JSON.stringify(v.reglages), maj);
  };
  const passer = async (t) => { appels.length = 0; envois.length = 0; const b = await executerCron(env, { maintenant: t, fetch: fetchFn }); assert.deepEqual(b.erreurs, []); return { lu: appels.filter((u) => u.includes(URL_T)).length, envois: [...envois], espn: appels.filter((u) => u.includes('espn')).length }; };
  return { m, ajouter, passer, env, db };
}

test('réglages : champ transferts facultatif, validé', () => {
  const v = validerReglages({ version: 2, regles: [], transferts: { equipes: ['espn-160', 'espn-160', '52747'], joueurs: ['fm-1'] } });
  assert.deepEqual(v.reglages.transferts, { equipes: ['espn-160', '52747'], joueurs: ['fm-1'] });
  assert.deepEqual(validerReglages(v.reglages).reglages, v.reglages);   // relu tel quel
  assert.equal(validerReglages({ version: 2, regles: [], transferts: { equipes: [] } }).reglages.transferts, undefined);
  assert.equal(validerReglages({ version: 2, regles: [] }).reglages.transferts, undefined);
  for (const t of [[], { x: [] }, { equipes: 'a' }, { equipes: ['a b'] }, { joueurs: Array.from({ length: 801 }, (_, i) => `fm-${i}`) }]) assert.equal(validerReglages({ version: 2, regles: [], transferts: t }).ok, false, JSON.stringify(t).slice(0, 40));
});

test('texte : type, montant, date d\'effet, lien ; champs absents = omis', () => {
  const x = composerTransfert(mvt({ t: 'transfert', m: 2_500_000 }), 'espn-167', 'https://p/');
  assert.equal(x.titre, 'Transfert : Matt Turner');
  assert.equal(x.corps, 'Lyon → New England · 2,5\u00a0M€ · effectif le 1er janvier');
  assert.equal(x.data.lien, 'https://p/?p=transferts&club=espn-167');
  const y = composerTransfert({ id: 'a', j: { n: 'X' }, a: { n: 'Lens' } }, null, 'https://p/');
  assert.deepEqual([y.titre, y.corps, y.data.lien], ['Mouvement : X', 'vers Lens', 'https://p/?p=transferts']);
  assert.deepEqual([montant(325_000), montant(20e6), montant(0), montant(undefined)], ['325\u00a0k€', '20\u00a0M€', '', '']);
  assert.equal(lireMouvements({ mouvements: [mvt({ vu: new Date(T0 - 49 * H).toISOString() }), null, mvt({ vu: 'x' }), mvt()] }, T0).length, 1);
});

test('club ou joueur favori : prévenu une fois ; autres : rien ; aucun relevé ESPN', async () => {
  const w = monde();
  w.ajouter('dep', { equipes: ['50075'] }); w.ajouter('arr', { equipes: ['espn-189'] }); w.ajouter('jou', { joueurs: ['espn-303794'] });
  w.ajouter('deux', { equipes: ['espn-167', 'espn-189'], joueurs: ['fm-729988'] }); w.ajouter('non', { equipes: ['espn-160'], joueurs: ['fm-1'] });
  w.m.fichier.mouvements = [mvt()];
  const a = await w.passer(T0);
  assert.equal(a.espn, 0);
  assert.deepEqual(a.envois.map((e) => e.jeton).sort(), ['jeton-arr', 'jeton-dep', 'jeton-deux', 'jeton-jou']);
  assert.ok(a.envois.every((e) => e.titre === 'Prêt : Matt Turner'));
  assert.equal(a.envois.find((e) => e.jeton === 'jeton-dep').data.lien, 'https://camelbaggy.github.io/coupes-europe/?p=transferts&club=espn-167');
  assert.equal((await w.passer(T0 + MIN)).lu, 0);   // hors créneau de 10 minutes
  const c = await w.passer(T0 + 10 * MIN);
  assert.deepEqual([c.lu, c.envois.length], [1, 0]);
});

test('silence : reporté à la fin ; favori réglé après coup : rien', async () => {
  const w = monde();
  w.ajouter('nuit', { equipes: ['espn-167'] }, { silence: { debut: '10:00', fin: '12:00' } });   // 10 h 04 UTC = 11 h 04 à Paris
  w.ajouter('tard', { equipes: ['espn-167'] }, { maj: T0 + 3 * H });
  w.m.fichier.mouvements = [mvt()];
  assert.equal((await w.passer(T0)).envois.length, 0);
  assert.deepEqual((await w.passer(T0 + H)).envois.map((e) => e.jeton), ['jeton-nuit']);
  assert.equal((await w.passer(T0 + 2 * H)).envois.length, 0);
});

test('plus de 4 mouvements d\'un coup : une seule notification groupée, puis plus rien ; fichier absent : aucune erreur', async () => {
  const w = monde();
  w.ajouter('a', { equipes: ['espn-167'] });
  w.m.fichier.mouvements = Array.from({ length: 8 }, (_, i) => mvt({ id: `${i}:1:2`, j: { n: `J${i}`, ids: [`fm-${i}`] } }));
  const a = await w.passer(T0);
  assert.equal(a.envois.length, 1);
  assert.equal(a.envois[0].titre, '8 transferts concernent vos favoris');
  assert.ok(a.envois[0].corps.startsWith('J0 : Lyon → New England') && a.envois[0].corps.endsWith('et 2 autres'));
  w.m.fichier.mouvements.push(mvt());
  assert.deepEqual((await w.passer(T0 + 10 * MIN)).envois.map((e) => e.titre), ['Prêt : Matt Turner']);
  w.m.statut = 404;
  assert.equal((await w.passer(T0 + 20 * MIN)).envois.length, 0);
});
