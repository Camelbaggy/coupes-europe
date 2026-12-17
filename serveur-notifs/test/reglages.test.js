import test from 'node:test';
import assert from 'node:assert/strict';
import { CLUBS_INTERNATIONAUX, SELECTIONS_INTERNATIONALES } from '../src/slugs.js';
import { validerReglages, competitionsAbonnees, reglagesParDefaut, sansCible, niveauxParCompetition, TAILLE_MAX } from '../src/reglages.js';

test('un document v2 complet est validé et mis sous forme canonique', () => {
  const v = validerReglages({ version: 2, regles: [
    { type: 'equipe', id: 'espn-166', comps: ['liga', 'liga', 'ucl'], niveau: 'detail', evenements: ['fin', 'but'] },
    { type: 'joueur', id: 'espn-231828', niveau: 'detail' },
    { type: 'competition', comp: 'ucl', niveau: 'resume' }, { type: 'competition', comp: 'uel', phase: 'finale', niveau: 'score_final' },
    { type: 'francais_continental', niveau: 'detail' }, { type: 'equipe_france', niveau: 'aucune' }, { type: 'equipe', id: 'FRA', niveau: 'resume' }],
    silence: { debut: '23:00', fin: '07:00' } });
  assert.equal(v.ok, true, JSON.stringify(v));
  const [eq, jo, ucl, uel, fr, fra] = v.reglages.regles;
  assert.deepEqual(eq, { type: 'equipe', id: 'espn-166', comps: ['liga', 'ucl'], niveau: 'detail', evenements: ['but', 'fin'] });   // dédoublonné, ordre canonique
  assert.deepEqual(jo.evenements, ['but']);                                   // défaut d'un joueur
  assert.deepEqual(ucl, { type: 'competition', comp: 'ucl', phase: 'toutes', niveau: 'resume' });   // pas d'événements hors « detail »
  assert.equal(uel.phase, 'finale');
  assert.deepEqual(fr.evenements, ['but', 'fin']);                            // défaut d'une règle détaillée
  assert.equal(fra.evenements, undefined);
  assert.deepEqual(v.reglages.silence, { debut: '23:00', fin: '07:00' });
});

test('refus v2 : version, champs inconnus, niveaux, événements, doublons, silence', () => {
  const R = (...regles) => ({ version: 2, regles });
  const cas = [
    [{ version: 3 }, /version/], [{ version: 2, foo: 1 }, /champ inconnu/], [{ version: 2, regles: 'x' }, /tableau/], [R('x'), /objet attendu/],
    [R({ type: 'ligue', niveau: 'detail' }), /type inconnu/], [R({ type: 'competition', comp: 'zzz', niveau: 'detail' }), /compétition inconnue/],
    [R({ type: 'competition', comp: 'ucl' }), /niveau/], [R({ type: 'competition', comp: 'ucl', niveau: 'tout' }), /niveau/],
    [R({ type: 'competition', comp: 'ucl', niveau: 'resume', phase: 'demi' }), /phase/], [R({ type: 'competition', comp: 'ucl', niveau: 'resume', x: 1 }), /champ inconnu/],
    [R({ type: 'competition', comp: 'ucl', niveau: 'resume', evenements: ['but'] }), /réservé au niveau/], [R({ type: 'competition', comp: 'ucl', niveau: 'detail', evenements: ['penalty'] }), /événement inconnu/],
    [R({ type: 'equipe', id: 'Lille', niveau: 'detail' }), /identifiant invalide/], [R({ type: 'joueur', id: 'FRA', niveau: 'detail' }), /identifiant invalide/],
    [R({ type: 'joueur', id: 'espn-1', niveau: 'resume' }), /un joueur est/], [R({ type: 'joueur', id: 'espn-1', niveau: 'detail', evenements: ['fin'] }), /pour un joueur/],
    [R({ type: 'equipe', id: 'espn-1', niveau: 'detail', comps: ['zzz'] }), /compétition inconnue/],
    [R({ type: 'competition', comp: 'ucl', niveau: 'resume' }, { type: 'competition', comp: 'ucl', phase: 'finale', niveau: 'detail' }), /en double/],
    [{ version: 2, silence: { debut: '25:00', fin: '07:00' } }, /HH:MM/], [{ version: 2, silence: { debut: '07:00', fin: '07:00' } }, /identiques/], [[], /objet/], [null, /objet/],
  ];
  for (const [doc, motif] of cas) { const v = validerReglages(doc); assert.equal(v.ok, false, JSON.stringify(doc)); assert.match(v.erreurs.join(' | '), motif); }
});

test('migration v1 -> v2 : mêmes cibles, même niveau, option française en deux règles', () => {
  const v = validerReglages({ version: 1, competitions: ['ucl', 'fl1'], equipes: ['espn-166', { id: '50124', comps: ['liga', 'ucl'] }, 'FRA'], joueurs: [{ id: 'espn-231828' }],
    francais_continental: true, evenements: { but: true, rappel: true }, resultat_seulement: false, silence: { debut: '23:00', fin: '07:00' } });
  assert.equal(v.ok, true, JSON.stringify(v)); assert.equal(v.migre, true); assert.equal(v.reglages.version, 2);
  const ev = ['but', 'fin', 'rappel'];
  assert.deepEqual(v.reglages.regles, [
    { type: 'competition', comp: 'ucl', phase: 'toutes', niveau: 'detail', evenements: ev }, { type: 'competition', comp: 'fl1', phase: 'toutes', niveau: 'detail', evenements: ev },
    { type: 'equipe', id: 'espn-166', comps: [], niveau: 'detail', evenements: ev }, { type: 'equipe', id: '50124', comps: ['liga', 'ucl'], niveau: 'detail', evenements: ev },
    { type: 'equipe', id: 'FRA', comps: [], niveau: 'detail', evenements: ev },
    { type: 'joueur', id: 'espn-231828', comps: [], niveau: 'detail', evenements: ['but'] },
    { type: 'francais_continental', niveau: 'detail', evenements: ev }, { type: 'equipe_france', niveau: 'detail', evenements: ev }]);
  assert.deepEqual(v.reglages.silence, { debut: '23:00', fin: '07:00' });
  // « résultat seulement » = score final ; un joueur n'y notifie rien ; tout décoché = aucune
  const rs = validerReglages({ version: 1, competitions: ['ucl'], joueurs: ['espn-1'], resultat_seulement: true, evenements: { but: true } }).reglages.regles;
  assert.deepEqual(rs.map((x) => x.niveau), ['score_final', 'aucune']);
  const rien = validerReglages({ version: 1, competitions: ['ucl'], evenements: { but: false, fin: false } }).reglages.regles;
  assert.equal(rien[0].niveau, 'aucune');
  // les refus de la version 1 restent des refus
  for (const [doc, motif] of [[{ version: 1, foo: 1 }, /champ inconnu/], [{ version: 1, competitions: ['zzz'] }, /compétition inconnue/], [{ version: 1, equipes: ['Lille'] }, /identifiant invalide/], [{ version: 1, evenements: { but: 'oui' } }, /booléen/]]) {
    const r = validerReglages(doc); assert.equal(r.ok, false); assert.match(r.erreurs.join(' | '), motif);
  }
  assert.deepEqual(validerReglages({ version: 1 }).reglages, { version: 2, regles: [], silence: null });
});

test('tailles bornées', () => {
  const eq = (n) => Array.from({ length: n }, (_, i) => ({ type: 'equipe', id: `espn-${i + 1}`, niveau: 'resume' }));
  assert.equal(validerReglages({ version: 2, regles: eq(101) }).ok, false);
  assert.equal(validerReglages({ version: 2, regles: eq(100) }).ok, true);
  assert.equal(validerReglages({ version: 2, regles: [{ type: 'equipe', id: 'espn-1', comps: Array(13).fill('ucl'), niveau: 'detail' }] }).ok, false);
  const joueurs = Array.from({ length: 200 }, (_, i) => ({ type: 'joueur', id: `espn-${i + 1}`, comps: ['ucl', 'uel', 'uecl', 'fl1', 'pl', 'liga', 'sa', 'bl', 'por', 'ned', 'bel', 'tur'], niveau: 'detail', evenements: ['but', 'carton_rouge'] }));
  const gros = JSON.stringify({ version: 2, regles: [...eq(100), ...joueurs] });
  assert.ok(gros.length < TAILLE_MAX, `${gros.length} octets pour le maximum de règles`);
});

test('compétitions à relever : règles actives, défaut des équipes, règles françaises ; niveau le plus détaillé par compétition', () => {
  const r = validerReglages({ version: 2, regles: [{ type: 'competition', comp: 'fl1', niveau: 'resume' }, { type: 'equipe', id: 'espn-166', niveau: 'detail' },
    { type: 'equipe', id: 'espn-86', comps: ['liga', 'fl1'], niveau: 'score_final' }, { type: 'joueur', id: 'espn-1', comps: ['pl'], niveau: 'detail' }, { type: 'competition', comp: 'bl', niveau: 'aucune' }] }).reglages;
  assert.deepEqual(competitionsAbonnees(r), ['fl1', 'liga', 'pl', ...CLUBS_INTERNATIONAUX].sort());   // les équipes et le joueur suivis le sont dans toutes les compétitions internationales de clubs
  const n = niveauxParCompetition(r);
  assert.equal(n.get('fl1'), 'score_final'); assert.equal(n.get('ucl'), 'detail'); assert.equal(n.get('liga'), 'score_final'); assert.equal(n.has('bl'), false);
  const f = validerReglages({ version: 2, regles: [{ type: 'francais_continental', niveau: 'resume' }] }).reglages;
  assert.deepEqual(competitionsAbonnees(f), [...CLUBS_INTERNATIONAUX].sort());
  const ef = validerReglages({ version: 2, regles: [{ type: 'equipe_france', niveau: 'resume' }] }).reglages;
  assert.deepEqual(competitionsAbonnees(ef), [...SELECTIONS_INTERNATIONALES].sort());
  assert.deepEqual(competitionsAbonnees(reglagesParDefaut()), []);
  assert.equal(sansCible(reglagesParDefaut()), true);
  assert.equal(sansCible(validerReglages({ version: 2, regles: [{ type: 'competition', comp: 'ucl', niveau: 'aucune' }] }).reglages), true);
});
