// Essai Playwright (390 x 844, tactile) de la fiche de compétition à 5 onglets (11/12/2026) : Aperçu · Matchs · Classement · Statistiques · Historique.
// Usage : node tools/test_fiche_competition_ui.js http://localhost:8805 /tmp/caps_fiche [donnees/]
// Serveur : le dépôt + « donnees » (Pages de donnees-football, stats.json compris : plus aucune interception, 22/12/2026). Les contrôles lisent les
// données publiées (journée de l'équipe type, formation, notes) et ne figent AUCUN chiffre : l'essai reste vrai quand la saison avance.
const { chromium, devices } = require('playwright');
const fs = require('fs');

(async () => {
  const base = process.argv[2] || 'http://localhost:8805';
  const out = process.argv[3] || '/tmp/caps_fiche';
  const donnees = process.argv[4] || 'donnees/';
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const erreurs = [];
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  async function nouvelle() {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    await page.route(/espn\.com/, r => r.fulfill({ status: 404, body: '' }));
    // stats.json réellement servi : la règle d'affichage de l'Aperçu se vérifie sur LUI, jamais sur un chiffre figé
    page.stats = null;
    page.on('response', async (r) => { if (/\/stats\.json(\?|$)/.test(r.url()) && r.ok()) { try { page.stats = await r.json(); } catch (e) { /* illisible */ } } });
    return page;
  }
  const url = (q) => `${base}/index.html?donnees=${encodeURIComponent(donnees)}&${q}`;
  const debord = (p) => p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const onglets = (p) => p.$$eval('#comp-tabs .subtab-btn', bs => bs.map(b => b.dataset.cp));
  const actif = (p) => p.$eval('#comp-tabs .subtab-btn.active', b => b.dataset.cp).catch(() => null);
  const apercuAttendu = (p) => !!(p.stats && ((p.stats.equipes_type || []).length || (p.stats.classements || []).some(c => c.cle === 'note')));
  const cap = async (p, n) => p.screenshot({ path: `${out}/${n}.png` });
  async function ouvrir(page, q) { await page.goto(url(q)); await page.waitForSelector('#comp-tabs .subtab-btn.active', { timeout: 20000 }); await page.waitForLoadState('networkidle', { timeout: 10000 }).catch(() => {}); await sleep(300); }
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
  await p.waitForSelector('#et-sec .et-note', { timeout: 15000 });
  let t = await p.$eval('#et-sec', e => e.innerText);
  const jEt = Number(/Journée (\d+)/.exec(await p.$eval('#et-lib', e => e.innerText))[1]);
  const metaEt = await p.$eval('.et-meta', e => e.innerText);
  ok(jEt >= 1 && /\d-\d(-\d)+/.test(metaEt) && /\d,\d/.test(metaEt), '[fl1] équipe type d\'une journée terminée : J' + jEt + ', formation et moyenne : ' + metaEt.replace(/\s+/g, ' '));
  const noms = await p.$$eval('#et-sec .et-nom', n => n.map(x => x.textContent.trim()));
  ok(noms.length === 11 && noms.every(n => n.length > 1), '[fl1] 11 joueurs nommés : ' + noms.join(', '));
  const notes = await p.$$eval('#et-sec .et-note', n => n.map(x => x.textContent.trim()));
  ok(notes.length === 11 && notes.every(n => /^\d,\d$/.test(n) && parseFloat(n.replace(',', '.')) >= 5 && parseFloat(n.replace(',', '.')) <= 10), '[fl1] 11 notes lisibles (5 à 10) : ' + notes.join(' '));
  const gk = await p.$$eval('#et-sec .et-row', rs => rs.map(r => r.getBoundingClientRect().top));
  ok(gk.length >= 4 && gk[0] > gk[gk.length - 1], '[fl1] gardien en bas (rangée 1 sous la dernière rangée)');
  await cap(p, '01-fl1-apercu');
  await p.click('.et-fl[aria-label="Journée précédente"]'); await sleep(400);
  await p.waitForFunction((j) => { const m = /Journée (\d+)/.exec(document.getElementById('et-lib').innerText); return m && Number(m[1]) < j; }, jEt, { timeout: 5000 }).catch(() => {});
  const jPrec = Number(/Journée (\d+)/.exec(await p.$eval('#et-lib', e => e.innerText))[1]);
  ok(jPrec < jEt && /\d-\d(-\d)+/.test(await p.$eval('.et-meta', e => e.innerText)), '[fl1] ‹ -> journée précédente (J' + jEt + ' -> J' + jPrec + ') avec sa formation');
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
  ok(/\d,\d{2}/.test(t) && /\s%/.test(t), '[fl1] valeurs formatées (virgule, %)');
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

  // ---- liens des joueurs (26/12/2026) : le nom ET la photo ouvrent la fiche du joueur, jamais l'effectif du club (club en coupe d'Europe compris) ----
  const fermerTout = async (p) => { for (let i = 0; i < 3 && await p.$('#player-modal.open, #club-modal.open'); i++) { await p.keyboard.press('Escape'); await sleep(350); } };
  async function verifierLiens(p, k, zone, n) {
    const L = await p.$$(zone), rates = [];
    let vus = 0;
    for (const l of L.slice(0, n)) {
      const nom = await l.$('.nm .club-link'), photo = await l.$('.av-lien');
      if (!nom || !photo) { rates.push('sans lien : ' + (await l.innerText()).replace(/\s+/g, ' ')); continue; }
      const attendu = (await nom.innerText()).trim();
      for (const [quoi, b] of [['nom', nom], ['photo', photo]]) {
        await b.scrollIntoViewIfNeeded(); await b.click();
        await p.waitForSelector('#player-modal.open, #club-modal.open', { timeout: 8000 }).catch(() => {});
        const lu = await p.$('#player-modal.open') ? (await p.$eval('#player-head .ps-name', e => e.innerText)).trim() : '';
        const mot = attendu.split(' ').pop();
        if (!lu.includes(mot) || await p.$('#club-modal.open')) rates.push(`${attendu} (${quoi}) -> ${lu || 'pas de fiche joueur'}`);
        vus++; await fermerTout(p);
      }
    }
    ok(vus > 0 && !rates.length, `[${k}] ${vus} liens de joueurs (nom et photo) -> fiche du joueur` + (rates.length ? ' ; ratés : ' + rates.join(' | ') : ''));
  }
  for (const k of ['pl', 'ucl']) {
    p = await nouvelle(); await ouvrir(p, 'c=' + k);
    await verifierLiens(p, k + ' aperçu', '#cp-apercu .ap-jr', 6);
    await p.click('#comp-tabs [data-cp=stats]'); await sleep(500);
    await verifierLiens(p, k + ' statistiques', '#cp-stats .cs-card:first-of-type > .cs-l', 5);
    // joueur absent de tout effectif publié : fiche réduite d'après stats.json, pas l'effectif
    const cid = await p.evaluate((k) => {
      const S = ficheEtat.S, id = Object.keys(S.joueurs)[0], x = S.joueurs[id];
      S.joueurs['absent-1'] = { ...x, ids: undefined }; ouvrirJoueurStat(k, x.club, 'absent-1'); return x.nom;
    }, k);
    await p.waitForSelector('#player-modal.open', { timeout: 8000 }).catch(() => {});
    ok(await p.$('#player-modal.open') !== null && await p.$('#club-modal.open') === null && (await p.$eval('#player-head', e => e.innerText)).includes(cid), `[${k}] joueur absent des effectifs -> fiche réduite (${cid})`);
    await cap(p, `21-${k}-fiche-reduite`);
    await p.close();
  }

  // ---- fl2 et cdf : la règle d'affichage de l'Aperçu (équipe type OU catégorie « note » dans stats.json) se vérifie sur le fichier servi ----
  // (avant l'enrichissement FotMob, fl2 et cdf étaient en flux réduit sans Aperçu ; aujourd'hui l'Aperçu existe dès que le fichier le permet)
  for (const k of ['fl2', 'cdf']) {
    p = await nouvelle(); await ouvrir(p, 'c=' + k);
    const o = await onglets(p), attendu = apercuAttendu(p);
    ok(p.stats !== null || !o.includes('stats'), `[${k}] stats.json lu : ${p.stats ? (p.stats.equipes_type || []).length + ' équipe(s) type, ' + (p.stats.classements || []).length + ' classements' : 'absent'}`);
    ok(o.includes('apercu') === attendu, `[${k}] Aperçu ${attendu ? 'présent' : 'absent'} d'après stats.json : ` + o.join(', '));
    ok(o.includes('matchs') && await actif(p) === (attendu ? 'apercu' : 'matchs'), `[${k}] onglet par défaut = ${attendu ? 'Aperçu' : 'Matchs'}`);
    if (k === 'cdf') ok(!o.includes('classement'), '[cdf] pas de Classement (élimination directe)');
    await cap(p, k === 'fl2' ? '15-fl2' : '17-cdf');
    ok(await debord(p) === 0, `[${k}] 0 débordement horizontal`);
    await p.close();
  }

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
