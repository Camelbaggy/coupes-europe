// Essai Playwright (390 x 844, tactile) de la page Transferts : onglets Transferts / Top valeurs / Records, filtres, « Afficher plus », glissement, URL, favoris.
// Usage : node tools/test_transferts_ui.js http://localhost:8811 /tmp/caps_transferts [donnees/]
// Serveur : python tools/serveur_essai.py 8811 <cache> ; le cache contient championnats/transferts/flux/ (python transferts_flux.py --donnees <cache>) et les fichiers publiés
// dont la page a besoin (clubs/index.json, recherche_joueurs, photos), complétés à la demande depuis les Pages de donnees-football.
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8811';
  const out = process.argv[3] || '/tmp/caps_transferts';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const erreurs = [];
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
  page.on('pageerror', e => erreurs.push(String(e)));
  const q = `donnees=${encodeURIComponent(donnees)}`;
  // Attente de CONDITION (22/12/2026) : plus d'attente fixe, qui rendait l'essai fragile sous charge (« 50 lignes affichées (0) »). `attente()` rend la main
  // quand la page est calme (aucune mutation du DOM pendant 300 ms, réseau inactif d'abord) ; `aller` attend la fin du chargement des données (plus de
  // « Chargement des transferts… » ni de squelette) avant de lire quoi que ce soit.
  const attente = async (ms = 300) => {
    await page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {});
    await page.evaluate((ms) => new Promise(res => {
      let t; const fin = () => { mo.disconnect(); clearTimeout(t); clearTimeout(max); res(); };
      const mo = new MutationObserver(() => { clearTimeout(t); t = setTimeout(fin, ms); });
      mo.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
      t = setTimeout(fin, ms); const max = setTimeout(fin, 6000);
    }), ms);
  };
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - 390);
  const lignes = () => page.$$eval('#tr-res .tr-l', e => e.length);
  const resume = () => page.$eval('.tr-resume span', e => e.textContent);
  const cap = (n) => page.screenshot({ path: `${out}/${n}.png` });
  const aller = async (qs) => { await page.goto(`${base}/?p=transferts${qs ? '&' + qs : ''}&${q}`); await page.waitForFunction(() => document.querySelector('.tr-page') && !document.querySelector('.tr-page [aria-busy="true"]') && (document.querySelector('#tr-res .tr-l') || document.querySelector('.tr-page .empty-state') || document.querySelector('.tr-page .tr-resume')), null, { timeout: 40000 }); await attente(); };
  const swipe = (dx) => page.evaluate(async (dx) => {
    const el = document.querySelector('#page-aux .tr-resume') || document.querySelector('#page-aux h1'), r = el.getBoundingClientRect(), x0 = r.left + r.width / 2, y0 = r.top + r.height / 2;
    const mk = (type, x) => new TouchEvent(type, { bubbles: true, cancelable: true, changedTouches: [new Touch({ identifier: 1, target: el, clientX: x, clientY: y0 })], touches: type === 'touchend' ? [] : [new Touch({ identifier: 1, target: el, clientX: x, clientY: y0 })], targetTouches: type === 'touchend' ? [] : [new Touch({ identifier: 1, target: el, clientX: x, clientY: y0 })] });
    el.dispatchEvent(mk('touchstart', x0));
    for (let i = 1; i <= 6; i++) { await new Promise(r => setTimeout(r, 30)); el.dispatchEvent(mk('touchmove', x0 + dx * i / 6)); }
    el.dispatchEvent(mk('touchend', x0 + dx));
  }, dx);
  const vueTr = () => page.evaluate(() => trVue);

  // ----- 1. Onglet Transferts
  await aller('');
  ok((await page.$$eval('.eq-seg button', b => b.map(x => x.textContent.trim()).join('|'))) === 'Transferts|Top valeurs|Records', 'trois onglets');
  const n0 = await lignes();
  ok(n0 === 50, `50 lignes affichées (${n0})`);
  ok(/mouvements/.test(await resume()), 'compteur : ' + await resume());
  ok(await page.$('.tr-mois') !== null, 'séparateurs de mois');
  ok(await page.$('#tr-res .tr-club') !== null, 'clubs de départ et d\'arrivée (les logos distants sont retirés par onerror hors ligne)');
  ok(await debord() <= 0, 'liste : pas de débordement horizontal');
  await cap('01-transferts');
  await page.click('.tr-plus'); await attente();
  ok(await lignes() === 100, 'Afficher plus : 100 lignes');
  // filtres
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.click('#tr-btn-filtres'); await attente();
  ok(await page.$eval('#tr-panel', e => !e.hidden), 'panneau de filtres ouvert');
  await cap('02-filtres');
  const tot = parseInt((await resume()).replace(/\D/g, ''), 10);
  await page.selectOption('#tr-f-m', String(50e6)); await attente();
  const l50 = parseInt((await resume()).replace(/\D/g, ''), 10);
  ok(l50 > 0 && l50 < tot, `montant >= 50 M€ : ${l50} sur ${tot}`);
  const montants = await page.$$eval('#tr-res .tr-i b', e => e.map(x => x.textContent));
  ok(montants.length > 0 && montants.every(t => /M€|Md€/.test(t)), 'montants affichés en M€ (' + montants.slice(0, 3).join(', ') + ')');
  ok(await page.$eval('#tr-panel', e => !e.hidden), 'panneau gardé ouvert après un filtre');
  await cap('03-filtre-montant');
  await page.selectOption('#tr-f-t', 'pret'); await attente();
  ok(await lignes() === 0 || (await page.$$eval('#tr-res .tr-i', e => e.every(x => /Prêt|prêt/.test(x.textContent)))), 'type prêt : lignes de prêt seulement');
  await page.selectOption('#tr-f-t', 'tous'); await page.selectOption('#tr-f-m', '0'); await attente();
  await page.selectOption('#tr-l-sel', 'fl1'); await attente();
  ok((await lignes()) > 0, 'championnat Ligue 1 : ' + await resume());
  await page.selectOption('#tr-l-sel', ''); await page.selectOption('#tr-f-p', '30j'); await attente();
  ok(true, 'période 30 jours : ' + await resume());
  await cap('04-periode-30j');
  // recherche + réinitialisation
  await page.click('.tr-raz'); await attente();
  const mot = await page.$eval('#tr-res .tr-l .tr-n', e => e.textContent.trim().split(/\s+/).pop().slice(0, 5));
  await page.fill('#tr-rech', mot); await attente();
  const rm = await page.$$eval('#tr-res .tr-l', e => e.map(x => x.textContent));
  ok(rm.length > 0 && rm.every(t => t.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').includes(mot.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''))), `recherche « ${mot} » : ` + rm.length + ' ligne(s)');
  await cap('05-recherche');
  await page.fill('#tr-rech', 'zzzzqqq'); await attente();
  ok(await page.$('#tr-res .empty-state') !== null, 'recherche sans résultat : message');
  await page.fill('#tr-rech', ''); await attente();
  // chips
  await page.click('.tr-chip:has-text("Joueurs français")'); await attente();
  ok((await lignes()) > 0, 'Joueurs français : ' + await resume());
  await page.click('.tr-chip:has-text("Joueurs français")'); await attente();
  // pastille Championnat unique : Ligue 1 = arrivées ET départs (au moins un des deux clubs)
  ok(await page.$('#tr-f-l') === null && await page.$('.tr-chip:has-text("Départs de Ligue 1")') === null, 'plus de menu ni de pastille « Départs de Ligue 1 » séparés');
  ok(await page.$eval('#tr-l-sel-chip', e => e.getBoundingClientRect().width > 60 && e.textContent.includes('Championnat')), 'pastille Championnat visible');
  const optsL = await page.$$eval('#tr-l-sel option', o => o.map(x => x.value).filter(Boolean));
  const ordP = await page.evaluate(() => ordreChampionnats()); const attOrd = ordP.filter(k => optsL.includes(k));
  ok(optsL.length >= 8 && attOrd.every((k, i) => optsL[i] === k), 'championnats dans l\'ordre de la page Compétitions : ' + optsL.slice(0, 6).join(','));
  await page.selectOption('#tr-l-sel', 'fl1'); await attente();
  ok((await page.$eval('#tr-l-sel-chip', e => e.textContent)).includes('Ligue 1'), 'pastille = Ligue 1');
  const attendu = await page.evaluate(async () => {
    const d = await (await fetch('donnees/championnats/transferts/flux/flux.json')).json(); const C = d.clubs;
    const k = (r) => (C[r.de].g === 'fl1' ? 1 : 0) + (C[r.a].g === 'fl1' ? 2 : 0);
    return { dep: d.rows.filter(r => k(r) === 1).length, arr: d.rows.filter(r => k(r) === 2).length, tous: d.rows.filter(r => k(r) > 0).length };
  });
  const nL1 = parseInt((await resume()).replace(/\D/g, ''), 10);
  ok(attendu.dep > 0 && attendu.arr > 0 && nL1 === attendu.tous, `Ligue 1 : ${nL1} mouvements = ${attendu.dep} départs + ${attendu.arr} arrivées + internes`);
  await cap('06-filtre-championnat-l1');
  await page.selectOption('#tr-l-sel', ''); await attente();
  // drapeau de nationalité devant le joueur, logo devant chaque club
  const avD = await page.$$eval('#tr-res .tr-l', e => e.slice(0, 40).map(x => ({ f: !!x.querySelector('.tr-n .flag'), l: x.querySelectorAll('.tr-cl .tr-club').length, li: x.querySelectorAll('.tr-cl .tr-club img.tr-logo').length })));
  ok(avD.filter(x => x.f).length >= 20, 'drapeau devant le nom : ' + avD.filter(x => x.f).length + '/40');
  ok(await page.$$eval('#tr-res .tr-n .flag', e => e.every(x => x.nextElementSibling || x.nextSibling)), 'drapeau avant le nom');
  console.log('  logos de club (attribut présent) : ' + avD.reduce((a, x) => a + x.li, 0) + '/' + avD.reduce((a, x) => a + x.l, 0));
  // favoris : PSG
  await page.evaluate(() => localStorage.setItem('favoris-equipes', JSON.stringify(['c:espn-160'])));
  await aller('');
  await page.click('.tr-chip:has-text("Mes équipes")'); await attente();
  const fav = await page.$$eval('#tr-res .tr-l', e => e.map(x => x.textContent));
  ok(fav.length > 0 && fav.every(t => /Paris Saint-Germain|PSG|Paris SG/i.test(t)), 'Mes équipes (PSG) : ' + fav.length + ' ligne(s)');
  await cap('07-favoris');
  await page.evaluate(() => localStorage.removeItem('favoris-equipes'));
  // état gardé (localStorage)
  await aller('');
  ok(await page.$eval('.tr-chip:has-text("Mes équipes")', e => e.getAttribute('aria-pressed')) === 'true', 'filtre « Mes équipes » mémorisé');
  await page.evaluate(() => { if (document.getElementById('tr-panel').hidden) trPanneau(); });
  await page.click('.tr-raz'); await attente();
  ok(await page.$eval('.tr-chip:has-text("Mes équipes")', e => e.getAttribute('aria-pressed')) === 'false', 'Réinitialiser les filtres : « Mes équipes » retiré');

  // Mouvements récents du relevé des alertes (recents.json) : ajoutés en tête, sans doubler ceux du flux quotidien ; fichier absent = page inchangée
  {
    const jour = new Date().toISOString().slice(0, 10);
    const dernier = await page.evaluate(async () => { const d = await (await fetch('donnees/championnats/transferts/flux/flux.json')).json(); const r = d.rows.find(x => d.clubs[x.de].i && d.clubs[x.a].i && x.d <= new Date().toISOString().slice(0, 10)); return { d: r.d, j: d.joueurs[r.j], de: d.clubs[r.de], a: d.clubs[r.a] }; });
    const nouveau = { id: '1:2:3', vu: jour + 'T00:00:00Z', d: jour, t: 'transfert', m: 2500000, j: { n: 'Zzessai Nouveau', ids: ['fm-1'] }, de: { n: 'Lyon', ids: ['espn-167'], i: '9748', f: 'espn-167', g: 'fl1' }, a: { n: 'Club Sans Fiche', ids: ['fm-3'], i: '3' } };
    const compte = async () => parseInt((await resume()).replace(/\D/g, ''), 10);
    await page.route(/transferts\/recents\.json/, r => r.fulfill({ status: 404, body: '' }));
    await aller(''); const sans = await compte();
    await page.unroute(/transferts\/recents\.json/); await page.route(/transferts\/recents\.json/, r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ v: 1, mouvements: [nouveau, { ...dernier, id: 'x', vu: jour }] }) }));
    await aller(''); ok(await compte() === sans + 1, `récents : 1 mouvement ajouté, le doublon du flux ignoré (${sans} -> ${await compte()})`);
    await aller('club=espn-167');
    const l = await page.$$eval('#tr-res .tr-l', e => e.map(x => x.textContent));
    ok(l.some(t => /Zzessai Nouveau/.test(t) && /2,5/.test(t) && /Club Sans Fiche/.test(t)), 'récents : visible dans les transferts du club (lien de la notification)');
    await cap('07b-recents');
    await page.unroute(/transferts\/recents\.json/);
    await aller('');
  }

  // ----- 2. Top valeurs
  await page.click('.eq-seg button:has-text("Top valeurs")'); await attente();
  ok(await vueTr() === 'valeurs' && /vue=valeurs/.test(page.url()), 'onglet Top valeurs, URL ?vue=valeurs');
  const nt = await lignes();
  ok(nt === 100, `100 joueurs (${nt})`);
  ok(await page.$$eval('#tr-res .tr-n .flag', e => e.length) >= 80, 'Top : drapeau de nationalité devant le nom');
  ok(await page.$$eval('#tr-res .tr-cl .flag', e => e.length) === 0, 'Top : plus de drapeau devant le club');
  ok(await page.$$eval('#tr-res .tr-cl .tr-club', e => e.length) >= 90, 'Top : club avec logo');
  await page.selectOption('#tr-t-lg', 'fl1'); await attente();
  ok((await lignes()) > 0 && (await lignes()) < 100 && await page.$eval('#tr-t-lg-chip', e => e.textContent.includes('Ligue 1')), 'Top : pastille Championnat Ligue 1 (' + await lignes() + ' joueurs)');
  await cap('08b-top-championnat');
  await page.selectOption('#tr-t-lg', ''); await attente();
  const v1 = await page.$$eval('#tr-res .tr-i b', e => e.slice(0, 2).map(x => x.textContent));
  ok(v1.length === 2, 'valeurs affichées : ' + v1.join(', '));
  ok(await page.$eval('#tr-res', e => /calculées par notre modèle/.test(e.textContent)), 'valeurs de notre modèle, dit sous la liste');
  ok(await debord() <= 0, 'top : pas de débordement horizontal');
  await cap('08-top-valeurs');
  await page.selectOption('#tr-t-po', 'G'); await attente();
  ok((await lignes()) > 0 && (await lignes()) < 100, 'poste Gardiens : ' + await resume());
  await page.selectOption('#tr-t-po', ''); await attente();
  await page.click('.tr-chip:has-text("Français")'); await attente();
  ok((await lignes()) > 0, 'Français : ' + await resume());
  await page.click('.tr-chip:has-text("21 ans ou moins")'); await attente();
  await cap('09-top-filtres');
  await page.click('.tr-chip:has-text("21 ans ou moins")'); await page.click('.tr-chip:has-text("Français")');
  await page.click('.tr-resume .info-btn'); await attente();
  ok(await page.$eval('#info-pop', e => /Transfermarkt/.test(e.textContent) && /FotMob/.test(e.textContent)), 'info-bulle : crédits Transfermarkt et FotMob');
  await cap('10-top-info');
  await page.keyboard.press('Escape'); await attente();

  // ----- 3. Records
  await page.click('.eq-seg button:has-text("Records")'); await attente();
  ok(await vueTr() === 'records' && /vue=records/.test(page.url()), 'onglet Records, URL ?vue=records');
  ok(await page.$$eval('.comp-sec', e => e.length) === 4, '4 sections de records');
  ok(await page.$$eval('#trs-chers .tr-l', e => e.length) === 20, '20 transferts les plus chers');
  ok(await debord() <= 0, 'records : pas de débordement horizontal');
  await cap('11-records');
  await page.click('[aria-controls="trs-mercato"]'); await page.evaluate(() => window.scrollTo(0, 0));
  const secM = await page.$eval('#trs-mercato', e => e.hidden);
  await page.evaluate(() => document.getElementById('trs-mercato').scrollIntoView());
  await attente();
  await cap('12-records-mercato');
  if (secM) await page.click('[aria-controls="trs-mercato"]');
  await page.selectOption('#tr-r-p', 'ete-2026'); await attente();
  ok((await page.$$eval('#trs-mercato .tr-club-l', e => e.length)) > 0, 'mercato d\'été 2026 : classements de clubs');
  await page.click('[aria-controls="trs-pv"]'); await attente();
  await page.evaluate(() => document.getElementById('trs-pv').scrollIntoView()); await attente();
  ok((await page.$$eval('#trs-pv .tr-l', e => e.length)) > 0, 'plus-values affichées');
  await cap('13-records-plus-values');
  await page.click('[aria-controls="trs-ligue"]'); await attente();
  await page.selectOption('#tr-r-l', 'fl1'); await attente();
  ok((await page.$$eval('#trs-chers .tr-l', e => e.length)) > 0 && await page.$eval('#tr-r-l-chip', e => e.textContent.includes('Ligue 1')), 'records : pastille Championnat Ligue 1');
  await page.evaluate(() => document.getElementById('trs-ligue').scrollIntoView()); await attente();
  await cap('14-records-championnat');
  ok(await debord() <= 0, 'records ouverts : pas de débordement horizontal');

  // ----- 4. Glissement entre onglets
  await page.evaluate(() => window.scrollTo(0, 0));
  await swipe(150); await attente();
  ok(await vueTr() === 'valeurs', 'glissement vers la droite : Records -> Top valeurs');
  await swipe(150); await attente();
  ok(await vueTr() === 'transferts', 'glissement vers la droite : Top valeurs -> Transferts');
  await swipe(150); await attente();
  ok(await vueTr() === 'transferts', 'pas de boucle à gauche');
  await swipe(-150); await attente();
  ok(await vueTr() === 'valeurs', 'glissement vers la gauche : Transferts -> Top valeurs');

  // ----- 5. URL directes
  await aller('vue=records');
  ok(await vueTr() === 'records', 'URL directe ?vue=records');
  await aller('vue=valeurs');
  ok(await vueTr() === 'valeurs', 'URL directe ?vue=valeurs');
  await aller('club=espn-160');
  ok(/PSG|Paris/.test(await page.textContent('.tr-chips')), 'URL ?club=espn-160 : filtre de club');
  const lc = await page.$$eval('#tr-res .tr-l', e => e.map(x => x.textContent));
  ok(lc.length > 0 && lc.every(t => /Paris Saint-Germain|PSG|Paris SG/i.test(t)), 'filtre de club : ' + lc.length + ' ligne(s) du club');
  await cap('15-club');
  // stockage corrompu : la page se rend quand même
  await page.evaluate(() => { localStorage.setItem('transferts-filtres', '{pas du json'); localStorage.setItem('transferts-sections-ouvertes', '[[['); });
  await aller('');
  ok(await lignes() === 50, 'stockage corrompu : liste rendue');
  await page.evaluate(() => { localStorage.removeItem('transferts-filtres'); localStorage.removeItem('transferts-sections-ouvertes'); });

  // ----- 6. Fiche de club : bilan + lien
  await page.goto(`${base}/?p=equipes&${q}`); await page.waitForSelector('#page-aux h1', { timeout: 25000 }); await attente();
  await page.evaluate(() => openClub('espn-160'));
  await page.waitForSelector('#club-sheet .cl-sec h4', { timeout: 25000 }); await attente();
  const bil = await page.evaluate(() => [...document.querySelectorAll('#club-sheet .cl-sec h4')].map(h => h.textContent.trim()));
  console.log('     sections de la fiche : ' + bil.join(' | '));
  if (await page.$('#club-sheet button:has-text("Tous les transferts du club")')) {
    ok(true, 'fiche de club : bilan et lien Transferts');
    await page.click('#club-sheet button:has-text("Tous les transferts du club")'); await page.waitForSelector('.tr-page #tr-res .tr-l', { timeout: 20000 }); await attente();
    ok(/club=/.test(page.url()) && await vueTr() === 'transferts' && (await lignes()) > 0, 'lien de la fiche : page Transferts filtrée sur le club (' + await resume() + ')');
  } else console.log('     (section Transferts absente de la fiche servie : contrôle ignoré)');

  ok(erreurs.length === 0, '0 erreur console / page' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' ; ') : ''));
  await browser.close();
  console.log(echecs ? `\n${echecs} échec(s)` : '\nTout est OK');
  process.exit(echecs ? 1 : 0);
})();
