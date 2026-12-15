import test from 'node:test';
import assert from 'node:assert/strict';
import { validerReglages, competitionsAbonnees, reglagesParDefaut, sansCible } from '../src/reglages.js';

test('un document complet est validé et mis sous forme canonique', () => {
  const v = validerReglages({ version: 1, competitions: ['ucl', 'ucl', 'fl1'], equipes: ['espn-166', { id: '50124', comps: ['liga', 'ucl'] }, 'FRA'], joueurs: [{ id: 'espn-231828' }],
    francais_continental: true, evenements: { but: true, rappel: true }, resultat_seulement: false, silence: { debut: '23:00', fin: '07:00' } });
  assert.equal(v.ok, true);
  assert.deepEqual(v.reglages.competitions, ['ucl', 'fl1']);
  assert.deepEqual(v.reglages.equipes[1], { id: '50124', comps: ['liga', 'ucl'] });
  assert.equal(v.reglages.evenements.rappel, true);
  assert.equal(v.reglages.evenements.fin, true);   // valeur par défaut conservée
});

test('refus : version, champs inconnus, types, compétition inconnue, identifiants, silence', () => {
  const cas = [
    [{ version: 2 }, /version/], [{ version: 1, foo: 1 }, /champ inconnu/], [{ version: 1, competitions: 'ucl' }, /tableau/],
    [{ version: 1, competitions: ['zzz'] }, /compétition inconnue/], [{ version: 1, equipes: ['Lille'] }, /identifiant invalide/],
    [{ version: 1, equipes: [{ id: 'espn-1', x: 1 }] }, /champ inconnu/], [{ version: 1, joueurs: ['FRA'] }, /identifiant invalide/],
    [{ version: 1, evenements: { but: 'oui' } }, /booléen/], [{ version: 1, evenements: { penalty: true } }, /champ inconnu/],
    [{ version: 1, francais_continental: 1 }, /booléen/], [{ version: 1, silence: { debut: '25:00', fin: '07:00' } }, /HH:MM/],
    [{ version: 1, silence: { debut: '07:00', fin: '07:00' } }, /identiques/], [[], /objet/], [null, /objet/],
  ];
  for (const [doc, motif] of cas) { const v = validerReglages(doc); assert.equal(v.ok, false, JSON.stringify(doc)); assert.match(v.erreurs.join(' | '), motif); }
});

test('tailles bornées', () => {
  const trop = Array.from({ length: 101 }, (_, i) => `espn-${i + 1}`);
  assert.equal(validerReglages({ version: 1, equipes: trop }).ok, false);
  assert.equal(validerReglages({ version: 1, equipes: trop.slice(0, 100) }).ok, true);
  assert.equal(validerReglages({ version: 1, equipes: [{ id: 'espn-1', comps: Array(13).fill('ucl') }] }).ok, false);
});

test('compétitions à relever : cibles, indications, défaut des équipes, option française', () => {
  const r = validerReglages({ version: 1, competitions: ['fl1'], equipes: ['espn-166', { id: 'espn-86', comps: ['liga'] }], joueurs: [{ id: 'espn-1', comps: ['pl'] }] }).reglages;
  assert.deepEqual(competitionsAbonnees(r), ['fl1', 'liga', 'pl', 'uecl', 'ucl', 'uel'].sort());
  const f = validerReglages({ version: 1, francais_continental: true }).reglages;
  assert.deepEqual(competitionsAbonnees(f), ['cdm', 'cdmc', 'ci', 'euro', 'ldn', 'ucl', 'uecl', 'uel']);
  assert.deepEqual(competitionsAbonnees(reglagesParDefaut()), []);
  assert.equal(sansCible(reglagesParDefaut()), true);
});
