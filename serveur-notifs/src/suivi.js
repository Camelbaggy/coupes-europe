// Détection des changements d'un match entre deux relevés et anti-doublon. Fonctions PURES (aucun réseau, aucune base).
//
// `prec` = ligne de `matchs_suivis` (tableaux déjà décodés) ou null au premier relevé ; `obs` = match compact de espn.lireTableau.
// Résultat : { etat, evenements } ; `etat` est la nouvelle ligne à enregistrer, `evenements` les événements NOUVEAUX (chacun a une clé unique).
// Règles :
//  - un match vu pour la première fois en cours ou terminé est enregistré SANS notification (aucune annonce d'un match déjà fini) ;
//  - un événement n'est décidé qu'une fois (clé dans `notifies` / `buts` / `rouges`), même si ESPN le republie ;
//  - un but dont le détail n'est pas encore publié est annoncé sans buteur après DELAI_BUT_SANS_DETAIL ; le détail arrivé ensuite est absorbé
//    sans renvoi (`buts_generiques`) ;
//  - un match terminé depuis plus de 4 h au moment où on le découvre (reprise après une longue panne) est traité en silence.
export const DELAI_BUT_SANS_DETAIL = 90_000;
export const RAPPEL_MIN = 15;
export const PERIME_APRES = 4 * 3600_000;

const PRIO = { but: 0, but_gen: 0, fin: 0, rappel: 1, ko: 1, mt: 1, rouge: 1, compo: 1 };

const boolEnt = (v, repli) => (v === true ? 1 : v === false ? 0 : repli ?? null);

export function ligneVide(obs) {
  return { notifies: [], buts: [], rouges: [], buts_generiques: 0, attente_depuis: null, compo_essai: null, score_dom: 0, score_ext: 0, statut: obs.statut };
}

export function comparer(prec, obs, maintenant) {
  const p = prec || ligneVide(obs);
  const etat = {
    comp: undefined, id: obs.id, debut: obs.debut, statut: obs.statut, nom_statut: obs.nom_statut,
    dom_id: obs.dom.id, ext_id: obs.ext.id, dom_nom: obs.dom.nom, ext_nom: obs.ext.nom, dom_abbr: obs.dom.abbr, ext_abbr: obs.ext.abbr,
    score_dom: obs.dom.score, score_ext: obs.ext.score, tab_dom: obs.dom.tab, tab_ext: obs.ext.tab,
    notifies: [...p.notifies], buts: [...p.buts], rouges: [...p.rouges], buts_generiques: p.buts_generiques || 0,
    attente_depuis: p.attente_depuis ?? null, compo_essai: p.compo_essai ?? null, maj_le: maintenant,
    // Phase et indications françaises (agenda version 2 / ESPN) : gardées d'un relevé à l'autre si le relevé courant ne les connaît pas.
    phase: obs.phase ?? (prec && prec.phase) ?? null, dom_fr: boolEnt(obs.dom.fr, prec && prec.dom_fr), ext_fr: boolEnt(obs.ext.fr, prec && prec.ext_fr),
    sel: boolEnt(obs.dom.sel === true || obs.ext.sel === true ? true : obs.dom.sel === false && obs.ext.sel === false ? false : undefined, prec && prec.sel),
  };
  const evenements = [];
  if (obs.statut === 'annule') return { etat, evenements };
  const silencieux = (!prec && obs.statut !== 'pre') || (obs.statut === 'post' && maintenant - obs.debut > PERIME_APRES);
  const ajouter = (type, extra = {}) => { evenements.push({ type, prio: PRIO[type] ?? 1, cle: extra.cle || type, ...extra }); };
  const a = (cle) => etat.notifies.includes(cle);
  const marquer = (cle) => { if (!etat.notifies.includes(cle)) etat.notifies.push(cle); };

  // Rappel avant match : seulement tant que le match n'a pas commencé.
  if (obs.statut === 'pre') {
    const min = (obs.debut - maintenant) / 60_000;
    if (min > 0 && min <= RAPPEL_MIN && !a('rappel')) { marquer('rappel'); ajouter('rappel', { cle: 'rappel', minutes: Math.max(1, Math.round(min)) }); }
  }
  // Coup d'envoi.
  if (obs.statut !== 'pre' && !a('ko')) {
    marquer('ko');
    if (!silencieux && obs.statut === 'in') ajouter('ko');
  }
  // Buts. Les buts déjà annoncés sont reconnus par leur clé ; ceux annoncés sans détail créditent `buts_generiques`.
  const nouveaux = obs.buts.filter((b) => !etat.buts.includes(b.cle));
  if (silencieux) {
    obs.buts.forEach((b) => { if (!etat.buts.includes(b.cle)) etat.buts.push(b.cle); });
    etat.buts_generiques = Math.max(0, obs.dom.score + obs.ext.score - obs.buts.length);
    etat.attente_depuis = null;
  } else {
    let credit = etat.buts_generiques;
    for (const b of nouveaux) {
      etat.buts.push(b.cle);
      if (credit > 0) { credit--; continue; }       // détail d'un but déjà annoncé sans buteur
      ajouter('but', { cle: b.cle, but: b });
    }
    etat.buts_generiques = credit;
    const annonces = etat.buts.filter((k) => obs.buts.some((b) => b.cle === k)).length + etat.buts_generiques;
    const manque = obs.dom.score + obs.ext.score - annonces;
    if (manque > 0) {
      if (etat.attente_depuis === null) etat.attente_depuis = maintenant;
      else if (maintenant - etat.attente_depuis >= DELAI_BUT_SANS_DETAIL) {
        // Côté du but sans détail : celui dont le score dépasse les buts détaillés (un seul côté, sinon inconnu).
        const manqueDom = obs.dom.score - obs.buts.filter((b) => b.cote === 'dom').length, manqueExt = obs.ext.score - obs.buts.filter((b) => b.cote === 'ext').length;
        const cote = manqueDom > 0 && manqueExt <= 0 ? 'dom' : manqueExt > 0 && manqueDom <= 0 ? 'ext' : null;
        ajouter('but_gen', { cle: `bg:${obs.dom.score}-${obs.ext.score}`, cote });
        etat.buts_generiques += manque; etat.attente_depuis = null;
      }
    } else etat.attente_depuis = null;
  }
  // Cartons rouges.
  for (const r of obs.rouges) {
    if (etat.rouges.includes(r.cle)) continue;
    etat.rouges.push(r.cle);
    if (!silencieux) ajouter('rouge', { cle: r.cle, rouge: r });
  }
  // Mi-temps.
  if (obs.nom_statut === 'STATUS_HALFTIME' && !a('mt')) { marquer('mt'); if (!silencieux) ajouter('mt'); }
  // Fin du match.
  if (obs.statut === 'post' && !a('fin')) { marquer('fin'); if (!silencieux) ajouter('fin'); }
  return { etat, evenements };
}

/** Un match terminé ou annulé n'a plus besoin d'être relevé. */
export const termine = (statut) => statut === 'post' || statut === 'annule';

/**
 * Prochain relevé d'une compétition d'après ses matchs du jour (liste compacte). `pas` = minutes entre deux relevés pendant un match : 1 quand un
 * appareil veut le détail (buts, rouges…), 2 pour le « score final », 5 quand seuls des résumés sont demandés (le résumé n'a pas besoin de la minute).
 * Pas de 1 : chaque minute pendant un match (ou à partir de son coup d'envoi), toutes les 5 min dans les 90 min avant un coup d'envoi (compositions),
 * au plus tard 14 min avant (rappel de 15 min). Sinon toutes les 30 min (60 min sans aucun match aujourd'hui).
 */
export function prochainReleve(matchs, maintenant, pas = 1) {
  const MIN = 60_000, P = pas * MIN;
  let prochain = maintenant + (matchs.length ? 30 : 60) * MIN;
  let direct = false;
  for (const m of matchs) {
    if (m.statut === 'in' || (m.statut === 'pre' && m.debut - maintenant <= MIN)) { direct = true; continue; }
    if (m.statut !== 'pre') continue;
    const avant = m.debut - maintenant;
    let cand;
    if (avant > 90 * MIN) cand = m.debut - 90 * MIN;
    else {
      cand = maintenant + Math.max(5, pas) * MIN;
      if (pas === 1 && avant > 14 * MIN) cand = Math.min(cand, m.debut - 14 * MIN + 1);   // premier relevé sous 15 min : rappel
      if (avant > MIN) cand = Math.min(cand, m.debut - MIN);                                 // puis un relevé à la minute du coup d'envoi
      cand = Math.max(cand, maintenant + MIN);
    }
    prochain = Math.min(prochain, cand);
  }
  return { prochain: direct ? maintenant + P : prochain, direct };
}

const CHAMPS = ['debut', 'statut', 'nom_statut', 'score_dom', 'score_ext', 'tab_dom', 'tab_ext', 'buts_generiques', 'attente_depuis', 'compo_essai', 'dom_nom', 'ext_nom', 'phase', 'dom_fr', 'ext_fr', 'sel'];
/** Vrai si la nouvelle ligne n'apporte rien par rapport à l'ancienne (aucune écriture D1 nécessaire). */
export function identique(prec, etat) {
  if (!prec) return false;
  const norm = (v) => (v === undefined || v === '' ? null : v);
  if (CHAMPS.some((k) => norm(prec[k]) !== norm(etat[k]))) return false;
  return ['notifies', 'buts', 'rouges'].every((k) => JSON.stringify(prec[k]) === JSON.stringify(etat[k]));
}
