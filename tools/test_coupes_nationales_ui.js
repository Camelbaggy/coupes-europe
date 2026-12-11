// Essai Playwright (390 x 844, tactile) des coupes nationales françaises : Coupe de France (cdf) et Trophée des champions (tdc).
// Usage : node tools/test_coupes_nationales_ui.js http://localhost:8801 /tmp/caps_cdf [donnees/]
// Le serveur sert le dépôt + /donnees/ (python tools/serveur_essai.py 8801 [cache] : Pages de donnees-football, coupes/ comprises) ;
// le troisième argument est la valeur de ?donnees= (par défaut « donnees/ »).
// Contrôles : sous-menu « France » du menu latéral (4 lignes, repli, état mémorisé, stockage corrompu), pages ?c=cdf / ?c=tdc (onglets du pays,
// menu des tours du plus récent au plus ancien, tours à venir, résultats, pas de classement ni de focus, fiche de match en flux réduit),
// barre « Cette édition | Éditions passées » (Trophée seulement), accueil (derniers résultats), direct (ESPN simulé : bloc, pastilles, pas d'appel
// à l'API core pour le momentum), 0 débordement horizontal, 0 erreur console (hors 404).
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
  const ouvert = () => page.evaluate(() => document.getElementById('menu-modal').classList.contains('open'));
  const ouvrirMenu = async () => { await page.click('#menu-btn'); await page.waitForSelector('#menu-modal.open'); await page.waitForTimeout(350); };
  const texte = (sel) => page.$eval(sel, e => e.textContent.replace(/\s+/g, ' ').trim());

  // 1. Sous-menu « France » du menu latéral
  await aller('', '#accueil .pm-liste');
  await ouvrirMenu();
  await page.click('#menu-h-championnats');
  ok(await page.isVisible('#menu-p-pays-fr'), 'section « Championnats majeurs » : sous-menu « France » présent');
  ok(/France/.test(await texte('#menu-p-pays-fr')) && await page.getAttribute('#menu-p-pays-fr', 'aria-expanded') === 'true', 'sous-menu France ouvert par défaut : ' + await texte('#menu-p-pays-fr'));
  ok(await page.$$eval('#menu-p-pays-fr img.flag', i => i.length === 1 && /\/fr\.png$/.test(i[0].src)), 'drapeau français devant « France »');
  ok(await page.getAttribute('#menu-p-pays-fr', 'aria-controls') === 'menu-pc-pays-fr' && await page.getAttribute('#menu-pc-pays-fr', 'role') === 'group', 'aria-controls / role=group');
  const lignesFr = await page.$$eval('#menu-pc-pays-fr .menu-ligne', e => e.map(x => x.dataset.k));
  ok(lignesFr.join(',') === 'fl1,fl2,cdf,tdc', '4 lignes dans France : ' + lignesFr.join(','));
  const simples = await page.$$eval('#menu-c-championnats > .menu-ligne', e => e.map(x => x.dataset.k));
  ok(simples.join(',') === 'pl,liga,sa,bl', 'autres championnats majeurs = lignes simples : ' + simples.join(','));
  const sousCdf = await texte('#menu-corps .menu-ligne[data-k="cdf"]');
  ok(/Coupe de France/.test(sousCdf) && /tour|finale/i.test(sousCdf), 'ligne Coupe de France : ' + sousCdf);
  const sousTdc = await texte('#menu-corps .menu-ligne[data-k="tdc"]');
  ok(/Trophée des champions/.test(sousTdc) && /Finale/.test(sousTdc), 'ligne Trophée des champions : ' + sousTdc);
  ok(await debord() <= 0, 'menu : pas de débordement horizontal');
  await page.screenshot({ path: `${out}/01-menu-france.png` });
  // Repli / dépli, état mémorisé
  await page.click('#menu-p-pays-fr');
  ok(await page.getAttribute('#menu-p-pays-fr', 'aria-expanded') === 'false' && !(await page.isVisible('#menu-corps .menu-ligne[data-k="cdf"]')), 'France repliée : lignes masquées');
  await page.screenshot({ path: `${out}/02-menu-france-replie.png` });
  await page.reload(); await page.waitForSelector('#accueil .pm-liste', { timeout: 25000 }); await ouvrirMenu();
  ok(await page.getAttribute('#menu-p-pays-fr', 'aria-expanded') === 'false', 'état replié mémorisé après rechargement');
  await page.click('#menu-p-pays-fr');
  ok(await page.getAttribute('#menu-p-pays-fr', 'aria-expanded') === 'true' && await page.isVisible('#menu-corps .menu-ligne[data-k="cdf"]'), 'France redépliée');
  await page.evaluate(() => localStorage.setItem('menu-sections-ouvertes', '{pas du json'));
  await page.reload(); await page.waitForSelector('#accueil .pm-liste', { timeout: 25000 }); await ouvrirMenu();
  await page.click('#menu-h-championnats');
  ok(await page.getAttribute('#menu-p-pays-fr', 'aria-expanded') === 'true', 'stockage corrompu : France ouverte par défaut');
  await page.evaluate(() => localStorage.removeItem('menu-sections-ouvertes'));
  // Navigation : Tab piégé, clic sur la ligne
  await page.focus('#menu-p-pays-fr');
  for (let i = 0; i < 3; i++) await page.keyboard.press('Tab');
  ok(await page.evaluate(() => document.getElementById('menu-panel').contains(document.activeElement)), 'focus clavier dans le panneau (sous-menu compris)');
  await page.click('#menu-corps .menu-ligne[data-k="cdf"]');
  await page.waitForSelector('#comp-view:not([hidden]) .match-tile', { timeout: 25000 });
  ok(new URL(page.url()).searchParams.get('c') === 'cdf' && !(await ouvert()), 'clic Coupe de France -> ?c=cdf, menu fermé');

  // 2. Page Coupe de France
  await page.waitForTimeout(600);
  const onglets = await page.$$eval('#tabs-bar .tab-btn', b => b.map(x => `${x.dataset.comp}${x.classList.contains('active') ? '*' : ''}`).join(','));
  ok(onglets === 'cdf*,pl,liga,sa,bl', 'onglet France déroulant (Coupe active) + 4 championnats : ' + onglets);
  ok(await page.$eval('#tabs-bar .tab-pays', e => e.dataset.comps) === 'fl1,fl2,cdf,tdc', 'onglet France : 4 compétitions');
  await page.click('#tabs-bar .tab-pays'); await page.waitForTimeout(200);
  const choix = await page.$$eval('#pays-pop .pays-pop-l', b => b.map(x => x.textContent.trim() + (x.getAttribute('aria-checked') === 'true' ? '*' : '')).join(' | '));
  ok(/Ligue 1 \| Ligue 2 \| Coupe de France\* \| Trophée des champions/.test(choix) && await page.getAttribute('#tabs-bar .tab-pays', 'aria-expanded') === 'true', 'liste déroulante : ' + choix);
  await page.screenshot({ path: `${out}/03b-onglet-france.png` });
  await page.keyboard.press('Escape'); await page.waitForTimeout(150);
  ok(await page.isHidden('#pays-pop') && await page.getAttribute('#tabs-bar .tab-pays', 'aria-expanded') === 'false', 'Échap ferme la liste');
  await page.click('#tabs-bar .tab-pays'); await page.click('#pays-pop .pays-pop-l:nth-child(2)');
  await page.waitForFunction(() => currentComp === 'fl2', null, { timeout: 25000 });
  ok(await page.$eval('#tabs-bar .tab-pays', e => e.dataset.comp === 'fl2' && e.classList.contains('active')), 'choix Ligue 2 : onglet France = Ligue 2');
  await page.waitForSelector('#comp-view:not([hidden]) .match-tile', { timeout: 25000 }); await page.waitForTimeout(800);
  await page.click('#tabs-bar .tab-pays'); await page.click('#pays-pop .pays-pop-l:nth-child(3)');
  await page.waitForFunction(() => currentComp === 'cdf', null, { timeout: 25000 });
  await page.waitForSelector('#comp-view:not([hidden]) .match-tile', { timeout: 25000 }); await page.waitForTimeout(400);
  ok(/France/.test(await texte('#espace-titre')), 'en-tête : ' + await texte('#espace-titre'));
  const tourTitre = await texte('#tour-btn .tour-t');
  ok(/tour|finale/i.test(tourTitre), 'tour par défaut : ' + tourTitre + ' · ' + await texte('#tour-btn .tour-d'));
  ok((await page.$$('#matches-grid-container .match-tile')).length > 5, 'résultats : ' + (await page.$$('#matches-grid-container .match-tile')).length + ' matchs');
  ok(await page.isHidden('#standings-section') && await page.isHidden('#focus-section'), 'ni classement ni focus clubs français');
  ok((await page.$$('#comp-view .is-fr, #comp-view .fr-badge-inline')).length === 0, 'aucun surlignage français');
  ok(await page.isHidden('#intl-nav') && await page.isHidden('#ligue-nav'), 'une seule édition : pas de barre « Cette édition | Éditions passées »');
  ok(await page.$$eval('#matches-grid-container .tile-team-name img.flag:not(.logo-club)', i => i.length) === 0, 'sans logo ESPN : aucune image (pas de drapeau de remplacement)');
  ok(await page.$$eval('#matches-grid-container .tile-team-name img.logo-club', i => i.length) > 0, 'avec logo ESPN : logo du club');
  ok(await debord() <= 0, 'cdf : pas de débordement horizontal');
  await page.screenshot({ path: `${out}/03-cdf.png` });
  // Menu des tours
  await page.click('#tour-btn'); await page.waitForSelector('#tour-modal.open'); await page.waitForTimeout(300);
  const tours = await page.$$eval('#tour-list .tour-opt', o => o.map(x => ({ id: x.dataset.id, t: x.querySelector('.tour-t').textContent.replace(/\s+/g, ' ').trim() })));
  console.log('     tours : ' + tours.map(t => t.t).join(' | '));
  const passes = tours.filter(t => !/à venir$/.test(t.t)).map(t => t.t);
  const iSept = passes.indexOf('7e tour'), iHuit = passes.indexOf('8e tour');
  ok(iHuit >= 0 && iSept > iHuit, 'tours joués du plus récent au plus ancien : ' + passes.join(' > '));
  const venir = await page.$$eval('#tour-list [role="group"]', g => g.map(x => x.querySelector('.tour-grp').textContent.trim()));
  ok(venir[0] === 'À venir' ? tours.some(t => /à venir$/.test(t.t)) : true, 'groupes du menu : ' + venir.join(' | '));
  ok(await page.$$eval('#tour-list .tour-opt[aria-selected="true"]', o => o.length) === 1, 'tour courant surligné (aria-selected)');
  await page.screenshot({ path: `${out}/04-cdf-tours.png` });
  // Choisir le 7e tour
  await page.click('#tour-list .tour-opt[data-id="7e-tour"]');
  await page.waitForFunction(() => /7e tour/.test(document.getElementById('tour-btn').textContent), null, { timeout: 15000 });
  await page.waitForTimeout(600);
  ok(new URL(page.url()).searchParams.get('tour') === '7e-tour', 'URL ?tour=7e-tour');
  ok((await page.$$('#matches-grid-container .match-tile')).length > 50, '7e tour : ' + (await page.$$('#matches-grid-container .match-tile')).length + ' matchs');
  await page.screenshot({ path: `${out}/05-cdf-7e-tour.png` });
  // Un tour à venir (programme)
  const futur = tours.find(t => /à venir$/.test(t.t));
  if (futur) {
    await page.click('#tour-btn'); await page.waitForSelector('#tour-modal.open'); await page.waitForTimeout(250);
    await page.click(`#tour-list .tour-opt[data-id="${futur.id}"]`);
    await page.waitForSelector('#prog-section:not([hidden]) .match-tile.prog', { timeout: 15000 });
    ok(await page.isHidden('#results-section'), 'tour à venir : programme sans résultats (' + futur.t + ')');
    ok(/Programme/.test(await texte('#prog-title')), 'tour à venir : section « Programme »');
    await page.screenshot({ path: `${out}/06-cdf-avenir.png` });
    await page.click('#tour-btn'); await page.waitForSelector('#tour-modal.open'); await page.waitForTimeout(250);
    await page.click('#tour-list .tour-opt[data-id="8e-tour"]'); await page.waitForTimeout(700);
  } else console.log('     (aucun tour à venir dans le programme publié : contrôle ignoré)');
  // Fiche de match en flux réduit : le premier match du 8e tour
  await page.waitForSelector('#matches-grid-container .match-tile', { timeout: 15000 });
  await page.click('#matches-grid-container .match-tile');
  await page.waitForSelector('#match-modal.open', { timeout: 10000 }); await page.waitForTimeout(500);
  ok(/tour|finale/i.test(await texte('#modal-round')) && !(await page.isHidden('#modal-round')), 'fiche de match : tour affiché (' + await texte('#modal-round') + ')');
  ok(/Coupe de France/.test(await texte('#modal-comp-label')), 'fiche de match : compétition (' + await texte('#modal-comp-label') + ')');
  const deroule = await texte('#modal-body-content');
  ok(/ESPN ne publie pas le déroulé/.test(deroule) && /ESPN ne publie pas le détail des buts/.test(await texte('#modal-body-content')) === false, 'Déroulé d\'un match sans détail : ' + deroule.slice(0, 140));
  ok(/Tirs au but : 4-3/.test(deroule) && /Stade/.test(deroule), 'Déroulé : stade et tirs au but affichés malgré l\'absence de détail');
  await page.screenshot({ path: `${out}/07-cdf-match-deroule.png` });
  await page.click('#match-modal .subtab-btn[data-view="lineups"]'); await page.waitForTimeout(300);
  ok(await page.$('#modal-body-content .pitch-container') !== null || /indisponibles/.test(await texte('#modal-body-content')), 'Compos : terrain ou « indisponibles »');
  await page.click('#match-modal .subtab-btn[data-view="stats"]'); await page.waitForTimeout(400);
  ok(/actions clés/.test(await texte('#modal-body-content')), 'Stats : message de flux réduit (pas de momentum) : ' + (await texte('#modal-body-content')).slice(0, 120));
  await page.screenshot({ path: `${out}/08-cdf-match-stats.png` });
  ok(await debord() <= 0, 'fiche de match : pas de débordement horizontal');
  await page.keyboard.press('Escape'); await page.waitForTimeout(300);
  // 3. Page Trophée des champions
  await aller('c=tdc', '#comp-view:not([hidden]) .match-tile');
  ok(await page.$$eval('#tabs-bar .tab-btn.active', b => b.length === 1 && b[0].dataset.comp === 'tdc' && b[0].classList.contains('tab-pays')), 'onglet France actif sur le Trophée');
  ok(/Finale/.test(await texte('#tour-btn .tour-t')), 'tdc : tour « Finale » (' + await texte('#tour-btn .tour-d') + ')');
  ok((await page.$$('#matches-grid-container .match-tile')).length === 1, 'tdc : un match dans l\'édition courante');
  ok(await page.isHidden('#standings-section') && await page.isHidden('#focus-section'), 'tdc : ni classement ni focus');
  ok(!(await page.isHidden('#intl-nav')) && await page.isHidden('#ligue-nav'), 'tdc : barre « Cette édition | Éditions passées » (2 éditions)');
  ok(/Cette édition/.test(await texte('#intl-nav')) && /Éditions passées/.test(await texte('#intl-nav')), 'tdc : libellés de la barre');
  await page.screenshot({ path: `${out}/10-tdc.png` });
  // Fiche détaillée (la finale 2026 a un déroulé, des compos et des stats d'équipe)
  await page.click('#matches-grid-container .match-tile');
  await page.waitForSelector('#match-modal.open', { timeout: 10000 }); await page.waitForTimeout(500);
  ok((await page.$$('#modal-body-content .event-row')).length > 3, 'tdc : déroulé détaillé (' + (await page.$$('#modal-body-content .event-row')).length + ' événements)');
  ok(!/ne publie pas le détail/.test(await texte('#modal-body-content')), 'tdc : pas de note « détail manquant » quand les buts sont complets');
  await page.screenshot({ path: `${out}/09-tdc-match-detail.png` });
  await page.click('#match-modal .subtab-btn[data-view="lineups"]'); await page.waitForTimeout(500);
  ok(await page.$('#modal-body-content .pitch-container .player-dot') !== null, 'tdc : compositions sur le terrain');
  await page.screenshot({ path: `${out}/09b-tdc-match-compos.png` });
  await page.click('#match-modal .subtab-btn[data-view="stats"]'); await page.waitForTimeout(400);
  ok(/actions clés/.test(await texte('#modal-body-content')) && (await page.$$('#modal-body-content .stat-row, #modal-body-content [class*="stat"]')).length > 0, 'tdc : stats d\'équipe + message de flux réduit');
  await page.keyboard.press('Escape'); await page.waitForTimeout(300);
  await page.click('#intl-nav button[data-lvue="histo"]');
  await page.waitForSelector('#hist-section:not([hidden]) .match-tile', { timeout: 15000 }); await page.waitForTimeout(400);
  ok(new URL(page.url()).searchParams.get('vue') === 'histo' && new URL(page.url()).searchParams.get('edition') === '2025', 'URL ?vue=histo&edition=2025');
  ok(await page.$$eval('#hn-sel option', o => o.map(x => x.value).join(',')) === '2025', 'éditions passées : 2025 seulement (la courante est « Cette édition »)');
  ok(await page.isHidden('#results-section') && await page.isHidden('#tour-bar'), 'vue Éditions passées : tour et résultats courants masqués');
  ok((await page.$$('#hn-corps details[open] .match-tile')).length === 1, 'édition 2025 : la finale du 8 janvier 2026');
  await page.screenshot({ path: `${out}/11-tdc-editions-passees.png` });
  await page.click('#hn-corps details[open] .match-tile');
  await page.waitForSelector('#match-modal.open', { timeout: 10000 }); await page.waitForTimeout(500);
  ok(/Trophée des champions/.test(await texte('#modal-comp-label')) && /Finale/.test(await texte('#modal-round')), 'fiche de match d\'une édition passée : ' + await texte('#modal-round'));
  await page.screenshot({ path: `${out}/12-tdc-match-2025.png` });
  await page.keyboard.press('Escape'); await page.waitForTimeout(300);
  await page.click('#intl-nav button[data-lvue="saison"]'); await page.waitForTimeout(500);
  ok(new URL(page.url()).searchParams.get('vue') === null && !(await page.isHidden('#results-section')), 'retour à « Cette édition »');
  await aller('c=tdc&vue=histo&edition=2025', '#hist-section:not([hidden]) .match-tile');
  ok(await page.$eval('#hn-sel', s => s.value) === '2025', 'lien direct ?vue=histo&edition=2025');
  await aller('c=cdf&vue=histo', '#comp-view:not([hidden]) .match-tile');
  ok(await page.isHidden('#hist-section') && !(await page.isHidden('#results-section')), 'cdf : ?vue=histo ignoré (une seule édition)');
  ok(await debord() <= 0, 'tdc / cdf : pas de débordement horizontal');

  // 4. Accueil : seules les coupes nationales ont des matchs (autres compétitions vidées) -> Derniers résultats les nomme
  const vide = await nouvelle();
  await vide.route(/championnats\/[^/]+\/[^/]+\/(index|programme)\.json/, r => r.fulfill({ status: 404, body: '' }));
  await vide.route(/internationales\//, r => r.fulfill({ status: 404, body: '' }));
  await vide.route(/soirees\/index\.json|clubs\/programme\.json/, r => r.fulfill({ status: 404, body: '' }));
  await vide.goto(`${base}/?${q}`); await vide.waitForSelector('#accueil .acc-bloc', { timeout: 25000 }); await vide.waitForTimeout(600);
  const blocs = await vide.$$eval('#accueil .acc-bloc-h b', b => b.map(x => x.textContent.replace(/\s+/g, ' ').trim()));
  ok(blocs.some(b => /Coupe de France|Trophée des champions/.test(b)), 'accueil : « Derniers résultats » inclut la coupe nationale (' + blocs.join(' | ') + ')');
  await vide.click('#accueil .acc-bloc-h');
  await vide.waitForSelector('#comp-view:not([hidden]) .match-tile', { timeout: 25000 });
  ok(/^(cdf|tdc)$/.test(new URL(vide.url()).searchParams.get('c')), 'accueil : « Voir tout » ouvre la coupe (' + new URL(vide.url()).search + ')');
  const prochains = await vide.evaluate(async () => { await afficherAccueil(); const r = prochainsMatchs([...LIGUE_MAJEURS]); return r ? [...new Set(r.ms.map(m => m.k))] : []; });
  ok(prochains.length === 0 || prochains.every(k => ['cdf', 'tdc'].includes(k)), 'prochains matchs : ' + (prochains.join(',') || 'aucun programmé') + ' (données publiées)');
  await vide.screenshot({ path: `${out}/13-accueil.png`, fullPage: false });
  await vide.close();

  // 5. En direct : ESPN simulé (Coupe de France)
  const dir = await nouvelle();
  const appelsCore = [];
  const maintenant = new Date().toISOString().replace(/\.\d+Z$/, 'Z');
  const evenement = { id: '99999', date: maintenant, status: { displayClock: "34'", type: { state: 'in', name: 'STATUS_FIRST_HALF', completed: false } },
    competitions: [{ competitors: [
      { homeAway: 'home', score: '1', team: { id: '111', displayName: 'Club Alpha', shortDisplayName: 'Alpha', abbreviation: 'ALP' } },
      { homeAway: 'away', score: '0', team: { id: '222', displayName: 'Club Beta', shortDisplayName: 'Beta', abbreviation: 'BET' } }] }] };
  await dir.route(/site\.web\.api\.espn\.com\/.*\/scoreboard/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
    body: JSON.stringify({ events: /fra\.coupe_de_france\//.test(r.request().url()) ? [evenement] : [] }) }));
  await dir.route(/sports\.core\.api\.espn\.com/, r => { appelsCore.push(r.request().url()); r.fulfill({ status: 404, body: '' }); });
  await dir.goto(`${base}/?${q}`); await dir.waitForSelector('#direct-accueil .acc-m', { timeout: 25000 });
  const ligneDirect = await dir.$eval('#direct-accueil', e => e.textContent.replace(/\s+/g, ' ').trim());
  ok(/Coupe de France/.test(ligneDirect) && /Alpha/.test(ligneDirect) && /Beta/.test(ligneDirect) && /En direct · 1 match/.test(ligneDirect), 'accueil : bloc « En direct » (' + ligneDirect.slice(0, 110) + ')');
  await dir.click('#menu-btn'); await dir.waitForSelector('#menu-modal.open'); await dir.waitForTimeout(350);
  await dir.click('#menu-h-championnats');
  const pastille = await dir.$eval('#menu-corps .menu-ligne[data-k="cdf"] .live-badge', e => e.textContent).catch(() => '');
  ok(pastille === 'En direct · 1', 'menu : pastille sur la ligne Coupe de France (' + pastille + ')');
  ok(await dir.$('#menu-corps .menu-ligne[data-k="tdc"] .live-badge') === null && await dir.$('#menu-p-pays-fr .live-badge') === null, 'menu : pas de pastille ailleurs ; sous-menu ouvert : pas de pastille sur l\'en-tête');
  await dir.click('#menu-p-pays-fr');
  const pastillePays = await dir.$eval('#menu-p-pays-fr .live-badge', e => e.textContent).catch(() => '');
  ok(pastillePays === 'En direct · 1', 'sous-menu France replié : total des matchs en direct (' + pastillePays + ')');
  await dir.screenshot({ path: `${out}/14-menu-direct.png` });
  await dir.click('#menu-p-pays-fr'); await dir.click('#menu-corps .menu-ligne[data-k="cdf"]');
  await dir.waitForSelector('#direct-section .acc-m', { timeout: 25000 });
  ok(await dir.$eval('#tabs-bar .tab-pays', e => e.classList.contains('live')), 'onglet France : point rouge en direct');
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
