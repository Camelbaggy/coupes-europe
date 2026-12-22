// Essai Playwright (390 x 844, tactile) du MOMENTUM EN DIRECT dans la fiche d'un match en cours.
// Usage : node tools/test_momentum_ui.js http://localhost:8771 /tmp/caps_momentum   (serveur : python -m http.server 8771, depuis la racine du dépôt)
// ESPN est simulé (routes Playwright) : tableau + résumé (site.web.api.espn.com) et actions Opta (sports.core.api.espn.com, pagination limit / page)
// à partir de la fixture réelle tools/fixtures/momentum/ucl.json (Arsenal - Real Madrid, LDC du 9/12/2026) ; le flux avance entre deux actualisations.
// Contrôles : graphique tracé à l'ouverture (partie jouée seulement), info-bulle « provisoire », agrandissement à l'actualisation (30 s), appels core
// incrémentaux (pages de 100 après le premier), flux réduit (fl2 : message), échec du core API (message d'attente), 0 erreur console, 0 débordement.
// Horloge contrôlée (page.clock) : les actualisations de 30 s sont avancées d'un saut au lieu d'être attendues.
const { chromium, devices } = require(process.env.PLAYWRIGHT_PATH || 'playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const base = process.argv[2] || 'http://localhost:8771';
  const out = process.argv[3] || '/tmp/caps_momentum';
  fs.mkdirSync(out, { recursive: true });
  const fx = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'momentum', 'ucl.json'), 'utf8'));
  // La fixture est allégée (~290 actions) : on la regonfle de passes sans effet (ni surface ni type de tir) pour retrouver la densité d'un flux Opta
  // complet (~1 400 actions) ; sans cela la page y verrait, à raison, un flux réduit.
  const trie = [...fx.plays].sort((a, b) => a.period.number - b.period.number || a.clock.value - b.clock.value)
    .flatMap(p => [p, ...[1, 2, 3, 4].map(() => ({ type: { text: 'Pass' }, period: p.period, clock: p.clock, team: p.team }))]).map((p, i) => ({ ...p, id: String(1000 + i) }));
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH, args: ['--no-sandbox'] } : {});
  const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  const MAINTENANT = new Date('2026-12-23T19:00:00Z').getTime();
  await page.clock.install({ time: new Date(MAINTENANT) });
  const erreurs = [];
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|ERR_/.test(m.text())) erreurs.push(m.text()); });
  page.on('pageerror', e => erreurs.push(String(e)));
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

  let part = 0.45, coreEchec = false;
  const appels = [];
  const equipe = (id, nom, abbr, ha, score) => ({ homeAway: ha, score, team: { id, displayName: nom, shortDisplayName: nom, name: nom, abbreviation: abbr, logo: '' } });
  const header = (score) => ({ competitions: [{ date: new Date(MAINTENANT - 70 * 60000).toISOString(), status: { displayClock: "70'", type: { state: 'in', name: 'STATUS_SECOND_HALF', completed: false } },
    competitors: [equipe(fx.home_espn, 'Arsenal', 'ARS', 'home', score), equipe(fx.away_espn, 'Real Madrid', 'RMA', 'away', '1')] }] });
  await page.route('https://site.web.api.espn.com/**', async route => {
    const url = route.request().url();
    if (/\/scoreboard/.test(url)) {
      const ev = { id: '401915367', date: new Date(MAINTENANT - 70 * 60000).toISOString(), status: header('1').competitions[0].status, competitions: [{ competitors: header('1').competitions[0].competitors }] };
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ events: /uefa\.champions\//.test(url) ? [ev] : [] }) });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ header: header('1'), keyEvents: [], rosters: [], boxscore: { teams: [] }, gameInfo: {} }) });
  });
  await page.route('https://sports.core.api.espn.com/**', async route => {
    const u = new URL(route.request().url());
    appels.push(`limit=${u.searchParams.get('limit')} page=${u.searchParams.get('page')}`);
    if (coreEchec) return route.fulfill({ status: 500, body: 'erreur' });
    const dispo = trie.slice(0, Math.floor(trie.length * part));
    const limit = Number(u.searchParams.get('limit')), pg = Number(u.searchParams.get('page'));
    return route.fulfill({ status: 200, contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ count: dispo.length, pageIndex: pg, pageSize: limit, pageCount: Math.max(1, Math.ceil(dispo.length / limit)), items: dispo.slice((pg - 1) * limit, pg * limit) }) });
  });

  await page.goto(`${base}/?c=ucl`);
  await page.waitForSelector('#comp-tabs .subtab-btn.active', { timeout: 20000 });
  await page.waitForFunction(() => directEtat.pret, null, { timeout: 15000 });
  await page.evaluate(() => ouvrirDirect('ucl', '401915367'));
  await page.waitForSelector('#match-modal.open', { timeout: 10000 });
  await page.evaluate(() => switchModalView('stats'));
  await page.waitForSelector('#momentum-svg', { timeout: 10000 });
  const pts1 = await page.evaluate(() => activeMatch.momentum.length);
  const dernier1 = await page.evaluate(() => activeMatch.momentum[activeMatch.momentum.length - 1].label);
  ok(pts1 > 10 && pts1 < 90, `graphique tracé à l'ouverture : ${pts1} points jusqu'à ${dernier1} (partie jouée seulement)`);
  ok(await page.evaluate(() => activeMatch.momentum_etat) === 'ok', 'état « ok »');
  ok(appels.length === 1 && /limit=1000 page=1/.test(appels[0]), 'premier appel core : limit=1000 page=1 (' + appels.join(' ; ') + ')');
  const valeurs = await page.evaluate(() => activeMatch.momentum.every(p => p.value >= -100 && p.value <= 100));
  ok(valeurs, 'valeurs dans [-100, 100]');
  await page.click('#momentum-svg', { position: { x: 150, y: 40 } });
  ok(/·/.test(await page.textContent('#momentum-readout')), 'lecture au toucher : ' + (await page.textContent('#momentum-readout')));
  await page.click('#modal-body-content .st-sec .info-btn');
  await page.waitForSelector('#info-pop.open');
  const bulle = await page.textContent('#info-pop');
  ok(/Provisoire/.test(bulle) && /actions ESPN \(Opta\)/.test(bulle) && /recalculé après le match/.test(bulle), 'info-bulle : provisoire, ESPN (Opta), recalculé après le match');
  await page.screenshot({ path: path.join(out, 'direct-momentum-1.png') });
  await page.keyboard.press('Escape');
  ok(await debord() <= 0, 'pas de débordement horizontal');

  // Actualisation (30 s) : le flux avance, le graphique s'allonge, appels incrémentaux (pages de 100)
  part = 0.8;
  const appelsAvant = appels.length;
  await page.clock.fastForward(31000);
  await page.waitForFunction((n) => activeMatch.momentum.length > n, pts1, { timeout: 15000 }).catch(() => {});
  ok(appels.length > appelsAvant, 'actualisation : nouvel appel core');
  const pts2 = await page.evaluate(() => activeMatch.momentum.length);
  ok(pts2 > pts1, `actualisation : ${pts1} -> ${pts2} points`);
  ok(appels.length >= 2 && /limit=100 page=\d+/.test(appels[1]), 'appels suivants incrémentaux : ' + appels.slice(1).join(' ; '));
  const svgs = await page.$$eval('#momentum-svg', e => e.length);
  ok(svgs === 1, 'un seul graphique après le nouveau rendu');
  await page.screenshot({ path: path.join(out, 'direct-momentum-2.png') });

  // Échec du core API : le graphique précédent est gardé
  coreEchec = true;
  const appelsAvant2 = appels.length;
  const reponse = page.waitForResponse(r => /sports\.core\.api\.espn\.com/.test(r.url()), { timeout: 15000 });
  await page.clock.fastForward(31000);
  await reponse;
  await page.waitForTimeout(500);   // laisser la page traiter l'échec avant de comparer
  ok(appels.length > appelsAvant2, 'core API en erreur : la page a bien relancé l\'appel');
  ok(await page.evaluate(() => activeMatch.momentum.length) === pts2 && await page.evaluate(() => activeMatch.momentum_etat) === 'ok', 'core API en erreur : graphique précédent conservé');

  // Flux réduit : championnat à flux réduit (fl2) -> message explicite, aucun appel core
  await page.evaluate(() => { closeTopSheet(); });
  await page.waitForFunction(() => !document.querySelector('#match-modal.open'));
  const avant = appels.length;
  await page.evaluate(() => ouvrirDirect('fl2', '999'));
  await page.waitForSelector('#match-modal.open', { timeout: 10000 });
  await page.evaluate(() => switchModalView('stats'));
  await page.waitForFunction(() => /flux complet/.test((document.querySelector('#modal-body-content .empty-state') || {}).textContent || ''), null, { timeout: 15000 }).catch(() => {});
  const msg = await page.textContent('#modal-body-content .empty-state');
  ok(/flux complet d'actions/.test(msg), 'fl2 : ' + msg.trim().slice(0, 90));
  ok(appels.length === avant, 'fl2 : aucun appel à l\'API core');
  await page.screenshot({ path: path.join(out, 'direct-momentum-reduit.png') });
  ok(await debord() <= 0, 'fl2 : pas de débordement horizontal');

  console.log(erreurs.length ? '[ÉCHEC] erreurs console : ' + erreurs.join(' | ') : '[OK] 0 erreur console');
  await browser.close();
  process.exit(echecs || erreurs.length ? 1 : 0);
})();
