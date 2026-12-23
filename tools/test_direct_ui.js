// Essai Playwright (390 x 844, tactile) du suivi en direct (drapeaux internationaux, matchs français, journée du jour, matchs terminés déjà collectés).
// Usage : node tools/test_direct_ui.js http://localhost:8871 /tmp/caps_direct [dossier-donnees-relatif]
// Le serveur sert le dépôt + « donnees/ ». Horloge fixée au 23/12/2026 19 h UTC et ESPN intercepté (route Playwright) : indépendant de la date réelle.
// Contrôles : 0 erreur console (hors 404), 0 débordement horizontal sur 390 x 844 :
// 1. Accueil (vue Matchs) : matchs en direct ajoutés par compétition ; international (ucl, uel, uecl, cdm, cdmc) = drapeaux flagcdn, JAMAIS de logo club
//    ESPN ; championnats (fl1, pl) : logos conservés ; équipes françaises surlignées en international seulement.
// 2. Feuille de compétition : bloc en direct (#direct-section), match français en premier avec .is-fr, drapeaux seulement.
// 3. Journée ouverte par défaut : celle du jour (même > 150 min après le coup d'envoi), sinon la dernière jouée.
// 4. Matchs terminés : « Terminé · provisoire » tant qu'ils ne sont pas collectés, masqués ensuite (index des soirées, soireeCache) ; un match en cours
//    n'est jamais masqué.
// Réécrit le 22/12/2026 : l'ancien bloc en direct de l'accueil (#direct-accueil) et le menu des tours (#tour-btn) n'existent plus. Retiré faute d'objet :
// « section Équipes françaises en tête de l'accueil, matchs français retirés de leurs blocs » (la vue par jour range les compétitions, pas les équipes) ; on
// vérifie à la place le surlignage français dans chaque section.
const { chromium, devices } = require(process.env.PLAYWRIGHT_PATH || 'playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8767';
  const out = process.argv[3] || '/tmp/caps_direct';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH, args: ['--no-sandbox'] } : {});
  const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  const MAINTENANT = new Date('2026-12-23T19:00:00Z').getTime();
  await page.clock.setFixedTime(new Date(MAINTENANT));
  await page.route(/espn\.com\//, r => r.fulfill({ status: 404, body: '' }));   // tout ESPN hors tableaux simulés ci-dessous (route posée d'abord = moins prioritaire)
  const erreurs = [];
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|ERR_/.test(m.text())) erreurs.push(m.text()); });
  page.on('pageerror', e => erreurs.push(String(e)));

  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const calme = () => page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {});
  // feuille d'une compétition, onglet Matchs, sections chargées
  const ouvrirMatchs = async (qs) => { await page.goto(`${base}/?${qs}&onglet=matchs&${q}`); await page.waitForSelector('#mt-liste .mt-s .mj-comp-h[aria-expanded="true"]', { timeout: 25000 }); await page.waitForSelector('#mt-liste .mt-s .mj-comp-h[aria-expanded="true"] ~ * , #mt-liste .mj-m', { timeout: 15000 }).catch(() => {}); await calme(); };
  const sectionsOuvertes = () => page.$$eval('#mt-liste .mt-s', s => s.filter(x => x.querySelector('.mj-comp-h').getAttribute('aria-expanded') === 'true').map(x => x.querySelector('b').textContent));
  const attendreDirect = () => page.waitForSelector('#direct-section:not([hidden]) .direct-bloc', { timeout: 20000 });
  const attendreReleve = () => page.waitForFunction(() => directEtat.pret, null, { timeout: 20000 });
  const q = `donnees=${encodeURIComponent(donnees)}`;

  const nowIso = new Date(MAINTENANT - 35 * 60000).toISOString();
  const team = (id, name, abbr, logo) => ({
    homeAway: '',
    score: '1',
    team: { id: String(id), displayName: name, shortDisplayName: name, name, abbreviation: abbr, logo },
  });
  const mkEvent = (id, home, away, minute = "42'") => ({
    id: String(id),
    date: nowIso,
    status: { displayClock: minute, type: { state: 'in', name: 'STATUS_FIRST_HALF', completed: false } },
    competitions: [{
      competitors: [
        { ...home, homeAway: 'home', score: '2' },
        { ...away, homeAway: 'away', score: '1' },
      ],
    }],
  });

  // Mock ESPN scoreboard responses
  const espnBySlug = {
    'uefa.champions': [
      mkEvent('9001', team('86', 'Real Madrid', 'RMA', 'https://a.espncdn.com/i/teamlogos/soccer/500/86.png'), team('132', 'Bayern Munich', 'BAY', 'https://a.espncdn.com/i/teamlogos/soccer/500/132.png')),
      mkEvent('9002', team('160', 'Paris Saint-Germain', 'PSG', 'https://a.espncdn.com/i/teamlogos/soccer/500/160.png'), team('364', 'Liverpool', 'LIV', 'https://a.espncdn.com/i/teamlogos/soccer/500/364.png')),
    ],
    'uefa.europa': [
      mkEvent('9003', team('104', 'AS Roma', 'ROM', 'https://a.espncdn.com/i/teamlogos/soccer/500/104.png'), team('167', 'Olympique Lyonnais', 'LYO', 'https://a.espncdn.com/i/teamlogos/soccer/500/167.png')),
    ],
    'uefa.europa.conf': [
      mkEvent('9004', team('180', 'RC Strasbourg', 'STR', 'https://a.espncdn.com/i/teamlogos/soccer/500/180.png'), team('9991', 'Fiorentina', 'FIO', 'https://a.espncdn.com/i/teamlogos/soccer/500/109.png')),
    ],
    'fifa.world': [
      mkEvent('9005', team('478', 'France', 'FRA', 'https://a.espncdn.com/i/teamlogos/countries/500/fra.png'), team('203', 'Spain', 'ESP', 'https://a.espncdn.com/i/teamlogos/countries/500/esp.png')),
    ],
    'fifa.cwc': [
      mkEvent('9006', team('10207', 'Al Ahly FC', 'AHL', 'https://a.espncdn.com/i/teamlogos/soccer/500/10207.png'), team('16', 'CA River Plate', 'RIV', 'https://a.espncdn.com/i/teamlogos/soccer/500/16.png')),
    ],
    'fra.1': [
      mkEvent('9007', team('176', 'Marseille', 'OLM', 'https://a.espncdn.com/i/teamlogos/soccer/500/176.png'), team('174', 'Monaco', 'MON', 'https://a.espncdn.com/i/teamlogos/soccer/500/174.png')),
    ],
    'eng.1': [
      mkEvent('9008', team('359', 'Arsenal', 'ARS', 'https://a.espncdn.com/i/teamlogos/soccer/500/359.png'), team('363', 'Chelsea', 'CHE', 'https://a.espncdn.com/i/teamlogos/soccer/500/363.png')),
    ],
  };

  await page.route('https://site.web.api.espn.com/**', async route => {
    const url = route.request().url();
    const m = /\/soccer\/([^/]+)\/scoreboard/.exec(url);
    const slug = m && m[1];
    const events = espnBySlug[slug] || [];
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ events }) });
  });

  // 1. Accueil (vue Matchs) : les matchs en direct sont ajoutés dans la section de leur compétition
  await page.goto(`${base}/?${q}`);
  await page.waitForSelector('#mj-liste .mj-comp[data-k="ucl"]', { timeout: 20000 });
  await attendreReleve(); await calme();
  const cles = ['ucl', 'uel', 'uecl', 'cdm', 'cdmc', 'fl1', 'pl'];
  const acc = {};
  for (const k of cles) {
    if (!(await page.$(`#mj-liste .mj-comp[data-k="${k}"]`))) { acc[k] = null; continue; }
    await page.click(`#mj-liste .mj-comp[data-k="${k}"] .mj-comp-h`);
    await page.waitForSelector(`#mj-c-${k} .mj-m`, { timeout: 10000 });
    acc[k] = await page.$$eval(`#mj-c-${k} .mj-m`, l => l.map(el => ({ text: el.textContent.replace(/\s+/g, ' ').trim(), fr: [...el.querySelectorAll('.is-fr')].map(x => x.textContent.trim()),
      imgs: [...el.querySelectorAll('img')].map(i => ({ src: i.getAttribute('src') || '', club: i.classList.contains('logo-club') })) })));
  }
  ok(cles.every(k => acc[k] && acc[k].length >= 1), 'accueil : une section avec match en direct pour ' + cles.filter(k => acc[k]).join(', '));
  const intl = ['ucl', 'uel', 'uecl', 'cdm', 'cdmc'].flatMap(k => acc[k] || []);
  const intlImgs = intl.flatMap(l => l.imgs), domImgs = [...(acc.fl1 || []), ...(acc.pl || [])].flatMap(l => l.imgs);
  ok(intlImgs.length >= 10 && intlImgs.every(i => !/teamlogos(%2F|\/)soccer/i.test(i.src)), 'accueil : aucun logo de club ESPN dans les compétitions internationales / européennes');
  ok(intlImgs.filter(i => /flagcdn\.com\/w40\//.test(i.src)).length >= 8, 'accueil : drapeaux flagcdn pour les équipes internationales / européennes (' + intlImgs.filter(i => /flagcdn/.test(i.src)).length + ')');
  ok(domImgs.length === 4 && domImgs.every(i => i.club && /espncdn\.com\/combiner/.test(i.src)), 'accueil : logos des clubs conservés pour fl1 / pl (' + domImgs.length + ')');
  const francais = intl.filter(l => /Paris Saint-Germain|Olympique Lyonnais|RC Strasbourg|France/.test(l.text));
  ok(francais.length === 4 && francais.every(l => l.fr.length >= 1), 'accueil : PSG, Lyon, Strasbourg et la France surlignés (' + francais.length + ')');
  ok([...(acc.fl1 || []), ...(acc.pl || [])].every(l => !l.fr.length), 'accueil : pas de surlignage français en championnat');
  ok(await debord() <= 0, 'accueil : 0 débordement horizontal sur 390x844');
  await page.screenshot({ path: `${out}/d01-accueil-direct.png`, fullPage: true });

  // 2. Feuille de compétition (LDC) : match français en premier dans #direct-section + drapeaux
  await ouvrirMatchs('c=ucl');
  await attendreDirect();
  const uclDirect = await page.evaluate(() => [...document.querySelectorAll('#direct-section .acc-m')].map(r => ({ text: r.textContent.replace(/\s+/g, ' ').trim(),
    fr: r.querySelectorAll('.is-fr').length, imgs: [...r.querySelectorAll('img.flag')].map(i => ({ src: i.getAttribute('src') || '', club: i.classList.contains('logo-club') })) })));
  ok(uclDirect.length === 2, 'ucl direct : 2 matchs affichés (' + uclDirect.length + ')');
  ok(uclDirect[0] && uclDirect[0].fr === 1 && /Paris/.test(uclDirect[0].text), 'ucl direct : PSG en premier dans #direct-section (' + (uclDirect[0] || {}).text + ')');
  ok(uclDirect.flatMap(r => r.imgs).every(i => !i.club && /flagcdn\.com\/w40\//.test(i.src)), 'ucl direct : drapeaux uniquement');
  ok(await debord() <= 0, 'ucl direct : 0 débordement horizontal sur 390x844');
  await page.screenshot({ path: `${out}/d02-ucl-direct.png` });

  // 3. Sans match du jour : la dernière journée jouée est ouverte (journée lue dans soirees/index.json)
  const derniere = await page.evaluate(async () => (await (await fetch('soirees/index.json')).json()).filter(e => e.competitions.ucl && e.date <= '2026-12-23' && (e.termines || 0) > 0).sort((a, b) => b.date.localeCompare(a.date))[0].competitions.ucl.tour);
  const attendu = derniere.replace(/^J(\d+)$/, 'Journée $1');
  ok((await sectionsOuvertes()).join() === attendu, `ucl sans match aujourd'hui : dernière journée jouée dépliée (${(await sectionsOuvertes()).join()} = ${attendu})`);

  // 4. Tour du jour par défaut (coupes, championnats, internationales) avec un match programmé aujourd'hui (> 150 min après coup d'envoi)
  const todayParis = await page.evaluate(() => new Date().toLocaleDateString('en-CA', { timeZone: 'Europe/Paris' }));
  const fourHoursAgo = new Date(MAINTENANT - 240 * 60000).toISOString();

  // Mock programme.json pour ucl (J7 aujourd'hui, commencée il y a 4h -> cachée par progVisibles mais doit rester sélectionnée par défaut)
  await page.route('**/clubs/programme.json*', async route => {
    const resp = await route.fetch();
    const json = await resp.json();
    json.competitions.ucl.push({
      id: '2049999',
      debut: fourHoursAgo,
      date: todayParis,
      stage: 'league',
      tour: 'J7',
      home_team: { flag: 'fr', country_name: 'France', id: '52747', name: 'Paris', short: 'PSG', country: 'FRA', is_french: true },
      away_team: { flag: 'es', country_name: 'Espagne', id: '50080', name: 'Barcelona', short: 'BAR', country: 'ESP', is_french: false },
      statut: 'À venir',
      stade: 'Parc des Princes',
      ville: 'Paris',
    });
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(json) });
  });

  await page.route('**/championnats/agrege_matchs.json*', r => r.fulfill({ status: 404, body: '' }));   // sinon l'agrégé remplace les programmes simulés ici
  // Mock programme.json pour cdm 2026 (phase Quarts de finale aujourd'hui)
  await page.route('**/internationales/cdm/2026/programme.json*', async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        source: 'FIFA',
        maj: nowIso,
        matchs: [{
          id: 'fifa-99901',
          debut: fourHoursAgo,
          date: todayParis,
          phase: 'finale',
          tour: 'Quarts de finale',
          tour_court: 'Quarts de finale',
          statut: 'À venir',
          home_team: { flag: 'fr', country_name: 'France', id: 'espn-478', espn_id: '478', name: 'France', short: 'FRA', country: 'FRA', is_french: true },
          away_team: { flag: 'es', country_name: 'Espagne', id: 'espn-203', espn_id: '203', name: 'Espagne', short: 'ESP', country: 'ESP', is_french: false },
          stade: 'MetLife Stadium',
          ville: 'New York',
        }],
      }),
    });
  });

  await ouvrirMatchs('c=ucl');
  const uclTodayTour = (await sectionsOuvertes()).join();
  ok(/Journée 7/.test(uclTodayTour), 'defaultTour(ucl) : ouvre la journée du jour (Journée 7) même > 150 min après coup d\'envoi (' + uclTodayTour + ')');
  ok(await debord() <= 0, 'ucl tour du jour : 0 débordement horizontal');

  await ouvrirMatchs('c=cdm');
  const cdmTodayTour = (await sectionsOuvertes()).join();
  ok(/Quarts de finale/.test(cdmTodayTour), 'defaultTourIntl(cdm) : ouvre la phase du jour (Quarts de finale) même > 150 min après coup d\'envoi (' + cdmTodayTour + ')');
  ok(await debord() <= 0, 'cdm tour du jour : 0 débordement horizontal');
  await page.screenshot({ path: `${out}/d03-cdm-tour-du-jour.png` });

  // Vérification sans match du jour sur euro -> reste sur Finale
  await ouvrirMatchs('c=euro');
  const euroTour = (await sectionsOuvertes()).join();
  ok(euroTour === 'Finale', 'defaultTourIntl(euro) sans match aujourd\'hui : reste sur la dernière phase jouée (' + euroTour + ')');

  // 5. Filtrage des matchs `post` ("Terminé · provisoire") déjà collectés vs non collectés
  const postRecentIso = new Date(MAINTENANT - 125 * 60000).toISOString();
  const postDateUtc = postRecentIso.slice(0, 10);
  const postDateParis = await page.evaluate((iso) => new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Europe/Paris' }), postRecentIso);
  const mkPostEvent = (id, home, away, dateIso = postRecentIso) => ({
    id: String(id),
    date: dateIso,
    status: { displayClock: 'FT', type: { state: 'post', name: 'STATUS_FULL_TIME', completed: true } },
    competitions: [{
      competitors: [
        { ...home, homeAway: 'home', score: '2' },
        { ...away, homeAway: 'away', score: '1' },
      ],
    }],
  });

  // 5a. Match `post` NON encore collecté -> doit rester affiché (« Terminé · provisoire »)
  const postNonCollecteSlug = {
    'uefa.champions': [
      mkPostEvent('9101', team('160', 'Paris Saint-Germain', 'PSG', 'https://a.espncdn.com/i/teamlogos/soccer/500/160.png'), team('364', 'Liverpool', 'LIV', 'https://a.espncdn.com/i/teamlogos/soccer/500/364.png')),
    ],
  };
  await page.unroute('https://site.web.api.espn.com/**');
  await page.route('https://site.web.api.espn.com/**', async route => {
    const m = /\/soccer\/([^/]+)\/scoreboard/.exec(route.request().url());
    const slug = m && m[1];
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ events: postNonCollecteSlug[slug] || [] }) });
  });

  await ouvrirMatchs('c=ucl');
  await attendreDirect();
  const postVisTxt = await page.textContent('#direct-section');
  ok(/Terminé · provisoire/.test(postVisTxt) && /Paris Saint-Germain/.test(postVisTxt),
    'post non collecté : reste affiché avec « Terminé · provisoire »');

  // 5b. Match `post` déjà collecté dans soirees/index.json (journée complète) -> masqué (#direct-section et #direct-accueil vides)
  let mockIndexMode = 'complet';
  await page.route('**/soirees/index.json*', async route => {
    const resp = await route.fetch();
    const json = await resp.json();
    if (mockIndexMode === 'complet') {
      json.unshift({
        date: postDateParis,
        statut: 'complet',
        matchs: 1,
        termines: 1,
        competitions: { ucl: { matchs: 1, stage: 'league', tour: 'J6' } },
        francais: [],
        resumes: { gemini: 0, deterministe: 0, a_rattraper: 0 },
        reconstituee: false,
        maj: new Date().toISOString(),
        fichier: `soirees/${postDateParis}.json`,
      });
    } else if (mockIndexMode === 'soireeCache') {
      json.unshift({
        date: '2026-11-25',
        statut: 'complet',
        matchs: 9,
        termines: 9,
        competitions: { ucl: { matchs: 9, stage: 'league', tour: 'J5' } },
        francais: [],
        resumes: { gemini: 2, deterministe: 0, a_rattraper: 0 },
        reconstituee: false,
        maj: new Date().toISOString(),
        fichier: 'soirees/2026-11-25.json',
      });
    }
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(json) });
  });
  await page.route(`**/soirees/${postDateParis}.json*`, async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        last_updated: new Date().toISOString(),
        target_dates: [postDateParis],
        competitions: {
          ucl: {
            name: 'Ligue des Champions',
            standings: [],
            standings_source: 'absent',
            french_clubs_focus: [],
            matches: [{
              match_id: '2099101',
              date: postDateParis,
              kickoff: '21:00',
              status: 'Terminé',
              finished: true,
              home_team: { id: '52747', name: 'Paris Saint-Germain', official_name: 'Paris Saint-Germain', short: 'PSG', flag: 'fr', country: 'FRA', is_french: true, score: 2 },
              away_team: { id: '7889', name: 'Liverpool', official_name: 'Liverpool FC', short: 'LIV', flag: 'gb-eng', country: 'ENG', is_french: false, score: 1 },
            }],
          },
        },
      }),
    });
  });

  await ouvrirMatchs('c=ucl');
  await attendreReleve();
  const directSecHidden = await page.evaluate(() => { const el = document.getElementById('direct-section'); return el.hidden && el.innerHTML === ''; });
  ok(directSecHidden, 'post déjà collecté (soirees/index.json complet) : #direct-section masqué et vide');

  // accueil : le match collecté n'apparaît qu'une fois (celui du fichier), sans ligne ESPN « provisoire » en double
  await page.goto(`${base}/?${q}`);
  await page.waitForSelector('#mj-liste .mj-comp[data-k="ucl"]', { timeout: 20000 });
  await attendreReleve(); await calme();
  await page.click('#mj-liste .mj-comp[data-k="ucl"] .mj-comp-h');
  await page.waitForSelector('#mj-c-ucl .mj-m');
  const lignesAcc = await page.$$eval('#mj-c-ucl .mj-m', l => l.map(x => ({ t: x.textContent.replace(/\s+/g, ' ').trim(), tag: x.tagName })));
  ok(lignesAcc.filter(l => /Paris Saint-Germain/.test(l.t)).length === 1 && !lignesAcc.some(l => /provisoire/i.test(l.t)), 'post déjà collecté : accueil sans doublon ESPN (' + lignesAcc.map(l => l.t).join(' | ') + ')');

  // 5c. Match `in` JAMAIS masqué même si la date est marquée complète dans soireeIndex
  const inAvecIndexComplet = {
    'uefa.champions': [
      mkEvent('9102', team('160', 'Paris Saint-Germain', 'PSG', 'https://a.espncdn.com/i/teamlogos/soccer/500/160.png'), team('364', 'Liverpool', 'LIV', 'https://a.espncdn.com/i/teamlogos/soccer/500/364.png'), "72'"),
      mkPostEvent('9101', team('86', 'Real Madrid', 'RMA', 'https://a.espncdn.com/i/teamlogos/soccer/500/86.png'), team('132', 'Bayern Munich', 'BAY', 'https://a.espncdn.com/i/teamlogos/soccer/500/132.png')),
    ],
  };
  // Force `in` event date to today Paris / postDateParis so it matches index entry date
  inAvecIndexComplet['uefa.champions'][0].date = postRecentIso;
  await page.unroute('https://site.web.api.espn.com/**');
  await page.route('https://site.web.api.espn.com/**', async route => {
    const m = /\/soccer\/([^/]+)\/scoreboard/.exec(route.request().url());
    const slug = m && m[1];
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ events: inAvecIndexComplet[slug] || [] }) });
  });

  await ouvrirMatchs('c=ucl');
  await attendreDirect();
  const mixedTxt = await page.textContent('#direct-section');
  ok(/Paris Saint-Germain/.test(mixedTxt) && !/Real Madrid/.test(mixedTxt),
    'match in jamais masqué même si la date est dans soireeIndex, tandis que post collecté reste masqué');

  // 5d. Match `post` déjà collecté uniquement via soireeCache (sans ligne complète pour la date dans soireeIndex) -> masqué
  mockIndexMode = 'soireeCache';
  const cacheMatchPost = {
    'uefa.champions': [
      mkPostEvent('9201', team('52747', 'Paris', 'PSG', 'https://a.espncdn.com/i/teamlogos/soccer/500/160.png'), team('50050', 'AS Roma', 'ROM', 'https://a.espncdn.com/i/teamlogos/soccer/500/104.png'), '2026-11-25T20:00:00Z'),
    ],
  };
  await page.unroute('https://site.web.api.espn.com/**');
  await page.route('https://site.web.api.espn.com/**', async route => {
    const m = /\/soccer\/([^/]+)\/scoreboard/.exec(route.request().url());
    const slug = m && m[1];
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ events: cacheMatchPost[slug] || [] }) });
  });
  await ouvrirMatchs('c=ucl&tour=j5');   // la journée 5 (soirée du 25/11) est chargée dans soireeCache
  await attendreReleve();
  const directCacheHidden = await page.evaluate(() => {
    const x = {
      k: 'ucl',
      id: '401915374',
      date: '2026-11-25T20:00:00Z',
      state: 'post',
      home: { name: 'Paris Saint-Germain' },
      away: { name: 'AS Roma' },
    };
    const resId = directDejaCollecte(x);
    const resNoms = directDejaCollecte({ ...x, id: 'autre-id' });
    const el = document.getElementById('direct-section');
    return { resId, resNoms, hidden: el.hidden && el.innerHTML === '' };
  });
  ok(directCacheHidden.resId && directCacheHidden.resNoms && directCacheHidden.hidden,
    'post présent dans soireeCache (par espn_id/xg_espn_id et par noms) : directDejaCollecte=true et #direct-section masqué (' + postDateUtc + ')');

  ok(erreurs.length === 0, 'console : ' + (erreurs.length ? erreurs.slice(0, 5).join(' | ') : '0 erreur'));
  await browser.close();
  console.log(echecs ? `[BILAN] ${echecs} échec(s)` : '[BILAN] tout est bon');
  process.exit(echecs ? 1 : 0);
})();
