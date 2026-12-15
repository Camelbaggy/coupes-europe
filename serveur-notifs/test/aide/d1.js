// Faux D1 pour les tests : l'API de D1 (prepare / bind / all / first / run / batch) au-dessus de node:sqlite, avec les VRAIES migrations.
import { DatabaseSync } from 'node:sqlite';
import { readdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join, dirname } from 'node:path';

const DOSSIER = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'migrations');

export function creerD1() {
  const base = new DatabaseSync(':memory:');
  base.exec('PRAGMA foreign_keys = ON');
  for (const f of readdirSync(DOSSIER).filter((x) => x.endsWith('.sql')).sort()) base.exec(readFileSync(join(DOSSIER, f), 'utf8'));
  const stats = { requetes: 0 };
  const prepare = (sql) => {
    let args = [];
    const o = {
      bind(...a) { args = a.map((x) => { if (x === undefined) throw new Error(`paramètre undefined dans : ${sql.slice(0, 60)}`); return x; }); return o; },
      async all() { stats.requetes++; return { results: base.prepare(sql).all(...args).map((r) => ({ ...r })) }; },
      async first() { stats.requetes++; const r = base.prepare(sql).get(...args); return r ? { ...r } : null; },
      async run() { stats.requetes++; base.prepare(sql).run(...args); return { success: true }; },
      _lancer() { const st = base.prepare(sql); return /^\s*select/i.test(sql) ? st.all(...args) : st.run(...args); },
    };
    return o;
  };
  return {
    prepare, base, stats,
    async batch(liste) { stats.requetes++; base.exec('BEGIN'); try { for (const r of liste) r._lancer(); base.exec('COMMIT'); } catch (e) { base.exec('ROLLBACK'); throw e; } return []; },
  };
}
