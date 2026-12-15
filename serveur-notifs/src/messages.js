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
  const data = { type: evt.type === 'but_gen' ? 'but' : evt.type, comp, match_id: `espn-${m.id}`, lien: `${lienPage}?c=${comp}`, domicile: m.dom_nom, exterieur: m.ext_nom, score: score(m) };
  return { titre: titre.slice(0, 120), corps: corps.slice(0, 300), data };
}
