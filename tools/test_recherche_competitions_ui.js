// Essai Playwright 390 x 844 tactile : logos des compétitions internationales et recherche de la page Compétitions.
// Usage : node tools/test_recherche_competitions_ui.js <url du serveur> <dossier de captures> [donnees/]
// (serveur : python tools/serveur_essai.py 8801 <cache>)
const { chromium } = require('playwright');
const [base, out, donnees = 'donnees/'] = process.argv.slice(2);
let ko = 0;
const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) ko++; };
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(`${base}/index.html?p=competitions&donnees=${donnees}`);
  await p.waitForSelector('#comp-rech'); await p.waitForTimeout(3000);
  const logos = await p.$$eval('.comp-page .comp-sec[data-sec="monde"] img.logo-comp, .comp-page .comp-sec[data-sec="uefa"] img.logo-comp:not(.logo-nat)', l => l.map(i => i.closest('.menu-ligne').dataset.k + (i.complete && i.naturalWidth > 0 ? '' : '!')));
  ok(logos.join(',') === 'cdm,cdmc,ci,ucl,uel,uecl,euro,ldn', 'logos chargés des 8 compétitions internationales visibles par défaut : ' + logos.join(','));
  // top 5 européen (15/12/2026) : logo de la compétition dans le sous-menu de pays (le drapeau y est masqué) ; Trophée = Wikipédia (peut manquer hors ligne)
  const nat = await p.$$eval('#cg-c-uefa-fr .menu-ligne', l => l.map(x => x.dataset.k + ':' + [...x.querySelectorAll('b img')].filter(i => getComputedStyle(i).display !== 'none').map(i => i.classList.contains('logo-nat') ? 'L' : 'F').join('')));
  ok(['fl1:L', 'fl2:L', 'cdf:L'].every(x => nat.includes(x)), 'sous-menu France : logos des compétitions, sans drapeau : ' + nat.join(','));
  const vis = () => p.$$eval('.comp-page .comp-sec:not([hidden]) .comp-row:not([hidden]) .menu-ligne', l => l.map(x => x.dataset.k).join(','));
  const attendu = { ldc: 'ucl', tro: 'tdc', france: 'fl1,fl2,fl3,cdf,tdc', espagne: 'liga,ll2,cdr', championship: 'eng2', bresil: 'bra', ofc: 'ofccl,ofcpl,ofcn,nzl', 'coupe du': 'cdm,cdmc,cdr,ccc', 'TROPHÉE': 'tdc' };
  for (const [q, r] of Object.entries(attendu)) { await p.fill('#comp-rech', q); await p.waitForTimeout(80); ok(await vis() === r, `« ${q} » -> ${await vis()}`); }
  await p.fill('#comp-rech', 'zzz'); await p.waitForTimeout(80);
  ok(await vis() === '' && await p.isVisible('#comp-rech-vide'), 'aucun résultat : message');
  await p.fill('#comp-rech', 'lig'); await p.click('.comp-row:not([hidden]) .star'); await p.waitForTimeout(200);
  ok(await p.inputValue('#comp-rech') === 'lig' && (await vis()).startsWith('ucl,ucl'), 'étoile pendant une recherche : filtre gardé, favori ajouté');
  await p.screenshot({ path: `${out}/recherche.png` });
  await p.click('#comp-rech-x'); ok(await p.inputValue('#comp-rech') === '' && await p.$$eval('.comp-page .comp-sec:not([data-sec="favoris"]) .comp-row:not([hidden])', l => l.length) === 73, 'bouton ✕ : liste complète (73 compétitions)');
  await p.fill('#comp-rech', 'euro'); await p.keyboard.press('Escape');
  ok(await p.inputValue('#comp-rech') === '', 'Échap efface la recherche');
  await p.goto(`${base}/index.html?c=ucl&donnees=${donnees}`); await p.waitForTimeout(2500);
  ok(await p.$eval('#comp-titre img.logo-comp', i => i.naturalWidth > 0).catch(() => false), 'logo dans l\'en-tête de la feuille');
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > innerWidth)), 'aucun débordement horizontal');
  ok(errs.length === 0, 'aucune erreur JS ' + errs.join(' | '));
  await b.close();
  console.log(ko ? `${ko} échec(s)` : 'Tout est vert');
  process.exit(ko ? 1 : 0);
})();
