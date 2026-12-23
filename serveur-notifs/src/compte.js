// Comptes (étape 4) : données synchronisées entre les téléphones d'une même personne (favoris, réglages de notification, affichage).
//
//   GET    /compte/donnees   données du compte             (Authorization: Bearer <jeton d'identité Firebase>)
//   PUT    /compte/donnees   remplace les données ; met à jour les réglages de TOUS les appareils liés
//   POST   /compte/lier      lie l'appareil courant au compte (Authorization: Appareil … ET X-Jeton-Compte: Bearer <jeton>) ; il prend les réglages du compte s'il y en a
//   POST   /compte/delier    délie l'appareil courant (en-tête Appareil seul : déconnexion)
//   DELETE /compte           supprime les données du compte et délie ses appareils (Bearer)
//
// Ne stocke que l'identifiant Firebase (`sub`) et, pour l'afficher, l'adresse e-mail du jeton. Aucun autre champ du jeton n'est gardé.
// « Dernier écrit gagne » : `maj` (ms, horloge de l'appareil qui a modifié) ; un PUT plus ancien que ce qui est stocké est refusé (409) et renvoie l'état du compte.
import { validerReglages, ID_COURSE_VELO, ID_COUREUR_VELO } from './reglages.js';
import { verifierJetonFirebase } from './jeton_firebase.js';

export const VERSION_COMPTE = 1;
export const TAILLE_COMPTE_MAX = 128 * 1024;
export const LIMITES_COMPTE = { competitions: 200, equipes: 400, joueurs: 300, appareils: 10, velo: 200, notifs: 48 * 1024, affichage_cles: 8, affichage: 16 * 1024 };
const CLE_COMP = /^[A-Za-z0-9._:-]{1,40}$/;
const CLE_EQUIPE = /^[A-Za-z0-9._:-]{1,80}$/;
const CLES_AFFICHAGE = ['competitions-sections-ouvertes', 'equipes-menus-ouverts', 'joueurs-sections-ouvertes'];
const ECART_HORLOGE_MS = 10 * 60_000;   // une `maj` plus avancée que cela sur l'horloge du serveur est ramenée à l'heure du serveur

const objet = (x) => !!x && typeof x === 'object' && !Array.isArray(x);
const taille = (x) => new TextEncoder().encode(JSON.stringify(x)).length;
const primitif = (v) => v === null || ['string', 'number', 'boolean'].includes(typeof v);

/** Entrée de favori joueur : copie légère d'une ligne d'index (clés courtes, valeurs simples). */
function joueurValide(j) {
  if (!objet(j) || Object.keys(j).length > 24) return false;
  for (const [k, v] of Object.entries(j)) {
    if (!/^[A-Za-z0-9_]{1,24}$/.test(k)) return false;
    if (typeof v === 'string') { if (v.length > 1000) return false; }
    else if (Array.isArray(v)) { if (v.length > 30 || !v.every((x) => primitif(x) && (typeof x !== 'string' || x.length <= 200))) return false; }
    else if (!primitif(v) || (typeof v === 'number' && !Number.isFinite(v))) return false;
  }
  return taille(j) <= 4096;
}
const cleJoueur = (e) => (e.i ? `i:${e.i}` : `c:${e.c}:${e.p}`);

/** Valide et normalise les données d'un compte. `{ ok, donnees, erreurs, avertissements }`. */
export function validerDonneesCompte(brut) {
  const erreurs = [], avertissements = [];
  if (!objet(brut)) return { ok: false, erreurs: ['document attendu : un objet JSON'] };
  const permis = ['version', 'maj', 'favoris', 'notifs', 'reglages', 'affichage'];
  for (const k of Object.keys(brut)) if (!permis.includes(k)) erreurs.push(`champ inconnu : ${k}`);
  if (brut.version !== undefined && brut.version !== VERSION_COMPTE) erreurs.push(`version ${VERSION_COMPTE} attendue`);
  if (!Number.isFinite(brut.maj) || brut.maj < 0) erreurs.push('maj : horodatage en millisecondes attendu');

  const f = brut.favoris === undefined ? {} : brut.favoris;
  const favoris = { competitions: [], equipes: [], joueurs: [] };
  if (!objet(f)) erreurs.push('favoris : objet attendu');
  else {
    for (const k of Object.keys(f)) if (!(k in favoris) && k !== 'velo') erreurs.push(`favoris.${k} : champ inconnu`);
    const liste = (nom, motif, max) => {
      const v = f[nom] === undefined ? [] : f[nom];
      if (!Array.isArray(v)) { erreurs.push(`favoris.${nom} : tableau attendu`); return; }
      if (v.length > max) { erreurs.push(`favoris.${nom} : ${max} entrées au plus`); return; }
      const vus = new Set();
      for (const x of v) {
        if (typeof x !== 'string' || !motif.test(x)) { erreurs.push(`favoris.${nom} : valeur refusée`); return; }
        if (!vus.has(x)) { vus.add(x); favoris[nom].push(x); }
      }
    };
    liste('competitions', CLE_COMP, LIMITES_COMPTE.competitions);
    liste('equipes', CLE_EQUIPE, LIMITES_COMPTE.equipes);
    const j = f.joueurs === undefined ? [] : f.joueurs;
    if (!Array.isArray(j)) erreurs.push('favoris.joueurs : tableau attendu');
    else if (j.length > LIMITES_COMPTE.joueurs) erreurs.push(`favoris.joueurs : ${LIMITES_COMPTE.joueurs} entrées au plus`);
    else {
      const vus = new Set();
      for (const e of j) {
        if (!joueurValide(e) || (!e.i && !(e.c && e.p)) || typeof e.n !== 'string' || !e.n) { erreurs.push('favoris.joueurs : entrée refusée'); break; }
        if (!vus.has(cleJoueur(e))) { vus.add(cleJoueur(e)); favoris.joueurs.push(e); }
      }
    }
  }

  // Favoris cyclisme (facultatif) : absent = ceux du compte sont conservés (voir le PUT).
  if (objet(f) && f.velo !== undefined && f.velo !== null) {
    const x = f.velo, motifs = { courses: ID_COURSE_VELO, categories: /^[a-z_]{2,20}$/, coureurs: ID_COUREUR_VELO };
    if (!objet(x) || Object.keys(x).some((k) => !motifs[k])) erreurs.push('favoris.velo : { courses, categories, coureurs } attendu');
    else {
      const velo = {};
      for (const [k, motif] of Object.entries(motifs)) {
        const v = x[k] === undefined ? [] : x[k];
        if (!Array.isArray(v) || v.length > LIMITES_COMPTE.velo || v.some((e) => typeof e !== 'string' || !motif.test(e))) erreurs.push(`favoris.velo.${k} : valeur refusée`);
        else velo[k] = [...new Set(v)];
      }
      favoris.velo = velo;
    }
  }

  let notifs = null;
  if (brut.notifs !== undefined && brut.notifs !== null) {
    const n = brut.notifs;
    if (!objet(n) || !Array.isArray(n.regles) || (n.exclus !== undefined && !Array.isArray(n.exclus))) erreurs.push('notifs : objet avec `regles` (tableau) attendu');
    else if (taille(n) > LIMITES_COMPTE.notifs) erreurs.push(`notifs : ${LIMITES_COMPTE.notifs / 1024} Ko au plus`);
    else notifs = n;
  }

  let reglages = null;
  if (brut.reglages !== undefined && brut.reglages !== null) {
    const v = validerReglages(brut.reglages);
    if (!v.ok) erreurs.push(...(v.erreurs || ['reglages refusés']).map((e) => `reglages : ${e}`));
    else { reglages = v.reglages; avertissements.push(...(v.avertissements || [])); }
  }

  const affichage = {};
  if (brut.affichage !== undefined && brut.affichage !== null) {
    const a = brut.affichage;
    if (!objet(a)) erreurs.push('affichage : objet attendu');
    else if (taille(a) > LIMITES_COMPTE.affichage) erreurs.push('affichage : trop volumineux');
    else for (const [k, v] of Object.entries(a)) {
      if (!CLES_AFFICHAGE.includes(k)) erreurs.push(`affichage.${k} : champ inconnu`);
      else if (!objet(v) || Object.keys(v).length > 200 || Object.values(v).some((x) => typeof x !== 'boolean')) erreurs.push(`affichage.${k} : objet de booléens attendu`);
      else affichage[k] = v;
    }
  }
  if (erreurs.length) return { ok: false, erreurs };
  return { ok: true, donnees: { version: VERSION_COMPTE, favoris, notifs, reglages, affichage }, maj: Math.floor(brut.maj), avertissements };
}

const JSON_SUR = (s) => { try { return JSON.parse(s); } catch { return null; } };

/**
 * Traite les routes /compte*. `h` = outils de api.js : { reponse, erreur, lireCorps, authentifierAppareil, ecrireReglages, cors, maintenant }.
 * Renvoie null si le chemin n'est pas une route de compte.
 */
export async function gererCompte(req, env, deps, h) {
  const url = new URL(req.url);
  const routes = { '/compte/donnees': ['GET', 'PUT'], '/compte/lier': ['POST'], '/compte/delier': ['POST'], '/compte': ['DELETE'] };
  const permises = routes[url.pathname];
  if (!permises) return null;
  const { reponse, erreur, cors, maintenant } = h;
  if (!permises.includes(req.method)) return erreur(405, 'methode_non_permise', 'méthode non permise', cors);
  const db = env.DB;

  // --- déconnexion : l'appareil seul suffit (jamais besoin du jeton, qui peut être expiré hors ligne)
  if (url.pathname === '/compte/delier') {
    const a = await h.authentifierAppareil(req, db);
    if (!a) return erreur(401, 'non_authentifie', 'Authorization invalide', cors);
    await db.prepare('UPDATE appareils SET compte_uid = NULL WHERE id = ?').bind(a.id).run();
    return reponse({ lie: false }, 200, cors);
  }

  // --- jeton d'identité Firebase
  // /compte/lier porte DEUX identités : `Authorization: Appareil …` et `X-Jeton-Compte: Bearer <jeton>` (un même en-tête ne peut pas servir deux fois)
  const entete = url.pathname === '/compte/lier' ? req.headers.get('x-jeton-compte') : req.headers.get('authorization');
  const m = /^Bearer ([A-Za-z0-9_.-]+)$/.exec(entete || '');
  if (!m) return erreur(401, 'jeton_manquant', 'jeton Firebase attendu (Authorization: Bearer)', cors);
  let id;
  try { id = await verifierJetonFirebase(m[1], env.FCM_PROJECT_ID, deps.fetch || fetch, maintenant); }
  catch { return erreur(503, 'verification_indisponible', 'clés de vérification indisponibles, réessayez', cors); }
  if (!id.ok) return erreur(401, 'jeton_invalide', 'jeton Firebase refusé', cors);
  const uid = id.uid;

  if (url.pathname === '/compte/donnees' && req.method === 'GET') {
    const l = await db.prepare('SELECT donnees, maj_client, maj_le, email FROM comptes WHERE uid = ?').bind(uid).first();
    if (!l) return reponse({ existe: false, email: id.email }, 200, cors);
    return reponse({ existe: true, email: l.email, maj: l.maj_client, maj_le: l.maj_le, donnees: JSON_SUR(l.donnees) }, 200, cors);
  }

  if (url.pathname === '/compte/donnees') {   // PUT
    const c = await h.lireCorps(req, TAILLE_COMPTE_MAX);
    if (c.err) return erreur(Number(c.err[0]), c.err[1], c.err[2], cors);
    const v = validerDonneesCompte(c.json);
    if (!v.ok) return erreur(422, 'donnees_invalides', 'données refusées', cors, { details: v.erreurs });
    const actuel = await db.prepare('SELECT donnees, maj_client FROM comptes WHERE uid = ?').bind(uid).first();
    const maj = Math.min(v.maj, maintenant + ECART_HORLOGE_MS);
    if (actuel && maj < actuel.maj_client) return erreur(409, 'conflit', "le compte contient une version plus récente", cors, { existe: true, maj: actuel.maj_client, donnees: JSON_SUR(actuel.donnees) });
    // Cyclisme : un écran qui ne le connaît pas n'envoie pas ces champs ; ceux du compte sont alors conservés (effacement : listes ou `regles` vides).
    const ancien = actuel ? JSON_SUR(actuel.donnees) || {} : {};
    if (!v.donnees.favoris.velo && ancien.favoris && ancien.favoris.velo) v.donnees.favoris.velo = ancien.favoris.velo;
    let propager = !!v.donnees.reglages;
    if (ancien.reglages && ancien.reglages.velo) {
      if (!v.donnees.reglages) v.donnees.reglages = ancien.reglages;   // rien de neuf à propager
      else if (!v.donnees.reglages.velo) v.donnees.reglages.velo = ancien.reglages.velo;
    }
    if (!actuel) {
      const n = await db.prepare('SELECT COUNT(*) AS n FROM comptes').first();
      if (n && n.n >= Number(env.COMPTES_MAX || 5000)) return erreur(503, 'capacite_atteinte', 'nombre maximal de comptes atteint', cors);
    }
    await db.prepare('INSERT INTO comptes (uid, email, donnees, maj_client, maj_le, cree_le) VALUES (?1,?2,?3,?4,?5,?5) ON CONFLICT(uid) DO UPDATE SET email=?2, donnees=?3, maj_client=?4, maj_le=?5')
      .bind(uid, id.email, JSON.stringify(v.donnees), maj, maintenant).run();
    let appareils = 0;
    if (propager) {   // les réglages de notification de chaque appareil lié suivent ceux du compte
      const { results } = await db.prepare('SELECT id FROM appareils WHERE compte_uid = ?').bind(uid).all();
      for (const a of results || []) { await h.ecrireReglages(db, a.id, v.donnees.reglages, maintenant); appareils++; }
    }
    return reponse({ enregistre: true, maj, maj_le: maintenant, appareils_mis_a_jour: appareils, avertissements: v.avertissements }, 200, cors);
  }

  if (url.pathname === '/compte/lier') {
    const a = await h.authentifierAppareil(req, db);
    if (!a) return erreur(401, 'non_authentifie', 'Authorization (appareil) invalide', cors);
    const { results } = await db.prepare('SELECT id FROM appareils WHERE compte_uid = ? AND id != ? ORDER BY actif_le DESC').bind(uid, a.id).all();
    const autres = results || [];
    const aDelier = autres.slice(LIMITES_COMPTE.appareils - 1);   // trop d'appareils : les moins récemment actifs sont déliés (jamais de blocage)
    const ecritures = [db.prepare('UPDATE appareils SET compte_uid = ? WHERE id = ?').bind(uid, a.id), ...aDelier.map((x) => db.prepare('UPDATE appareils SET compte_uid = NULL WHERE id = ?').bind(x.id))];
    await db.batch(ecritures);
    const l = await db.prepare('SELECT donnees FROM comptes WHERE uid = ?').bind(uid).first();
    const reglages = l && JSON_SUR(l.donnees) && JSON_SUR(l.donnees).reglages;
    if (reglages) await h.ecrireReglages(db, a.id, reglages, maintenant);
    return reponse({ lie: true, appareil_id: a.id, reglages_appliques: !!reglages, appareils_delies: aDelier.length }, 200, cors);
  }

  // DELETE /compte
  const { results } = await db.prepare('SELECT id FROM appareils WHERE compte_uid = ?').bind(uid).all();
  await db.batch([db.prepare('UPDATE appareils SET compte_uid = NULL WHERE compte_uid = ?').bind(uid), db.prepare('DELETE FROM comptes WHERE uid = ?').bind(uid)]);
  return reponse({ supprime: true, appareils_delies: (results || []).length }, 200, cors);
}
