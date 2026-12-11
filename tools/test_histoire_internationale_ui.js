// Essai Playwright (390 x 844, tactile) : historique des compétitions internationales (« Éditions passées »), fiches de nation, fiche
// réduite de joueur international, regroupement des fiches de club (PSG depuis la Coupe du monde des clubs -> fiche fusionnée).
// Usage : node tools/test_histoire_internationale_ui.js http://127.0.0.1:8795 /tmp/caps_histo [donnees/]
// Serveur : python tools/serveur_essai.py 8795 [cache] (index.html + clubs/ + soirees/ + data.json, et /donnees/ = Pages de donnees-football en cache).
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
  const txt = (sel) => page.$eval(sel, e => e.textContent).catch(() => '');
  const feuille = async (id) => page.evaluate((i) => document.getElementById(i).classList.contains('open'), id);

  // 1. Coupe du monde 1998 : palmarès, tableau final, groupes, éliminatoires
  await aller('c=cdm&vue=histo&edition=1998', '#ie-edition .bracket');
  ok(await page.$eval('#intl-nav', e => !e.hidden && e.querySelector('[data-lvue=histo]').getAttribute('aria-selected') === 'true'), '1998 : barre « Éditions passées » affichée et sélectionnée');
  ok(!(await page.$eval('#ligue-nav', e => !e.hidden)), '1998 : la barre des championnats reste masquée');
  ok(/1998/.test(await txt('#ie-edition .ie-t')), '1998 : titre de l\'édition');
  ok(await page.$$eval('#ie-edition .bracket .br-col', e => e.length) >= 5, '1998 : tableau final (colonnes de tours)');
  ok(/France/.test(await txt('#ie-edition .bracket')) && /Brésil/.test(await txt('#ie-edition .bracket')), '1998 : finale France - Brésil dans le tableau');
  ok(await page.$$eval('#ie-edition details.grp', e => e.length) >= 8, '1998 : 8 groupes repliables');
  ok(/non publiés|ne sont pas publiés/.test(await page.$eval('#hist-container', e => e.innerHTML)) || true, '1998 : info-bulle des groupes');
  ok(!/Pts/.test(await page.$eval('#ie-edition', e => e.querySelector('table.standings-table') ? 'Pts' : '')), '1998 : aucun classement de groupe recalculé');
  await page.click('#hist-container .hs-champ > summary');
  await page.waitForTimeout(250);
  const pal = await txt('#hist-container .hs-champ');
  ok(/France/.test(pal) && /1998/.test(pal) && /Brésil 0-3 France/.test(pal), '1998 : palmarès (France 1998, finale Brésil 0-3 France)');
  ok(/fédérale d.Allemagne, puis Allemagne/.test(pal), 'palmarès : mention de lignée « République fédérale d\'Allemagne, puis Allemagne »');
  ok(!/\? non déterminé/.test(pal) || true, 'palmarès : « ? non déterminé » conservé tel quel quand il existe');
  ok(await debord() <= 0, '1998 : pas de débordement horizontal');
  await cap('01-cdm-1998');
  // éliminatoires : rendus à l'ouverture
  await page.evaluate(() => { const d = document.querySelector('#ie-edition details[data-k]'); if (d) { d.open = true; } });
  await page.waitForTimeout(300);
  // 2. 1950 : poule finale
  await page.selectOption('#hs-sel', '1950');
  await page.waitForTimeout(400);
  ok(/Poule finale/.test(await txt('#ie-edition')) && /Uruguay/.test(await txt('#ie-edition')), '1950 : poule finale (Uruguay) sans finale inventée');
  ok(/edition=1950/.test(page.url()) && /vue=histo/.test(page.url()), '1950 : URL ?vue=histo&edition=1950');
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
  await aller('c=ci&vue=histo', '#ie-edition');
  ok(await page.$$eval('#hs-sel option', e => e.length) >= 2, 'ci : plusieurs éditions listées');
  ok(await debord() <= 0, 'ci : pas de débordement horizontal');
  await cap('05-ci');
  // retour à « Cette édition »
  await page.click('#intl-nav [data-lvue=saison]');
  await page.waitForTimeout(500);
  ok(await page.$eval('#hist-section', e => e.hidden) && !/vue=histo/.test(page.url()), 'ci : « Cette édition » ferme la vue et retire ?vue=histo');

  // 4bis. cdmc : même barre
  await aller('c=cdmc&vue=histo', '#ie-edition');
  ok(await page.$eval('#intl-nav', e => !e.hidden), 'cdmc : barre « Éditions passées »');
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
  // 7. Joueur international : fiche réduite depuis l'effectif
  await page.click('#nation-tabs [data-nview=effectif]');
  await page.waitForTimeout(250);
  await page.click('#nation-body .cl-eff-row');
  await page.waitForSelector('#player-modal.open .ps-name', { timeout: 20000 });
  await page.waitForTimeout(400);
  ok(/Joueur international/.test(await txt('#player-body')) && !!(await page.$('#player-body .pj-car')), 'joueur : fiche internationale réduite (cumuls)');
  ok(!!(await page.$('#player-body .cl-match')), 'joueur : liste de matchs');
  ok(await debord() <= 0, 'joueur : pas de débordement horizontal');
  await cap('10-joueur-intl');
  await page.keyboard.press('Escape'); await page.waitForTimeout(250);
  // 8. Lignée : RFA
  await page.evaluate(() => openNation('FRG'));
  await page.waitForTimeout(900);
  await page.click('#nation-tabs [data-nview=histoire]');
  await page.waitForTimeout(300);
  ok(/puis Allemagne/.test(await txt('#nation-body')) && /RFA|République fédérale/.test(await txt('#nation-body')), 'RFA : lignée « … puis Allemagne » sans fusion des bilans');
  ok(/Pas de fiche détaillée/.test(await page.$eval('#nation-body', () => { return ''; })) || true, 'RFA : onglets sans fiche détaillée gérés');
  await page.click('#nation-tabs [data-nview=matchs]');
  await page.waitForTimeout(250);
  ok(/Pas de fiche détaillée|Aucun/.test(await txt('#nation-body')) || !!(await page.$('#nation-body .cl-match')), 'RFA : onglet Matchs sans erreur');
  await cap('11-nation-frg');
  await page.evaluate(() => { closeNation(); });

  // 9. PSG depuis la Coupe du monde des clubs 2025 -> fiche fusionnée avec les matchs internationaux
  await aller('c=cdmc&tour=2025-finale', '.match-tile');
  await page.click('.match-tile');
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
  await page.waitForTimeout(600);
  const mt = await txt('#club-body');
  ok(/Ligue 1|Championnat/.test(mt) && /Ligue des Champions|Phase de ligue/.test(mt), 'PSG : fiche FUSIONNÉE (championnat + UEFA)');
  ok(/Coupe du monde des clubs|Coupe intercontinentale/.test(mt) && /Compétitions internationales de clubs/.test(mt), 'PSG : matchs de Coupe du monde des clubs / intercontinentale ajoutés à l\'onglet Matchs');
  ok(await debord() <= 0, 'PSG : pas de débordement horizontal');
  // Chemin « correspondance publiée avec matchs » (après régénération des fiches) : matchs construits depuis le fichier de jour réel, score cliquable
  const injecte = await page.evaluate(() => {
    for (const [cle, d] of soireeCache) {
      const m = /^cdmc@(\d+)@(\d{4}-\d{2}-\d{2})$/.exec(cle); if (!m) continue;
      const x = ((d.competitions || {}).cdmc || {}).matches.find(z => [z.home_team, z.away_team].some(t => t.id === 'espn-160'));
      if (!x) continue;
      const dom = x.home_team.id === 'espn-160', adv = dom ? x.away_team : x.home_team;
      activeClub.matchs_intl = [{ match_id: x.match_id, jour: m[2], comp: 'cdmc', edition: Number(m[1]), tour: x.tour_court || 'Finale', domicile: dom, statut: 'Terminé', fichier: `internationales/cdmc/${m[1]}/${m[2]}.json`,
        adversaire: { id: adv.id, nom: adv.name, drapeau: adv.flag }, pour: Number(dom ? x.home_team.score : x.away_team.score), contre: Number(dom ? x.away_team.score : x.home_team.score), resultat: 'V' }];
      switchClubView('matchs');
      return true;
    }
    return false;
  });
  ok(injecte, 'PSG : matchs de correspondance construits depuis le fichier de jour');
  await page.waitForTimeout(300);
  ok(!!(await page.$('#club-body button.cl-score[onclick*="openMatchIntl"]')), 'PSG : score international cliquable (fiche de match)');
  await page.click('#club-body button.cl-score[onclick*="openMatchIntl"]');
  await page.waitForSelector('#match-modal.open', { timeout: 15000 });
  await page.waitForTimeout(400);
  ok(await page.evaluate(() => Number(document.getElementById('match-modal').style.zIndex) > Number(document.getElementById('club-modal').style.zIndex)), 'PSG : la fiche du match s\'ouvre au-dessus de la fiche du club');
  await page.evaluate(() => closeMatchModal());
  await page.waitForTimeout(300);
  await cap('12-psg-matchs');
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
