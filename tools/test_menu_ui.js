// Essai Playwright du menu latéral (socle commun/v1) sur la page foot : ouverture, fermeture par chaque moyen, focus, sport surligné, lien vers le vélo,
// entrées de l'appli Android simulée, tirage vers le bas neutralisé, lien de notification, socle en 404 (page utilisable + lien simple), 360 px.
// Usage : node tools/test_menu_ui.js http://localhost:8871 [/tmp/caps_menu] [donnees/]
const { chromium } = require('playwright');
const fs = require('fs');

(async () => {
  const base = process.argv[2] || 'http://localhost:8871', out = process.argv[3] || '/tmp/caps_menu', donnees = process.argv[4] || 'donnees/';
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const url = `${base}/?donnees=${donnees}`;
  const erreurs = [];
  const APPLI = `window.__appels = []; window.Capacitor = { isNativePlatform: () => true, Plugins: {
    Reglages: { enregistrer: () => Promise.resolve(), lire: () => Promise.resolve({ valeur: null }) },
    Notifs: { etat: async () => ({ actif: true, permission: 'accordee' }), lireReglages: async () => ({ reglages: null, competitions_suivies: [] }), enregistrerReglages: async () => ({ enregistre: true, competitions_suivies: [] }) },
    Compte: { etat: async () => ({ connecte: false }) } } };`;

  async function page(opts = {}) {
    const ctx = await browser.newContext({ viewport: { width: opts.l || 390, height: 844 }, hasTouch: true, isMobile: true, locale: 'fr-FR', reducedMotion: opts.reduit ? 'reduce' : 'no-preference' });
    if (opts.init) await ctx.addInitScript(opts.init);
    await ctx.route(/site(\.web)?\.api\.espn\.com|sports\.core\.api\.espn\.com/, r => r.fulfill({ status: 404, body: '' }));
    await ctx.route(/\/courses-cyclistes\//, r => r.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><title>Cyclisme (essai)</title><p>vélo</p>' }));
    if (opts.sansSocle) await ctx.route(opts.sansSocle, r => r.fulfill({ status: 404, body: '' }));
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(String(e)));
    await p.goto(opts.url || url);
    await p.waitForFunction(() => window.pageInit, null, { timeout: 30000 });
    await p.evaluate(() => window.pageInit);
    await p.waitForTimeout(300);
    return { p, ctx };
  }
  const etat = (p) => p.evaluate(() => {
    const r = document.querySelector('.cm-racine'), t = document.getElementById('cm-tiroir'), b = document.getElementById('menu-btn');
    return { ouvert: !!window.Commun && window.Commun.menuOuvert(), visible: !!r && !r.hidden, expanded: b && b.getAttribute('aria-expanded'), focus: document.activeElement && (document.activeElement.id || document.activeElement.className),
      dedans: !!t && t.contains(document.activeElement), y: window.scrollY, adresse: location.href, hist: history.length };
  });
  const ouvrir = async (p) => { await p.click('#menu-btn'); await p.waitForTimeout(320); };
  const debordement = (p) => p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
  // Gestes par de vrais TouchEvent dans la page (le glissement CDP déclencherait le retour arrière du navigateur headless)
  const glisser = (p, x0, y0, x1, y1) => p.evaluate(async ([x0, y0, x1, y1]) => {
    const cible = document.elementFromPoint(x0, y0);
    const ev = (type, x, y) => { const t = new Touch({ identifier: 1, target: cible, clientX: x, clientY: y }); cible.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === 'touchend' ? [] : [t], changedTouches: [t] })); };
    ev('touchstart', x0, y0);
    for (let i = 1; i <= 10; i++) { ev('touchmove', x0 + (x1 - x0) * i / 10, y0 + (y1 - y0) * i / 10); await new Promise(r => setTimeout(r, 20)); }
    ev('touchend', x1, y1);
  }, [x0, y0, x1, y1]);

  // 1. Navigateur ordinaire : en-tête, ouverture, contenu
  {
    const { p, ctx } = await page();
    ok(await p.isVisible('#menu-btn') && !(await p.isVisible('#lien-sport')) && (await p.$('#lien-cyclisme')) === null, 'en-tête : bouton ☰, plus de lien ni de pastille « Cyclisme »');
    const bb = await p.$eval('#menu-btn', b => { const r = b.getBoundingClientRect(); return { x: r.x, l: r.width, h: r.height }; });
    ok(bb.x < 20 && bb.l >= 44 && bb.h >= 44, `☰ à gauche, zone de ${bb.l} x ${bb.h} px`);
    ok((await p.textContent('#home-btn')).trim() === '⚽ Football', 'titre de l\'en-tête inchangé');
    ok(!(await debordement(p)), 'pas de débordement (en-tête 390 px)');
    await p.screenshot({ path: `${out}/menu-0-ferme.png` });
    const h0 = (await etat(p)).hist;
    await ouvrir(p);
    let e = await etat(p);
    ok(e.ouvert && e.visible && e.expanded === 'true' && e.dedans, 'ouvert : aria-expanded, focus dans le tiroir');
    ok((await p.$eval('#menu-btn', b => b.getAttribute('aria-controls'))) === 'cm-tiroir', 'aria-controls désigne le tiroir');
    ok((await p.$eval('#cm-tiroir', t => [t.getAttribute('role'), t.getAttribute('aria-modal')].join())) === 'dialog,true', 'role=dialog aria-modal');
    ok((await p.$eval('.cm-nom', n => n.textContent)) === 'OmniScore', 'OmniScore en tête');
    const sports = await p.$$eval('[data-cm-sport]', l => l.map(a => ({ id: a.dataset.cmSport, nom: a.textContent, cur: a.getAttribute('aria-current'), couleur: getComputedStyle(a.querySelector('.cm-libelle')).color, h: a.getBoundingClientRect().height, href: a.href })));
    ok(sports.map(s => s.id + ':' + s.nom).join() === 'foot:Football,velo:Cyclisme', 'deux sports : ' + JSON.stringify(sports.map(s => s.nom)));
    ok(sports[0].cur === 'page' && !sports[1].cur && sports[0].couleur === 'rgb(56, 189, 248)', 'Football surligné à sa couleur, aria-current');
    ok(sports.every(s => s.h >= 48) && sports[1].href.endsWith('/courses-cyclistes/'), 'lignes >= 48 px ; Cyclisme -> ' + sports[1].href);
    ok((await p.$$('[data-cm-id], .cm-filet')).length === 0, 'navigateur : aucune entrée, aucune section vide');
    const l = await p.$eval('#cm-tiroir', t => t.getBoundingClientRect().width);
    ok(l === 300, 'largeur min(300px, 82vw) : ' + l);
    await p.screenshot({ path: `${out}/menu-1-ouvert.png` });
    // piège du focus
    const vus = new Set();
    for (let i = 0; i < 6; i++) { await p.keyboard.press('Tab'); e = await etat(p); vus.add(e.focus); ok(e.dedans, 'Tab ' + (i + 1) + ' : le focus reste dans le tiroir'); }
    await p.keyboard.press('Shift+Tab'); ok((await etat(p)).dedans && vus.size >= 2, 'Maj+Tab : reste dedans');
    // chaque moyen de fermeture
    const fermeture = async (nom, fn) => {
      if (!(await etat(p)).ouvert) await ouvrir(p);
      await fn(); await p.waitForTimeout(350);
      const s = await etat(p);
      ok(!s.ouvert && !s.visible && s.expanded === 'false' && s.focus === 'menu-btn', `fermeture par ${nom} : fermé, focus rendu à ☰ (${s.focus})`);
    };
    await fermeture('✕', () => p.click('.cm-x'));
    await fermeture('le voile', () => p.mouse.click(370, 400));
    await fermeture('Échap', () => p.keyboard.press('Escape'));
    await fermeture('glissement vers la gauche sur le tiroir', () => glisser(p, 250, 500, 40, 510));
    await fermeture('glissement vers la gauche sur le voile', () => glisser(p, 370, 500, 180, 505));
    await fermeture('le sport ouvert (Football)', () => p.click('[data-cm-sport="foot"]'));
    await ouvrir(p); await glisser(p, 250, 500, 230, 500); await p.waitForTimeout(300);
    ok((await etat(p)).ouvert, 'petit glissement : reste ouvert');
    await glisser(p, 150, 300, 150, 650); await p.waitForTimeout(400);
    ok((await etat(p)).ouvert && !(await p.$eval('#ptr', x => x.classList.contains('arme') || x.classList.contains('tourne'))), 'tirage vers le bas avec le menu ouvert : aucune actualisation');
    await p.mouse.move(370, 400); await p.mouse.wheel(0, 500); await p.waitForTimeout(200);
    ok((await etat(p)).y === 0, 'la page ne défile pas derrière le menu');
    await p.keyboard.press('Escape'); await p.waitForTimeout(300);
    ok((await etat(p)).hist === h0 + 1 && !(await p.evaluate(() => history.state && history.state.cmGarde)), 'fermé : une seule entrée réutilisée (retour), plus aucune entrée de garde courante');
    // glissement depuis le bord : n'ouvre pas
    await glisser(p, 4, 500, 260, 500); await p.waitForTimeout(300);
    ok(!(await etat(p)).ouvert, 'pas d\'ouverture par glissement depuis le bord');
    // lien de notification / widget : le menu se referme
    await ouvrir(p);
    await p.evaluate(() => window.ouvrirLien(location.pathname + '?p=competitions&donnees=donnees/')); await p.waitForTimeout(600);
    ok(!(await etat(p)).ouvert && (await p.isVisible('.comp-sec')), 'ouvrirLien : menu refermé, page demandée affichée');
    // Échap avec une feuille ouverte puis menu fermé : closeTopSheet toujours actif
    await p.goto(`${base}/?c=ucl&donnees=${donnees}`); await p.waitForSelector('#comp-modal.open', { timeout: 30000 }); await p.waitForTimeout(400);
    await p.keyboard.press('Escape'); await p.waitForTimeout(500);
    ok(!(await p.$eval('#comp-modal', m => m.classList.contains('open'))), 'Échap ferme toujours la feuille du dessus (closeTopSheet)');
    // Échap avec menu ouvert par-dessus une feuille : seul le menu se ferme
    await p.goto(`${base}/?c=ucl&donnees=${donnees}`); await p.waitForSelector('#comp-modal.open', { timeout: 30000 }); await p.waitForTimeout(400);
    await p.evaluate(() => window.Commun.ouvrirMenu()); await p.waitForTimeout(300);
    await p.keyboard.press('Escape'); await p.waitForTimeout(300);
    ok(!(await etat(p)).ouvert && (await p.$eval('#comp-modal', m => m.classList.contains('open'))), 'menu au-dessus d\'une feuille : Échap ne ferme que le menu');
    // vers le vélo
    await p.goto(url); await p.evaluate(() => window.pageInit); await ouvrir(p);
    await p.click('[data-cm-sport="velo"]');
    await p.waitForURL(/\/courses-cyclistes\/$/);
    ok((await p.title()) === 'Cyclisme (essai)', 'Cyclisme : navigation vers ' + p.url());
    await p.goBack(); await p.waitForTimeout(800);
    ok(!(await etat(p)).ouvert, 'retour depuis le vélo : menu fermé');
    await ctx.close();
  }
  // 2. Mouvement réduit
  {
    const { p, ctx } = await page({ reduit: true });
    await p.click('#menu-btn');
    ok((await p.$eval('#cm-tiroir', t => getComputedStyle(t).transitionDuration)) === '0s', 'prefers-reduced-motion : pas de transition');
    await p.keyboard.press('Escape'); await p.waitForTimeout(30);
    ok(!(await etat(p)).visible, 'fermeture immédiate');
    await ctx.close();
  }
  // 3. Appli Android simulée : Compte et Notifications dans le menu, plus dans l'en-tête
  {
    const { p, ctx } = await page({ init: APPLI });
    ok((await p.$('#ntf-cloche')) === null && (await p.$('#cpt-btn')) === null, 'appli : ni cloche ni bouton compte dans l\'en-tête');
    await p.screenshot({ path: `${out}/menu-2-appli-entete.png`, clip: { x: 0, y: 0, width: 390, height: 110 } });
    await ouvrir(p);
    ok((await p.$$eval('[data-cm-id]', l => l.map(e => e.dataset.cmId + ':' + e.querySelector('.cm-libelle').textContent).join())) === 'compte:Compte,notifs:Notifications', 'entrées : Compte, Notifications');
    ok((await p.$$('.cm-filet')).length === 1 && !!(await p.$('[data-cm-id="notifs"] .cm-pastille')) && !(await p.$('[data-cm-id="compte"] .cm-pastille')), 'filet ; pastille des notifications actives');
    await p.screenshot({ path: `${out}/menu-2-appli.png` });
    for (const [id, modal, croix] of [['notifs', '#notif-modal', '#ntf-x'], ['compte', '#compte-modal', '#cpt-x']]) {
      if (!(await etat(p)).ouvert) await ouvrir(p);
      await p.click(`[data-cm-id="${id}"]`); await p.waitForTimeout(500);
      ok(!(await etat(p)).ouvert && (await p.$eval(modal, m => m.classList.contains('open'))), id + ' : menu fermé, feuille ouverte');
      await p.click(croix); await p.waitForTimeout(400);
      ok((await etat(p)).focus === 'menu-btn', id + ' : à la fermeture le focus revient à ☰');
    }
    await ctx.close();
  }
  // 4. Socle en panne : la page reste utilisable, lien simple vers l'autre sport
  for (const [nom, motif] of [['commun.js en 404', /commun\/v1\/commun\.js/], ['commun.css en 404', /commun\/v1\/commun\.css/], ['socle en 404', /commun\/v1\//]]) {
    const { p, ctx } = await page({ sansSocle: motif, init: APPLI });
    ok(!(await p.isVisible('#menu-btn')) && (await p.isVisible('#lien-sport')), nom + ' : ☰ masqué, lien « Cyclisme » visible');
    ok((await p.$eval('#lien-sport', a => a.href)) === 'https://camelbaggy.github.io/courses-cyclistes/', nom + ' : lien vers le vélo');
    ok(!!(await p.$('#ntf-cloche')) && !!(await p.$('#cpt-btn')), nom + ' : cloche et compte restent dans l\'en-tête de l\'appli');
    ok(!(await debordement(p)), nom + ' : pas de débordement');
    await p.click('#bnav [data-nav="competitions"]'); await p.waitForSelector('.comp-sec', { timeout: 15000 });
    ok(true, nom + ' : la navigation fonctionne');
    await p.screenshot({ path: `${out}/menu-3-sans-${nom.split(' ')[0].replace('.', '-')}.png` });
    await ctx.close();
  }
  // 5. 360 px
  {
    const { p, ctx } = await page({ l: 360, init: APPLI });
    ok(!(await debordement(p)), '360 px : pas de débordement (en-tête)');
    await p.screenshot({ path: `${out}/menu-4-360-ferme.png` });
    await ouvrir(p);
    const l = await p.$eval('#cm-tiroir', t => t.getBoundingClientRect().width);
    ok(Math.abs(l - 295.2) < 1, '360 px : largeur 82vw = ' + l);
    await p.screenshot({ path: `${out}/menu-4-360.png` });
    await ctx.close();
  }
  ok(!erreurs.length, 'aucune erreur de page ' + erreurs.slice(0, 3).join(' | '));
  await browser.close();
  console.log(echecs ? `${echecs} échec(s)` : 'RESULTAT OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
