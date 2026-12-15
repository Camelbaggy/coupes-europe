// Références PUBLIÉES (donnees-football, GitHub Pages) servant au rapprochement des équipes. Relues toutes les 6 h au plus (3 sous-requêtes),
// gardées dans D1 (cache_ref). Une lecture en échec laisse la valeur précédente. Le rapprochement se fait par identifiant uniquement.
import { referenceVide } from './decision.js';
import { TAILLE_TABLEAU } from './budget.js';

export const DUREE_REF_MS = 6 * 3600_000;
export const REESSAI_REF_MS = 30 * 60_000;

/** championnats/clubs/index.json -> ids ESPN (sans préfixe) des clubs français (`francais: true`). */
export function lireClubsFrancais(json) {
  const res = [];
  for (const c of (json && json.clubs) || []) if (c.francais && /^espn-\d+$/.test(String(c.id))) res.push(String(c.id).slice(5));
  return res;
}
/** championnats/clubs/correspondances.json : { <id ESPN>: { uefa_id, preuve } } -> { <id UEFA>: <id ESPN> }. */
export function lireCorrespondancesChampionnats(json) {
  const res = {};
  for (const [espn, v] of Object.entries(json || {})) if (v && /^\d+$/.test(String(v.uefa_id || '')) && /^\d+$/.test(espn) && v.preuve) res[String(v.uefa_id)] = espn;
  return res;
}
/** internationales/fiches/clubs/correspondances.json : { correspondances: { 'espn-N': { fiches: [{ depot, id }], preuve } } } -> { <id UEFA>: N }. */
export function lireCorrespondancesInternationales(json) {
  const res = {};
  for (const [cle, v] of Object.entries((json && json.correspondances) || {})) {
    const m = /^espn-(\d+)$/.exec(cle);
    if (!m || !v || !v.preuve) continue;
    for (const f of v.fiches || []) if (f.depot === 'coupes-europe' && /^\d+$/.test(String(f.id))) res[String(f.id)] = m[1];
  }
  return res;
}

export function versReference(stocke) {
  const ref = referenceVide();
  if (!stocke) return ref;
  (stocke.francais || []).forEach((id) => ref.francais.add(String(id)));
  Object.entries(stocke.uefa || {}).forEach(([u, e]) => ref.uefaVersEspn.set(u, String(e)));
  return ref;
}

/** Charge la référence (relue si périmée et si le budget le permet). Renvoie { ref, relue }. */
export async function chargerReference(stock, fetchFn, base, budget, maintenant) {
  let s = await stock.lire('reference');
  const doitRelire = !s || (maintenant - (s.maj || 0) > DUREE_REF_MS && maintenant - (s.essai || 0) > REESSAI_REF_MS);
  if (!doitRelire || !budget.peutLire(3 * TAILLE_TABLEAU) || !budget.reserverFetch(3)) return { ref: versReference(s), relue: false };
  const url = (p) => `${base}${p}`;
  const lire = async (p) => {
    try { const r = await fetchFn(url(p), { headers: { accept: 'application/json' } }); if (!r.ok) { await r.text().catch(() => ''); return null; } const t = await r.text(); budget.noterOctets(t.length); return JSON.parse(t); } catch { return null; }
  };
  const [idx, corr, intl] = await Promise.all([lire('championnats/clubs/index.json'), lire('championnats/clubs/correspondances.json'), lire('internationales/fiches/clubs/correspondances.json')]);
  const n = { francais: s ? s.francais : [], uefa: s ? s.uefa : {}, maj: s ? s.maj : 0, essai: maintenant };
  if (idx) n.francais = lireClubsFrancais(idx);
  if (corr || intl) n.uefa = { ...lireCorrespondancesInternationales(intl), ...lireCorrespondancesChampionnats(corr) };
  if (idx && corr && intl) n.maj = maintenant;
  await stock.ecrire('reference', n);
  return { ref: versReference(n), relue: true };
}
