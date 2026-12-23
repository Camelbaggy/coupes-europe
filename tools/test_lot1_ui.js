// Essai Playwright (390 x 844 tactile, puis 1280 x 800) du Lot 1 d'audit : corrections rapides d'interface (Ballon d'Or, feuilles, caches après panne, contrastes, mise en page, ex æquo, typographie).
// Usage : node tools/test_lot1_ui.js http://localhost:8811 /tmp/caps_lot1 [donnees/]
// Serveur : python -m http.server 8811 à la racine du dépôt, avec un lien « donnees » vers les Pages de donnees-football (ou python tools/serveur_essai.py 8811).
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8811';
  const out = process.argv[3] || '/tmp/caps_lot1';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const erreurs = [];
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const attente = (page, ms = 500) => page.waitForTimeout(ms);
  const debord = (page, l) => page.evaluate((l) => document.documentElement.scrollWidth - l, l);
  const nouvelle = async (largeur, hauteur, tactile) => {
    const ctx = await browser.newContext(tactile ? { ...devices['iPhone 13'], viewport: { width: largeur, height: hauteur }, deviceScaleFactor: 1 } : { viewport: { width: largeur, height: hauteur }, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return page;
  };

  // ================= 390 x 844 =================
  const page = await nouvelle(390, 844, true);

  // ----- 1. Ballon d'Or : « Les plus titrés » sans points ni pourcentage
  await page.goto(`${base}/?p=joueurs&vue=distinctions&d=ballon-or&${q}`);
  await page.waitForSelector('.d-top .d-ed', { timeout: 30000 }); await attente(page, 600);
  const tops = await page.$$eval('.d-top .d-ed', l => l.map(e => e.textContent.replace(/\s+/g, ' ').trim()));
  ok(tops.length > 0, `« Les plus titrés » : ${tops.length} lignes (${tops[0]})`);
  ok(tops.every(t => !/\bpts\b|%/.test(t)), 'aucun point ni pourcentage dans « Les plus titrés »');
  await page.screenshot({ path: `${out}/01-ballon-or.png` });
  // fonctions communes : ex æquo, 1er
  const fx = await page.evaluate(() => ({
    rangs: typeof rangsEx === 'function' ? rangsEx([5, 5, 4, 3, 3, 3, 1], x => x).join(',') : 'absent',
    classe: typeof classerEx === 'function' ? classerEx([{ n: 'B', v: 2 }, { n: 'A', v: 2 }, { n: 'C', v: 1 }], x => x.v, x => x.n, 5).map(([x, r]) => x.n + r).join(',') : 'absent',
    premier: typeof premier === 'function' ? premier('mer. 1 juil. 2026 · 11 nov. · 21 déc.') : 'absent',
  }));
  ok(fx.rangs === '1=,1=,3,4=,4=,4=,7', 'ex æquo : rang du premier + « = » (' + fx.rangs + ')');
  ok(fx.classe === 'A1=,B1=,C3', 'ex æquo : ordre alphabétique à égalité (' + fx.classe + ')');
  ok(fx.premier === 'mer. 1er juil. 2026 · 11 nov. · 21 déc.', '« 1er » seulement pour le premier du mois (' + fx.premier + ')');
  const pts = await page.evaluate(() => (typeof dLaureat === 'function' && typeof nf === 'function') ? dLaureat({ nom: 'X', points: 1055, cle: null }, false) : '');
  ok(/1\s055\u00a0pts/.test(pts) || /1[\u202f\u00a0 ]055\u00a0pts/.test(pts), 'points avec séparateur de milliers et espace insécable : ' + pts.replace(/<[^>]+>/g, ''));

  // ----- 2. Panne réseau puis nouvel essai (cache non empoisonné)
  let coupe = 1;
  await page.route('**/distinctions/kopa.json*', route => { if (coupe-- > 0) route.abort(); else route.continue(); });
  await page.evaluate(() => dChoisir('kopa')); await attente(page, 900);
  ok(/indisponible/.test(await page.$eval('#d-contenu', e => e.textContent)), 'panne : message « indisponible »');
  await page.evaluate(() => dChoisir('ballon-or')); await attente(page, 700);
  await page.evaluate(() => dChoisir('kopa')); await attente(page, 900);
  ok(await page.$$eval('#d-contenu .d-ed', l => l.length) > 0, 'nouvel essai après la panne : le palmarès s\'affiche');
  await page.unroute('**/distinctions/kopa.json*');
  // une absence avérée (404) reste en cache : une seule requête
  let n404 = 0;
  await page.route('**/distinctions/yachine.json*', route => { n404++; route.fulfill({ status: 404, body: 'absent' }); });
  await page.evaluate(() => dChoisir('yachine')); await attente(page, 700);
  await page.evaluate(() => dChoisir('ballon-or')); await attente(page, 500);
  await page.evaluate(() => dChoisir('yachine')); await attente(page, 700);
  ok(n404 === 1, `absence avérée (404) gardée en cache : ${n404} requête`);
  await page.unroute('**/distinctions/yachine.json*');

  // ----- 3. Feuilles : fiche joueur (Raphinha, Carrière), verrou de défilement et Échap
  await page.goto(`${base}/?p=joueurs&${q}`);
  await page.waitForFunction(() => typeof joueurOuvrir === 'function' && document.getElementById('page-aux') && !document.getElementById('page-aux').hidden, null, { timeout: 30000 });
  await attente(page, 1500);
  await page.evaluate(() => { dEntree('c:50080:250112880', 'Raphinha', 'br', 'Barcelona'); return loadClubIndex(); });
  ok(await page.evaluate(() => activeClub === null), 'aucune fiche de club ouverte : activeClub = null');
  await page.evaluate(() => joueurOuvrir('c:50080:250112880')); await page.waitForSelector('#player-modal.open', { timeout: 20000 }); await attente(page, 1500);
  ok(await page.evaluate(() => activeClub === null), 'fiche joueur ouverte depuis Joueurs : activeClub remis à null');
  const vues = await page.$$eval('#player-tabs button', b => b.map(x => x.dataset.pview));
  if (vues.includes('carriere')) {
    await page.evaluate(() => pjAller('carriere')); await attente(page, 1800);
    const dates = await page.$$eval('.tm-tr .a', l => l.map(e => ({ t: e.textContent.trim(), h: Math.round(e.getBoundingClientRect().height) })).filter(d => d.h > 0));
    ok(dates.length > 0, `transferts de la fiche : ${dates.length} lignes`);
    ok(dates.length > 0 && dates.every(d => d.h <= 20), 'dates de transfert sur une ligne (hauteurs ' + [...new Set(dates.map(d => d.h))].join('/') + ', ex. « ' + (dates[0] || {}).t + ' »)');
    const nc = await page.$$eval('.tm-nc', l => l.map(e => Math.round(e.getBoundingClientRect().height)).filter(h => h > 0));
    ok(nc.every(h => h <= 20), '« non communiqué » sur une ligne');
    ok(await debord(page, 390) <= 0, 'fiche joueur Carrière : pas de débordement horizontal');
    await page.screenshot({ path: `${out}/02-raphinha-carriere.png` });
  } else ok(false, 'onglet Carrière absent de la fiche de Raphinha (' + vues.join(',') + ')');
  await page.keyboard.press('Escape'); await attente(page, 400);
  // fiche de club, fiche joueur par-dessus, le club se ferme d'abord : la fermeture du joueur doit rétablir le défilement
  await page.evaluate(() => openClub('50080')); await attente(page, 1500);
  await page.evaluate(() => joueurOuvrir('c:50080:250112880')); await page.waitForSelector('#player-modal.open', { timeout: 20000 }); await attente(page, 1500);
  ok(await page.evaluate(() => document.body.style.overflow) === 'hidden', 'feuilles ouvertes : défilement de la page bloqué');
  await page.evaluate(() => closeClub()); await attente(page, 200);
  await page.keyboard.press('Escape'); await attente(page, 400);
  ok(!(await page.$eval('#player-modal', e => e.classList.contains('open'))), 'Échap ferme la fiche joueur');
  ok(await page.evaluate(() => document.body.style.overflow) === '', 'fiche joueur fermée (club déjà fermé) : défilement de body rétabli');
  await page.context().close();

  // Échap : la feuille Compte (appli Android, simulée) se ferme, pas la feuille dessous
  const ctxC = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
  await ctxC.addInitScript(() => { window.Capacitor = { isNativePlatform: () => true, Plugins: { Compte: { etat: async () => ({ connecte: false }), addListener: async () => ({ remove() {} }) } } }; });
  const pc = await ctxC.newPage();
  pc.on('pageerror', e => erreurs.push(String(e)));
  await pc.goto(`${base}/?c=ucl&${q}`);
  await pc.waitForSelector('#comp-modal.open', { timeout: 30000 }); await attente(pc, 1200);
  if (await pc.evaluate(() => !!(window.menuEntrees && window.menuEntrees.compte))) {   // compte : entrée du menu latéral ☰
    await pc.evaluate(() => { window.Commun.ouvrirMenu(); document.querySelector('[data-cm-id="compte"]').click(); }); await attente(pc, 500);
    ok(await pc.$eval('#compte-modal', e => e.classList.contains('open')), 'feuille Compte ouverte au-dessus de la compétition');
    await pc.keyboard.press('Escape'); await attente(pc, 500);
    ok(!(await pc.$eval('#compte-modal', e => e.classList.contains('open'))), 'Échap ferme la feuille Compte');
    ok(await pc.$eval('#comp-modal', e => e.classList.contains('open')), 'la feuille de compétition dessous reste ouverte');
  } else ok(false, 'entrée Compte absente (plugin simulé)');
  await ctxC.close();
  const page2 = await nouvelle(390, 844, true);

  // ----- 4. ⓘ jamais orpheline (Historique d'un championnat)
  await page2.goto(`${base}/?c=ksa&onglet=histo&${q}`);
  await page2.waitForSelector('#comp-modal.open', { timeout: 30000 });
  await page2.waitForSelector('.gn-bloc h4, h3.cs-grp', { timeout: 30000 }).catch(() => {}); await attente(page2, 1500);
  const orph = await page2.evaluate(() => {
    const res = [];
    document.querySelectorAll('.gn-bloc h4, .ps-section h4, h3.cs-grp, h2.section-title').forEach(h => {
      const b = h.querySelector('.info-btn'); if (!b || !h.getBoundingClientRect().width) return;
      let bas = 0; const r = document.createRange();
      h.childNodes.forEach(n => { if (n.nodeType === 3 && n.textContent.trim()) { r.selectNodeContents(n); [...r.getClientRects()].forEach(x => { bas = Math.max(bas, x.bottom); }); } });
      res.push({ t: h.textContent.trim().slice(0, 40), orpheline: bas > 0 && (b.getBoundingClientRect().top + b.getBoundingClientRect().height / 2) > bas });
    });
    return res;
  });
  ok(orph.every(o => !o.orpheline), 'aucun ⓘ seul sur sa ligne ' + JSON.stringify(orph.filter(o => o.orpheline)));
  // titres synthétiques de longueur croissante : le bouton ⓘ ne doit jamais se retrouver seul sur une nouvelle ligne
  const synth = await page2.evaluate(() => {
    const mal = [];
    for (const [tag, cls, parent] of [['h4', '', 'gn-bloc'], ['h4', '', 'ps-section'], ['h3', 'cs-grp', ''], ['h2', 'section-title', '']]) {
      for (let n = 1; n <= 16; n++) {
        const box = document.createElement('div'); if (parent) box.className = parent; box.style.cssText = 'position:fixed;left:0;top:0;width:340px;visibility:hidden';
        const h = document.createElement(tag); if (cls) h.className = cls; h.innerHTML = 'Saison '.repeat(n).trim() + ' ' + infoBtn('<p>x</p>', 'test'); box.appendChild(h); document.body.appendChild(box);
        let bas = 0; const r = document.createRange();
        h.childNodes.forEach(x => { if (x.nodeType === 3 && x.textContent.trim()) { r.selectNodeContents(x); [...r.getClientRects()].forEach(q => { bas = Math.max(bas, q.bottom); }); } });
        const b = h.querySelector('.info-btn').getBoundingClientRect();
        if (b.top + b.height / 2 > bas) mal.push(tag + '.' + (cls || parent) + ' n=' + n);
        box.remove();
      }
    }
    return mal;
  });
  ok(synth.length === 0, 'titres synthétiques : aucun ⓘ orphelin ' + synth.slice(0, 4).join(' | '));
  await page2.screenshot({ path: `${out}/03-ksa-histo.png` });
  ok(await debord(page2, 390) <= 0, 'Historique : pas de débordement horizontal');

  // ----- 5. Contrastes calculés (WCAG AA >= 4,5)
  await page2.goto(`${base}/?c=ucl&${q}`);
  await page2.waitForSelector('#comp-modal.open', { timeout: 30000 }); await attente(page2, 1000);
  const contr = await page2.evaluate(() => {
    const lum = (c) => { const [r, g, b] = c.match(/[\d.]+/g).slice(0, 3).map(Number).map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
    const cas = [
      ['.mt-s .mj-av.cour', 'mj-av cour', 'mt-s'], ['.mt-flot', 'mt-flot', ''], ['.fil-res.r-V', 'fil-res r-V', ''], ['.rating-badge.r-bad', 'rating-badge r-bad', ''], ['.form-dot.form-D', 'form-dot form-D', ''],
    ];
    const res = {};
    for (const [nom, cls, parent] of cas) {
      const h = document.createElement('div'); if (parent) h.className = parent;
      const e = document.createElement('span'); e.className = cls; e.textContent = '8'; h.appendChild(e); document.body.appendChild(h);
      const cs = getComputedStyle(e); res[nom] = Math.round(ratio(cs.color, cs.backgroundColor) * 100) / 100; h.remove();
    }
    document.documentElement.style.setProperty('--c-accent', '#ef4444');   // pire accent (LDC / ligues rouges)
    const h = document.createElement('div'); h.className = 'mt-s'; const e = document.createElement('span'); e.className = 'mj-av cour'; h.appendChild(e); document.body.appendChild(h);
    const cs = getComputedStyle(e); res['cour sur #ef4444'] = Math.round(ratio(cs.color, cs.backgroundColor) * 100) / 100; h.remove();
    return res;
  });
  for (const [k, v] of Object.entries(contr)) ok(v >= 4.5, `contraste ${k} = ${v}`);

  // ----- 6. Pas d'erreur, pas de débordement (accueil, compétitions)
  for (const url of ['?', '?p=competitions', '?p=transferts', '?c=ucl']) {
    await page2.goto(`${base}/${url}${url.includes('?') && url !== '?' ? '&' : ''}${q}`); await attente(page2, 1800);
    ok(await debord(page2, 390) <= 0, `${url} : pas de débordement horizontal à 390 px`);
  }
  // fondu des pastilles défilantes (Transferts)
  await page2.goto(`${base}/?p=transferts&${q}`); await page2.waitForSelector('.tr-chips', { timeout: 30000 }); await attente(page2, 1500);
  const fd = await page2.$eval('.tr-chips', e => ({ max: e.scrollWidth - e.clientWidth, fd: e.style.getPropertyValue('--fd'), fg: e.style.getPropertyValue('--fg') }));
  ok(fd.max <= 2 || fd.fd === '28px', `pastilles Transferts : fondu à droite (${JSON.stringify(fd)})`);
  await page2.screenshot({ path: `${out}/04-transferts-pastilles.png` });
  await page2.context().close();

  // ================= 1280 x 800 =================
  const bureau = await nouvelle(1280, 800, false);
  await bureau.goto(`${base}/?${q}`); await attente(bureau, 2500);
  const g = await bureau.evaluate(() => {
    const t = document.querySelector('header .header-top').getBoundingClientRect(), a = document.querySelector('#bnav a').getBoundingClientRect(), z = [...document.querySelectorAll('#bnav a')].pop().getBoundingClientRect();
    return { titreG: Math.round(t.left), titreD: Math.round(t.right), navG: Math.round(a.left), navD: Math.round(z.right) };
  });
  ok(g.navG >= 300 && g.navD <= 980, `barre du bas centrée sur 680 px (${g.navG} -> ${g.navD})`);
  ok(g.titreG >= 300 && g.titreD <= 980, `en-tête centré sur 680 px (${g.titreG} -> ${g.titreD})`);
  ok(await debord(bureau, 1280) <= 0, 'bureau : pas de débordement horizontal');
  await bureau.screenshot({ path: `${out}/05-bureau-accueil.png` });
  await bureau.goto(`${base}/?p=joueurs&vue=distinctions&d=ballon-or&${q}`); await bureau.waitForSelector('.d-top .d-ed', { timeout: 30000 }); await attente(bureau, 800);
  await bureau.screenshot({ path: `${out}/06-bureau-ballon-or.png` });

  ok(erreurs.length === 0, 'aucune erreur console ' + erreurs.slice(0, 3).join(' | '));
  await browser.close();
  console.log(echecs ? `${echecs} échec(s)` : 'Tout est OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
