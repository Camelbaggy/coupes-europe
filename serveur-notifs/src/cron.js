// Exécution planifiée (chaque minute). Ordre de priorité du budget de 50 sous-requêtes : (1) tableaux ESPN des compétitions qui ont un abonné et un
// match en cours / imminent, (2) référence publiée et agenda (rares), compositions (au plus un résumé par exécution : ~500 Ko), (3) envois FCM (+ jeton OAuth,
// rare). Une part du budget est réservée aux envois en attente ; ce qui n'a pas été fait reste en base (relevés dus, envois en attente) et reprend
// à la minute suivante. La surveillance des battements GitHub (declencheur.js) puis les alertes de panne des collectes (pannes.js) passent en dernier, sur ce qui reste. Cadence d'une compétition selon le niveau le plus détaillé demandé par ses abonnés : 1 min (détail), 2 min (score final),
// 5 min (résumé seulement : le résumé groupé n'a pas besoin de la minute). Le résumé groupé d'un appareil part quand plus aucun de ses matchs
// « résumé » n'est en cours ni ne commence dans les 20 minutes (ou 3 h après le premier résultat retenu), hors heures de silence.
import { Budget, TAILLE_TABLEAU, TAILLE_RESUME } from './budget.js';
import { SLUG_ESPN, compConnue } from './slugs.js';
import { lireTableau, compositionsPubliees } from './espn.js';
import { comparer, prochainReleve, termine, identique } from './suivi.js';
import { decider, evaluerMatch, enSilence } from './decision.js';
import { composerMessage, composerResume } from './messages.js';
import { chargerAgenda, appliquerAgenda, acquitterAgenda, niveauAgenda } from './agenda.js';
import { traiterTransferts } from './transferts.js';
import { traiterVelo } from './velo.js';
import { chargerReference } from './reference.js';
import { declencher } from './declencheur.js';
import { traiterPannes } from './pannes.js';
import { lireCompteService, jetonAcces, envoyerMessage, oublierJeton } from './fcm.js';
import { validerReglages, niveauxParCompetition, suitAgenda } from './reglages.js';
import { jourParis, jourCompact, heureParis, minutesParis, veilleDe } from './temps.js';
import * as S from './stockage.js';

export const RESUME_VELO_DES = 20 * 60;              // les résultats cyclisme d'un résumé attendent 20 h (Paris) : « résumé du soir »
export const PERIME_ENVOI_MS = 10 * 60_000;
export const RESUME_AVANT_MS = 20 * 60_000;          // un résumé attend si un match « résumé » commence dans les 20 minutes
export const RESUME_ATTENTE_MAX_MS = 3 * 3600_000;   // ... et au plus 3 h après le premier résultat retenu
export const PAS_RELEVE = { detail: 1, score_final: 2, resume: 5 };   // minutes entre deux relevés pendant un match, selon le niveau le plus détaillé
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

/** Appareils à notifier tout de suite pour un événement (hors résumé groupé), selon leurs règles. */
export function destinataires(devices, comp, obs, evt, ref, minutes) {
  return devices.filter((d) => decider(d.reglages, comp, obs, evt, ref, minutes) === 'envoyer');
}

/** Minutes entre deux relevés d'une compétition pendant un match : celle du niveau le plus détaillé demandé par un de ses abonnés. */
export function pasReleve(devices, comp) {
  let pas = PAS_RELEVE.resume;
  for (const d of devices) { const n = d.niveaux && d.niveaux.get(comp); if (n && PAS_RELEVE[n] < pas) pas = PAS_RELEVE[n]; }
  return pas;
}

/**
 * Le résumé groupé de cet appareil doit-il partir maintenant ? `lignes` = résultats retenus (resume_attente), `actifs` = matchs en cours ou qui commencent
 * bientôt (matchs_suivis). Non pendant les heures de silence ; oui dès 3 h après le premier résultat retenu ; sinon seulement si aucun match dont le
 * niveau effectif est « résumé » n'est en cours ou imminent.
 */
export function resumeAEnvoyer({ lignes, reglages, actifs, actifsAgenda = [], ref, maintenant, minutes }) {
  if (!lignes.length || enSilence(reglages.silence, minutes)) return false;
  if (maintenant - Math.min(...lignes.map((l) => l.fin_le)) >= RESUME_ATTENTE_MAX_MS) return true;
  for (const a of actifs) {
    const m = { dom: { id: a.dom_id, abbr: a.dom_abbr, fr: a.dom_fr === 1 ? true : a.dom_fr === 0 ? false : undefined, sel: a.sel === 1 ? true : undefined },
      ext: { id: a.ext_id, abbr: a.ext_abbr, fr: a.ext_fr === 1 ? true : a.ext_fr === 0 ? false : undefined, sel: a.sel === 1 ? true : undefined }, phase: a.phase || null };
    if (evaluerMatch(reglages, a.comp, m, ref).niveau === 'resume') return false;
  }
  // Matchs de l'agenda (résultats différés) probablement en cours : même attente (coup d'envoi de moins de 3 h ou dans les 20 minutes).
  for (const c of actifsAgenda) if (c.d <= maintenant + RESUME_AVANT_MS && c.d >= maintenant - 3 * 3600_000 && niveauAgenda(reglages, c) === 'resume') return false;
  return true;
}

/**
 * Résultats DIFFÉRÉS de l'agenda (compétitions et équipes que le relevé ESPN ne couvre pas) : pour chaque match devenu terminé et chaque appareil dont les règles
 * donnent « score final » (ou « detail » avec la fin cochée) ou « résumé », envoi « Terminé : … » ou entrée dans le résumé groupé. Mêmes clés D1 que la voie ESPN (id
 * d'événement ESPN quand il existe) : un match déjà notifié par ESPN n'est jamais renotifié ; une fin déjà décidée par ESPN (même sans envoi) est laissée telle quelle.
 */
export async function traiterAgenda({ env, db, appareils, candidats, maintenant, minutes, bilan, budget }) {
  const agenda = [...appareils.values()].filter((d) => d.agenda);
  const dues = candidats.filter((c) => c.s === 'F' && c.d >= maintenant - 6 * 3600_000).sort((a, b) => a.d - b.d);
  if (!agenda.length || !dues.length) return;
  const cle = (c) => (c.e && compConnue(c.k) ? c.e : c.id);
  const espn = dues.filter((c) => c.e && compConnue(c.k)).map((c) => ({ comp: c.k, id: c.e }));
  const decidees = espn.length ? await S.lireFinsDecidees(db, espn) : new Set(); budget.noterD1();
  const ecritures = [];
  for (const c of dues) {
    const id = cle(c);
    if (decidees.has(`${c.k}:${id}`)) continue;
    const etat = { id, id_page: id === c.e ? undefined : c.id, dom_nom: c.h.n, ext_nom: c.a.n, score_dom: c.h.s, score_ext: c.a.s, tab_dom: c.tab ? c.tab[0] : null, tab_ext: c.tab ? c.tab[1] : null };
    let msg = null;
    for (const d of agenda) {
      if (c.d < (d.maj || 0) - 4 * 3600_000) continue;   // fini avant que l'appareil ait réglé ses notifications : jamais annoncé
      const niveau = niveauAgenda(d.reglages, c);
      if (niveau === 'score_final') {
        if (enSilence(d.reglages.silence, minutes)) continue;
        msg = msg || composerMessage({ type: 'fin', prio: 0, cle: 'fin' }, c.k, etat, env.LIEN_PAGE);
        ecritures.push(S.requeteEnvoi(db, d.id, `${c.k}:${id}:fin`, 0, msg, maintenant));
      } else if (niveau === 'resume') { ecritures.push(S.requeteResumeAjout(db, d.id, c.k, etat, maintenant)); bilan.resumes++; }
    }
  }
  bilan.agenda = dues.length;
  if (ecritures.length) await db.batch(ecritures);
}

/** Les notifications d'abord ; puis, sur le budget qu'elles laissent (même si elles ont échoué), les battements (declencheur.js) et les pannes (pannes.js). */
export async function executerCron(env, deps = {}) {
  const maintenant = deps.maintenant ?? Date.now();
  const fetchFn = deps.fetch ?? fetch;
  const budget = new Budget();
  const suite = {};   // abonnés des alertes de panne, relevés avec les autres
  try {
    return await executerNotifications(env, { maintenant, fetchFn, budget, suite });
  } finally {
    try { await declencher({ env, stock: S.stockageCache(env.DB), fetchFn, budget, maintenant }); } catch { /* base indisponible : repris à la minute suivante */ }
    if (suite.pannes) {
      try { await traiterPannes({ env, db: env.DB, devices: suite.pannes, fetchFn, budget, maintenant }); }
      catch (e) { try { await S.requeteJournal(env.DB, maintenant, 'erreur', `pannes: ${e && e.message ? e.message : e}`).run(); } catch { /* base indisponible */ } }
    }
  }
}

async function executerNotifications(env, { maintenant, fetchFn, budget, suite }) {
  const db = env.DB, stock = S.stockageCache(db);
  const bilan = { t: maintenant, releves: 0, matchs: 0, evenements: 0, resumes: 0, envoyes: 0, echecs: 0, erreurs: [] };
  const compte = lireCompteService(env.FIREBASE_COMPTE_SERVICE);
  if (!compte) { bilan.inactif = 'FIREBASE_COMPTE_SERVICE absent ou illisible : aucun relevé, aucun envoi'; await stock.ecrire('derniere_exec', bilan); return bilan; }
  if (new Date(maintenant).getUTCMinutes() === 7) await S.purger(db, maintenant);

  const abonnes = await S.lireAbonnes(db, analyserReglages); budget.noterD1();
  suite.pannes = abonnes.get('pannes');
  const attente = await S.compterEnvoisEnAttente(db); budget.noterD1();
  if (!abonnes.size && !attente) { await stock.ecrire('derniere_exec', bilan); return bilan; }

  const { ref } = await chargerReference(stock, fetchFn, env.DONNEES_URL, budget, maintenant);
  const appareils = new Map();
  for (const l of abonnes.values()) for (const d of l) {
    if (!appareils.has(d.id)) appareils.set(d.id, { ...d, niveaux: niveauxParCompetition(d.reglages), agenda: suitAgenda(d.reglages) });
    d.niveaux = appareils.get(d.id).niveaux;
  }
  // L'agenda (phase, équipes françaises prouvées) n'est lu que si une règle en a besoin.
  const besoinAgenda = [...appareils.values()].some((d) => d.reglages.regles.some((g) => g.niveau !== 'aucune' && (g.phase === 'finale' || g.type === 'francais_continental' || g.type === 'equipe_france')));
  // ... ni pour servir les résultats différés (compétitions / équipes hors relevé ESPN) : relevé plus serré tant qu'un tel match est en cours.
  const appareilsAgenda = [...appareils.values()].filter((d) => d.agenda);
  const pertinent = (c) => appareilsAgenda.some((d) => niveauAgenda(d.reglages, c) !== 'aucune');
  const { matchs: agenda, aTraiter, suivis: suivisAgenda } = await chargerAgenda(stock, fetchFn, env.DONNEES_URL, budget, maintenant, besoinAgenda || appareilsAgenda.length > 0, appareilsAgenda.length ? pertinent : null);
  const etats = await S.lireEtatsComp(db);
  const jour = jourParis(maintenant), veille = veilleDe(jour), demain = jourParis(maintenant + 86_400_000);
  const minutes = minutesParis(maintenant);
  const matchsOuverts = new Map();
  if (heureParis(maintenant) < 6) for (const c of abonnes.keys()) if (compConnue(c)) matchsOuverts.set(c, await S.matchsNonTerminesDuJour(db, c, veille));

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
    const obs = [...obsParId.values()].map((m) => appliquerAgenda(m, comp, agenda));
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
        for (const d of devices) {
          const decision = decider(d.reglages, comp, m, evt, ref, minutes);
          if (decision === 'envoyer') {
            msg = msg || composerMessage(evt, comp, etat, env.LIEN_PAGE);
            ecritures.push(S.requeteEnvoi(db, d.id, `${comp}:${m.id}:${evt.cle}`, evt.prio, msg, maintenant));
          } else if (decision === 'resume') { ecritures.push(S.requeteResumeAjout(db, d.id, comp, etat, maintenant)); bilan.resumes++; }
        }
      }
      if (!identique(prec, etat)) ecritures.push(S.requeteUpsertMatch(db, comp, jourParis(m.debut), etat));
      if (m.statut === 'pre' && m.debut - maintenant <= 90 * 60_000 && !etat.notifies.includes('compo') && (!etat.compo_essai || maintenant - etat.compo_essai >= 5 * 60_000)
          && devices.some((d) => evaluerMatch(d.reglages, comp, m, ref).evenements.has('compositions'))) candidatsCompo.push({ comp, obs: m, etat, devices });
    }
    const { prochain, direct } = prochainReleve(obs.filter((m) => m.statut === 'pre' || m.statut === 'in'), maintenant, pasReleve(devices, comp));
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

  // 2 bis. Résultats différés de l'agenda (compétitions et équipes sans relevé ESPN).
  if (aTraiter.length && appareilsAgenda.length) {
    try { await traiterAgenda({ env, db, appareils, candidats: aTraiter, maintenant, minutes, bilan, budget }); await acquitterAgenda(stock); }
    catch (e) { bilan.erreurs.push(`agenda: ${e.message || e}`); }
  } else if (aTraiter.length) await acquitterAgenda(stock);

  // 2 ter. Alertes de transferts des clubs et joueurs favoris (fichier publié, toutes les 10 minutes).
  if (abonnes.has('transferts')) {
    try { await traiterTransferts({ env, db, devices: abonnes.get('transferts'), fetchFn, budget, maintenant, minutes, bilan }); }
    catch (e) { bilan.erreurs.push(`transferts: ${e.message || e}`); }
  }

  // 2 quater. Cyclisme (fichier publié par le pipeline, toutes les 10 minutes).
  if (abonnes.has('velo')) {
    try { await traiterVelo({ env, db, devices: abonnes.get('velo'), fetchFn, budget, maintenant, minutes, bilan }); }
    catch (e) { bilan.erreurs.push(`velo: ${e.message || e}`); }
  }

  // 3. Résumés groupés « nouveaux résultats » : un envoi par appareil dont plus aucun match « résumé » n'est en cours ni imminent.
  if (appareils.size) await traiterResumes({ env, db, appareils, ref, maintenant, minutes, bilan, budget, suivisAgenda });

  // 4. Envois FCM.
  if (budget.fetchRestants > 0) await envoyer({ env, db, stock, compte, fetchFn, budget, maintenant, bilan });
  await stock.ecrire('derniere_exec', { ...bilan, budget: budget.resume() });
  return bilan;
}

export async function traiterResumes({ env, db, appareils, ref, maintenant, minutes, bilan, budget, suivisAgenda = [] }) {
  const attentes = await S.lireResumesEnAttente(db); budget.noterD1();
  const parAppareil = new Map();
  for (const l of attentes) { if (!appareils.has(l.appareil_id)) continue; if (!parAppareil.has(l.appareil_id)) parAppareil.set(l.appareil_id, []); parAppareil.get(l.appareil_id).push(l); }
  if (!parAppareil.size) return;
  const actifs = await S.lireMatchsActifs(db, maintenant, RESUME_AVANT_MS); budget.noterD1();
  for (const [id, toutes] of parAppareil) {
    const lignes = minutes >= RESUME_VELO_DES ? toutes : toutes.filter((l) => l.comp !== 'velo');
    if (!resumeAEnvoyer({ lignes, reglages: appareils.get(id).reglages, actifs, actifsAgenda: suivisAgenda, ref, maintenant, minutes })) continue;
    const msg = composerResume(lignes, env.LIEN_PAGE);
    const premier = Math.min(...lignes.map((l) => l.fin_le));
    await db.batch([S.requeteEnvoi(db, id, `resume:${premier}`, 2, msg, maintenant), ...S.requeteResumesEnvoyes(db, id, lignes, maintenant)]);
    bilan.resumes_envoyes = (bilan.resumes_envoyes || 0) + 1;
  }
}

const CANAL_CYCLISME = '+c2';   // = ApiNotifs.CAPACITES (APK)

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
    const resume = data.type === 'resume';   // canal distinct, priorité normale
    // Canal cyclisme : seulement pour un APK qui l'a annoncé à l'enregistrement (suffixe de version_appli) ; sinon canal par défaut, comme avant
    const velo = data.type === 'velo' && typeof e.version === 'string' && e.version.endsWith(CANAL_CYCLISME);
    return { e, r: await envoyerMessage(fetchFn, projet, acces, e.jeton, { titre: e.titre, corps: e.corps, data: Object.fromEntries(Object.entries(data).filter(([, v]) => typeof v === 'string')),
      ...(resume ? { canal: 'resumes_resultats', priorite: 'NORMAL' } : velo ? { canal: 'cyclisme_resultats', priorite: 'NORMAL' } : {}) }) };
  });
  const ecritures = [];
  for (const { e, r } of resultats) {
    if (r.ok) { ecritures.push(S.requeteEnvoiFait(db, e.id, maintenant)); bilan.envoyes++; }
    else if (r.invalide) { ecritures.push(...S.requeteSupprimerAppareil(db, e.appareil_id)); bilan.echecs++; }
    else { ecritures.push(S.requeteEnvoiEssai(db, e.id)); bilan.echecs++; if (r.auth) { oublierJeton(); await stock.ecrire('fcm_jeton', { expire: 0 }); } }
  }
  if (ecritures.length) await db.batch(ecritures);
}
