// Essai Playwright (390 x 844, tactile) de l'ACTUALISATION de la page (bloc « ACTUALISATION » d'index.html) : tirage vers le bas des pages principales, bouton ↻ des
// feuilles, badge « MàJ », retour dans l'appli après 10 minutes, panne réseau, un seul passage à la fois, nouvelle version de la page.
// Usage : node tools/test_actualisation_ui.js http://localhost:8831 /tmp/caps_actualisation [donnees/]
// Serveur : un dossier de liens symboliques vers le dépôt + « donnees » (Pages de donnees-football) ; python3 -m http.server 8831. « Aujourd'hui » est fixé à
// 2026-12-13 (Ligue 1 : 3 matchs) ; ESPN est simulé (aucun match en direct). La donnée qui change entre deux lectures = le score du premier match de Ligue 1.
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8831';
  const out = process.argv[3] || '/tmp/caps_actualisation';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const erreurs = [];
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const JOUR = '2026-12-13';
  const FL1 = /\/championnats\/fl1\/2026-27\/2026-12-13\.json/, FL1K = /championnats\/fl1\/2026-27\/2026-12-13\.json/;   // FL1 : URL ; FL1K : chemin compté

  async function nouvelle(opts = {}) {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 }, ...(opts.ctx || {}) });
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    await page.clock.setFixedTime(new Date(opts.heure || '2026-12-13T20:30:00Z'));
    page.score = 2;          // score (domicile) du premier match de Ligue 1 servi : change entre deux lectures
    page.panne = false;      // vrai : l'index des soirées échoue (réseau coupé)
    page.nb = {};            // requêtes comptées par fichier
    page.etag = 'A';
    page.on('request', r => { const u = new URL(r.url()); const c = u.pathname.replace(/^\/donnees\//, ''); page.nb[c] = (page.nb[c] || 0) + 1; });
    await page.route(/espn\.com/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify({ events: [] }) }));
    await page.route(FL1, async r => {
      const rep = await r.fetch(); const j = await rep.json();
      j.competitions.fl1.matches[0].home_team.score = page.score;
      r.fulfill({ response: rep, json: j });
    });
    await page.route(/\/soirees\/index\.json/, r => page.panne ? r.abort('failed') : r.continue());
    await page.route(new RegExp('^' + base.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&') + '/(\\?.*)?$'), r => r.request().method() === 'HEAD' ? r.fulfill({ status: 200, headers: { etag: page.etag } }) : r.continue());
    return page;
  }
  const aller = async (page, qs, attendre = '#mj-liste .mj-comp') => {
    await page.goto(`${base}/?${qs ? qs + '&' : ''}${q}`);
    await page.waitForSelector(attendre, { timeout: 40000 });
    await sleep(900);
  };
  const debord = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const nb = (page, motif) => Object.entries(page.nb).filter(([c]) => motif.test(c)).reduce((t, [, n]) => t + n, 0);
  const effacerToast = (page) => page.evaluate(() => { const t = document.getElementById('toast'); if (t) t.hidden = true; });
  const toastTexte = (page) => page.evaluate(() => { const t = document.getElementById('toast'); return t && !t.hidden ? t.textContent : ''; });
  const attendreToast = (page, texte, ms = 15000) => page.waitForFunction((t) => { const e = document.getElementById('toast'); return !!e && !e.hidden && e.textContent === t; }, texte, { timeout: ms }).then(() => true, () => false);
  const ouvrirFl1 = async (page) => {
    if (await page.$eval('#mj-liste .mj-comp-h[data-k="fl1"]', e => e.getAttribute('aria-expanded')) !== 'true') {
      await page.click('#mj-liste .mj-comp-h[data-k="fl1"]');
      await page.evaluate(() => window.scrollTo(0, 0));   // le clic a pu faire défiler (section « Matchs du jour » au-dessus) : le tirage ne part que du haut
    }
    await sleep(200);
  };
  const labelFl1 = async (page) => { await ouvrirFl1(page).catch(() => {}); return page.$eval('#mj-liste .mj-m[data-id="espn-401876372"]', e => e.getAttribute('aria-label')).catch(() => ''); };
  // Geste tactile (vrais TouchEvent dans la page) : pts = [[x, y], …] ; fin = 'end' | 'cancel' | null (doigt laissé posé : `geste(page, pts, fin, true)` le poursuit)
  async function geste(page, pts, fin = 'end', suite = false) {
    await page.evaluate(async ([pts, fin, suite]) => {
      const el = suite && window.__doigt ? window.__doigt : (document.elementFromPoint(pts[0][0], pts[0][1]) || document.body);
      window.__doigt = el;
      const t = (x, y) => new Touch({ identifier: 7, target: el, clientX: x, clientY: y, pageX: x, pageY: y });
      const ev = (type, x, y, fini) => el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: fini ? [] : [t(x, y)], changedTouches: [t(x, y)], targetTouches: fini ? [] : [t(x, y)] }));
      if (!suite) ev('touchstart', pts[0][0], pts[0][1]);
      for (let i = suite ? 0 : 1; i < pts.length; i++) { ev('touchmove', pts[i][0], pts[i][1]); await new Promise(r => setTimeout(r, 16)); }
      const d = pts[pts.length - 1];
      if (fin) ev(fin === 'cancel' ? 'touchcancel' : 'touchend', d[0], d[1], true);
    }, [pts, fin, suite]);
  }
  const tirage = (dy, x = 195, y0 = 300, dx = 0, pas = 8) => Array.from({ length: pas + 1 }, (_, i) => [x + dx * i / pas, y0 + dy * i / pas]);

  // ---------------------------------------------------------------- A. Matchs : tirage vers le bas
  const A = await nouvelle();
  await aller(A, '');
  await ouvrirFl1(A);
  ok(/Lorient 2 - 0 Lille/.test(await labelFl1(A)), 'départ : Lorient 2 - 0 Lille (' + await labelFl1(A) + ')');
  ok(await A.$eval('html', e => getComputedStyle(e).overscrollBehaviorY) === 'contain', 'overscroll-behavior-y : contain (pas d\'actualisation native en plus)');
  const n0 = nb(A, FL1K), i0 = nb(A, /soirees\/index\.json/);

  await geste(A, tirage(40), null);   // tirage court, doigt encore posé : l'indicateur suit
  const mi = await A.evaluate(() => { const p = document.getElementById('ptr'); const r = p.getBoundingClientRect(); return { op: Number(p.style.opacity), arme: p.classList.contains('arme'), haut: r.top }; });
  ok(mi.op > 0.3 && !mi.arme && mi.haut > -30, `tirage 40 px : indicateur visible (opacité ${mi.op.toFixed(2)}), pas armé`);
  await A.screenshot({ path: out + '/01-tirage-court.png' });
  await geste(A, [[195, 340]], 'end', true);
  await sleep(500);
  ok(await A.$eval('#ptr', e => Number(e.style.opacity)) === 0, 'tirage court relâché : indicateur rangé');
  ok(nb(A, FL1K) === n0 && nb(A, /soirees\/index\.json/) === i0, 'tirage court : aucune actualisation (aucune requête)');

  await geste(A, tirage(110), null);   // armé (>= 70 px)
  ok(await A.$eval('#ptr', e => e.classList.contains('arme')), 'tirage 110 px : indicateur armé');
  await A.screenshot({ path: out + '/02-tirage-arme.png' });
  await geste(A, [[195, 410]], 'cancel', true);
  await sleep(500);
  ok(nb(A, FL1K) === n0, 'tirage annulé (touchcancel) : aucune actualisation');

  A.score = 7; await effacerToast(A);
  const y0 = await A.evaluate(() => window.scrollY);
  await geste(A, tirage(130));
  ok(await attendreToast(A, 'À jour'), 'tirage long : « À jour »');
  ok(/Lorient 7 - 0 Lille/.test(await labelFl1(A)), 'données relues : Lorient 7 - 0 Lille (' + await labelFl1(A) + ')');
  ok(nb(A, FL1K) > n0 && nb(A, /soirees\/index\.json/) === i0 + 1, `fichier du jour relu, index des soirées relu une fois (${nb(A, /soirees\/index\.json/) - i0})`);
  ok(await A.$eval('#mj-liste .mj-comp-h[data-k="fl1"]', e => e.getAttribute('aria-expanded')) === 'true', 'section dépliée conservée');
  ok(await A.$eval('#mj-lib-t', e => e.textContent.trim()) === 'Aujourd\'hui', 'jour conservé (Aujourd\'hui)');
  ok((await A.evaluate(() => window.scrollY)) === y0, 'défilement conservé');
  await sleep(400);
  ok(await A.$eval('#ptr', e => Number(e.style.opacity)) === 0 && !(await A.$eval('#ptr', e => e.classList.contains('tourne'))), 'indicateur rangé à la fin');
  ok(!(await A.$eval('#last-updated-badge', e => e.classList.contains('tourne'))), 'badge : plus de rotation à la fin');
  ok(/MàJ \d\d\/\d\d \d\d:\d\d/.test(await A.$eval('#last-updated-badge', e => e.textContent)), 'badge MàJ présent : ' + await A.$eval('#last-updated-badge', e => e.textContent));

  // même tirage avec de VRAIS événements tactiles du navigateur (CDP) : le défilement natif et l'actualisation native ne doivent rien changer
  {
    const cdp = await A.context().newCDPSession(A);
    const pt = (x, y) => [{ x, y, id: 1 }];
    A.score = 4; await effacerToast(A);
    const iC = nb(A, /soirees\/index\.json/);
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: pt(195, 250) });
    for (let i = 1; i <= 12; i++) { await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: pt(195, 250 + i * 12) }); await sleep(16); }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    ok(await attendreToast(A, 'À jour') && nb(A, /soirees\/index\.json/) === iC + 1 && /Lorient 4 - 0 Lille/.test(await labelFl1(A)), 'tirage avec de vrais événements tactiles (CDP) : actualisation, un seul passage');
    ok((await A.evaluate(() => window.scrollY)) === 0, 'tirage CDP : la page n\'a pas bougé (scrollY 0)');
    await cdp.detach();
  }
  // geste horizontal : changement de jour, sans actualisation
  const nH = nb(A, FL1K), iH = nb(A, /soirees\/index\.json/);
  await geste(A, [[300, 300], [260, 305], [200, 310], [120, 312], [100, 314]]);
  await sleep(700);
  ok(await A.$eval('#mj-lib-t', e => e.textContent.trim()) === 'Demain', 'balayage horizontal : « Demain »');
  ok(nb(A, /soirees\/index\.json/) === iH && nb(A, FL1K) === nH, 'balayage horizontal : pas d\'actualisation');
  await A.evaluate(() => mjAller(jourParis()));
  await sleep(500);
  // vertical mais avec une dérive horizontale dominante : rien
  await geste(A, [[100, 300], [150, 312], [220, 320], [300, 330]]);
  await sleep(400);
  ok(await A.$eval('#ptr', e => Number(e.style.opacity)) === 0 && nb(A, /soirees\/index\.json/) === iH, 'geste en diagonale (|dx| dominant) : indicateur absent, pas d\'actualisation (c\'est le balayage de jour : ' + await A.$eval('#mj-lib-t', e => e.textContent.trim()) + ')');
  await A.evaluate(() => mjAller(jourParis()));
  await sleep(600);

  // page défilée : rien
  await A.evaluate(() => window.scrollTo(0, 120));
  await sleep(200);
  const yD = await A.evaluate(() => window.scrollY);
  await geste(A, tirage(140));
  await sleep(500);
  ok(yD > 20 && nb(A, /soirees\/index\.json/) === iH, `page défilée (scrollY ${Math.round(yD)}) : tirage sans effet`);
  await A.evaluate(() => window.scrollTo(0, 0));

  // un seul passage à la fois
  const iU = nb(A, /soirees\/index\.json/);
  const r2 = await A.evaluate(async () => { const a = actualiser({ source: 'badge' }), b = actualiser({ source: 'badge' }); const [x, y] = await Promise.all([a, b]); return [x, y, a === b]; });
  ok(r2[0] === true && r2[2] === true && nb(A, /soirees\/index\.json/) === iU + 1, 'deux demandes simultanées : un seul passage (index relu ' + (nb(A, /soirees\/index\.json/) - iU) + ' fois)');
  ok(await A.evaluate(() => { const t = document.getElementById('ptr'); return !!t; }), 'indicateur créé une seule fois');

  // badge MàJ = bouton
  ok(await A.$eval('#last-updated-badge', e => e.tagName) === 'BUTTON', 'badge MàJ : bouton');
  A.score = 3; await effacerToast(A);
  const nBadge = nb(A, FL1K);
  await A.focus('#last-updated-badge'); await A.keyboard.press('Enter');
  ok(await attendreToast(A, 'À jour'), 'badge (clavier, Entrée) : « À jour »');
  ok(/Lorient 3 - 0 Lille/.test(await labelFl1(A)) && nb(A, FL1K) > nBadge, 'badge : données relues');
  const bb = await A.$eval('#last-updated-badge', e => { const r = e.getBoundingClientRect(); return [r.width, r.height]; });
  await A.screenshot({ path: out + '/03-badge.png', clip: { x: 0, y: 0, width: 390, height: 120 } });
  console.log('    taille visible du badge : ' + bb.map(Math.round).join(' x ') + ' (zone tactile étendue par ::after)');
  ok(await A.$eval('#last-updated-badge', e => { const s = getComputedStyle(e, '::after'); return s.position === 'absolute' && parseFloat(s.top) <= -10; }), 'badge : zone tactile étendue (::after, >= 44 px de haut)');

  // ---------------------------------------------------------------- B. Panne réseau : contenu conservé
  A.panne = true; A.score = 99; await effacerToast(A);
  const nB = nb(A, FL1K);
  await A.evaluate(() => window.scrollTo(0, 0));   // la section « Matchs du jour » a pu faire défiler au clic précédent : le tirage ne part que du haut
  await sleep(2000);   // laisser finir le redessin du tour précédent : un doigt posé sur une ligne remplacée ne remonte plus jusqu'au document
  await geste(A, tirage(130));
  ok(await attendreToast(A, 'Actualisation impossible'), 'panne : « Actualisation impossible »');
  ok(/Lorient 3 - 0 Lille/.test(await labelFl1(A)) && nb(A, FL1K) === nB, 'panne : ancien contenu conservé (' + await labelFl1(A) + '), aucun cache vidé / rechargé');
  ok(await A.$$eval('#mj-liste .mj-comp', s => s.length) > 3, 'panne : la liste n\'est pas vide');
  A.panne = false; await effacerToast(A);
  await geste(A, tirage(130));
  ok(await attendreToast(A, 'À jour') && /Lorient 99 - 0 Lille/.test(await labelFl1(A)), 'réseau rétabli : l\'actualisation passe (Lorient 99)');
  A.score = 2;

  // ---------------------------------------------------------------- C. Une feuille ouverte : le tirage ferme, n'actualise pas
  await effacerToast(A);
  await A.click('#mj-liste .mj-m[data-id="espn-401876372"]');
  await A.waitForSelector('#match-modal.open');
  await sleep(700);
  const nC = nb(A, /soirees\/index\.json/), nF = nb(A, FL1K);
  const hy = await A.$eval('#modal-sheet .sheet-handle', e => { const r = e.getBoundingClientRect(); return r.top + r.height / 2; });
  await geste(A, Array.from({ length: 9 }, (_, i) => [195, hy + 4 + 45 * i]));
  await sleep(700);
  ok(!(await A.$eval('#match-modal', e => e.classList.contains('open'))), 'feuille de match : le tirage vers le bas la FERME');
  ok(nb(A, /soirees\/index\.json/) === nC && nb(A, FL1K) === nF && !(await toastTexte(A)), 'feuille : aucune actualisation (ni requête ni message)');

  // ---------------------------------------------------------------- D. Bouton ↻ de chaque feuille
  const entetes = {};
  async function mesureTete(page, nom, sel) {
    const m = await page.evaluate((s) => {
      const t = document.querySelector(s), b = t.querySelector('.btn-actu'), x = t.querySelector('.btn-close, .comp-x:not(.btn-actu)');
      const rt = t.getBoundingClientRect(), rb = b.getBoundingClientRect(), rx = x.getBoundingClientRect();
      return { debordeT: t.scrollWidth - t.clientWidth, w: rb.width, h: rb.height, dedans: rb.left >= 0 && rb.right <= innerWidth, chevauche: rb.right > rx.left + 2 && rb.left < rx.right - 2, hTete: rt.height, label: b.getAttribute('aria-label'), perdu: rb.right > rx.left + 1 };
    }, sel);
    entetes[nom] = m;
    ok(m.label === 'Actualiser' && m.w >= 44 && m.h >= 44 && m.dedans && !m.chevauche && m.debordeT <= 0, `${nom} : ↻ ${Math.round(m.w)} x ${Math.round(m.h)} px, dans l'écran, sans chevauchement de ✕, sans débordement (tête ${Math.round(m.hTete)} px)`);
  }
  // D1. Match : onglet Stats + défilement conservés
  await A.click('#mj-liste .mj-m[data-id="espn-401876372"]');
  await A.waitForSelector('#match-modal.open');
  await sleep(500);
  const hAvant = await A.$eval('.modal-header', e => e.getBoundingClientRect().height);
  await A.click('#match-modal .subtab-btn[data-view="stats"]');
  await sleep(500);
  await A.evaluate(() => { document.getElementById('modal-body-content').scrollTop = 220; });
  const zM = await A.$eval('#match-modal', e => e.style.zIndex);
  const scM = await A.$eval('#modal-body-content', e => e.scrollTop);
  await mesureTete(A, 'match', '#match-modal .modal-close-row');
  await A.screenshot({ path: out + '/04-feuille-match.png' });
  A.score = 5; await effacerToast(A);
  await A.click('#match-modal .btn-actu');
  ok(await attendreToast(A, 'À jour'), 'match : ↻ -> « À jour »');
  ok((await A.$eval('#modal-score', e => e.textContent.trim())) === '5 - 0', 'match : score relu (5 - 0)');
  ok(await A.$eval('#match-modal .subtab-btn.active', e => e.dataset.view) === 'stats', 'match : onglet Stats conservé');
  const scM2 = await A.$eval('#modal-body-content', e => e.scrollTop);
  ok(Math.abs(scM2 - scM) <= 2 && scM > 100, `match : défilement conservé (${Math.round(scM)} -> ${Math.round(scM2)})`);
  ok(await A.$eval('#match-modal', e => e.style.zIndex) === zM, 'match : ordre d\'empilement inchangé');
  ok(await A.$eval('.modal-header', e => e.getBoundingClientRect().height) - hAvant <= 1, 'match : hauteur de l\'en-tête inchangée par le bouton');
  ok(await A.$eval('#match-modal .btn-actu', e => !e.classList.contains('tourne')), 'match : ↻ ne tourne plus');
  await A.click('#match-modal .btn-close'); await sleep(300);

  // D2. Feuille de compétition : onglet Matchs + défilement
  await A.evaluate(() => entrer('fl1'));
  await A.waitForSelector('#comp-modal.open #comp-tabs .subtab-btn');
  await sleep(1200);
  await A.evaluate(() => ficheOnglet('matchs'));
  await sleep(1200);
  await A.evaluate(() => { document.getElementById('comp-body').scrollTop = 140; });
  const scC = await A.$eval('#comp-body', e => e.scrollTop);
  await mesureTete(A, 'compétition', '#comp-head');
  ok(await A.$eval('#comp-head b', e => e.scrollWidth <= e.clientWidth + 1), 'compétition : titre « ' + await A.$eval('#comp-titre', e => e.textContent.trim()) + ' » non tronqué');
  await A.screenshot({ path: out + '/05-feuille-competition.png' });
  A.score = 6; await effacerToast(A);
  await A.click('#comp-head .btn-actu');
  ok(await attendreToast(A, 'À jour'), 'compétition : ↻ -> « À jour »');
  await sleep(500);
  ok(/6\s*-\s*0|6\s*0/.test(await A.$eval('#mt-liste', e => e.textContent)) || /Lorient/.test(await A.$eval('#mt-liste', e => e.textContent)), 'compétition : liste des matchs redessinée');
  const scoreComp = await A.evaluate(() => { const c = appData.competitions.fl1.matches.find(m => m.match_id === 'espn-401876372'); return c && c.home_team.score; });
  ok(scoreComp === 6, 'compétition : données du tour relues (score 6)');
  ok(await A.evaluate(() => compOnglet) === 'matchs', 'compétition : onglet Matchs conservé');
  const scC2 = await A.$eval('#comp-body', e => e.scrollTop);
  ok(Math.abs(scC2 - scC) <= 2 && scC > 50, `compétition : défilement conservé (${Math.round(scC)} -> ${Math.round(scC2)})`);

  // D3. Club (par-dessus la compétition) : onglet + défilement + ordre d'empilement
  const idClub = await A.evaluate(() => [...clubIndex.keys()].find(k => /^espn-/.test(k) && clubIndex.get(k).source === 'ligue'));
  await A.evaluate((id) => openClub(id, 'matchs'), idClub);
  await A.waitForFunction(() => document.querySelector('#club-modal.open #club-body .cl-sec, #club-modal.open #club-body table, #club-modal.open #club-body .match-row, #club-modal.open #club-body *') && activeClub, null, { timeout: 15000 });
  await sleep(800);
  await A.evaluate(() => { document.getElementById('club-body').scrollTop = 60; });
  const zK = await A.$eval('#club-modal', e => e.style.zIndex), scK = await A.$eval('#club-body', e => e.scrollTop);
  await mesureTete(A, 'club', '#club-head .modal-close-row');
  await A.screenshot({ path: out + '/06-feuille-club.png' });
  const nK = nb(A, /clubs\/espn-/);
  await effacerToast(A);
  await A.click('#club-head .btn-actu');
  ok(await attendreToast(A, 'À jour'), 'club : ↻ -> « À jour »');
  ok(nb(A, /clubs\/espn-/) > nK, 'club : fiche relue (' + (nb(A, /clubs\/espn-/) - nK) + ' requête(s))');
  ok(await A.evaluate(() => currentClubView) === 'matchs', 'club : onglet Matchs conservé');
  ok(await A.$eval('#club-modal', e => e.style.zIndex) === zK && Number(zK) > Number(await A.$eval('#comp-modal', e => e.style.zIndex)), 'club : toujours au-dessus de la compétition (z ' + zK + ')');
  ok(Math.abs((await A.$eval('#club-body', e => e.scrollTop)) - scK) <= 2, 'club : défilement conservé (' + Math.round(scK) + ')');

  // D4. Fiche joueur (depuis l'effectif du club)
  await A.evaluate(() => switchClubView('effectif'));
  await sleep(500);
  const idJ = await A.evaluate(() => { const j = (activeClub.effectif || []).find(x => x.joue || (x.stats && Object.keys(x.stats).length)) || activeClub.effectif[0]; return j && j.id; });
  if (idJ) {
    await A.evaluate((id) => openPlayerFromClub(id), idJ);
    await A.waitForSelector('#player-modal.open');
    await sleep(900);
    await mesureTete(A, 'joueur', '#player-head .modal-close-row');
    await A.screenshot({ path: out + '/07-feuille-joueur.png' });
    const vJ = await A.evaluate(() => pjVue), zJ = await A.$eval('#player-modal', e => e.style.zIndex);
    await effacerToast(A);
    await A.click('#player-head .btn-actu');
    ok(await attendreToast(A, 'À jour'), 'joueur : ↻ -> « À jour »');
    ok(await A.evaluate(() => pjVue) === vJ && await A.$eval('#player-modal', e => e.style.zIndex) === zJ && await A.$eval('#player-modal', e => e.classList.contains('open')), 'joueur : onglet et ordre d\'empilement conservés (' + vJ + ')');
    ok(await A.$eval('#player-head .ps-name', e => e.textContent.trim().length > 0), 'joueur : fiche non vide');
    await A.click('#player-head .btn-close'); await sleep(300);
  } else ok(false, 'aucun joueur trouvé dans l\'effectif du club d\'essai');
  await A.click('#club-head .btn-close'); await sleep(300);

  // D5. Fiche de nation
  await A.evaluate(() => openNation('FRA', 'matchs'));
  await A.waitForSelector('#nation-modal.open');
  await sleep(1200);
  if (await A.evaluate(() => !!activeNation)) {
    await mesureTete(A, 'nation', '#nation-head .modal-close-row');
    await A.screenshot({ path: out + '/08-feuille-nation.png' });
    const nN = nb(A, /selections\/FRA/);
    await effacerToast(A);
    await A.click('#nation-head .btn-actu');
    ok(await attendreToast(A, 'À jour'), 'nation : ↻ -> « À jour »');
    ok(nb(A, /selections\/FRA/) > nN && await A.evaluate(() => currentNationView) === 'matchs', 'nation : fiche relue, onglet Matchs conservé');
  } else ok(false, 'fiche de nation FRA indisponible dans les données d\'essai');
  await A.click('#nation-head .btn-close'); await sleep(300);

  // D6. Feuilles sans ↻ : tours, notifications, compte
  ok(await A.evaluate(() => !document.querySelector('#tour-modal .btn-actu, #notif-modal .btn-actu, #compte-modal .btn-actu')), 'feuilles tour / notifications / compte : pas de ↻');
  await A.evaluate(() => closeComp()); await sleep(500);

  // ---------------------------------------------------------------- E. Retour dans l'appli
  const masquer = (page, h) => page.evaluate((v) => { Object.defineProperty(document, 'hidden', { value: v, configurable: true }); Object.defineProperty(document, 'visibilityState', { value: v ? 'hidden' : 'visible', configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }, h);
  async function retour(page, minutes) {
    await masquer(page, true);
    await page.clock.setFixedTime(new Date(Date.parse(await page.evaluate(() => new Date().toISOString())) + minutes * 60000));
    await masquer(page, false);
  }
  await aller(A, '');
  await ouvrirFl1(A);
  A.score = 11; await effacerToast(A);
  const nE = nb(A, /soirees\/index\.json/);
  await retour(A, 5);
  await sleep(900);
  ok(nb(A, /soirees\/index\.json/) === nE, 'retour après 5 min : aucune actualisation');
  await retour(A, 11);
  await sleep(2500);
  ok(nb(A, /soirees\/index\.json/) === nE + 1 && /Lorient 11 - 0 Lille/.test(await labelFl1(A)), 'retour après 11 min : actualisation (Lorient 11 - 0)');
  ok(!(await toastTexte(A)), 'retour : silencieux (aucun message)');
  ok(await A.$eval('#mj-lib-t', e => e.textContent.trim()) === 'Aujourd\'hui' && await A.$eval('#mj-liste .mj-comp-h[data-k="fl1"]', e => e.getAttribute('aria-expanded')) === 'true', 'retour : jour et section conservés');
  // retour avec une feuille ouverte : la feuille reste ouverte, onglet et contenu rafraîchis
  await A.click('#mj-liste .mj-m[data-id="espn-401876372"]');
  await A.waitForSelector('#match-modal.open'); await sleep(600);
  await A.click('#match-modal .subtab-btn[data-view="lineups"]'); await sleep(400);
  A.score = 12;
  await retour(A, 12);
  await sleep(2500);
  ok(await A.$eval('#match-modal', e => e.classList.contains('open')) && await A.$eval('#match-modal .subtab-btn.active', e => e.dataset.view) === 'lineups', 'retour avec une fiche ouverte : fiche et onglet conservés');
  ok((await A.$eval('#modal-score', e => e.textContent.trim())) === '12 - 0', 'retour avec une fiche ouverte : score relu (12 - 0)');
  await A.click('#match-modal .btn-close'); await sleep(300);
  // saisie en cours : pas d'actualisation tant que le champ a le focus
  await A.goto(`${base}/?p=joueurs&${q}`);
  await A.waitForSelector('#j-rech', { timeout: 30000 }); await sleep(900);
  await A.focus('#j-rech'); await A.keyboard.type('mba');
  const nS = nb(A, /soirees\/index\.json/);
  await retour(A, 11);
  await sleep(1200);
  ok(nb(A, /soirees\/index\.json/) === nS && await A.$eval('#j-rech', e => e.value) === 'mba' && await A.evaluate(() => document.activeElement.id) === 'j-rech', 'retour pendant une saisie : différé, champ et focus intacts');
  await A.evaluate(() => document.getElementById('j-rech').blur());
  await sleep(2500);
  ok(nb(A, /soirees\/index\.json/) === nS + 1, 'saisie terminée : l\'actualisation différée a lieu');
  ok(await A.$eval('#j-rech', e => e.value) === 'mba', 'la recherche saisie est conservée');

  // ---------------------------------------------------------------- F. Autres pages : tirage, champ de saisie, mouvement réduit
  for (const [p, sel, nom] of [['competitions', '#page-aux .comp-sec', 'Compétitions'], ['equipes', '#eq-rech', 'Équipes'], ['joueurs', '#j-rech', 'Joueurs'], ['transferts', '#page-aux .tr-page', 'Transferts']]) {
    await A.goto(`${base}/?p=${p}&${q}`);
    await A.waitForSelector(sel, { timeout: 40000 }); await sleep(1200);
    await effacerToast(A);
    const avant = await A.$eval('#page-aux', e => e.innerHTML.length);
    const iF = nb(A, /soirees\/index\.json/);
    // d'abord depuis le champ de recherche (si présent) : rien
    const champ = await A.$('#page-aux input[type="search"]');
    if (champ) {
      const r = await champ.boundingBox();
      await geste(A, tirage(140, r.x + 40, r.y + r.height / 2));
      await sleep(500);
      ok(nb(A, /soirees\/index\.json/) === iF, `${nom} : tirage commencé sur le champ de recherche = sans effet`);
    }
    await geste(A, tirage(130, 195, 500));
    ok(await attendreToast(A, 'À jour'), `${nom} : tirage -> « À jour »`);
    const apres = await A.$eval('#page-aux', e => e.innerHTML.length);
    ok(apres > 800 && Math.abs(apres - avant) < avant * 0.5, `${nom} : page redessinée, non vide (${avant} -> ${apres} caractères)`);
    ok(await debord(A) <= 0, `${nom} : 0 débordement horizontal`);
    if (p === 'transferts') await A.screenshot({ path: out + '/09-transferts.png' });
  }

  // mouvement réduit : pas de rotation ni de transition
  const R = await nouvelle({ ctx: { reducedMotion: 'reduce' } });
  await aller(R, '');
  await geste(R, tirage(60), null);
  const rot = await R.$eval('#ptr svg', e => e.style.transform);
  ok(rot === '', 'mouvement réduit : l\'icône ne tourne pas avec le doigt');
  await geste(R, [[195, 360]], 'cancel', true);
  await sleep(300);
  ok(await R.$eval('#ptr', e => getComputedStyle(e).transitionDuration.split(',').every(d => parseFloat(d) === 0)), 'mouvement réduit : aucune transition de l\'indicateur');
  await R.evaluate(() => { document.querySelector('#last-updated-badge').click(); });
  await sleep(100);
  ok(await R.$eval('#last-updated-badge', e => getComputedStyle(e).animationName) === 'none' && await R.$eval('#ptr svg', e => getComputedStyle(e).animationName) === 'none', 'mouvement réduit : aucune animation de rotation');
  await attendreToast(R, 'À jour');
  await R.context().close();

  // ---------------------------------------------------------------- G. Nouvelle version de la page
  const V = await nouvelle();
  await aller(V, '');
  await V.evaluate(() => { window.__avant = 1; });
  await sleep(500);
  const hx = (page) => page.evaluate(() => window.__avant === 1);
  // G1. même signature : pas de rechargement
  await V.evaluate(() => actualiser({ source: 'badge' }));
  await sleep(1500);
  ok(await hx(V), 'version identique : pas de rechargement');
  // G2. feuille ouverte (↻) : jamais de rechargement
  V.etag = 'B';
  await V.click('#mj-liste .mj-comp-h[data-k="fl1"]'); await sleep(200);
  await V.click('#mj-liste .mj-m[data-id="espn-401876372"]');
  await V.waitForSelector('#match-modal.open'); await sleep(500);
  await V.click('#match-modal .btn-actu'); await sleep(2000);
  ok(await hx(V) && await V.$eval('#match-modal', e => e.classList.contains('open')), 'nouvelle version + feuille ouverte : pas de rechargement automatique');
  await V.click('#match-modal .btn-close'); await sleep(300);
  // G3. aucune feuille : rechargement, même URL, une seule fois
  const url0 = V.url();
  const nav = V.waitForNavigation({ timeout: 15000 }).then(() => true, () => false);
  await V.evaluate(() => window.scrollTo(0, 0));   // la section « Matchs du jour » a pu faire défiler au clic précédent : le tirage ne part que du haut
  await geste(V, tirage(130));
  ok(await nav, 'nouvelle version, aucune feuille : la page se recharge');
  await V.waitForSelector('#mj-liste .mj-comp', { timeout: 40000 }); await sleep(900);
  ok(V.url() === url0, 'rechargement : même URL (' + V.url().replace(base, '') + ')');
  ok(!(await hx(V)), 'rechargement effectif (état de la page réinitialisé)');
  await V.evaluate(() => { window.__avant = 1; });
  await effacerToast(V);
  await geste(V, tirage(130));
  await attendreToast(V, 'À jour'); await sleep(2000);
  ok(await hx(V), 'ensuite : aucune nouvelle boucle de rechargement (signature de référence = la nouvelle)');
  // G4. signature qui rebascule tout de suite : pas de second rechargement avant 10 minutes
  V.etag = 'C';
  await effacerToast(V);
  const nav2 = V.waitForNavigation({ timeout: 6000 }).then(() => true, () => false);
  await geste(V, tirage(130));
  ok(!(await nav2) && await hx(V), 'second changement dans les 10 minutes : pas de rechargement (garde anti-boucle)');
  await V.context().close();

  // Cache HTTP (23/12/2026) : lecture normale sans paramètre (requête conditionnelle) ; après une actualisation demandée, paramètre `t` anti-cache, gardé après rechargement
  const C = await nouvelle();
  const json = [];
  C.on('request', r => { const u = new URL(r.url()); if (u.origin === new URL(base).origin && u.pathname.endsWith('.json')) json.push(u.searchParams.has('t')); });
  await aller(C, '');
  ok(json.length > 10 && !json.some(Boolean), `chargement normal : ${json.length} JSON, aucun avec ?t=`);
  json.length = 0; await effacerToast(C); await C.click('#last-updated-badge'); await attendreToast(C, 'À jour'); await sleep(500);
  ok(json.length > 5 && json.every(Boolean), `actualisation : ${json.length} JSON, tous avec ?t= (jamais une copie de cache)`);
  json.length = 0; await C.reload(); await C.waitForSelector('#mj-liste .mj-comp', { timeout: 40000 }); await sleep(900);
  ok(json.length > 10 && json.every(Boolean), 'page rechargée dans les 10 minutes : toujours ?t=');
  await C.context().close();

  ok(await debord(A) <= 0, 'Matchs : 0 débordement horizontal');
  ok(erreurs.length === 0, '0 erreur console' + (erreurs.length ? ' : ' + erreurs.slice(0, 5).join(' | ') : ''));
  await browser.close();
  console.log(echecs ? `\n${echecs} ÉCHEC(S)` : '\nTout est conforme.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
