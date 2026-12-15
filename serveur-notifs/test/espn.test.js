import test from 'node:test';
import assert from 'node:assert/strict';
import { lireTableau, statutDe, resoudreCotes, compositionsPubliees } from '../src/espn.js';
import { fixture } from './aide/outils.js';

test('statuts ESPN', () => {
  assert.equal(statutDe({ name: 'STATUS_FULL_TIME', state: 'post', completed: true }), 'post');
  assert.equal(statutDe({ name: 'STATUS_POSTPONED', state: 'post', completed: false }), 'annule');
  assert.equal(statutDe({ name: 'STATUS_SCHEDULED', state: 'pre' }), 'pre');
  assert.equal(statutDe({ name: 'STATUS_FIRST_HALF', state: 'in' }), 'in');
  assert.equal(statutDe({ name: 'STATUS_FINAL_PEN', state: 'post', completed: true }), 'post');
  assert.equal(statutDe(null), 'annule');
});

test('tableau réel du 09/12/2026 : buts, côtés et scores après chaque but', () => {
  const ms = lireTableau(fixture('scoreboard_ucl_20261209.json'));
  assert.equal(ms.length, 4);
  const ars = ms.find((m) => m.id === '401915367');
  assert.equal(ars.dom.nom, 'Arsenal'); assert.deepEqual([ars.dom.score, ars.ext.score], [2, 4]);
  assert.equal(ars.buts.length, 6);
  assert.deepEqual(ars.buts.map((b) => b.cote), ['ext', 'ext', 'dom', 'ext', 'dom', 'ext']);
  assert.deepEqual(ars.buts.at(-1).apres, [2, 4]);
  const dor = ms.find((m) => m.id === '401915368');
  assert.equal(dor.buts.find((b) => b.penalty).minute, "63'");
  assert.equal(dor.buts[0].cote, 'ext');
  const lens = ms.find((m) => m.id === '401915370');
  assert.equal(lens.statut, 'post'); assert.equal(lens.ext.abbr, 'BODO');
});

test('but contre son camp : côté déduit du score quand il est sans ambiguïté', () => {
  const buts = [{ equipe: 'B', csc: true }, { equipe: 'A', csc: false }];
  resoudreCotes(buts, 1, 1, 'A', 'B');   // A a un but normal, il reste 1 but à répartir : pour B
  assert.deepEqual(buts.map((b) => b.cote), ['ext', 'dom']);
  const amb = [{ equipe: 'A', csc: true }, { equipe: 'B', csc: true }];
  resoudreCotes(amb, 1, 1, 'A', 'B');
  assert.deepEqual(amb.map((b) => b.cote), [null, null]);
  assert.equal(amb[0].apres, null);
});

test('compositions : deux onze de départ requis', () => {
  assert.equal(compositionsPubliees(fixture('resume_compositions.json')), true);
  assert.equal(compositionsPubliees({ rosters: [{ roster: [] }, { roster: [] }] }), false);
  assert.equal(compositionsPubliees({}), false);
});
