import test from 'node:test';
import assert from 'node:assert/strict';
import { comparer, prochainReleve, identique, DELAI_BUT_SANS_DETAIL } from '../src/suivi.js';
import { lireTableau } from '../src/espn.js';
import { fixture, clone } from './aide/outils.js';

const T0 = Date.parse('2026-12-09T20:00:00Z');
const MIN = 60_000;
const base = () => lireTableau(fixture('scoreboard_ucl_20261209.json')).find((m) => m.id === '401915368');   // Inter à Dortmund, 2-1
const vue = (m, statut, nbButs, nom = 'STATUS_FIRST_HALF') => {
  const x = clone(m); x.statut = statut; x.nom_statut = nom; x.buts = x.buts.slice(0, nbButs);
  x.dom.score = x.buts.filter((b) => b.cote === 'dom').length; x.ext.score = x.buts.filter((b) => b.cote === 'ext').length; return x;
};
const types = (r) => r.evenements.map((e) => e.type);

test('match déjà fini au premier relevé : aucune notification', () => {
  const r = comparer(null, base(), T0 + 5 * 3600_000);
  assert.deepEqual(r.evenements, []);
  assert.ok(r.etat.notifies.includes('fin') && r.etat.notifies.includes('ko'));
  assert.equal(r.etat.buts.length, 3);
  // relevés suivants : toujours rien
  assert.deepEqual(comparer({ ...r.etat }, base(), T0 + 5 * 3600_000 + MIN).evenements, []);
});

test('match en cours vu pour la première fois : état enregistré sans notification, la suite est notifiée', () => {
  const m1 = vue(base(), 'in', 1);
  const r1 = comparer(null, m1, T0 + 50 * MIN);
  assert.deepEqual(r1.evenements, []);
  const r2 = comparer(r1.etat, vue(base(), 'in', 2), T0 + 51 * MIN);
  assert.deepEqual(types(r2), ['but']);
  assert.equal(r2.evenements[0].but.joueur, 'Serhou Guirassy');
  assert.equal(r2.evenements[0].but.penalty, true);
  assert.deepEqual(r2.evenements[0].but.apres, [1, 1]);
});

test('cycle complet : rappel, coup d\'envoi, buts, mi-temps, fin ; jamais deux fois le même événement', () => {
  const pre = vue(base(), 'pre', 0, 'STATUS_SCHEDULED');
  const dejaTout = [];
  let etat = null;
  const pas = (m, t) => { const r = comparer(etat, m, t); etat = r.etat; dejaTout.push(...types(r)); return r; };
  pas(pre, T0 - 40 * MIN);                       // trop tôt pour le rappel
  assert.deepEqual(dejaTout, []);
  pas(pre, T0 - 14 * MIN); pas(pre, T0 - 13 * MIN);   // un seul rappel
  pas(vue(base(), 'in', 0), T0 + MIN); pas(vue(base(), 'in', 0), T0 + 2 * MIN);
  pas(vue(base(), 'in', 1), T0 + 45 * MIN); pas(vue(base(), 'in', 1), T0 + 46 * MIN);
  pas(vue(base(), 'in', 1, 'STATUS_HALFTIME'), T0 + 48 * MIN); pas(vue(base(), 'in', 1, 'STATUS_HALFTIME'), T0 + 49 * MIN);
  pas(vue(base(), 'in', 3), T0 + 100 * MIN);
  pas(base(), T0 + 110 * MIN); pas(base(), T0 + 111 * MIN);
  assert.deepEqual(dejaTout, ['rappel', 'ko', 'but', 'mt', 'but', 'but', 'fin']);
});

test('un but republié par ESPN ou une série de relevés identiques ne renvoie rien', () => {
  const m = vue(base(), 'in', 2);
  const r1 = comparer(comparer(null, vue(base(), 'pre', 0, 'STATUS_SCHEDULED'), T0 - 5 * MIN).etat, m, T0 + 30 * MIN);
  assert.equal(r1.evenements.filter((e) => e.type === 'but').length, 2);
  const r2 = comparer(r1.etat, clone(m), T0 + 31 * MIN);
  assert.deepEqual(r2.evenements, []);
  assert.equal(identique(r1.etat, r2.etat), true);   // rien à réécrire dans D1
});

test('but sans détail : annoncé sans buteur après le délai, détail ensuite absorbé', () => {
  const pre = comparer(null, vue(base(), 'pre', 0, 'STATUS_SCHEDULED'), T0 - 5 * MIN).etat;
  const sansDetail = vue(base(), 'in', 1); sansDetail.buts = []; sansDetail.ext.score = 1;
  let r = comparer(pre, sansDetail, T0 + 10 * MIN);
  assert.deepEqual(types(r), ['ko']); assert.equal(r.etat.attente_depuis, T0 + 10 * MIN);
  r = comparer(r.etat, sansDetail, T0 + 10 * MIN + 30_000); assert.deepEqual(types(r), []);
  r = comparer(r.etat, sansDetail, T0 + 10 * MIN + DELAI_BUT_SANS_DETAIL);
  assert.deepEqual(types(r), ['but_gen']); assert.equal(r.evenements[0].cote, 'ext'); assert.equal(r.etat.buts_generiques, 1);
  // le détail du même but arrive : pas de nouvel envoi
  r = comparer(r.etat, vue(base(), 'in', 1), T0 + 13 * MIN);
  assert.deepEqual(types(r), []); assert.equal(r.etat.buts_generiques, 0); assert.equal(r.etat.buts.length, 1);
  // un nouveau but est bien annoncé
  r = comparer(r.etat, vue(base(), 'in', 2), T0 + 40 * MIN);
  assert.deepEqual(types(r), ['but']);
});

test('carton rouge : une seule fois', () => {
  const m = vue(base(), 'in', 0); m.rouges = [{ cle: 'r:3000:42', minute: "50'", equipe: '124', joueur_id: '42', joueur: 'X', sec: 3000 }];
  const e0 = comparer(null, vue(base(), 'pre', 0, 'STATUS_SCHEDULED'), T0 - 3 * MIN).etat;
  const r1 = comparer(e0, m, T0 + 51 * MIN); assert.deepEqual(types(r1), ['ko', 'rouge']);
  assert.deepEqual(types(comparer(r1.etat, m, T0 + 52 * MIN)), []);
});

test('match terminé depuis plus de 4 h découvert après une panne : silence', () => {
  const e0 = comparer(null, vue(base(), 'pre', 0, 'STATUS_SCHEDULED'), T0 - 60 * MIN).etat;
  const r = comparer(e0, base(), T0 + 6 * 3600_000);
  assert.deepEqual(r.evenements, []);
  assert.ok(r.etat.notifies.includes('fin'));
});

test('match reporté / annulé : rien', () => {
  const m = vue(base(), 'annule', 0); m.statut = 'annule';
  assert.deepEqual(comparer(null, m, T0).evenements, []);
});

test('cadence de relevé', () => {
  const m = (statut, debut) => ({ statut, debut });
  assert.deepEqual(prochainReleve([m('in', T0 - 30 * MIN)], T0), { prochain: T0 + MIN, direct: true });
  assert.equal(prochainReleve([m('pre', T0 + 5 * 3600_000)], T0).prochain, T0 + 30 * MIN);                  // loin du coup d'envoi : toutes les 30 min
  assert.equal(prochainReleve([m('pre', T0 + 100 * MIN)], T0).prochain, T0 + 10 * MIN);                    // entrée dans la fenêtre des 90 min
  assert.equal(prochainReleve([m('pre', T0 + 80 * MIN)], T0).prochain, T0 + 5 * MIN);                       // fenêtre des compositions
  assert.equal(prochainReleve([m('pre', T0 + 17 * MIN)], T0).prochain, T0 + 3 * MIN + 1);                  // juste avant le rappel
  assert.equal(prochainReleve([m('pre', T0 + 30_000)], T0).direct, true);
  assert.equal(prochainReleve([], T0).prochain, T0 + 60 * MIN);
  assert.equal(prochainReleve([m('post', T0 - 3 * 3600_000)], T0).prochain, T0 + 30 * MIN);
});
