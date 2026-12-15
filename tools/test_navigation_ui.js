// Essai Playwright (390 x 844, tactile) de la navigation : barre du bas, page Compétitions (sections, ordre UEFA, favoris, réorganisation) et
// FEUILLE d'une compétition (ouverte par-dessus Matchs ou Compétitions, fermée par glissement / ✕ / Échap / retour arrière).
// Usage : node tools/test_navigation_ui.js http://localhost:8801 /tmp/caps_nav [donnees/] [http://localhost:8802 (cyclisme, comparaison des barres)]
// Serveur : python tools/serveur_essai.py 8801 [cache] (le dépôt + /donnees/). Le fichier clubs/coefficients_pays.json n'est pas dans le dépôt
// (généré par le workflow) : il est SIMULÉ par interception pour tester l'ordre « fichier » ; sans interception le repli codé s'applique.
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8801';
  const out = process.argv[3] || '/tmp/caps_nav';
  const donnees = process.argv[4] || 'donnees/';
  const cyclisme = process.argv[5] || '';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const erreurs = [];
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const nouvelle = async (init) => {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    if (init) await ctx.addInitScript(init);
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return page;
  };
  const OUVERT = '#comp-modal.open';
  // vrais TouchEvent dans la page, à cadence humaine (30 ms entre deux mouvements : un geste instantané compterait comme « rapide »)
  const swipeBas = (page, dy = 300, pas = 6, delai = 30) => page.evaluate(async ([dy, pas, delai]) => {
    const el = document.getElementById('comp-head'), r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const t = (py) => new Touch({ identifier: 1, target: el, clientX: x, clientY: py });
    const ev = (type, py, fin) => el.dispatchEvent(new TouchEvent(type, { touches: fin ? [] : [t(py)], changedTouches: [t(py)], bubbles: true, cancelable: true }));
    const pause = () => new Promise(res => setTimeout(res, delai));
    ev('touchstart', y);
    for (let i = 1; i <= pas; i++) { await pause(); ev('touchmove', y + dy * i / pas); }
    await pause(); ev('touchend', y + dy, true);
  }, [dy, pas, delai]);
  const page = await nouvelle();
  // ordre « repli » : le fichier publié (clubs/coefficients_pays.json, écrit par le workflow) est masqué pour cette page
  await page.route('**/clubs/coefficients_pays.json*', r => r.fulfill({ status: 404, body: '' }));
  const aller = async (qs, sel) => { await page.goto(`${base}/?${qs}${qs ? '&' : ''}${q}`); await page.waitForSelector(sel, { timeout: 25000 }); await page.waitForTimeout(700); };
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - 390);
  const etat = () => page.evaluate(() => ({ vue, feuille: feuilleOuverte(), actif: [...document.querySelectorAll('#bnav a.on')].map(a => a.dataset.nav).join(','), url: location.search.replace(/[?&]donnees=[^&]*/, '').replace(/^&/, '?') }));
  const ordre = (sec) => page.$$eval(`#cs-c-${sec} .menu-ligne`, e => e.map(x => x.dataset.k).join(','));
  const attente = (ms = 600) => page.waitForTimeout(ms);
  // sous-menus de pays (11/12 -> 15/12/2026) : déplie celui qui contient la ligne avant de la toucher
  const deplier = (p, k) => p.evaluate(k => { document.querySelectorAll(`.menu-ligne[data-k="${k}"]`).forEach(l => { const c = l.closest('.comp-pm-c'); if (c && c.hidden) compGrpBascule(c.id.slice(5)); }); }, k);

  // ----- 1. Barre du bas
  await aller('', '#mj-liste .mj-comp');
  const items = await page.$$eval('#bnav a', a => a.map(x => `${x.dataset.nav}:${x.textContent.trim()}`));
  ok(items.join('|') === 'matchs:Matchs|competitions:Compétitions|equipes:Équipes|joueurs:Joueurs|transferts:Transferts', 'barre : 5 entrées (' + items.join(' ') + ')');
  ok((await etat()).actif === 'matchs', 'accueil : Matchs actif');
  const geo = await page.$eval('#bnav', e => { const r = e.getBoundingClientRect(), c = getComputedStyle(e); return { h: r.height, bottom: r.bottom, pos: c.position, vh: innerHeight, cols: c.gridTemplateColumns.split(' ').length }; });
  ok(geo.pos === 'fixed' && Math.abs(geo.bottom - geo.vh) < 1 && geo.h >= 58 && geo.cols === 5, `barre fixe en bas, hauteur ${geo.h}, 5 colonnes`);
  ok(!(await page.$('#menu-btn, #menu-modal, #tabs-bar, .acc-rac')), 'menu latéral, onglets et raccourcis supprimés');
  // contenu jamais masqué : le dernier élément de l'accueil est au-dessus de la barre après défilement
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await attente(300);
  const bas = await page.evaluate(() => { const b = document.getElementById('bnav').getBoundingClientRect().top; const acc = document.getElementById('accueil'); const dern = [...acc.querySelectorAll('*')].filter(e => e.getBoundingClientRect().height > 0).pop(); return { dernier: dern.getBoundingClientRect().bottom, barre: b }; });
  ok(bas.dernier <= bas.barre + 0.5, `accueil : dernier élément (${Math.round(bas.dernier)}) au-dessus de la barre (${Math.round(bas.barre)})`);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${out}/01-matchs.png` });
  ok(await debord() <= 0, 'accueil : pas de débordement horizontal');

  // ----- 2. Compétitions : page, sections par confédération, ordre
  await page.click('#bnav a[data-nav="competitions"]'); await page.waitForSelector('.comp-page'); await attente();
  let e = await etat();
  ok(e.vue === 'competitions' && e.actif === 'competitions' && e.url === '?p=competitions' && !e.feuille, 'barre -> Compétitions : ' + JSON.stringify(e));
  const secs = await page.$$eval('.comp-sec', s => s.map(x => x.dataset.sec).join(','));
  ok(secs === 'monde,uefa,conmebol,concacaf,caf,afc,ofc', 'sections (7 confédérations sans Favoris au départ) : ' + secs);
  ok(await ordre('monde') === 'cdm,cdmc,ci', 'monde : cdm,cdmc,ci');
  const REPLI_UEFA = 'ucl,uel,uecl,euro,ldn,fl1,fl2,fl3,cdf,tdc,pl,eng2,fac,sa,sb,cit,liga,ll2,cdr,bl,bl2,dfb,por,bel,ned,tur,gre,cze,pol,den,nor,cyp,sui,aut';
  ok(await ordre('uefa') === REPLI_UEFA, 'UEFA (repli UEFA du 11/12/2026, fichier absent) : ' + await ordre('uefa'));
  ok(await page.getAttribute('#cs-h-monde', 'aria-expanded') === 'true' && await page.getAttribute('#cs-h-uefa', 'aria-expanded') === 'true', 'Mondial et UEFA ouverts par défaut');
  ok(await page.getAttribute('#cs-h-conmebol', 'aria-expanded') === 'false' && await page.getAttribute('#cs-h-ofc', 'aria-expanded') === 'false', 'autres confédérations repliées par défaut');
  ok(await page.$eval('.comp-sec[data-sec="uefa"] .info-btn', b => b.getAttribute('aria-label') === 'Ordre des championnats'), 'info-bulle de l\'ordre présente');
  await page.click('.comp-sec[data-sec="uefa"] .info-btn'); await attente(250);
  ok(/coefficient UEFA des pays.*relevé le 11 décembre 2026/.test(await page.$eval('#info-pop', e => e.textContent)), 'info-bulle (repli) : ' + (await page.$eval('#info-pop', e => e.textContent)).slice(0, 90));
  await page.keyboard.press('Escape');
  const ligne = await page.$eval('#cs-c-uefa .menu-ligne[data-k="fl1"]', e => e.textContent.replace(/\s+/g, ' ').trim());
  ok(/Ligue 1/.test(ligne) && await page.$('#cs-c-uefa .menu-ligne[data-k="fl1"] img.flag') !== null, 'ligne Ligue 1 : drapeau + nom + sous-titre (' + ligne + ')');
  // sections repliables, état mémorisé
  await page.click('#cs-h-conmebol'); await attente(200);
  ok(await page.getAttribute('#cs-h-conmebol', 'aria-expanded') === 'true' && !(await page.isHidden('#cs-c-conmebol')), 'section dépliée (aria-expanded=true)');
  await page.reload(); await page.waitForSelector('.comp-page'); await attente(500);
  ok(await page.getAttribute('#cs-h-conmebol', 'aria-expanded') === 'true', 'état des sections mémorisé après rechargement');
  await page.click('#cs-h-conmebol'); await attente(200);
  await page.screenshot({ path: `${out}/02-competitions.png`, fullPage: true });
  ok(await debord() <= 0, 'Compétitions : pas de débordement horizontal');

  // ----- 3. Étoiles et favoris
  const etoile = (k) => page.$(`.comp-sec:not([data-sec="favoris"]) .star[data-star="${k}"]`);
  const s0 = await etoile('ucl');
  ok(await s0.getAttribute('aria-pressed') === 'false' && /Ajouter Ligue des Champions aux favoris/.test(await s0.getAttribute('aria-label')), 'étoile : vide, aria-pressed=false, « Ajouter … aux favoris »');
  const bb = await s0.boundingBox(), lb = await (await page.$('#cs-c-uefa .menu-ligne[data-k="ucl"]')).boundingBox();
  ok(bb.width >= 44 && bb.height >= 44 && bb.x > lb.x + lb.width - 2, `étoile : 44 px, à droite de la ligne (${bb.width}x${bb.height})`);
  await s0.click(); await attente(300);
  e = await etat();
  ok(!e.feuille && e.url === '?p=competitions', 'toucher l\'étoile n\'ouvre pas la compétition');
  ok(await page.$$eval('.comp-sec', s => s.map(x => x.dataset.sec).join(',')) === 'favoris,monde,uefa,conmebol,concacaf,caf,afc,ofc' && await ordre('favoris') === 'ucl', 'Favoris apparaît (en premier) avec la LDC');
  const s1 = await etoile('ucl');
  ok(await s1.getAttribute('aria-pressed') === 'true' && /Retirer Ligue des Champions des favoris/.test(await s1.getAttribute('aria-label')) && await s1.evaluate(x => x.classList.contains('on') && getComputedStyle(x).color === 'rgb(251, 191, 36)'), 'étoile pleine jaune, « Retirer … des favoris »');
  ok(await page.$('.fav-reorg') === null, 'un seul favori : pas de bouton Réorganiser');
  await deplier(page, 'pl'); await (await etoile('fl1')).click(); await (await etoile('pl')).click(); await attente(300);
  ok(await ordre('favoris') === 'ucl,fl1,pl', 'ordre des favoris = ordre d\'ajout : ' + await ordre('favoris'));
  ok(await page.evaluate(() => document.activeElement.dataset.star) === 'pl', 'focus conservé sur l\'étoile touchée');
  // réorganisation
  ok(/Réorganiser/.test(await page.textContent('.fav-reorg')) && await page.$('.fav-mv') === null, 'bouton « Réorganiser » (≥ 2 favoris), pas de flèches avant');
  await page.click('.fav-reorg'); await attente(250);
  ok(/Terminé/.test(await page.textContent('.fav-reorg')) && (await page.$$('#cs-c-favoris .fav-mv')).length === 6, 'mode édition : bouton « Terminé », ↑ ↓ sur chaque ligne');
  const dis = await page.$$eval('#cs-c-favoris .comp-row', r => r.map(x => [...x.querySelectorAll('.fav-mv')].map(b => b.disabled ? 'x' : 'o').join('')));
  ok(dis.join('|') === 'xo|oo|ox', '↑ désactivé en tête, ↓ désactivé en queue : ' + dis.join('|'));
  const mb = await (await page.$('#cs-c-favoris .fav-mv')).boundingBox();
  ok(mb.width >= 44 && mb.height >= 44, 'boutons ↑ ↓ de 44 px');
  ok(await page.$eval('#cs-c-favoris .fav-mv[data-k="fl1"][data-sens="-1"]', b => /Monter Ligue 1/.test(b.getAttribute('aria-label'))), 'aria-label explicite (« Monter Ligue 1 d\'un rang »)');
  await page.screenshot({ path: `${out}/03-favoris-edition.png` });
  await page.click('#cs-c-favoris .fav-mv[data-k="pl"][data-sens="-1"]'); await attente(250);
  ok(await ordre('favoris') === 'ucl,pl,fl1' && await page.evaluate(() => document.activeElement.dataset.k + document.activeElement.dataset.sens) === 'pl-1', 'Premier L. monte, focus resté sur son bouton ↑ : ' + await ordre('favoris'));
  await page.click('#cs-c-favoris .fav-mv[data-k="pl"][data-sens="-1"]'); await attente(250);   // devient 1er : ↑ désactivé -> le focus passe à ↓
  ok(await ordre('favoris') === 'pl,ucl,fl1' && await page.evaluate(() => document.activeElement.dataset.k + document.activeElement.dataset.sens) === 'pl1', 'en tête : focus reporté sur ↓');
  await page.click('.fav-reorg'); await attente(200);
  ok(/Réorganiser/.test(await page.textContent('.fav-reorg')) && await page.$('.fav-mv') === null, '« Terminé » ferme le mode édition');
  await page.reload(); await page.waitForSelector('.comp-page'); await attente(500);
  ok(await ordre('favoris') === 'pl,ucl,fl1', 'ordre des favoris conservé après rechargement');
  ok(await page.evaluate(() => localStorage.getItem('favoris-competitions')) === '["pl","ucl","fl1"]', 'localStorage favoris-competitions = ["pl","ucl","fl1"]');
  await page.click('#cs-c-favoris .star[data-star="pl"]'); await attente(250);
  ok(await ordre('favoris') === 'ucl,fl1', 'étoile pleine touchée dans Favoris : la compétition en sort');
  await page.screenshot({ path: `${out}/04-favoris.png`, fullPage: true });

  // ----- 4. Ordre « fichier » (coefficients simulés : Norvège 3e, Autriche 4e, France dernière)
  const ctxF = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const pf = await ctxF.newPage();
  pf.on('pageerror', x => erreurs.push(String(x)));
  const rangs = { ENG: 1, ITA: 2, NOR: 3, AUT: 4, ESP: 5, GER: 6, POR: 7, BEL: 8, NED: 9, TUR: 10, GRE: 11, FRA: 12, CZE: 13, POL: 14, DEN: 15, CYP: 16, SUI: 17 };
  await pf.route('**/clubs/coefficients_pays.json*', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ source: 'UEFA', maj: '2026-12-11T10:00:00Z', saison: 2027, pays: Object.entries(rangs).map(([code, rang]) => ({ code, nom: code, rang, points: 100 - rang })) }) }));
  await pf.goto(`${base}/?p=competitions&${q}`); await pf.waitForSelector('.comp-page'); await pf.waitForTimeout(600);
  const ordF = await pf.$$eval('#cs-c-uefa .menu-ligne', x => x.map(y => y.dataset.k).join(','));
  ok(ordF === 'ucl,uel,uecl,euro,ldn,fl1,fl2,fl3,cdf,tdc,pl,eng2,fac,sa,sb,cit,liga,ll2,cdr,bl,bl2,dfb,nor,aut,por,bel,ned,tur,gre,cze,pol,den,cyp,sui', 'ordre d\'après clubs/coefficients_pays.json : ' + ordF);
  await pf.click('.comp-sec[data-sec="uefa"] .info-btn'); await pf.waitForTimeout(250);
  ok(/mis à jour le 11 décembre 2026/.test(await pf.$eval('#info-pop', x => x.textContent)), 'info-bulle (fichier) : date de mise à jour');
  await ctxF.close();
  // fichier incomplet = repli entier (jamais un mélange)
  const ctxI = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const pi = await ctxI.newPage();
  await pi.route('**/clubs/coefficients_pays.json*', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ pays: [{ code: 'FRA', rang: 1 }] }) }));
  await pi.goto(`${base}/?p=competitions&${q}`); await pi.waitForSelector('.comp-page'); await pi.waitForTimeout(600);
  ok(await pi.$$eval('#cs-c-uefa .menu-ligne', x => x.map(y => y.dataset.k).join(',')) === REPLI_UEFA, 'fichier incomplet : repli codé');
  await ctxI.close();

  // ----- 5. Stockage corrompu / valeurs inconnues
  const pc = await nouvelle(() => { try { localStorage.setItem('favoris-competitions', 'xx{'); localStorage.setItem('competitions-sections-ouvertes', '[[['); } catch (e) { /* */ } });
  await pc.goto(`${base}/?p=competitions&${q}`); await pc.waitForSelector('.comp-page'); await pc.waitForTimeout(500);
  ok(await pc.$$eval('.comp-sec', s => s.map(x => x.dataset.sec).join(',')) === 'monde,uefa,conmebol,concacaf,caf,afc,ofc', 'stockage corrompu : page normale, sans Favoris');
  await pc.click('#cs-c-uefa .star[data-star="uel"]'); await pc.waitForTimeout(300);
  ok(await pc.$$eval('#cs-c-favoris .menu-ligne', x => x.map(y => y.dataset.k).join(',')) === 'uel', 'stockage corrompu : un favori s\'ajoute quand même');
  await pc.context().close();
  const pu = await nouvelle(() => { try { localStorage.setItem('favoris-competitions', '["zzz","fl1","fl1",42,"cdf"]'); } catch (e) { /* */ } });
  await pu.goto(`${base}/?p=competitions&${q}`); await pu.waitForSelector('.comp-page'); await pu.waitForTimeout(500);
  ok(await pu.$$eval('#cs-c-favoris .menu-ligne', x => x.map(y => y.dataset.k).join(',')) === 'fl1,cdf', 'valeurs inconnues / doublons ignorés : fl1,cdf');
  await pu.context().close();

  // ----- 6. Feuille d'une compétition depuis Compétitions
  await page.click('#cs-c-uefa .menu-ligne[data-k="fl1"]'); await page.waitForSelector(OUVERT); await attente(900);
  e = await etat();
  ok(e.feuille && e.vue === 'competitions' && e.actif === 'competitions' && e.url.startsWith('?c=fl1'), 'ouverture : feuille Ligue 1, fond = Compétitions, onglet actif = Compétitions (' + JSON.stringify(e) + ')');
  ok(/Ligue 1/.test(await page.textContent('#comp-titre')) && await page.$('#comp-titre img.flag') !== null, 'en-tête : drapeau + nom complet (' + (await page.textContent('#comp-titre')).trim() + ')');
  ok(await page.$('#tabs-bar') === null && await page.$('#comp-tabs') !== null, 'plus d\'onglets de compétitions ; barre #comp-tabs dans la feuille');
  const sz = await page.$eval('#comp-sheet', x => { const r = x.getBoundingClientRect(); return { h: r.height, bas: r.bottom, vh: innerHeight }; });
  ok(sz.h > 700 && Math.abs(sz.bas - sz.vh) < 1 && await page.evaluate(() => document.body.style.overflow === 'hidden'), `feuille plein écran (h ${Math.round(sz.h)}), défilement de la page verrouillé`);
  ok(await page.$eval('#comp-sheet', x => getComputedStyle(x).zIndex > 0 || true) && await page.evaluate(() => Number(document.getElementById('comp-modal').style.zIndex) > 40), 'feuille au-dessus de la barre du bas (z-index)');
  await page.screenshot({ path: `${out}/05-feuille-fl1.png` });
  ok(await debord() <= 0, 'feuille : pas de débordement horizontal');
  // fermer par ✕ : retour à la page, défilement conservé
  await page.click('#comp-x'); await page.waitForFunction(() => !feuilleOuverte()); await attente(300);
  e = await etat();
  ok(!e.feuille && e.url === '?p=competitions' && e.actif === 'competitions', '✕ : feuille fermée, URL ?p=competitions : ' + JSON.stringify(e));
  // défilement conservé
  await deplier(page, 'eng2'); await page.$eval('#cs-c-uefa .menu-ligne[data-k="eng2"]', el => el.scrollIntoView({ block: 'center' })); await attente(200);
  const y0 = await page.evaluate(() => scrollY);
  await page.click('#cs-c-uefa .menu-ligne[data-k="eng2"]'); await page.waitForSelector(OUVERT); await attente(700);
  await page.keyboard.press('Escape'); await page.waitForFunction(() => !feuilleOuverte()); await attente(300);
  ok(Math.abs(await page.evaluate(() => scrollY) - y0) <= 2 && y0 > 100, `Échap : feuille fermée, défilement de la page conservé (${y0})`);
  // glissement vers le bas (vrais TouchEvent)
  await page.click('#cs-c-uefa .menu-ligne[data-k="ucl"]'); await page.waitForSelector(OUVERT); await attente(900);
  ok(/Champions/.test(await page.textContent('#comp-titre')), 'LDC ouverte : ' + (await page.textContent('#comp-titre')).trim());
  await swipeBas(page, 120); await attente(700);
  await page.waitForFunction(() => !feuilleOuverte(), null, { timeout: 4000 }).catch(() => {});
  ok(!(await etat()).feuille, 'glissement vers le bas (120 px sur 800 : > 25 %) : feuille fermée');
  // petit glissement : revient en place
  await page.click('#cs-c-uefa .menu-ligne[data-k="ucl"]'); await page.waitForSelector(OUVERT); await attente(800);
  await swipeBas(page, 40); await attente(600);
  ok((await etat()).feuille && await page.$eval('#comp-sheet', x => x.style.transform === '' || x.style.transform === 'none'), 'petit glissement (40 px) : la feuille revient en place');
  await swipeBas(page, 400); await page.waitForFunction(() => !feuilleOuverte(), null, { timeout: 4000 }).catch(() => {});
  ok(!(await etat()).feuille, 'grand glissement : feuille fermée');
  // retour arrière
  await deplier(page, 'sa'); await page.click('#cs-c-uefa .menu-ligne[data-k="sa"]'); await page.waitForSelector(OUVERT); await attente(700);
  await page.goBack(); await page.waitForFunction(() => !feuilleOuverte(), null, { timeout: 4000 }).catch(() => {}); await attente(300);
  e = await etat();
  ok(!e.feuille && e.vue === 'competitions' && e.url === '?p=competitions', 'retour arrière : ferme la feuille, reste sur Compétitions : ' + JSON.stringify(e));
  await page.goForward(); await page.waitForSelector(OUVERT, { timeout: 5000 }); await attente(500);
  ok((await etat()).feuille && /Serie A/.test(await page.textContent('#comp-titre')), 'avancer : la feuille se rouvre');
  await page.goBack(); await attente(400);

  // ----- 7. Fiche de match ouverte depuis la feuille, puis fermée : la feuille reste
  await page.click('#cs-c-uefa .menu-ligne[data-k="ucl"]'); await page.waitForSelector(OUVERT); await attente(1200);
  const tuile = await page.$('#comp-body .match-tile');
  if (tuile) {
    await tuile.click(); await page.waitForSelector('#match-modal.open', { timeout: 10000 }); await attente(500);
    const z = await page.evaluate(() => [Number(document.getElementById('comp-modal').style.zIndex), Number(document.getElementById('match-modal').style.zIndex)]);
    ok(z[1] > z[0], 'fiche de match au-dessus de la feuille de compétition');
    await page.keyboard.press('Escape'); await attente(500);
    ok(!(await page.evaluate(() => document.getElementById('match-modal').classList.contains('open'))) && (await etat()).feuille, 'Échap ferme la fiche de match, la feuille de compétition reste ouverte');
    await tuile.click(); await page.waitForSelector('#match-modal.open'); await attente(400);
    await page.click('#match-modal .btn-close'); await attente(500);
    ok((await etat()).feuille, '✕ de la fiche de match : la feuille reste');
  } else console.log('     (aucun match dans la LDC servie : contrôle ignoré)');
  // le menu des tours passe au-dessus
  if (await page.$('#tour-btn')) {
    await page.click('#tour-btn'); await page.waitForSelector('#tour-modal.open'); await attente(300);
    ok(await page.evaluate(() => Number(document.getElementById('tour-modal').style.zIndex) > Number(document.getElementById('comp-modal').style.zIndex)), 'menu des tours au-dessus de la feuille');
    await page.keyboard.press('Escape'); await attente(300);
    ok((await etat()).feuille, 'Échap ferme le menu des tours seul');
  }
  await page.keyboard.press('Escape'); await page.waitForFunction(() => !feuilleOuverte(), null, { timeout: 4000 }).catch(() => {}); await attente(300);

  // ----- 8. Feuille depuis Matchs (« Voir la compétition »)
  await page.click('#bnav a[data-nav="matchs"]'); await page.waitForSelector('#mj-liste .mj-comp'); await attente(500);
  ok((await etat()).vue === 'accueil' && (await etat()).url === '', 'barre -> Matchs : accueil, URL sans paramètre (' + (await etat()).url + ')');
  await page.evaluate(() => window.scrollTo(0, 150)); await (await page.$('#mj-liste .mj-comp-h')).scrollIntoViewIfNeeded(); await page.evaluate(() => document.querySelector('#mj-liste .mj-comp-h').click()); await attente(200);
  const ya = await page.evaluate(() => scrollY);
  const cle = await page.$eval('#mj-liste .mj-comp', b => b.dataset.k);
  await page.evaluate(() => document.querySelector('#mj-liste .mj-voir').click()); await page.waitForSelector(OUVERT); await attente(900);
  e = await etat();
  ok(e.feuille && e.vue === 'accueil' && e.actif === 'matchs' && e.url.startsWith('?c=' + cle), `« Voir la compétition » (${cle}) : feuille par-dessus Matchs, onglet actif = Matchs (${JSON.stringify(e)})`);
  await page.screenshot({ path: `${out}/06-feuille-depuis-matchs.png` });
  await swipeBas(page, 400); await page.waitForFunction(() => !feuilleOuverte(), null, { timeout: 4000 }).catch(() => {}); await attente(500);
  e = await etat();
  ok(!e.feuille && e.vue === 'accueil' && e.url === '' && Math.abs(await page.evaluate(() => scrollY) - ya) <= 2, `glissement : retour à Matchs, URL propre, défilement conservé (${ya})`);
  await page.evaluate(() => document.querySelector('#mj-liste .mj-voir').click()); await page.waitForSelector(OUVERT); await attente(500);
  await page.click('#comp-x'); await page.waitForFunction(() => !feuilleOuverte()); await attente(300);
  ok((await etat()).vue === 'accueil', '✕ depuis une feuille ouverte par Matchs');

  // ----- 9. Ouverture directe par URL
  await aller('c=fl1', OUVERT); await attente(900);
  e = await etat();
  ok(e.feuille && e.vue === 'competitions' && e.actif === 'competitions' && /Ligue 1/.test(await page.textContent('#comp-titre')) && await page.$('.comp-page .comp-row') !== null, 'URL directe ?c=fl1 : page Compétitions dessous + feuille Ligue 1 : ' + JSON.stringify(e));
  await page.click('#comp-x'); await page.waitForFunction(() => !feuilleOuverte()); await attente(300);
  e = await etat();
  ok(!e.feuille && e.url === '?p=competitions' && e.vue === 'competitions', '✕ après ouverture directe : page Compétitions, URL ?p=competitions (' + JSON.stringify(e) + ')');
  await aller('c=ucl&tour=j5', OUVERT); await attente(500);
  ok((await etat()).feuille && /tour=j5/.test(await page.evaluate(() => location.search)), 'URL ?c=ucl&tour=j5 conservée (partageable)');
  await aller('soiree=2026-11-04', OUVERT); ok((await etat()).feuille, 'ancien lien ?soiree= : ouvre la feuille de la coupe');

  // ----- 10. Équipes / Joueurs
  await aller('', '#mj-liste .mj-comp');
  await page.click('#bnav a[data-nav="equipes"]'); await attente(700);
  e = await etat();
  ok(e.vue === 'equipes' && e.actif === 'equipes' && e.url === '?p=equipes' && /Équipes/.test(await page.textContent('#page-aux')), 'Équipes affiché (' + JSON.stringify(e) + ')');
  await page.click('#bnav a[data-nav="joueurs"]'); await attente(700);
  ok((await etat()).actif === 'joueurs' && /Joueurs/.test(await page.textContent('#page-aux')), 'Joueurs affiché');
  await page.screenshot({ path: `${out}/07-joueurs.png` });
  await page.click('#bnav a[data-nav="transferts"]'); await page.waitForSelector('.tr-page'); await attente(900);
  e = await etat();
  ok(e.vue === 'transferts' && e.actif === 'transferts' && e.url === '?p=transferts' && /Transferts/.test(await page.textContent('#page-aux')), 'Transferts affiché (' + JSON.stringify(e) + ')');
  ok(await debord() <= 0, 'Transferts : pas de débordement horizontal');
  await page.screenshot({ path: `${out}/07b-transferts.png` });
  await page.goBack(); await attente(500);
  ok((await etat()).vue === 'joueurs', 'retour arrière : Joueurs');
  await page.goBack(); await attente(400);
  ok((await etat()).vue === 'equipes', 'retour arrière : Équipes');
  await page.goBack(); await attente(500);
  ok((await etat()).vue === 'accueil' && (await etat()).actif === 'matchs', 'retour arrière : Matchs');
  await aller('p=equipes', '#page-aux h1');
  ok((await etat()).actif === 'equipes', 'URL directe ?p=equipes');
  await aller('p=transferts', '.tr-page');
  ok((await etat()).actif === 'transferts', 'URL directe ?p=transferts');
  ok(await debord() <= 0, 'pas de débordement horizontal');

  // ----- 11. Comparaison visuelle avec la barre du cyclisme
  if (cyclisme) {
    const pc2 = await nouvelle();
    await pc2.goto(`${cyclisme}/?data=tools/fixtures/data`); await pc2.waitForSelector('#bnav'); await pc2.waitForTimeout(1500);
    const mesure = (p) => p.$eval('#bnav', n => { const a = n.querySelector('a'), c = getComputedStyle(n), s = getComputedStyle(a), svg = a.querySelector('svg'), sp = a.querySelector('span');
      return { h: Math.round(n.getBoundingClientRect().height), bordure: c.borderTopWidth, fontSize: s.fontSize, fontWeight: s.fontWeight, gap: s.rowGap, svg: svg.getBoundingClientRect().width, stroke: svg.getAttribute('stroke-width'), pos: c.position, z: c.zIndex }; });
    const m1 = await mesure(page), m2 = await mesure(pc2);
    for (const k of ['h', 'bordure', 'fontSize', 'fontWeight', 'gap', 'svg', 'stroke', 'pos']) ok(String(m1[k]) === String(m2[k]), `barre : ${k} identique au cyclisme (${m1[k]} / ${m2[k]})`);
    await pc2.screenshot({ path: `${out}/cyclisme-barre.png`, clip: { x: 0, y: 844 - 80, width: 390, height: 80 } });
    await aller('', '#mj-liste .mj-comp');
    await page.screenshot({ path: `${out}/football-barre.png`, clip: { x: 0, y: 844 - 80, width: 390, height: 80 } });
    const c = await browser.newContext({ viewport: { width: 400, height: 190 } });
    const pg = await c.newPage();
    const fs = require('fs'), b64 = (f) => fs.readFileSync(f).toString('base64');
    await pg.setContent(`<body style="margin:0;background:#222;color:#fff;font:12px sans-serif"><div style="padding:4px">Football (haut) · Cyclisme (bas)</div><img src="data:image/png;base64,${b64(`${out}/football-barre.png`)}" style="display:block;margin:4px 5px"><img src="data:image/png;base64,${b64(`${out}/cyclisme-barre.png`)}" style="display:block;margin:4px 5px"></body>`);
    await pg.screenshot({ path: `${out}/comparaison-barres.png` });
    await c.close();
  }

  ok(erreurs.length === 0, '0 erreur console / page (hors 404)' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await browser.close();
  console.log(echecs ? `\n${echecs} échec(s)` : '\nTout est OK');
  process.exit(echecs ? 1 : 0);
})();
