import test from 'node:test';
import assert from 'node:assert/strict';
import { doitNotifier, equipeCorrespond, equipeFrancaise, enSilence, raisonMatch, referenceVide } from '../src/decision.js';
import { validerReglages } from '../src/reglages.js';
import { composerMessage } from '../src/messages.js';

const R = (o) => { const v = validerReglages({ version: 1, ...o }); assert.ok(v.ok, JSON.stringify(v)); return v.reglages; };
const ref = referenceVide(); ref.francais.add('166'); ref.francais.add('175'); ref.uefaVersEspn.set('50124', '1068');
const lille = { id: '166', abbr: 'LILL', nom: 'Lille' }, stuttgart = { id: '134', abbr: 'VFB', nom: 'Stuttgart' }, atm = { id: '1068', abbr: 'ATM', nom: 'Atlético' };
const m = { dom: stuttgart, ext: lille };
const but = { type: 'but', but: { joueur_id: '999', csc: false } };

test('rapprochement des équipes par identifiant seulement', () => {
  assert.equal(equipeCorrespond('espn-166', lille, 'ucl', ref), true);
  assert.equal(equipeCorrespond('espn-16', lille, 'ucl', ref), false);
  assert.equal(equipeCorrespond('50124', atm, 'ucl', ref), true);        // correspondance prouvée publiée
  assert.equal(equipeCorrespond('59999', atm, 'ucl', ref), false);        // id UEFA sans correspondance : jamais deviné
  assert.equal(equipeCorrespond('fm-123', lille, 'fl1', ref), false);     // FotMob : aucune correspondance
  assert.equal(equipeCorrespond('FRA', { id: '478', abbr: 'FRA' }, 'euro', ref), true);
  assert.equal(equipeCorrespond('FRA', { id: '478', abbr: 'FRA' }, 'ucl', ref), false);   // un code de sélection ne vaut que dans une compétition de sélections
  assert.equal(equipeCorrespond('Lille', lille, 'fl1', ref), false);
});

test('équipe suivie : tous les événements cochés ; compétition suivie ; pas de cible = rien', () => {
  const r = R({ equipes: ['espn-166'], evenements: { but: true, fin: false, coup_envoi: true } });
  assert.equal(doitNotifier(r, 'ucl', m, but, ref, 600), true);
  assert.equal(doitNotifier(r, 'ucl', m, { type: 'fin' }, ref, 600), false);
  assert.equal(doitNotifier(r, 'ucl', m, { type: 'ko' }, ref, 600), true);
  assert.equal(doitNotifier(r, 'ucl', { dom: stuttgart, ext: atm }, but, ref, 600), false);
  assert.equal(doitNotifier(R({ competitions: ['ucl'] }), 'ucl', { dom: stuttgart, ext: atm }, but, ref, 600), true);
  assert.equal(doitNotifier(R({}), 'ucl', m, but, ref, 600), false);
});

test('résultat seulement : la fin seule, même si les autres cases sont cochées', () => {
  const r = R({ competitions: ['ucl'], resultat_seulement: true, evenements: { but: true, coup_envoi: true, fin: false } });
  assert.equal(doitNotifier(r, 'ucl', m, but, ref, 600), false);
  assert.equal(doitNotifier(r, 'ucl', m, { type: 'ko' }, ref, 600), false);
  assert.equal(doitNotifier(r, 'ucl', m, { type: 'fin' }, ref, 600), true);
});

test('option « français en compétition continentale »', () => {
  const r = R({ francais_continental: true });
  assert.equal(doitNotifier(r, 'ucl', m, but, ref, 600), true);                       // Lille joue
  assert.equal(doitNotifier(r, 'ucl', { dom: stuttgart, ext: atm }, but, ref, 600), false);
  assert.equal(doitNotifier(r, 'fl1', m, but, ref, 600), false);                       // championnat : hors option
  assert.equal(doitNotifier(r, 'euro', { dom: { id: '478', abbr: 'FRA' }, ext: stuttgart }, but, ref, 600), true);
  assert.equal(doitNotifier(r, 'euro', { dom: { id: '1', abbr: 'ESP' }, ext: stuttgart }, but, ref, 600), false);
  assert.equal(equipeFrancaise(lille, 'cdmc', ref), true);
});

test('joueur suivi : ses buts et ses rouges seulement, jamais un but contre son camp', () => {
  const r = R({ joueurs: [{ id: 'espn-999', comps: ['ucl'] }], evenements: { but: true, carton_rouge: true } });
  assert.equal(doitNotifier(r, 'ucl', m, but, ref, 600), true);
  assert.equal(doitNotifier(r, 'ucl', m, { type: 'rouge', rouge: { joueur_id: '999' } }, ref, 600), true);
  assert.equal(doitNotifier(r, 'ucl', m, { type: 'but', but: { joueur_id: '999', csc: true } }, ref, 600), false);
  assert.equal(doitNotifier(r, 'ucl', m, { type: 'but', but: { joueur_id: '1', csc: false } }, ref, 600), false);
  assert.equal(doitNotifier(r, 'ucl', m, { type: 'fin' }, ref, 600), false);
  assert.equal(raisonMatch(r, 'ucl', m, ref), null);
});

test('heures de silence (Paris), y compris au-delà de minuit', () => {
  const s = { debut: '23:00', fin: '07:00' };
  assert.equal(enSilence(s, 23 * 60), true); assert.equal(enSilence(s, 3 * 60), true);
  assert.equal(enSilence(s, 7 * 60), false); assert.equal(enSilence(s, 12 * 60), false); assert.equal(enSilence(null, 0), false);
  assert.equal(enSilence({ debut: '13:00', fin: '14:00' }, 13 * 60 + 30), true);
  const r = R({ competitions: ['ucl'], silence: s });
  assert.equal(doitNotifier(r, 'ucl', m, but, ref, 23 * 60 + 30), false);
  assert.equal(doitNotifier(r, 'ucl', m, but, ref, 21 * 60), true);
});

test('messages : français, buteur et nature du but, score, tirs au but', () => {
  const etat = { id: '1', dom_nom: 'Dortmund', ext_nom: 'Inter', score_dom: 2, score_ext: 1, tab_dom: null, tab_ext: null };
  const g = composerMessage({ type: 'but', but: { joueur: 'Serhou Guirassy', minute: "63'", penalty: true, apres: [1, 1] } }, 'ucl', etat, 'https://x/');
  assert.equal(g.titre, 'But ! Dortmund 1-1 Inter'); assert.equal(g.corps, "Serhou Guirassy (63') sur penalty");
  assert.equal(g.data.lien, 'https://x/?c=ucl&match=espn-1'); assert.equal(g.data.match_id, 'espn-1');
  assert.ok(Object.values(g.data).every((v) => typeof v === 'string'));
  assert.equal(composerMessage({ type: 'fin' }, 'ucl', { ...etat, tab_dom: 4, tab_ext: 3 }, 'x/').titre, 'Terminé : Dortmund 2-1 Inter (t.a.b. 4-3)');
  assert.equal(composerMessage({ type: 'rappel', minutes: 15 }, 'fl1', etat, 'x/').titre, "Coup d'envoi dans 15 min");
  assert.equal(composerMessage({ type: 'but_gen' }, 'ucl', etat, 'x/').corps, 'Buteur pas encore publié · Ligue des champions');
});
