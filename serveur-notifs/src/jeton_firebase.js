// Vérification des jetons d'identité Firebase Auth (JWT RS256) avec WebCrypto, sans dépendance.
// Clés publiques : JWKS de Google (securetoken@system.gserviceaccount.com), mises en cache en mémoire de l'isolat selon Cache-Control (max-age),
// relues au plus une fois par minute quand un `kid` est inconnu (rotation des clés). Contrôles : alg RS256, signature, iss, aud, exp, iat, sub.
export const JWKS_URL = 'https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com';
const TAILLE_JETON_MAX = 4096;
const TOLERANCE_S = 60;            // décalage d'horloge toléré sur exp et iat
const DUREE_DEFAUT_S = 3600, DUREE_MIN_S = 60, DUREE_MAX_S = 86_400;
const DELAI_RELECTURE_MS = 60_000;

let cache = { cles: new Map(), expire: 0, dernierEssai: 0 };
export function reinitialiserCacheJwks() { cache = { cles: new Map(), expire: 0, dernierEssai: 0 }; }

function b64urlVersOctets(s) {
  if (typeof s !== 'string' || !/^[A-Za-z0-9_-]*$/.test(s)) throw new Error('base64url invalide');
  const b = atob(s.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(s.length / 4) * 4, '='));
  const o = new Uint8Array(b.length);
  for (let i = 0; i < b.length; i++) o[i] = b.charCodeAt(i);
  return o;
}
const jsonDe = (s) => JSON.parse(new TextDecoder().decode(b64urlVersOctets(s)));

function dureeCache(entetes) {
  const m = /max-age=(\d+)/i.exec((entetes && entetes.get && entetes.get('cache-control')) || '');
  const s = m ? Number(m[1]) : DUREE_DEFAUT_S;
  return Math.min(DUREE_MAX_S, Math.max(DUREE_MIN_S, s)) * 1000;
}

/** Charge les clés (JWKS) : erreur réseau ou réponse inutilisable = exception (l'appelant répond 503, jamais « jeton invalide »). */
async function chargerCles(fetchFn, maintenant) {
  cache.dernierEssai = maintenant;
  const rep = await fetchFn(JWKS_URL, { headers: { accept: 'application/json' } });
  if (!rep.ok) { await rep.text().catch(() => ''); throw new Error(`JWKS HTTP ${rep.status}`); }
  const j = await rep.json();
  if (!j || !Array.isArray(j.keys)) throw new Error('JWKS illisible');
  const cles = new Map();
  for (const k of j.keys) {
    if (!k || k.kty !== 'RSA' || typeof k.kid !== 'string' || (k.alg && k.alg !== 'RS256')) continue;
    try {
      cles.set(k.kid, await crypto.subtle.importKey('jwk', { kty: 'RSA', n: k.n, e: k.e, alg: 'RS256', ext: true }, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']));
    } catch { /* clé inutilisable : ignorée */ }
  }
  if (!cles.size) throw new Error('JWKS sans clé utilisable');
  cache = { cles, expire: maintenant + dureeCache(rep.headers), dernierEssai: maintenant };
}

async function cleDe(kid, fetchFn, maintenant) {
  if (!cache.cles.size || cache.expire <= maintenant) await chargerCles(fetchFn, maintenant);
  let cle = cache.cles.get(kid);
  if (!cle && maintenant - cache.dernierEssai >= DELAI_RELECTURE_MS) { await chargerCles(fetchFn, maintenant); cle = cache.cles.get(kid); }
  return cle || null;
}

/**
 * `{ ok: true, uid, email }` ou `{ ok: false, raison }` ; lève une exception si les clés de Google sont injoignables (≠ jeton invalide).
 * `projet` = identifiant du projet Firebase (iss = https://securetoken.google.com/<projet>, aud = <projet>).
 */
export async function verifierJetonFirebase(jeton, projet, fetchFn, maintenant) {
  const non = (raison) => ({ ok: false, raison });
  if (typeof jeton !== 'string' || jeton.length < 20 || jeton.length > TAILLE_JETON_MAX) return non('forme');
  const p = jeton.split('.');
  if (p.length !== 3 || p.some((x) => !x)) return non('forme');
  let entete, claims;
  try { entete = jsonDe(p[0]); claims = jsonDe(p[1]); } catch { return non('forme'); }
  if (!entete || typeof entete !== 'object' || !claims || typeof claims !== 'object') return non('forme');
  if (entete.alg !== 'RS256') return non('algorithme');
  if (typeof entete.kid !== 'string' || !entete.kid) return non('kid');
  const cle = await cleDe(entete.kid, fetchFn, maintenant);
  if (!cle) return non('kid_inconnu');
  let signature;
  try { signature = b64urlVersOctets(p[2]); } catch { return non('forme'); }
  const valide = await crypto.subtle.verify('RSASSA-PKCS1-v1_5', cle, signature, new TextEncoder().encode(`${p[0]}.${p[1]}`));
  if (!valide) return non('signature');
  const s = Math.floor(maintenant / 1000);
  if (claims.iss !== `https://securetoken.google.com/${projet}`) return non('iss');
  if (claims.aud !== projet) return non('aud');
  if (!Number.isFinite(claims.exp) || claims.exp + TOLERANCE_S <= s) return non('expire');
  if (!Number.isFinite(claims.iat) || claims.iat - TOLERANCE_S > s) return non('iat');
  if (typeof claims.sub !== 'string' || !claims.sub || claims.sub.length > 128) return non('sub');
  const email = typeof claims.email === 'string' && claims.email.length <= 254 && /^[^\s@]+@[^\s@]+$/.test(claims.email) ? claims.email : null;
  return { ok: true, uid: claims.sub, email };
}
