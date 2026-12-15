import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { SLUG_ESPN, nomComp } from '../src/slugs.js';

test('SLUG_ESPN est le miroir de la table d\'index.html', { skip: !existsSync(new URL('../../index.html', import.meta.url)) }, () => {
  const page = readFileSync(new URL('../../index.html', import.meta.url), 'utf8');
  const bloc = /const SLUG_ESPN = \{([\s\S]*?)\};/.exec(page)[1];
  const paires = Object.fromEntries([...bloc.matchAll(/(\w+):\s*'([^']+)'/g)].map((m) => [m[1], m[2]]));
  assert.deepEqual(SLUG_ESPN, paires);
});

test('noms de compétition', () => { assert.equal(nomComp('ucl'), 'Ligue des champions'); assert.equal(nomComp('zzz'), 'ZZZ'); });
