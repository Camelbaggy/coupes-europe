// Dates : tout est en millisecondes Unix ; le « jour » et l'heure de silence sont ceux de Paris (comme la page).
const FMT_JOUR = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit' });
const FMT_HM = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Paris', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

/** « AAAA-MM-JJ » du jour de Paris. */
export const jourParis = (ms) => FMT_JOUR.format(new Date(ms));
/** « AAAAMMJJ » (paramètre `dates` d'ESPN). */
export const jourCompact = (ms) => jourParis(ms).replace(/-/g, '');
/** Minutes écoulées depuis minuit, heure de Paris. */
export function minutesParis(ms) {
  const p = FMT_HM.formatToParts(new Date(ms));
  return Number(p.find((x) => x.type === 'hour').value) * 60 + Number(p.find((x) => x.type === 'minute').value);
}
export const heureParis = (ms) => Math.floor(minutesParis(ms) / 60);
/** Jour de Paris précédent (AAAA-MM-JJ -> AAAA-MM-JJ), sans passer par un fuseau : calcul de calendrier. */
export function veilleDe(jour) {
  const [a, m, j] = jour.split('-').map(Number);
  return new Date(Date.UTC(a, m - 1, j - 1)).toISOString().slice(0, 10);
}
/** « HH:MM » -> minutes (null si invalide). */
export function hmEnMinutes(s) {
  const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(String(s));
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}
