// Prépare la base D1 `football-notifs` : la crée si elle n'existe pas (idempotent), puis écrit son identifiant dans wrangler.toml (copie du runner,
// jamais commitée : le dépôt garde un identifiant factice). Appelé par .github/workflows/serveur_notifs.yml ; CLOUDFLARE_API_TOKEN et
// CLOUDFLARE_ACCOUNT_ID sont dans l'environnement. Usage : node scripts/preparer_d1.mjs [nom de la base]
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';

const nom = process.argv[2] || 'football-notifs';
const wrangler = (...args) => execFileSync('npx', ['wrangler', ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'inherit'] });

function chercher() {
  const liste = JSON.parse(wrangler('d1', 'list', '--json'));
  return liste.find((b) => b.name === nom) || null;
}

let base = chercher();
if (!base) {
  console.log(`Base D1 « ${nom} » absente : création.`);
  wrangler('d1', 'create', nom, '--location', 'weur');
  base = chercher();
  if (!base) { console.error(`Impossible de retrouver la base « ${nom} » après sa création.`); process.exit(1); }
} else console.log(`Base D1 « ${nom} » déjà présente.`);

const id = base.uuid || base.database_id || base.id;
if (!/^[0-9a-f-]{36}$/.test(String(id))) { console.error(`Identifiant de base inattendu : ${id}`); process.exit(1); }
const fichier = new URL('../wrangler.toml', import.meta.url);
const avant = readFileSync(fichier, 'utf8');
const apres = avant.replace(/^database_id = "[^"]*"/m, `database_id = "${id}"`);
if (apres === avant && !avant.includes(id)) { console.error('Ligne database_id introuvable dans wrangler.toml.'); process.exit(1); }
writeFileSync(fichier, apres);
console.log(`wrangler.toml : database_id = ${id} (copie du runner).`);
