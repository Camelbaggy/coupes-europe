// Modèle de réglages de notification, VERSION 2 (documenté dans docs/application_android.md). Validation stricte : un champ inconnu, un type
// faux ou une taille hors limite refuse tout le document (aucune correction silencieuse).
//
// {
//   "version": 2,
//   "regles": [                                         // une règle = une CIBLE + un NIVEAU
//     { "type": "equipe", "id": "espn-166", "comps": ["liga", "ucl"], "niveau": "detail", "evenements": ["but", "fin"] },   // id de fiche ; `comps` = où relever l'équipe
//     { "type": "joueur", "id": "espn-231828", "comps": ["liga"], "niveau": "detail", "evenements": ["but"] },              // buts et cartons rouges seulement
//     { "type": "competition", "comp": "ucl", "phase": "toutes", "niveau": "resume" },                                     // phase : "toutes" | "finale" (matchs à élimination directe)
//     { "type": "francais_continental", "niveau": "detail", "evenements": ["but", "fin"] },                                // clubs français à l'international (toutes les compétitions de clubs : slugs.CLUBS_INTERNATIONAUX)
//     { "type": "equipe_france", "niveau": "score_final" }                                                                 // équipe de France, toutes compétitions de sélections (slugs.SELECTIONS_INTERNATIONALES)
//   ],
//   "silence": { "debut": "23:00", "fin": "07:00" }                                                                        // facultatif, heure de Paris
// }
// Niveaux : `detail` (événements choisis PAR RÈGLE parmi EVENEMENTS), `score_final` (une notification au coup de sifflet final), `resume` (notification
// groupée « nouveaux résultats »), `aucune` (règle gardée mais sans effet). `evenements` n'existe que pour `detail`.
// Un document de version 1 (réglages antérieurs : competitions / equipes / joueurs / francais_continental / evenements / resultat_seulement)
// est accepté et MIGRÉ automatiquement (`migrerV1`) : le serveur ne renvoie et ne conserve que la version 2.
import { SLUG_ESPN, compConnue, compSuivable, CLUBS_INTERNATIONAUX, SELECTIONS_INTERNATIONALES } from './slugs.js';
import { hmEnMinutes } from './temps.js';

export const VERSION_REGLAGES = 2;
export const TAILLE_MAX = 64 * 1024;
export const LIMITES = { competitions: 60, equipes: 100, joueurs: 200, comps_par_cible: 12, regles: 400 };
export const EVENEMENTS = ['coup_envoi', 'but', 'mi_temps', 'fin', 'carton_rouge', 'compositions', 'rappel'];
export const EVENEMENTS_JOUEUR = ['but', 'carton_rouge'];
export const NIVEAUX = ['detail', 'score_final', 'resume', 'aucune'];
export const TYPES_REGLE = ['equipe', 'joueur', 'competition', 'francais_continental', 'equipe_france'];
export const PHASES = ['toutes', 'finale'];
// Événements d'une règle détaillée écrite sans `evenements` (but et résultat final ; les joueurs : leurs buts).
export const EVENEMENTS_PAR_DEFAUT = ['but', 'fin'];
export const EVENEMENTS_JOUEUR_PAR_DEFAUT = ['but'];
// Coupes relevées par défaut pour une équipe ou un joueur sans indication `comps` (les ids UEFA sont ceux des clubs de coupes d'Europe).
export const COMPS_PAR_DEFAUT = ['ucl', 'uel', 'uecl'];

const ID_EQUIPE = /^(espn-\d{1,9}|fm-\d{1,9}|\d{1,9}|[A-Z]{3})$/;
const ID_JOUEUR = /^(espn-\d{1,9}|fm-\d{1,9}|\d{1,9})$/;

// Alertes de transferts (facultatif) : identifiants de fiche des clubs et des joueurs favoris, rapprochés des identifiants PROUVÉS du fichier publié (transferts.js).
export const LIMITES_TRANSFERTS = { equipes: 150, joueurs: 800 };
const ID_FICHE = /^[A-Za-z0-9][\w.-]{0,39}$/;
function transfertsValides(x, erreurs) {
  if (!estObjet(x)) { erreurs.push('transferts : objet attendu'); return null; }
  for (const k of Object.keys(x)) if (!LIMITES_TRANSFERTS[k]) erreurs.push(`transferts : champ inconnu « ${k.slice(0, 24)} »`);
  const r = { equipes: [], joueurs: [] };
  for (const k of ['equipes', 'joueurs']) {
    if (x[k] === undefined) continue;
    if (!Array.isArray(x[k])) erreurs.push(`transferts.${k} : tableau attendu`);
    else if (x[k].length > LIMITES_TRANSFERTS[k]) erreurs.push(`transferts.${k} : ${LIMITES_TRANSFERTS[k]} éléments au plus`);
    else if (x[k].some((i) => typeof i !== 'string' || !ID_FICHE.test(i))) erreurs.push(`transferts.${k} : identifiant invalide`);
    else r[k] = [...new Set(x[k])];
  }
  return r.equipes.length || r.joueurs.length ? r : null;
}
export const suitTransferts = (r) => !!r.transferts;

// Alertes de panne des collectes (facultatif, pannes.js) : `pannes: true` ; absent ou false = aucune alerte.
export const suitPannes = (r) => r.pannes === true;

// Cyclisme (facultatif, velo.js) : champ ABSENT = valeur déjà enregistrée conservée (un ancien écran n'efface rien) ; effacement par `velo: { regles: [] }`.
//   { "cible": "francais", "profil": "essentiel" | "francais" | "passionne", "niveau": "detail" }         // profils calculés par le pipeline (défaut : "francais")
//   { "cible": "course", "id": "tour de france|FRA", "niveau": "detail", "faits": [...] }                 // id = clé d'édition (`cleEdition` de la page cyclisme)
//   { "cible": "categorie", "id": "grand_tour" | "monument" | "championnat" | "wt" | "pro" | "fdj", "niveau": "score_final" }
//   { "cible": "coureur", "id": "<rider_id>", "niveau": "detail", "faits": ["victoire_fr", "podium_fr"] } // `*_fr` = le coureur visé, quelle que soit sa nationalité
export const LIMITE_REGLES_VELO = 200;
export const CATEGORIES_VELO = ['grand_tour', 'monument', 'championnat', 'wt', 'pro', 'fdj'];
export const PROFILS_VELO = ['essentiel', 'francais', 'passionne'];
export const FAITS_VELO = ['resultat', 'victoire_fr', 'podium_fr', 'general_fr', 'maillot_fr', 'final', 'abandon_fr', 'rappel'];
export const FAITS_VELO_PAR_DEFAUT = ['resultat', 'victoire_fr', 'podium_fr', 'general_fr', 'maillot_fr', 'final'];
export const FAITS_COUREUR_PAR_DEFAUT = ['victoire_fr', 'podium_fr'];
export const ID_COURSE_VELO = /^[^\u0000-\u001f|]{1,100}\|[A-Z]{3}$/;
export const ID_COUREUR_VELO = /^[a-z0-9-]{3,80}$/;
const CHAMPS_VELO = { francais: ['cible', 'profil', 'niveau'], course: ['cible', 'id', 'niveau', 'faits'], categorie: ['cible', 'id', 'niveau', 'faits'], coureur: ['cible', 'id', 'niveau', 'faits'] };

function regleVelo(g, ch, erreurs) {
  if (!estObjet(g) || !Object.hasOwn(CHAMPS_VELO, g.cible)) { erreurs.push(`${ch}.cible : francais, course, categorie ou coureur`); return null; }
  const inconnu = Object.keys(g).find((k) => !CHAMPS_VELO[g.cible].includes(k));
  if (inconnu) erreurs.push(`${ch} : champ inconnu « ${inconnu.slice(0, 24)} »`);
  if (!NIVEAUX.includes(g.niveau)) { erreurs.push(`${ch}.niveau : detail, score_final, resume ou aucune`); return null; }
  const r = { cible: g.cible };
  if (g.cible === 'francais') {
    if (g.profil !== undefined && !PROFILS_VELO.includes(g.profil)) { erreurs.push(`${ch}.profil : essentiel, francais ou passionne`); return null; }
    r.profil = g.profil || 'francais';
  } else {
    const ok = typeof g.id === 'string' && (g.cible === 'categorie' ? CATEGORIES_VELO.includes(g.id) : (g.cible === 'course' ? ID_COURSE_VELO : ID_COUREUR_VELO).test(g.id));
    if (!ok) { erreurs.push(`${ch}.id : identifiant invalide`); return null; }
    r.id = g.id;
  }
  r.niveau = g.niveau;
  if (g.faits !== undefined && g.cible !== 'francais') {
    if (!Array.isArray(g.faits) || g.faits.some((f) => !FAITS_VELO.includes(f))) erreurs.push(`${ch}.faits : fait inconnu`);
    else r.faits = FAITS_VELO.filter((f) => g.faits.includes(f));
  }
  return r;
}

function veloValide(x, erreurs) {
  if (!estObjet(x) || !Array.isArray(x.regles) || Object.keys(x).some((k) => k !== 'regles')) { erreurs.push('velo : { regles: [...] } attendu'); return null; }
  if (x.regles.length > LIMITE_REGLES_VELO) { erreurs.push(`velo.regles : ${LIMITE_REGLES_VELO} règles au plus`); return null; }
  const vues = new Set(), regles = [];
  x.regles.forEach((g, i) => {
    const v = regleVelo(g, `velo.regles[${i}]`, erreurs);
    if (!v) return;
    const cle = `${v.cible}:${v.id || ''}`;
    if (vues.has(cle)) erreurs.push(`velo.regles[${i}] : cible en double`);
    else { vues.add(cle); regles.push(v); }
  });
  return { regles };   // `{ regles: [] }` est gardé : « effacé » se distingue de « jamais réglé »
}
export const suitVelo = (r) => !!r.velo && r.velo.regles.some((g) => g.niveau !== 'aucune');

export function reglagesParDefaut() { return { version: VERSION_REGLAGES, regles: [], silence: null }; }

const estObjet = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);

function listeComps(x, chemin, erreurs, max) {
  if (!Array.isArray(x)) { erreurs.push(`${chemin} : tableau attendu`); return []; }
  if (x.length > max) { erreurs.push(`${chemin} : ${max} éléments au plus`); return []; }
  const vus = [];
  for (const k of x) {
    if (typeof k !== 'string' || !compConnue(k)) { erreurs.push(`${chemin} : compétition inconnue (${typeof k === 'string' ? k.slice(0, 24) : typeof k})`); continue; }
    if (!vus.includes(k)) vus.push(k);
  }
  return vus;
}

function silenceValide(s, erreurs) {
  if (!estObjet(s) || Object.keys(s).some((k) => k !== 'debut' && k !== 'fin')) { erreurs.push('silence : { debut, fin } attendu'); return null; }
  if (hmEnMinutes(s.debut) === null || hmEnMinutes(s.fin) === null) { erreurs.push('silence : heures au format HH:MM'); return null; }
  if (s.debut === s.fin) { erreurs.push('silence : début et fin identiques'); return null; }
  return { debut: s.debut, fin: s.fin };
}

// ---------------------------------------------------------------------------------------------------------------------------------------------
// Version 2
// ---------------------------------------------------------------------------------------------------------------------------------------------
const CHAMPS_REGLE = {
  equipe: ['type', 'id', 'comps', 'niveau', 'evenements'], joueur: ['type', 'id', 'comps', 'niveau', 'evenements'],
  competition: ['type', 'comp', 'phase', 'niveau', 'evenements'], francais_continental: ['type', 'niveau', 'evenements'], equipe_france: ['type', 'niveau', 'evenements'],
};

function evenementsRegle(g, ch, type, erreurs) {
  if (g.niveau !== 'detail') { if (g.evenements !== undefined) erreurs.push(`${ch}.evenements : réservé au niveau « detail »`); return undefined; }
  const permis = type === 'joueur' ? EVENEMENTS_JOUEUR : EVENEMENTS;
  const defaut = type === 'joueur' ? EVENEMENTS_JOUEUR_PAR_DEFAUT : EVENEMENTS_PAR_DEFAUT;
  if (g.evenements === undefined) return [...defaut];
  if (!Array.isArray(g.evenements)) { erreurs.push(`${ch}.evenements : tableau attendu`); return [...defaut]; }
  const vus = new Set();
  for (const k of g.evenements) {
    if (typeof k !== 'string' || !permis.includes(k)) erreurs.push(`${ch}.evenements : événement inconnu${type === 'joueur' ? ' pour un joueur' : ''} (${typeof k === 'string' ? k.slice(0, 24) : typeof k})`);
    else vus.add(k);
  }
  return permis.filter((k) => vus.has(k));   // ordre canonique
}

function regleValide(g, i, erreurs) {
  const ch = `regles[${i}]`;
  if (!estObjet(g)) { erreurs.push(`${ch} : objet attendu`); return null; }
  if (typeof g.type !== 'string' || !TYPES_REGLE.includes(g.type)) { erreurs.push(`${ch}.type : type inconnu`); return null; }
  const inconnus = Object.keys(g).filter((k) => !CHAMPS_REGLE[g.type].includes(k));
  if (inconnus.length) erreurs.push(`${ch} : champ inconnu « ${inconnus[0].slice(0, 24)} »`);
  if (typeof g.niveau !== 'string' || !NIVEAUX.includes(g.niveau)) { erreurs.push(`${ch}.niveau : detail, score_final, resume ou aucune`); return null; }
  if (g.type === 'joueur' && g.niveau !== 'detail' && g.niveau !== 'aucune') { erreurs.push(`${ch}.niveau : un joueur est « detail » ou « aucune »`); return null; }
  const r = { type: g.type };
  if (g.type === 'equipe' || g.type === 'joueur') {
    const regId = g.type === 'equipe' ? ID_EQUIPE : ID_JOUEUR;
    if (typeof g.id !== 'string' || !regId.test(g.id)) { erreurs.push(`${ch}.id : identifiant invalide`); return null; }
    r.id = g.id;
    r.comps = g.comps === undefined ? [] : listeComps(g.comps, `${ch}.comps`, erreurs, LIMITES.comps_par_cible);
  } else if (g.type === 'competition') {
    if (typeof g.comp !== 'string' || !compSuivable(g.comp)) { erreurs.push(`${ch}.comp : compétition inconnue`); return null; }
    r.comp = g.comp;
    if (g.phase !== undefined && !PHASES.includes(g.phase)) { erreurs.push(`${ch}.phase : toutes ou finale`); return null; }
    r.phase = g.phase || 'toutes';
  }
  r.niveau = g.niveau;
  const ev = evenementsRegle(g, ch, g.type, erreurs);
  if (ev) r.evenements = ev;
  return r;
}

const cleRegle = (r) => `${r.type}:${r.id || r.comp || ''}`;

// Cibles SANS direct : compétition que l'agenda seul couvre, équipe FotMob (`fm-<n>`). Résultats différés d'environ 30 minutes (agenda publié), donc ni détail ni
// événement en cours de match : une règle « detail » sur une telle cible est ABAISSÉE à « score_final » (avertissement renvoyé, jamais de refus du document).
export const equipeFotmob = (id) => /^fm-\d/.test(String(id));
export const cibleEnDirect = (g) => (g.type === 'competition' ? compConnue(g.comp) : g.type === 'equipe' ? !equipeFotmob(g.id) : true);
/**
 * La règle peut avoir besoin de l'agenda pour être servie : compétition de l'agenda seul, équipe FotMob, ou identifiant UEFA numérique (club « UEFA seul » : le
 * relevé ESPN ne le reconnaît que si une correspondance est publiée). Les autres cibles (ESPN, sélections, clubs français, équipe de France) sont servies en direct.
 */
export const regleAgenda = (g) => g.niveau !== 'aucune' && ((g.type === 'competition' && !compConnue(g.comp)) || (g.type === 'equipe' && (equipeFotmob(g.id) || /^\d+$/.test(g.id))));
export const suitAgenda = (r) => r.regles.some(regleAgenda);

function validerV2(brut) {
  const erreurs = [], avertissements = [];
  for (const k of Object.keys(brut)) if (!['version', 'regles', 'silence', 'transferts', 'velo', 'pannes'].includes(k)) erreurs.push(`champ inconnu « ${k.slice(0, 24)} »`);
  const r = reglagesParDefaut();
  if (brut.regles !== undefined) {
    if (!Array.isArray(brut.regles)) erreurs.push('regles : tableau attendu');
    else if (brut.regles.length > LIMITES.regles) erreurs.push(`regles : ${LIMITES.regles} règles au plus`);
    else {
      const vues = new Set(), nb = { equipe: 0, joueur: 0, competition: 0 };
      brut.regles.forEach((g, i) => {
        const v = regleValide(g, i, erreurs);
        if (!v) return;
        if (vues.has(cleRegle(v))) { erreurs.push(`regles[${i}] : cible en double`); return; }
        vues.add(cleRegle(v));
        if (nb[v.type] !== undefined && ++nb[v.type] > LIMITES[v.type === 'equipe' ? 'equipes' : v.type === 'joueur' ? 'joueurs' : 'competitions']) { erreurs.push(`regles : trop de règles de type « ${v.type} »`); return; }
        if (v.niveau === 'detail' && !cibleEnDirect(v)) {
          avertissements.push(`regles[${i}] : « ${v.id || v.comp} » est suivi par l'agenda publié (résultats différés d'environ 30 minutes, pas de direct) : niveau « detail » abaissé à « score_final »`);
          v.niveau = 'score_final'; delete v.evenements;
        }
        r.regles.push(v);
      });
    }
  }
  if (brut.silence !== undefined && brut.silence !== null) r.silence = silenceValide(brut.silence, erreurs);
  if (brut.transferts !== undefined && brut.transferts !== null) { const t = transfertsValides(brut.transferts, erreurs); if (t) r.transferts = t; }
  if (brut.pannes !== undefined && brut.pannes !== null) { if (typeof brut.pannes !== 'boolean') erreurs.push('pannes : booléen attendu'); else if (brut.pannes) r.pannes = true; }
  if (brut.velo !== undefined && brut.velo !== null) { const v = veloValide(brut.velo, erreurs); if (v) r.velo = v; }
  return erreurs.length ? { ok: false, erreurs: erreurs.slice(0, 20) } : { ok: true, reglages: r, avertissements };
}

// ---------------------------------------------------------------------------------------------------------------------------------------------
// Version 1 (lue seulement, puis migrée)
// ---------------------------------------------------------------------------------------------------------------------------------------------
function ciblesV1(x, chemin, regId, max, erreurs) {
  if (!Array.isArray(x)) { erreurs.push(`${chemin} : tableau attendu`); return []; }
  if (x.length > max) { erreurs.push(`${chemin} : ${max} éléments au plus`); return []; }
  const res = [];
  x.forEach((el, i) => {
    let id, comps = [];
    if (typeof el === 'string') id = el;
    else if (estObjet(el)) {
      const inconnus = Object.keys(el).filter((k) => k !== 'id' && k !== 'comps');
      if (inconnus.length) erreurs.push(`${chemin}[${i}] : champ inconnu « ${inconnus[0].slice(0, 24)} »`);
      id = el.id;
      if (el.comps !== undefined) comps = listeComps(el.comps, `${chemin}[${i}].comps`, erreurs, LIMITES.comps_par_cible);
    } else { erreurs.push(`${chemin}[${i}] : chaîne ou objet attendu`); return; }
    if (typeof id !== 'string' || !regId.test(id)) { erreurs.push(`${chemin}[${i}].id : identifiant invalide`); return; }
    if (!res.some((r) => r.id === id)) res.push({ id, comps });
  });
  return res;
}

function validerV1(brut) {
  const erreurs = [];
  const permis = ['version', 'competitions', 'equipes', 'joueurs', 'francais_continental', 'evenements', 'resultat_seulement', 'silence'];
  for (const k of Object.keys(brut)) if (!permis.includes(k)) erreurs.push(`champ inconnu « ${k.slice(0, 24)} »`);
  const r = {
    competitions: [], equipes: [], joueurs: [], francais_continental: false,
    evenements: { coup_envoi: false, but: true, mi_temps: false, fin: true, carton_rouge: false, compositions: false, rappel: false }, resultat_seulement: false, silence: null,
  };
  if (brut.competitions !== undefined) r.competitions = listeComps(brut.competitions, 'competitions', erreurs, LIMITES.competitions);
  if (brut.equipes !== undefined) r.equipes = ciblesV1(brut.equipes, 'equipes', ID_EQUIPE, LIMITES.equipes, erreurs);
  if (brut.joueurs !== undefined) r.joueurs = ciblesV1(brut.joueurs, 'joueurs', ID_JOUEUR, LIMITES.joueurs, erreurs);
  for (const k of ['francais_continental', 'resultat_seulement']) {
    if (brut[k] !== undefined) { if (typeof brut[k] !== 'boolean') erreurs.push(`${k} : booléen attendu`); else r[k] = brut[k]; }
  }
  if (brut.evenements !== undefined) {
    if (!estObjet(brut.evenements)) erreurs.push('evenements : objet attendu');
    else {
      for (const [k, v] of Object.entries(brut.evenements)) {
        if (!EVENEMENTS.includes(k)) erreurs.push(`evenements : champ inconnu « ${k.slice(0, 24)} »`);
        else if (typeof v !== 'boolean') erreurs.push(`evenements.${k} : booléen attendu`);
        else r.evenements[k] = v;
      }
    }
  }
  if (brut.silence !== undefined && brut.silence !== null) r.silence = silenceValide(brut.silence, erreurs);
  return erreurs.length ? { ok: false, erreurs: erreurs.slice(0, 20) } : { ok: true, reglages: r };
}

/**
 * Migration v1 -> v2 (réglages v1 DÉJÀ validés). Même comportement qu'avant : toutes les cibles au même niveau, « résultat seulement » = `score_final`,
 * événements décochés partout = `aucune` ; un joueur ne notifie que ses buts et rouges (donc rien en « résultat seulement ») ; l'option française
 * devient deux règles (clubs français + équipe de France).
 */
export function migrerV1(r1) {
  const evs = EVENEMENTS.filter((k) => r1.evenements[k]);
  const niveau = r1.resultat_seulement ? 'score_final' : evs.length ? 'detail' : 'aucune';
  const avec = (g, n, ev) => { const o = { ...g, niveau: n }; if (n === 'detail') o.evenements = ev; return o; };
  const regles = [];
  for (const k of r1.competitions) regles.push(avec({ type: 'competition', comp: k, phase: 'toutes' }, niveau, evs));
  for (const t of r1.equipes) regles.push(avec({ type: 'equipe', id: t.id, comps: t.comps }, niveau, evs));
  const evJ = EVENEMENTS_JOUEUR.filter((k) => r1.evenements[k]);
  const nivJ = r1.resultat_seulement || !evJ.length ? 'aucune' : 'detail';
  for (const t of r1.joueurs) regles.push(avec({ type: 'joueur', id: t.id, comps: t.comps }, nivJ, evJ));
  if (r1.francais_continental) { regles.push(avec({ type: 'francais_continental' }, niveau, evs)); regles.push(avec({ type: 'equipe_france' }, niveau, evs)); }
  return { version: VERSION_REGLAGES, regles, silence: r1.silence };
}

/**
 * Valide un document de réglages (version 2, ou version 1 migrée). Renvoie { ok: true, reglages (toujours en version 2), migre? } ou { ok: false, erreurs: [...] }.
 */
export function validerReglages(brut) {
  if (!estObjet(brut)) return { ok: false, erreurs: ['le document doit être un objet JSON'] };
  if (brut.version === 1) {
    const v1 = validerV1(brut);
    if (!v1.ok) return v1;
    const v2 = validerV2(migrerV1(v1.reglages));
    return v2.ok ? { ...v2, migre: true } : v2;
  }
  if (brut.version !== VERSION_REGLAGES) return { ok: false, erreurs: [`version : ${VERSION_REGLAGES} attendue (la version 1 est migrée)`] };
  return validerV2(brut);
}

/**
 * Compétitions d'une équipe ou d'un joueur suivi : celles de sa fiche (`comps`) PLUS toutes les compétitions internationales où le serveur a du direct (un club
 * peut jouer la Coupe intercontinentale ou une coupe d'une autre confédération sans que sa fiche de championnat ou UEFA l'ait jamais listée ; une sélection, toute
 * compétition de sélections). Seuls les matchs où l'équipe figure (identifiant prouvé) notifient quelque chose : les relevés en plus sont sans effet pour les autres.
 */
export function compsEquipe(g) {
  const selection = g.type === 'equipe' && /^[A-Z]{3}$/.test(g.id);
  const base = g.comps.length ? g.comps : selection ? [] : COMPS_PAR_DEFAUT;
  return [...new Set([...base, ...(selection ? SELECTIONS_INTERNATIONALES : CLUBS_INTERNATIONAUX)])];
}

/** Compétitions à relever pour une règle (toujours des clés connues de SLUG_ESPN). */
export function competitionsRegle(g) {
  if (g.niveau === 'aucune') return [];
  let l;
  if (g.type === 'competition') l = [g.comp];
  else if (g.type === 'equipe' && equipeFotmob(g.id)) l = [];   // aucune correspondance ESPN possible : servi par l'agenda
  else if (g.type === 'equipe' || g.type === 'joueur') l = compsEquipe(g);
  else if (g.type === 'francais_continental') l = CLUBS_INTERNATIONAUX;
  else l = SELECTIONS_INTERNATIONALES;
  return l.filter((k) => SLUG_ESPN[k]);
}

/** Compétitions à relever pour un appareil (triées). */
export function competitionsAbonnees(r) {
  const s = new Set();
  for (const g of r.regles) for (const k of competitionsRegle(g)) s.add(k);
  return [...s].sort();
}

export const ORDRE_NIVEAU = { aucune: 0, resume: 1, score_final: 2, detail: 3 };

/** Niveau le plus détaillé demandé pour chaque compétition relevée : Map<comp, niveau> (sert à la cadence de relevé). */
export function niveauxParCompetition(r) {
  const m = new Map();
  for (const g of r.regles) for (const k of competitionsRegle(g)) if (!m.has(k) || ORDRE_NIVEAU[g.niveau] > ORDRE_NIVEAU[m.get(k)]) m.set(k, g.niveau);
  return m;
}

/** Vrai si l'appareil n'a rien à recevoir (aucune règle active) : il n'ajoute alors aucune compétition à relever. */
export const sansCible = (r) => !r.regles.some((g) => g.niveau !== 'aucune');
