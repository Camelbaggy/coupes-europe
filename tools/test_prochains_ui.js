// Essai Playwright (390 x 844, tactile) de la section « Prochains matchs » de l'Aperçu d'une compétition.
// Usage : node tools/test_prochains_ui.js http://localhost:8871 /tmp/caps [dossier-donnees-relatif-ou-url-championnats]
// Le serveur sert le dépôt + « donnees/ ». Horloge fixée au 13/12/2026 (les programmes publiés portent des matchs postérieurs : ils restent « à venir »
// quelle que soit la date réelle), ESPN simulé vide.
// Contrôles : l'accueil n'a pas la section, Aperçu (LDC, Ligue 1, Ligue des nations) : 5 matchs au plus de la seule compétition, dates, toucher une ligne
// ou « Voir plus » = onglet Matchs sur la journée, tour à venir = lignes de programme non cliquables, pas de surlignage français en championnat, France
// surlignée en international, 0 erreur console (hors 404), 0 débordement horizontal.
// Réécrit le 22/12/2026 : la section est dans l'onglet Aperçu (plus sous le classement) et l'accueil n'a plus de section. Retirés faute d'objet :
// « 10 lignes puis Voir plus » et « équipes françaises d'abord » (ancienne liste d'accueil), « absente sur un tour futur » (la liste n'est plus sous le
// classement d'un tour) et « absente en Saisons passées » (onglet Historique séparé) ; la finale de la Coupe intercontinentale est jouée : le cas
// international est la Ligue des nations.
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8791';
  const out = process.argv[3] || '/tmp/caps';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  await page.clock.setFixedTime(new Date('2026-12-13T09:00:00Z'));
  await page.route(/espn\.com/, r => r.fulfill({ status: 200, contentType: 'application/json', body: '{"events":[]}' }));
  const erreurs = [];
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
  page.on('pageerror', e => erreurs.push(String(e)));
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const calme = () => page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {});
  const aller = async (qs, sel) => { await page.goto(`${base}/?${qs}${qs ? '&' : ''}${q}`); await page.waitForSelector(sel, { timeout: 25000 }); await calme(); };
  const lignes = () => page.$$eval('#cp-apercu .pm-liste .acc-m.pm', e => e.map(x => ({ visible: !!x.offsetParent, t: x.textContent.replace(/\s+/g, ' ').trim(), fr: [...x.querySelectorAll('.is-fr')].map(n => n.textContent.trim()), tour: x.dataset.tour, k: x.dataset.k })));
  const sectionsOuvertes = () => page.$$eval('#mt-liste .mt-s', s => s.filter(x => x.querySelector('.mj-comp-h').getAttribute('aria-expanded') === 'true').map(x => ({ t: x.querySelector('b').textContent, av: !!x.querySelector('.mj-av:not(.cour)'), lignes: [...x.querySelectorAll('.mj-m')].map(m => m.tagName) })));

  // 1. Accueil (onglet Matchs, vue par jour) : pas de section « Prochains matchs »
  await aller('', '#mj-liste .mj-comp');
  ok(!(await page.$('#accueil .pm-liste')) && !(await page.$('#accueil h2.acc-h')), 'accueil : pas de section Prochains matchs ni de titres d\'ancien accueil');
  ok(await debord() <= 0, 'accueil : pas de débordement horizontal');

  // 2 à 4. Aperçu d'une coupe, d'un championnat, d'une compétition internationale
  for (const [k, nom] of [['ucl', 'p02-coupe'], ['fl1', 'p03-championnat'], ['ldn', 'p04-international']]) {
    await aller('c=' + k, '#cp-apercu:not([hidden]) .pm-liste .acc-m.pm');
    const l = await lignes();
    ok(l.length > 0 && l.length <= 5 && l.every(x => x.visible), `${k} : ${l.length} match(s) à venir dans l'Aperçu (5 au plus)`);
    ok(l.every(x => x.k === k), `${k} : uniquement la compétition`);
    ok((await page.$$('#cp-apercu .ap-j')).length >= 1 && (await page.$$eval('#cp-apercu .pm-liste .sc.av', e => e.every(x => /^\d{2}:\d{2}$|^—$/.test(x.textContent)))), `${k} : dates et heures`);
    ok(await page.$$eval('#cp-apercu .section-title', t => t.some(x => /Prochains matchs/.test(x.textContent) && x.querySelector('.info-btn'))), `${k} : titre et info-bulle`);
    if (k === 'fl1') ok(l.every(x => !x.fr.length), 'fl1 : pas de surlignage français en championnat');
    if (k === 'ldn') ok(l.every(x => !/France/.test(x.t) || x.fr.some(n => /France/.test(n))), 'ldn : la France surlignée quand elle joue');
    ok(await debord() <= 0, `${k} : pas de débordement horizontal`);
    await page.screenshot({ path: `${out}/${nom}.png`, fullPage: true });

    // toucher la première ligne : onglet Matchs, journée de la ligne dépliée, programme non cliquable
    const tour = l[0].tour;
    ok(!!tour, `${k} : la ligne porte sa journée (${tour})`);
    await page.click('#cp-apercu .pm-liste .acc-m.pm >> nth=0');
    await page.waitForSelector('#cp-matchs:not([hidden]) .mj-m', { timeout: 15000 });
    await calme();
    // la page ouvre la section de la journée (l'URL garde la journée par défaut : on contrôle la section, pas l'adresse)
    const titre = await page.evaluate(([k, id]) => (toursByComp[k].find(t => t.id === id) || {}).titre, [k, tour]);
    ok(!!titre && (await sectionsOuvertes()).some(x => x.t === titre), `${k} : clic -> onglet Matchs, section « ${titre} » dépliée`);
    const o = (await sectionsOuvertes()).filter(s => s.t === titre);
    ok(o.length >= 1 && o[0].av && o[0].lignes.length >= 1 && o[0].lignes.every(t => t === 'DIV'), `${k} : journée à venir « ${o.length ? o[0].t : '?'} » dépliée, ${o.length ? o[0].lignes.length : 0} lignes de programme non cliquables`);

    // « Voir plus » : même destination
    await aller('c=' + k, '#cp-apercu:not([hidden]) .pm-liste');
    await page.click('#cp-apercu .ap-sec:has(.pm-liste) .pm-plus');
    await page.waitForSelector('#cp-matchs:not([hidden]) .mj-m', { timeout: 15000 });
    ok((await sectionsOuvertes()).some(x => x.t === titre), `${k} : « Voir plus » -> onglet Matchs, section « ${titre} » dépliée`);
  }

  ok(erreurs.length === 0, '0 erreur console ' + erreurs.join(' | '));
  await browser.close();
  console.log(echecs ? `${echecs} ÉCHEC(S)` : 'TOUT EST VERT');
  process.exit(echecs ? 1 : 0);
})();
