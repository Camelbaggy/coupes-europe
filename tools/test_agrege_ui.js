// Essai Playwright (390 x 844) du fichier agrégé de l'onglet Matchs (bloc « AGRÉGÉ DE L'ONGLET MATCHS » d'index.html, agrege_matchs.py).
// Usage : node tools/test_agrege_ui.js http://localhost:8871 /tmp/caps_agrege [donnees/]
// L'agrégé est simulé à partir des fichiers servis (Ligue 1 seulement) : présent, absent, source manquante, plus ancien qu'une lecture précédente.
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8871';
  const donnees = process.argv[4] || 'donnees/';
  const browser = await chromium.launch();
  let echecs = 0;
  const erreurs = [];
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const D = `${base}/${donnees}`;
  const lire = async (rel) => (await fetch(D + rel)).json();
  const saisons = await lire('championnats/saisons.json');
  const FL = `championnats/fl1/${saisons.fl1}/`;
  const idx = await lire(FL + 'index.json'), prog = await lire(FL + 'programme.json');
  const majIdx = idx.reduce((m, x) => x.maj > m ? x.maj : m, '');
  const agrege = (decalage) => {   // decalage < 0 : agrégé plus ancien que les fichiers ; > 0 : plus récent
    const an = (s) => s ? (decalage < 0 ? '2000' + s.slice(4) : decalage > 0 ? '2099' + s.slice(4) : s) : s;
    return { version: 1, sources: {
      'championnats/saisons.json': { maj: '', d: saisons },
      [FL + 'index.json']: { maj: an(majIdx), d: idx.map(x => ({ ...x, maj: an(x.maj) })) },
      [FL + 'programme.json']: { maj: an(prog.maj), d: { ...prog, maj: an(prog.maj) } } }, absents };
  };

  const absents = [];
  async function nouvelle(servi) {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    const page = await ctx.newPage();
    page.on('pageerror', e => erreurs.push(String(e)));
    await page.clock.setFixedTime(new Date('2026-12-13T20:30:00Z'));
    page.servi = servi; page.nb = {};
    page.on('request', r => { const c = new URL(r.url()).pathname.replace(/^\/donnees\//, ''); page.nb[c] = (page.nb[c] || 0) + 1; });
    await page.route(/espn\.com/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify({ events: [] }) }));
    await page.route(/championnats\/agrege_matchs\.json/, r => page.servi === null ? r.fulfill({ status: 404, body: '' }) : r.fulfill({ json: agrege(page.servi) }));
    await page.goto(`${base}/?donnees=${encodeURIComponent(donnees)}`);
    await page.waitForSelector('#mj-liste .mj-comp-h[data-k="fl1"]', { timeout: 40000 }); await sleep(900);
    return page;
  }
  const n = (page, rel) => page.nb[rel] || 0;
  const bloc = (page) => page.$eval('#mj-liste .mj-comp-h[data-k="fl1"]', e => e.textContent.replace(/\s+/g, ' ').trim());
  const actualiser = async (page) => { page.nb = {}; await page.evaluate(() => actualiser({ source: 'bouton' })); await sleep(1200); };

  const a = await nouvelle(0);
  const attendu = await bloc(a);
  ok(n(a, FL + 'index.json') === 0 && n(a, FL + 'programme.json') === 0, 'agrégé présent : ni index ni programme de Ligue 1 lus un par un');
  const PL = `championnats/pl/${saisons.pl}/`;
  ok(n(a, PL + 'index.json') === 1 && n(a, PL + 'programme.json') === 1, 'source absente de l\'agrégé (Premier League) : lue comme avant');
  await actualiser(a);
  ok(n(a, 'championnats/agrege_matchs.json') >= 1 && n(a, FL + 'index.json') === 0, 'actualisation : agrégé relu');

  absents.push(`championnats/pl/${saisons.pl}/programme.json`);
  const c = await nouvelle(0);
  ok(n(c, PL + 'programme.json') === 0 && n(c, PL + 'index.json') === 1, 'source déclarée absente : pas de requête');
  absents.length = 0;

  const b = await nouvelle(null);
  ok(n(b, FL + 'index.json') === 1 && n(b, FL + 'programme.json') === 1 && await bloc(b) === attendu, 'agrégé absent : lectures individuelles, même affichage');
  b.servi = -1; await actualiser(b);
  ok(n(b, FL + 'index.json') === 1 && n(b, FL + 'programme.json') === 1 && await bloc(b) === attendu, 'agrégé plus ancien qu\'une lecture précédente : ignoré, fichiers relus');
  b.servi = 1; await actualiser(b);
  ok(n(b, FL + 'index.json') === 0 && n(b, FL + 'programme.json') === 0 && await bloc(b) === attendu, 'agrégé plus récent : utilisé');

  ok(!erreurs.length, 'aucune erreur de page' + (erreurs.length ? ' : ' + erreurs[0] : ''));
  await browser.close();
  console.log(echecs ? `${echecs} ÉCHEC(S)` : 'RESULTAT OK');
  process.exit(echecs ? 1 : 0);
})();
