// Déclencheur des collectes (décision 9A) : le cron du Worker ne fait qu'UNE chose pour chacun des 4 dépôts, s'assurer que son `battement.yml` tourne
// (lecture des derniers passages ; aucun en file ni en cours = relance par workflow_dispatch sur main). Les règles métier restent dans les scripts de
// veille des dépôts, exécutés par ces battements. Sans le secret GITHUB_JETON : aucune requête, aucune écriture.
// Limites : un dépôt au plus par exécution (2 sous-requêtes), après les notifications et sur le budget qu'elles laissent ; un dépôt vérifié au plus
// toutes les 10 minutes ; une tentative de relance au plus toutes les 30 minutes par dépôt (les échecs comptent).
// Le jeton ne part que vers api.github.com (adresse fixe, redirection refusée) et n'est jamais écrit : ni journal, ni base, ni /sante (seul le code
// HTTP d'un échec est mémorisé, jamais le corps d'une réponse ni le message d'une erreur).
export const PROPRIETAIRE = 'Camelbaggy';
export const DEPOTS = ['coupes-europe', 'donnees-football', 'courses-cyclistes', 'courses-cyclistes-archives'];
export const PAS_VERIFICATION_MS = 10 * 60_000;
export const PAS_RELANCE_MS = 30 * 60_000;
export const TAILLE_PASSAGES = 100_000;   // 5 passages : estimation haute
export const CLE_ETAT = 'declencheur';

export const jetonGithub = (env) => String(env.GITHUB_JETON || '').trim();

const adresse = (depot, suite) => `https://api.github.com/repos/${PROPRIETAIRE}/${depot}/actions/workflows/battement.yml/${suite}`;
export const entetes = (jeton) => ({ authorization: `Bearer ${jeton}`, accept: 'application/vnd.github+json', 'x-github-api-version': '2022-11-28', 'user-agent': 'football-notifs/1.0' });

/** 403 / 429 dus à la limite de débit de GitHub : ce n'est pas un jeton refusé. */
export const limiteDeDebit = (r, texte) => r.status === 429 || (r.status === 403 && (r.headers?.get('x-ratelimit-remaining') === '0' || !!r.headers?.get('retry-after') || /rate limit/i.test(texte)));
const motifHttp = (r, texte) => (r.status === 403 && limiteDeDebit(r, texte) ? 'limite de débit' : `HTTP ${r.status}`);

/** Le dépôt à vérifier maintenant : celui qui attend depuis le plus longtemps parmi ceux dus (null : aucun). */
export function depotDu(depots, maintenant) {
  const dus = DEPOTS.filter((d) => maintenant - ((depots[d] || {}).verifie || 0) >= PAS_VERIFICATION_MS);
  return dus.sort((a, b) => ((depots[a] || {}).verifie || 0) - ((depots[b] || {}).verifie || 0))[0] || null;
}

export async function declencher({ env, stock, fetchFn, budget, maintenant }) {
  const jeton = jetonGithub(env);
  if (!jeton) return null;
  const etat = (await stock.lire(CLE_ETAT)) || {};
  const depots = etat.depots || {};
  const depot = depotDu(depots, maintenant);
  // Rien si les notifications n'ont pas laissé de quoi lire ET relancer : le dépôt reste dû, repris à la minute suivante.
  if (!depot || budget.fetchRestants < 2 || !budget.peutLire(TAILLE_PASSAGES)) return null;

  const d = { ...depots[depot], verifie: maintenant };
  const garder = async () => { await stock.ecrire(CLE_ETAT, { depots: { ...depots, [depot]: d } }); };
  const echec = async (etape, motif) => { Object.assign(d, { etat: 'erreur', erreur: `${etape} : ${motif}`, erreur_le: maintenant }); await garder(); return { depot, ...d }; };
  const reussite = (nouvelEtat) => { d.etat = nouvelEtat; delete d.erreur; delete d.erreur_le; };

  let passages;
  budget.reserverFetch(1);
  try {
    const r = await fetchFn(adresse(depot, 'runs?per_page=5&exclude_pull_requests=true'), { headers: entetes(jeton), redirect: 'manual' });
    const texte = await r.text();
    if (!r.ok) return await echec('lecture', motifHttp(r, texte));
    budget.noterOctets(texte.length);
    passages = JSON.parse(texte).workflow_runs;
  } catch { return await echec('lecture', 'réseau ou réponse illisible'); }
  if (!Array.isArray(passages)) return await echec('lecture', 'réponse illisible');

  if (passages.some((p) => p && p.status !== 'completed')) { reussite('actif'); delete d.arret_depuis; delete d.arret_vu; await garder(); return { depot, ...d }; }
  d.arret_depuis = d.arret_depuis || maintenant;   // vu arrêté (pannes.js : alerte si cela dure 30 minutes)
  d.arret_vu = maintenant;
  if (maintenant - (d.tentative || 0) < PAS_RELANCE_MS) {   // arrêté mais relancé il y a peu : l'erreur éventuelle reste visible
    if (!d.erreur) d.etat = 'arrete_en_attente';
    await garder(); return { depot, ...d };
  }
  d.tentative = maintenant;
  await garder();   // écrit AVANT l'envoi : une exécution interrompue ou concurrente ne relance pas deux fois
  budget.reserverFetch(1);
  try {
    const r = await fetchFn(adresse(depot, 'dispatches'), { method: 'POST', headers: entetes(jeton), body: JSON.stringify({ ref: 'main' }), redirect: 'manual' });
    const texte = await r.text().catch(() => '');
    if (!r.ok) return await echec('relance', motifHttp(r, texte));
  } catch { return await echec('relance', 'réseau'); }
  d.relance = maintenant;
  reussite('relance');
  await garder();
  return { depot, ...d };
}

/** Vue publique pour /sante : état par dépôt, dates en millisecondes, jamais le jeton. */
export function etatPublic(env, etat) {
  if (!jetonGithub(env)) return { configure: false };
  const depots = (etat && etat.depots) || {};
  return { configure: true, depots: Object.fromEntries(DEPOTS.map((n) => {
    const d = depots[n] || {};
    return [n, { etat: d.etat || null, verifie: d.verifie || null, derniere_relance: d.relance || null, erreur: d.erreur || null, erreur_le: d.erreur_le || null }];
  })) };
}
