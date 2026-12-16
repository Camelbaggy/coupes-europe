// Budget d'une exécution du cron. Offre gratuite : 50 sous-requêtes EXTERNES (fetch) par exécution, 10 ms de temps CPU, et ~1 000 appels aux
// services internes (D1). On compte les fetch avec une marge, et les octets JSON lus comme mesure indirecte du CPU (analyser 100 Ko ~ 1 ms).
export const LIMITES = { fetch: 50, marge: 5, octets: 1_000_000, d1: 900 };

export class Budget {
  constructor(opts = {}) {
    this.limite = (opts.fetch ?? LIMITES.fetch) - (opts.marge ?? LIMITES.marge);
    this.octetsMax = opts.octets ?? LIMITES.octets;
    this.d1Max = opts.d1 ?? LIMITES.d1;
    this.fetchs = 0; this.octets = 0; this.d1 = 0;
  }
  get fetchRestants() { return Math.max(0, this.limite - this.fetchs); }
  get octetsRestants() { return Math.max(0, this.octetsMax - this.octets); }
  /** Réserve n sous-requêtes ; faux (et rien de réservé) si elles ne tiennent pas. */
  reserverFetch(n = 1) { if (this.fetchs + n > this.limite) return false; this.fetchs += n; return true; }
  /** Autorise la lecture d'une réponse volumineuse : faux si elle dépasserait le budget d'octets (estimation `attendu`). */
  peutLire(attendu) { return this.octets + attendu <= this.octetsMax; }
  noterOctets(n) { this.octets += n; }
  noterD1(n = 1) { this.d1 += n; }
  resume() { return { fetch: this.fetchs, limite: this.limite, octets: this.octets, d1: this.d1 }; }
}

// Tailles typiques (mesurées le 15/12/2026) servant à décider AVANT de lire.
export const TAILLE_TABLEAU = 100_000;
export const TAILLE_RESUME = 500_000;
export const TAILLE_AGENDA = 200_000;
