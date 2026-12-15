// Exécution planifiée (chaque minute). Ordre de priorité du budget de 50 sous-requêtes : (1) tableaux ESPN des compétitions qui ont un abonné et un
// match en cours / imminent, (2) référence publiée (rare), compositions (au plus un résumé par exécution : ~500 Ko), (3) envois FCM (+ jeton OAuth,
// rare). Une part du budget est réservée aux envois en attente ; ce qui n'a pas été fait reste en base (relevés dus, envois en attente) et reprend
// à la minute suivante.
import { Budget, TAILLE_TABLEAU, TAILLE_RESUME } from './budget.js';
import { SLUG_ESPN, compConnue } from './slugs.js';
import { lireTableau, compositionsPubliees } from './espn.js';
import { comparer, prochainReleve, termine, identique } from './suivi.js';
import { doitNotifier, raisonMatch } from './decision.js';
import { composerMessage } from './messages.js';
import { chargerReference } from './reference.js';
import { lireCompteService, jetonAcces, envoyerMessage, oublierJeton } from './fcm.js';
import { validerReglages } from './reglages.js';
import { jourParis, jourCompact, heureParis, minutesParis, veilleDe } from './temps.js';
import * as S from './stockage.js';

export const PERIME_ENVOI_MS = 10 * 60_000;
const PARALLELE = 8;

export function analyserReglages(json) {
  try { const v = validerReglages(JSON.parse(json)); return v.ok ? v.reglages : null; } catch { return null; }
}

async function enLots(taches, taille, f) {
  const res = [];
  for (let i = 0; i < taches.length; i += taille) res.push(...await Promise.all(taches.slice(i, i + taille).map(f)));
  return res;
}

async function lireJson(fetchFn, url, budget) {
  const r = await fetchFn(url, { headers: { accept: 'application/json', 'user-agent': 'football-notifs/1.0' } });
  if (!r.ok) { await r.text().catch(() => ''); throw new Error(`HTTP ${r.status}`); }
  const t = await r.text();
  budget.noterOctets(t.length);
  return JSON.parse(t);
}

/** Choisit les relevés à faire : { comp, jours[] } dans la limite du budget, relevés en direct d'abord, puis les plus en retard. */
export function planifierReleves({ abonnes, etats, maintenant, matchsOuverts, budget, reserveEnvois }) {
  const dues = [...abonnes.keys()].filter(compConnue).filter((c) => { const e = etats.get(c); return !e || e.prochain_releve <= maintenant; });
  dues.sort((a, b) => ((etats.get(b) || {}).en_direct || 0) - ((etats.get(a) || {}).en_direct || 0) || ((etats.get(a) || {}).prochain_releve || 0) - ((etats.get(b) || {}).prochain_releve || 0));
  const jour = jourParis(maintenant), veille = veilleDe(jour);
  const plan = [];
  let libre = Math.max(0, budget.fetchRestants - reserveEnvois);
  let octets = budget.octetsRestants;
  for (const comp of dues) {
    const jours = [jour];
    if (heureParis(maintenant) < 6 && (matchsOuverts.get(comp) || 0) > 0) jours.push(veille);
    if (libre < jours.length || octets < jours.length * TAILLE_TABLEAU) break;
    plan.push({ comp, jours }); libre -= jours.length; octets -= jours.length * TAILLE_TABLEAU;
  }
  return plan;
}

/** Appareils à notifier pour un événement, déjà filtrés par `doitNotifier`. */
export function destinataires(devices, comp, obs, evt, ref, minutes) {
  return devices.filter((d) => doitNotifier(d.reglages, comp, obs, evt, ref, minutes));
}

export async function executerCron(env, deps = {}) {
  const maintenant = deps.maintenant ?? Date.now();
  const fetchFn = deps.fetch ?? fetch;
  const db = env.DB, budget = new Budget(), stock = S.stockageCache(db);
  const bilan = { t: maintenant, releves: 0, matchs: 0, evenements: 0, envoyes: 0, echecs: 0, erreurs: [] };
  const compte = lireCompteService(env.FIREBASE_COMPTE_SERVICE);
  if (!compte) { bilan.inactif = 'FIREBASE_COMPTE_SERVICE absent ou illisible : aucun relevé, aucun envoi'; await stock.ecrire('derniere_exec', bilan); return bilan; }
  if (new Date(maintenant).getUTCMinutes() === 7) await S.purger(db, maintenant);

  const abonnes = await S.lireAbonnes(db, analyserReglages); budget.noterD1();
  const attente = await S.compterEnvoisEnAttente(db); budget.noterD1();
  if (!abonnes.size && !attente) { await stock.ecrire('derniere_exec', bilan); return bilan; }

  const { ref } = await chargerReference(stock, fetchFn, env.DONNEES_URL, budget, maintenant);
  const etats = await S.lireEtatsComp(db);
  const jour = jourParis(maintenant), veille = veilleDe(jour), demain = jourParis(maintenant + 86_400_000);
  const minutes = minutesParis(maintenant);
  const matchsOuverts = new Map();
  if (heureParis(maintenant) < 6) for (const c of abonnes.keys()) matchsOuverts.set(c, await S.matchsNonTerminesDuJour(db, c, veille));

  // 1. Relevés des tableaux du jour.
  const plan = planifierReleves({ abonnes, etats, maintenant, matchsOuverts, budget, reserveEnvois: attente ? Math.min(attente, 15) + 1 : 0 });
  const taches = plan.flatMap((p) => p.jours.map((j) => ({ comp: p.comp, jour: j })));
  taches.forEach(() => budget.reserverFetch(1));
  const reponses = await enLots(taches, PARALLELE, async (t) => {
    try { return { ...t, json: await lireJson(fetchFn, `${env.ESPN_BASE}/${SLUG_ESPN[t.comp]}/scoreboard?dates=${t.jour.replace(/-/g, '')}`, budget) }; } catch (e) { return { ...t, erreur: String(e.message || e) }; }
  });
  const parComp = new Map();
  for (const r of reponses) { if (!parComp.has(r.comp)) parComp.set(r.comp, []); parComp.get(r.comp).push(r); }

  const candidatsCompo = [];
  for (const [comp, reps] of parComp) {
    const ecritures = [];
    const erreur = reps.find((r) => r.erreur);
    const ancien = etats.get(comp);
    if (erreur || reps.every((r) => !r.json)) {
      const n = ((ancien && ancien.erreurs) || 0) + 1;
      ecritures.push(S.requeteEtatComp(db, comp, maintenant + Math.min(10, 2 ** Math.min(n, 4)) * 60_000, maintenant, (ancien && ancien.en_direct) || 0, n));
      bilan.erreurs.push(`${comp}: ${erreur ? erreur.erreur : 'réponse vide'}`);
      await db.batch(ecritures); continue;
    }
    const obsParId = new Map();
    for (const r of reps) if (r.json) for (const m of lireTableau(r.json)) obsParId.set(m.id, m);
    const obs = [...obsParId.values()];
    const precedents = await S.lireMatchs(db, comp, [veille, jour, demain]); budget.noterD1();
    const devices = abonnes.get(comp) || [];
    for (const m of obs) {
      const prec = precedents.get(m.id) || null;
      const { etat, evenements } = comparer(prec, m, maintenant);
      if (etat.statut === 'annule' && !prec) continue;
      bilan.matchs++;
      for (const evt of evenements) {
        bilan.evenements++;
        let msg = null;
        for (const d of destinataires(devices, comp, m, evt, ref, minutes)) {
          msg = msg || composerMessage(evt, comp, etat, env.LIEN_PAGE);
          ecritures.push(S.requeteEnvoi(db, d.id, `${comp}:${m.id}:${evt.cle}`, evt.prio, msg, maintenant));
        }
      }
      if (!identique(prec, etat)) ecritures.push(S.requeteUpsertMatch(db, comp, jourParis(m.debut), etat));
      if (m.statut === 'pre' && m.debut - maintenant <= 90 * 60_000 && !etat.notifies.includes('compo') && (!etat.compo_essai || maintenant - etat.compo_essai >= 5 * 60_000)
          && devices.some((d) => d.reglages.evenements.compositions && !d.reglages.resultat_seulement && raisonMatch(d.reglages, comp, m, ref))) candidatsCompo.push({ comp, obs: m, etat, devices });
    }
    const { prochain, direct } = prochainReleve(obs.filter((m) => m.statut === 'pre' || m.statut === 'in'), maintenant);
    const aujourdhui = obs.filter((m) => jourParis(m.debut) === jour);
    const suiv = obs.some((m) => !termine(m.statut)) || aujourdhui.length ? prochain : maintenant + 60 * 60_000;
    ecritures.push(S.requeteEtatComp(db, comp, suiv, maintenant, direct, 0));
    bilan.releves++;
    await db.batch(ecritures);
  }

  // 2. Compositions : au plus un résumé par exécution (réponse volumineuse).
  for (const c of candidatsCompo.slice(0, 1)) {
    if (!budget.peutLire(TAILLE_RESUME) || !budget.reserverFetch(1)) break;
    const ecritures = [];
    try {
      const resume = await lireJson(fetchFn, `${env.ESPN_BASE}/${SLUG_ESPN[c.comp]}/summary?event=${encodeURIComponent(c.obs.id)}`, budget);
      if (compositionsPubliees(resume)) {
        const evt = { type: 'compo', prio: 1, cle: 'compo' };
        c.etat.notifies.push('compo');
        const msg = composerMessage(evt, c.comp, c.etat, env.LIEN_PAGE);
        for (const d of destinataires(c.devices, c.comp, c.obs, evt, ref, minutes)) ecritures.push(S.requeteEnvoi(db, d.id, `${c.comp}:${c.obs.id}:compo`, 1, msg, maintenant));
        bilan.evenements++;
      }
    } catch (e) { bilan.erreurs.push(`compositions ${c.comp}: ${e.message || e}`); }
    c.etat.compo_essai = maintenant;
    ecritures.push(S.requeteUpsertMatch(db, c.comp, jourParis(c.obs.debut), c.etat));
    await db.batch(ecritures);
  }

  // 3. Envois FCM.
  if (budget.fetchRestants > 0) await envoyer({ env, db, stock, compte, fetchFn, budget, maintenant, bilan });
  await stock.ecrire('derniere_exec', { ...bilan, budget: budget.resume() });
  return bilan;
}

export async function envoyer({ env, db, stock, compte, fetchFn, budget, maintenant, bilan }) {
  const envois = await S.lireEnvoisEnAttente(db, Math.max(1, budget.fetchRestants), maintenant, PERIME_ENVOI_MS); budget.noterD1();
  if (!envois.length) return;
  let acces;
  try { acces = await jetonAcces(compte, stock, fetchFn, budget, maintenant); } catch (e) { bilan.erreurs.push(`fcm: ${e.message || e}`); return; }
  if (!acces) return;
  const aEnvoyer = envois.slice(0, budget.fetchRestants);
  aEnvoyer.forEach(() => budget.reserverFetch(1));
  const projet = compte.project_id || env.FCM_PROJECT_ID;
  const resultats = await enLots(aEnvoyer, 10, async (e) => {
    let data; try { data = JSON.parse(e.data); } catch { data = {}; }
    return { e, r: await envoyerMessage(fetchFn, projet, acces, e.jeton, { titre: e.titre, corps: e.corps, data: Object.fromEntries(Object.entries(data).filter(([, v]) => typeof v === 'string')) }) };
  });
  const ecritures = [];
  for (const { e, r } of resultats) {
    if (r.ok) { ecritures.push(S.requeteEnvoiFait(db, e.id, maintenant)); bilan.envoyes++; }
    else if (r.invalide) { ecritures.push(...S.requeteSupprimerAppareil(db, e.appareil_id)); bilan.echecs++; }
    else { ecritures.push(S.requeteEnvoiEssai(db, e.id)); bilan.echecs++; if (r.auth) { oublierJeton(); await stock.ecrire('fcm_jeton', { expire: 0 }); } }
  }
  if (ecritures.length) await db.batch(ecritures);
}
