// Texte des notifications (français) et données jointes (valeurs en chaînes : exigence de FCM). Aucune valeur inventée : un buteur absent
// n'est pas écrit, un score de but inconnu est omis.
import { nomComp } from './slugs.js';

const score = (m) => `${m.score_dom}-${m.score_ext}`;
const tab = (m) => (m.tab_dom !== null && m.tab_dom !== undefined && m.tab_ext !== null && m.tab_ext !== undefined ? ` (t.a.b. ${m.tab_dom}-${m.tab_ext})` : '');
const affiche = (m) => `${m.dom_nom} - ${m.ext_nom}`;

/** `m` = ligne d'état du match (nouvel état), `evt` = événement de suivi.comparer. Renvoie { titre, corps, data }. */
export function composerMessage(evt, comp, m, lienPage) {
  const nc = nomComp(comp);
  let titre, corps;
  switch (evt.type) {
    case 'rappel': titre = `Coup d'envoi dans ${evt.minutes} min`; corps = `${affiche(m)} · ${nc}`; break;
    case 'ko': titre = "Coup d'envoi"; corps = `${affiche(m)} · ${nc}`; break;
    case 'but': {
      const b = evt.but;
      const apres = b.apres ? `${b.apres[0]}-${b.apres[1]}` : null;
      titre = apres ? `But ! ${m.dom_nom} ${apres} ${m.ext_nom}` : `But ! ${affiche(m)}`;
      const qui = [b.joueur, b.minute && `(${b.minute})`].filter(Boolean).join(' ');
      const nature = b.penalty ? ' sur penalty' : b.csc ? ' contre son camp' : '';
      corps = `${qui}${nature}`.trim() || `${nc}`;
      break;
    }
    case 'but_gen':
      titre = `But ! ${m.dom_nom} ${score(m)} ${m.ext_nom}`; corps = `Buteur pas encore publié · ${nc}`; break;
    case 'mt': titre = `Mi-temps : ${m.dom_nom} ${score(m)} ${m.ext_nom}`; corps = nc; break;
    case 'fin': titre = `Terminé : ${m.dom_nom} ${score(m)} ${m.ext_nom}${tab(m)}`; corps = nc; break;
    case 'rouge': {
      const r = evt.rouge;
      titre = r.joueur ? `Carton rouge : ${r.joueur}` : 'Carton rouge';
      corps = `${r.minute ? `${r.minute} · ` : ''}${m.dom_nom} ${score(m)} ${m.ext_nom}`;
      break;
    }
    case 'compo': titre = 'Compositions disponibles'; corps = `${affiche(m)} · ${nc}`; break;
    default: titre = nc; corps = affiche(m);
  }
  const matchId = m.id_page || `espn-${m.id}`;
  // Lien profond : la page ouvre la feuille de la compétition PUIS la fiche du match (`?c=<comp>&match=<id>`)
  const data = { type: evt.type === 'but_gen' ? 'but' : evt.type, comp, match_id: matchId, lien: `${lienPage}?c=${comp}&match=${encodeURIComponent(matchId)}`, domicile: m.dom_nom, exterieur: m.ext_nom, score: score(m) };
  return { titre: titre.slice(0, 120), corps: corps.slice(0, 300), data };
}

/**
 * Notification groupée « nouveaux résultats ». `lignes` = matchs retenus { comp, dom_nom, ext_nom, score_dom, score_ext, tab_dom, tab_ext, fin_le }.
 * Titre : compétitions par nombre de résultats décroissant (un seul résultat = pas de nombre) ; corps : les scores, autant que la place le permet.
 * Toucher : la compétition s'il n'y en a qu'une, sinon l'accueil.
 */
export function composerResume(lignes, lienPage) {
  const parComp = new Map();
  for (const l of lignes) { if (!parComp.has(l.comp)) parComp.set(l.comp, []); parComp.get(l.comp).push(l); }
  const groupes = [...parComp.entries()].sort((a, b) => b[1].length - a[1].length || nomComp(a[0]).localeCompare(nomComp(b[0]), 'fr'));
  const total = lignes.length;
  let liste = groupes.map(([c, l]) => (l.length > 1 ? `${nomComp(c)} (${l.length})` : nomComp(c))).join(', ');
  const racine = total > 1 ? 'Nouveaux résultats' : 'Nouveau résultat';
  if (racine.length + 3 + liste.length > 118) liste = `${liste.slice(0, Math.max(0, 114 - racine.length)).replace(/[,\s]+\S*$/, '')} …`;
  const titre = `${racine} · ${liste}`;
  const lignesScores = groupes.flatMap(([, l]) => [...l].sort((x, y) => x.fin_le - y.fin_le)).map((l) => `${l.dom_nom} ${score(l)} ${l.ext_nom}${tab(l)}`);
  let corps = '', n = 0;
  for (const t of lignesScores) {
    const suite = corps ? `${corps} · ${t}` : t;
    const reste = lignesScores.length - n - 1;
    if (suite.length + (reste > 0 ? 12 : 0) > 280) break;
    corps = suite; n++;
  }
  if (n < lignesScores.length) corps += `${corps ? ' · ' : ''}+ ${lignesScores.length - n} autre${lignesScores.length - n > 1 ? 's' : ''}`;
  const unique = groupes.length === 1 ? groupes[0][0] : null;
  const data = { type: 'resume', nb: String(total), lien: unique ? `${lienPage}?c=${unique}` : lienPage };
  if (unique) data.comp = unique;
  return { titre: titre.slice(0, 120), corps: corps.slice(0, 300), data };
}
