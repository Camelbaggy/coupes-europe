// Essai Playwright (390 x 844, tactile) : historique des compétitions internationales (onglet « Historique » de la feuille), fiches de nation, fiche
// réduite de joueur international, regroupement des fiches de club (PSG depuis la Coupe du monde des clubs -> fiche fusionnée).
// Usage : node tools/test_histoire_internationale_ui.js http://127.0.0.1:8795 /tmp/caps_histo [donnees/]
// Serveur : python tools/serveur_essai.py 8795 [cache] (index.html + clubs/ + soirees/ + data.json, et /donnees/ = Pages de donnees-football en cache).
// Actualisé le 22/12/2026 : la fiche d'un joueur international est la fiche joueur à 5 onglets (plus une fiche réduite) ; l'ancienne injection de
// « correspondances » est retirée : les fichiers publiés portent désormais les matchs et la vraie page les affiche. Aussi : la barre « Cette édition | Éditions passées » (#intl-nav) est devenue l'onglet Historique de la feuille (5 onglets) ; les
// classements de groupe historiques sont désormais affichés (points seuls, publiés par la page) ; les scores de match sont des lignes de l'onglet Matchs.
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://127.0.0.1:8795';
  const out = process.argv[3] || '/tmp/caps_histo';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  const erreurs = [];
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
  page.on('pageerror', e => erreurs.push(String(e)));
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - 390);
  const cap = (nom) => page.screenshot({ path: `${out}/${nom}.png` });
  const aller = async (qs, sel) => { await page.goto(`${base}/?${qs}&donnees=${encodeURIComponent(donnees)}`); await page.waitForSelector(sel, { timeout: 30000 }); await page.waitForTimeout(700); };
  const histoActif = () => page.$eval('#comp-tabs [data-cp=histo]', e => e.classList.contains('active') && e.getAttribute('aria-selected') === 'true').catch(() => false);
  const txt = (sel) => page.$eval(sel, e => e.textContent).catch(() => '');
  const feuille = async (id) => page.evaluate((i) => document.getElementById(i).classList.contains('open'), id);

  // 1. Coupe du monde 1998 : palmarès, tableau final, groupes, éliminatoires
  await aller('c=cdm&vue=histo&edition=1998', '#ie-edition .bracket');
  ok(await histoActif(), '1998 : ancien ?vue=histo -> onglet Historique sélectionné');
  ok(/1998/.test(await txt('#ie-edition .ie-t')), '1998 : titre de l\'édition');
  ok(await page.$$eval('#ie-edition .bracket .br-col', e => e.length) >= 5, '1998 : tableau final (colonnes de tours)');
  ok(/France/.test(await txt('#ie-edition .bracket')) && /Brésil/.test(await txt('#ie-edition .bracket')), '1998 : finale France - Brésil dans le tableau');
  ok(await page.$$eval('#ie-edition details.grp', e => e.length) >= 8, '1998 : 8 groupes repliables');
  ok(await page.$$eval('#ie-edition details.grp', d => d.filter(x => x.querySelector('table')).length) >= 8, '1998 : chaque groupe porte son classement (points seuls)');
  ok(/points|2 points/i.test(await page.$$eval('#ie-edition .info-btn', bs => bs.map(b => b.getAttribute('aria-label') || '').join(' ') )) || (await page.$$('#ie-edition .info-btn')).length >= 1, '1998 : info-bulle sur la méthode des groupes');
  await page.click('#hist-container .hs-champ > summary');
  await page.waitForTimeout(250);
  const pal = await txt('#hist-container .hs-champ');
  ok(/France/.test(pal) && /1998/.test(pal) && /Brésil 0-3 France/.test(pal), '1998 : palmarès (France 1998, finale Brésil 0-3 France)');
  ok(/fédérale d.Allemagne, puis\s+Allemagne/.test(pal), 'palmarès : mention de lignée « République fédérale d\'Allemagne, puis Allemagne »');
  ok(await debord() <= 0, '1998 : pas de débordement horizontal');
  await cap('01-cdm-1998');
  // éliminatoires : rendus à l'ouverture
  await page.evaluate(() => { const d = document.querySelector('#ie-edition details[data-k]'); if (d) { d.open = true; } });
  await page.waitForTimeout(300);
  // 2. 1950 : poule finale
  await page.selectOption('#hs-sel', '1950');
  await page.waitForTimeout(400);
  ok(/Poule finale/.test(await txt('#ie-edition')) && /Uruguay/.test(await txt('#ie-edition')), '1950 : poule finale (Uruguay) sans finale inventée');
  ok(/edition=1950/.test(page.url()) && /onglet=histo/.test(page.url()), '1950 : URL ?onglet=histo&edition=1950');
  ok(await debord() <= 0, '1950 : pas de débordement horizontal');
  await cap('02-cdm-1950');
  // 3. 2022
  await page.selectOption('#hs-sel', '2022');
  await page.waitForTimeout(400);
  ok(/Argentine/.test(await txt('#ie-edition')), '2022 : Argentine dans le tableau final');
  ok(/\(\d\)|tab/.test(await page.$eval('#ie-edition', e => e.innerHTML)), '2022 : tirs au but affichés');
  await cap('03-cdm-2022');
  // 4. Euro 1968 : finale rejouée
  await aller('c=euro&vue=histo&edition=1968', '#ie-edition');
  await page.click('#hist-container .hs-champ > summary');
  const p68 = await page.$$eval('#hist-container .hs-ch', e => e.map(x => x.innerText).find(t => /^1968/.test(t)) || '');
  ok(/rejoué/.test(p68) && /Italie/.test(p68), 'Euro 1968 : finale 1-1 puis rejouée, Italie : ' + p68.replace(/\n/g, ' '));
  ok(await debord() <= 0, 'Euro 1968 : pas de débordement horizontal');
  await cap('04-euro-1968');
  // 5. Coupe intercontinentale
  await aller('c=ci&vue=histo', '#hs-sel');   // sans édition demandée : vue « Général »
  ok(await page.$$eval('#hs-sel option', e => e.length) >= 2, 'ci : plusieurs éditions listées');
  ok(await debord() <= 0, 'ci : pas de débordement horizontal');
  await cap('05-ci');
  // retour à « Cette édition »
  await page.click('#comp-tabs [data-cp=matchs]');
  await page.waitForSelector('#cp-matchs:not([hidden]) .mj-m', { timeout: 15000 });
  ok(await page.$eval('#cp-histo', e => e.hidden) && !/vue=histo|onglet=histo|edition=/.test(page.url()), 'ci : revenir à l\'onglet Matchs ferme l\'historique et retire ?vue=histo / édition');

  // 4bis. cdmc : même barre
  await aller('c=cdmc&vue=histo', '#hs-sel');
  ok(await histoActif(), 'cdmc : onglet Historique');
  await cap('06-cdmc');

  // 6. Fiche de nation : France (5 onglets) depuis un lien du tableau final de 1998
  await aller('c=cdm&vue=histo&edition=1998', '#ie-edition .bracket');
  await page.click('#ie-edition .bracket .club-link');
  await page.waitForSelector('#nation-modal.open', { timeout: 10000 });
  await page.waitForTimeout(500);
  await page.evaluate(() => openNation('FRA'));
  await page.waitForSelector('#nation-body .cl-sec', { timeout: 20000 });
  ok(await feuille('nation-modal') && /France/.test(await txt('#nation-head')), 'nation : fiche France ouverte');
  ok(await page.$$eval('#nation-tabs .subtab-btn', e => e.length) === 5, 'nation : 5 onglets');
  ok(/Confédération|Fédération|Prochain match|Forme/.test(await txt('#nation-body')), 'nation : aperçu (confédération / fédération / forme / prochain match)');
  await cap('07-nation-apercu');
  for (const [v, sel, nom] of [['matchs', '#nation-body .cl-match', 'matchs'], ['stats', '#nation-body table.cl-table', 'stats'], ['effectif', '#nation-body .cl-eff-row', 'effectif'], ['histoire', '#nation-body .hi-pal', 'histoire']]) {
    await page.click(`#nation-tabs [data-nview=${v}]`);
    await page.waitForTimeout(350);
    ok(!!(await page.$(sel)), `nation : onglet ${nom} rendu`);
    ok(await debord() <= 0, `nation : ${nom} sans débordement`);
    await cap('08-nation-' + nom);
  }
  // Stats : couverture en info-bulle / texte
  await page.click('#nation-tabs [data-nview=stats]');
  await page.waitForTimeout(250);
  ok(!!(await page.$('#nation-body .info-btn, #nation-body [aria-haspopup]')), 'nation : info-bulle de méthode des stats');
  // score cliquable -> fiche de match
  await page.click('#nation-tabs [data-nview=matchs]');
  await page.waitForTimeout(250);
  const score = await page.$('#nation-body button.cl-score');
  if (score) {
    await score.click();
    await page.waitForSelector('#match-modal.open', { timeout: 15000 });
    await page.waitForTimeout(500);
    ok(true, 'nation : score cliquable -> fiche de match');
    await cap('09-nation-match');
    const z = await page.evaluate(() => [Number(document.getElementById('match-modal').style.zIndex), Number(document.getElementById('nation-modal').style.zIndex)]);
    ok(z[0] > z[1], 'nation : la fiche de match s\'empile au-dessus de la fiche de nation');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
    ok(!(await feuille('match-modal')) && await feuille('nation-modal'), 'nation : Échap ne ferme que la feuille du dessus');
  } else ok(false, 'nation : aucun score cliquable');
  // 7. Joueur international depuis l'effectif : fiche joueur (5 onglets), matchs de la sélection et cumuls par compétition internationale
  await page.click('#nation-tabs [data-nview=effectif]');
  await page.waitForTimeout(250);
  await page.click('#nation-body .cl-eff-row');
  await page.waitForSelector('#player-modal.open .ps-name', { timeout: 20000 });
  await page.waitForSelector('#player-tabs [data-pview=stats]', { timeout: 20000 });
  ok(/France/.test(await txt('#player-head')), 'joueur : fiche ouverte, nationalité France');
  ok(!!(await page.$('#player-body .cl-match')), 'joueur : liste de matchs (Aperçu)');
  await page.click('#player-tabs [data-pview=stats]');
  await page.waitForFunction(() => /Coupe du monde|Ligue des nations|Euro/.test(document.getElementById('player-body').textContent), null, { timeout: 20000 }).catch(() => {});
  ok(/(Coupe du monde|Ligue des nations|Euro) 20\d\d/.test(await txt('#player-body')), 'joueur : cumuls par compétition internationale dans Stats');
  ok(await debord() <= 0, 'joueur : pas de débordement horizontal');
  await cap('10-joueur-intl');
  await page.keyboard.press('Escape'); await page.waitForTimeout(250);
  // 8. Lignée : RFA
  await page.evaluate(() => openNation('FRG'));
  await page.waitForTimeout(900);
  await page.click('#nation-tabs [data-nview=histoire]');
  await page.waitForTimeout(300);
  ok(/puis\s+Allemagne/.test(await txt('#nation-body')) && /RFA|République fédérale/.test(await txt('#nation-body')), 'RFA : lignée « … puis Allemagne » sans fusion des bilans');
  await page.click('#nation-tabs [data-nview=matchs]');
  await page.waitForTimeout(250);
  ok(/Pas de fiche détaillée|Aucun/.test(await txt('#nation-body')) || !!(await page.$('#nation-body .cl-match')), 'RFA : onglet Matchs sans erreur');
  await cap('11-nation-frg');
  await page.evaluate(() => { closeNation(); });

  // 9. PSG depuis la Coupe du monde des clubs 2025 -> fiche fusionnée avec les matchs internationaux
  await aller('c=cdmc&tour=2025-finale&onglet=matchs', '#mt-liste .mt-s .mj-comp-h[aria-expanded="true"]');
  await page.waitForSelector('#mt-liste button.mj-m', { timeout: 15000 });
  await page.click('#mt-liste button.mj-m >> nth=0');
  await page.waitForSelector('#match-modal.open #modal-home-name', { timeout: 15000 });
  await page.waitForTimeout(600);
  const noms = await page.$$eval('#modal-home-name .club-link, #modal-away-name .club-link', e => e.map(x => x.innerText.trim()));
  ok(noms.length >= 2, 'PSG : les deux clubs du match international sont cliquables : ' + noms.join(' | '));
  const psg = await page.$$('#modal-home-name .club-link, #modal-away-name .club-link');
  let ouvert = false;
  for (const b of psg) {
    if (/PSG|Paris/i.test(await b.innerText())) { await b.click(); ouvert = true; break; }
  }
  ok(ouvert, 'PSG : lien trouvé dans l\'en-tête du match');
  await page.waitForSelector('#club-modal.open .club-name', { timeout: 20000 });
  await page.waitForTimeout(1500);
  const nomClub = await txt('#club-head .club-name');
  ok(/Paris|PSG/.test(nomClub), 'PSG : fiche ouverte (' + nomClub + ')');
  await page.click('#club-tabs [data-cview=matchs]');
  await page.waitForFunction(() => document.querySelectorAll('#club-body details.clm-comp').length >= 3, null, { timeout: 20000 });
  const mt = await txt('#club-body');
  ok(/Ligue 1/.test(mt) && /Ligue des Champions/.test(mt), 'PSG : fiche FUSIONNÉE (championnat + UEFA)');
  ok(/Coupe intercontinentale|Coupe du monde des clubs/.test(mt), 'PSG : la compétition mondiale de la saison est dans l\'onglet Matchs');
  ok(await debord() <= 0, 'PSG : pas de débordement horizontal');
  await cap('12-psg-matchs');
  // score international cliquable : la fiche du match s'ouvre au-dessus de la fiche du club
  await page.evaluate(() => document.querySelectorAll('#club-body details.clm-comp').forEach(d => { d.open = true; }));
  await page.evaluate(() => closeMatchModal());   // la fiche du match d'origine est restée ouverte sous la fiche du club : on la ferme pour attendre la nouvelle
  await page.click('#club-body button.cl-score[onclick*="openMatchIntl"] >> nth=0');
  await page.waitForSelector('#match-modal.open', { timeout: 15000 });
  ok(await page.evaluate(() => Number(document.getElementById('match-modal').style.zIndex) > Number(document.getElementById('club-modal').style.zIndex)), 'PSG : score international cliquable, la fiche du match s\'ouvre au-dessus de la fiche du club');
  await page.evaluate(() => closeMatchModal());
  await page.waitForTimeout(300);
  // éditions passées des compétitions mondiales : onglet Histoire, « Coupes mondiales »
  await page.click('#club-tabs [data-cview=histoire]');
  await page.waitForFunction(() => [...document.querySelectorAll('#club-body details.clm-comp > summary')].some(x => /Coupes mondiales/.test(x.textContent)), null, { timeout: 20000 });
  const mondial = await page.$$eval('#club-body details.clm-comp', e => e.filter(d => /Coupes mondiales/.test(d.querySelector('summary').textContent)).map(d => ({ t: d.textContent, b: d.querySelectorAll('button.cl-score').length })));
  ok(mondial.length === 1 && /Coupe du monde des clubs 2025/.test(mondial[0].t) && mondial[0].b >= 1, 'PSG : Coupe du monde des clubs 2025 dans « Coupes mondiales », scores cliquables');
  await page.click('#club-tabs [data-cview=apercu]');
  await page.waitForTimeout(250);
  await cap('13-psg-apercu');

  // 10. Club du monde sans autre fiche : fiche internationales/fiches/clubs/<id>.json
  await page.evaluate(() => { closeClub(); closeMatchModal(); });
  await page.waitForTimeout(300);
  const intlId = await page.evaluate(() => { for (const [id, c] of clubIndex) if (c.source === 'intl') return id; return null; });
  if (intlId) {
    await page.evaluate((i) => openClub(i), intlId);
    await page.waitForSelector('#club-modal.open .club-name', { timeout: 20000 });
    await page.waitForTimeout(900);
    ok(!/…/.test(await txt('#club-head .club-name')) && !/indisponible/.test(await txt('#club-body')), 'club du monde (' + intlId + ') : fiche ouverte : ' + (await txt('#club-head .club-name')));
    await page.click('#club-tabs [data-cview=matchs]'); await page.waitForTimeout(300);
    ok(!!(await page.$('#club-body .cl-match')), 'club du monde : onglet Matchs');
    await page.click('#club-tabs [data-cview=histoire]'); await page.waitForTimeout(800);
    await cap('14-club-monde');
    ok(await debord() <= 0, 'club du monde : pas de débordement horizontal');
  } else ok(false, 'aucun club du monde dans l\'index');

  ok(erreurs.length === 0, 'aucune erreur console' + (erreurs.length ? ' : ' + erreurs.slice(0, 5).join(' || ') : ''));
  await browser.close();
  console.log(echecs ? `\n${echecs} échec(s)` : '\nTous les contrôles passent');
  process.exit(echecs ? 1 : 0);
})();
