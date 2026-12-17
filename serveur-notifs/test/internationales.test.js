// Cas réel du 16/12/2026 : finale de la Coupe intercontinentale PSG - Mamelodi Sundowns (ESPN 401931554, tableau réel allégé), avec les réglages que
// produisent les suggestions de la page. Vérifie aussi que les cibles « clubs français » et « équipe de France » couvrent toutes les compétitions
// internationales concernées, et la migration de l'ancien intitulé.
import test from 'node:test';
import assert from 'node:assert/strict';
import { executerCron } from '../src/cron.js';
import { oublierJeton } from '../src/fcm.js';
import { validerReglages, competitionsAbonnees, competitionsRegle } from '../src/reglages.js';
import { evaluerMatch, referenceVide } from '../src/decision.js';
import { lireAbonnes } from '../src/stockage.js';
import { analyserReglages } from '../src/cron.js';
import { SLUG_ESPN, SELECTIONS, CLUBS_INTERNATIONAUX, SELECTIONS_INTERNATIONALES } from '../src/slugs.js';
import { creerD1 } from './aide/d1.js';
import { ENV, compteFactice, fixture, clone, neutraliserAutresComps } from './aide/outils.js';

const MIN = 60_000;
const T0 = Date.parse('2026-12-16T16:00:00Z');
const ID = '401931554';
const EV = ['coup_envoi', 'but', 'mi_temps', 'fin', 'carton_rouge'];

function monde(reglagesV2, { comps, slug = 'fifa.intercontinental_cup', tableau: base } = {}) {
  oublierJeton();
  const db = creerD1();
  const cle = Object.keys(SLUG_ESPN).find((k) => SLUG_ESPN[k] === slug);
  neutraliserAutresComps(db, [cle]);   // seule la compétition du match est relevée (les autres relevés sont sans objet ici)
  const env = { ...ENV, DB: db, FIREBASE_COMPTE_SERVICE: JSON.stringify(compteFactice().compte) };
  const sb = base || fixture('scoreboard_ci_20261216.json');
  const m = { etat: 'pre', nom: 'STATUS_SCHEDULED', completed: false, horloge: "0'", nButs: 0 };
  const journal = { appels: [], envois: [] };
  const rep = (s, c) => ({ ok: s < 300, status: s, json: async () => c, text: async () => JSON.stringify(c) });
  const tableau = () => {
    const x = clone(sb); const c = x.events[0].competitions[0];
    const buts = c.details.filter((d) => d.scoringPlay).slice(0, m.nButs);
    c.details = buts;
    c.competitors.find((k) => k.homeAway === 'home').score = String(buts.length);
    c.competitors.find((k) => k.homeAway === 'away').score = '0';
    x.events[0].status = { displayClock: m.horloge, type: { name: m.nom, state: m.etat, completed: m.completed } };
    return x;
  };
  const fetchFn = async (url, init = {}) => {
    journal.appels.push(url);
    if (url.startsWith(`https://espn.example/soccer/${slug}/scoreboard`)) return rep(200, tableau());
    if (url.includes('/scoreboard')) return rep(200, { events: [] });
    if (url.endsWith('championnats/clubs/index.json')) return rep(200, { clubs: [{ id: 'espn-160', francais: true }] });
    if (url.endsWith('championnats/clubs/correspondances.json')) return rep(200, {});
    if (url.endsWith('internationales/fiches/clubs/correspondances.json')) return rep(200, { correspondances: {} });
    if (url.endsWith('agenda/agenda.json')) return rep(404, {});
    if (url === 'https://oauth2.example/token') return rep(200, { access_token: 'AT', expires_in: 3600 });
    if (url.includes('fcm.googleapis.com')) { const msg = JSON.parse(init.body).message; journal.envois.push({ titre: msg.notification.title, corps: msg.notification.body }); return rep(200, { name: 'm' }); }
    throw new Error(`URL inattendue : ${url}`);
  };
  const v = validerReglages(reglagesV2); assert.ok(v.ok, JSON.stringify(v));
  db.base.prepare('INSERT INTO appareils (id, secret_hash, jeton_fcm, cree_le, maj_le, actif_le) VALUES (?,?,?,?,?,?)').run('a1', 'h', 'jeton-a1', 1, 1, 1);
  db.base.prepare('INSERT INTO reglages (appareil_id, version, json, maj_le) VALUES (?,?,?,?)').run('a1', 2, JSON.stringify(v.reglages), 1);
  for (const c of comps || competitionsAbonnees(v.reglages)) db.base.prepare('INSERT INTO abonnements_comp (appareil_id, competition) VALUES (?,?)').run('a1', c);
  const db_ = db;
  const passer = (t) => executerCron(env, { maintenant: t, fetch: fetchFn });
  return { m, journal, passer, db: db_ };
}

// Réglages typiques des suggestions : PSG en favori (comps de sa fiche : championnat + coupes d'Europe) + « Clubs français » détaillé + Équipe de France détaillé.
const REGLES_TYPIQUES = {
  version: 2, regles: [
    { type: 'equipe', id: 'espn-160', comps: ['fl1', 'ucl'], niveau: 'detail', evenements: EV },
    { type: 'francais_continental', niveau: 'detail', evenements: EV },
    { type: 'equipe_france', niveau: 'detail', evenements: EV },
  ],
};

async function matchComplet(w) {
  await w.passer(T0 - 10 * MIN);
  w.m.etat = 'in'; w.m.nom = 'STATUS_FIRST_HALF';
  await w.passer(T0 + MIN); await w.passer(T0 + 2 * MIN);
  w.m.nButs = 1; w.m.horloge = "44'";
  await w.passer(T0 + 3 * MIN);
  w.m.nButs = 2;
  await w.passer(T0 + 4 * MIN);
  w.m.etat = 'post'; w.m.nom = 'STATUS_FULL_TIME'; w.m.completed = true;
  await w.passer(T0 + 5 * MIN);
}

const titres = (w) => w.journal.envois.map((e) => e.titre);
const seuls = (w, re) => titres(w).filter((x) => re.test(x));

test('PSG - Sundowns (Coupe intercontinentale) : réglages des suggestions (équipe favorite + clubs français) = coup d\'envoi, buts et fin', async () => {
  const w = monde(REGLES_TYPIQUES);
  await matchComplet(w);
  assert.deepEqual(titres(w), ["Coup d'envoi", 'But ! PSG 1-0 M Sundowns', 'But ! PSG 2-0 M Sundowns', 'Terminé : PSG 2-0 M Sundowns']);
});

test('cause du 16/12 : PSG favori SEUL (comps de sa fiche : championnat + coupes d\'Europe) est relevé en Coupe intercontinentale, même avec un abonnement D1 ancien', async () => {
  const regles = { version: 2, regles: [{ type: 'equipe', id: 'espn-160', comps: ['fl1', 'ucl'], niveau: 'detail', evenements: EV }] };
  assert.ok(competitionsAbonnees(validerReglages(regles).reglages).includes('ci'));
  // abonnements_comp tel qu'écrit AVANT le correctif (sans `ci`) : les compétitions sont dérivées des réglages à chaque lecture
  const w = monde(regles, { comps: ['fl1', 'ucl'] });
  const abonnes = await lireAbonnes(w.db, analyserReglages);
  assert.ok(abonnes.has('ci') && abonnes.has('cdmc') && abonnes.has('lib'));
  await matchComplet(w);
  assert.equal(seuls(w, /^But/).length, 2); assert.equal(seuls(w, /^Terminé/).length, 1);
});

test('« Clubs français à l\'international » : toutes les compétitions de clubs viennent d\'une liste unique (famille « clubs »)', () => {
  assert.ok(CLUBS_INTERNATIONAUX.includes('ci') && CLUBS_INTERNATIONAUX.includes('cdmc') && ['ucl', 'uel', 'uecl'].every((k) => CLUBS_INTERNATIONAUX.includes(k)));
  assert.ok(CLUBS_INTERNATIONAUX.every((k) => SLUG_ESPN[k] && !SELECTIONS.has(k)), 'compétitions relevées chez ESPN, aucune sélection');
  const f = validerReglages({ version: 2, regles: [{ type: 'francais_continental', niveau: 'detail' }] }).reglages;
  assert.deepEqual(competitionsAbonnees(f), [...CLUBS_INTERNATIONAUX].sort());
  const ref = referenceVide(); ref.francais.add('160');
  const psg = { id: '160', abbr: 'PSG' }, autre = { id: '999', abbr: 'XXX' };
  for (const k of CLUBS_INTERNATIONAUX) {
    assert.equal(evaluerMatch(f, k, { dom: psg, ext: autre }, ref).niveau, 'detail', k);
    assert.equal(evaluerMatch(f, k, { dom: autre, ext: autre }, ref).niveau, 'aucune', k);
  }
  assert.equal(evaluerMatch(f, 'fl1', { dom: psg, ext: autre }, ref).niveau, 'aucune', 'championnat : pas concerné');
  assert.equal(evaluerMatch(f, 'cdm', { dom: psg, ext: autre }, ref).niveau, 'aucune');
});

test('« Équipe de France (toutes compétitions) » : toutes les compétitions de sélections ; événements détaillés ; jamais un club', () => {
  const g = validerReglages({ version: 2, regles: [{ type: 'equipe_france', niveau: 'detail', evenements: ['but', 'carton_rouge'] }] }).reglages;
  assert.deepEqual(competitionsAbonnees(g), [...SELECTIONS_INTERNATIONALES].sort());
  assert.ok(['cdm', 'euro', 'ldn'].every((k) => SELECTIONS_INTERNATIONALES.includes(k)));
  const ref = referenceVide();
  const fra = { id: '478', abbr: 'FRA' }, tur = { id: '465', abbr: 'TUR' };
  for (const k of SELECTIONS_INTERNATIONALES) {
    const ev = evaluerMatch(g, k, { dom: fra, ext: tur }, ref);
    assert.equal(ev.niveau, 'detail', k); assert.deepEqual([...ev.evenements].sort(), ['but', 'carton_rouge']);
    assert.equal(evaluerMatch(g, k, { dom: tur, ext: tur }, ref).niveau, 'aucune', k);
  }
  assert.equal(evaluerMatch(g, 'ucl', { dom: fra, ext: tur }, ref).niveau, 'aucune');
});

test('équipe de France : buts et fin en Ligue des nations (cycle complet)', async () => {
  // même tableau réel que ci-dessus, relu comme un match de la Ligue des nations opposant la France à une autre sélection
  const regles = { version: 2, regles: [{ type: 'equipe_france', niveau: 'detail', evenements: EV }] };
  const sb = fixture('scoreboard_ci_20261216.json');
  const e = sb.events[0].competitions[0].competitors;
  e[0].team = { ...e[0].team, id: '478', abbreviation: 'FRA' };
  for (const d of sb.events[0].competitions[0].details) if (d.team && d.team.id === '160') d.team.id = '478';
  const w2 = monde(regles, { comps: ['ldn'], slug: 'uefa.nations', tableau: sb });
  await matchComplet(w2);
  assert.equal(seuls(w2, /^But/).length, 2); assert.equal(seuls(w2, /^Terminé/).length, 1);
});

test('migration : v1 « clubs français » = règles clubs français + équipe de France ; document v1 déjà stocké relu sans renvoi', async () => {
  const v = validerReglages({ version: 1, francais_continental: true, evenements: { but: true, fin: true } });
  assert.ok(v.ok && v.migre);
  assert.deepEqual(v.reglages.regles.map((r) => r.type), ['francais_continental', 'equipe_france']);
  const comps = competitionsAbonnees(v.reglages);
  assert.ok(['ci', 'cdmc', 'ucl', 'cdm', 'euro', 'ldn'].every((k) => comps.includes(k)));
});
