// Alertes CYCLISME (23/12/2026) : le pipeline vélo publie `data/evenements.json` (courses-cyclistes, evenements.py : alertes de 48 h avec leurs faits déjà
// rédigés, profils « Français » et catégories). Le serveur ne fait que FILTRER selon `reglages.velo` et ASSEMBLER les textes. Même principe que transferts.js :
// lecture toutes les 10 minutes (une petite requête), seulement si un appareil le demande ; une notification par course et par jour et par appareil
// (clé `velo:<course>:<date>`) ; heures de silence : rien en file, repris à la fin ; au-delà de GROUPE_DES, une seule notification groupée.
import * as S from './stockage.js';
import { enSilence } from './decision.js';
import { lienVelo } from './messages.js';
import { FAITS_VELO_PAR_DEFAUT, FAITS_COUREUR_PAR_DEFAUT, ORDRE_NIVEAU } from './reglages.js';
import { jourParis } from './temps.js';

export const PAS_MIN = 10;                       // relevé aux minutes 6, 16, 26…
export const MARGE_REGLAGES_MS = 2 * 3600_000;
export const FENETRE_MS = 48 * 3600_000;
export const GROUPE_DES = 4;
export const TAILLE_MAX_FICHIER = 600_000;
const CORPS_MAX = 240;
const ROLES = { victoire_fr: ['victoire'], podium_fr: ['podium', 'victoire'], general_fr: ['general'], maillot_fr: ['maillot'], final: ['final'], abandon_fr: ['abandon'] };

const texte = (x, n = 200) => (typeof x === 'string' ? x.trim().slice(0, n) : '');

/** Alertes lisibles du fichier publié, publiées depuis moins de 48 h. */
export function lireAlertes(json, maintenant) {
  return (json && json.version === 1 && Array.isArray(json.alertes) ? json.alertes : []).filter((a) => a && typeof a.id === 'string' && a.id.length <= 80 && texte(a.titre)
    && typeof a.d === 'string' && Array.isArray(a.faits) && a.faits.some((f) => f && texte(f.texte))
    && Date.parse(a.vu) > maintenant - FENETRE_MS && Date.parse(a.vu) <= maintenant + 3600_000);
}

/** Faits retenus par UNE règle pour une alerte (liste vide : la règle ne la retient pas). */
function retenus(g, a) {
  const faits = a.faits.filter((f) => f && texte(f.texte));
  if (g.cible === 'francais') {
    return Array.isArray(a.profils) && a.profils.includes(g.profil) ? faits.filter((f) => f.t !== 'abandon_fr' && f.t !== 'rappel') : [];
  }
  if (g.niveau === 'score_final' && !a.fin) return [];
  if (g.cible === 'coureur') {
    const roles = (a.c && Array.isArray(a.c[g.id]) && a.c[g.id]) || [];
    const voulus = g.faits || FAITS_COUREUR_PAR_DEFAUT;
    const rappel = voulus.includes('rappel') ? faits.filter((f) => f.t === 'rappel' && (f.coureurs || []).includes(g.id)) : [];
    const ok = voulus.some((f) => (f === 'resultat' ? roles.length > 0 : (ROLES[f] || []).some((r) => roles.includes(r))));
    if (!ok) return rappel;
    const res = faits.filter((f) => f.t === 'resultat' || f.t === 'final' || (f.coureurs || []).includes(g.id));
    if (roles.includes('abandon') && a.n && texte(a.n[g.id])) res.push({ t: 'abandon_fr', texte: `Abandon : ${texte(a.n[g.id], 60)}` });
    return res;
  }
  if (g.cible === 'course' ? a.k !== g.id : !(Array.isArray(a.tags) && a.tags.includes(g.id))) return [];
  const voulus = g.faits || FAITS_VELO_PAR_DEFAUT;
  const choisis = faits.filter((f) => voulus.includes(f.t) || (g.niveau === 'score_final' && f.t === 'resultat' && voulus.includes('final')));
  return choisis.length ? faits.filter((f) => choisis.includes(f) || f.t === 'meilleur_francais') : [];
}

/** Décision pour un appareil : { niveau, faits } (niveau le plus détaillé gagnant, faits réunis) ou null. */
export function decider(regles, a) {
  let niveau = 'aucune';
  const choisis = new Set();
  for (const g of regles) {
    if (g.niveau === 'aucune') continue;
    const l = retenus(g, a);
    if (!l.length) continue;
    if (ORDRE_NIVEAU[g.niveau] > ORDRE_NIVEAU[niveau]) niveau = g.niveau;
    for (const f of l) choisis.add(f);
  }
  if (niveau === 'aucune') return null;
  const ordre = [...a.faits, ...[...choisis].filter((f) => !a.faits.includes(f))];
  return { niveau, faits: ordre.filter((f) => choisis.has(f)) };
}

/** Corps : les faits dans l'ordre publié ; un fait déjà contenu dans le résultat ou le classement final (`r`) n'est pas répété. */
export function assembler(faits, max = CORPS_MAX) {
  const porteurs = faits.some((f) => f.t === 'resultat' || f.t === 'final');
  let corps = '';
  for (const f of faits) {
    if (f.r && porteurs) continue;
    const t = texte(f.texte);
    const suite = corps ? `${corps} · ${t}` : t;
    if (corps && suite.length > max) break;
    corps = suite;
  }
  return corps.slice(0, max);
}

export function composer(a, faits, lienPage) {
  return { titre: texte(a.titre, 100), corps: assembler(faits), data: { type: 'velo', match_id: a.id, lien: lienVelo(a.id, lienPage) } };
}
export function composerGroupe(liste, lienPage) {
  const l = liste.slice(0, 5).map(({ a, faits }) => `${texte(a.titre, 60)} : ${assembler(faits.slice(0, 1), 90)}`);
  if (liste.length > 5) l.push(`et ${liste.length - 5} ${liste.length - 5 > 1 ? 'autres' : 'autre'}`);
  return { titre: `Cyclisme : ${liste.length} résultats`, corps: l.join('\n').slice(0, 300), data: { type: 'velo', match_id: `groupe-${liste[0].a.id}`, lien: lienPage } };
}

export const cleEnvoi = (a) => `velo:${a.id.split(':')[0]}:${a.id.endsWith(':rappel') ? 'rappel:' : ''}${a.d}`;
export const heureDuReleve = (maintenant) => new Date(maintenant).getUTCMinutes() % PAS_MIN === 6;

/** Relevé et mise en file. `devices` = appareils qui ont des règles cyclisme. */
export async function traiterVelo({ env, db, devices, fetchFn, budget, maintenant, minutes, bilan }) {
  const prets = devices.filter((d) => !enSilence(d.reglages.silence, minutes));
  if (!env.VELO_URL || !prets.length || !heureDuReleve(maintenant) || !budget.peutLire(80_000) || !budget.reserverFetch(1)) return;
  const r = await fetchFn(`${env.VELO_URL}?t=${Math.floor(maintenant / (PAS_MIN * 60_000))}`, { headers: { accept: 'application/json', 'user-agent': 'football-notifs/1.0' } });
  if (!r.ok) { await r.text().catch(() => ''); if (r.status === 404) return; throw new Error(`HTTP ${r.status}`); }
  const t = await r.text(); budget.noterOctets(t.length);
  if (t.length > TAILLE_MAX_FICHIER) throw new Error('fichier trop volumineux');
  const aujourdhui = jourParis(maintenant);
  const alertes = lireAlertes(JSON.parse(t), maintenant).filter((a) => !a.id.endsWith(':rappel') || a.d >= aujourdhui);
  if (!alertes.length) return;
  const annonces = await S.lireVeloAnnonces(db); budget.noterD1();
  const ecritures = [];
  for (const d of prets) {
    const liste = [], pris = new Set();
    for (const a of alertes) {
      const cle = cleEnvoi(a);
      if (Date.parse(a.vu) < (d.maj || 0) - MARGE_REGLAGES_MS || annonces.has(`${d.id}|${cle}`) || pris.has(cle)) continue;
      const x = decider(d.reglages.velo.regles, a);
      if (!x) continue;
      pris.add(cle);
      if (x.niveau === 'resume') { ecritures.push(S.requeteResumeVelo(db, d.id, a.id, texte(a.titre, 100), assembler(x.faits, 120), maintenant)); bilan.resumes++; } else liste.push({ a, faits: x.faits, cle });
    }
    if (!liste.length) continue;
    bilan.velo = (bilan.velo || 0) + liste.length;
    if (liste.length <= GROUPE_DES) for (const { a, faits, cle } of liste) ecritures.push(S.requeteEnvoi(db, d.id, cle, 2, composer(a, faits, env.LIEN_PAGE), maintenant));
    else {
      ecritures.push(S.requeteEnvoi(db, d.id, `velo-groupe:${maintenant}`, 2, composerGroupe(liste, env.LIEN_PAGE), maintenant));
      for (const { cle } of liste) ecritures.push(S.requeteEnvoiGroupe(db, d.id, cle, maintenant));
    }
  }
  for (let i = 0; i < ecritures.length; i += 100) await db.batch(ecritures.slice(i, i + 100));
}
