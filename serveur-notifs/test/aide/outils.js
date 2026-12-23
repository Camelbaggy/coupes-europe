import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join, dirname } from 'node:path';
import { generateKeyPairSync } from 'node:crypto';
import { SLUG_ESPN } from '../../src/slugs.js';

const ICI = dirname(fileURLToPath(import.meta.url));
export const fixture = (nom) => JSON.parse(readFileSync(join(ICI, '..', 'fixtures', nom), 'utf8'));
export const clone = (x) => JSON.parse(JSON.stringify(x));

/** Compte de service factice (clé RSA générée à la volée : aucun secret réel). */
export function compteFactice() {
  const { privateKey, publicKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
  return { compte: { type: 'service_account', project_id: 'projet-essai', client_email: 'essai@projet-essai.iam.gserviceaccount.com', token_uri: 'https://oauth2.example/token', private_key: privateKey.export({ type: 'pkcs8', format: 'pem' }) }, publique: publicKey };
}

export const ENV = {
  ORIGINE_AUTORISEE: 'https://camelbaggy.github.io', LIEN_PAGE: 'https://camelbaggy.github.io/coupes-europe/', DONNEES_URL: 'https://donnees.example/', VELO_URL: 'https://velo.example/data/evenements.json',
  ESPN_BASE: 'https://espn.example/soccer', FCM_PROJECT_ID: 'projet-essai', APPAREILS_MAX: '5',
};

/**
 * Les compétitions internationales d'une équipe favorite sont relevées elles aussi (compsEquipe) : pour qu'un essai ne regarde que `gardees`, les autres sont
 * déclarées « pas avant très longtemps » dans l'état des compétitions (aucun relevé, aucune requête).
 */
export function neutraliserAutresComps(db, gardees = ['ucl']) {
  for (const k of Object.keys(SLUG_ESPN)) if (!gardees.includes(k)) db.base.prepare('INSERT OR REPLACE INTO competitions_etat (comp, prochain_releve) VALUES (?, ?)').run(k, Number.MAX_SAFE_INTEGER);
}
