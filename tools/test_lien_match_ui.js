// Lien profond vers un match (?c=<comp>&match=<id>) et window.ouvrirLien : Playwright 390 x 844.
// Usage : node tools/test_lien_match_ui.js <url du serveur d'essai> [dossier de captures]
const { chromium } = require('playwright');
const base = process.argv[2] || 'http://localhost:8820';
const dossier = process.argv[3] || '/tmp/caps_lien';
require('fs').mkdirSync(dossier, { recursive: true });
let echecs = 0;
const ok = (c, m) => { console.log((c ? 'OK   ' : 'ECHEC ') + m); if (!c) echecs++; };
const ouverte = (p, id) => p.evaluate((i) => document.getElementById(i).classList.contains('open'), id);
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true });
  const nouvelle = async () => {
    const p = await ctx.newPage(); const err = [];
    p.on('pageerror', e => err.push(String(e))); p.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|net::ERR/.test(m.text())) err.push(m.text()); });
    return { p, err };
  };
  const att = async (p) => { await p.waitForTimeout(300); for (let i = 0; i < 40; i++) { if (await ouverte(p, 'match-modal')) return true; await p.waitForTimeout(500); } return false; };

  // 1. ouverture directe : feuille + fiche
  let { p, err } = await nouvelle();
  await p.goto(`${base}/index.html?donnees=donnees/&c=uecl&match=espn-401915627`);
  ok(await att(p), 'fiche du match ouverte (URL directe)');
  ok(await ouverte(p, 'comp-modal'), 'feuille de la compétition ouverte dessous');
  ok(!/match=/.test(p.url()), 'paramètre match retiré de l\'URL : ' + p.url());
  console.log('titre fiche :', await p.evaluate(() => (document.getElementById('modal-score') || {}).textContent));
  await p.screenshot({ path: dossier + '/direct.png' });
  await p.evaluate(() => closeTopSheet());
  await p.waitForTimeout(500);
  ok(!(await ouverte(p, 'match-modal')) && await ouverte(p, 'comp-modal'), 'fermer la fiche laisse la feuille de compétition');
  ok(err.length === 0, 'aucune erreur console : ' + err.join(' | '));
  await p.close();

  // 2. window.ouvrirLien depuis l'accueil, sans rechargement
  ({ p, err } = await nouvelle());
  await p.goto(`${base}/index.html?donnees=donnees/`); await p.waitForTimeout(3000);
  await p.evaluate(() => { window.__marque = 1; });
  ok(await p.evaluate(() => typeof window.ouvrirLien === 'function'), 'window.ouvrirLien exposée');
  await p.evaluate(() => window.ouvrirLien('https://camelbaggy.github.io/coupes-europe/?c=uecl&match=espn-401915627'));
  ok(await att(p), 'ouvrirLien ouvre la fiche');
  ok(await p.evaluate(() => window.__marque === 1), 'sans rechargement de la page');
  ok(await ouverte(p, 'comp-modal'), 'feuille de compétition présente');
  // un second lien alors que la fiche est ouverte : remplace
  await p.evaluate(() => window.ouvrirLien('https://camelbaggy.github.io/coupes-europe/?c=ucl'));
  await p.waitForTimeout(2500);
  ok(!(await ouverte(p, 'match-modal')) && await ouverte(p, 'comp-modal'), 'second lien (?c=ucl) : fiche fermée, feuille ouverte');
  ok(err.length === 0, 'aucune erreur console : ' + err.join(' | '));
  await p.close();

  // 3. id inconnu : feuille seule
  ({ p, err } = await nouvelle());
  await p.goto(`${base}/index.html?donnees=donnees/&c=uecl&match=999999999`); await p.waitForTimeout(4000);
  ok(!(await ouverte(p, 'match-modal')) && await ouverte(p, 'comp-modal'), 'id inconnu : feuille de compétition seule');
  ok(!/match=/.test(p.url()), 'match retiré de l\'URL');
  await p.evaluate(() => window.ouvrirLien('https://camelbaggy.github.io/coupes-europe/?c=uecl&match=espn-1'));
  await p.waitForTimeout(3000);
  ok(await ouverte(p, 'comp-modal'), 'espn-1 inexistant : feuille de compétition seule');
  ok(err.length === 0, 'aucune erreur console : ' + err.join(' | '));
  await p.close();
  // 4. lien d'un widget (&jour=) : fiche d'un match de championnat, puis d'une coupe nationale ou d'un tournoi, par window.ouvrirLien
  ({ p, err } = await nouvelle());
  await p.goto(`${base}/index.html?donnees=donnees/`); await p.waitForTimeout(3000);
  const agenda = await p.evaluate(async () => (await (await fetch('donnees/agenda/agenda.json')).json()).matchs);
  for (const famille of [['fl1', 'pl', 'liga', 'sa', 'bl', 'por', 'ned'], ['cdf', 'can', 'afc', 'cdr', 'fac', 'cit', 'mls', 'arg', 'ksa']]) {
    const m = agenda.find(x => x.s === 'F' && famille.includes(x.k));
    if (!m) { console.log('     (aucun match terminé pour ' + famille[0] + ')'); continue; }
    const jour = new Intl.DateTimeFormat('fr-CA', { timeZone: 'Europe/Paris' }).format(new Date(m.d));
    await p.evaluate(() => { while (document.getElementById('match-modal').classList.contains('open')) { closeTopSheet(); break; } });
    await p.waitForTimeout(500);
    await p.evaluate((u) => window.ouvrirLien(u), `https://camelbaggy.github.io/coupes-europe/?donnees=donnees/&c=${m.k}&match=${m.id}&jour=${jour}&e=${m.e || ''}`);
    ok(await att(p), `lien de widget : fiche ouverte (${m.k} ${m.h.n} - ${m.a.n}, ${jour})`);
    ok(!/match=|jour=/.test(p.url()), 'paramètres retirés de l\'URL');
  }
  ok(err.length === 0, 'aucune erreur console : ' + err.join(' | '));
  await p.close();
  await b.close();
  console.log(echecs ? echecs + ' échec(s)' : 'tout est bon'); process.exit(echecs ? 1 : 0);
})();
