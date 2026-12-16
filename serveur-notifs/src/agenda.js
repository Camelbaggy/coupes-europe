// Agenda publié (donnees-football, `agenda/agenda.json`, voir agenda_widgets.py) : lu SEULEMENT pour enrichir les matchs relevés chez ESPN avec des
// informations PROUVÉES par la collecte : la phase (`st` : league | qualifying | knockout) et, par équipe, `fr` (équipe française) et `sel` (sélection
// nationale). Ces champs arrivent avec la VERSION 2 de l'agenda ; une version 1 (ou un agenda illisible) n'en donne aucun : le serveur retombe alors sur
// ses règles propres (liste des clubs français publiée, code FRA, `season.slug` d'ESPN) et ne devine rien. Le match de l'agenda est retrouvé par
// l'identifiant d'événement ESPN (`e`) et la clé de compétition (`k`), jamais par un nom.
//
// SECOND USAGE (résultats différés) : pour les compétitions et équipes que le serveur ne voit pas en direct chez ESPN (championnats lus sur FotMob, `fm-<n>`, clubs
// « UEFA seuls »), l'agenda lui-même fournit le résultat : un match passe à `s: "F"` (terminé) avec les scores `h.s` / `a.s` 20 à 40 minutes après la fin. Le serveur
// le notifie alors au niveau « score final » ou le retient pour le résumé groupé. Rapprochement des équipes par les identifiants PROUVÉS `i[]` de l'agenda (`c:<id de
// fiche>`, `n:<code>`), jamais par un nom. Anti-doublon : (1) un match déjà vu terminé (`vus`) n'est traité qu'une fois ; (2) le premier relevé ne notifie rien ; (3) un
// match terminé depuis plus de 6 h est ignoré ; (4) mêmes clés D1 que la voie ESPN (`<comp>:<id ESPN>:fin`, `resume_attente`) et `fin` déjà décidée par ESPN = rien.
import { compConnue, compSuivable, CONTINENTALES_CLUBS_FR, CONTINENTALES_SELECTION_FR } from './slugs.js';
import { TAILLE_AGENDA } from './budget.js';
import { ORDRE_NIVEAU } from './reglages.js';

export const DUREE_AGENDA_MS = 30 * 60_000;
export const REESSAI_AGENDA_MS = 10 * 60_000;
export const DUREE_AGENDA_RAPIDE_MS = 8 * 60_000;     // un match suivi par l'agenda vient de finir ou est en cours : relevé plus serré
export const REESSAI_AGENDA_RAPIDE_MS = 4 * 60_000;
export const FENETRE_RESULTAT_MS = 6 * 3600_000;      // un match terminé dont le coup d'envoi date de plus de 6 h n'est jamais notifié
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

const entier = (v) => (typeof v === 'number' && Number.isInteger(v) && v >= 0 && v < 1000 ? v : null);
const ids = (t) => (Array.isArray(t.i) ? t.i.filter((x) => typeof x === 'string' && /^[cn]:[\w.-]{1,40}$/.test(x)).slice(0, 12) : []);
function compacteEquipe(t) {
  t = t && typeof t === 'object' ? t : {};
  const e = { n: typeof t.n === 'string' ? t.n.trim().slice(0, 60) : '', i: ids(t) };
  const s = entier(t.s); if (s !== null) e.s = s;
  if (t.fr === true) e.fr = true;
  if (t.sel === true) e.sel = true;
  return e;
}
/** Match de l'agenda -> forme compacte gardée (id, k, d en ms, statut, phase, id ESPN, tirs au but, deux équipes avec ids prouvés), ou null. */
export function compacterMatch(m) {
  if (!m || typeof m.k !== 'string' || !compSuivable(m.k) || m.id === undefined || m.id === null || !/^[\w.:-]{1,40}$/.test(String(m.id))) return null;
  const d = Date.parse(m.d);
  if (!Number.isFinite(d)) return null;
  const h = compacteEquipe(m.h), a = compacteEquipe(m.a);
  const r = { id: String(m.id), k: m.k, d, s: m.s === 'F' ? 'F' : 'A', h, a };
  if (STAGES.has(m.st)) r.st = m.st;
  if (/^\d{1,12}$/.test(String(m.e ?? ''))) r.e = String(m.e);
  if (Array.isArray(m.tab) && m.tab.length === 2 && m.tab.every((x) => entier(x) !== null)) r.tab = [m.tab[0], m.tab[1]];
  return r;
}
const termineAvecScores = (c) => c.s === 'F' && c.h.n && c.a.n && c.h.s !== undefined && c.a.s !== undefined;

/**
 * Agenda brut -> { termines, suivis } : `termines` = matchs terminés AVEC les deux scores et noms, coup d'envoi d'avant-hier à maintenant ; `suivis` = matchs à venir
 * (statut « A ») dont le coup d'envoi est dans [maintenant - 5 h, maintenant + 1 h] (en cours probable : servent à la cadence de relevé et au report du résumé).
 */
export function lireResultats(json, maintenant) {
  const termines = [], suivis = [];
  if (!json || json.version !== 2) return { termines, suivis };
  for (const m of json.matchs || []) {
    const c = compacterMatch(m);
    if (!c || c.d > maintenant + 3600_000 || c.d < maintenant - 2 * 86_400_000) continue;
    if (termineAvecScores(c)) termines.push(c);
    else if (c.s === 'A' && c.d >= maintenant - 5 * 3600_000) suivis.push(c);
  }
  return { termines, suivis };
}

// ---- Rapprochement des règles avec un match de l'agenda (identifiants prouvés `i[]` seulement) ----
const equipeAgenda = (idFiche, t) => t.i.includes(`c:${idFiche}`) || (/^[A-Z]{3}$/.test(idFiche) && t.i.includes(`n:${idFiche}`));
function regleToucheAgenda(g, m) {
  if (g.niveau === 'aucune') return false;
  switch (g.type) {
    case 'competition': return g.comp === m.k && (g.phase !== 'finale' || m.st === 'knockout');
    case 'equipe': return equipeAgenda(g.id, m.h) || equipeAgenda(g.id, m.a);
    case 'francais_continental': return CONTINENTALES_CLUBS_FR.includes(m.k) && [m.h, m.a].some((t) => t.fr === true && t.sel !== true);
    case 'equipe_france': return CONTINENTALES_SELECTION_FR.includes(m.k) && [m.h, m.a].some((t) => t.fr === true && t.sel === true);
    default: return false;
  }
}
/**
 * Niveau d'un match de l'agenda pour un appareil : 'score_final' | 'resume' | 'detail_sans_fin' | 'aucune'. Pas de direct ici : une règle « detail » qui coche la
 * fin vaut « score_final » (le résultat final, différé) ; sans la fin elle ne donne rien MAIS garde la priorité (le match n'entre pas dans le résumé).
 */
export function niveauAgenda(reglages, m) {
  let niveau = 'aucune';
  for (const g of reglages.regles) {
    if (!regleToucheAgenda(g, m)) continue;
    const n = g.niveau === 'detail' ? ((g.evenements || []).includes('fin') ? 'score_final' : 'detail_sans_fin') : g.niveau;
    const rang = (x) => (x === 'detail_sans_fin' ? 3 : ORDRE_NIVEAU[x]);
    if (rang(n) > rang(niveau)) niveau = n;
  }
  return niveau;
}

/**
 * Charge l'agenda (relu si périmé, seulement si `besoin` et si le budget le permet). Renvoie { matchs, aTraiter, suivis } : `matchs` = enrichissement ESPN, `aTraiter` = matchs
 * devenus terminés depuis le dernier relevé (à notifier, une fois), `suivis` = matchs probablement en cours. Cadence : 30 min, 8 min si `pertinent(match)` reconnaît un match
 * en cours ou fini depuis peu parmi les derniers relevés. Une lecture en échec garde la valeur précédente. Le premier relevé (aucun `vus` mémorisé) ne notifie rien.
 */
export async function chargerAgenda(stock, fetchFn, base, budget, maintenant, besoin, pertinent = null) {
  const s = await stock.lire('agenda');
  const aTraiter = ((s && s.a_traiter) || []).filter((c) => c.d >= maintenant - FENETRE_RESULTAT_MS);
  const garde = { matchs: (s && s.matchs) || {}, aTraiter, suivis: (s && s.suivis) || [] };
  if (!besoin) return garde;
  const rapide = !!(pertinent && garde.suivis.some((c) => c.d <= maintenant + 10 * 60_000 && c.d >= maintenant - 5 * 3600_000 && pertinent(c)));
  const duree = rapide ? DUREE_AGENDA_RAPIDE_MS : DUREE_AGENDA_MS, reessai = rapide ? REESSAI_AGENDA_RAPIDE_MS : REESSAI_AGENDA_MS;
  const doitRelire = !s || (maintenant - (s.maj || 0) > duree && maintenant - (s.essai || 0) > reessai);
  if (!doitRelire || !budget.peutLire(TAILLE_AGENDA) || !budget.reserverFetch(1)) return garde;
  try {
    const r = await fetchFn(`${base}agenda/agenda.json`, { headers: { accept: 'application/json' } });
    if (!r.ok) { await r.text().catch(() => ''); throw new Error(`HTTP ${r.status}`); }
    const t = await r.text();
    budget.noterOctets(t.length);
    const json = JSON.parse(t);
    const { termines, suivis } = lireResultats(json, maintenant);
    const premier = !s || s.vus === undefined;
    const vus = { ...((s && s.vus) || {}) };
    const nouveaux = [];
    for (const c of termines) {
      if (vus[c.id] === undefined) {
        vus[c.id] = c.d;
        if (!premier && c.d >= maintenant - FENETRE_RESULTAT_MS) nouveaux.push(c);   // premier relevé ou fini depuis longtemps : mémorisé sans notification
      }
    }
    for (const k of Object.keys(vus)) if (vus[k] < maintenant - 2 * 86_400_000) delete vus[k];
    const tout = [...aTraiter.filter((c) => !nouveaux.some((n) => n.id === c.id)), ...nouveaux];
    const n = { matchs: lireAgenda(json, maintenant), maj: maintenant, essai: maintenant, vus, a_traiter: tout, suivis };
    await stock.ecrire('agenda', n);
    return { matchs: n.matchs, aTraiter: tout, suivis };
  } catch {
    await stock.ecrire('agenda', { ...(s || {}), matchs: garde.matchs, maj: (s && s.maj) || 0, essai: maintenant });
    return garde;
  }
}

/** Vide la liste des résultats à traiter une fois ceux-ci décidés (écriture seulement s'il y en avait). */
export async function acquitterAgenda(stock) {
  const s = await stock.lire('agenda');
  if (s && Array.isArray(s.a_traiter) && s.a_traiter.length) await stock.ecrire('agenda', { ...s, a_traiter: [] });
}
