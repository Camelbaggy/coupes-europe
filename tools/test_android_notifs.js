// Essai Playwright de l'écran « Notifications » de l'appli Android (bloc `NOTIFICATIONS APPLI` d'index.html) : faux window.Capacitor natif + faux plugin
// `Notifs` qui enregistre ses appels ; le JSON envoyé est validé par le validateur du serveur (serveur-notifs/src/reglages.js, exécuté avec Node).
// Usage : node tools/test_android_notifs.js http://localhost:8813 [/tmp/caps_notifs]   (serveur : python tools/serveur_essai.py 8813)
const { chromium, devices } = require('playwright');
const path = require('path');
const fs = require('fs');

(async () => {
  const base = process.argv[2] || 'http://localhost:8813';
  const dossier = process.argv[3] || '/tmp/caps_notifs';
  fs.mkdirSync(dossier, { recursive: true });
  const { validerReglages } = await import(path.resolve(__dirname, '../serveur-notifs/src/reglages.js'));
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };

  const FAUX = (natif, options) => `
    window.__notifs = []; window.__etat = { actif: false, permission: 'a_demander' }; window.__opts = ${JSON.stringify(options || {})};
    try {
      localStorage.setItem('favoris-competitions', JSON.stringify(['ucl', 'fl1', 'inconnue']));
      localStorage.setItem('favoris-equipes', JSON.stringify(['c:52747', 'c:52277', 'n:FRA']));
      localStorage.setItem('favoris-joueurs', JSON.stringify([{ n: 'Joueur Un', c: '52747', p: 'espn-1234', ids: ['espn-1234'] }, { n: 'Joueur Sans', c: '52747', p: 'fm-9' }]));
    } catch (e) {}
    const rep = (nom, v) => { window.__notifs.push([nom, v]); return Promise.resolve(v); };
    window.Capacitor = { isNativePlatform: () => ${natif}, Plugins: {
      Reglages: { enregistrer: () => Promise.resolve(), lire: () => Promise.resolve({ valeur: null }) },
      Notifs: {
        etat: () => Promise.resolve({ ...window.__etat }),
        activer: () => { if (window.__opts.refus) { const e = new Error('refus'); e.code = 'permission_refusee'; return Promise.reject(e); } window.__etat = { actif: true, permission: 'accordee' }; window.__notifs.push(['activer']); return Promise.resolve({ ...window.__etat }); },
        desactiver: () => { window.__etat = { actif: false, permission: 'accordee' }; window.__notifs.push(['desactiver']); return Promise.resolve({ ...window.__etat }); },
        lireReglages: () => Promise.resolve({ reglages: null, competitions_suivies: [] }),
        enregistrerReglages: (o) => { if (window.__opts.reseau) { const e = new Error('x'); e.code = 'reseau'; return Promise.reject(e); } window.__notifs.push(['reglages', o.json]); return Promise.resolve({ enregistre: true, competitions_suivies: ['ucl', 'fl1'] }); },
      } } };`;

  const nouvelle = async (init) => {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    if (init) await ctx.addInitScript(init);
    // Index de fiches de championnat simulé (PSG liée à la fiche UEFA 52747)
    await ctx.route(/championnats\/clubs\/index\.json/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ clubs: [{ id: 'espn-160', nom: 'Paris Saint-Germain', ligue: 'fl1', uefa_id: '52747', competitions: ['fl1'] }] }) }));
    await ctx.route(/internationales\/fiches\/selections\/index\.json/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ selections: [{ code: 'FRA', nom: 'France', competitions: ['cdm-2026', 'euro-2024', 'ldn-2027'] }] }) }));
    const page = await ctx.newPage();
    const erreurs = [];
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return { page, erreurs, ctx };
  };
  const appels = (page) => page.evaluate(() => window.__notifs);
  const dernierJson = async (page) => { const a = (await appels(page)).filter(x => x[0] === 'reglages'); return a.length ? JSON.parse(a[a.length - 1][1]) : null; };
  const debordement = (page) => page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);

  // 1. Dans l'appli : cloche, écran, activation, JSON envoyé
  {
    const { page, erreurs, ctx } = await nouvelle(FAUX(true));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('#ntf-cloche', { timeout: 15000 });
    ok(true, 'cloche présente dans l\'appli');
    ok(!(await debordement(page)), 'pas de débordement horizontal (en-tête avec cloche)');
    await page.click('#ntf-cloche');
    await page.waitForSelector('#notif-modal.open #ntf-general');
    await page.waitForTimeout(600);
    await page.screenshot({ path: dossier + '/notifs-1-ouvert.png' });
    ok(await page.isChecked('#ntf-general') === false, 'interrupteur général désactivé au départ');
    ok(!(await debordement(page)), 'pas de débordement horizontal (écran ouvert)');
    const lignes = await page.$$eval('#notif-body [data-cle]', els => els.map(e => ({ cle: e.dataset.cle, coche: e.checked, off: e.disabled })));
    const par = (c) => lignes.find(l => l.cle === c);
    ok(par('k:ucl') && par('k:ucl').coche && !par('k:ucl').off, 'compétition suivable cochée');
    ok(par('k:inconnue') && par('k:inconnue').off && !par('k:inconnue').coche, 'compétition sans relevé grisée (raison affichée)');
    ok(par('c:52747') && par('c:52747').coche && !par('c:52747').off, 'club avec correspondance ESPN prouvée suivable');
    ok(par('c:52277') && par('c:52277').off, 'club sans correspondance ESPN grisé');
    ok(par('n:FRA') && par('n:FRA').coche, 'sélection suivable');
    ok(par('j:c:52747:espn-1234') && !par('j:c:52747:espn-1234').off || lignes.some(l => l.cle.startsWith('j:') && !l.off), 'joueur avec id ESPN suivable');
    ok(lignes.filter(l => l.cle.startsWith('j:') && l.off).length === 1, 'joueur sans id ESPN grisé');
    ok((await appels(page)).length === 0, 'aucun appel serveur avant activation');
    await page.click('label[for="ntf-general"]');
    await page.waitForFunction(() => window.__notifs.some(x => x[0] === 'reglages'), null, { timeout: 8000 });
    let doc = await dernierJson(page);
    const v = validerReglages(doc);
    ok(v && (v.ok === undefined || v.ok === true || !v.erreur), 'document accepté par le validateur du serveur : ' + JSON.stringify(v).slice(0, 160));
    ok(JSON.stringify(doc.competitions) === JSON.stringify(['ucl', 'fl1']), 'competitions = favoris suivables cochés');
    const psg = doc.equipes.find(e => e.id === 'espn-160');
    ok(psg && psg.comps.includes('fl1') && !psg.comps.some(c => !/^[a-z0-9]+$/.test(c)), 'équipe : id ESPN + comps déduites : ' + JSON.stringify(psg));
    const fra = doc.equipes.find(e => e.id === 'FRA');
    ok(fra && JSON.stringify(fra.comps) === JSON.stringify(['cdm', 'euro', 'ldn']), 'nation : comps de sélections seulement : ' + JSON.stringify(fra));
    ok(doc.joueurs.length === 1 && doc.joueurs[0].id === 'espn-1234', 'un seul joueur envoyé');
    ok(doc.version === 1 && doc.silence === undefined, 'version 1, pas de silence par défaut');
    // décocher un favori, option française, résultat seulement, silence
    await page.click('label[for="ntf-f-k_ucl"]');
    await page.click('label[for="ntf-fr"]');
    await page.click('label[for="ntf-resultat"]');
    await page.click('label[for="ntf-silence"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    const v2 = validerReglages(doc);
    ok(v2 && !v2.erreur, 'second document valide');
    ok(!doc.competitions.includes('ucl') && doc.francais_continental === true && doc.resultat_seulement === true, 'favori décoché retiré, français, résultat seulement');
    ok(doc.silence && doc.silence.debut === '23:00' && doc.silence.fin === '07:00', 'heures de silence 23:00-07:00');
    await page.screenshot({ path: dossier + '/notifs-2-reglages.png' });
    // favori ajouté ailleurs : abonnement mis à jour
    const avant = (await appels(page)).filter(x => x[0] === 'reglages').length;
    await page.evaluate(() => localStorage.setItem('favoris-competitions', JSON.stringify(['ucl', 'fl1', 'pl'])));
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    ok((await appels(page)).filter(x => x[0] === 'reglages').length > avant && doc.competitions.includes('pl'), 'nouveau favori envoyé automatiquement');
    // Échap ferme la feuille
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
    ok(!(await page.evaluate(() => document.getElementById('notif-modal').classList.contains('open'))), 'Échap ferme la feuille');
    // désactivation
    await page.click('#ntf-cloche');
    await page.waitForSelector('#notif-modal.open');
    await page.click('label[for="ntf-general"]');
    await page.waitForFunction(() => window.__notifs.some(x => x[0] === 'desactiver'), null, { timeout: 5000 });
    ok(true, 'désactivation appelle desactiver()');
    ok(erreurs.length === 0, 'aucune erreur console' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
    await ctx.close();
  }
  // 2. Permission refusée : message clair
  {
    const { page, erreurs, ctx } = await nouvelle(FAUX(true, { refus: true }));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('#ntf-cloche', { timeout: 15000 });
    await page.click('#ntf-cloche');
    await page.waitForSelector('#notif-modal.open #ntf-general');
    await page.click('label[for="ntf-general"]');
    await page.waitForSelector('.ntf-err');
    const t = await page.textContent('.ntf-err');
    ok(/refusées/.test(t), 'permission refusée : « ' + t.slice(0, 60) + '… »');
    ok(!(await page.isChecked('#ntf-general')), 'interrupteur reste désactivé');
    ok(erreurs.length === 0, 'aucune erreur console (refus)');
    await ctx.close();
  }
  // 3. Serveur injoignable
  {
    const { page, erreurs, ctx } = await nouvelle(FAUX(true, { reseau: true }));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('#ntf-cloche', { timeout: 15000 });
    await page.click('#ntf-cloche');
    await page.waitForSelector('#notif-modal.open #ntf-general');
    await page.click('label[for="ntf-general"]');
    await page.waitForSelector('.ntf-err', { timeout: 8000 });
    ok(/injoignable/.test(await page.textContent('.ntf-err')), 'serveur injoignable : message clair');
    ok(erreurs.length === 0, 'aucune erreur console (réseau)');
    await ctx.close();
  }
  // 4. Navigateur ordinaire / Capacitor non natif : rien ne change
  for (const [nom, init] of [['navigateur', null], ['non natif', FAUX(false)]]) {
    const { page, erreurs, ctx } = await nouvelle(init);
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('.comp-sec', { timeout: 15000 });
    await page.waitForTimeout(500);
    const info = await page.evaluate(() => ({ cloche: !!document.getElementById('ntf-cloche'), modal: !!document.getElementById('notif-modal'), css: !!document.getElementById('ntf-css'), natif: Storage.prototype.setItem.toString().includes('native code') }));
    ok(!info.cloche && !info.modal && !info.css && info.natif, nom + ' : aucune cloche, aucun écran, aucun style, Storage d\'origine');
    ok(erreurs.length === 0, nom + ' : aucune erreur console');
    await ctx.close();
  }
  await browser.close();
  console.log(echecs ? echecs + ' échec(s)' : 'Tout est bon');
  process.exit(echecs ? 1 : 0);
})();
