// Essai Playwright (390 x 844) de l'Aperçu d'une fiche de club : prochain match TOUTES compétitions (Coupe de France avant le championnat de janvier),
// forme sur toutes les compétitions, équipe type de la saison (11 joueurs de l'effectif actuel, formation parmi les 9).
// Usage : node tools/test_club_apercu_ui.js http://localhost:8811 /tmp/caps_club donnees/    (serveur : python tools/serveur_essai.py 8811 [cache])
// Horloge fixée au 13/12/2026 et, pour Annecy, le match de Coupe de France contre Limonest (19/12) remis « à venir » par interception (il est joué dans
// les données publiées) : la règle « un match de coupe proche passe avant le championnat de janvier » reste vérifiée quelle que soit la date réelle.
const { chromium, devices } = require('playwright');
(async () => {
  const base = process.argv[2] || 'http://localhost:8811', out = process.argv[3] || '/tmp/caps_club', donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch(), erreurs = []; let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  await page.clock.setFixedTime(new Date('2026-12-13T09:00:00Z'));
  await page.route(/espn\.com/, r => r.fulfill({ status: 404, body: '' }));
  await page.route('**/coupes/cdf/2026-27/clubs.json*', async route => {
    const r = await route.fetch(), d = await r.json();
    const l = (d.clubs['espn-18066'] || []).filter(m => m.pour != null && m.date < '2026-12-13');
    l.push({ match_id: 'espn-essai-limonest', date: '2026-12-19', heure_utc: '2026-12-19T17:00Z', comp: 'cdf', stage: 'knockout', tour: '32es de finale', domicile: false,
      adversaire: { id: 'espn-essai', nom: 'Limonest', logo: '', pays: 'FR' }, pour: null, contre: null, statut: 'À venir' });
    d.clubs['espn-18066'] = l;
    await route.fulfill({ response: r, json: d });
  });
  let enVol = 0, dernier = Date.now();   // attente d'un état calme : plus de requête en vol depuis 700 ms
  page.on('request', () => { enVol++; dernier = Date.now(); });
  const fini = () => { enVol--; dernier = Date.now(); };
  page.on('requestfinished', fini); page.on('requestfailed', fini);
  const calme = async () => { const t0 = Date.now(); while ((enVol > 0 || Date.now() - dernier < 700) && Date.now() - t0 < 12000) await new Promise(r => setTimeout(r, 100)); };
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
  page.on('pageerror', e => erreurs.push(String(e)));
  // Lyon : positions moyennes SIMULÉES (le champ `pos_moy` n'est publié qu'après la prochaine passe de fiches_ligues.py) pour exercer le placement gauche / droite et la profondeur
  await page.route('**/championnats/clubs/espn-167.json', async route => {
    const r = await route.fetch(), d = await r.json();
    const y = { GOALKEEPER: 6, DEFENDER: 15, MIDFIELDER: 29, FORWARD: 45 };
    (d.effectif || []).forEach((j, i) => { if (j.joue) j.pos_moy = { x: (i * 37) % 90 + 5, y: y[j.poste] + (j.poste === 'MIDFIELDER' ? (i % 3) * 7 : 0), n: 5 }; });
    await route.fulfill({ response: r, json: d });
  });
  await page.goto(`${base}/index.html?donnees=${encodeURIComponent(donnees)}`, );
  await page.waitForFunction(() => document.querySelector('#mj-liste .mj-comp, #mj-liste .empty-state'), null, { timeout: 20000 });
  await calme();
  const cas = [['espn-18066', 'Annecy', /Limonest/, /Coupe de France/], ['52747', 'Paris', null, null], ['5312', 'Lyon', null, null], ['7889', 'Liverpool', null, null]];
  for (const [id, nom, advRe, compRe] of cas) {
    await page.evaluate((i) => openClub(i), id);
    await page.waitForFunction(() => document.querySelector('#club-body .cl-sec'), null, { timeout: 15000 });
    await page.waitForFunction(() => activeClub && activeClub.matchs_nat !== undefined, null, { timeout: 15000 }).catch(() => {});   // coupes nationales
    await calme();                                                                                   // FotMob, programme, redessin de l'Aperçu
    const r = await page.evaluate(() => {
      const b = document.getElementById('club-body');
      const sec = [...b.querySelectorAll('.cl-sec')].find(s => /Prochain match/.test(s.querySelector('h4').textContent));
      const et = [...b.querySelectorAll('.cl-sec')].find(s => /Équipe type/.test(s.querySelector('h4').textContent));
      const joueurs = et ? [...et.querySelectorAll('.et-j')].map(x => ({ id: (x.getAttribute('onclick').match(/'([^']+)'/) || [])[1], t: x.title })) : [];
      const f = activeClub, eff = new Set((f.effectif || []).map(j => j.id));
      return { prochain: sec ? sec.querySelector('.cl-next').innerText.replace(/\n/g, ' | ') : null, forme: [...b.querySelectorAll('.cl-form .form-dot')].map(x => x.textContent).join(''),
        meta: et ? et.querySelector('.et-meta').innerText : null, n: joueurs.length, dansEffectif: joueurs.every(j => eff.has(j.id)), partis: joueurs.filter(j => (f.effectif.find(e => e.id === j.id) || {}).parti).length,
        lignes: et ? et.querySelectorAll('.et-row').length : 0, rows: et ? [...et.querySelectorAll('.et-row')].map(r => r.querySelectorAll('.et-j').length).join('-') : '', recouvre: (() => { if (!et) return 0; const bs = [...et.querySelectorAll('.et-nom span')].map(x => x.getBoundingClientRect()); let n = 0; for (let a = 0; a < bs.length; a++) for (let c = a + 1; c < bs.length; c++) { const A = bs[a], B = bs[c]; if (A.left < B.right - 0.5 && B.left < A.right - 0.5 && A.top < B.bottom - 0.5 && B.top < A.bottom - 0.5) n++; } return n; })(), hors: et ? [...et.querySelectorAll('.et-nom span')].filter(x => { const r = x.getBoundingClientRect(); return r.left < 0 || r.right > innerWidth; }).length : 0, tips: joueurs.slice(0, 3).map(j => j.t), debord: document.documentElement.scrollWidth > document.documentElement.clientWidth, pitchDebord: et ? et.querySelector('.et-pitch').scrollWidth > et.querySelector('.et-pitch').clientWidth + 1 : false };
    });
    console.log(nom, JSON.stringify(r));
    if (advRe) { ok(advRe.test(r.prochain || '') && compRe.test(r.prochain || ''), `${nom} : prochain match = Limonest, Coupe de France`); }
    else ok(!!r.prochain, `${nom} : prochain match affiché`);
    ok(r.n === 11 && r.dansEffectif && r.partis === 0, `${nom} : équipe type de 11 joueurs de l'effectif actuel`);
    const chiffres = (r.meta.match(/^(\d(?:-\d)+)/) || [])[1];
    ok(chiffres && r.rows === [1, ...chiffres.split('-')].join('-'), `${nom} : lignes selon la formation (${chiffres} -> ${r.rows})`);
    ok(r.recouvre === 0 && r.hors === 0, `${nom} : aucun nom ne chevauche un autre ni ne sort de l'écran`);
    ok(!r.debord && !r.pitchDebord, `${nom} : pas de débordement`);
    await page.locator('#club-body').evaluate(b => { const s = [...b.querySelectorAll('.cl-sec')].find(s => /Prochain match/.test(s.querySelector('h4').textContent)); if (s) s.scrollIntoView(); });
    await page.screenshot({ path: `${out}/${nom}.png` });
    await page.evaluate(() => closeClub());
  }
  ok(erreurs.length === 0, '0 erreur console' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await browser.close(); process.exit(echecs ? 1 : 0);
})();
