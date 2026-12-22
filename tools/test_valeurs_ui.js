// Essai Playwright (390 x 844, tactile) des valeurs calculées par notre modèle : fiche joueur (courbe, fourchette, facteurs, comparables, Carrière), fiche de club, top valeurs, anciens fichiers ignorés.
// Usage : node tools/test_valeurs_ui.js http://localhost:PORT /tmp/caps donnees/      (le dossier de données doit contenir championnats/valeurs/, écrit par `python valeur_joueurs.py`)
const { chromium, devices } = require('playwright');
const fs = require('fs');
const [URL0, DOS, DON] = [process.argv[2] || 'http://localhost:8821', process.argv[3] || '/tmp/caps_valeurs', process.argv[4] || 'donnees/'];
fs.mkdirSync(DOS, { recursive: true });
let ko = 0;
const ok = (c, m) => { console.log((c ? '[OK] ' : '[KO] ') + m); if (!c) ko++; };
(async () => {
  const nav = await chromium.launch();
  const nouvelle = async (avant) => {
    const { defaultBrowserType, ...tel } = devices['iPhone 13'];
    const ctx = await nav.newContext({ ...tel, viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, serviceWorkers: 'block', locale: 'fr-FR' });
    const page = await ctx.newPage(); page.err = [];
    page.on('pageerror', e => page.err.push(String(e)));
    await page.route(u => !u.href.startsWith(URL0), r => r.abort());
    if (avant) await avant(page);
    return page;
  };
  const aller = (page, q) => page.goto(`${URL0}/index.html?donnees=${DON}&${q}`);
  const debord = (page, sel) => page.$eval(sel, e => e.scrollWidth - e.clientWidth);
  const ouvrirJoueur = async (page, club, nom) => {
    await page.evaluate(async ([c, n]) => {
      await openClub(c);
      for (let i = 0; i < 60 && !(clubCache.size); i++) await new Promise(r => setTimeout(r, 100));
      const f = await loadClub(c), j = f.effectif.find(x => x.nom === n);
      if (!j) throw new Error('joueur absent : ' + n);
      openPlayerFromClub(j.id);
    }, [club, nom]);
    await page.waitForSelector('#player-body .vj-l, #player-body .vj-p', { timeout: 20000 }).catch(() => null);
  };
  let page = await nouvelle();
  await aller(page, 'p=equipes'); await page.waitForTimeout(1500);
  for (const [club, nom, cap] of [['espn-160', 'Ousmane Dembélé', 'dembele'], ['espn-160', 'Désiré Doué', 'doue'], ['espn-160', 'Quentin Ndjantou', 'fragile']]) {
    await ouvrirJoueur(page, club, nom);
    const t = await page.$eval('#player-body', e => e.innerText);
    ok(/Valeur estimée/i.test(t) && /fourchette probable/i.test(t), `${nom} : valeur et fourchette`);
    ok(/Ce qui explique cette valeur/i.test(t) && /Transferts comparables/i.test(t), `${nom} : facteurs et comparables`);
    ok(!/SciSports|estimation FotMob|Valeur marchande/i.test(t), `${nom} : plus de valeur Transfermarkt / FotMob`);
    ok(/Estimation fragile/i.test(t) === (cap === 'fragile'), `${nom} : mention « fragile » ${cap === 'fragile' ? 'présente' : 'absente'}`);
    ok(await debord(page, '#player-body') <= 0, `${nom} : aucun débordement`);
    console.log('     ', (await page.$eval('#player-body .tm-kpi', e => e.innerText)).replace(/\s*\n\s*/g, ' | '));
    await page.$eval('#player-body .tm-kpi', e => e.scrollIntoView({ block: 'start' })); await page.waitForTimeout(300);
    await page.screenshot({ path: `${DOS}/joueur-${cap}.png` });
    if (cap === 'dembele') {
      const b = await (await page.$('.tm-graph svg')).boundingBox();
      await page.mouse.move(b.x + b.width * 0.6, b.y + b.height * 0.8);
      ok(/€/.test(await page.$eval('.tm-graph .tm-bulle', e => e.innerText)), 'survol : valeur à la date');
      await page.click('.ps-section:has(.tm-kpi) h4 .info-btn'); await page.waitForTimeout(200);
      const info = await page.$eval('#info-pop', e => e.innerText);
      ok(/Aucune valeur marchande de Transfermarkt ou de FotMob/.test(info) && /transferts jamais vus/.test(info), 'info-bulle : méthode et contrôle');
      await page.screenshot({ path: `${DOS}/joueur-info.png` });
      await page.keyboard.press('Escape');
      await page.evaluate(() => pjAller('carriere')); await page.waitForTimeout(400);
      ok((await page.$$eval('.tm-tr small', l => l.filter(x => /^valeur /.test(x.textContent)).length)) > 0, 'Carrière : valeur du modèle à la date des transferts');
      await page.screenshot({ path: `${DOS}/joueur-carriere.png` });
    }
    await page.evaluate(() => closePlayer()); await page.waitForTimeout(400);
  }
  const club = await page.$eval('#club-sheet', e => e.innerText);
  ok(/joueurs évalués/.test(club), 'fiche de club : valeur d\'effectif du modèle (' + (/[\d,.]+\s?M€ \([^)]*\)/.exec(club) || [''])[0] + ')');
  await page.screenshot({ path: `${DOS}/club.png` });
  ok(!page.err.length, 'aucune erreur de page ' + page.err.join(' ; '));
  page = await nouvelle();
  await aller(page, 'p=transferts&vue=valeurs'); await page.waitForSelector('.tr-l'); await page.waitForTimeout(500);
  const top = await page.$eval('#tr-res', e => e.innerText);
  ok(/fourchette/.test(top) && /calculées par notre modèle/.test(top) && !/SciSports|Hugging/.test(top), 'top valeurs : modèle et fourchette');
  ok(await debord(page, 'body') <= 0, 'top valeurs : aucun débordement');
  await page.screenshot({ path: `${DOS}/top.png` });
  await aller(page, 'p=transferts'); await page.waitForSelector('.tr-l'); await page.waitForTimeout(500);
  ok(/valeur \d/.test(await page.$eval('#tr-res', e => e.innerText)), 'transferts : valeur estimée à la date');
  await page.screenshot({ path: `${DOS}/transferts.png` });
  ok(!page.err.length, 'aucune erreur de page ' + page.err.join(' ; '));
  // Avant la première publication : valeurs absentes et anciens fichiers (sources Transfermarkt / FotMob) -> rien d'affiché, aucune erreur
  const vieux = async (p) => {
    await p.route(/championnats\/valeurs\//, r => r.fulfill({ status: 404, body: '' }));
    await p.route(/transferts\/flux\/[a-z_]+\.json/, async r => { const rep = await r.fetch(), d = await rep.json(); delete d.source; delete d.valeurs; r.fulfill({ json: d }); });
  };
  page = await nouvelle(vieux);
  await aller(page, 'p=equipes'); await page.waitForTimeout(1500);
  await ouvrirJoueur(page, 'espn-160', 'Ousmane Dembélé').catch(e => ok(false, String(e)));
  ok(!/Valeur estimée|Valeur marchande/i.test(await page.$eval('#player-body', e => e.innerText)), 'non publié : aucune valeur dans la fiche joueur');
  await page.evaluate(() => closePlayer());
  ok(!/Valeur d.effectif/i.test(await page.$eval('#club-sheet', e => e.innerText)), 'non publié : aucune valeur d\'effectif');
  await aller(page, 'p=transferts'); await page.waitForSelector('.tr-l');
  ok(!/valeur /.test(await page.$eval('#tr-res', e => e.innerText)), 'non publié : transferts sans valeur');
  ok(!page.err.length, 'non publié : aucune erreur de page ' + page.err.join(' ; '));
  await nav.close();
  console.log(ko ? `[KO] ${ko} échec(s)` : '[OK] valeurs : tout passe'); process.exit(ko ? 1 : 0);
})().catch(e => { console.error('[KO]', e); process.exit(1); });
