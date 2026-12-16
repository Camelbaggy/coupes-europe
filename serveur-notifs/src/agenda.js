// Agenda publié (donnees-football, `agenda/agenda.json`, voir agenda_widgets.py) : lu SEULEMENT pour enrichir les matchs relevés chez ESPN avec des
// informations PROUVÉES par la collecte : la phase (`st` : league | qualifying | knockout) et, par équipe, `fr` (équipe française) et `sel` (sélection
// nationale). Ces champs arrivent avec la VERSION 2 de l'agenda ; une version 1 (ou un agenda illisible) n'en donne aucun : le serveur retombe alors sur
// ses règles propres (liste des clubs français publiée, code FRA, `season.slug` d'ESPN) et ne devine rien. Le match de l'agenda est retrouvé par
// l'identifiant d'événement ESPN (`e`) et la clé de compétition (`k`), jamais par un nom.
import { compConnue } from './slugs.js';
import { TAILLE_AGENDA } from './budget.js';

export const DUREE_AGENDA_MS = 30 * 60_000;
export const REESSAI_AGENDA_MS = 10 * 60_000;
const STAGES = new Set(['league', 'qualifying', 'knockout']);
const bool = (v) => (v === true ? 1 : v === false ? 0 : null);

/** Agenda brut -> { "<comp>:<id ESPN>": [st|null, h.fr, a.fr, h.sel, a.sel] } pour les matchs d'avant-hier à après-demain qui portent un id ESPN. */
export function lireAgenda(json, maintenant) {
  const res = {};
  for (const m of (json && json.matchs) || []) {
    if (!m || typeof m.k !== 'string' || !compConnue(m.k) || !/^\d{1,12}$/.test(String(m.e ?? ''))) continue;
    const t = Date.parse(m.d);
    if (!Number.isFinite(t) || t < maintenant - 2 * 86_400_000 || t > maintenant + 2 * 86_400_000) continue;
    const h = m.h || {}, a = m.a || {};
    const e = [STAGES.has(m.st) ? m.st : null, bool(h.fr), bool(a.fr), bool(h.sel), bool(a.sel)];
    if (e.every((x) => x === null)) continue;
    res[`${m.k}:${m.e}`] = e;
  }
  return res;
}

/** Enrichit un match compact (espn.lireTableau) : la phase de l'agenda prime, les drapeaux `fr` / `sel` sont ajoutés aux équipes. */
export function appliquerAgenda(m, comp, matchs) {
  const e = matchs && matchs[`${comp}:${m.id}`];
  if (!e) return m;
  if (e[0]) m.phase = e[0];
  const pose = (equipe, fr, sel) => { if (fr !== null) equipe.fr = fr === 1; if (sel !== null) equipe.sel = sel === 1; };
  pose(m.dom, e[1], e[3]); pose(m.ext, e[2], e[4]);
  return m;
}

/** Charge l'agenda (relu si périmé, seulement si `besoin` et si le budget le permet). Renvoie { matchs }. Une lecture en échec garde la valeur précédente. */
export async function chargerAgenda(stock, fetchFn, base, budget, maintenant, besoin) {
  const s = await stock.lire('agenda');
  const garde = { matchs: (s && s.matchs) || {} };
  if (!besoin) return garde;
  const doitRelire = !s || (maintenant - (s.maj || 0) > DUREE_AGENDA_MS && maintenant - (s.essai || 0) > REESSAI_AGENDA_MS);
  if (!doitRelire || !budget.peutLire(TAILLE_AGENDA) || !budget.reserverFetch(1)) return garde;
  try {
    const r = await fetchFn(`${base}agenda/agenda.json`, { headers: { accept: 'application/json' } });
    if (!r.ok) { await r.text().catch(() => ''); throw new Error(`HTTP ${r.status}`); }
    const t = await r.text();
    budget.noterOctets(t.length);
    const n = { matchs: lireAgenda(JSON.parse(t), maintenant), maj: maintenant, essai: maintenant };
    await stock.ecrire('agenda', n);
    return { matchs: n.matchs };
  } catch {
    await stock.ecrire('agenda', { matchs: garde.matchs, maj: (s && s.maj) || 0, essai: maintenant });
    return garde;
  }
}
