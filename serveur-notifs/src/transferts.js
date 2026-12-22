// Alertes de TRANSFERTS (22/12/2026) : un club ou un joueur favori est concerné par un mouvement que la collecte vient de voir pour la première fois
// (donnees-football, `championnats/transferts/alertes.json`, écrit par alertes_transferts.py : 48 h de mouvements, identifiants PROUVÉS des clubs et du joueur).
// Rapprochement par identifiant seulement, jamais par un nom. Lecture toutes les 10 minutes (une petite requête), seulement si un appareil le demande.
// Anti-doublon : clé d'envoi `transfert:<id>` unique par appareil. Heures de silence : rien n'est mis en file, le mouvement est donc repris à la fin du silence
// (tant qu'il est dans le fichier). Plus de GROUPE_DES mouvements d'un coup pour un appareil : UNE notification groupée.
import * as S from './stockage.js';
import { enSilence } from './decision.js';

export const PAS_MIN = 10;                       // relevé aux minutes 4, 14, 24…
export const MARGE_REGLAGES_MS = 2 * 3600_000;   // un mouvement vu plus de 2 h avant le dernier réglage de l'appareil n'est pas annoncé (favori ajouté après coup)
export const FENETRE_MS = 48 * 3600_000;
export const GROUPE_DES = 4;
const TAILLE_MAX_FICHIER = 600_000;
const TYPES = { transfert: 'Transfert', pret: 'Prêt', libre: 'Transfert libre', fin_pret: 'Retour de prêt' };
const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];

const texte = (x, n = 60) => (typeof x === 'string' ? x.trim().slice(0, n) : '');
const ids = (x) => (Array.isArray(x) ? x.filter((i) => typeof i === 'string') : []);
export function montant(m) {
  if (!Number.isFinite(m) || m <= 0) return '';
  return m >= 1e6 ? `${String(Math.round(m / 1e5) / 10).replace('.', ',')}\u00a0M€` : `${Math.round(m / 1e3)}\u00a0k€`;
}
function dateFr(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
  return m && MOIS[m[2] - 1] ? `${Number(m[3]) === 1 ? '1er' : Number(m[3])} ${MOIS[m[2] - 1]}` : '';
}

/** Mouvements lisibles du fichier publié, vus depuis moins de 48 h. */
export function lireMouvements(json, maintenant) {
  return ((json && Array.isArray(json.mouvements)) ? json.mouvements : []).filter((m) => m && typeof m.id === 'string' && m.id.length <= 80 && m.j && texte(m.j.n) && (m.de || m.a)
    && Date.parse(m.vu) > maintenant - FENETRE_MS && Date.parse(m.vu) <= maintenant + 3600_000);
}

/** Le mouvement concerne-t-il un favori ? { club: fiche du club favori touché | null } ou null. */
export function concerne(cibles, m) {
  const eq = new Set(cibles.equipes);
  for (const c of [m.a, m.de]) if (c && ids(c.ids).some((i) => eq.has(i))) return { club: texte(c.f, 40) || ids(c.ids).find((i) => eq.has(i)) };
  const jo = new Set(cibles.joueurs);
  return ids(m.j.ids).some((i) => jo.has(i)) ? { club: null } : null;
}

const trajet = (m) => { const de = m.de ? texte(m.de.n) : '', a = m.a ? texte(m.a.n) : ''; return de && a ? `${de} → ${a}` : a ? `vers ${a}` : de ? `quitte ${de}` : ''; };

export function composerTransfert(m, club, lienPage) {
  const effet = dateFr(m.e);
  return { titre: `${TYPES[m.t] || 'Mouvement'} : ${texte(m.j.n)}`, corps: [trajet(m), montant(m.m), effet && `effectif le ${effet}`].filter(Boolean).join(' · '),
    data: { type: 'transfert', match_id: m.id, lien: `${lienPage}?p=transferts${club ? `&club=${encodeURIComponent(club)}` : ''}` } };
}
export function composerGroupe(liste, lienPage) {
  const l = liste.slice(0, 6).map(({ m }) => `${texte(m.j.n)} : ${trajet(m)}`);
  if (liste.length > 6) l.push(`et ${liste.length - 6} ${liste.length - 6 > 1 ? 'autres' : 'autre'}`);
  return { titre: `${liste.length} transferts concernent vos favoris`, corps: l.join('\n'), data: { type: 'transfert', match_id: `groupe-${liste[0].m.id}`, lien: `${lienPage}?p=transferts` } };
}

export const heureDuReleve = (maintenant) => new Date(maintenant).getUTCMinutes() % PAS_MIN === 4;

/** Relevé et mise en file. `devices` = appareils qui ont des alertes de transferts. */
export async function traiterTransferts({ env, db, devices, fetchFn, budget, maintenant, minutes, bilan }) {
  const prets = devices.filter((d) => !enSilence(d.reglages.silence, minutes));
  if (!prets.length || !heureDuReleve(maintenant) || !budget.peutLire(60_000) || !budget.reserverFetch(1)) return;
  const r = await fetchFn(`${env.DONNEES_URL}championnats/transferts/alertes.json?t=${Math.floor(maintenant / (PAS_MIN * 60_000))}`, { headers: { accept: 'application/json', 'user-agent': 'football-notifs/1.0' } });
  if (!r.ok) { await r.text().catch(() => ''); if (r.status === 404) return; throw new Error(`HTTP ${r.status}`); }
  const t = await r.text(); budget.noterOctets(t.length);
  if (t.length > TAILLE_MAX_FICHIER) throw new Error('fichier trop volumineux');
  const mouvements = lireMouvements(JSON.parse(t), maintenant);
  if (!mouvements.length) return;
  const annonces = await S.lireTransfertsAnnonces(db); budget.noterD1();
  const ecritures = [];
  for (const d of prets) {
    const liste = [];
    for (const m of mouvements) {
      if (Date.parse(m.vu) < (d.maj || 0) - MARGE_REGLAGES_MS || annonces.has(`${d.id}|transfert:${m.id}`)) continue;
      const c = concerne(d.reglages.transferts, m);
      if (c) liste.push({ m, club: c.club });
    }
    if (!liste.length) continue;
    bilan.transferts = (bilan.transferts || 0) + liste.length;
    if (liste.length <= GROUPE_DES) for (const { m, club } of liste) ecritures.push(S.requeteEnvoi(db, d.id, `transfert:${m.id}`, 2, composerTransfert(m, club, env.LIEN_PAGE), maintenant));
    else {
      ecritures.push(S.requeteEnvoi(db, d.id, `transferts-groupe:${maintenant}`, 2, composerGroupe(liste, env.LIEN_PAGE), maintenant));
      for (const { m } of liste) ecritures.push(S.requeteEnvoiGroupe(db, d.id, `transfert:${m.id}`, maintenant));
    }
  }
  for (let i = 0; i < ecritures.length; i += 100) await db.batch(ecritures.slice(i, i + 100));
}
