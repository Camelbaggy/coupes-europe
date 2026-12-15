import test from 'node:test';
import assert from 'node:assert/strict';
import { Budget, TAILLE_TABLEAU } from '../src/budget.js';
import { planifierReleves } from '../src/cron.js';
import { SLUG_ESPN } from '../src/slugs.js';

test('le budget ne dépasse jamais 50 sous-requêtes (marge de 5)', () => {
  const b = new Budget();
  let ok = 0; while (b.reserverFetch(1)) ok++;
  assert.equal(ok, 45); assert.equal(b.fetchRestants, 0); assert.equal(b.reserverFetch(1), false);
  const c = new Budget(); assert.equal(c.reserverFetch(46), false); assert.equal(c.fetchs, 0);
});

test('le budget d\'octets (proxy du temps CPU) borne les lectures', () => {
  const b = new Budget({ octets: 250_000 });
  assert.equal(b.peutLire(TAILLE_TABLEAU), true); b.noterOctets(200_000); assert.equal(b.peutLire(TAILLE_TABLEAU), false);
});

test('planification : relevés en direct d\'abord, réserve pour les envois, jamais plus que le budget', () => {
  const comps = Object.keys(SLUG_ESPN).slice(0, 30);
  const abonnes = new Map(comps.map((c) => [c, [{}]]));
  const etats = new Map(comps.map((c, i) => [c, { prochain_releve: 0, en_direct: c === comps[20] ? 1 : 0 }]));
  const maintenant = Date.parse('2026-12-09T20:00:00Z');
  const grand = () => new Budget({ octets: 50_000_000 });
  const plan = planifierReleves({ abonnes, etats, maintenant, matchsOuverts: new Map(), budget: grand(), reserveEnvois: 16 });
  assert.equal(plan.length, 29);   // 45 sous-requêtes - 16 réservées aux envois
  assert.equal(plan[0].comp, comps[20]);
  assert.equal(planifierReleves({ abonnes, etats, maintenant, matchsOuverts: new Map(), budget: grand(), reserveEnvois: 0 }).length, 30);
  // le budget d'octets (temps CPU) limite à ~10 tableaux de ~100 Ko par exécution : le reste attend la minute suivante
  assert.equal(planifierReleves({ abonnes, etats, maintenant, matchsOuverts: new Map(), budget: new Budget(), reserveEnvois: 0 }).length, 10);
  // une compétition à l'état futur n'est pas relevée
  etats.set('ucl', { prochain_releve: maintenant + 5 * 60_000, en_direct: 0 });
  assert.ok(!planifierReleves({ abonnes, etats, maintenant, matchsOuverts: new Map(), budget: grand(), reserveEnvois: 0 }).some((p) => p.comp === 'ucl'));
});

test('avant 6 h (Paris), la veille est relevée seulement s\'il reste un match non terminé de la veille', () => {
  const abonnes = new Map([['ucl', [{}]], ['fl1', [{}]]]);
  const maintenant = Date.parse('2026-12-10T00:30:00Z');   // 01 h 30 à Paris
  const plan = planifierReleves({ abonnes, etats: new Map(), maintenant, matchsOuverts: new Map([['ucl', 1]]), budget: new Budget(), reserveEnvois: 0 });
  assert.deepEqual(plan.find((p) => p.comp === 'ucl').jours, ['2026-12-10', '2026-12-09']);
  assert.deepEqual(plan.find((p) => p.comp === 'fl1').jours, ['2026-12-10']);
});
