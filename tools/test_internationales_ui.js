// Essai Playwright (390 x 844, tactile) des compétitions internationales (sélections et compétitions mondiales de clubs) sur la feuille à 5 onglets.
// Usage : node tools/test_internationales_ui.js http://localhost:8871 /tmp/caps [dossier-donnees-relatif]
// Le serveur sert le dépôt + « donnees/ » (internationales/, passé par ?donnees=). ESPN est simulé vide (aucune dépendance à un match en cours).
// Les contrôles sur les éditions terminées (CdM 2026, Euro 2024, CdM des clubs 2025) lisent des fichiers figés ; ceux sur les tours à venir choisissent
// leur compétition et leur tour d'après les données (rien n'est vérifié si plus aucun programme n'existe : ligne [INFO]).
// Réécrit le 22/12/2026 : retirés, faute d'objet dans l'interface actuelle : les « 21 lignes » et « 4 sections » du menu latéral (menu supprimé ; la page
// Compétitions est couverte par test_navigation_ui.js), les onglets de compétitions (« 3 onglets de sélections », « 5 onglets de coupes » : remplacés par
// les 5 onglets de la fiche), le menu des tours « groupé par édition » (les tours sont des sections de l'onglet Matchs), la section « Programme » (un tour
// à venir est une section de l'onglet Matchs), la non-régression Ligue 1 « page ouverte sans erreur » (couverte par test_fiche_competition_ui.js).
// La finale de la Coupe intercontinentale 2026 est jouée : le contrôle « Paris + À déterminer » se fait sur la compétition qui a encore un programme.
const { chromium, devices } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8790';
  const out = process.argv[3] || '/tmp/caps';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  await page.route(/espn\.com/, r => r.fulfill({ status: 200, contentType: 'application/json', body: '{"events":[]}' }));
  const erreurs = [], manquants = [];
  const attendu = (u) => /\/championnats\//.test(u) || /(internationales\/[a-z0-9]+\/\d+|coupes\/[a-z0-9]+\/[\d-]+)\/(index|classements|programme|stats)\.json|internationales\/historique\//.test(u);   // fichiers facultatifs (pas encore publiés)
  page.on('response', r => { if (r.status() === 404) manquants.push(r.url()); });
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
  page.on('pageerror', e => erreurs.push(String(e)));
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const debord = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const images = () => page.waitForFunction(() => [...document.images].every(i => i.complete), null, { timeout: 4000 }).catch(() => {});
  const calme = () => page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {});
  // une feuille fermée retire son entrée d'historique (traversée) : l'attendre avant de charger une autre adresse, sinon la navigation est annulée
  const aller = async (qs) => { await page.evaluate(() => window.Commun && window.Commun.retour && window.Commun.retour.pret()).catch(() => {}); await page.goto(`${base}/?${qs}&${q}`); await page.waitForSelector('#comp-tabs .subtab-btn.active', { timeout: 20000 }); await calme(); };
  const onglet = async (o) => { await page.click(`#comp-tabs [data-cp="${o}"]`); await page.waitForSelector(`#cp-${o}:not([hidden])`); await calme(); };
  const onglets = () => page.$$eval('#comp-tabs .subtab-btn', b => b.map(x => x.dataset.cp));
  const sections = () => page.$$eval('#mt-liste .mt-s', s => s.map((x, i) => ({ i, t: x.querySelector('.mj-comp-h b').textContent, s: x.querySelector('.mj-comp-h small').textContent,
    ouvert: x.querySelector('.mj-comp-h').getAttribute('aria-expanded') === 'true', avenir: !!x.querySelector('.mj-av:not(.cour)') })));
  const deplier = async (i) => {   // ouvre la section i et attend ses lignes
    if (await page.$eval(`#mt-s-${i} .mj-comp-h`, b => b.getAttribute('aria-expanded')) !== 'true') await page.click(`#mt-s-${i} .mj-comp-h`);
    await page.waitForSelector(`#mt-c-${i} .mj-m`, { timeout: 15000 });
  };
  const section = async (re) => { const s = (await sections()).find(x => re.test(x.t)); if (s) await deplier(s.i); return s; };
  const tourUrl = () => new URL(page.url()).searchParams.get('tour') || '';

  // 1. Page Compétitions : la Coupe du monde, la CdM des clubs et l'Intercontinentale en « Mondial », Euro et Ligue des nations en Europe
  await page.goto(`${base}/?p=competitions&${q}`);
  await page.waitForSelector('.menu-ligne[data-k="cdm"]', { timeout: 20000 });
  const monde = await page.$$eval('.comp-sec[data-sec="monde"] .menu-ligne', e => e.map(x => x.dataset.k));
  ok(['cdm', 'cdmc', 'ci'].every(k => monde.includes(k)), 'Compétitions : Mondial = ' + monde.join(','));
  ok(await page.$$eval('.comp-sec[data-sec="uefa"] .menu-ligne', e => ['euro', 'ldn'].every(k => e.some(x => x.dataset.k === k))), 'Compétitions : Euro et Ligue des nations en Europe');
  ok(await debord() <= 0, 'Compétitions : pas de débordement horizontal');
  await images();
  await page.screenshot({ path: `${out}/i01-competitions.png` });

  // 2. Coupe du monde : ouverture, onglets, tour par défaut, tableau final
  await page.click('.menu-ligne[data-k="cdm"]');
  await page.waitForSelector('#comp-tabs .subtab-btn.active', { timeout: 20000 }); await calme();
  ok(new URL(page.url()).searchParams.get('c') === 'cdm' && /^2026-/.test(tourUrl()), 'page Compétitions -> ?c=cdm&tour=' + tourUrl() + ' (id de tour avec édition)');
  ok((await onglets()).join() === 'apercu,matchs,classement,stats,histo', 'CdM : 5 onglets ' + (await onglets()).join());
  await onglet('matchs');
  let ss = await sections();
  const ouvertes = ss.filter(x => x.ouvert).map(x => x.t);
  ok(ouvertes.length === 1 && ouvertes[0] === 'Finale', 'défaut : section la plus récente jouée dépliée = ' + ouvertes.join());
  const pos = (re) => ss.findIndex(x => re.test(x.t));
  ok(pos(/^Éliminatoires · J1$/) === 0 && pos(/Phase de groupes · J1/) > 0 && pos(/^Finale$/) === ss.length - 1, 'sections en ordre chronologique (' + ss.slice(0, 2).map(x => x.t).join(' / ') + ' … ' + ss[ss.length - 1].t + ')');
  ok(ss.every(x => /2026/.test(x.s)), 'chaque section porte son édition (sous-titre)');
  ok((await page.$$('#mt-liste .fr-card')).length === 0, 'finale sans la France : pas de carte française');
  await page.screenshot({ path: `${out}/i02-cdm-finale.png` });
  await onglet('classement');
  ok(await page.isVisible('#bracket-section') && (await page.$$('#bracket-container .br-col')).length >= 2, 'tableau final : ' + (await page.$$('#bracket-container .br-col')).length + ' colonnes');
  ok(await page.$eval('#bracket-container .bracket', e => e.hasAttribute('data-noswipe') && e.scrollWidth >= e.clientWidth), 'tableau final : bloc data-noswipe');
  ok(await debord() <= 0, 'CdM finale : pas de débordement horizontal');

  // 3. Phase de groupes J1 : classements de groupe, France en premier
  await aller('c=cdm&tour=2026-phase-de-groupes-j1&onglet=classement');
  const details = await page.$$eval('#standings-container details.grp', d => d.map(x => ({ o: x.open, t: x.textContent })));
  ok(details.length >= 1 && details[0].o === true, `tableaux de groupe : ${details.length} groupe(s), le premier ouvert`);
  ok(details.length > 0 && /FRA/.test(details[0].t), 'groupe de la France en premier');
  ok(await page.$$eval('#standings-container tr.is-fr-row', r => r.length) >= 1, 'France surlignée dans le tableau');
  ok(!(await page.isVisible('#bracket-section')), 'pas de tableau final pour un tour de groupes');
  await page.click('#standings-title .info-btn');
  ok(/Qualifié/.test(await page.textContent('#info-pop')), 'info-bulle des classements : légende des zones');
  await page.keyboard.press('Escape');
  await images();
  await page.screenshot({ path: `${out}/i04-cdm-groupes.png` });
  await onglet('matchs');
  const j1 = await section(/Phase de groupes · J1/);
  ok(j1 && j1.ouvert, 'tour J1 demandé par l\'URL : section dépliée');
  ok(await page.$$eval(`#mt-c-${j1.i} .is-fr`, r => r.length) >= 1, 'France surlignée dans les matchs');

  // 4. Fiche de match France - Sénégal
  await page.locator(`#mt-c-${j1.i} button.mj-m`, { hasText: 'Sénégal' }).first().click();
  await page.waitForSelector('#match-modal.open');
  const tete = await page.textContent('#modal-round');
  ok(/Phase de groupes/.test(tete) && /Groupe I/.test(tete), 'en-tête de fiche : ' + tete);
  await page.waitForFunction(() => (document.getElementById('modal-body-content').textContent.match(/'/g) || []).length > 3, null, { timeout: 15000 }).catch(() => {});
  ok(!(await page.$('#match-modal .club-link[onclick*="openClub"]')) && !!(await page.$('#match-modal .club-link[onclick*="openNation"]')), 'sélection : lien vers la fiche de nation (jamais vers une fiche de club)');
  ok(((await page.textContent('#modal-body-content')).match(/'/g) || []).length > 3, 'déroulé affiché');
  await page.click('[data-view="stats"]');
  await page.waitForSelector('#modal-body-content svg', { timeout: 10000 });
  const st = await page.textContent('#modal-body-content');
  ok(/Momentum/.test(st) && /Buts attendus/.test(st), 'stats : momentum + xG');
  ok(await page.$$eval('#modal-body-content svg', s => s.length) >= 1, 'momentum : graphique présent');
  await page.screenshot({ path: `${out}/i05-cdm-fiche-stats.png` });
  await page.click('[data-view="lineups"]');
  await page.waitForFunction(() => document.querySelectorAll('#modal-body-content .player-dot').length >= 22, null, { timeout: 10000 }).catch(() => {});
  ok((await page.$$('#modal-body-content .player-dot')).length >= 22, 'compos : 22 titulaires au moins');
  await page.keyboard.press('Escape'); await page.waitForSelector('#match-modal.open', { state: 'detached', timeout: 1000 }).catch(() => {});

  // 5. Fiche depuis le tableau final
  await aller('c=cdm&onglet=classement');
  await page.click('#bracket-container button.br-m >> nth=0');
  await page.waitForSelector('#match-modal.open');
  ok(/(Seizi|Huiti|Quart|Demi|Finale|place)/i.test(await page.textContent('#modal-round')), 'fiche ouverte depuis le tableau final : ' + await page.textContent('#modal-round'));

  // 6. Euro, éliminatoires de la Coupe du monde
  await aller('c=euro&onglet=matchs');
  ok((await sections()).some(x => x.ouvert && x.t === 'Finale'), 'Euro : section « Finale » dépliée par défaut');
  ok(await page.$$eval('#mt-liste .mj-av.cour', e => e.length) === 0, 'Euro terminé : aucun badge « en cours »');
  await onglet('classement');
  ok(await page.isVisible('#bracket-section'), 'Euro : tableau final');
  await page.screenshot({ path: `${out}/i06-euro.png` });
  await aller('c=cdm&tour=2026-eliminatoires-j9&onglet=classement');
  const grQ = await page.$$eval('#standings-container details.grp', d => d.length);
  ok(grQ >= 1, `CdM éliminatoires : ${grQ} groupes de qualification`);
  ok(await debord() <= 0, 'CdM éliminatoires : pas de débordement horizontal');
  await page.screenshot({ path: `${out}/i07-cdm-elim.png` });
  await onglet('matchs');
  ok((await sections()).some(x => x.ouvert && x.t === 'Éliminatoires · J9'), 'CdM éliminatoires : section « Éliminatoires · J9 » dépliée');

  // 7. Ligue des nations : défaut en phase de ligue, puis un tour à venir (programme)
  await aller('c=ldn&onglet=matchs');
  ss = await sections();
  ok(ss.filter(x => x.ouvert).some(x => /Phase de ligue|Barrages|Quarts|Demi|Finale/.test(x.t)), 'LdN : section par défaut ' + ss.filter(x => x.ouvert).map(x => x.t).join());
  const fut = ss.find(x => x.avenir);
  if (!fut) console.log('[INFO] LdN : plus aucun tour à venir dans les données, contrôles du programme sautés');
  else {
    await deplier(fut.i);
    const lignes = await page.$$eval(`#mt-c-${fut.i} .mj-m`, e => e.map(x => ({ tag: x.tagName, t: x.textContent })));
    ok(lignes.length >= 2 && lignes.every(l => l.tag === 'DIV'), `tour à venir « ${fut.t} » : ${lignes.length} lignes de programme, aucune cliquable`);
    ok(lignes.every(l => /\d{2}:\d{2}/.test(l.t)), 'programme : heure de Paris');
    await page.screenshot({ path: `${out}/i08-ldn-avenir.png` });
    ok(await debord() <= 0, 'LdN à venir : pas de débordement horizontal');
  }

  // 8. « À déterminer » : une compétition dont le programme contient des équipes encore inconnues (choisie d'après les données)
  const trouve = await page.evaluate(async (d) => {
    const idx = await (await fetch(d + 'internationales/index.json')).json();
    for (const [k, c] of Object.entries(idx.competitions)) for (const e of c.editions) {
      if (!e.a_venir) continue;
      const p = await (await fetch(`${d}internationales/${k}/${e.edition}/programme.json`)).json().catch(() => null);
      const m = p && p.matchs.find(x => !x.home_team || !x.away_team);
      if (m) return { k, ed: String(e.edition), tour: m.tour };
    }
    return null;
  }, donnees);
  if (!trouve) console.log('[INFO] aucun programme avec équipe à déterminer : contrôle « À déterminer » sauté');
  else {
    await aller(`c=${trouve.k}&onglet=matchs`);
    const s = await section(new RegExp('^' + trouve.tour.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '$'));
    ok(s && s.avenir && /À déterminer/.test(await page.textContent(`#mt-c-${s.i}`)), `${trouve.k} « ${trouve.tour} » (à venir) : « À déterminer » affiché`);
    if (await page.$('#comp-tabs [data-cp="classement"]')) {
      await aller(`c=${trouve.k}&onglet=classement&tour=` + (await page.evaluate(() => new URL(location.href).searchParams.get('tour'))));
      if (await page.isVisible('#bracket-section')) ok(/À déterminer/.test(await page.textContent('#bracket-container')), trouve.k + ' : tableau final avec places à déterminer');
    }
    ok(await debord() <= 0, trouve.k + ' : pas de débordement horizontal');
    await page.screenshot({ path: `${out}/i09-a-determiner.png` });
  }

  // 9. Coupe intercontinentale : finale 2026 (PSG)
  await aller('c=ci&onglet=matchs');
  ok((await onglets()).length === 5, 'CI : 5 onglets ' + (await onglets()).join());
  const cif = await section(/Finale de la Coupe intercontinentale/);
  ok(cif && /Paris/.test(await page.textContent(`#mt-c-${cif.i}`)), 'CI : finale avec le PSG');

  // 10. Coupe du monde des clubs : finale Chelsea - PSG ; flux réduit (match sans momentum, choisi d'après les fichiers publiés)
  await aller('c=cdmc&onglet=matchs&tour=2025-finale');
  const f = await section(/^Finale$/);
  ok(await page.$$eval(`#mt-c-${f.i} .is-fr`, r => r.length) >= 1, 'CdM clubs : PSG surligné');
  const reduit = await page.evaluate(async (d) => {
    for (const k of ['cdmc', 'ci']) {
      const idx = await (await fetch(d + 'internationales/index.json')).json();
      for (const e of (idx.competitions[k] || { editions: [] }).editions) {
        const i = await (await fetch(`${d}internationales/${k}/${e.edition}/index.json`)).json().catch(() => null);
        for (const j of (Array.isArray(i) ? i : [])) {
          const jour = await (await fetch(`${d}internationales/${k}/${e.edition}/${j.fichier}`)).json().catch(() => null);
          const m = jour && Object.values(jour.competitions).flatMap(c => c.matches).find(x => x.flux === 'reduit' && !(x.momentum || []).length);
          if (m) return { k, ed: String(e.edition), tour: m.round.name, dom: m.home_team.name };
        }
      }
    }
    return null;
  }, donnees);
  if (!reduit) console.log('[INFO] plus aucun match en flux réduit (cdmc / ci) : contrôle du message sauté');
  else {
    await aller(`c=${reduit.k}&onglet=matchs`);
    let ligne = null;
    for (const s of (await sections()).filter(x => x.t.startsWith(reduit.tour))) {
      await deplier(s.i);
      ligne = page.locator(`#mt-c-${s.i} button.mj-m`, { hasText: reduit.dom }).first();
      if (await ligne.count()) break;
    }
    await ligne.click(); await page.waitForSelector('#match-modal.open');
    await page.click('[data-view="stats"]');
    await page.waitForFunction(() => /pas de graphique de pression|nécessaires au graphique de pression/.test(document.getElementById('modal-body-content').textContent), null, { timeout: 10000 }).catch(() => {});
    ok(/pas de graphique de pression|nécessaires au graphique de pression/.test(await page.textContent('#modal-body-content')), `flux réduit (${reduit.k}, ${reduit.dom}) : message à la place du momentum`);
    await page.screenshot({ path: `${out}/i10-flux-reduit.png` });
    await page.keyboard.press('Escape');
  }
  ok(await debord() <= 0, 'CdM clubs : pas de débordement horizontal');

  // 11. Non-régression : coupes d'Europe (focus sur les clubs français conservé, pas de tableau final en phase de ligue)
  await aller('c=ucl&tour=j5&onglet=matchs');
  const jc = await section(/^Journée 5$/);
  ok(jc && jc.ouvert && (await page.$$(`#mt-c-${jc.i} .fr-card`)).length >= 1, 'LDC J5 : section dépliée avec les cartes des clubs français');
  await onglet('classement');
  ok(!(await page.isVisible('#bracket-section')), 'LDC J5 : pas de tableau final');
  ok(await debord() <= 0, 'LDC : pas de débordement horizontal');
  await page.screenshot({ path: `${out}/i12-ldc.png` });

  const inattendus = manquants.filter(u => !attendu(u));
  ok(inattendus.length === 0, '404 inattendus : ' + (inattendus.length ? inattendus.slice(0, 4).join(' | ') : 'aucun'));
  ok(erreurs.length === 0, 'console : ' + (erreurs.length ? erreurs.slice(0, 5).join(' | ') : '0 erreur'));
  await browser.close();
  console.log(echecs ? `[BILAN] ${echecs} échec(s)` : '[BILAN] tout est bon');
  process.exit(echecs ? 1 : 0);
})();
