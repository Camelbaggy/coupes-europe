// Firebase Cloud Messaging HTTP v1. Jeton OAuth : JWT RS256 signé avec la clé du compte de service (WebCrypto), échangé contre un jeton d'accès
// valable 1 h, gardé ~50 min dans D1 (table cache_ref) et en mémoire de l'isolat. Aucune clé n'est dans le code : le JSON du compte de service
// vient du secret FIREBASE_COMPTE_SERVICE.
const PORTEE = 'https://www.googleapis.com/auth/firebase.messaging';
export const DUREE_JETON_MS = 50 * 60_000;
let memoire = null;   // { jeton, expire }

const b64url = (buf) => {
  const octets = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let s = '';
  for (const o of octets) s += String.fromCharCode(o);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
};
const b64urlTexte = (t) => b64url(new TextEncoder().encode(t));

export function lireCompteService(secret) {
  if (!secret) return null;
  try {
    const c = JSON.parse(secret);
    if (c && typeof c.client_email === 'string' && typeof c.private_key === 'string' && c.private_key.includes('BEGIN PRIVATE KEY')) return c;
  } catch { /* secret illisible : traité comme absent */ }
  return null;
}

function pemEnDer(pem) {
  const corps = pem.replace(/-----(BEGIN|END) PRIVATE KEY-----/g, '').replace(/\s+/g, '');
  const bin = atob(corps);
  const der = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) der[i] = bin.charCodeAt(i);
  return der.buffer;
}

/** JWT RS256 de demande de jeton d'accès. */
export async function signerJwt(compte, maintenantMs) {
  const iat = Math.floor(maintenantMs / 1000);
  const entete = b64urlTexte(JSON.stringify({ alg: 'RS256', typ: 'JWT' }));
  const aud = compte.token_uri || 'https://oauth2.googleapis.com/token';
  const corps = b64urlTexte(JSON.stringify({ iss: compte.client_email, scope: PORTEE, aud, iat, exp: iat + 3600 }));
  const cle = await crypto.subtle.importKey('pkcs8', pemEnDer(compte.private_key), { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['sign']);
  const sig = await crypto.subtle.sign('RSASSA-PKCS1-v1_5', cle, new TextEncoder().encode(`${entete}.${corps}`));
  return `${entete}.${corps}.${b64url(sig)}`;
}

/**
 * Jeton d'accès valide ou null. Coûte 1 sous-requête seulement quand le jeton gardé est périmé (budget.reserverFetch).
 * `stock` = { lire(cle), ecrire(cle, json) } (D1 : cache_ref).
 */
export async function jetonAcces(compte, stock, fetchFn, budget, maintenant) {
  if (memoire && memoire.expire > maintenant) return memoire.jeton;
  const garde = await stock.lire('fcm_jeton');
  if (garde && garde.expire > maintenant && garde.compte === compte.client_email) { memoire = garde; return garde.jeton; }
  if (!budget.reserverFetch(1)) return null;
  const jwt = await signerJwt(compte, maintenant);
  const rep = await fetchFn(compte.token_uri || 'https://oauth2.googleapis.com/token', {
    method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: `grant_type=${encodeURIComponent('urn:ietf:params:oauth:grant-type:jwt-bearer')}&assertion=${jwt}`,
  });
  if (!rep.ok) { await rep.text().catch(() => ''); throw new Error(`jeton OAuth refusé (HTTP ${rep.status})`); }
  const j = await rep.json();
  if (!j.access_token) throw new Error('jeton OAuth absent de la réponse');
  const jeton = { jeton: j.access_token, expire: maintenant + Math.min(DUREE_JETON_MS, Math.max(60_000, ((j.expires_in || 3600) - 600) * 1000)), compte: compte.client_email };
  memoire = jeton;
  await stock.ecrire('fcm_jeton', jeton);
  return jeton.jeton;
}
export function oublierJeton() { memoire = null; }

/** Corps d'un message FCM v1 : `notification` (affichée par le système même appli fermée) + `data` (lien profond, type, match). */
export function corpsMessage(jetonAppareil, msg) {
  return {
    message: {
      token: jetonAppareil,
      notification: { title: msg.titre, body: msg.corps },
      data: msg.data,
      android: { priority: msg.priorite || 'HIGH', ttl: '600s', notification: { channel_id: msg.canal || 'evenements_match', tag: msg.tag || undefined } },
    },
  };
}

/**
 * Envoie un message. Résultat : { ok: true } | { ok: false, invalide: true } (jeton à supprimer : 404 UNREGISTERED / 400 INVALID_ARGUMENT sur le jeton)
 * | { ok: false, auth: true } (jeton d'accès refusé : à renouveler) | { ok: false, retry: true } (429 / 5xx / réseau : à retenter).
 */
export async function envoyerMessage(fetchFn, projet, accesJeton, jetonAppareil, msg) {
  let rep;
  try {
    rep = await fetchFn(`https://fcm.googleapis.com/v1/projects/${encodeURIComponent(projet)}/messages:send`, {
      method: 'POST', headers: { authorization: `Bearer ${accesJeton}`, 'content-type': 'application/json' }, body: JSON.stringify(corpsMessage(jetonAppareil, msg)),
    });
  } catch { return { ok: false, retry: true }; }
  if (rep.ok) { await rep.text().catch(() => ''); return { ok: true }; }
  let corps = null;
  try { corps = await rep.json(); } catch { /* corps absent */ }
  const e = (corps && corps.error) || {};
  const detail = JSON.stringify(e.details || []);
  if (rep.status === 404 || /UNREGISTERED/.test(detail) || e.status === 'NOT_FOUND') return { ok: false, invalide: true };
  if (rep.status === 400 && (e.status === 'INVALID_ARGUMENT') && /token|registration/i.test(e.message || '')) return { ok: false, invalide: true };
  if (rep.status === 401 || rep.status === 403) return { ok: false, auth: true };
  return { ok: false, retry: true, statut: rep.status };
}
