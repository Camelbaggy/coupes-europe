// Alertes cyclisme : réglages (champ absent = conservé), filtre par règle, assemblage, cadence, silence, résumé du soir, groupement, compte.
import test from 'node:test';
import assert from 'node:assert/strict';
import { executerCron } from '../src/cron.js';
import { oublierJeton } from '../src/fcm.js';
import { validerReglages } from '../src/reglages.js';
import { validerDonneesCompte } from '../src/compte.js';
import { ecrireReglages } from '../src/api.js';
import { decider, assembler, cleEnvoi } from '../src/velo.js';
import { lienVelo } from '../src/messages.js';
import { creerD1 } from './aide/d1.js';
import { ENV, compteFactice } from './aide/outils.js';

const MIN = 60_000, H = 3600_000;
const T0 = Date.parse('2027-07-08T16:26:00Z');   // 18 h 26 à Paris, minute de relevé
const alerte = (x = {}) => ({ id: 'uci-76399:5', vu: new Date(T0 - 5 * MIN).toISOString(), d: '2027-07-08', k: 'tour de france|FRA', cat: 'WT', tags: ['grand_tour', 'wt'],
  profils: ['francais', 'passionne'], titre: 'Tour de France · étape 5', lien: '?velo=course/uci-76399/5', c: { 'kooij-olav': ['podium', 'victoire'], 'turgis-a': ['podium'], 'x-y': ['abandon'] }, n: { 'x-y': 'Xavier Parti' },
  faits: [{ t: 'resultat', texte: '1. Olav Kooij (NED). Général : Torstein Træen', coureurs: ['kooij-olav'] }, { t: 'podium_fr', texte: 'Anthony Turgis 3e', coureurs: ['turgis-a'] }], ...x });
const doc = (...alertes) => ({ version: 1, sport: 'cyclisme', alertes });
const velo = (...regles) => ({ version: 2, regles: [], velo: { regles } });
const FR = { cible: 'francais', niveau: 'detail' };

function monde() {
  oublierJeton();
  const db = creerD1();
  const env = { ...ENV, DB: db, FIREBASE_COMPTE_SERVICE: JSON.stringify(compteFactice().compte) };
  const m = { fichier: doc(), statut: 200 }, appels = [], envois = [];
  const rep = (statut, corps) => ({ ok: statut < 300, status: statut, json: async () => corps, text: async () => JSON.stringify(corps) });
  const fetchFn = async (url, init = {}) => {
    appels.push(url);
    if (url.startsWith(ENV.VELO_URL)) return rep(m.statut, m.fichier);
    if (url.includes('/clubs/index.json')) return rep(200, { clubs: [] });
    if (url.includes('correspondances.json')) return rep(200, { correspondances: {} });
    if (url === 'https://oauth2.example/token') return rep(200, { access_token: 'AT', expires_in: 3600 });
    if (url.includes('fcm.googleapis.com')) { const x = JSON.parse(init.body).message; envois.push({ jeton: x.token, titre: x.notification.title, corps: x.notification.body, data: x.data, canal: x.android.notification.channel_id }); return rep(200, { name: 'm' }); }
    throw new Error(`URL inattendue : ${url}`);
  };
  const ajouter = (id, doc_, { maj = T0 - 24 * H } = {}) => {
    const v = validerReglages(doc_); assert.ok(v.ok, JSON.stringify(v));
    db.base.prepare('INSERT INTO appareils (id, secret_hash, jeton_fcm, cree_le, maj_le, actif_le) VALUES (?,?,?,?,?,?)').run(id, 'h', `jeton-${id}`, 1, 1, 1);
    db.base.prepare('INSERT INTO reglages (appareil_id, version, json, maj_le) VALUES (?,?,?,?)').run(id, 2, JSON.stringify(v.reglages), maj);
  };
  const passer = async (t) => { appels.length = 0; envois.length = 0; const b = await executerCron(env, { maintenant: t, fetch: fetchFn }); assert.deepEqual(b.erreurs, []); return { lu: appels.filter((u) => u.startsWith(ENV.VELO_URL)).length, envois: [...envois] }; };
  return { m, ajouter, passer, env, db };
}

test('réglages : champ velo facultatif, validé ; { regles: [] } est gardé', () => {
  const v = validerReglages(velo(FR, { cible: 'course', id: 'tour de france|FRA', niveau: 'detail', faits: ['rappel', 'resultat'] }, { cible: 'categorie', id: 'monument', niveau: 'score_final' }, { cible: 'coureur', id: 'seixas-paul-20060924', niveau: 'detail' }));
  assert.ok(v.ok, JSON.stringify(v));
  assert.equal(v.reglages.velo.regles[0].profil, 'francais');
  assert.deepEqual(v.reglages.velo.regles[1].faits, ['resultat', 'rappel']);
  assert.deepEqual(validerReglages(v.reglages).reglages, v.reglages);
  assert.deepEqual(validerReglages(velo()).reglages.velo, { regles: [] });
  assert.equal(validerReglages({ version: 2, regles: [] }).reglages.velo, undefined);
  for (const g of [{ cible: 'x', niveau: 'detail' }, { cible: 'categorie', id: 'z', niveau: 'detail' }, { cible: 'course', id: 'Tour', niveau: 'detail' }, { ...FR, profil: 'z' }, { ...FR, id: 'a' }, { cible: 'coureur', id: 'abc', niveau: 'detail', faits: ['z'] }])
    assert.equal(validerReglages(velo(g)).ok, false, JSON.stringify(g));
  assert.equal(validerReglages(velo(FR, FR)).ok, false);
});

test('champ absent = conservé ; effacement seulement par { regles: [] }', async () => {
  const w = monde(); w.ajouter('a', velo(FR));
  const lire = () => JSON.parse(w.db.base.prepare("SELECT json FROM reglages WHERE appareil_id = 'a'").get().json);
  const r = await ecrireReglages(w.db, 'a', validerReglages({ version: 2, regles: [] }).reglages, T0);
  assert.equal(r.reglages.velo.regles.length, 1);
  assert.equal(lire().velo.regles.length, 1);
  await ecrireReglages(w.db, 'a', validerReglages(velo()).reglages, T0);
  assert.deepEqual(lire().velo, { regles: [] });
  const c = validerDonneesCompte({ version: 1, maj: 1, favoris: { velo: { courses: ['tour de france|FRA'], coureurs: ['seixas-paul-20060924'] } } });
  assert.deepEqual(c.donnees.favoris.velo, { courses: ['tour de france|FRA'], categories: [], coureurs: ['seixas-paul-20060924'] });
  assert.equal(validerDonneesCompte({ version: 1, maj: 1, favoris: {} }).donnees.favoris.velo, undefined);
  assert.equal(validerDonneesCompte({ version: 1, maj: 1, favoris: { velo: { courses: [1] } } }).ok, false);
});

test('décision : profil, course, catégorie, score final, coureur ; niveau le plus détaillé', () => {
  const t = (regles, a = alerte()) => { const x = decider(validerReglages(velo(...regles)).reglages.velo.regles, a); return x && [x.niveau, assembler(x.faits)]; };
  assert.deepEqual(t([FR]), ['detail', '1. Olav Kooij (NED). Général : Torstein Træen · Anthony Turgis 3e']);
  assert.equal(t([{ cible: 'francais', profil: 'essentiel', niveau: 'detail' }]), null);
  assert.equal(t([{ cible: 'course', id: 'paris nice|FRA', niveau: 'detail' }]), null);
  assert.equal(t([{ cible: 'categorie', id: 'grand_tour', niveau: 'detail', faits: ['podium_fr'] }])[1], 'Anthony Turgis 3e');
  assert.equal(t([{ cible: 'categorie', id: 'grand_tour', niveau: 'score_final' }]), null);
  assert.equal(t([{ cible: 'categorie', id: 'grand_tour', niveau: 'score_final' }], alerte({ fin: 1 }))[0], 'score_final');
  assert.equal(t([{ cible: 'coureur', id: 'x-y', niveau: 'detail' }]), null);
  assert.equal(t([{ cible: 'coureur', id: 'x-y', niveau: 'detail', faits: ['abandon_fr'] }])[1], '1. Olav Kooij (NED). Général : Torstein Træen · Abandon : Xavier Parti');
  assert.equal(t([{ cible: 'coureur', id: 'turgis-a', niveau: 'detail', faits: ['victoire_fr'] }]), null);
  assert.equal(t([{ cible: 'francais', niveau: 'resume' }, { cible: 'coureur', id: 'kooij-olav', niveau: 'detail' }])[0], 'detail');
  assert.equal(lienVelo('uci-76399:3a', 'https://p/'), 'https://p/?velo=course/uci-76399/3a');
  assert.equal(lienVelo('uci-78125-clm:F', 'https://p/'), 'https://p/?velo=course/uci-78125-clm');
  assert.equal(lienVelo('av-x:rappel', 'https://p/'), 'https://p/');
  assert.equal(cleEnvoi(alerte()), 'velo:uci-76399:2027-07-08');
});

test('une fois par course et par jour ; sans règle : aucune lecture ; correction : rien ; 404 : rien', async () => {
  const w = monde();
  w.ajouter('n', velo());
  w.m.fichier = doc(alerte());
  assert.equal((await w.passer(T0)).lu, 0);
  w.ajouter('a', velo(FR));
  const a = await w.passer(T0);
  assert.equal(a.envois.length, 1);
  assert.deepEqual([a.envois[0].titre, a.envois[0].canal, a.envois[0].data.lien], ['Tour de France · étape 5', 'evenements_match', 'https://camelbaggy.github.io/coupes-europe/?velo=course/uci-76399/5']);
  assert.equal((await w.passer(T0 + MIN)).lu, 0);
  w.m.fichier = doc(alerte({ id: 'uci-76399:5a' }));
  assert.equal((await w.passer(T0 + 10 * MIN)).envois.length, 0);
  w.m.statut = 404;
  assert.equal((await w.passer(T0 + 20 * MIN)).envois.length, 0);
});

test('silence : reporté ; réglé après coup : rien ; plus de 4 : groupé', async () => {
  const w = monde();
  w.ajouter('nuit', { ...velo(FR), silence: { debut: '18:00', fin: '19:00' } });
  w.ajouter('tard', velo(FR), { maj: T0 + 3 * H });
  w.m.fichier = doc(alerte());
  assert.equal((await w.passer(T0)).envois.length, 0);
  assert.deepEqual((await w.passer(T0 + H)).envois.map((e) => e.jeton), ['jeton-nuit']);
  w.m.fichier = doc(...[1, 2, 3, 4, 5, 6].map((i) => alerte({ id: `uci-${i}:F`, titre: `Course ${i}` })));
  const g = await w.passer(T0 + 2 * H);
  assert.equal(g.envois.find((e) => e.jeton === 'jeton-nuit').titre, 'Cyclisme : 6 résultats');
});

test('résumé du soir : attend 20 h (Paris), canal des résumés', async () => {
  const w = monde();
  w.ajouter('r', velo({ cible: 'francais', niveau: 'resume' }));
  w.m.fichier = doc(alerte());
  assert.equal((await w.passer(T0)).envois.length, 0);
  const s = await w.passer(Date.parse('2027-07-08T18:01:00Z'));   // 20 h 01 à Paris
  assert.equal(s.envois.length, 1);
  assert.deepEqual([s.envois[0].canal, s.envois[0].titre, s.envois[0].data.lien], ['resumes_resultats', 'Nouveau résultat · Cyclisme', 'https://camelbaggy.github.io/coupes-europe/?velo=course/uci-76399/5']);
  assert.ok(s.envois[0].corps.startsWith('Tour de France · étape 5 : 1. Olav Kooij (NED)'));
});

test('canal cyclisme : seulement pour un APK qui l\'a annoncé (version_appli « …+c2 »)', async () => {
  const w = monde();
  w.ajouter('ancien', velo(FR)); w.ajouter('neuf', velo(FR));
  w.db.base.prepare('UPDATE appareils SET version_appli = ? WHERE id = ?').run('1.0.9', 'ancien');
  w.db.base.prepare('UPDATE appareils SET version_appli = ? WHERE id = ?').run('1.0.40+c2', 'neuf');
  w.m.fichier = doc(alerte());
  const { envois } = await w.passer(T0);
  assert.deepEqual(envois.map((e) => [e.jeton, e.canal]).sort(), [['jeton-ancien', 'evenements_match'], ['jeton-neuf', 'cyclisme_resultats']]);
});
