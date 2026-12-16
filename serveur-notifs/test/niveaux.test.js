import test from 'node:test';
import assert from 'node:assert/strict';
import { decider, evaluerMatch, referenceVide } from '../src/decision.js';
import { validerReglages } from '../src/reglages.js';
import { composerResume } from '../src/messages.js';
import { lireAgenda, appliquerAgenda } from '../src/agenda.js';
import { prochainReleve } from '../src/suivi.js';
import { resumeAEnvoyer, pasReleve } from '../src/cron.js';
import { phaseDeSlug } from '../src/espn.js';

const R = (...regles) => { const v = validerReglages({ version: 2, regles }); assert.ok(v.ok, JSON.stringify(v)); return v.reglages; };
const ref = referenceVide(); ref.francais.add('166');
const lille = { id: '166', abbr: 'LILL' }, stuttgart = { id: '134', abbr: 'VFB' }, atm = { id: '1068', abbr: 'ATM' };
const fra = { id: '478', abbr: 'FRA' };
const fin = { type: 'fin' }, but = { type: 'but', but: { joueur_id: '9', csc: false } }, ko = { type: 'ko' };
const LDC_RESUME = { type: 'competition', comp: 'ucl', niveau: 'resume' };
const FR_DETAIL = { type: 'francais_continental', niveau: 'detail', evenements: ['but', 'fin'] };

test('priorité : « LDC en résumé » + « clubs français en détail » = la LDC hors équipes françaises en résumé', () => {
  const r = R(LDC_RESUME, FR_DETAIL);
  const horsFr = { dom: stuttgart, ext: atm }, avecFr = { dom: stuttgart, ext: lille };
  assert.equal(evaluerMatch(r, 'ucl', horsFr, ref).niveau, 'resume');
  assert.equal(evaluerMatch(r, 'ucl', avecFr, ref).niveau, 'detail');
  assert.equal(decider(r, 'ucl', horsFr, fin, ref, 600), 'resume');      // retenu pour le résumé
  assert.equal(decider(r, 'ucl', horsFr, but, ref, 600), null);          // jamais de but pour un match en résumé
  assert.equal(decider(r, 'ucl', avecFr, fin, ref, 600), 'envoyer');     // détaillé : notifié, donc PAS dans le résumé
  assert.equal(decider(r, 'ucl', avecFr, but, ref, 600), 'envoyer');
  assert.equal(decider(r, 'ucl', avecFr, ko, ref, 600), null);           // coup d'envoi non coché
});

test('match détaillé sans « fin » coché : ni notification de fin ni résumé (le niveau supérieur l\'emporte)', () => {
  const r = R(LDC_RESUME, { type: 'equipe', id: 'espn-166', comps: ['ucl'], niveau: 'detail', evenements: ['but'] });
  const m = { dom: stuttgart, ext: lille };
  assert.equal(decider(r, 'ucl', m, fin, ref, 600), null);
  assert.equal(decider(r, 'ucl', m, but, ref, 600), 'envoyer');
});

test('score final : une notification à la fin ; union des événements entre règles', () => {
  const r = R({ type: 'competition', comp: 'ucl', niveau: 'score_final' }, { type: 'equipe', id: 'espn-166', niveau: 'detail', evenements: ['but', 'mi_temps'] });
  const m = { dom: stuttgart, ext: lille };
  assert.deepEqual([...evaluerMatch(r, 'ucl', m, ref).evenements].sort(), ['but', 'fin', 'mi_temps']);
  assert.equal(decider(r, 'ucl', m, fin, ref, 600), 'envoyer'); assert.equal(decider(r, 'ucl', m, { type: 'mt' }, ref, 600), 'envoyer');
  const autre = { dom: stuttgart, ext: atm };
  assert.equal(decider(r, 'ucl', autre, fin, ref, 600), 'envoyer'); assert.equal(decider(r, 'ucl', autre, but, ref, 600), null);
});

test('niveau « aucune » : sans effet ; règle plus détaillée mais « aucune » n\'écrase pas un résumé', () => {
  const r = R(LDC_RESUME, { type: 'equipe', id: 'espn-166', niveau: 'aucune' });
  assert.equal(decider(r, 'ucl', { dom: stuttgart, ext: lille }, fin, ref, 600), 'resume');
});

test('phase finale : seulement les matchs « knockout » ; phase inconnue = jamais', () => {
  const r = R({ type: 'competition', comp: 'uel', phase: 'finale', niveau: 'resume' });
  const base = { dom: stuttgart, ext: atm };
  assert.equal(decider(r, 'uel', { ...base, phase: 'knockout' }, fin, ref, 600), 'resume');
  assert.equal(decider(r, 'uel', { ...base, phase: 'league' }, fin, ref, 600), null);
  assert.equal(decider(r, 'uel', { ...base, phase: 'qualifying' }, fin, ref, 600), null);
  assert.equal(decider(r, 'uel', base, fin, ref, 600), null);
  assert.equal(phaseDeSlug('round-of-16'), 'knockout'); assert.equal(phaseDeSlug('league-phase'), null); assert.equal(phaseDeSlug(undefined), null);
});

test('clubs français et équipe de France : liste publiée ou preuve de l\'agenda (fr / sel), jamais par le nom', () => {
  const r = R({ type: 'francais_continental', niveau: 'resume' }, { type: 'equipe_france', niveau: 'detail', evenements: ['fin'] });
  const vide = referenceVide();
  assert.equal(evaluerMatch(r, 'ucl', { dom: { id: '999', abbr: 'XXX' }, ext: atm }, vide).niveau, 'aucune');
  assert.equal(evaluerMatch(r, 'ucl', { dom: { id: '999', abbr: 'XXX', fr: true }, ext: atm }, vide).niveau, 'resume');       // preuve de l'agenda
  assert.equal(evaluerMatch(r, 'ucl', { dom: { id: '999', abbr: 'XXX', fr: true, sel: true }, ext: atm }, vide).niveau, 'aucune');
  assert.equal(evaluerMatch(r, 'euro', { dom: fra, ext: stuttgart }, vide).niveau, 'detail');
  assert.equal(evaluerMatch(r, 'euro', { dom: { id: '1', abbr: 'XXX', fr: true, sel: true }, ext: stuttgart }, vide).niveau, 'detail');
  assert.equal(evaluerMatch(r, 'euro', { dom: { id: '1', abbr: 'ESP' }, ext: stuttgart }, vide).niveau, 'aucune');
  assert.equal(evaluerMatch(r, 'fl1', { dom: lille, ext: atm }, ref).niveau, 'aucune');   // un championnat est hors option
});

test('heures de silence : détail supprimé, résumé retenu', () => {
  const r = { ...R(LDC_RESUME, FR_DETAIL), silence: { debut: '23:00', fin: '07:00' } };
  assert.equal(decider(r, 'ucl', { dom: stuttgart, ext: lille }, fin, ref, 23 * 60 + 30), null);
  assert.equal(decider(r, 'ucl', { dom: stuttgart, ext: atm }, fin, ref, 23 * 60 + 30), 'resume');
});

test('agenda v2 : phase et drapeaux lus par identifiant d\'événement ; v1 ou illisible : rien', () => {
  const t = Date.parse('2026-12-09T20:00:00Z');
  const ag = { version: 2, matchs: [
    { k: 'ucl', e: '401', d: '2026-12-09T20:00Z', st: 'knockout', h: { fr: true, sel: false }, a: { fr: false } },
    { k: 'ucl', e: '402', d: '2026-12-09T20:00Z', st: 'bizarre', h: {}, a: {} },                       // rien d'exploitable : ignoré
    { k: 'ucl', d: '2026-12-09T20:00Z', st: 'knockout' },                                                 // sans id d'événement : ignoré
    { k: 'zzz', e: '9', d: '2026-12-09T20:00Z', st: 'knockout' }, { k: 'ucl', e: '403', d: '2026-11-01T20:00Z', st: 'knockout' }] };   // compétition inconnue, trop ancien
  const m = lireAgenda(ag, t);
  assert.deepEqual(Object.keys(m), ['ucl:401']);
  const obs = { id: '401', dom: { id: '1' }, ext: { id: '2' }, phase: null };
  appliquerAgenda(obs, 'ucl', m);
  assert.equal(obs.phase, 'knockout'); assert.equal(obs.dom.fr, true); assert.equal(obs.dom.sel, false); assert.equal(obs.ext.fr, false); assert.equal(obs.ext.sel, undefined);
  assert.deepEqual(lireAgenda({ version: 1, matchs: [{ k: 'ucl', e: '401', d: '2026-12-09T20:00Z', h: { n: 'A' }, a: { n: 'B' } }] }, t), {});
  assert.deepEqual(lireAgenda(null, t), {});
});

test('cadence de relevé : 1 min en détail, 2 min en score final, 5 min en résumé seul', () => {
  const T = Date.parse('2026-12-09T20:30:00Z');
  const enCours = [{ statut: 'in', debut: T - 30 * 60_000 }];
  assert.equal(prochainReleve(enCours, T, 1).prochain, T + 60_000);
  assert.equal(prochainReleve(enCours, T, 2).prochain, T + 2 * 60_000);
  assert.equal(prochainReleve(enCours, T, 5).prochain, T + 5 * 60_000);
  const dev = (niv) => ({ niveaux: new Map([['ucl', niv]]) });
  assert.equal(pasReleve([dev('resume')], 'ucl'), 5); assert.equal(pasReleve([dev('resume'), dev('score_final')], 'ucl'), 2); assert.equal(pasReleve([dev('resume'), dev('detail')], 'ucl'), 1);
  // à venir : pas de rappel (15 min) inutile pour un résumé, mais un relevé à l'heure du coup d'envoi
  const pre = [{ statut: 'pre', debut: T + 10 * 60_000 }];
  assert.equal(prochainReleve(pre, T, 5).prochain, T + 5 * 60_000);
  assert.equal(prochainReleve(pre, T, 1).prochain, T + 5 * 60_000);
});

test('résumé : texte groupé, nombre par compétition, scores, lien', () => {
  const l = (comp, d, e, sd, se, fin_le, extra = {}) => ({ comp, dom_nom: d, ext_nom: e, score_dom: sd, score_ext: se, tab_dom: null, tab_ext: null, fin_le, ...extra });
  const lignes = [...Array.from({ length: 3 }, (_, i) => l('ucl', `A${i}`, `B${i}`, i, 1, i)), l('fl1', 'Lens', 'Nice', 2, 0, 9)];
  const m = composerResume(lignes, 'https://x/');
  assert.equal(m.titre, 'Nouveaux résultats · Ligue des champions (3), Ligue 1');
  assert.match(m.corps, /^A0 0-1 B0 · A1 1-1 B1 · A2 2-1 B2 · Lens 2-0 Nice$/);
  assert.deepEqual(m.data, { type: 'resume', nb: '4', lien: 'https://x/' });
  const seul = composerResume([l('fl1', 'Lens', 'Nice', 2, 0, 1, { tab_dom: 4, tab_ext: 3 })], 'https://x/');
  assert.equal(seul.titre, 'Nouveau résultat · Ligue 1'); assert.match(seul.corps, /t\.a\.b\. 4-3/); assert.equal(seul.data.lien, 'https://x/?c=fl1'); assert.equal(seul.data.comp, 'fl1');
  const beaucoup = composerResume(Array.from({ length: 40 }, (_, i) => l('ucl', `Équipe ${i}`, `Adversaire ${i}`, 1, 0, i)), 'https://x/');
  assert.ok(beaucoup.corps.length <= 300 && /\+ \d+ autres$/.test(beaucoup.corps)); assert.ok(Object.values(beaucoup.data).every((v) => typeof v === 'string'));
});

test('résumé : attend la fin des matchs « résumé » de l\'appareil, 20 min avant un coup d\'envoi, 3 h au plus, silence respecté', () => {
  const r = R(LDC_RESUME, FR_DETAIL);
  const T = Date.parse('2026-12-09T22:00:00Z');
  const lignes = [{ fin_le: T - 10 * 60_000 }];
  const ctx = (actifs, o = {}) => resumeAEnvoyer({ lignes, reglages: r, actifs, ref, maintenant: T, minutes: 12 * 60, ...o });
  assert.equal(ctx([]), true);
  const ldc = { comp: 'ucl', dom_id: '134', ext_id: '1068', dom_abbr: 'VFB', ext_abbr: 'ATM' };
  assert.equal(ctx([{ ...ldc, statut: 'in' }]), false);                                         // un match « résumé » en cours
  assert.equal(ctx([{ ...ldc, statut: 'pre', debut: T + 15 * 60_000 }]), false);                  // commence dans moins de 20 min
  assert.equal(ctx([{ ...ldc, dom_id: '166', statut: 'in' }]), true);                            // match français = détaillé : n'attend pas le résumé
  assert.equal(ctx([{ ...ldc, comp: 'fl1', statut: 'in' }]), true);                              // compétition sans règle
  assert.equal(ctx([{ ...ldc, statut: 'in' }], { lignes: [{ fin_le: T - 3 * 3600_000 }] }), true);   // 3 h après le premier retenu
  assert.equal(ctx([], { reglages: { ...r, silence: { debut: '20:00', fin: '23:00' } }, minutes: 21 * 60 }), false);   // heures calmes
  assert.equal(ctx([{ ...ldc, statut: 'in' }], { lignes: [{ fin_le: T - 4 * 3600_000 }], reglages: { ...r, silence: { debut: '20:00', fin: '23:00' } }, minutes: 21 * 60 }), false);
});
