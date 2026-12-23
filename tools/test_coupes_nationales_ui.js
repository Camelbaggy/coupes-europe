// Essai Playwright (390 x 844, tactile) des coupes nationales françaises : Coupe de France (cdf) et Trophée des champions (tdc).
// Usage : node tools/test_coupes_nationales_ui.js http://localhost:8801 /tmp/caps_cdf [donnees/]
// Le serveur sert le dépôt + /donnees/ (python tools/serveur_essai.py 8801 [cache] : Pages de donnees-football, coupes/ comprises) ;
// le troisième argument est la valeur de ?donnees= (par défaut « donnees/ »).
// Contrôles : coupes nationales dans le sous-menu France de la page Compétitions, feuilles ?c=cdf / ?c=tdc (onglet Matchs : sections par tour, résultats,
// niveaux, pas de classement ni de focus, fiche de match en flux réduit), onglet Historique du Trophée (édition passée), onglet Matchs par jour, direct
// (ESPN simulé : bloc, pastilles, pas d'appel à l'API core pour le momentum), 0 débordement horizontal, 0 erreur console (hors 404).
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8801';
  const out = process.argv[3] || '/tmp/caps_cdf';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const nouvelle = async () => {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return page;
  };
  const erreurs = [];
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const page = await nouvelle();
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - 390);
  const aller = async (qs, sel) => { await page.goto(`${base}/?${qs}${qs ? '&' : ''}${q}`); await page.waitForSelector(sel, { timeout: 25000 }); await page.waitForTimeout(700); };
  const texte = (sel) => page.$eval(sel, e => e.textContent.replace(/\s+/g, ' ').trim());

  // 1. Page Compétitions : les coupes nationales françaises sont dans le sous-menu France (après la Ligue 1 et la Ligue 2)
  await aller('p=competitions', '.comp-page .menu-ligne');
  const champ = await page.$$eval('#cg-c-uefa-fr .menu-ligne', e => e.map(x => x.dataset.k));
  ok(champ.join(',') === 'fl1,fl2,fl3,cdf,tdc', 'sous-menu France : Ligue 1, Ligue 2, Ligue 3, Coupe de France, Trophée des champions : ' + champ.join(','));
  const sousCdf = await texte('.menu-ligne[data-k="cdf"]');
  ok(/Coupe de France/.test(sousCdf) && /tour|finale/i.test(sousCdf), 'ligne Coupe de France : ' + sousCdf);
  const sousTdc = await texte('.menu-ligne[data-k="tdc"]');
  ok(/Trophée des champions/.test(sousTdc) && /Finale/.test(sousTdc), 'ligne Trophée des champions : ' + sousTdc);
  ok(await debord() <= 0, 'page Compétitions : pas de débordement horizontal');
  await page.screenshot({ path: `${out}/01-competitions.png` });
  await page.click('.menu-ligne[data-k="cdf"]');
  await page.waitForSelector('#comp-tabs .subtab-btn.active', { timeout: 25000 });
  await page.click('#comp-tabs [data-cp=matchs]');   // l'Aperçu (notes, équipe type) est l'onglet par défaut quand le fichier le permet
  await page.waitForSelector('#mt-liste .mj-m', { timeout: 25000 });
  ok(new URL(page.url()).searchParams.get('c') === 'cdf' && await page.evaluate(() => feuilleOuverte()), 'clic Coupe de France -> ?c=cdf, feuille ouverte');

  // 2. Page Coupe de France
  await page.waitForTimeout(600);
  ok(/Coupe de France/.test(await texte('#comp-titre')), 'en-tête de la feuille : ' + await texte('#comp-titre'));
  const secOuverte = await texte('#mt-liste .mt-s .mj-comp-h[aria-expanded="true"]');
  ok(/tour|finale/i.test(secOuverte), 'tour ouvert par défaut : ' + secOuverte);
  ok((await page.$$('#mt-liste .mj-m')).length > 5, 'résultats : ' + (await page.$$('#mt-liste .mj-m')).length + ' matchs');
  ok(await page.$('#comp-tabs [data-cp=classement]') === null, 'pas d\'onglet Classement (élimination directe)');
  ok((await page.$$('#cp-matchs .is-fr, #cp-matchs .fr-badge-inline')).length === 0, 'aucun surlignage français');
  ok(await page.$('#comp-tabs') !== null && await page.$('#comp-tabs [data-cp=matchs].active') !== null, 'barre #comp-tabs avec Matchs actif');
  ok(await page.$$eval('#mt-liste .mj-m img.flag:not(.logo-club)', i => i.length) === 0, 'sans logo ESPN : aucune image (pas de drapeau de remplacement)');
  ok(await page.$$eval('#mt-liste .mj-m img.logo-club', i => i.length) > 0, 'avec logo ESPN : logo du club');
  ok(await debord() <= 0, 'cdf : pas de débordement horizontal');
  await page.screenshot({ path: `${out}/03-cdf.png` });
  // Accordéons des tours (#mt-liste .mt-s)
  const tours = await page.$$eval('#mt-liste .mt-s .mj-comp-h', bs => bs.map(b => b.querySelector('b').textContent.trim()));
  console.log('     tours : ' + tours.join(' | '));
  const iSept = tours.indexOf('7e tour'), iHuit = tours.indexOf('8e tour');
  ok(iHuit >= 0 && iSept >= 0, '7e tour et 8e tour présents : ' + tours.join(' | '));
  // Ouvrir tous les tours non encore ouverts (dont le 7e tour) pour vérifier les niveaux
  await page.evaluate(() => document.querySelectorAll('#mt-liste .mt-s .mj-comp-h[aria-expanded="false"]').forEach(b => b.click()));
  await page.waitForTimeout(800);
  const niveaux = await page.$$eval('#mt-liste .mj-m .niv', e => e.map(x => x.textContent.trim()));
  ok(niveaux.length > 50, 'niveau : ' + niveaux.length + ' badges dans les résultats');
  ok(niveaux.every(n => /^(L[1-3]|N[1-3]|R[1-9]|D[1-9])$/.test(n)), 'niveau : codes seuls (' + [...new Set(niveaux)].sort().join(' ') + ')');
  const couleurNiv = await page.$eval('#mt-liste .niv', e => { const c = getComputedStyle(e), n = getComputedStyle(e.parentElement); return { c: c.color, n: n.color, taille: parseFloat(c.fontSize), tn: parseFloat(n.fontSize) }; });
  ok(couleurNiv.c !== couleurNiv.n && couleurNiv.taille < couleurNiv.tn, 'niveau : texte atténué et plus petit que le nom (' + JSON.stringify(couleurNiv) + ')');
  ok(await debord() <= 0, 'niveau : pas de débordement horizontal');
  // Fiche de match en flux réduit : premier match joué du 8e tour
  const tuile8e = await page.$(`#mt-c-${iHuit} .mj-m[data-t=fichier]`) || await page.$('#mt-liste .mj-m[data-t=fichier]');
  await tuile8e.scrollIntoViewIfNeeded();
  await tuile8e.click();
  await page.waitForSelector('#match-modal.open', { timeout: 10000 }); await page.waitForTimeout(500);
  ok(/tour|finale/i.test(await texte('#modal-round')) && !(await page.isHidden('#modal-round')), 'fiche de match : tour affiché (' + await texte('#modal-round') + ')');
  ok(/Coupe de France/.test(await texte('#modal-comp-label')), 'fiche de match : compétition (' + await texte('#modal-comp-label') + ')');
  const deroule = await texte('#modal-body-content');
  ok(/ESPN ne publie pas le détail|Stade/.test(deroule), 'Déroulé d\'un match de CdF : ' + deroule.slice(0, 140));
  await page.screenshot({ path: `${out}/07-cdf-match-deroule.png` });
  const nivEntete = await page.$$eval('#modal-home-name .niv, #modal-away-name .niv', e => e.map(x => x.textContent.trim()));
  ok(nivEntete.length >= 1 && nivEntete.every(n => /^(L[1-3]|N[1-3]|R[1-9]|D[1-9])$/.test(n)), 'niveau : en-tête de la fiche de match (' + nivEntete.join(', ') + ')');
  await page.click('#match-modal .subtab-btn[data-view="lineups"]'); await page.waitForTimeout(300);
  ok(await page.$('#modal-body-content .pitch-container') !== null || /indisponibles/.test(await texte('#modal-body-content')), 'Compos : terrain ou « indisponibles »');
  await page.click('#match-modal .subtab-btn[data-view="stats"]'); await page.waitForTimeout(400);
  ok(/actions clés/.test(await texte('#modal-body-content')), 'Stats : message de flux réduit (pas de momentum) : ' + (await texte('#modal-body-content')).slice(0, 120));
  await page.screenshot({ path: `${out}/08-cdf-match-stats.png` });
  ok(await debord() <= 0, 'fiche de match : pas de débordement horizontal');
  await page.keyboard.press('Escape'); await page.waitForTimeout(300);

  // 3. Page Trophée des champions
  await aller('c=tdc&onglet=matchs', '#mt-liste .mj-m');
  ok(/Trophée des champions/.test(await texte('#comp-titre')), 'feuille Trophée : ' + await texte('#comp-titre'));
  ok(/Finale/.test(await texte('#mt-liste .mt-s .mj-comp-h')), 'tdc : tour « Finale »');
  ok((await page.$$('#mt-liste .mj-m')).length === 1, 'tdc : un match dans l\'édition courante');
  ok(await page.$('#comp-tabs [data-cp=classement]') === null, 'tdc : pas de classement');
  ok(await page.$('#comp-tabs [data-cp=histo]') !== null, 'tdc : onglet Historique disponible');
  await page.screenshot({ path: `${out}/10-tdc.png` });
  // Fiche détaillée
  await page.click('#mt-liste .mj-m');
  await page.waitForSelector('#match-modal.open', { timeout: 10000 }); await page.waitForTimeout(500);
  ok((await page.$$('#modal-body-content .event-row')).length > 3, 'tdc : déroulé détaillé (' + (await page.$$('#modal-body-content .event-row')).length + ' événements)');
  ok(!/ne publie pas le détail/.test(await texte('#modal-body-content')), 'tdc : pas de note « détail manquant » quand les buts sont complets');
  await page.screenshot({ path: `${out}/09-tdc-match-detail.png` });
  await page.click('#match-modal .subtab-btn[data-view="lineups"]'); await page.waitForTimeout(500);
  ok(await page.$('#modal-body-content .pitch-container .player-dot') !== null, 'tdc : compositions sur le terrain');
  await page.screenshot({ path: `${out}/09b-tdc-match-compos.png` });
  await page.click('#match-modal .subtab-btn[data-view="stats"]'); await page.waitForTimeout(400);
  ok(/actions clés|graphique de pression/.test(await texte('#modal-body-content')) && (await page.$$('#modal-body-content .st-row, #modal-body-content .poss')).length > 0, 'tdc : stats d\'équipe + message de flux réduit');
  await page.keyboard.press('Escape'); await page.waitForTimeout(300);
  await page.click('#comp-tabs [data-cp=histo]');
  await page.waitForSelector('#hist-section:not([hidden]) #hn-sel', { timeout: 15000 }); await page.waitForTimeout(400);
  ok(await page.$$eval('#hn-sel option', o => o.map(x => x.value).join(',')) === 'general,2025', 'historique tdc : Général + 2025');
  await page.selectOption('#hn-sel', '2025');
  await page.waitForSelector('#hn-corps details[open] .match-tile', { timeout: 15000 });
  ok(new URL(page.url()).searchParams.get('edition') === '2025', 'URL ?edition=2025');
  ok(await page.isHidden('#cp-matchs'), 'vue Historique : Matchs masqué');
  ok((await page.$$('#hn-corps details[open] .match-tile')).length === 1, 'édition 2025 : la finale du 8 janvier 2026');
  await page.screenshot({ path: `${out}/11-tdc-editions-passees.png` });
  await page.click('#hn-corps details[open] .match-tile');
  await page.waitForSelector('#match-modal.open', { timeout: 10000 }); await page.waitForTimeout(500);
  ok(/Trophée des champions/.test(await texte('#modal-comp-label')) && /Finale/.test(await texte('#modal-round')), 'fiche de match d\'une édition passée : ' + await texte('#modal-round'));
  await page.screenshot({ path: `${out}/12-tdc-match-2025.png` });
  await page.keyboard.press('Escape'); await page.waitForTimeout(300);
  await page.click('#comp-tabs [data-cp=matchs]'); await page.waitForTimeout(500);
  ok(await page.isHidden('#cp-histo') && !(await page.isHidden('#cp-matchs')), 'retour à Matchs');
  await aller('c=tdc&vue=histo&edition=2025', '#hist-section:not([hidden]) .match-tile');
  ok(await page.$eval('#hn-sel', s => s.value) === '2025', 'lien direct ?vue=histo&edition=2025');
  ok(await debord() <= 0, 'tdc / cdf : pas de débordement horizontal');

  // 4. Onglet Matchs : seules les coupes nationales ont des matchs ce jour-là (autres compétitions vidées) -> la coupe est listée (jour du dernier fichier de la Coupe de France)
  const vide = await nouvelle();
  await vide.route(/championnats\/agrege_matchs\.json|championnats\/[^/]+\/[^/]+\/(index|programme)\.json/, r => r.fulfill({ status: 404, body: '' }));
  await vide.route(/internationales\//, r => r.fulfill({ status: 404, body: '' }));
  await vide.route(/soirees\/index\.json|clubs\/programme\.json/, r => r.fulfill({ status: 404, body: '' }));
  await vide.goto(`${base}/?j=2026-11-28&${q}`); await vide.waitForSelector('#mj-liste .mj-comp', { timeout: 25000 }); await vide.waitForTimeout(600);
  const blocs = await vide.$$eval('#mj-liste .mj-comp-h .mj-txt b', b => b.map(x => x.textContent.replace(/\s+/g, ' ').trim()));
  ok(blocs.length > 0 && blocs.every(b => /Coupe de France|Trophée des champions|FA Cup|DFB-Pokal|Coppa Italia|Copa del Rey/.test(b)), 'onglet Matchs : seule la coupe nationale est listée (' + blocs.join(' | ') + ')');
  await vide.click('#mj-liste .mj-comp-h'); await vide.click('#mj-liste .mj-voir');
  await vide.waitForSelector('#comp-tabs [data-cp=matchs]', { timeout: 25000 });
  await vide.click('#comp-tabs [data-cp=matchs]');
  await vide.waitForSelector('#mt-liste .mj-m', { timeout: 25000 });
  ok(/^(cdf|tdc|fac|dfb|cit|cdr)$/.test(new URL(vide.url()).searchParams.get('c')), 'onglet Matchs : « Voir la compétition » ouvre la coupe (' + new URL(vide.url()).search + ')');
  await vide.screenshot({ path: `${out}/13-accueil.png`, fullPage: false });
  await vide.close();

  // 5. En direct : ESPN simulé (Coupe de France)
  const dir = await nouvelle();
  const appelsCore = [];
  await dir.clock.setFixedTime(new Date('2026-12-23T19:00:00Z'));
  const maintenant = '2026-12-23T18:25:00Z';
  const evenement = { id: '99999', date: maintenant, status: { displayClock: "34'", type: { state: 'in', name: 'STATUS_FIRST_HALF', completed: false } },
    competitions: [{ competitors: [
      { homeAway: 'home', score: '1', team: { id: '111', displayName: 'Club Alpha', shortDisplayName: 'Alpha', abbreviation: 'ALP' } },
      { homeAway: 'away', score: '0', team: { id: '222', displayName: 'Club Beta', shortDisplayName: 'Beta', abbreviation: 'BET' } }] }] };
  await dir.route(/site\.web\.api\.espn\.com\/.*\/scoreboard/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
    body: JSON.stringify({ events: /fra\.coupe_de_france\//.test(r.request().url()) ? [evenement] : [] }) }));
  await dir.route(/sports\.core\.api\.espn\.com/, r => { appelsCore.push(r.request().url()); r.fulfill({ status: 404, body: '' }); });
  await dir.goto(`${base}/?${q}`); await dir.waitForSelector('#mj-liste .mj-comp[data-k="cdf"] .live-badge', { timeout: 25000 });
  await dir.click('#mj-direct'); await dir.waitForTimeout(400);
  const ligneDirect = await dir.$eval('#mj-liste', e => e.textContent.replace(/\s+/g, ' ').trim());
  ok(/Coupe de France/.test(ligneDirect) && /Alpha/.test(ligneDirect) && /Beta/.test(ligneDirect) && /En direct · 1/.test(ligneDirect), 'onglet Matchs, filtre En direct (' + ligneDirect.slice(0, 110) + ')');
  await dir.goto(`${base}/?p=competitions&${q}`); await dir.waitForSelector('.comp-page .menu-ligne', { timeout: 25000 }); await dir.waitForTimeout(900);
  const pastille = await dir.$eval('.menu-ligne[data-k="cdf"] .live-badge', e => e.textContent).catch(() => '');
  ok(pastille === 'En direct · 1', 'page Compétitions : pastille sur la ligne Coupe de France (' + pastille + ')');
  ok(await dir.$('.menu-ligne[data-k="tdc"] .live-badge') === null, 'pas de pastille ailleurs');
  await dir.screenshot({ path: `${out}/14-competitions-direct.png` });
  await dir.click('.menu-ligne[data-k="cdf"]');
  await dir.waitForSelector('#comp-tabs .subtab-btn.active', { timeout: 25000 });
  await dir.click('#comp-tabs [data-cp=matchs]');   // le bloc en direct est en tête de l'onglet Matchs
  await dir.waitForSelector('#direct-section .acc-m', { timeout: 25000 });
  await dir.screenshot({ path: `${out}/15-cdf-direct.png` });
  const mom = await dir.evaluate(async () => {
    const n = { home_team: { espn_id: '111' }, away_team: { espn_id: '222' }, finished: false };
    await momentumDirect('cdf', '99999', n, { items: new Map(), tours: 0 }, null);
    await momentumDirect('tdc', '99998', n, { items: new Map(), tours: 0 }, null);
    return { etat: n.momentum_etat, reduit: FLUX_REDUIT_CLES.has('cdf') && FLUX_REDUIT_CLES.has('tdc'), slugs: [SLUG_ESPN.cdf, SLUG_ESPN.tdc] };
  });
  ok(mom.reduit && mom.etat === 'reduit' && mom.slugs.join() === 'fra.coupe_de_france,fra.super_cup', 'SLUG_ESPN + FLUX_REDUIT_CLES : ' + JSON.stringify(mom));
  ok(appelsCore.length === 0, 'aucun appel à l\'API core ESPN (flux réduit) : ' + appelsCore.length);
  await dir.close();

  ok(erreurs.length === 0, 'aucune erreur console' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await browser.close();
  console.log(echecs ? `${echecs} échec(s)` : 'Tout est vert');
  process.exit(echecs ? 1 : 0);
})();
