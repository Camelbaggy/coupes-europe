import test from 'node:test';
import assert from 'node:assert/strict';
import { executerCron } from '../src/cron.js';
import { oublierJeton } from '../src/fcm.js';
import { validerReglages, competitionsAbonnees } from '../src/reglages.js';
import { creerD1 } from './aide/d1.js';
import { ENV, compteFactice, fixture, clone } from './aide/outils.js';

const MIN = 60_000;
const T0 = Date.parse('2026-12-09T20:00:00Z');   // coup d'envoi de Lens - Bodo/Glimt (id 401915370)
const ID = '401915370';

function monde({ secret = true } = {}) {
  oublierJeton();
  const db = creerD1();
  const env = { ...ENV, DB: db, ...(secret ? { FIREBASE_COMPTE_SERVICE: JSON.stringify(compteFactice().compte) } : {}) };
  const sb = fixture('scoreboard_ucl_20261209.json');
  const m = { sb, nButs: 0, etat: 'pre', nom: 'STATUS_SCHEDULED', completed: false, horloge: "0'" };
  const journal = { appels: [], envois: [], invalides: new Set(), transitoire: new Set() };
  const base = { clubs: [{ id: 'espn-175', francais: true }, { id: 'espn-166', francais: true }], corr: { 175: { uefa_id: '59000', preuve: 'match UEFA 1 = événement ESPN 2' } } };
  function tableau() {
    const x = clone(sb);
    x.events = x.events.filter((e) => e.id === ID);
    const e = x.events[0], c = e.competitions[0];
    const buts = c.details.filter((d) => d.scoringPlay).slice(0, m.nButs);
    c.details = buts;
    c.competitors.find((k) => k.homeAway === 'home').score = String(buts.length);
    c.competitors.find((k) => k.homeAway === 'away').score = '0';
    e.status = { displayClock: m.horloge, type: { name: m.nom, state: m.etat, completed: m.completed } };
    return x;
  }
  const rep = (statut, corps) => ({ ok: statut < 300, status: statut, json: async () => corps, text: async () => JSON.stringify(corps) });
  const fetchFn = async (url, init = {}) => {
    journal.appels.push(url);
    if (url.startsWith('https://espn.example/soccer/uefa.champions/scoreboard')) return rep(200, tableau());
    if (url.includes('uefa.champions/summary')) return rep(200, fixture('resume_compositions.json'));
    if (url.endsWith('championnats/clubs/index.json')) return rep(200, { clubs: base.clubs });
    if (url.endsWith('championnats/clubs/correspondances.json')) return rep(200, base.corr);
    if (url.endsWith('internationales/fiches/clubs/correspondances.json')) return rep(200, { correspondances: {} });
    if (url === 'https://oauth2.example/token') return rep(200, { access_token: 'AT', expires_in: 3600 });
    if (url.includes('fcm.googleapis.com')) {
      const msg = JSON.parse(init.body).message;
      if (journal.invalides.has(msg.token)) return rep(404, { error: { status: 'NOT_FOUND', details: [{ errorCode: 'UNREGISTERED' }] } });
      if (journal.transitoire.has(msg.token)) return rep(503, {});
      journal.envois.push({ jeton: msg.token, titre: msg.notification.title, corps: msg.notification.body, data: msg.data });
      return rep(200, { name: 'm' });
    }
    throw new Error(`URL inattendue : ${url}`);
  };
  const ajouterAppareil = (id, reglages) => {
    const v = validerReglages({ version: 1, ...reglages }); assert.ok(v.ok, JSON.stringify(v));
    db.base.prepare('INSERT INTO appareils (id, secret_hash, jeton_fcm, cree_le, maj_le, actif_le) VALUES (?,?,?,?,?,?)').run(id, 'h', `jeton-${id}`, 1, 1, 1);
    db.base.prepare('INSERT INTO reglages (appareil_id, version, json, maj_le) VALUES (?,?,?,?)').run(id, 1, JSON.stringify(v.reglages), 1);
    for (const c of competitionsAbonnees(v.reglages)) db.base.prepare('INSERT INTO abonnements_comp (appareil_id, competition) VALUES (?,?)').run(id, c);
  };
  const passer = async (t) => { const avant = journal.appels.length; const bilan = await executerCron(env, { maintenant: t, fetch: fetchFn }); return { bilan, appels: journal.appels.slice(avant) }; };
  return { db, env, m, journal, base, ajouterAppareil, passer };
}
const titres = (j, jeton) => j.envois.filter((e) => !jeton || e.jeton === jeton).map((e) => e.titre);

test('sans secret FCM : le serveur tourne mais ne relève ni n\'envoie rien', async () => {
  const w = monde({ secret: false });
  w.ajouterAppareil('a1', { equipes: [{ id: 'espn-175', comps: ['ucl'] }] });
  const r = await w.passer(T0 - 10 * MIN);
  assert.equal(w.journal.appels.length, 0); assert.match(r.bilan.inactif, /FIREBASE_COMPTE_SERVICE/);
});

test('cycle d\'un match suivi : rappel, coup d\'envoi, buts, fin ; chaque événement une seule fois', async () => {
  const w = monde();
  w.ajouterAppareil('a1', { equipes: [{ id: 'espn-175', comps: ['ucl'] }], evenements: { rappel: true, coup_envoi: true, but: true, fin: true } });
  w.ajouterAppareil('a2', { equipes: ['espn-166'], competitions: ['uel'] });   // autre équipe, autre compétition : rien
  await w.passer(T0 - 10 * MIN);
  assert.deepEqual(titres(w.journal), ["Coup d'envoi dans 10 min"]);
  // le tableau n'est relu que quand il est dû : une 2e exécution tout de suite ne fait aucun relevé
  const idle = await w.passer(T0 - 9 * MIN + 1);
  assert.equal(idle.appels.filter((u) => u.includes('scoreboard')).length, 0);
  w.m.etat = 'in'; w.m.nom = 'STATUS_FIRST_HALF';
  await w.passer(T0 + MIN); await w.passer(T0 + 2 * MIN);
  w.m.nButs = 1;
  await w.passer(T0 + 25 * MIN); await w.passer(T0 + 26 * MIN);
  w.m.nButs = 4; w.m.etat = 'post'; w.m.nom = 'STATUS_FULL_TIME'; w.m.completed = true;
  await w.passer(T0 + 110 * MIN); await w.passer(T0 + 111 * MIN); await w.passer(T0 + 112 * MIN);
  assert.deepEqual(titres(w.journal, 'jeton-a1'), [
    "Coup d'envoi dans 10 min", "Coup d'envoi", 'But ! Lens 1-0 Bodo/Glimt', 'But ! Lens 2-0 Bodo/Glimt', 'But ! Lens 3-0 Bodo/Glimt', 'But ! Lens 4-0 Bodo/Glimt', 'Terminé : Lens 4-0 Bodo/Glimt']);
  assert.equal(titres(w.journal, 'jeton-a2').length, 0);
  assert.equal(w.journal.envois[2].data.lien, 'https://camelbaggy.github.io/coupes-europe/?c=ucl');
  assert.equal(w.db.base.prepare("SELECT COUNT(*) n FROM envois WHERE etat = 'envoye'").get().n, 7);
});

test('match déjà terminé au premier relevé : aucune notification', async () => {
  const w = monde();
  w.ajouterAppareil('a1', { competitions: ['ucl'], evenements: { but: true, fin: true, coup_envoi: true } });
  w.m.nButs = 4; w.m.etat = 'post'; w.m.nom = 'STATUS_FULL_TIME'; w.m.completed = true;
  await w.passer(T0 + 3 * 3600_000);
  assert.equal(w.journal.envois.length, 0);
  assert.equal(w.db.base.prepare('SELECT statut FROM matchs_suivis').get().statut, 'post');
});

test('rapprochement : id UEFA prouvé par une correspondance publiée, id sans correspondance ignoré, jamais par le nom', async () => {
  const w = monde();
  w.ajouterAppareil('prouve', { equipes: ['59000'], evenements: { coup_envoi: true } });
  w.ajouterAppareil('inconnu', { equipes: ['59001'], evenements: { coup_envoi: true } });
  w.ajouterAppareil('francais', { francais_continental: true, evenements: { coup_envoi: true } });
  w.ajouterAppareil('fm', { equipes: ['fm-8639'], evenements: { coup_envoi: true } });
  await w.passer(T0 - 30 * MIN);
  w.m.etat = 'in'; w.m.nom = 'STATUS_FIRST_HALF';
  await w.passer(T0 + MIN);
  assert.deepEqual(w.journal.envois.map((e) => e.jeton).sort(), ['jeton-francais', 'jeton-prouve']);
});

test('compositions : un résumé, une seule notification', async () => {
  const w = monde();
  w.ajouterAppareil('a1', { competitions: ['ucl'], evenements: { compositions: true, but: false, fin: false } });
  w.m.nButs = 0;
  const r = await w.passer(T0 - 60 * MIN);
  assert.equal(r.appels.filter((u) => u.includes('/summary')).length, 1);
  assert.deepEqual(titres(w.journal), ['Compositions disponibles']);
  const r2 = await w.passer(T0 - 54 * MIN);
  assert.equal(r2.appels.filter((u) => u.includes('/summary')).length, 0);
  assert.equal(w.journal.envois.length, 1);
});

test('budget : jamais plus de 45 sous-requêtes par exécution ; le reste est envoyé à la minute suivante, sans doublon', async () => {
  const w = monde();
  for (let i = 0; i < 100; i++) w.ajouterAppareil(`d${String(i).padStart(3, '0')}`, { competitions: ['ucl'], evenements: { coup_envoi: true } });
  await w.passer(T0 - 30 * MIN);
  w.m.etat = 'in'; w.m.nom = 'STATUS_FIRST_HALF';
  const r1 = await w.passer(T0 + MIN);
  assert.ok(r1.appels.length <= 45, `${r1.appels.length} appels`);
  assert.ok(w.journal.envois.length > 0 && w.journal.envois.length < 100);
  let guard = 0;
  while (w.journal.envois.length < 100 && guard++ < 5) { const r = await w.passer(T0 + (2 + guard) * MIN); assert.ok(r.appels.length <= 45); }
  assert.equal(w.journal.envois.length, 100);
  assert.equal(new Set(w.journal.envois.map((e) => e.jeton)).size, 100);
  assert.equal(w.db.base.prepare("SELECT COUNT(*) n FROM envois WHERE etat = 'attente'").get().n, 0);
});

test('jeton FCM invalide : l\'appareil et ses données sont supprimés ; erreur transitoire : réessayé puis abandonné', async () => {
  const w = monde();
  w.ajouterAppareil('mort', { competitions: ['ucl'], evenements: { coup_envoi: true } });
  w.ajouterAppareil('vivant', { competitions: ['ucl'], evenements: { coup_envoi: true } });
  w.ajouterAppareil('instable', { competitions: ['ucl'], evenements: { coup_envoi: true } });
  w.journal.invalides.add('jeton-mort'); w.journal.transitoire.add('jeton-instable');
  await w.passer(T0 - 30 * MIN);
  w.m.etat = 'in'; w.m.nom = 'STATUS_FIRST_HALF';
  await w.passer(T0 + MIN);
  assert.equal(w.db.base.prepare("SELECT COUNT(*) n FROM appareils WHERE id = 'mort'").get().n, 0);
  assert.equal(w.db.base.prepare("SELECT COUNT(*) n FROM abonnements_comp WHERE appareil_id = 'mort'").get().n, 0);
  assert.deepEqual(w.journal.envois.map((e) => e.jeton), ['jeton-vivant']);
  for (let i = 2; i < 6; i++) await w.passer(T0 + i * MIN);
  assert.equal(w.db.base.prepare("SELECT etat, essais FROM envois WHERE appareil_id = 'instable'").get().etat, 'abandon');
  assert.equal(w.journal.envois.length, 1);
});

test('heures de silence : l\'événement n\'est ni envoyé ni reporté', async () => {
  const w = monde();
  w.ajouterAppareil('nuit', { competitions: ['ucl'], evenements: { coup_envoi: true }, silence: { debut: '20:00', fin: '23:00' } });   // 21 h 01 à Paris
  await w.passer(T0 - 30 * MIN);
  w.m.etat = 'in'; w.m.nom = 'STATUS_FIRST_HALF';
  await w.passer(T0 + MIN);
  assert.equal(w.journal.envois.length, 0);
  assert.equal(w.db.base.prepare('SELECT COUNT(*) n FROM envois').get().n, 0);
});

test('erreur ESPN : repli progressif, aucune exception, aucun envoi', async () => {
  const w = monde();
  w.ajouterAppareil('a1', { competitions: ['ucl'] });
  const r = await executerCron(w.env, { maintenant: T0, fetch: async (u) => { if (u.includes('scoreboard')) return { ok: false, status: 500, text: async () => '' }; return { ok: true, status: 200, text: async () => '{}', json: async () => ({}) }; } });
  assert.match(r.erreurs[0], /ucl/);
  const e = w.db.base.prepare("SELECT * FROM competitions_etat WHERE comp = 'ucl'").get();
  assert.equal(e.erreurs, 1); assert.ok(e.prochain_releve > T0);
});
