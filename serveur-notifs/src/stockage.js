// Accès D1. Toutes les fonctions prennent la liaison `db` (API D1 : prepare().bind().all() / first() / run(), batch()). Le moins de requêtes
// possible : les écritures d'un même relevé partent dans UN batch.
import { competitionsAbonnees, suitAgenda, suitPannes, suitTransferts, suitVelo } from './reglages.js';
const JSON_LISTE = (s) => { try { const x = JSON.parse(s); return Array.isArray(x) ? x : []; } catch { return []; } };

export const stockageCache = (db) => ({
  async lire(cle) { const r = await db.prepare('SELECT json FROM cache_ref WHERE cle = ?').bind(cle).first(); if (!r) return null; try { return JSON.parse(r.json); } catch { return null; } },
  async ecrire(cle, valeur) { await db.prepare('INSERT INTO cache_ref (cle, json, maj_le) VALUES (?1, ?2, ?3) ON CONFLICT(cle) DO UPDATE SET json = ?2, maj_le = ?3').bind(cle, JSON.stringify(valeur), Date.now()).run(); },
});

/**
 * Abonnés : Map<comp, [{ id, jeton, reglages, maj }]>. Les compétitions d'un appareil sont DÉRIVÉES de ses réglages à chaque lecture (`competitionsAbonnees`), pas lues
 * dans `abonnements_comp` (instantané écrit à l'enregistrement des réglages) : une règle élargie par une nouvelle version du serveur (ex. clubs français à
 * l'international) s'applique donc aux réglages DÉJÀ enregistrés, sans que l'appareil les renvoie. Pseudo-compétition « agenda » : appareil servi par l'agenda publié.
 * Les appareils sans réglages valides, ou sans aucune cible, sont ignorés.
 */
export async function lireAbonnes(db, parseReglages) {
  const { results } = await db.prepare(
    'SELECT a.id AS id, a.jeton_fcm AS jeton, r.json AS json, r.maj_le AS maj FROM appareils a JOIN reglages r ON r.appareil_id = a.id LIMIT 10000').all();
  const parComp = new Map();
  for (const l of results || []) {
    const reglages = parseReglages(l.json);
    if (!reglages) continue;
    const comps = competitionsAbonnees(reglages);
    if (suitAgenda(reglages)) comps.push('agenda');
    if (suitTransferts(reglages)) comps.push('transferts');   // pseudo-compétition : alertes de transferts seules (aucun relevé de match)
    if (suitVelo(reglages)) comps.push('velo');               // pseudo-compétition : cyclisme (velo.js)
    if (suitPannes(reglages)) comps.push('pannes');           // pseudo-compétition : alertes de panne des collectes (pannes.js)
    for (const comp of comps) {
      if (!parComp.has(comp)) parComp.set(comp, []);
      parComp.get(comp).push({ id: l.id, jeton: l.jeton, reglages, maj: l.maj });
    }
  }
  return parComp;
}

export async function lireEtatsComp(db) {
  const { results } = await db.prepare('SELECT comp, prochain_releve, dernier_releve, en_direct, erreurs FROM competitions_etat').all();
  return new Map((results || []).map((r) => [r.comp, r]));
}

function ligneMatch(r) { return { ...r, notifies: JSON_LISTE(r.notifies), buts: JSON_LISTE(r.buts), rouges: JSON_LISTE(r.rouges) }; }
export async function lireMatchs(db, comp, jours) {
  const marques = jours.map(() => '?').join(',');
  const { results } = await db.prepare(`SELECT * FROM matchs_suivis WHERE comp = ? AND jour IN (${marques})`).bind(comp, ...jours).all();
  return new Map((results || []).map((r) => [r.id, ligneMatch(r)]));
}
export async function matchsNonTerminesDuJour(db, comp, jour) {
  const r = await db.prepare("SELECT COUNT(*) AS n FROM matchs_suivis WHERE comp = ? AND jour = ? AND statut IN ('pre','in')").bind(comp, jour).first();
  return (r && r.n) || 0;
}

export function requeteUpsertMatch(db, comp, jour, e) {
  return db.prepare(
    `INSERT INTO matchs_suivis (comp, id, jour, debut, statut, nom_statut, dom_id, ext_id, dom_nom, ext_nom, dom_abbr, ext_abbr, score_dom, score_ext, tab_dom, tab_ext, notifies, buts, rouges, buts_generiques, attente_depuis, compo_essai, maj_le, phase, dom_fr, ext_fr, sel)
     VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,?18,?19,?20,?21,?22,?23,?24,?25,?26,?27)
     ON CONFLICT(comp, id) DO UPDATE SET jour=?3, debut=?4, statut=?5, nom_statut=?6, dom_id=?7, ext_id=?8, dom_nom=?9, ext_nom=?10, dom_abbr=?11, ext_abbr=?12, score_dom=?13, score_ext=?14, tab_dom=?15, tab_ext=?16,
       notifies=?17, buts=?18, rouges=?19, buts_generiques=?20, attente_depuis=?21, compo_essai=?22, maj_le=?23, phase=?24, dom_fr=?25, ext_fr=?26, sel=?27`)
    .bind(comp, e.id, jour, e.debut, e.statut, e.nom_statut || '', e.dom_id, e.ext_id, e.dom_nom, e.ext_nom, e.dom_abbr, e.ext_abbr, e.score_dom, e.score_ext, e.tab_dom ?? null, e.tab_ext ?? null,
      JSON.stringify(e.notifies), JSON.stringify(e.buts), JSON.stringify(e.rouges), e.buts_generiques, e.attente_depuis ?? null, e.compo_essai ?? null, e.maj_le, e.phase ?? null, e.dom_fr ?? null, e.ext_fr ?? null, e.sel ?? null);
}

export const requeteEtatComp = (db, comp, prochain, maintenant, direct, erreurs) =>
  db.prepare('INSERT INTO competitions_etat (comp, prochain_releve, dernier_releve, en_direct, erreurs) VALUES (?1,?2,?3,?4,?5) ON CONFLICT(comp) DO UPDATE SET prochain_releve=?2, dernier_releve=?3, en_direct=?4, erreurs=?5')
    .bind(comp, prochain, maintenant, direct ? 1 : 0, erreurs);

export const requeteEnvoi = (db, appareilId, cle, prio, msg, maintenant) =>
  db.prepare('INSERT OR IGNORE INTO envois (appareil_id, cle, prio, titre, corps, data, cree_le) VALUES (?,?,?,?,?,?,?)')
    .bind(appareilId, cle, prio, msg.titre, msg.corps, JSON.stringify(msg.data), maintenant);

/** Envois à faire (les plus prioritaires d'abord), avec le jeton FCM de l'appareil. */
export async function lireEnvoisEnAttente(db, limite, maintenant, perimeApres) {
  await db.prepare("UPDATE envois SET etat = 'abandon', fini_le = ?1 WHERE etat = 'attente' AND (cree_le < ?2 OR essais >= 3)").bind(maintenant, maintenant - perimeApres).run();
  const { results } = await db.prepare(
    "SELECT e.id, e.appareil_id, e.titre, e.corps, e.data, e.cle, e.essais, a.jeton_fcm AS jeton, a.version_appli AS version FROM envois e JOIN appareils a ON a.id = e.appareil_id WHERE e.etat = 'attente' ORDER BY e.prio, e.id LIMIT ?").bind(limite).all();
  return results || [];
}
export async function compterEnvoisEnAttente(db) { const r = await db.prepare("SELECT COUNT(*) AS n FROM envois WHERE etat = 'attente'").first(); return (r && r.n) || 0; }

/** Alertes de transferts déjà mises en file ou envoyées (3 jours gardés ; le fichier publié ne porte que 48 h) : Set de `appareil|clé`. */
export async function lireTransfertsAnnonces(db) {
  const { results } = await db.prepare("SELECT appareil_id, cle FROM envois WHERE cle >= 'transfert:' AND cle < 'transfert;'").all();
  return new Set((results || []).map((r) => `${r.appareil_id}|${r.cle}`));
}
/** Alertes cyclisme déjà mises en file ou envoyées (une par course et par jour et par appareil) : Set de `appareil|clé`. */
export async function lireVeloAnnonces(db) {
  const { results } = await db.prepare("SELECT appareil_id, cle FROM envois WHERE cle >= 'velo:' AND cle < 'velo;'").all();
  return new Set((results || []).map((r) => `${r.appareil_id}|${r.cle}`));
}
/**
 * Alertes de panne déjà annoncées, et marque d'activation de chaque appareil (`panne:actif`) : Map appareil -> Map clé -> date. Ces lignes ne suivent pas la
 * purge de 3 jours (une panne qui dure ne doit pas être réannoncée).
 */
export async function lirePannesAnnoncees(db) {
  const { results } = await db.prepare("SELECT appareil_id, cle, cree_le FROM envois WHERE cle >= 'panne:' AND cle < 'panne;'").all();
  const m = new Map();
  for (const r of results || []) { if (!m.has(r.appareil_id)) m.set(r.appareil_id, new Map()); m.get(r.appareil_id).set(r.cle, r.cree_le); }
  return m;
}
/** Retient une alerte cyclisme pour le résumé du soir (table des résumés : titre et texte à la place des deux équipes). */
export const requeteResumeVelo = (db, appareilId, id, titre, texte, maintenant) =>
  db.prepare("INSERT OR IGNORE INTO resume_attente (appareil_id, comp, match_id, dom_nom, ext_nom, score_dom, score_ext, fin_le) VALUES (?,'velo',?,?,?,0,0,?)").bind(appareilId, id, titre, texte, maintenant);

/** Mouvement annoncé à l'intérieur d'une notification groupée : noté comme envoyé, sans envoi propre. */
export const requeteEnvoiGroupe = (db, appareilId, cle, maintenant) =>
  db.prepare("INSERT OR IGNORE INTO envois (appareil_id, cle, prio, titre, corps, data, cree_le, etat, fini_le) VALUES (?1,?2,2,'','','{}',?3,'envoye',?3)").bind(appareilId, cle, maintenant);

export const requeteEnvoiFait = (db, id, maintenant) => db.prepare("UPDATE envois SET etat = 'envoye', fini_le = ? WHERE id = ?").bind(maintenant, id);
export const requeteEnvoiEssai = (db, id) => db.prepare('UPDATE envois SET essais = essais + 1 WHERE id = ?').bind(id);
export const requeteSupprimerAppareil = (db, id) => [
  db.prepare('DELETE FROM envois WHERE appareil_id = ?').bind(id), db.prepare('DELETE FROM resume_attente WHERE appareil_id = ?').bind(id), db.prepare('DELETE FROM abonnements_comp WHERE appareil_id = ?').bind(id),
  db.prepare('DELETE FROM reglages WHERE appareil_id = ?').bind(id), db.prepare('DELETE FROM appareils WHERE id = ?').bind(id)];

export const requeteJournal = (db, t, niveau, msg) => db.prepare('INSERT INTO journal (t, niveau, msg) VALUES (?,?,?)').bind(t, niveau, String(msg).slice(0, 400));

/** Nettoyage (au plus une fois par heure) : journal et envois de plus de 3 jours (alertes de panne : 400 jours, marque d'activation gardée), résumés envoyés depuis plus de 3 jours ou jamais envoyés depuis 24 h, matchs de plus de 3 jours, matchs jamais terminés depuis 8 h. */
export async function purger(db, maintenant) {
  const J3 = maintenant - 3 * 86_400_000;
  await db.batch([
    db.prepare('DELETE FROM journal WHERE t < ?').bind(J3),
    db.prepare("DELETE FROM envois WHERE etat != 'attente' AND cree_le < ?1 AND cle != 'panne:actif' AND (cle < 'panne:' OR cle >= 'panne;' OR cree_le < ?2)").bind(J3, maintenant - 400 * 86_400_000),
    db.prepare('DELETE FROM matchs_suivis WHERE debut < ?').bind(J3),
    db.prepare('DELETE FROM resume_attente WHERE (envoye_le IS NOT NULL AND envoye_le < ?1) OR (envoye_le IS NULL AND fin_le < ?2)').bind(J3, maintenant - 86_400_000),
    db.prepare("UPDATE matchs_suivis SET statut = 'post' WHERE statut IN ('pre','in') AND debut < ?").bind(maintenant - 8 * 3600_000),
  ]);
}

// ---- Résumé groupé « nouveaux résultats » ----
/** Retient la fin d'un match pour le résumé d'un appareil (INSERT OR IGNORE : un match n'entre qu'une fois). `e` = ligne d'état du match. */
export const requeteResumeAjout = (db, appareilId, comp, e, maintenant) =>
  db.prepare('INSERT OR IGNORE INTO resume_attente (appareil_id, comp, match_id, dom_nom, ext_nom, score_dom, score_ext, tab_dom, tab_ext, fin_le) VALUES (?,?,?,?,?,?,?,?,?,?)')
    .bind(appareilId, comp, e.id, e.dom_nom, e.ext_nom, e.score_dom, e.score_ext, e.tab_dom ?? null, e.tab_ext ?? null, maintenant);
export async function lireResumesEnAttente(db) {
  const { results } = await db.prepare('SELECT * FROM resume_attente WHERE envoye_le IS NULL ORDER BY fin_le LIMIT 2000').all();
  return results || [];
}
export const requeteResumesEnvoyes = (db, appareilId, lignes, maintenant) => lignes.map((l) =>
  db.prepare('UPDATE resume_attente SET envoye_le = ? WHERE appareil_id = ? AND comp = ? AND match_id = ?').bind(maintenant, appareilId, l.comp, l.match_id));
/** Matchs en cours, ou qui commencent dans `avantMs` (ou ont commencé il y a moins de 3 h sans être vus « en cours »), pour savoir si un résumé doit attendre. */
export async function lireMatchsActifs(db, maintenant, avantMs) {
  const { results } = await db.prepare(
    "SELECT comp, id, debut, statut, dom_id, ext_id, dom_abbr, ext_abbr, phase, dom_fr, ext_fr, sel FROM matchs_suivis WHERE (statut = 'in' AND debut > ?1) OR (statut = 'pre' AND debut <= ?2 AND debut > ?3)")
    .bind(maintenant - 8 * 3600_000, maintenant + avantMs, maintenant - 3 * 3600_000).all();
  return results || [];
}

/** Matchs (comp, id ESPN) dont la fin a déjà été DÉCIDÉE par le relevé ESPN (clé `fin` dans `notifies`, même si elle n'a rien envoyé : silence, niveau) : Set de `comp:id`. */
export async function lireFinsDecidees(db, paires) {
  const res = new Set();
  const uniques = [...new Set(paires.map((p) => p.id))];
  if (!uniques.length) return res;
  const { results } = await db.prepare(`SELECT comp, id, notifies FROM matchs_suivis WHERE id IN (${uniques.map(() => '?').join(',')})`).bind(...uniques).all();
  for (const r of results || []) if (JSON_LISTE(r.notifies).includes('fin')) res.add(`${r.comp}:${r.id}`);
  return res;
}
