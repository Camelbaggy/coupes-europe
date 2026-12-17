// API HTTPS. Réponses JSON, CORS limité à l'origine de la page, validation stricte, tailles bornées.
//
//   GET    /sante                       état du serveur (sans authentification)
//   POST   /appareil                    enregistre / rafraîchit un jeton FCM ; renvoie { appareil_id, secret? }
//   DELETE /appareil                    supprime l'appareil (Authorization requis)
//   GET    /reglages                    réglages de l'appareil (Authorization requis)
//   PUT    /reglages                    remplace les réglages (Authorization requis)
//   GET|PUT /compte/donnees, POST /compte/lier, POST /compte/delier, DELETE /compte   comptes (étape 4, voir compte.js ; jeton d'identité Firebase)
//
// Réglages : version 2 (règles = cible + niveau, voir reglages.js) ; un document de version 1 est accepté (PUT) et migré, et un ancien enregistrement est
// migré à la lecture (GET). Le serveur ne renvoie que la version 2.
// Authorization : `Appareil <appareil_id>.<secret>` (le secret n'est renvoyé qu'à l'enregistrement ; seule son empreinte SHA-256 est stockée).
// Étape 4 : les routes /compte* acceptent un jeton Firebase Auth (`Bearer <jeton>`), sans changer les routes ci-dessus.
import { validerReglages, reglagesParDefaut, competitionsAbonnees, suitAgenda, TAILLE_MAX, VERSION_REGLAGES } from './reglages.js';
import { hex, octetsAleatoires, b64url, sha256Hex, egalConstant } from './util.js';
import { requeteSupprimerAppareil } from './stockage.js';
import { lireCompteService } from './fcm.js';
import { gererCompte } from './compte.js';

export const VERSION_API = 1;
const TAILLE_APPAREIL_MAX = 4 * 1024;
const JETON_FCM = /^[A-Za-z0-9_:.\-]{50,4096}$/;
const ID_APPAREIL = /^a_[0-9a-f]{16}$/;
const SECRET = /^[A-Za-z0-9_-]{43}$/;

export function entetesCors(req, env) {
  const origine = req.headers.get('origin');
  const h = { vary: 'Origin' };
  if (origine && origine === env.ORIGINE_AUTORISEE) {
    h['access-control-allow-origin'] = origine;
    h['access-control-allow-methods'] = 'GET, POST, PUT, DELETE, OPTIONS';
    h['access-control-allow-headers'] = 'Authorization, Content-Type, X-Jeton-Compte';
    h['access-control-max-age'] = '86400';
  }
  return h;
}

const reponse = (corps, statut, cors) => new Response(statut === 204 ? null : JSON.stringify(corps), {
  status: statut, headers: { ...cors, 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' } });
const erreur = (statut, code, message, cors, plus = {}) => reponse({ erreur: code, message, ...plus }, statut, cors);

async function lireCorps(req, max) {
  const type = (req.headers.get('content-type') || '').toLowerCase();
  if (!type.startsWith('application/json')) return { err: ['415', 'type_non_pris_en_charge', 'Content-Type: application/json attendu'] };
  const annonce = Number(req.headers.get('content-length') || 0);
  if (annonce > max) return { err: ['413', 'corps_trop_gros', `corps limité à ${max} octets`] };
  const texte = await req.text();
  if (new TextEncoder().encode(texte).length > max) return { err: ['413', 'corps_trop_gros', `corps limité à ${max} octets`] };
  try { return { json: JSON.parse(texte) }; } catch { return { err: ['400', 'json_invalide', 'JSON illisible'] }; }
}

export async function authentifier(req, db) {
  const h = req.headers.get('authorization') || '';
  const m = /^Appareil (a_[0-9a-f]{16})\.([A-Za-z0-9_-]{43})$/.exec(h);
  if (!m) return null;
  const ligne = await db.prepare('SELECT id, secret_hash, jeton_fcm FROM appareils WHERE id = ?').bind(m[1]).first();
  if (!ligne) return null;
  return egalConstant(ligne.secret_hash, await sha256Hex(m[2])) ? ligne : null;
}

export async function ecrireReglages(db, id, r, maintenant) {
  const comps = competitionsAbonnees(r);
  await db.batch([
    db.prepare('INSERT INTO reglages (appareil_id, version, json, maj_le) VALUES (?1,?2,?3,?4) ON CONFLICT(appareil_id) DO UPDATE SET version=?2, json=?3, maj_le=?4').bind(id, r.version, JSON.stringify(r), maintenant),
    db.prepare('DELETE FROM abonnements_comp WHERE appareil_id = ?').bind(id),
    ...comps.map((c) => db.prepare('INSERT INTO abonnements_comp (appareil_id, competition) VALUES (?,?)').bind(id, c)),
    // Pseudo-compétition « agenda » : appareil à servir par l'agenda publié (résultats différés), sans relevé ESPN (jamais renvoyée comme compétition suivie).
    ...(suitAgenda(r) ? [db.prepare("INSERT INTO abonnements_comp (appareil_id, competition) VALUES (?, 'agenda')").bind(id)] : []),
  ]);
  return comps;
}

export async function gererRequete(req, env, deps = {}) {
  const cors = entetesCors(req, env);
  const url = new URL(req.url);
  const maintenant = deps.maintenant ?? Date.now();
  const db = env.DB;
  const origine = req.headers.get('origin');
  if (origine && origine !== env.ORIGINE_AUTORISEE) return erreur(403, 'origine_refusee', 'origine non autorisée', cors);
  if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
  try {
    if (url.pathname === '/diag-espn' && req.method === 'GET') {
      // Diagnostic TEMPORAIRE : quels hôtes ESPN répondent au Worker (codes HTTP seulement).
      const cibles = [
        'https://site.web.api.espn.com/apis/site/v2/sports/soccer/uefa.europa.conf/scoreboard?dates=20261217',
        'https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.europa.conf/scoreboard?dates=20261217',
        'https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.europa.conf/scoreboard',
        'https://sports.core.api.espn.com/v2/sports/soccer/leagues/uefa.europa.conf/events?dates=20261217',
        'https://cdn.espn.com/core/soccer/scoreboard?xhr=1&league=uefa.europa.conf',
      ];
      const uas = ['football-notifs/1.0', 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36'];
      const res = [];
      for (const c of cibles) for (const ua of uas) {
        try { const r = await fetch(c, { headers: { accept: 'application/json', 'user-agent': ua } }); res.push([c.slice(8, 60), ua.slice(0, 12), r.status]); }
        catch (e) { res.push([c.slice(8, 60), ua.slice(0, 12), String(e.message || e).slice(0, 80)]); }
      }
      return reponse({ res }, 200, cors);
    }
    if (url.pathname === '/sante' && req.method === 'GET') {
      let bd = true; try { await db.prepare('SELECT 1 AS un').first(); } catch { bd = false; }
      const derniere = bd ? await db.prepare("SELECT json FROM cache_ref WHERE cle = 'derniere_exec'").first().catch(() => null) : null;
      let exec = null; try { exec = derniere ? JSON.parse(derniere.json) : null; } catch { /* ignoré */ }
      return reponse({ ok: bd, api: VERSION_API, reglages_version: VERSION_REGLAGES, fcm_configure: !!lireCompteService(env.FIREBASE_COMPTE_SERVICE), maintenant,
        derniere_execution: exec ? { t: exec.t, releves: exec.releves, evenements: exec.evenements, envoyes: exec.envoyes, erreurs: (exec.erreurs || []).length, erreurs_detail: (exec.erreurs || []).slice(0, 5).map((e) => String(e).slice(0, 200)), inactif: exec.inactif || null, budget: exec.budget || null } : null }, bd ? 200 : 503, cors);
    }
    if (url.pathname === '/appareil' && req.method === 'POST') return await enregistrer(req, env, cors, maintenant);
    if (url.pathname === '/appareil' && req.method === 'DELETE') {
      const a = await authentifier(req, db);
      if (!a) return erreur(401, 'non_authentifie', 'Authorization invalide', cors);
      await db.batch(requeteSupprimerAppareil(db, a.id));
      return reponse({ ok: true }, 200, cors);
    }
    if (url.pathname === '/reglages' && (req.method === 'GET' || req.method === 'PUT')) {
      const a = await authentifier(req, db);
      if (!a) return erreur(401, 'non_authentifie', 'Authorization invalide', cors);
      await db.prepare('UPDATE appareils SET actif_le = ? WHERE id = ?').bind(maintenant, a.id).run();
      if (req.method === 'GET') {
        const l = await db.prepare('SELECT json, maj_le FROM reglages WHERE appareil_id = ?').bind(a.id).first();
        let r = reglagesParDefaut(), enregistre = false;
        if (l) { try { const v = validerReglages(JSON.parse(l.json)); if (v.ok) { r = v.reglages; enregistre = true; } } catch { /* repli sur le défaut */ } }   // ancien document v1 : migré à la lecture
        return reponse({ enregistre, maj_le: l ? l.maj_le : null, reglages: r, competitions_suivies: competitionsAbonnees(r) }, 200, cors);
      }
      const c = await lireCorps(req, TAILLE_MAX);
      if (c.err) return erreur(Number(c.err[0]), c.err[1], c.err[2], cors);
      const v = validerReglages(c.json);
      if (!v.ok) return erreur(422, 'reglages_invalides', 'réglages refusés', cors, { details: v.erreurs });
      const comps = await ecrireReglages(db, a.id, v.reglages, maintenant);
      return reponse({ enregistre: true, maj_le: maintenant, reglages: v.reglages, competitions_suivies: comps, avertissements: v.avertissements || [] }, 200, cors);
    }
    if (url.pathname === '/compte' || url.pathname.startsWith('/compte/')) {
      const r = await gererCompte(req, env, deps, { reponse, erreur, lireCorps, authentifierAppareil: authentifier, ecrireReglages, cors, maintenant });
      if (r) return r;
    }
    if (['/sante', '/appareil', '/reglages'].includes(url.pathname)) return erreur(405, 'methode_non_permise', 'méthode non permise', cors);
    return erreur(404, 'introuvable', 'route inconnue', cors);
  } catch (e) {
    return erreur(500, 'erreur_interne', 'erreur interne', cors);
  }
}

async function enregistrer(req, env, cors, maintenant) {
  const db = env.DB;
  const c = await lireCorps(req, TAILLE_APPAREIL_MAX);
  if (c.err) return erreur(Number(c.err[0]), c.err[1], c.err[2], cors);
  const b = c.json;
  if (!b || typeof b !== 'object' || Array.isArray(b) || Object.keys(b).some((k) => !['jeton_fcm', 'plateforme', 'version_appli'].includes(k))) return erreur(422, 'corps_invalide', 'champs permis : jeton_fcm, plateforme, version_appli', cors);
  if (typeof b.jeton_fcm !== 'string' || !JETON_FCM.test(b.jeton_fcm)) return erreur(422, 'jeton_invalide', 'jeton_fcm invalide', cors);
  if (b.plateforme !== undefined && b.plateforme !== 'android') return erreur(422, 'plateforme_invalide', 'plateforme : android', cors);
  if (b.version_appli !== undefined && (typeof b.version_appli !== 'string' || b.version_appli.length > 32)) return erreur(422, 'version_invalide', 'version_appli : 32 caractères au plus', cors);
  const version = b.version_appli || null;
  const existant = await authentifier(req, db);
  if (req.headers.get('authorization') && !existant) return erreur(401, 'non_authentifie', 'Authorization invalide', cors);
  if (existant) {
    // Rafraîchissement : même appareil, nouveau jeton FCM ; un ancien appareil qui portait ce jeton est supprimé (il est périmé).
    const autre = await db.prepare('SELECT id FROM appareils WHERE jeton_fcm = ? AND id != ?').bind(b.jeton_fcm, existant.id).first();
    const ecritures = [];
    if (autre) ecritures.push(...requeteSupprimerAppareil(db, autre.id));
    ecritures.push(db.prepare('UPDATE appareils SET jeton_fcm = ?, version_appli = ?, maj_le = ?, actif_le = ? WHERE id = ?').bind(b.jeton_fcm, version, maintenant, maintenant, existant.id));
    await db.batch(ecritures);
    return reponse({ appareil_id: existant.id, cree: false, reglages_version: VERSION_REGLAGES }, 200, cors);
  }
  const secret = b64url(octetsAleatoires(32));
  const secretHash = await sha256Hex(secret);
  const parJeton = await db.prepare('SELECT id FROM appareils WHERE jeton_fcm = ?').bind(b.jeton_fcm).first();
  if (parJeton) {   // même jeton réenregistré sans secret (données de l'appli effacées) : nouveau secret, réglages conservés
    await db.prepare('UPDATE appareils SET secret_hash = ?, version_appli = ?, maj_le = ?, actif_le = ? WHERE id = ?').bind(secretHash, version, maintenant, maintenant, parJeton.id).run();
    return reponse({ appareil_id: parJeton.id, secret, cree: false, reglages_version: VERSION_REGLAGES }, 200, cors);
  }
  const max = Number(env.APPAREILS_MAX || 2000);
  const n = await db.prepare('SELECT COUNT(*) AS n FROM appareils').first();
  if (n && n.n >= max) return erreur(503, 'capacite_atteinte', "nombre maximal d'appareils atteint", cors);
  const id = `a_${hex(octetsAleatoires(8))}`;
  await db.prepare('INSERT INTO appareils (id, secret_hash, jeton_fcm, plateforme, version_appli, cree_le, maj_le, actif_le) VALUES (?,?,?,?,?,?,?,?)').bind(id, secretHash, b.jeton_fcm, 'android', version, maintenant, maintenant, maintenant).run();
  return reponse({ appareil_id: id, secret, cree: true, reglages_version: VERSION_REGLAGES }, 201, cors);
}
export { ID_APPAREIL, SECRET };
