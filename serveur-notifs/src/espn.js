// Lecture des réponses ESPN : on ne garde que les champs utiles (le tableau du jour pèse ~100 Ko, le résumé ~500 Ko : le temps CPU de
// l'offre gratuite est de 10 ms). Aucune valeur n'est inventée : un champ absent reste absent.
const STATUTS_ANNULES = new Set(['STATUS_POSTPONED', 'STATUS_CANCELED', 'STATUS_CANCELLED', 'STATUS_ABANDONED', 'STATUS_FORFEIT', 'STATUS_SCHEDULED_TBD']);

/** 'pre' | 'in' | 'post' (terminé et complet) | 'annule' (reporté, annulé, abandonné : jamais notifié). */
export function statutDe(type) {
  if (!type) return 'annule';
  if (STATUTS_ANNULES.has(type.name)) return 'annule';
  if (type.state === 'pre') return 'pre';
  if (type.state === 'in') return 'in';
  if (type.state === 'post') return type.completed ? 'post' : 'annule';
  return 'annule';
}

// Phase finale d'après le `season.slug` de l'événement ESPN (table EXPLICITE : un slug inconnu ou absent = phase inconnue, jamais devinée). Les barrages
// (« knockout-round-playoffs ») sont des tours préliminaires pour la page (`qualifying`) : ils n'y figurent pas. Le champ `st` de l'agenda prime sur cette lecture.
const SLUGS_PHASE_FINALE = new Set(['round-of-16', 'quarterfinals', 'semifinals', 'final']);
export const phaseDeSlug = (slug) => (typeof slug === 'string' && SLUGS_PHASE_FINALE.has(slug) ? 'knockout' : null);

const entier = (x) => { const n = Number.parseInt(x, 10); return Number.isFinite(n) ? n : null; };

function equipe(c) {
  const t = (c && c.team) || {};
  return { id: String(t.id ?? ''), abbr: t.abbreviation || '', nom: t.shortDisplayName || t.displayName || t.name || '', score: entier(c && c.score) ?? 0, tab: entier(c && c.shootoutScore) };
}

/**
 * Attribue le côté (dom / ext) de chaque but et le score après chaque but. Le côté d'un but normal = équipe du détail ; celui d'un but contre son
 * camp est déduit du score du tableau (ESPN indique l'équipe bénéficiaire dans le résumé mais ce n'est pas vérifié pour les détails) : seulement
 * quand le reste à répartir est sans ambiguïté, sinon `cote: null`.
 */
export function resoudreCotes(buts, scoreDom, scoreExt, idDom, idExt) {
  let kd = 0, ke = 0, csc = 0;
  for (const b of buts) {
    if (!b.csc) { b.cote = b.equipe === idDom ? 'dom' : b.equipe === idExt ? 'ext' : null; if (b.cote === 'dom') kd++; else if (b.cote === 'ext') ke++; } else { b.cote = null; csc++; }
  }
  if (csc) {
    const reste = { dom: scoreDom - kd, ext: scoreExt - ke };
    const cscs = buts.filter((b) => b.csc);
    if (reste.dom + reste.ext === csc) {
      if (reste.dom === 0) cscs.forEach((b) => { b.cote = 'ext'; });
      else if (reste.ext === 0) cscs.forEach((b) => { b.cote = 'dom'; });
      else if (csc === 1) cscs[0].cote = reste.dom === 1 ? 'dom' : 'ext';
    }
  }
  let h = 0, a = 0, ok = true;
  for (const b of buts) {
    if (!b.cote) ok = false;
    if (ok) { if (b.cote === 'dom') h++; else a++; b.apres = [h, a]; } else b.apres = null;
  }
  return buts;
}

/** Tableau du jour -> matchs compacts. `json` = réponse brute de `.../scoreboard?dates=AAAAMMJJ`. */
export function lireTableau(json) {
  const res = [];
  for (const e of (json && json.events) || []) {
    const comp = (e.competitions || [])[0];
    if (!comp) continue;
    const statut = statutDe((e.status || {}).type || (comp.status || {}).type);
    const debut = Date.parse(e.date || comp.date || '');
    const cs = comp.competitors || [];
    const dom = cs.find((c) => c.homeAway === 'home'), ext = cs.find((c) => c.homeAway === 'away');
    if (!Number.isFinite(debut) || !dom || !ext || !e.id) continue;
    const st = (e.status || comp.status || {});
    const m = {
      id: String(e.id), debut, statut, nom_statut: (st.type || {}).name || '', horloge: st.displayClock || '',
      dom: equipe(dom), ext: equipe(ext), buts: [], rouges: [], phase: phaseDeSlug((e.season || {}).slug),
    };
    for (const d of comp.details || []) {
      if (d.shootout) continue;
      const a = (d.athletesInvolved || [])[0] || {};
      const base = { minute: (d.clock || {}).displayValue || '', sec: Math.round(Number((d.clock || {}).value) || 0), equipe: String((d.team || {}).id ?? ''), joueur_id: a.id ? String(a.id) : '', joueur: a.displayName || '' };
      if (d.scoringPlay) m.buts.push({ ...base, cle: `b:${base.sec}:${base.joueur_id || '?'}:${base.equipe}`, penalty: !!d.penaltyKick, csc: !!d.ownGoal });
      else if (d.redCard) m.rouges.push({ ...base, cle: `r:${base.sec}:${base.joueur_id || '?'}` });
    }
    m.buts.sort((x, y) => x.sec - y.sec);
    resoudreCotes(m.buts, m.dom.score, m.ext.score, m.dom.id, m.ext.id);
    res.push(m);
  }
  return res;
}

/** Compositions publiées ? Résumé ESPN : deux `rosters`, chacun avec au moins 11 titulaires. */
export function compositionsPubliees(resume) {
  const r = (resume && resume.rosters) || [];
  return r.length >= 2 && r.every((x) => (x.roster || []).filter((j) => j.starter).length >= 11);
}
