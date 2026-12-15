// Point d'entrée du Worker : API HTTPS (fetch) et cron chaque minute (scheduled). Voir docs/application_android.md, étape 3.
import { gererRequete } from './api.js';
import { executerCron } from './cron.js';
import { requeteJournal } from './stockage.js';

export default {
  async fetch(req, env) { return gererRequete(req, env); },
  async scheduled(_evenement, env, ctx) {
    ctx.waitUntil(executerCron(env).catch(async (e) => {
      try { await requeteJournal(env.DB, Date.now(), 'erreur', `cron: ${e && e.message ? e.message : e}`).run(); } catch { /* base indisponible */ }
    }));
  },
};
