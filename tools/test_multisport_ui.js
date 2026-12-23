// Essai Playwright (390 x 844 tactile) du bloc « Cyclisme » de l'onglet Matchs (autres sports du jour). Calendrier, maillots et page Cyclisme simulés d'après
// tools/fixtures/multisport/ (entrées réelles de courses-cyclistes, réduites à cinq jours).
// Usage : node tools/test_multisport_ui.js http://localhost:8803 /tmp/caps_multi [donnees/]   (serveur : python tools/serveur_essai.py 8803 [cache])
const { chromium, devices } = require('playwright');
const path = require('path');
const fs = require('fs');

(async () => {
  const base = process.argv[2] || 'http://localhost:8803';
  const dossier = process.argv[3] || '/tmp/caps_multi';
  const donnees = process.argv[4] || 'donnees/';
  fs.mkdirSync(dossier, { recursive: true });
  const fix = (n) => fs.readFileSync(path.join(__dirname, 'fixtures/multisport', n), 'utf8');
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const json = (body) => ({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body });
  const absent = { status: 404, body: '', headers: { 'access-control-allow-origin': '*' } };
  // maillot simulé : carré uni (les images réelles viennent de pcmmod.com)
  const MAILLOT = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><path d="M60 30h136l40 50-30 25-10-15v140H60V90l-10 15-30-25z" fill="#8892a6"/></svg>');

  async function nouvelle(opts = {}) {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    const demandes = [], erreurs = [];
    await ctx.route(/site\.web\.api\.espn\.com|sports\.core\.api\.espn\.com/, r => r.fulfill(json('{"events":[]}')));
    await ctx.route(/pcmmod\.com\/img\//, r => r.fulfill({ contentType: 'image/svg+xml', body: MAILLOT }));
    await ctx.route(/\/courses-cyclistes\/(data|maillots)\/|courses-cyclistes-archives/, async r => {
      const u = r.request().url(); demandes.push(u);
      if (opts.panne) return r.fulfill({ status: 500, body: '' });
      if (opts.lent) await new Promise(f => setTimeout(f, opts.lent));
      let m;
      if ((m = /\/data\/jours-(2026|2027)\.json/.exec(u))) {
        const d = JSON.parse(fix(`jours-${m[1]}.json`));
        if (opts.renommee) for (const c of Object.values(d.courses)) if (/Fourmies/.test(c.n)) c.k = 'ancien nom|FRA';
        return r.fulfill(json(JSON.stringify(d)));
      }
      if (/archives\/data\/archives\/2019\/jours\.json/.test(u)) return r.fulfill(json(fix('jours-2019.json')));
      if (/maillots\/pcmmod\/index\.json/.test(u)) return r.fulfill(json(fix('pcmmod-index.json')));
      if ((m = /maillots\/pcmmod\/(2019|2026)\.json/.exec(u))) return r.fulfill(json(fix(`pcmmod-${m[1]}.json`)));
      return r.fulfill(absent);
    });
    await ctx.route(/\/courses-cyclistes\/(#.*)?$/, r => r.fulfill({ contentType: 'text/html', body: '<!DOCTYPE html><meta charset="utf-8"><title>Cyclisme</title><p>page cyclisme</p>' }));
    const page = await ctx.newPage();
    await page.clock.setFixedTime(new Date(opts.heure || '2026-12-23T12:00:00Z'));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return { ctx, page, demandes, erreurs };
  }
  const aller = async (page, jour) => {
    await page.goto(`${base}/?donnees=${donnees}${jour ? '&j=' + jour : ''}`);
    await page.waitForFunction(() => { const l = document.getElementById('mj-liste'); return l && !l.hasAttribute('aria-busy') && !l.querySelector('.mj-sk'); }, null, { timeout: 90000 });
    await page.waitForTimeout(900);
  };
  const bloc = (page) => page.evaluate(() => {
    const s = document.querySelector('#mj-liste .mj-sport');
    if (!s) return null;
    const tous = [...document.querySelectorAll('#mj-liste .mj-comp')];
    return { titre: s.querySelector('.mj-txt b').textContent, resume: s.querySelector('.mj-txt small').textContent, ouvert: s.querySelector('.mj-comp-h').getAttribute('aria-expanded') === 'true',
      rang: tous.indexOf(s), avant: tous.slice(0, tous.indexOf(s)).map(e => e.dataset.k), total: tous.length,
      lignes: [...s.querySelectorAll('.mj-v')].map(e => ({ tag: e.tagName, t: e.textContent.replace(/\s+/g, ' ').trim(), href: e.dataset.href || '', h: e.getBoundingClientRect().height })) };
  });
  const ouvrir = async (page) => { if (!(await bloc(page)).ouvert) await page.click('.mj-sport .mj-comp-h'); };
  const deborde = (page) => page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1
    || [...document.querySelectorAll('.mj-v')].some(e => e.scrollWidth > e.clientWidth + 1));
  const capture = async (page, nom) => {   // drapeaux chargés et transition du chevron finie
    await page.waitForFunction(() => [...document.querySelectorAll('.mj-sport img')].filter(i => i.getBoundingClientRect().top < innerHeight).every(i => i.complete), null, { timeout: 8000 }).catch(() => {});
    await page.waitForTimeout(350);
    await page.screenshot({ path: `${dossier}/${nom}.png` });
  };

  { // 8 juillet 2026 : une étape, vainqueur, meilleur Français, maillot, lien
    const { ctx, page, erreurs } = await nouvelle();
    await aller(page, '2026-07-08');
    let b = await bloc(page);
    ok(!!b && b.titre === 'Cyclisme' && b.resume === '1 course', '8 juillet 2026 : bloc « Cyclisme », résumé « 1 course » : ' + JSON.stringify(b && b.resume));
    await ouvrir(page); b = await bloc(page);
    const l = b.lignes[0];
    ok(/Tour de France/.test(l.t) && /Étape 5/.test(l.t) && /2\.UWT/.test(l.t) && /Olav Kooij/.test(l.t) && /1er Français.*Anthony Turgis.*9e/.test(l.t), 'ligne : ' + l.t);
    ok(!/\d{1,2} ?h ?\d\d|\d\d:\d\d/.test(l.t), 'aucune heure');
    ok(l.tag === 'BUTTON' && l.href === '/courses-cyclistes/#course/uci-76399/5' && l.h >= 44, 'lien vers l\'étape, 44 px au moins');
    ok(await page.locator('.mj-v-mail img').count() === 1, 'maillot de l\'équipe du vainqueur');
    ok(!(await deborde(page)), 'pas de débordement à 390 px');
    await page.locator('.mj-sport').scrollIntoViewIfNeeded();
    await capture(page, 'multi-2026-07-08');
    await page.setViewportSize({ width: 360, height: 780 });
    ok(!(await deborde(page)), 'pas de débordement à 360 px');
    await capture(page, 'multi-2026-07-08-360');
    ok(erreurs.length === 0, 'aucune erreur console ' + erreurs.join(' | '));
    await ctx.close();
  }
  { // 23 décembre 2026 : aucune course, aucun bloc
    const { ctx, page, erreurs, demandes } = await nouvelle();
    await aller(page);
    ok(demandes.some(u => /jours-2026/.test(u)) && (await bloc(page)) === null, '23 décembre 2026 : calendrier lu, aucune course, aucun bloc');
    ok(await page.locator('#mj-liste .mj-comp, #mj-liste .empty-state').count() > 0, 'le reste de la page est là');
    await capture(page, 'multi-2026-12-23');
    ok(erreurs.length === 0, 'aucune erreur console ' + erreurs.join(' | '));
    await ctx.close();
  }
  { // 12 avril 2026 : deux courses un jour de football chargé
    const { ctx, page, erreurs } = await nouvelle();
    await aller(page, '2026-04-12');
    let b = await bloc(page);
    ok(!!b && b.resume === '2 courses' && b.total > 3 && !b.ouvert, 'jour chargé : replié, « 2 courses » sur la ligne : ' + JSON.stringify(b && [b.resume, b.total, b.ouvert]));
    await capture(page, 'multi-2026-04-12-replie');
    await ouvrir(page); b = await bloc(page);
    ok(b.lignes.length === 2 && /Van Aert/.test(b.lignes[0].t) && /Christophe Laporte/.test(b.lignes[0].t), 'Paris-Roubaix : vainqueur et meilleur Français');
    ok(b.lignes[0].href === '/courses-cyclistes/#course/uci-76380' && b.lignes[1].href === '/courses-cyclistes/#course/uci-77572/5', 'liens course d\'un jour / étape : ' + b.lignes.map(l => l.href).join());
    await capture(page, 'multi-2026-04-12-ouvert');
    ok(erreurs.length === 0, 'aucune erreur console ' + erreurs.join(' | '));
    await ctx.close();
  }
  { // course renommée : la clé canonique `k` du calendrier l'emporte sur la clé calculée d'après le nom
    const { ctx, page, erreurs } = await nouvelle({ heure: '2026-09-13T12:00:00Z', renommee: true });
    await aller(page);
    const dernier = (await bloc(page)).avant.slice(-1)[0];
    await page.evaluate((k) => { localStorage.setItem('favoris-competitions', JSON.stringify([k])); localStorage.setItem('velo-favoris-courses', JSON.stringify([{ id: 'ancien nom|FRA', n: 'Ancien nom', f: 'fr' }])); }, dernier);
    await aller(page);
    const b = await bloc(page);
    ok(b.rang === 1 && b.avant[0] === dernier && erreurs.length === 0, 'course renommée suivie par son ancienne clé (champ k) : ' + b.avant.join() + ' ' + erreurs.join());
    await ctx.close();
  }
  { // 13 septembre 2026 : place du bloc (compétitions majeures, favoris) et aller-retour
    const { ctx, page, erreurs } = await nouvelle();
    await aller(page, '2026-09-13');
    const majeures = ['ucl', 'uel', 'uecl', 'fl1', 'pl', 'liga', 'sa', 'bl', 'cdm', 'euro'];
    const cles = () => page.$$eval('#mj-liste .mj-comp', l => l.map(e => e.dataset.k));
    let b = await bloc(page), tous = await cles();
    ok(b.avant.some(k => majeures.includes(k)) && !tous.slice(b.rang + 1).some(k => majeures.includes(k)), 'après les compétitions majeures : ' + tous.join());
    await capture(page, 'multi-2026-09-13-replie');
    // favori du football devant ; course suivie : le cyclisme remonte juste après les favoris
    const dernier = tous.filter(k => k !== 'velo').pop();
    await page.evaluate((k) => { localStorage.setItem('favoris-competitions', JSON.stringify([k])); localStorage.setItem('velo-favoris-courses', JSON.stringify([{ id: 'gp de fourmies la voix du nord|FRA', n: 'GP de Fourmies', f: 'fr' }])); }, dernier);
    await aller(page, '2026-09-13');
    b = await bloc(page);
    ok(b.rang === 1 && b.avant[0] === dernier, 'course suivie : juste après le favori du football : ' + b.avant.join());
    const vainqueur = JSON.parse(fix('jours-2026.json')).jours['2026-09-13'].find(e => e.v && e.v.id).v;
    await page.evaluate((v) => { localStorage.removeItem('favoris-competitions'); localStorage.removeItem('velo-favoris-courses'); localStorage.setItem('velo-favoris-coureurs', JSON.stringify([{ id: v.id, n: v.n }])); }, vainqueur);
    await aller(page, '2026-09-13');
    ok((await bloc(page)).rang === 0, 'coureur suivi vainqueur : en tête');
    await page.evaluate(() => localStorage.clear());
    await aller(page, '2026-09-13');
    await ouvrir(page);
    await page.evaluate(() => { const e = document.querySelectorAll('.mj-sport .mj-v')[3]; window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 400); });
    await page.waitForTimeout(300);
    await capture(page, 'multi-2026-09-13-ouvert');
    const y = await page.evaluate(() => window.scrollY);
    await page.locator('.mj-sport .mj-v').nth(3).tap();
    await page.waitForURL(/courses-cyclistes\/#course\/uci-/);
    ok(true, 'toucher une ligne : page Cyclisme');
    await page.goBack();
    await page.waitForFunction(() => document.querySelector('#mj-liste .mj-sport'), null, { timeout: 60000 });
    await page.waitForTimeout(1500);
    b = await bloc(page);
    const y2 = await page.evaluate(() => window.scrollY);
    ok(/[?&]j=2026-09-13/.test(page.url()) && b.ouvert && Math.abs(y2 - y) <= 4 && y > 0, `retour : même date, bloc ouvert, même position (${y} -> ${y2})`);
    ok(await page.evaluate(() => !(history.state && history.state.mjRetour)), 'état de retour consommé');
    ok(erreurs.length === 0, 'aucune erreur console ' + erreurs.join(' | '));
    await ctx.close();
  }
  { // 19 janvier 2027 : à venir, course sans fiche
    const { ctx, page, erreurs } = await nouvelle();
    await aller(page, '2027-01-19');
    await ouvrir(page);
    const l = (await bloc(page)).lignes[0];
    ok(l.tag === 'DIV' && /Tour Down Under/.test(l.t) && /À venir/.test(l.t) && !/\d\d:\d\d/.test(l.t), '19 janvier 2027 : « À venir », sans heure ni lien : ' + l.t);
    await capture(page, 'multi-2027-01-19');
    ok(erreurs.length === 0, 'aucune erreur console ' + erreurs.join(' | '));
    await ctx.close();
  }
  { // 2019 : archives
    const { ctx, page, erreurs, demandes } = await nouvelle();
    await aller(page, '2019-06-15');
    await ouvrir(page);
    const b = await bloc(page);
    ok(b.lignes.length === 6 && b.resume === '6 courses' && demandes.some(u => /courses-cyclistes-archives\/data\/archives\/2019\/jours\.json/.test(u)), '15 juin 2019 : six courses lues dans les archives');
    ok(!(await deborde(page)), 'pas de débordement (2019)');
    await capture(page, 'multi-2019-06-15');
    await aller(page, '2008-07-10');
    ok((await bloc(page)) === null && !demandes.some(u => /jours-2008|archives\/2008/.test(u)), 'avant 2009 : rien n\'est demandé');
    ok(erreurs.length === 0, 'aucune erreur console ' + erreurs.join(' | '));
    await ctx.close();
  }
  { // Filtre « En direct » : pas de cyclisme ; lecture non bloquante ; panne
    const { ctx, page, erreurs } = await nouvelle({ heure: '2026-07-08T15:00:00Z', lent: 2500 });
    await page.goto(`${base}/?donnees=${donnees}`);
    await page.waitForFunction(() => { const l = document.getElementById('mj-liste'); return l && !l.hasAttribute('aria-busy') && !l.querySelector('.mj-sk'); }, null, { timeout: 90000 });
    ok((await bloc(page)) === null, 'football affiché avant la réponse du cyclisme');
    await page.waitForSelector('.mj-sport', { timeout: 30000 });
    await page.click('#mj-direct'); await page.waitForTimeout(500);
    ok((await bloc(page)) === null, 'filtre « En direct » : pas de cyclisme');
    await page.click('#mj-direct'); await page.waitForTimeout(300);
    ok((await bloc(page)) !== null, 'filtre retiré : le bloc revient');
    ok(erreurs.length === 0, 'aucune erreur console ' + erreurs.join(' | '));
    await ctx.close();
    const P = await nouvelle({ panne: true });
    await aller(P.page, '2026-07-08');
    ok((await bloc(P.page)) === null && P.erreurs.length === 0, 'calendrier en panne : page intacte, aucun bloc ' + P.erreurs.join(' | '));
    await P.ctx.close();
  }
  await browser.close();
  console.log(echecs ? echecs + ' échec(s)' : 'Tout est bon');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
