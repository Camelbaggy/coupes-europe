// Décision par appareil : un événement de match concerne-t-il cet appareil, et doit-il être envoyé ? Fonctions PURES.
//
// Rapprochement des équipes : UNIQUEMENT par identifiant, jamais par nom.
//  - `espn-<n>` : identifiant ESPN de l'équipe (fiches de championnat) ;
//  - identifiant UEFA numérique : correspondance PROUVÉE publiée (donnees-football, `uefaVersEspn`) ; sans correspondance, l'équipe n'est pas
//    reconnue (pas de notification plutôt qu'un rapprochement douteux) ;
//  - code de sélection (FRA…) : seulement dans une compétition de sélections, égal au code ESPN de l'équipe ;
//  - `fm-<n>` (FotMob) : aucune correspondance publiée avec ESPN, donc jamais reconnu ici.
import { SELECTIONS, CONTINENTALES_CLUBS_FR, CONTINENTALES_SELECTION_FR, CODE_FRANCE } from './slugs.js';
import { hmEnMinutes } from './temps.js';

const TYPE_VERS_REGLAGE = { rappel: 'rappel', ko: 'coup_envoi', but: 'but', but_gen: 'but', mt: 'mi_temps', fin: 'fin', rouge: 'carton_rouge', compo: 'compositions' };

/** Référence publiée : { francais: Set<id ESPN>, uefaVersEspn: Map<id UEFA, id ESPN> }. */
export function referenceVide() { return { francais: new Set(), uefaVersEspn: new Map() }; }

export function equipeCorrespond(idFiche, equipe, comp, ref) {
  if (!idFiche || !equipe) return false;
  if (idFiche.startsWith('espn-')) return idFiche.slice(5) === equipe.id;
  if (/^\d+$/.test(idFiche)) return ref.uefaVersEspn.get(idFiche) === equipe.id;
  if (/^[A-Z]{3}$/.test(idFiche)) return SELECTIONS.has(comp) && equipe.abbr === idFiche;
  return false;
}

export function equipeFrancaise(equipe, comp, ref) {
  if (CONTINENTALES_CLUBS_FR.includes(comp)) return ref.francais.has(equipe.id);
  if (CONTINENTALES_SELECTION_FR.includes(comp)) return equipe.abbr === CODE_FRANCE;
  return false;
}

/** Heure de silence : `minutes` = minutes depuis minuit (Paris). La plage peut passer minuit (23:00 -> 07:00). */
export function enSilence(silence, minutes) {
  if (!silence) return false;
  const d = hmEnMinutes(silence.debut), f = hmEnMinutes(silence.fin);
  if (d === null || f === null || d === f) return false;
  return d < f ? minutes >= d && minutes < f : minutes >= d || minutes < f;
}

/**
 * Raison pour laquelle l'appareil est concerné par le match, ou null. `m` = { dom, ext } (équipes compactes).
 * Les compétitions suivies et les équipes suivies concernent tous les types d'événements ; un joueur suivi concerne ses buts et ses rouges.
 */
export function raisonMatch(r, comp, m, ref) {
  if (r.competitions.includes(comp)) return 'competition';
  for (const t of r.equipes) if (equipeCorrespond(t.id, m.dom, comp, ref) || equipeCorrespond(t.id, m.ext, comp, ref)) return 'equipe';
  if (r.francais_continental && (CONTINENTALES_CLUBS_FR.includes(comp) || CONTINENTALES_SELECTION_FR.includes(comp))
      && (equipeFrancaise(m.dom, comp, ref) || equipeFrancaise(m.ext, comp, ref))) return 'francais';
  return null;
}

function joueurSuivi(r, evt) {
  const j = evt.but || evt.rouge;
  if (!j || !j.joueur_id) return false;
  if (evt.type === 'but' && j.csc) return false;
  return r.joueurs.some((t) => t.id === `espn-${j.joueur_id}`);
}

/** Vrai si l'événement doit être envoyé à cet appareil (hors délivrabilité : jeton, budget). `minutesParisNow` : pour le silence. */
export function doitNotifier(r, comp, m, evt, ref, minutesParisNow) {
  const reglage = TYPE_VERS_REGLAGE[evt.type];
  if (!reglage) return false;
  if (r.resultat_seulement ? evt.type !== 'fin' : !r.evenements[reglage]) return false;
  if (enSilence(r.silence, minutesParisNow)) return false;
  if (raisonMatch(r, comp, m, ref)) return true;
  return (evt.type === 'but' || evt.type === 'rouge') && joueurSuivi(r, evt);
}
