// Modèle de réglages de notification, VERSION 1 (documenté dans docs/application_android.md). Validation stricte : un champ inconnu, un type
// faux ou une taille hors limite refuse tout le document (aucune correction silencieuse).
//
// {
//   "version": 1,
//   "competitions": ["ucl", "fl1"],                      // clés de la page : tous les matchs de ces compétitions
//   "equipes": [ "espn-166", { "id": "50124", "comps": ["liga", "ucl"] } ],   // ids de fiche ; `comps` = où relever cette équipe
//   "joueurs": [ { "id": "espn-231828", "comps": ["liga"] } ],               // ids de fiche ; buts et cartons rouges seulement
//   "francais_continental": false,                        // clubs français en coupes continentales + équipe de France
//   "evenements": { "coup_envoi": false, "but": true, "mi_temps": false, "fin": true, "carton_rouge": false, "compositions": false, "rappel": false },
//   "resultat_seulement": false,                          // vrai : seule la fin du match notifie (prime sur `evenements`)
//   "silence": { "debut": "23:00", "fin": "07:00" }       // facultatif, heure de Paris ; absent = jamais de silence
// }
import { SLUG_ESPN, compConnue, CONTINENTALES_CLUBS_FR, CONTINENTALES_SELECTION_FR } from './slugs.js';
import { hmEnMinutes } from './temps.js';

export const VERSION_REGLAGES = 1;
export const TAILLE_MAX = 16 * 1024;
export const LIMITES = { competitions: 60, equipes: 100, joueurs: 200, comps_par_cible: 12 };
export const EVENEMENTS = ['coup_envoi', 'but', 'mi_temps', 'fin', 'carton_rouge', 'compositions', 'rappel'];
// Coupes relevées par défaut pour une équipe ou un joueur sans indication `comps` (les ids UEFA sont ceux des clubs de coupes d'Europe).
export const COMPS_PAR_DEFAUT = ['ucl', 'uel', 'uecl'];

const ID_EQUIPE = /^(espn-\d{1,9}|fm-\d{1,9}|\d{1,9}|[A-Z]{3})$/;
const ID_JOUEUR = /^(espn-\d{1,9}|fm-\d{1,9}|\d{1,9})$/;

export function reglagesParDefaut() {
  return {
    version: VERSION_REGLAGES, competitions: [], equipes: [], joueurs: [], francais_continental: false,
    evenements: { coup_envoi: false, but: true, mi_temps: false, fin: true, carton_rouge: false, compositions: false, rappel: false },
    resultat_seulement: false, silence: null,
  };
}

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

function cibles(x, chemin, regId, max, erreurs) {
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

/** Valide un document de réglages. Renvoie { ok: true, reglages } (forme canonique) ou { ok: false, erreurs: [...] }. */
export function validerReglages(brut) {
  const erreurs = [];
  if (!estObjet(brut)) return { ok: false, erreurs: ['le document doit être un objet JSON'] };
  const permis = ['version', 'competitions', 'equipes', 'joueurs', 'francais_continental', 'evenements', 'resultat_seulement', 'silence'];
  for (const k of Object.keys(brut)) if (!permis.includes(k)) erreurs.push(`champ inconnu « ${k.slice(0, 24)} »`);
  if (brut.version !== VERSION_REGLAGES) erreurs.push(`version : ${VERSION_REGLAGES} attendue`);
  const r = reglagesParDefaut();
  if (brut.competitions !== undefined) r.competitions = listeComps(brut.competitions, 'competitions', erreurs, LIMITES.competitions);
  if (brut.equipes !== undefined) r.equipes = cibles(brut.equipes, 'equipes', ID_EQUIPE, LIMITES.equipes, erreurs);
  if (brut.joueurs !== undefined) r.joueurs = cibles(brut.joueurs, 'joueurs', ID_JOUEUR, LIMITES.joueurs, erreurs);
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
  if (brut.silence !== undefined && brut.silence !== null) {
    const s = brut.silence;
    if (!estObjet(s) || Object.keys(s).some((k) => k !== 'debut' && k !== 'fin')) erreurs.push('silence : { debut, fin } attendu');
    else if (hmEnMinutes(s.debut) === null || hmEnMinutes(s.fin) === null) erreurs.push('silence : heures au format HH:MM');
    else if (s.debut === s.fin) erreurs.push('silence : début et fin identiques');
    else r.silence = { debut: s.debut, fin: s.fin };
  }
  return erreurs.length ? { ok: false, erreurs: erreurs.slice(0, 20) } : { ok: true, reglages: r };
}

/** Compétitions à relever pour un appareil (toujours des clés connues de SLUG_ESPN, triées). */
export function competitionsAbonnees(r) {
  const s = new Set(r.competitions);
  for (const c of [...r.equipes, ...r.joueurs]) for (const k of (c.comps.length ? c.comps : COMPS_PAR_DEFAUT)) s.add(k);
  if (r.francais_continental) for (const k of [...CONTINENTALES_CLUBS_FR, ...CONTINENTALES_SELECTION_FR]) s.add(k);
  return [...s].filter((k) => SLUG_ESPN[k]).sort();
}

/** Vrai si l'appareil n'a rien à recevoir (aucune cible) : il n'ajoute alors aucune compétition à relever. */
export const sansCible = (r) => !r.competitions.length && !r.equipes.length && !r.joueurs.length && !r.francais_continental;
