// Essai Playwright (390 x 844, tactile) de l'onglet Matchs : navigation par jour (11/12/2026).
// Usage : node tools/test_matchs_ui.js http://localhost:8803 /tmp/caps_matchs [donnees/]
// Le serveur sert le dépôt + /donnees/ (python tools/serveur_essai.py 8803 [cache]). « Aujourd'hui » est fixé par l'horloge de Playwright
// (setFixedTime : 2026-12-11 20:30 Paris pour la plupart des contrôles, 2026-12-17 pour le rapprochement des coupes d'Europe) ; ESPN est simulé par interception.
// Indépendance de la date réelle (22/12/2026) : les jours PASSÉS contrôlés sont des fichiers publiés immuables (soirées, jours de championnat) ; les jours À VENIR
// (programmes, qui perdent leurs matchs passés) sont CHOISIS dynamiquement dans les programmes publiés (`prochainJour`), jamais figés dans l'essai.
// Contrôles : libellés (Aujourd'hui / Hier / Demain / date, année si autre année), flèches, glissement (seuils), sélecteur de date (aucune borne :
// date lointaine passée ou future, « Aucun match ce jour-là »), ?j= sans entrée d'historique, sections enroulées par défaut puis dépliées, ordre (favoris),
// jours futurs (programmes), fiches de match terminées depuis un jour passé (coupes d'Europe, championnat, Coupe de France, Ligue des nations),
// tirs au but, squelette et jeton (chargement dépassé ignoré), filtre « En direct » (visible seulement aujourd'hui, sections dépliées, matchs en
// cours seuls), superposition ESPN (identifiant ; équipes + heure ; match à part sans correspondance sûre), actualisation sans perte d'état,
// ouverture d'un match en direct, 0 débordement horizontal, 0 erreur console (hors 404).
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8803';
  const out = process.argv[3] || '/tmp/caps_matchs';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const erreurs = [];
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const jsonEspn = (events) => ({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify({ events }) });

  // Nouvelle page à l'heure fixée ; `espn` = { slug: [événements] } (absent = aucun match), `resume` = réponse du résumé d'un match
  async function nouvelle(heure, espn = {}, resume = null) {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    await page.clock.setFixedTime(new Date(heure));
    page.espn = espn;
    // Essai du football seul : le bloc « Cyclisme » (essayé par test_multisport_ui.js) n'a pas de calendrier ici, et rien n'est lu sur le réseau
    await page.route(/courses-cyclistes/, r => r.fulfill({ status: 404, body: '', headers: { 'access-control-allow-origin': '*' } }));
    page.appelsCore = [];
    await page.route(/site\.web\.api\.espn\.com\/.*\/scoreboard/, r => { const m = /\/soccer\/([^/]+)\/scoreboard/.exec(r.request().url()); return r.fulfill(jsonEspn(page.espn[m && m[1]] || [])); });
    await page.route(/site\.web\.api\.espn\.com\/.*\/summary/, r => resume ? r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify(resume) }) : r.fulfill({ status: 404, body: '' }));
    await page.route(/sports\.core\.api\.espn\.com/, r => { page.appelsCore.push(r.request().url()); r.fulfill({ status: 404, body: '' }); });
    return page;
  }
  const debord = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const aller = async (page, qs) => {
    await page.goto(`${base}/?${qs ? qs + '&' : ''}${q}`);
    await page.waitForSelector('#mj-liste .mj-comp, #mj-liste .empty-state', { timeout: 40000 });
    await sleep(500);
  };
  const get = async (chemin) => { try { const r = await fetch(`${base}/${chemin}`); return r.ok ? await r.json() : null; } catch (e) { return null; } };
  const aujourdhuiReel = new Date().toISOString().slice(0, 10);
  // Premier jour À VENIR (>= date réelle) d'un programme publié : { jour, tour } ou null
  const prochainJour = (matchs) => { const m = (matchs || []).filter(x => x.date && x.date.slice(0, 10) >= aujourdhuiReel).sort((a, b) => (a.debut || a.date).localeCompare(b.debut || b.date))[0]; return m ? { jour: m.date.slice(0, 10), tour: m.tour || '' } : null; };
  const attendreDate = (page, iso) => page.waitForFunction((j) => new URL(location.href).searchParams.get('j') === j && !document.getElementById('mj-liste').getAttribute('aria-busy') && !document.querySelector('#mj-liste .mj-sk'), iso, { timeout: 25000 });
  const lib = (page) => page.$eval('#mj-lib-t', e => e.textContent.trim());
  const jourUrl = (page) => new URL(page.url()).searchParams.get('j');
  const sections = (page) => page.$$eval('#mj-liste .mj-comp', s => s.map(x => ({ k: x.dataset.k, nom: x.querySelector('.mj-txt b').textContent.trim(), sous: (x.querySelector('.mj-txt small') || {}).textContent || '',
    n: Number(x.querySelector('.mj-n').textContent), ouvert: x.querySelector('.mj-comp-h').getAttribute('aria-expanded') === 'true', live: (x.querySelector('.live-badge') || {}).textContent || '' })));
  const attendreJour = (page, texte) => page.waitForFunction((t) => document.getElementById('mj-lib-t').textContent.trim() === t && !document.getElementById('mj-liste').getAttribute('aria-busy'), texte, { timeout: 20000 });
  const attendreListe = async (page) => { await page.waitForFunction(() => !document.getElementById('mj-liste').getAttribute('aria-busy') && !document.querySelector('#mj-liste .mj-sk'), null, { timeout: 30000 }); await sleep(250); };
  async function glisser(page, x0, x1, y0, y1 = y0) {
    await page.evaluate(async ([x0, x1, y0, y1]) => {
      const el = document.elementFromPoint(x0, y0) || document.getElementById('mj-liste');
      const t = (x, y) => new Touch({ identifier: 1, target: el, clientX: x, clientY: y, pageX: x, pageY: y });
      const ev = (type, x, y, fin) => el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: fin ? [] : [t(x, y)], changedTouches: [t(x, y)], targetTouches: fin ? [] : [t(x, y)] }));
      ev('touchstart', x0, y0);
      for (let i = 1; i <= 6; i++) { ev('touchmove', x0 + (x1 - x0) * i / 6, y0 + (y1 - y0) * i / 6); await new Promise(r => setTimeout(r, 16)); }
      ev('touchend', x1, y1, true);
    }, [x0, x1, y0, y1]);
    await sleep(400);
  }

  // ---------------------------------------------------------------- A. Navigation par jour (vendredi 11/12/2026, 21 h 30 Paris)
  const A = await nouvelle('2026-12-11T20:30:00Z');
  await aller(A, '');
  ok(await lib(A) === 'Aujourd\'hui', 'libellé initial : « Aujourd\'hui »');
  ok(await A.isVisible('#mj-direct') && /En direct/.test(await A.$eval('#mj-direct', e => e.textContent)), 'pastille « En direct » visible aujourd\'hui');
  ok(await A.$eval('#mj-direct', e => e.getAttribute('aria-pressed')) === 'false', 'pastille : aria-pressed = false au départ');
  const hPastille = await A.$eval('#mj-direct', e => e.getBoundingClientRect().height), hFl = await A.$eval('#mj-prec', e => e.getBoundingClientRect().height);
  ok(hPastille >= 44 && hFl >= 44, `cibles >= 44 px (pastille ${Math.round(hPastille)}, flèche ${Math.round(hFl)})`);
  const bordPastille = await A.$eval('#mj-direct', e => getComputedStyle(e).borderTopColor);
  ok(/239, 68, 68/.test(bordPastille), 'pastille rouge cerclée : ' + bordPastille);
  let S = await sections(A);
  ok(S.length > 3, 'aujourd\'hui : ' + S.length + ' compétitions (' + S.map(s => s.nom).join(', ') + ')');
  ok(S.every(s => !s.ouvert), 'toutes les sections sont enroulées par défaut');
  ok(await A.$$eval('#mj-liste .mj-comp [role="group"]', g => g.every(x => x.hidden)), 'contenu des sections masqué (hidden)');
  ok(S.some(s => s.k === 'fl1') && /Journée 14/.test(S.find(s => s.k === 'fl1').sous), 'Ligue 1 : tour « Journée 14 » dans l\'en-tête (' + (S.find(s => s.k === 'fl1') || {}).sous + ')');
  const hom = S.filter(s => /^Bundesliga$/.test(s.nom));   // « 2. Bundesliga » n'est pas un homonyme : seules les deux « Bundesliga » (Allemagne, Autriche) portent le pays
  ok(hom.length < 2 || hom.every(s => /Allemagne|Autriche/.test(s.sous)), 'deux Bundesliga : le pays précède le tour (' + hom.map(s => s.nom + ' / ' + s.sous).join(' | ') + ')');
  ok(await A.$eval('#mj-liste .mj-comp-h', h => h.getBoundingClientRect().height) >= 44, 'en-tête de section >= 44 px');
  ok(await A.$$eval('#mj-liste .mj-comp-h .mj-marque img', i => i.length) >= S.length - 1, 'logo / drapeau de chaque compétition (marqueComp)');
  ok(await debord(A) <= 0, 'aujourd\'hui : 0 débordement horizontal');
  await A.screenshot({ path: `${out}/01-aujourdhui.png` });
  // Dépliage
  await A.click('#mj-liste .mj-comp[data-k="fl2"] .mj-comp-h');
  ok(await A.$eval('#mj-liste .mj-comp[data-k="fl2"] .mj-comp-h', h => h.getAttribute('aria-expanded')) === 'true' && await A.isVisible('#mj-c-fl2 .mj-m'), 'clic sur l\'en-tête : section dépliée (aria-expanded)');
  const lignesFl2 = await A.$$eval('#mj-c-fl2 .mj-m', l => l.map(x => ({ t: x.textContent.replace(/\s+/g, ' ').trim(), tag: x.tagName, h: x.getBoundingClientRect().height })));
  ok(lignesFl2.length === S.find(s => s.k === 'fl2').n && lignesFl2.every(l => l.h >= 44), 'Ligue 2 : ' + lignesFl2.length + ' lignes >= 44 px (' + lignesFl2[0].t + ')');
  ok(lignesFl2.every(l => (l.tag === 'BUTTON') === /Terminé/.test(l.t)), 'Ligue 2 : bouton si le match est terminé, sinon div sans action');
  ok(lignesFl2.every(l => /Terminé|^\d\d:\d\d|^\d+'/.test(l.t)), 'Ligue 2 : statut ou heure de Paris en tête (' + lignesFl2.map(l => l.t.slice(0, 8)).join(' | ') + ')');
  ok(await A.$$eval('#mj-c-fl2 .mj-eq img.logo-club', i => i.length) > 0, 'championnat : logos de clubs');
  await A.screenshot({ path: `${out}/02-section-depliee.png` });
  await A.click('#mj-liste .mj-comp[data-k="fl2"] .mj-comp-h');
  ok(await A.$eval('#mj-c-fl2', e => e.hidden), 'second clic : section enroulée');
  // Hier / Demain / date
  const histLen = await A.evaluate(() => history.length);
  await A.click('#mj-prec'); await attendreJour(A, 'Hier'); await attendreListe(A);
  ok(jourUrl(A) === '2026-12-10', 'Hier : URL ?j=2026-12-10 (' + A.url().slice(-40) + ')');
  ok(await A.isHidden('#mj-direct'), 'pastille « En direct » masquée sur un autre jour');
  S = await sections(A);
  ok(S.some(s => s.k === 'uel') && S.some(s => s.k === 'uecl') && S.every(s => !s.ouvert), 'Hier : Ligue Europa et Ligue Conférence (soirée 2026-12-10), enroulées : ' + S.map(s => s.nom).join(', '));
  const sousUel = (S.find(s => s.k === 'uel') || {}).sous;
  ok(/Journée 6/.test(sousUel || ''), 'Ligue Europa : tour « Journée 6 » (' + sousUel + ')');
  await A.screenshot({ path: `${out}/03-hier.png` });
  await A.click('#mj-suiv'); await attendreJour(A, 'Aujourd\'hui');
  ok(jourUrl(A) === null, 'retour à aujourd\'hui : ?j= retiré de l\'URL');
  await A.click('#mj-suiv'); await attendreJour(A, 'Demain'); await attendreListe(A);
  ok(jourUrl(A) === '2026-12-12', 'Demain : ?j=2026-12-12');
  await A.click('#mj-suiv'); await attendreJour(A, 'dim. 13 déc.');
  ok(true, 'après-demain : « dim. 13 déc. » (sans année : année en cours)');
  await A.click('#mj-prec'); await A.click('#mj-prec'); await A.click('#mj-prec'); await A.click('#mj-prec'); await attendreJour(A, 'mer. 9 déc.'); await attendreListe(A);
  ok(await lib(A) === 'mer. 9 déc.', 'quatre jours en arrière : « mer. 9 déc. »');
  ok(await A.evaluate(() => history.length) === histLen, 'aucune entrée d\'historique par jour (replaceState) : ' + histLen + ' -> ' + await A.evaluate(() => history.length));
  S = await sections(A);
  ok(S.some(s => s.k === 'ucl'), '9 décembre : Ligue des champions (soirée 2026-12-09)');
  ok(await A.$eval('#mj-input', e => e.value) === '2026-12-09', 'sélecteur natif : valeur = jour affiché');
  // Matchs à venir d'un jour futur (programmes) : jour choisi dans les programmes publiés (coupes d'Europe, Ligue des nations)
  const progUcl = await get('clubs/programme.json');
  const jUcl = prochainJour(progUcl && progUcl.competitions && progUcl.competitions.ucl);
  ok(!!jUcl, 'programme UEFA publié : prochain jour de Ligue des champions ' + (jUcl ? jUcl.jour + ' (' + jUcl.tour + ')' : 'introuvable'));
  if (jUcl) {
    await A.fill('#mj-input', jUcl.jour); await attendreDate(A, jUcl.jour);
    S = await sections(A);
    const sUcl = S.find(s => s.k === 'ucl');
    ok(sUcl && (!/^J\d+$/.test(jUcl.tour) || new RegExp(jUcl.tour.replace(/^J(\d+)$/, 'Journée $1')).test(sUcl.sous || '')), 'Ligue des champions ' + jUcl.jour + ' (programme UEFA) : tour « ' + jUcl.tour + ' » : ' + S.map(s => s.nom + ' ' + s.n).join(', '));
    await A.click('#mj-liste .mj-comp[data-k="ucl"] .mj-comp-h');
    const lUcl = await A.$$eval('#mj-c-ucl .mj-m', l => l.map(x => ({ tag: x.tagName, t: x.textContent.replace(/\s+/g, ' ').trim() })));
    ok(lUcl.length >= 1 && lUcl.every(l => l.tag === 'DIV'), 'match à venir : pas un lien (div, aucune action) : ' + lUcl.length + ' lignes');
    ok(lUcl.every(l => /^\d\d:\d\d/.test(l.t)), 'match à venir : heure de Paris en tête (' + lUcl[0].t.slice(0, 12) + ')');
    ok(await jourUrl(A) === jUcl.jour, 'URL ?j=' + jUcl.jour);
    await A.screenshot({ path: `${out}/04-futur-ucl.png` });
  }
  const indexIntl = await get(donnees + 'internationales/index.json');
  const edLdn = indexIntl && indexIntl.competitions && indexIntl.competitions.ldn && indexIntl.competitions.ldn.editions.find(e => e.a_venir > 0);
  const progLdn = edLdn && await get(`${donnees}internationales/ldn/${edLdn.edition}/programme.json`);
  const jLdn = progLdn && prochainJour(progLdn.matchs);
  if (!jLdn) console.log('[INFO] aucun match de Ligue des nations à venir dans les données publiées : contrôle du programme international non joué');
  else {
    await A.fill('#mj-input', jLdn.jour); await attendreDate(A, jLdn.jour);
    S = await sections(A);
    ok(S.some(s => s.k === 'ldn'), 'Ligue des nations ' + jLdn.jour + ' (programme international) : ' + S.map(s => s.nom + ' ' + s.n).join(', '));
    await A.click('#mj-liste .mj-comp[data-k="ldn"] .mj-comp-h');
    const ldn = await A.$$eval('#mj-c-ldn .mj-m', l => l.map(x => ({ tag: x.tagName, t: x.textContent.replace(/\s+/g, ' ').trim() })));
    ok(ldn.length >= 1 && ldn.every(l => l.tag === 'DIV'), 'Ligue des nations : matchs à venir sans lien (' + ldn[0].t + ')');
    if (jLdn.tour) ok((S.find(s => s.k === 'ldn') || {}).sous.includes(jLdn.tour.split(' · ')[0]), 'tour du programme : ' + (S.find(s => s.k === 'ldn') || {}).sous);
    await A.screenshot({ path: `${out}/04-futur-ldn.png` });
  }
  // Aucune borne : très loin dans le passé et dans le futur
  await A.fill('#mj-input', '1999-01-01'); await attendreJour(A, 'ven. 1er janv. 1999'); await attendreListe(A);
  ok(/Aucun match ce jour-là/.test(await A.$eval('#mj-liste', e => e.textContent)), '1999-01-01 : « Aucun match ce jour-là »');
  await A.fill('#mj-input', '2099-12-31'); await attendreJour(A, 'jeu. 31 déc. 2099'); await attendreListe(A);
  ok(/Aucun match ce jour-là/.test(await A.$eval('#mj-liste', e => e.textContent)), '2099-12-31 : « Aucun match ce jour-là »');
  await A.click('#mj-suiv'); await attendreJour(A, 'ven. 1er janv. 2100');
  ok(await lib(A) === 'ven. 1er janv. 2100', 'les flèches franchissent les siècles (aucune borne)');
  await A.fill('#mj-input', '2026-12-11'); await attendreJour(A, 'Aujourd\'hui');
  ok(jourUrl(A) === null && await A.isVisible('#mj-direct'), 'date du jour choisie : libellé « Aujourd\'hui », pastille revenue');
  // Sélecteur natif : showPicker appelé au toucher du libellé
  await A.evaluate(() => { window.__picker = 0; HTMLInputElement.prototype.showPicker = function () { window.__picker++; }; });
  await A.click('#mj-lib');
  ok(await A.evaluate(() => window.__picker) === 1, 'toucher le libellé : showPicker() du <input type="date">');
  ok(await A.$eval('#mj-input', e => e.type === 'date' && !e.min && !e.max), 'sélecteur : type date, aucune borne min / max');
  // Glissement horizontal
  await glisser(A, 300, 160, 500); await attendreJour(A, 'Demain');
  ok(await lib(A) === 'Demain', 'glissement vers la gauche : jour suivant (Demain)');
  await glisser(A, 120, 280, 500); await attendreJour(A, 'Aujourd\'hui');
  ok(await lib(A) === 'Aujourd\'hui', 'glissement vers la droite : jour précédent (Aujourd\'hui)');
  await glisser(A, 250, 215, 500); await sleep(200);
  ok(await lib(A) === 'Aujourd\'hui', 'glissement de 35 px (< 56 px) : sans effet');
  await glisser(A, 300, 220, 400, 560);
  ok(await lib(A) === 'Aujourd\'hui', 'geste surtout vertical (|dx| < 1,5 |dy|) : sans effet');
  ok(jourUrl(A) === null, 'toujours aucun ?j= sur aujourd\'hui');
  // « Matchs » re-touché depuis un autre jour : retour à aujourd'hui
  await A.click('#mj-suiv'); await attendreJour(A, 'Demain');
  await A.click('#bnav a[data-nav="matchs"]'); await attendreJour(A, 'Aujourd\'hui');
  ok(await lib(A) === 'Aujourd\'hui', 'barre du bas, onglet Matchs : retour à aujourd\'hui');
  await sleep(600);
  ok(await debord(A) <= 0, 'navigation : 0 débordement horizontal (' + await debord(A) + ')');
  await A.close();

  // ---------------------------------------------------------------- B. Lien ?j=, fiches de match depuis un jour passé
  const B = await nouvelle('2026-12-11T20:30:00Z');
  await aller(B, 'j=2026-11-28');
  ok(await lib(B) === 'sam. 28 nov.', 'lien direct ?j=2026-11-28 : « sam. 28 nov. »');
  ok(await B.isHidden('#mj-direct'), 'jour passé : pas de pastille « En direct »');
  S = await sections(B);
  ok(S.some(s => s.k === 'cdf') && S.some(s => estChamp(s.k)), 'samedi 28 novembre : Coupe de France + championnat(s) : ' + S.map(s => s.nom + ' ' + s.n).join(', '));
  function estChamp(k) { return ['fl1', 'fl2', 'pl', 'liga', 'sa', 'bl', 'por', 'ned', 'bel', 'tur', 'aut', 'gre', 'nor'].includes(k); }
  ok(S.every(s => !s.ouvert), 'enroulées à l\'arrivée sur le jour');
  await B.screenshot({ path: `${out}/05-28-novembre.png` });
  // Coupe de France : un match terminé ouvre sa fiche (flux réduit)
  await B.click('#mj-liste .mj-comp[data-k="cdf"] .mj-comp-h');
  const nCdf = await B.$$eval('#mj-c-cdf .mj-m', l => l.length);
  ok(nCdf > 5 && await B.$$eval('#mj-c-cdf button.mj-m', l => l.length) === nCdf, 'Coupe de France : ' + nCdf + ' matchs terminés, tous cliquables');
  const niveaux = await B.$$eval('#mj-c-cdf .niv', e => e.map(x => x.textContent.trim()));
  console.log('     badges de niveau .niv dans la Coupe de France : ' + niveaux.length + (niveaux.length ? ' (' + [...new Set(niveaux)].sort().slice(0, 8).join(' ') + ')' : ' (données publiées sans niveau à cette date)'));
  ok(niveaux.every(n => /^(L[1-3]|N[1-3]|R[1-9]|D[1-9])$/.test(n)), 'niveaux : codes seuls');
  ok(await B.$$eval('#mj-c-cdf .is-fr', e => e.length) === 0, 'Coupe de France : aucun surlignage français (règle des championnats)');
  await B.screenshot({ path: `${out}/06-cdf-depliee.png` });
  const tabs = await B.$$eval('#mj-c-cdf .mj-sc small', e => e.map(x => x.textContent.trim()));
  console.log('     tirs au but affichés ce jour-là : ' + (tabs.join(' ') || 'aucun'));
  await B.click('#mj-c-cdf button.mj-m');
  await B.waitForSelector('#match-modal.open', { timeout: 15000 }); await sleep(500);
  ok(/Coupe de France/.test(await B.$eval('#modal-comp-label', e => e.textContent)), 'fiche d\'un match de Coupe de France depuis le jour passé : ' + await B.$eval('#modal-comp-label', e => e.textContent));
  ok(await lib(B) === 'sam. 28 nov.' && await B.$eval('#mj-c-cdf', e => !e.hidden), 'jour et section dépliée conservés sous la fiche');
  await B.screenshot({ path: `${out}/07-fiche-cdf.png` });
  await B.keyboard.press('Escape'); await sleep(400);
  ok(!(await B.evaluate(() => document.getElementById('match-modal').classList.contains('open'))) && await B.$eval('#mj-c-cdf', e => !e.hidden), 'Échap ferme la fiche ; la section reste dépliée');
  // Championnat : fiche d'un match terminé
  const kChamp = S.find(s => estChamp(s.k)).k;
  await B.click(`#mj-liste .mj-comp[data-k="${kChamp}"] .mj-comp-h`);
  await B.click(`#mj-c-${kChamp} button.mj-m`);
  await B.waitForSelector('#match-modal.open', { timeout: 15000 }); await sleep(500);
  ok(await B.$eval('#modal-home-name', e => e.textContent.trim().length) > 0, 'fiche d\'un match de ' + kChamp + ' depuis le jour passé : ' + await B.$eval('#modal-comp-label', e => e.textContent));
  await B.keyboard.press('Escape'); await sleep(300);
  // « Voir la compétition » : feuille de la compétition au tour du jour
  await B.click(`#mj-c-${kChamp} .mj-voir`);
  await B.waitForSelector('#comp-modal.open #comp-tabs .subtab-btn.active', { timeout: 25000 });
  ok(new URL(B.url()).searchParams.get('c') === kChamp && /^j\d+$/.test(new URL(B.url()).searchParams.get('tour') || ''), '« Voir la compétition › » ouvre la feuille ?c=' + kChamp + ' au tour du jour (?tour=' + new URL(B.url()).searchParams.get('tour') + ')');
  await B.evaluate(() => closeComp()); await sleep(600);
  ok(await lib(B) === 'sam. 28 nov.' && jourUrl(B) === '2026-11-28', 'retour de la feuille : même jour (' + await lib(B) + ')');
  await B.close();

  // Coupes d'Europe (soirée 2026-12-09), Ligue des nations (2026-11-15), Trophée 2025 (2026-01-08), Euro 2024
  const C = await nouvelle('2026-12-11T20:30:00Z');
  await aller(C, 'j=2026-12-09');
  await C.click('#mj-liste .mj-comp[data-k="ucl"] .mj-comp-h');
  const nUcl = await C.$$eval('#mj-c-ucl .mj-m', l => l.length);
  ok(nUcl === 9 && await C.$$eval('#mj-c-ucl .mj-eq.is-fr', e => e.length) >= 2, 'Ligue des champions 09/12 : ' + nUcl + ' matchs, clubs français surlignés (' + await C.$$eval('#mj-c-ucl .mj-eq.is-fr .mj-nm', e => e.map(x => x.textContent).join(', ')) + ')');
  ok(await C.$$eval('#mj-c-ucl .mj-eq img.flag:not(.logo-club)', i => i.length) > 0 && await C.$$eval('#mj-c-ucl .mj-eq img.logo-club', i => i.length) === 0, 'coupes d\'Europe : drapeaux de pays (jamais de logo de club)');
  const premiere = await C.$eval('#mj-c-ucl .mj-m', e => e.textContent.replace(/\s+/g, ' ').trim());
  ok(/Terminé/.test(premiere) && /\d/.test(premiere), 'ligne terminée : statut + scores (' + premiere + ')');
  await C.screenshot({ path: `${out}/08-ucl-09-12.png` });
  await C.click('#mj-c-ucl button.mj-m');
  await C.waitForSelector('#match-modal.open', { timeout: 15000 }); await sleep(500);
  ok(/Ligue des Champions|LDC/.test(await C.$eval('#modal-comp-label', e => e.textContent)), 'fiche d\'un match de LDC : ' + await C.$eval('#modal-comp-label', e => e.textContent));
  await C.keyboard.press('Escape'); await sleep(300);
  await C.fill('#mj-input', '2026-11-15'); await attendreJour(C, 'dim. 15 nov.'); await attendreListe(C);
  S = await sections(C);
  ok(S.some(s => s.k === 'ldn') && S.some(s => s.k === 'cdf'), '15 novembre : Ligue des nations + Coupe de France : ' + S.map(s => s.nom).join(', '));
  await C.click('#mj-liste .mj-comp[data-k="ldn"] .mj-comp-h');
  const fr = await C.$$eval('#mj-c-ldn .mj-eq.is-fr .mj-nm', e => e.map(x => x.textContent));
  ok(fr.some(n => /France/.test(n)), 'Ligue des nations : équipe de France surlignée (' + fr.join(', ') + ')');
  await C.click('#mj-c-ldn button.mj-m');
  await C.waitForSelector('#match-modal.open', { timeout: 15000 }); await sleep(500);
  ok(/Ligue des nations/.test(await C.$eval('#modal-comp-label', e => e.textContent)), 'fiche d\'un match de Ligue des nations : ' + await C.$eval('#modal-comp-label', e => e.textContent));
  await C.keyboard.press('Escape'); await sleep(300);
  await C.screenshot({ path: `${out}/09-ldn-15-11.png` });
  // Trophée des champions : édition passée (2025), match du 8 janvier 2026 avec tirs au but
  await C.fill('#mj-input', '2026-01-08'); await attendreJour(C, 'jeu. 8 janv.'); await attendreListe(C);
  S = await sections(C);
  ok(S.some(s => s.k === 'tdc' && s.n === 1), '8 janvier 2026 : Trophée des champions (édition passée 2025) : ' + S.map(s => s.nom + ' ' + s.n).join(', '));
  await C.click('#mj-liste .mj-comp[data-k="tdc"] .mj-comp-h');
  const tdc = await C.$eval('#mj-c-tdc .mj-m', e => e.textContent.replace(/\s+/g, ' ').trim());
  ok(/\(4\)/.test(tdc) && /\(1\)/.test(tdc), 'tirs au but affichés (4)-(1) : ' + tdc);
  await C.click('#mj-c-tdc button.mj-m');
  await C.waitForSelector('#match-modal.open', { timeout: 15000 }); await sleep(500);
  ok(/Trophée des champions/.test(await C.$eval('#modal-comp-label', e => e.textContent)), 'fiche du Trophée 2025 depuis le jour passé : ' + await C.$eval('#modal-comp-label', e => e.textContent));
  await C.keyboard.press('Escape'); await sleep(300);
  await C.screenshot({ path: `${out}/10-tdc-2025.png` });
  // Euro 2024 : éditions passées d'une compétition internationale
  await C.fill('#mj-input', '2024-06-29'); await attendreJour(C, 'sam. 29 juin 2024'); await attendreListe(C);
  S = await sections(C);
  ok(S.some(s => s.k === 'euro'), '29 juin 2024 : Euro 2024 : ' + S.map(s => s.nom + ' ' + s.n).join(', '));
  ok(await debord(C) <= 0, 'jours passés : 0 débordement horizontal');
  // Favoris : une compétition favorite passe en tête
  await C.evaluate(() => localStorage.setItem('favoris-competitions', JSON.stringify(['fl2', 'fl1'])));
  await aller(C, '');
  S = await sections(C);
  ok(S[0].k === 'fl2' && S[1].k === 'fl1', 'favoris (Ligue 2, Ligue 1) en tête, dans l\'ordre des favoris : ' + S.slice(0, 4).map(s => s.k).join(','));
  await C.close();

  // ---------------------------------------------------------------- D. Squelette et jeton (chargement dépassé ignoré)
  const D = await nouvelle('2026-12-11T20:30:00Z');
  await D.route(/soirees\/2026-12-09\.json/, async r => { await sleep(1500); r.continue(); });
  await aller(D, 'j=2026-12-10');
  await D.evaluate(() => { soireeCache.delete('2026-12-09'); mjCache.delete('2026-12-09'); });
  await D.click('#mj-prec');
  ok(await D.waitForSelector('#mj-liste .mj-sk', { timeout: 2500 }).then(() => true).catch(() => false), 'chargement lent : squelette affiché');
  ok(await D.$eval('#mj-liste', e => e.getAttribute('aria-busy')) === 'true', 'aria-busy pendant le chargement');
  await D.click('#mj-suiv'); await attendreJour(D, 'Hier'); await sleep(2200);
  S = await sections(D);
  ok(await lib(D) === 'Hier' && S.some(s => s.k === 'uel') && !S.some(s => s.k === 'ucl'), 'jour dépassé ignoré : « Hier » (UEL, UECL), pas la LDC du 9 décembre : ' + S.map(s => s.k).join(','));
  await D.close();

  // ---------------------------------------------------------------- E. En direct (vendredi 11/12/2026, 21 h 30 Paris)
  const ev = (id, home, away, etat, minute, sh, sa, date, nom = 'STATUS_FIRST_HALF') => ({ id: String(id), date, status: { displayClock: minute, type: { state: etat, name: nom, completed: etat === 'post' } },
    competitions: [{ competitors: [{ homeAway: 'home', score: String(sh), team: { id: String(home[0]), displayName: home[1], shortDisplayName: home[1], abbreviation: home[2], logo: `https://a.espncdn.com/i/teamlogos/soccer/500/${home[0]}.png` } },
      { homeAway: 'away', score: String(sa), team: { id: String(away[0]), displayName: away[1], shortDisplayName: away[1], abbreviation: away[2], logo: `https://a.espncdn.com/i/teamlogos/soccer/500/${away[0]}.png` } }] }] });
  const resume = { header: { competitions: [{ date: '2026-12-11T19:45Z', status: { displayClock: "34'", type: { state: 'in', name: 'STATUS_FIRST_HALF', completed: false } },
    competitors: [{ homeAway: 'home', score: '1', team: { id: '172', displayName: 'Auxerre', shortDisplayName: 'Auxerre', abbreviation: 'AUX' } }, { homeAway: 'away', score: '0', team: { id: '179', displayName: 'Toulouse', shortDisplayName: 'Toulouse', abbreviation: 'TOU' } }] }] },
    keyEvents: [], rosters: [], boxscore: { teams: [] }, gameInfo: { venue: { fullName: 'Stade de l\'Abbé-Deschamps' } } };
  const espn = {
    'fra.1': [ev('401876375', [172, 'Auxerre', 'AUX'], [179, 'Toulouse', 'TOU'], 'in', "34'", 1, 0, '2026-12-11T19:45:00Z')],
    'eng.1': [ev('990001', [359, 'Arsenal', 'ARS'], [363, 'Chelsea', 'CHE'], 'in', "67'", 2, 2, '2026-12-11T19:30:00Z', 'STATUS_SECOND_HALF')],
  };
  const E = await nouvelle('2026-12-11T20:30:00Z', espn, resume);
  await aller(E, '');
  await E.waitForSelector('#mj-direct .n:not(:empty)', { timeout: 15000 });
  ok(await E.$eval('#mj-direct .n', e => e.textContent) === '2', 'pastille « En direct » : 2 matchs en cours');
  S = await sections(E);
  const sFl1 = S.find(s => s.k === 'fl1'), sPl = S.find(s => s.k === 'pl');
  ok(sFl1 && /En direct · 1/.test(sFl1.live) && sPl && /En direct · 1/.test(sPl.live), 'sections Ligue 1 et Premier League : pastille « En direct · 1 » (' + (sFl1 || {}).live + ' / ' + (sPl || {}).live + ')');
  ok(S.every(s => !s.ouvert), 'avec des matchs en cours, les sections restent enroulées sans filtre');
  await E.click('#mj-liste .mj-comp[data-k="fl1"] .mj-comp-h');
  const lFl1 = await E.$eval('#mj-c-fl1 .mj-m.live', e => ({ t: e.textContent.replace(/\s+/g, ' ').trim(), tag: e.tagName }));
  ok(lFl1.tag === 'BUTTON' && /34'/.test(lFl1.t) && /Auxerre/.test(lFl1.t) && /Toulouse/.test(lFl1.t) && /1\s*0$/.test(lFl1.t.replace(/Toulouse/, 'Toulouse ')), 'Ligue 1 : match du fichier (id espn-401876375) superposé : ' + lFl1.t);
  ok(await E.$$eval('#mj-c-fl1 .mj-m', l => l.length) === S.find(s => s.k === 'fl1').n, 'pas de doublon : le match en direct remplace la ligne du fichier (' + S.find(s => s.k === 'fl1').n + ')');
  const lPl = await E.$$eval('#mj-liste .mj-comp[data-k="pl"] .mj-m.live', e => e.map(x => x.textContent.replace(/\s+/g, ' ').trim()));
  ok(lPl.length === 1 && /67'/.test(lPl[0]) && /Arsenal/.test(lPl[0]), 'Premier League : match ESPN sans correspondance ajouté à part : ' + lPl[0]);
  await E.screenshot({ path: `${out}/11-direct-superpose.png` });
  // Filtre « En direct »
  await E.click('#mj-direct');
  ok(await E.$eval('#mj-direct', e => e.getAttribute('aria-pressed')) === 'true', 'filtre : aria-pressed = true');
  S = await sections(E);
  ok(S.length === 2 && S.every(s => s.ouvert && s.n === 1), 'filtre : 2 compétitions, dépliées, un match chacune : ' + S.map(s => s.nom + ' ' + s.n).join(', '));
  ok(await E.$$eval('#mj-liste .mj-m', l => l.every(x => x.classList.contains('live'))), 'filtre : uniquement des matchs en cours');
  await E.screenshot({ path: `${out}/12-filtre-direct.png` });
  ok(await debord(E) <= 0, 'filtre En direct : 0 débordement horizontal');
  // Le filtre ne s'applique pas aux autres jours
  await E.click('#mj-prec'); await attendreJour(E, 'Hier'); await attendreListe(E);
  S = await sections(E);
  ok(S.length > 1 && await E.isHidden('#mj-direct'), 'autre jour : liste complète, pastille masquée, filtre ignoré (' + S.length + ' compétitions)');
  await E.click('#mj-suiv'); await attendreJour(E, 'Aujourd\'hui'); await attendreListe(E);
  S = await sections(E);
  ok(S.length === 2 && await E.$eval('#mj-direct', e => e.getAttribute('aria-pressed')) === 'true', 'retour à aujourd\'hui : filtre toujours actif');
  // Actualisation sans perte d'état : score modifié, section repliée à la main, défilement conservé
  await E.click('#mj-liste .mj-comp[data-k="pl"] .mj-comp-h');
  ok(await E.$eval('#mj-c-pl', e => e.hidden), 'section repliée à la main pendant le filtre');
  E.espn['fra.1'] = [ev('401876375', [172, 'Auxerre', 'AUX'], [179, 'Toulouse', 'TOU'], 'in', "58'", 2, 0, '2026-12-11T19:45:00Z', 'STATUS_SECOND_HALF')];
  await E.evaluate(() => directDemarrer());
  await E.waitForFunction(() => /58'/.test(document.getElementById('mj-liste').textContent), null, { timeout: 15000 });
  const apres = await E.$$eval('#mj-liste .mj-comp', s => s.map(x => ({ k: x.dataset.k, ouvert: x.querySelector('.mj-comp-h').getAttribute('aria-expanded') })));
  ok(apres.find(s => s.k === 'fl1').ouvert === 'true' && apres.find(s => s.k === 'pl').ouvert === 'false', 'actualisation : score mis à jour (58\'), états dépliés / repliés conservés');
  // Ouverture d'un match en cours : fiche en direct
  await E.click('#mj-c-fl1 button.mj-m.live');
  await E.waitForSelector('#match-modal.open', { timeout: 15000 }); await sleep(600);
  ok(/Auxerre/.test(await E.$eval('#modal-home-name', e => e.textContent)) && /En direct/.test(await E.$eval('#modal-comp-label', e => e.textContent)), 'match en cours : fiche en direct (ouvrirDirect) : ' + await E.$eval('#modal-comp-label', e => e.textContent));
  await E.screenshot({ path: `${out}/13-fiche-direct.png` });
  await E.keyboard.press('Escape'); await sleep(300);
  // Filtre éteint : retour à la liste complète, sections enroulées
  await E.click('#mj-direct');
  S = await sections(E);
  ok(S.length > 2 && S.every(s => !s.ouvert) && await E.$eval('#mj-direct', e => e.getAttribute('aria-pressed')) === 'false', 'filtre éteint : liste complète, sections enroulées (' + S.length + ')');
  await E.close();

  // Aucun match en cours : message
  const F = await nouvelle('2026-12-11T20:30:00Z', {});
  await aller(F, '');
  await F.click('#mj-direct'); await sleep(500);
  ok(/Aucun match en cours/.test(await F.$eval('#mj-liste', e => e.textContent)), 'filtre sans match en cours : « Aucun match en cours »');
  ok(await F.$eval('#mj-direct .n', e => e.textContent) === '', 'pastille sans nombre quand rien n\'est en cours');
  await F.screenshot({ path: `${out}/14-aucun-direct.png` });
  await F.close();

  // ---------------------------------------------------------------- G. Coupes d'Europe : rapprochement par les deux équipes + heure (jeudi 17/12/2026)
  const g1 = ev('995001', [105, 'Atalanta', 'ATA'], [9001, 'Mjallby', 'MJA'], 'in', "12'", 0, 1, '2026-12-17T20:00:00Z');       // même match que le programme UEFA (21 h Paris)
  const g2 = ev('995002', [111, 'Alpha FC', 'ALP'], [222, 'Beta FC', 'BET'], 'in', "80'", 3, 3, '2026-12-17T18:00:00Z');       // aucun match du programme
  const g3 = ev('995003', [106, 'Atalanta', 'ATA'], [9002, 'Mjallby', 'MJA'], 'in', "5'", 1, 0, '2026-12-17T16:00:00Z');        // mêmes équipes, coup d'envoi 4 h plus tôt : pas la même rencontre
  const G = await nouvelle('2026-12-17T20:12:00Z', { 'uefa.europa.conf': [g1, g2, g3] });
  await aller(G, '');
  S = await sections(G);
  const sConf = S.find(s => s.k === 'uecl');
  ok(await lib(G) === 'Aujourd\'hui' && sConf, 'jeudi 17/12 : Ligue Conférence au programme (' + (sConf || {}).n + ' matchs ou plus)');
  await G.click('#mj-liste .mj-comp[data-k="uecl"] .mj-comp-h');
  const live = await G.$$eval('#mj-c-uecl .mj-m.live', e => e.map(x => x.textContent.replace(/\s+/g, ' ').trim()));
  ok(live.some(t => /12'/.test(t) && /Atalanta/.test(t) && /Mjällby|Mjallby/.test(t)), 'programme UEFA + ESPN : rapprochement par les deux équipes et l\'heure : ' + live.join(' | '));
  const atalanta = await G.$$eval('#mj-c-uecl .mj-m', e => e.filter(x => /Atalanta/.test(x.textContent)).length);
  ok(atalanta === 2, 'Atalanta - Mjällby : ligne UEFA superposée (1) + rencontre ESPN décalée de 4 h ajoutée à part (1) = ' + atalanta + ' lignes');
  ok(live.some(t => /Alpha FC/.test(t) && /80'/.test(t)), 'match ESPN inconnu de la liste : ajouté à part : ' + live.join(' | '));
  ok(live.length === 3, 'trois matchs en direct dans la section (aucune ligne devinée) : ' + live.length);
  ok(await G.$eval('#mj-c-uecl .mj-m.live .mj-eq img.flag:not(.logo-club)', i => !!i) !== null, 'coupe d\'Europe : drapeaux dans les lignes en direct');
  await G.screenshot({ path: `${out}/15-rapprochement-ucl.png` });
  ok(await debord(G) <= 0, 'rapprochement : 0 débordement horizontal');
  await G.close();

  // ---------------------------------------------------------------- H. Mouvement réduit
  const ctxR = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  const R = await ctxR.newPage();
  await R.clock.setFixedTime(new Date('2026-12-11T20:30:00Z'));
  await R.route(/espn\.com/, r => r.fulfill(jsonEspn([])));
  await aller(R, '');
  await R.click('#mj-suiv'); await attendreJour(R, 'Demain');
  ok(await R.$eval('#mj-liste', e => getComputedStyle(e).animationName) === 'none', 'prefers-reduced-motion : aucune animation de glissement');
  await R.close();

  ok(erreurs.length === 0, 'aucune erreur console (hors 404)' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await browser.close();
  console.log(echecs ? `${echecs} échec(s)` : 'Tout est vert');
  process.exit(echecs ? 1 : 0);
})();
