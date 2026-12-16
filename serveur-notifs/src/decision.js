// Décision par appareil : un événement de match concerne-t-il cet appareil, et à quel niveau ? Fonctions PURES.
//
// Rapprochement des équipes : UNIQUEMENT par identifiant, jamais par nom.
//  - `espn-<n>` : identifiant ESPN de l'équipe (fiches de championnat) ;
//  - identifiant UEFA numérique : correspondance PROUVÉE publiée (donnees-football, `uefaVersEspn`) ; sans correspondance, l'équipe n'est pas
//    reconnue (pas de notification plutôt qu'un rapprochement douteux) ;
//  - code de sélection (FRA…) : seulement dans une compétition de sélections, égal au code ESPN de l'équipe ;
//  - `fm-<n>` (FotMob) : aucune correspondance publiée avec ESPN, donc jamais reconnu ici.
// Équipe française : id ESPN d'un club `francais: true` des fiches publiées (`ref.francais`) OU `fr: true` de l'agenda (version 2, preuve) ;
// équipe de France : code ESPN `FRA`, ou `fr` ET `sel` de l'agenda. Phase finale : `m.phase === 'knockout'` (champ `st` de l'agenda, ou
// l'indication d'ESPN si elle est connue) ; une phase inconnue ne correspond JAMAIS à « à partir de la phase finale ».
//
// Priorité des niveaux : pour un match, le niveau le plus détaillé parmi les règles qui le touchent l'emporte (detail > score_final > resume) ;
// les événements notifiés sont l'UNION des règles détaillées (+ la fin pour une règle « score final ») ; un match touché par une règle plus
// détaillée n'entre JAMAIS dans le résumé groupé (il y entre seulement si le niveau le plus détaillé est `resume`). Un joueur suivi ne
// compte pas dans le niveau du match : il ajoute seulement ses buts et ses rouges.
import { SELECTIONS, CONTINENTALES_CLUBS_FR, CONTINENTALES_SELECTION_FR, CODE_FRANCE } from './slugs.js';
import { hmEnMinutes } from './temps.js';
import { ORDRE_NIVEAU } from './reglages.js';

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

/** Club français dans une coupe continentale de clubs (liste publiée ou preuve de l'agenda), ou équipe de France dans une compétition de sélections. */
export function equipeFrancaise(equipe, comp, ref) {
  if (!equipe) return false;
  if (CONTINENTALES_CLUBS_FR.includes(comp)) return ref.francais.has(equipe.id) || (equipe.fr === true && equipe.sel !== true);
  if (CONTINENTALES_SELECTION_FR.includes(comp)) return equipe.abbr === CODE_FRANCE || (equipe.fr === true && equipe.sel === true);
  return false;
}

/** Heure de silence : `minutes` = minutes depuis minuit (Paris). La plage peut passer minuit (23:00 -> 07:00). */
export function enSilence(silence, minutes) {
  if (!silence) return false;
  const d = hmEnMinutes(silence.debut), f = hmEnMinutes(silence.fin);
  if (d === null || f === null || d === f) return false;
  return d < f ? minutes >= d && minutes < f : minutes >= d || minutes < f;
}

/** La règle (hors joueur) concerne-t-elle ce match ? `m` = { dom, ext, phase? } (équipes compactes). */
export function regleTouche(g, comp, m, ref) {
  if (g.niveau === 'aucune') return false;
  switch (g.type) {
    case 'competition': return g.comp === comp && (g.phase !== 'finale' || m.phase === 'knockout');
    case 'equipe': return equipeCorrespond(g.id, m.dom, comp, ref) || equipeCorrespond(g.id, m.ext, comp, ref);
    case 'francais_continental': return CONTINENTALES_CLUBS_FR.includes(comp) && (equipeFrancaise(m.dom, comp, ref) || equipeFrancaise(m.ext, comp, ref));
    case 'equipe_france': return CONTINENTALES_SELECTION_FR.includes(comp) && (equipeFrancaise(m.dom, comp, ref) || equipeFrancaise(m.ext, comp, ref));
    default: return false;
  }
}

/**
 * Niveau effectif d'un match pour un appareil : { niveau, evenements: Set } ; niveau `aucune` si aucune règle ne le touche.
 * `evenements` = union des événements des règles détaillées + `fin` pour une règle « score final ».
 */
export function evaluerMatch(r, comp, m, ref) {
  let niveau = 'aucune';
  const evenements = new Set();
  for (const g of r.regles) {
    if (!regleTouche(g, comp, m, ref)) continue;
    if (ORDRE_NIVEAU[g.niveau] > ORDRE_NIVEAU[niveau]) niveau = g.niveau;
    if (g.niveau === 'detail') (g.evenements || []).forEach((k) => evenements.add(k));
    else if (g.niveau === 'score_final') evenements.add('fin');
  }
  return { niveau, evenements };
}

/** Première règle qui touche le match (type), ou null : sert à savoir si l'appareil est concerné. */
export function raisonMatch(r, comp, m, ref) {
  const g = r.regles.find((x) => regleTouche(x, comp, m, ref));
  return g ? g.type : null;
}

function joueurSuivi(r, evt, cle) {
  const j = evt.but || evt.rouge;
  if (!j || !j.joueur_id) return false;
  if (evt.type === 'but' && j.csc) return false;
  return r.regles.some((g) => g.type === 'joueur' && g.niveau === 'detail' && g.id === `espn-${j.joueur_id}` && (g.evenements || []).includes(cle));
}

/**
 * Que faire d'un événement pour cet appareil ? 'envoyer' (notification immédiate), 'resume' (retenu pour le résumé groupé : seulement la FIN d'un
 * match dont le niveau le plus détaillé est `resume`) ou null. Les heures de silence suppriment une notification immédiate (ni envoyée ni reportée) ;
 * le résumé, lui, est retenu puis envoyé à la fin du silence (cron.js).
 */
export function decider(r, comp, m, evt, ref, minutesParisNow) {
  const cle = TYPE_VERS_REGLAGE[evt.type];
  if (!cle) return null;
  const ev = evaluerMatch(r, comp, m, ref);
  let envoyer = ev.evenements.has(cle);
  if (!envoyer && (evt.type === 'but' || evt.type === 'rouge')) envoyer = joueurSuivi(r, evt, cle);
  if (envoyer) return enSilence(r.silence, minutesParisNow) ? null : 'envoyer';
  if (evt.type === 'fin' && ev.niveau === 'resume') return 'resume';
  return null;
}

/** Vrai si l'événement doit être envoyé tout de suite à cet appareil (hors délivrabilité : jeton, budget). */
export const doitNotifier = (r, comp, m, evt, ref, minutesParisNow) => decider(r, comp, m, evt, ref, minutesParisNow) === 'envoyer';
