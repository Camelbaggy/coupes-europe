// Essai Playwright du pont de l'appli Android (bloc `APPLI ANDROID` d'index.html) : avec un FAUX window.Capacitor natif (plugin Reglages
// qui enregistre ses appels), poser un favori / un réglage doit appeler `enregistrer` ; sans Capacitor (ou non natif), AUCUN appel ni erreur console.
// Usage : node tools/test_android_pont.js http://localhost:8812   (serveur : python tools/serveur_essai.py 8812)
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8812';
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const nouvelle = async (init) => {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    if (init) await ctx.addInitScript(init);
    const page = await ctx.newPage();
    const erreurs = [];
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return { page, erreurs };
  };
  const FAUX = (natif) => `
    window.__appels = [];
    try { localStorage.setItem('deja-la', '{"a":1}'); } catch (e) {}
    window.Capacitor = { isNativePlatform: () => ${natif}, Plugins: { Reglages: {
      enregistrer: (o) => { window.__appels.push(o); return Promise.resolve(); },
      lire: () => Promise.resolve({ valeur: null }) } } };`;

  // 1. Dans l'appli : recopie initiale, favori de compétition, favori d'équipe, suppression, doublon
  {
    const { page, erreurs } = await nouvelle(FAUX(true));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('.comp-sec:not([data-sec="favoris"]) .star[data-star="ucl"]', { timeout: 15000 });
    await page.waitForTimeout(500);
    let appels = await page.evaluate(() => window.__appels);
    ok(appels.some(a => a.cle === 'deja-la' && a.valeur === '{"a":1}'), 'état déjà présent recopié au lancement');
    const avant = appels.length;
    await page.click('.comp-sec:not([data-sec="favoris"]) .star[data-star="ucl"]');
    await page.waitForTimeout(300);
    appels = await page.evaluate(() => window.__appels);
    const fav = appels.filter(a => a.cle === 'favoris-competitions');
    ok(appels.length > avant && fav.length === 1 && JSON.parse(fav[0].valeur).length === 1, 'favori de compétition -> enregistrer({cle: favoris-competitions, valeur: JSON})');
    const v = await page.evaluate(() => localStorage.getItem('favoris-competitions'));
    ok(v === fav[0].valeur, 'la valeur envoyée = celle de localStorage (comportement de la page inchangé)');
    await page.evaluate(() => { localStorage.setItem('favoris-equipes', '["x"]'); localStorage.setItem('favoris-equipes', '["x"]'); });
    appels = await page.evaluate(() => window.__appels.filter(a => a.cle === 'favoris-equipes'));
    ok(appels.length === 1, 'deux écritures identiques = un seul appel');
    await page.evaluate(() => localStorage.removeItem('favoris-equipes'));
    appels = await page.evaluate(() => window.__appels.filter(a => a.cle === 'favoris-equipes'));
    ok(appels.length === 2 && appels[1].valeur === null, 'removeItem -> valeur null');
    await page.evaluate(() => localStorage.clear());
    appels = await page.evaluate(() => window.__appels.filter(a => a.cle === 'favoris-competitions'));
    ok(appels[appels.length - 1].valeur === null, 'clear -> clés supprimées envoyées');
    ok(erreurs.length === 0, 'aucune erreur console dans l\'appli' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
    await page.context().close();
  }
  // 2. Capacitor présent mais non natif (Capacitor Web) : aucun appel
  {
    const { page, erreurs } = await nouvelle(FAUX(false));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('.comp-sec:not([data-sec="favoris"]) .star[data-star="ucl"]', { timeout: 15000 });
    await page.click('.comp-sec:not([data-sec="favoris"]) .star[data-star="ucl"]');
    await page.waitForTimeout(300);
    const n = await page.evaluate(() => window.__appels.length);
    ok(n === 0, 'plateforme non native : aucun appel');
    ok(erreurs.length === 0, 'aucune erreur console (non natif)');
    await page.context().close();
  }
  // 3. Navigateur ordinaire : pas de Capacitor, localStorage non enveloppé
  {
    const { page, erreurs } = await nouvelle(null);
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('.comp-sec:not([data-sec="favoris"]) .star[data-star="ucl"]', { timeout: 15000 });
    await page.click('.comp-sec:not([data-sec="favoris"]) .star[data-star="ucl"]');
    await page.waitForTimeout(300);
    const info = await page.evaluate(() => ({ cap: typeof window.Capacitor, fav: localStorage.getItem('favoris-competitions'), natif: Storage.prototype.setItem.toString().includes('native code') }));
    ok(info.cap === 'undefined' && info.fav && info.natif, 'navigateur : pas de Capacitor, Storage.setItem d\'origine, favori enregistré');
    ok(erreurs.length === 0, 'aucune erreur console (navigateur)' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
    await page.context().close();
  }
  // 4. Plugin natif qui échoue (rejet) : la page continue sans erreur
  {
    const { page, erreurs } = await nouvelle(`window.Capacitor = { isNativePlatform: () => true, Plugins: { Reglages: { enregistrer: () => Promise.reject(new Error('KO')) } } };`);
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('.comp-sec:not([data-sec="favoris"]) .star[data-star="ucl"]', { timeout: 15000 });
    await page.click('.comp-sec:not([data-sec="favoris"]) .star[data-star="ucl"]');
    await page.waitForTimeout(300);
    ok(erreurs.length === 0, 'rejet du plugin : aucune erreur remontée');
    await page.context().close();
  }
  await browser.close();
  console.log(echecs ? '[ÉCHEC] ' + echecs + ' contrôle(s)' : '[OK] pont Android');
  process.exit(echecs ? 1 : 0);
})();
