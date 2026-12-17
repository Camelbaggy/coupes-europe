// Résultats DIFFÉRÉS : compétitions et équipes que le serveur ne relève pas chez ESPN (FotMob, clubs « UEFA seuls »), servies par l'agenda publié.
import test from 'node:test';
import assert from 'node:assert/strict';
import { executerCron } from '../src/cron.js';
import { oublierJeton } from '../src/fcm.js';
import { CLUBS_INTERNATIONAUX } from '../src/slugs.js';
import { validerReglages, competitionsAbonnees, suitAgenda } from '../src/reglages.js';
import { compacterMatch, lireResultats, niveauAgenda } from '../src/agenda.js';
import { creerD1 } from './aide/d1.js';
import { ENV, compteFactice, fixture, clone, neutraliserAutresComps } from './aide/outils.js';

const GARDEES = ['ucl', 'uel', 'fl1'];   // compétitions réellement relevées dans ces essais (les autres : voir neutraliserAutresComps)
const MIN = 60_000, H = 3600_000;
const T0 = Date.parse('2026-12-09T20:00:00Z');   // coup d'envoi de Lens - Bodo/Glimt (ESPN 401915370) ; les matchs de l'agenda partent aussi à T0
const ID = '401915370';
const iso = (t) => new Date(t).toISOString().replace(/:\d\d\.\d+Z$/, 'Z');
const URL_AGENDA = 'https://donnees.example/agenda/agenda.json';

// Match de l'agenda : fl3 (FotMob) fm-77 entre deux clubs fm, ids prouvés.
const fm = (extra = {}) => ({ id: 'fm-77', k: 'fl3', d: iso(T0), s: 'A', st: 'league', t: 'J18', h: { n: 'Dijon', i: ['c:fm-1001'] }, a: { n: 'Nîmes', i: ['c:fm-1002'] }, ...extra });
const fini = (m, sh, sa) => ({ ...m, s: 'F', h: { ...m.h, s: sh }, a: { ...m.a, s: sa } });

function monde() {
  oublierJeton();
  const db = creerD1();
  neutraliserAutresComps(db, GARDEES);
  const env = { ...ENV, DB: db, FIREBASE_COMPTE_SERVICE: JSON.stringify(compteFactice().compte) };
  const sb = fixture('scoreboard_ucl_20261209.json');
  const m = { agenda: { version: 2, matchs: [] }, espn: false, nButs: 0, etat: 'pre', nom: 'STATUS_SCHEDULED', completed: false };
  const journal = { appels: [], envois: [] };
  function tableau() {
    const x = clone(sb); x.events = x.events.filter((e) => e.id === ID);
    const e = x.events[0], c = e.competitions[0], buts = c.details.filter((d) => d.scoringPlay).slice(0, m.nButs);
    c.details = buts; c.competitors.find((k) => k.homeAway === 'home').score = String(buts.length); c.competitors.find((k) => k.homeAway === 'away').score = '0';
    e.status = { displayClock: "0'", type: { name: m.nom, state: m.etat, completed: m.completed } };
    return x;
  }
  const rep = (statut, corps) => ({ ok: statut < 300, status: statut, json: async () => corps, text: async () => JSON.stringify(corps) });
  const fetchFn = async (url, init = {}) => {
    journal.appels.push(url);
    if (url.startsWith('https://espn.example/soccer/uefa.champions/scoreboard')) return rep(200, tableau());
    if (url.endsWith('championnats/clubs/index.json')) return rep(200, { clubs: [] });
    if (url.endsWith('championnats/clubs/correspondances.json')) return rep(200, {});
    if (url.endsWith('internationales/fiches/clubs/correspondances.json')) return rep(200, { correspondances: {} });
    if (url === URL_AGENDA) return rep(200, m.agenda);
    if (url === 'https://oauth2.example/token') return rep(200, { access_token: 'AT', expires_in: 3600 });
    if (url.includes('fcm.googleapis.com')) { const msg = JSON.parse(init.body).message; journal.envois.push({ jeton: msg.token, titre: msg.notification.title, corps: msg.notification.body, data: msg.data }); return rep(200, { name: 'm' }); }
    throw new Error(`URL inattendue : ${url}`);
  };
  const ajouter = (id, regles, maj = 1) => {
    const v = validerReglages({ version: 2, regles }); assert.ok(v.ok, JSON.stringify(v));
    db.base.prepare('INSERT INTO appareils (id, secret_hash, jeton_fcm, cree_le, maj_le, actif_le) VALUES (?,?,?,?,?,?)').run(id, 'h', `jeton-${id}`, 1, 1, 1);
    db.base.prepare('INSERT INTO reglages (appareil_id, version, json, maj_le) VALUES (?,?,?,?)').run(id, 2, JSON.stringify(v.reglages), maj);
    const comps = competitionsAbonnees(v.reglages); if (suitAgenda(v.reglages)) comps.push('agenda');
    for (const c of comps) db.base.prepare('INSERT INTO abonnements_comp (appareil_id, competition) VALUES (?,?)').run(id, c);
  };
  const passer = async (t) => { const avant = journal.appels.length; const bilan = await executerCron(env, { maintenant: t, fetch: fetchFn }); return { bilan, appels: journal.appels.slice(avant) }; };
  const lectures = (appels) => appels.filter((u) => u === URL_AGENDA).length;
  return { db, env, m, journal, ajouter, passer, lectures };
}
const titres = (w, jeton) => w.journal.envois.filter((e) => !jeton || e.jeton === jeton).map((e) => e.titre);
const FL3_FINAL = { type: 'competition', comp: 'fl3', niveau: 'score_final' };

test('validation : compétition de l\'agenda acceptée ; « detail » sur une cible sans direct abaissé à « score_final » avec avertissement', () => {
  const v = validerReglages({ version: 2, regles: [{ type: 'competition', comp: 'fl3', niveau: 'detail', evenements: ['but'] }, { type: 'equipe', id: 'fm-1001', niveau: 'detail' },
    { type: 'equipe', id: '52747', niveau: 'detail' }, { type: 'competition', comp: 'cze', niveau: 'resume' }] });
  assert.equal(v.ok, true, JSON.stringify(v));
  assert.deepEqual(v.reglages.regles.map((r) => r.niveau), ['score_final', 'score_final', 'detail', 'resume']);
  assert.equal(v.reglages.regles[0].evenements, undefined);
  assert.equal(v.avertissements.length, 2); assert.match(v.avertissements[0], /30 minutes.*score_final/);
  assert.deepEqual(competitionsAbonnees(v.reglages), [...CLUBS_INTERNATIONAUX].sort());   // ni fl3, ni cze, ni l'équipe fm : seul l'id UEFA relève ESPN (dans toutes les compétitions internationales de clubs)
  assert.equal(validerReglages({ version: 2, regles: [{ type: 'competition', comp: 'zzz', niveau: 'resume' }] }).ok, false);
});

test('compacter : ids prouvés seulement, scores exigés pour un match terminé, version 1 ignorée', () => {
  assert.equal(compacterMatch({ id: 'fm-1', k: 'zzz', d: iso(T0), h: {}, a: {} }), null);
  const c = compacterMatch(fini(fm({ e: '55', tab: [4, 3] }), 2, 1));
  assert.deepEqual([c.id, c.k, c.e, c.tab, c.h.s, c.a.s, c.h.i], ['fm-77', 'fl3', '55', [4, 3], 2, 1, ['c:fm-1001']]);
  const r = lireResultats({ version: 2, matchs: [fini(fm(), 1, 0), { ...fm({ id: 'fm-78' }), s: 'F' }, fm({ id: 'fm-79', d: iso(T0 + 30 * MIN) })] }, T0 + 3 * H);
  assert.deepEqual(r.termines.map((x) => x.id), ['fm-77']);                         // sans scores : pas un résultat
  assert.equal(lireResultats({ version: 1, matchs: [fini(fm(), 1, 0)] }, T0 + 3 * H).termines.length, 0);
  const regles = validerReglages({ version: 2, regles: [{ type: 'equipe', id: 'fm-1002', niveau: 'resume' }] }).reglages;
  assert.equal(niveauAgenda(regles, c), 'resume');
  assert.equal(niveauAgenda(validerReglages({ version: 2, regles: [{ type: 'equipe', id: 'fm-9999', niveau: 'resume' }] }).reglages, c), 'aucune');   // jamais par le nom
});

test('agenda -> score final : un « Terminé » une seule fois, quand le match passe à terminé', async () => {
  const w = monde();
  w.ajouter('a1', [FL3_FINAL]); w.ajouter('a2', [{ type: 'competition', comp: 'cze', niveau: 'score_final' }]);
  w.m.agenda.matchs = [fm()];
  await w.passer(T0 + 60 * MIN);                                                 // premier relevé : le match est à venir
  assert.equal(w.journal.envois.length, 0);
  w.m.agenda.matchs = [fini(fm(), 2, 1)];
  await w.passer(T0 + 80 * MIN);                                                 // relevé encore frais (< 8 min) ... ou dû : le match vient de finir
  await w.passer(T0 + 150 * MIN);
  assert.deepEqual(titres(w, 'jeton-a1'), ['Terminé : Dijon 2-1 Nîmes']);
  assert.equal(w.journal.envois[0].corps, 'Ligue 3'); assert.equal(w.journal.envois[0].data.comp, 'fl3'); assert.equal(w.journal.envois[0].data.match_id, 'fm-77');
  assert.equal(w.journal.envois[0].data.lien, 'https://camelbaggy.github.io/coupes-europe/?c=fl3&match=fm-77');
  assert.equal(titres(w, 'jeton-a2').length, 0);                                 // autre compétition
  await w.passer(T0 + 200 * MIN); await w.passer(T0 + 260 * MIN);
  assert.equal(w.journal.envois.length, 1);                                      // jamais deux fois
});

test('agenda -> résumé : équipe FotMob et tirs au but, une notification groupée', async () => {
  const w = monde();
  w.ajouter('a1', [{ type: 'equipe', id: 'fm-1002', niveau: 'resume' }, { type: 'competition', comp: 'fl3', niveau: 'resume' }]);
  w.m.agenda.matchs = [fm(), fm({ id: 'fm-78', h: { n: 'Rouen', i: ['c:fm-2001'] }, a: { n: 'Sète', i: ['c:fm-2002'] } })];
  await w.passer(T0 + 60 * MIN);
  w.m.agenda.matchs = [fini(fm({ tab: [3, 4] }), 1, 1), fini(fm({ id: 'fm-78', h: { n: 'Rouen', i: ['c:fm-2001'] }, a: { n: 'Sète', i: ['c:fm-2002'] } }), 0, 2)];
  await w.passer(T0 + 150 * MIN); await w.passer(T0 + 151 * MIN);
  assert.equal(w.journal.envois.length, 1);
  const e = w.journal.envois[0];
  assert.equal(e.titre, 'Nouveaux résultats · Ligue 3 (2)'); assert.equal(e.corps, 'Dijon 1-1 Nîmes (t.a.b. 3-4) · Rouen 0-2 Sète'); assert.equal(e.data.type, 'resume');
  await w.passer(T0 + 400 * MIN); assert.equal(w.journal.envois.length, 1);
});

test('agenda : détail avec la fin cochée vaut « score final » ; sans la fin, rien (et pas de résumé non plus) ; silence respecté', async () => {
  const w = monde();
  w.ajouter('fin', [{ type: 'equipe', id: 'fm-1001', niveau: 'resume' }, { type: 'competition', comp: 'fl3', niveau: 'score_final' }]);
  w.ajouter('muet', [{ type: 'equipe', id: '123', niveau: 'detail', evenements: ['but'] }, { type: 'competition', comp: 'fl3', niveau: 'resume' }]);
  w.ajouter('nuit', [{ type: 'competition', comp: 'fl3', niveau: 'score_final' }]);
  w.db.base.prepare("UPDATE reglages SET json = json_set(json, '$.silence', json('{\"debut\":\"22:00\",\"fin\":\"23:59\"}')) WHERE appareil_id = 'nuit'").run();
  w.m.agenda.matchs = [fm({ h: { n: 'Dijon', i: ['c:fm-1001', 'c:123'] } })];
  await w.passer(T0 + 60 * MIN);
  w.m.agenda.matchs = [fini(fm({ h: { n: 'Dijon', i: ['c:fm-1001', 'c:123'] } }), 3, 0)];
  await w.passer(T0 + 150 * MIN);   // 22 h 30 UTC = 23 h 30 à Paris : silence de « nuit »
  assert.deepEqual(w.journal.envois.map((e) => e.jeton), ['jeton-fin']);
  assert.equal(w.db.base.prepare("SELECT COUNT(*) n FROM resume_attente WHERE appareil_id = 'muet'").get().n, 0);   // le détail (sans « fin ») prime sur le résumé
});

test('pas de doublon ESPN / agenda : fin déjà notifiée par ESPN, ou agenda d\'abord puis ESPN', async () => {
  const lens = (e) => ({ id: 'espn-' + ID, k: 'ucl', d: iso(T0), s: 'A', e, st: 'league', h: { n: 'Lens', i: ['c:espn-175', 'c:59000'], fr: true }, a: { n: 'Bodo/Glimt', i: ['c:espn-319'] } });
  // A. ESPN annonce la fin (club UEFA 59000 : aucune correspondance publiée dans ce monde, seule la compétition le touche côté ESPN)
  const a = monde();
  a.ajouter('a1', [{ type: 'competition', comp: 'ucl', niveau: 'score_final' }, { type: 'equipe', id: '59000', niveau: 'resume' }]);
  a.m.agenda.matchs = [lens(ID)];
  await a.passer(T0 - 30 * MIN); a.m.etat = 'in'; a.m.nom = 'STATUS_FIRST_HALF'; await a.passer(T0 + MIN);
  a.m.nButs = 4; a.m.etat = 'post'; a.m.nom = 'STATUS_FULL_TIME'; a.m.completed = true;
  await a.passer(T0 + 110 * MIN); await a.passer(T0 + 112 * MIN);
  assert.deepEqual(titres(a), ['Terminé : Lens 4-0 Bodo/Glimt']);
  a.m.agenda.matchs = [fini(lens(ID), 4, 0)];
  for (const t of [140, 150, 160, 400]) await a.passer(T0 + t * MIN);
  assert.deepEqual(titres(a), ['Terminé : Lens 4-0 Bodo/Glimt']);                                   // l'agenda n'ajoute rien
  assert.equal(a.db.base.prepare('SELECT COUNT(*) n FROM envois').get().n, 1);
  // B. l'agenda arrive AVANT le relevé ESPN de la fin : même clé D1, une seule notification
  const b = monde();
  b.ajouter('a1', [{ type: 'competition', comp: 'ucl', niveau: 'score_final' }]);
  b.m.agenda.matchs = [lens(ID)];
  await b.passer(T0 + 60 * MIN);
  b.m.agenda.matchs = [fini(lens(ID), 4, 0)];
  b.m.nButs = 4; b.m.etat = 'post'; b.m.nom = 'STATUS_FULL_TIME'; b.m.completed = true;
  await b.passer(T0 + 150 * MIN); await b.passer(T0 + 152 * MIN); await b.passer(T0 + 154 * MIN);
  assert.equal(b.journal.envois.length, 1);
  // C. résumé : l'entrée ESPN et l'entrée de l'agenda ont la même clé (comp, id d'événement ESPN)
  const c = monde();
  c.ajouter('a1', [{ type: 'competition', comp: 'ucl', niveau: 'resume' }, { type: 'equipe', id: 'fm-5', niveau: 'resume' }]);
  c.m.agenda.matchs = [lens(ID)];
  await c.passer(T0 - 30 * MIN); c.m.etat = 'in'; c.m.nom = 'STATUS_FIRST_HALF'; await c.passer(T0 + MIN);
  c.m.agenda.matchs = [fini(lens(ID), 4, 0)];
  c.m.nButs = 4; c.m.etat = 'post'; c.m.nom = 'STATUS_FULL_TIME'; c.m.completed = true;
  await c.passer(T0 + 110 * MIN); await c.passer(T0 + 150 * MIN); await c.passer(T0 + 170 * MIN);
  assert.equal(c.journal.envois.length, 1);
  assert.equal(c.db.base.prepare('SELECT COUNT(*) n FROM resume_attente').get().n, 1);
});

test('premier relevé sans rafale : matchs déjà terminés ignorés, terminé depuis plus de 6 h ignoré, appareil réglé après le match ignoré', async () => {
  const w = monde();
  w.ajouter('a1', [FL3_FINAL]);
  w.m.agenda.matchs = [fini(fm(), 2, 1), fini(fm({ id: 'fm-70', d: iso(T0 - 5 * H) }), 1, 0)];
  await w.passer(T0 + 150 * MIN);                                              // premier relevé de l'agenda : tout est « déjà vu »
  assert.equal(w.journal.envois.length, 0);
  // un match terminé depuis longtemps qui apparaît plus tard (collecte tardive) : ignoré aussi
  w.m.agenda.matchs.push(fini(fm({ id: 'fm-71', d: iso(T0 - 10 * H) }), 0, 0));
  await w.passer(T0 + 200 * MIN);
  assert.equal(w.journal.envois.length, 0);
  // appareil dont les réglages datent d'après la fin d'un match tardif
  const x = monde();
  x.ajouter('tard', [FL3_FINAL], T0 + 10 * H);
  x.m.agenda.matchs = [fm()];
  await x.passer(T0 + 60 * MIN);
  x.m.agenda.matchs = [fini(fm(), 2, 1)];
  await x.passer(T0 + 150 * MIN);
  assert.equal(x.journal.envois.length, 0);
});

test('budget : 1 sous-requête d\'agenda, relue au plus toutes les 30 min (8 min quand un match suivi est en cours), jamais plus de 45 appels', async () => {
  const w = monde();
  for (let i = 0; i < 80; i++) w.ajouter(`a${String(i).padStart(2, '0')}`, [FL3_FINAL]);
  w.m.agenda.matchs = [fm({ d: iso(T0 + 3 * H) })];                             // match lointain
  let lec = 0;
  for (let i = 0; i < 25; i++) lec += w.lectures((await w.passer(T0 - 60 * MIN + i * MIN)).appels);
  assert.equal(lec, 1);
  const w2 = monde();
  for (let i = 0; i < 80; i++) w2.ajouter(`a${String(i).padStart(2, '0')}`, [FL3_FINAL]);
  w2.m.agenda.matchs = [fm()];
  await w2.passer(T0 + 5 * MIN);
  let n = 0; for (let i = 1; i <= 20; i++) n += w2.lectures((await w2.passer(T0 + (5 + i) * MIN)).appels);
  assert.equal(n, 2, `lectures : ${n}`);                                          // toutes les 8 min tant que le match est en cours
  w2.m.agenda.matchs = [fini(fm(), 1, 0)];
  let max = 0;
  for (let i = 0; i < 6; i++) { const r = await w2.passer(T0 + (40 + i) * MIN); max = Math.max(max, r.appels.length); }
  assert.ok(max <= 45); assert.equal(new Set(w2.journal.envois.map((e) => e.jeton)).size, 80); assert.equal(w2.journal.envois.length, 80);
});
