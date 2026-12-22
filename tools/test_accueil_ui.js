// Essai Playwright (390 x 844, tactile) de l'accueil (vue Matchs par jour) et de l'entrée dans les championnats.
// Usage : node tools/test_accueil_ui.js http://localhost:8871 /tmp/caps [dossier-donnees-relatif]
// Le serveur sert le dépôt + un dossier de données de championnats (défaut « donnees/ », passé à la page par ?donnees=). L'horloge est fixée au
// samedi 13/12/2026 et ESPN est simulé vide : les fichiers lus sont des journées passées (figées), l'essai ne dépend pas de la date du jour.
// Contrôles : 0 erreur console, 0 débordement horizontal, accueil (sections par compétition, aucune tuile), fiche de match depuis l'accueil,
// entrée en Ligue 1 par la page Compétitions (5 onglets, journée, logos, classement, fiche : stats Opta, compos, momentum), autre championnat,
// retour à l'accueil, anciens liens des coupes (?c=ucl&tour=…, ?soiree=…).
// Réécrit le 22/12/2026 (interface refondue). Retirés faute d'objet : « derniers résultats » / tuiles de l'ancien accueil (l'accueil est la vue par jour,
// détaillée par test_matchs_ui.js), le menu latéral, les « 6 onglets de championnat » (onglets de compétitions supprimés), le bouton « menu des journées »
// (les journées sont des sections de l'onglet Matchs), l'ancien focus « clubs français » hors sections (les cartes sont dans la section du tour).
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8767';
  const out = process.argv[3] || '/tmp/caps';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  await page.clock.setFixedTime(new Date('2026-12-13T21:30:00Z'));
  await page.route(/espn\.com/, r => r.fulfill({ status: 200, contentType: 'application/json', body: '{"events":[]}' }));
  const erreurs = [];
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
  page.on('pageerror', e => erreurs.push(String(e)));
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const images = () => page.waitForFunction(() => [...document.images].every(i => i.complete), null, { timeout: 4000 }).catch(() => {});
  const calme = () => page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {});
  const onglet = async (o) => { await page.click(`#comp-tabs [data-cp="${o}"]`); await page.waitForSelector(`#cp-${o}:not([hidden])`); await calme(); };
  const fermerFiches = async () => { await page.keyboard.press('Escape'); await page.waitForFunction(() => !document.querySelector('#match-modal.open')); };
  const ouvrirSectionChamp = async () => { await page.waitForSelector('#comp-tabs .subtab-btn.active', { timeout: 20000 }); await onglet('matchs'); await page.waitForSelector('#mt-liste .mj-m', { timeout: 20000 }); };
  const sectionOuverte = () => page.$$eval('#mt-liste .mt-s', s => s.filter(x => x.querySelector('.mj-comp-h').getAttribute('aria-expanded') === 'true').map(x => x.querySelector('.mj-comp-h b').textContent));

  // 1. Accueil
  await page.goto(`${base}/?${q}`);
  await page.waitForSelector('#accueil:not([hidden]) #mj-liste .mj-comp', { timeout: 20000 });
  await calme();
  ok(await page.isVisible('#accueil') && !(await page.isVisible('#comp-view')), 'accueil affiché sans paramètre (vue Matchs)');
  ok((await page.$$('#accueil .acc-tuile, #accueil .acc-grille')).length === 0, 'accueil sans tuiles de compétitions');
  const blocs = await page.$$eval('#mj-liste .mj-comp', e => e.map(x => x.dataset.k));
  ok(blocs.includes('fl1'), `matchs du jour, par compétition : ${blocs.join(', ')}`);
  ok(await debord() <= 0, 'accueil : pas de débordement horizontal');
  await images();
  await page.screenshot({ path: `${out}/01-accueil.png`, fullPage: true });

  // 2. Match ouvert depuis l'accueil
  await page.click('#mj-liste .mj-comp[data-k="fl1"] .mj-comp-h');
  await page.click('#mj-c-fl1 button.mj-m >> nth=0');
  await page.waitForSelector('#match-modal.open', { timeout: 10000 });
  ok(true, 'un match de l\'accueil ouvre sa fiche');
  await page.screenshot({ path: `${out}/02-accueil-match.png` });
  await fermerFiches();

  // 3. Entrer dans un championnat par la page Compétitions
  await page.click('#bnav [data-nav="competitions"]');
  await page.waitForSelector('#page-aux .menu-ligne[data-k="fl1"]');
  await page.click('#page-aux .menu-ligne[data-k="fl1"]');
  await ouvrirSectionChamp();
  ok(new URL(page.url()).searchParams.get('c') === 'fl1', 'URL ?c=fl1 ; tour=' + new URL(page.url()).searchParams.get('tour'));
  ok((await page.$$('#comp-tabs .subtab-btn')).length === 5, 'championnat : 5 onglets');
  ok((await page.$$('#mt-liste .fr-card')).length === 0, 'pas de focus clubs français en championnat');
  const ouvert = await sectionOuverte();
  ok(ouvert.length === 1 && /^Journée \d+$/.test(ouvert[0]) && /^j\d+$/.test(new URL(page.url()).searchParams.get('tour')), 'journée par défaut dépliée : ' + ouvert.join());
  ok(await debord() <= 0, 'championnat : pas de débordement horizontal');
  await images();
  ok(await page.$$eval('#comp-view img.logo-club', l => l.length > 0), 'championnat : logos des clubs à la place des drapeaux');
  await page.screenshot({ path: `${out}/03-ligue1.png` });
  await onglet('classement');
  ok((await page.$$('#standings-container tbody tr')).length >= 18, 'championnat : classement complet');

  // 4. Fiche de match : Stats (momentum, xG), Compos
  await onglet('matchs');
  await page.click('#mt-liste .mj-m[data-t="fichier"] >> nth=0');
  await page.waitForSelector('#match-modal.open', { timeout: 10000 });
  await page.click('[data-view="stats"]');
  await page.waitForSelector('#modal-body-content svg', { timeout: 10000 }).catch(() => {});
  const statsTxt = await page.textContent('#modal-body-content');
  ok(/Buts attendus/.test(statsTxt) && /Momentum/.test(statsTxt), 'stats : momentum + xG');
  ok(!/Autres/.test(statsTxt), 'stats : aucune clé rangée dans « Autres »');
  await page.screenshot({ path: `${out}/04-stats.png` });
  await page.click('[data-view="lineups"]');
  await page.waitForFunction(() => document.querySelectorAll('#modal-body-content .player-dot').length >= 22, null, { timeout: 10000 }).catch(() => {});
  ok((await page.$$('#modal-body-content .player-dot')).length >= 22, 'compos : 22 titulaires au moins');
  await page.screenshot({ path: `${out}/05-compos.png` });
  await page.click('#modal-body-content .player-dot >> nth=0');
  await page.waitForSelector('#player-modal.open', { timeout: 10000 });
  await page.screenshot({ path: `${out}/06-joueur.png` });
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('#player-modal.open'));
  await fermerFiches();

  // 5. Autre championnat (Premier League) par la page Compétitions, journées en sections
  await page.click('#comp-x');
  await page.waitForFunction(() => !document.querySelector('#comp-modal.open'));
  // les championnats étrangers sont rangés dans le sous-menu de leur pays : on le déplie s'il est replié
  if (!(await page.isVisible('#page-aux .menu-ligne[data-k="pl"]'))) await page.click('#page-aux .comp-pm:has(.menu-ligne[data-k="pl"]) > .comp-pm-h');
  await page.click('#page-aux .menu-ligne[data-k="pl"]');
  await ouvrirSectionChamp();
  const jp = await page.$$eval('#mt-liste .mt-s .mj-comp-h b', e => e.map(x => x.textContent));
  ok(jp.filter(t => /^Journée \d+$/.test(t)).length >= 15, `Premier League : ${jp.length} sections de journées`);
  await page.screenshot({ path: `${out}/07-pl-journees.png` });
  await page.click('#comp-x');
  await page.waitForFunction(() => !document.querySelector('#comp-modal.open'));

  // 6. Retour à l'accueil (bouton d'en-tête) : URL sans ?c=
  await page.click('#home-btn');
  await page.waitForSelector('#accueil:not([hidden])', { timeout: 10000 });
  ok(!new URL(page.url()).searchParams.get('c'), 'retour à l\'accueil : URL sans ?c=');

  // 7. Anciens liens des coupes
  await page.goto(`${base}/?c=ucl&tour=j5&${q}`);
  await ouvrirSectionChamp();
  ok((await sectionOuverte()).join() === 'Journée 5' && /tour=j5/.test(page.url()), 'ancien lien ?c=ucl&tour=j5 : LDC J5 dépliée');
  ok((await page.$$('#mt-liste .fr-card')).length >= 1, 'coupes : cartes des clubs français dans la section du tour');
  await page.screenshot({ path: `${out}/08-ldc-j5.png` });
  await page.goto(`${base}/?soiree=2026-11-05&${q}`);
  await page.waitForSelector('#comp-modal.open #comp-tabs .subtab-btn.active', { timeout: 20000 });
  const u = new URL(page.url()).searchParams;
  ok(u.get('c') !== null && /^(j\d+|t\d|barrages)/.test(u.get('tour') || ''), 'ancien lien ?soiree= : coupe et tour ouverts (' + new URL(page.url()).search + ')');

  ok(erreurs.length === 0, 'console : ' + (erreurs.length ? erreurs.slice(0, 5).join(' | ') : '0 erreur'));
  await browser.close();
  console.log(echecs ? `[BILAN] ${echecs} échec(s)` : '[BILAN] tout est bon');
  process.exit(echecs ? 1 : 0);
})();
