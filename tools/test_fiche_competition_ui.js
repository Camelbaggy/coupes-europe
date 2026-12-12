// Essai Playwright (390 x 844, tactile) de la fiche de compétition à 5 onglets (11/12/2026) : Aperçu · Matchs · Classement · Statistiques · Historique.
// Usage : node tools/test_fiche_competition_ui.js http://localhost:8805 /tmp/caps_fiche [stats_reels] [donnees/]
// Serveur : python tools/serveur_essai.py 8805 [cache]. Les stats.json (pas encore publiés partout) et le palmarès des coupes d'Europe sont servis par
// INTERCEPTION depuis le dossier `stats_reels` (fl1.json, ucl.json, fl2 = absent, cdf_2026-27.json, tdc_2026.json, ldn_2027.json, palmares/palmares_c1.json).
const { chromium, devices } = require('playwright');
const fs = require('fs');

(async () => {
  const base = process.argv[2] || 'http://localhost:8805';
  const out = process.argv[3] || '/tmp/caps_fiche';
  const reels = process.argv[4] || '/tmp/claude-0/s/902189128475/scratchpad/stats_reels';
  const donnees = process.argv[5] || 'donnees/';
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const erreurs = [];
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const lire = (f) => fs.existsSync(`${reels}/${f}`) ? fs.readFileSync(`${reels}/${f}`, 'utf8') : null;
  const SERVIS = [
    [/clubs\/competitions\/ucl\.json/, 'ucl.json'], [/clubs\/competitions\/uel\.json/, 'uel.json'], [/clubs\/competitions\/uecl\.json/, 'uecl.json'],
    [/championnats\/fl1\/[^/]+\/stats\.json/, 'fl1.json'], [/championnats\/pl\/[^/]+\/stats\.json/, 'pl.json'],
    [/coupes\/cdf\/[^/]+\/stats\.json/, 'cdf_2026-27.json'], [/coupes\/tdc\/[^/]+\/stats\.json/, 'tdc_2026.json'],
    [/internationales\/ldn\/[^/]+\/stats\.json/, 'ldn_2027.json'], [/clubs\/historique\/palmares_c1\.json/, 'palmares/palmares_c1.json'],
  ];
  async function nouvelle() {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    await page.route(/espn\.com/, r => r.fulfill({ status: 404, body: '' }));
    await page.route(/\.json(\?|$)/, r => {
      const u = r.request().url();
      for (const [re, f] of SERVIS) if (re.test(u)) { const c = lire(f); return c ? r.fulfill({ contentType: 'application/json', body: c }) : r.fulfill({ status: 404, body: '' }); }
      return r.continue();
    });
    return page;
  }
  const url = (q) => `${base}/index.html?donnees=${encodeURIComponent(donnees)}&${q}`;
  const debord = (p) => p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const onglets = (p) => p.$$eval('#comp-tabs .subtab-btn', bs => bs.map(b => b.dataset.cp));
  const actif = (p) => p.$eval('#comp-tabs .subtab-btn.active', b => b.dataset.cp).catch(() => null);
  const cap = async (p, n) => p.screenshot({ path: `${out}/${n}.png` });
  async function ouvrir(page, q) { await page.goto(url(q)); await page.waitForSelector('#comp-tabs .subtab-btn', { timeout: 20000 }); await sleep(900); }
  async function glisser(page, dx) {   // vrais TouchEvent dans la zone de la feuille
    await page.evaluate((dx) => {
      const z = document.getElementById('comp-body'), r = z.getBoundingClientRect(), y = r.top + 300, x0 = dx < 0 ? r.right - 40 : r.left + 40;
      const t = (x) => new Touch({ identifier: 1, target: z, clientX: x, clientY: y });
      const ev = (type, x, l) => z.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: l ? [t(x)] : [], targetTouches: l ? [t(x)] : [], changedTouches: [t(x)] }));
      ev('touchstart', x0, true); ev('touchmove', x0 + dx / 2, true); ev('touchmove', x0 + dx, true); ev('touchend', x0 + dx, false);
    }, dx);
    await sleep(500);
  }

  // ---- fl1 ----
  let p = await nouvelle();
  await ouvrir(p, 'c=fl1');
  ok(JSON.stringify(await onglets(p)) === JSON.stringify(['apercu', 'matchs', 'classement', 'stats', 'histo']), '[fl1] 5 onglets : ' + (await onglets(p)).join(', '));
  ok(await actif(p) === 'apercu', '[fl1] onglet par défaut = Aperçu');
  let t = await p.$eval('#et-sec', e => e.innerText);
  ok(/Journée 13/.test(t) && /4-3-3/.test(t) && /8,59/.test(t), '[fl1] équipe type J13 : 4-3-3, moyenne 8,59');
  ok(/Kocik/.test(t) && /Lepaul/.test(t), '[fl1] joueurs Kocik et Lepaul présents');
  const notes = await p.$$eval('#et-sec .et-note', n => n.map(x => x.textContent.trim()));
  ok(notes.length === 11 && notes.includes('8,7') && notes.includes('9,3'), '[fl1] 11 joueurs, notes 8,7 et 9,3 : ' + notes.join(' '));
  const gk = await p.$$eval('#et-sec .et-row', rs => rs.map(r => r.getBoundingClientRect().top));
  ok(gk.length === 4 && gk[0] > gk[3], '[fl1] gardien en bas (rangée 1 sous la rangée 4)');
  await cap(p, '01-fl1-apercu');
  await p.click('.et-fl[aria-label="Journée précédente"]'); await sleep(400);
  ok(/Journée 12/.test(await p.$eval('#et-lib', e => e.innerText)) && /4-2-4/.test(await p.$eval('.et-meta', e => e.innerText)), '[fl1] ‹ -> Journée 12 (4-2-4)');
  await p.click('#et-lib'); await sleep(400);
  ok(await p.$('#tour-modal.open') !== null, '[fl1] le libellé ouvre la liste des journées');
  await cap(p, '02-fl1-liste-journees');
  const opts = await p.$$('#tour-modal [role=option]');
  ok(opts.length >= 2, '[fl1] liste : ' + opts.length + ' journées avec équipe type');
  await opts[0].click(); await sleep(500);
  await p.screenshot({ path: `${out}/03-fl1-equipe-type-choisie.png` });
  ok(await p.$eval('#et-sec', e => !!e), '[fl1] équipe type toujours affichée après le choix');
  ok(await p.$$eval('.cs-card', c => c.length) === 3, '[fl1] 3 cartes de statistiques individuelles');
  t = await p.$eval('#cp-apercu', e => e.innerText);
  ok(/Meilleures notes/.test(t) && /Meilleurs buteurs/.test(t) && /Passes décisives/.test(t), '[fl1] résumé : notes / buteurs / passes');
  ok(/Prochains matchs/i.test(t), '[fl1] Prochains matchs présent');
  ok(await p.$$eval('#cp-apercu .pm-liste .pm-ligne, #cp-apercu .pm-liste > *', l => l.length) > 0, '[fl1] lignes de prochains matchs');
  await p.evaluate(() => document.getElementById('comp-body').scrollTo(0, 99999)); await sleep(200);
  await cap(p, '04-fl1-apercu-bas');
  // Voir plus des stats -> onglet Statistiques
  await p.click('#cp-apercu .cs-card .cs-tous'); await sleep(500);
  ok(await actif(p) === 'stats', '[fl1] « Tous » -> onglet Statistiques');
  ok(/onglet=stats/.test(p.url()), '[fl1] URL ?onglet=stats : ' + p.url().replace(/.*\?/, ''));
  await cap(p, '05-fl1-stats-note');
  // Matchs
  await p.click('#comp-tabs [data-cp=matchs]'); await sleep(1200);
  ok(await actif(p) === 'matchs', '[fl1] onglet Matchs');
  const sect = await p.$$eval('#mt-liste .mt-s', s => s.map(x => ({ o: x.querySelector('.mj-comp-h').getAttribute('aria-expanded'), t: x.querySelector('b').textContent })));
  const ouverts = sect.filter(s => s.o === 'true');
  ok(sect.length > 3 && ouverts.length === 1, `[fl1] ${sect.length} sections, ${ouverts.length} dépliée(s) : ${ouverts.map(o => o.t)}`);
  const ids = sect.map(s => s.t);
  ok(ids.indexOf(ouverts[0] && ouverts[0].t) > 0 && /Journée/.test(ids[0]), '[fl1] ordre chronologique : ' + ids.slice(0, 3).join(' / ') + ' …');
  await cap(p, '06-fl1-matchs');
  await p.evaluate(() => document.getElementById('comp-body').scrollTo(0, 0)); await sleep(500);
  ok(await p.$eval('#mt-flot', b => !b.hidden), '[fl1] bouton flottant visible quand la journée en cours est hors écran : ' + await p.$eval('#mt-flot', b => b.textContent));
  await cap(p, '07-fl1-bouton-flottant');
  await p.click('#mt-flot'); await sleep(900);
  ok(await p.$eval('#mt-flot', b => b.hidden), '[fl1] le bouton disparaît une fois revenu à la journée en cours');
  // un match s'ouvre
  let ligne = null;
  for (let i = 0; i < 37 && !ligne; i++) {   // ouvre les sections une à une jusqu'à trouver un match joué dont le fichier est servi
    await p.evaluate((i) => { const b = document.querySelector(`#mt-s-${i} .mj-comp-h`); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); }, i);
    await sleep(350);
    ligne = await p.$('#mt-liste .mj-m[data-t=fichier]');
  }
  if (ligne) { await ligne.scrollIntoViewIfNeeded(); await ligne.click(); await sleep(1200); ok(await p.$('#match-modal.open') !== null, '[fl1] toucher un match ouvre sa fiche'); await p.keyboard.press('Escape'); await sleep(400); }
  else ok(false, '[fl1] aucune ligne de match cliquable');
  // Classement
  await p.click('#comp-tabs [data-cp=classement]'); await sleep(500);
  ok(await p.$('#cp-classement #standings-table, #cp-classement table') !== null, '[fl1] Classement : tableau');
  await cap(p, '08-fl1-classement');
  // Stats
  await p.click('#comp-tabs [data-cp=stats]'); await sleep(500);
  const cartes = await p.$$eval('#cp-stats .cs-card', c => c.length);
  ok(cartes >= 15, '[fl1] Statistiques : ' + cartes + ' catégories');
  t = await p.$eval('#cp-stats', e => e.innerText);
  ok(/Joueurs/.test(t) && /Équipes/.test(t), '[fl1] sous-titres Joueurs / Équipes');
  ok(await p.$$eval('#cp-stats .cs-card:first-of-type > .cs-l', l => l.length) === 5, '[fl1] top 5 visible');
  await p.click('#cp-stats .cs-card .pm-plus'); await sleep(300);
  ok(await p.$$eval('#cp-stats .cs-card:first-of-type .cs-l', l => l.length) === 20, '[fl1] « Voir les 20 » -> 20 lignes');
  ok(/\d,\d{2}/.test(t) && / %/.test(t), '[fl1] valeurs formatées (virgule, %)');
  await cap(p, '09-fl1-stats');
  await p.evaluate(() => document.getElementById('cp-stats').querySelectorAll('.cs-grp')[1].scrollIntoView()); await sleep(300);
  await cap(p, '10-fl1-stats-equipes');
  // Historique
  await p.click('#comp-tabs [data-cp=histo]'); await sleep(1500);
  t = await p.$eval('#cp-histo', e => e.innerText);
  ok(await actif(p) === 'histo' && /Général/.test(t), '[fl1] Historique : entrée Général');
  ok(/Paris|Marseille|Saint-Étienne|Monaco|Lyon/.test(t), '[fl1] champions de Ligue 1 listés');
  await cap(p, '11-fl1-historique-general');
  // glissement
  await glisser(p, 200); ok(await actif(p) === 'stats', '[fl1] glisser vers la droite : Historique -> Statistiques');
  await glisser(p, 200); ok(await actif(p) === 'classement', '[fl1] glisser : -> Classement');
  await glisser(p, -200); ok(await actif(p) === 'stats', '[fl1] glisser vers la gauche : -> Statistiques');
  ok(await debord(p) === 0, '[fl1] 0 débordement horizontal');
  // ancien lien ?vue=histo
  await p.close();
  p = await nouvelle(); await ouvrir(p, 'c=fl1&vue=histo');
  ok(await actif(p) === 'histo', '[fl1] ancien ?vue=histo -> onglet Historique');
  await p.close();
  p = await nouvelle(); await ouvrir(p, 'c=fl1&onglet=matchs');
  ok(await actif(p) === 'matchs', '[fl1] ?onglet=matchs respecté');
  await p.close();

  // ---- ucl ----
  p = await nouvelle(); await ouvrir(p, 'c=ucl');
  ok((await onglets(p)).includes('apercu') && await actif(p) === 'apercu', '[ucl] Aperçu par défaut : ' + (await onglets(p)).join(', '));
  ok(await p.$('#et-sec .et-j') !== null, '[ucl] équipe type affichée : ' + (await p.$eval('.et-meta', e => e.innerText)));
  ok(await p.$('#et-sec .et-nom img.logo-club') !== null, '[ucl] écussons UEFA');
  await cap(p, '12-ucl-apercu');
  await p.click('#comp-tabs [data-cp=matchs]'); await sleep(1500);
  await cap(p, '13-ucl-matchs');
  await p.click('#comp-tabs [data-cp=histo]'); await sleep(1500);
  t = await p.$eval('#cp-histo', e => e.innerText);
  ok(/Général/.test(t) && /Real Madrid/.test(t), '[ucl] Historique Général avec le palmarès C1 (Real Madrid)');
  await cap(p, '14-ucl-historique-general');
  ok(await debord(p) === 0, '[ucl] 0 débordement horizontal');
  await p.close();

  // ---- fl2 : pas de stats.json -> pas d'Aperçu ni de Statistiques ----
  p = await nouvelle(); await ouvrir(p, 'c=fl2');
  let o = await onglets(p);
  ok(!o.includes('apercu') && o.includes('matchs'), '[fl2] sans Aperçu (flux réduit : pas de note ni d\'équipe type) : ' + o.join(', '));
  ok(await actif(p) === 'matchs', '[fl2] onglet par défaut = Matchs');
  await cap(p, '15-fl2');
  await p.close();

  // ---- cdf : stats.json sans note ni équipe type ----
  p = await nouvelle(); await ouvrir(p, 'c=cdf');
  o = await onglets(p);
  ok(!o.includes('apercu') && o.includes('matchs') && await actif(p) === 'matchs', '[cdf] sans Aperçu : ' + o.join(', '));
  ok(!o.includes('classement'), '[cdf] pas de Classement (élimination directe)');
  if (o.includes('stats')) { await p.click('#comp-tabs [data-cp=stats]'); await sleep(400); await cap(p, '16-cdf-stats'); }
  await cap(p, '17-cdf-matchs');
  ok(await debord(p) === 0, '[cdf] 0 débordement horizontal');
  await p.close();

  // ---- ldn ----
  p = await nouvelle(); await ouvrir(p, 'c=ldn');
  o = await onglets(p);
  ok(o.includes('matchs'), '[ldn] onglets : ' + o.join(', '));
  await cap(p, '18-ldn');
  if (o.includes('classement')) { await p.click('#comp-tabs [data-cp=classement]'); await sleep(500); await cap(p, '19-ldn-classement'); }
  if (o.includes('histo')) { await p.click('#comp-tabs [data-cp=histo]'); await sleep(1500); await cap(p, '20-ldn-historique'); }
  ok(await debord(p) === 0, '[ldn] 0 débordement horizontal');
  await p.close();

  ok(erreurs.length === 0, '0 erreur console (hors 404)' + (erreurs.length ? ' : ' + [...new Set(erreurs)].slice(0, 6).join(' | ') : ''));
  await browser.close();
  console.log(echecs ? `${echecs} échec(s)` : 'Tout est OK');
  process.exit(echecs ? 1 : 0);
})();
