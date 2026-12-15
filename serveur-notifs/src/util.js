// Outils : réponses JSON, aléa, empreintes.
export const octetsAleatoires = (n) => crypto.getRandomValues(new Uint8Array(n));
export const hex = (u8) => [...u8].map((b) => b.toString(16).padStart(2, '0')).join('');
export const b64url = (u8) => btoa(String.fromCharCode(...u8)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
export async function sha256Hex(texte) { return hex(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(texte)))); }
/** Comparaison en temps constant de deux chaînes de même longueur (empreintes hexadécimales). */
export function egalConstant(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
