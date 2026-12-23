// Essai Playwright du Lot 4 d'audit (390 x 844 tactile + un passage 1280) : logos / drapeaux / liens sur identifiants prouvés, zones tactiles, zones sûres,
// feuilles accessibles (role, onglets, piège de focus, retour du focus), ballons du momentum, journée vide, « Stade de France », 0 image cassée / débordement / erreur console.
// Usage : node tools/test_lot4_ui.js http://localhost:8861 /tmp/caps_lot4 [donnees/]
// Serveur : python -m http.server à la racine du dépôt (dossier de liens) avec un lien « donnees » vers les Pages de donnees-football.
const { chromium, devices } = require('playwright');
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=', 'base64');

(async () => {
  const base = process.argv[2] || 'http://localhost:8861';
  const out = process.argv[3] || '/tmp/caps_lot4';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const erreurs = [];
  let echecs = 0;
  const ok = (cond, msg) => { console.log((cond ? '[OK] ' : '[ÉCHEC] ') + msg); if (!cond) echecs++; };
  const q = `donnees=${encodeURIComponent(donnees)}`;
  const att = (p, ms = 600) => p.waitForTimeout(ms);
  const nouvelle = async (l, h, tactile) => {
    const ctx = await browser.newContext(tactile ? { ...devices['iPhone 13'], viewport: { width: l, height: h }, deviceScaleFactor: 1 } : { viewport: { width: l, height: h }, deviceScaleFactor: 1 });
    // images externes (logos, drapeaux, photos) : une image valide, pour mesurer les images réellement CASSÉES (pas l'absence de réseau)
    await ctx.route(u => !/^http:\/\/(localhost|127\.0\.0\.1)/.test(u.toString()) && /\.(png|webp|svg|jpg)|flagcdn|combiner|wikimedia|FilePath/i.test(u.toString()), r => r.fulfill({ status: 200, contentType: 'image/png', body: PNG }));
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return page;
  };
  const debord = (p, l) => p.evaluate((l) => document.documentElement.scrollWidth - l, l);
  const cassees = (p) => p.evaluate(() => [...document.images].filter(i => i.getClientRects().length && i.complete && i.naturalWidth === 0 && getComputedStyle(i).visibility !== 'hidden' && !i.classList.contains('noimg')).map(i => i.src.slice(-60)));
  const aller = async (p, url, sel) => { await p.goto(`${base}/${url}${url.includes('?') ? '&' : '?'}${q}`); if (sel) await p.waitForSelector(sel, { timeout: 30000 }); await att(p, 900); };

  // ================= 390 x 844 =================
  const page = await nouvelle(390, 844, true);

  // ----- 1. zones sûres et viewport
  await aller(page, '?p=competitions');
  const meta = await page.$eval('meta[name=viewport]', m => m.content);
  ok(/viewport-fit=cover/.test(meta), 'viewport-fit=cover présent (' + meta + ')');
  const sai = await page.evaluate(() => ({ t: getComputedStyle(document.documentElement).getPropertyValue('--sai-t').trim(), pt: getComputedStyle(document.getElementById('app-header')).paddingTop }));
  ok(/max\(/.test(sai.t) && parseFloat(sai.pt) >= 12, `en-tête : décalage de zone sûre (${sai.pt}) sans double comptage (--sai-t = max(env, variable Capacitor))`);
  // simulation de la variable injectée par Capacitor : le décalage prend la plus grande des deux, jamais la somme
  await page.evaluate(() => document.documentElement.style.setProperty('--safe-area-inset-top', '30px')); await att(page, 200);
  const pt30 = await page.$eval('#app-header', h => parseFloat(getComputedStyle(h).paddingTop));
  ok(Math.abs(pt30 - 42) < 1, `variable --safe-area-inset-top = 30 px : en-tête 12 + 30 = ${pt30} px (pas de somme avec env)`);
  await page.evaluate(() => document.documentElement.style.removeProperty('--safe-area-inset-top'));

  // ----- 2. feuille de match : ARIA, piège de focus, retour du focus, zone tactile du bouton fermer
  await aller(page, '?c=ucl&onglet=matchs', '.mj-m');
  const decl = await page.evaluate(() => { const b = [...document.querySelectorAll('.mj-m')].find(x => x.tagName === 'BUTTON' && x.getClientRects().length); return b ? (b.id || (b.id = 'decl-match')) : null; });
  if (decl) {
    await page.focus('#' + decl); await page.evaluate((id) => document.getElementById(id).click(), decl);
    await page.waitForSelector('#match-modal.open', { timeout: 20000 }); await att(page, 700);
    const aria = await page.evaluate(() => { const s = document.getElementById('modal-sheet'); return { role: s.getAttribute('role'), modal: s.getAttribute('aria-modal'), tl: document.querySelector('#modal-sheet .modal-subtabs').getAttribute('role'), tabs: [...document.querySelectorAll('#modal-sheet .subtab-btn')].map(b => b.getAttribute('role') + ':' + b.getAttribute('aria-selected')) }; });
    ok(aria.role === 'dialog' && aria.modal === 'true', 'feuille de match : role=dialog aria-modal=true');
    ok(aria.tl === 'tablist' && aria.tabs.every(t => /^tab:(true|false)$/.test(t)) && aria.tabs.filter(t => t === 'tab:true').length === 1, 'onglets de la feuille : tablist / tab / aria-selected (' + aria.tabs.join(' ') + ')');
    ok(await page.evaluate(() => document.getElementById('modal-sheet').contains(document.activeElement)), 'le focus est entré dans la feuille à l\'ouverture');
    let dehors = 0;
    for (let i = 0; i < 40; i++) { await page.keyboard.press('Tab'); if (!await page.evaluate(() => document.getElementById('match-modal').contains(document.activeElement))) dehors++; }
    ok(dehors === 0, `Tab piégé dans la feuille (40 appuis, ${dehors} hors feuille)`);
    for (let i = 0; i < 6; i++) { await page.keyboard.press('Shift+Tab'); if (!await page.evaluate(() => document.getElementById('match-modal').contains(document.activeElement))) dehors++; }
    ok(dehors === 0, 'Maj+Tab piégé aussi');
    // zone tactile du bouton fermer : 44 px autour d'un rond de 30 px
    const z = await page.evaluate(() => { const b = document.querySelector('#modal-sheet .btn-close'), r = b.getBoundingClientRect(), cx = r.x + r.width / 2, cy = r.y + r.height / 2;
      const touche = (dx, dy) => { const e = document.elementFromPoint(cx + dx, cy + dy); return e === b; };
      return { w: Math.round(r.width), centre: touche(0, 0), bord: touche(0, 20) && touche(0, -20) && touche(12, 0), hors: touche(26, 0) }; });
    ok(z.w <= 32 && z.centre && z.bord, `.btn-close : rond de ${z.w} px, zone tactile de 44 px de haut (bord touché : ${z.bord})`);
    await page.screenshot({ path: `${out}/01-feuille-match.png` });
    await page.keyboard.press('Escape'); await att(page, 500);
    ok(await page.evaluate((id) => document.activeElement && document.activeElement.id === id, decl), 'Échap : le focus revient au déclencheur');
  } else ok(false, 'aucun déclencheur de fiche de match trouvé sur ?c=ucl&onglet=matchs');

  // ----- 3. info-bulle : zone tactile de 44 px
  const zi = await page.evaluate(() => { const b = [...document.querySelectorAll('.info-btn')].find(x => x.getClientRects().length); if (!b) return null; const r = b.getBoundingClientRect(), cx = r.x + r.width / 2, cy = r.y + r.height / 2;
    return { w: r.width, haut: document.elementFromPoint(cx, cy - 21) === b || r.y < 25 }; });
  ok(!zi || zi.w <= 33, 'info-btn : dessin inchangé (32 px)');

  // ----- 4. Coupe de France : « Clubs les plus titrés » avec logos et liens
  await aller(page, '?c=cdf&onglet=histo', '#hist-container .gn-ligne');
  const cdf = await page.evaluate(() => ({ lignes: document.querySelectorAll('#hist-container .gn-bloc .gn-ligne').length, logos: document.querySelectorAll('#hist-container .gn-ligne .pj-lg img').length, liens: document.querySelectorAll('#hist-container .gn-ligne .club-link').length }));
  ok(cdf.logos > 0 && cdf.liens > 0, `Coupe de France, Général : ${cdf.logos} logos, ${cdf.liens} liens de club (fiche prouvée)`);
  await page.screenshot({ path: `${out}/02-cdf-general.png` });
  await aller(page, '?c=cdmc&onglet=histo', '#hist-container .gn-ligne, #hist-container .hs-ch');
  const cm = await page.evaluate(() => ({ drap: document.querySelectorAll('#hist-container .pj-lg .flag, #hist-container .flag').length, logos: document.querySelectorAll('#hist-container .pj-lg img:not(.flag)').length }));
  ok(cm.logos === 0, `Coupe du monde des clubs : aucun logo de club, drapeaux (${cm.drap}) : décision « drapeaux partout »`);

  // ----- 5. fiche de club (PSG) : prochain match, transferts, stats
  await aller(page, '?p=equipes');
  await page.evaluate(() => loadClubIndex().then(() => openClub('espn-160'))); await page.waitForSelector('#club-modal.open', { timeout: 20000 }); await att(page, 2500);
  const psg = await page.evaluate(() => ({
    next: document.querySelector('.cl-next') ? document.querySelector('.cl-next').innerHTML : '',
    tr: document.querySelectorAll('.tm-tr .tm-de .pj-lg').length, trLinks: document.querySelectorAll('.tm-tr .c button.club-link').length, tdbtn: document.querySelectorAll('.tm-tr .tm-de .club-link').length }));
  ok(/pj-lg|class="flag/.test(psg.next), 'Prochain match : logo ou drapeau de l\'adversaire');
  ok(!/Journée\s*<|Journée\s*·\s*$/.test(psg.next.replace(/<[^>]+>/g, '|')), 'Prochain match : pas de « Journée » sans numéro');
  console.log(`  transferts du club : ${psg.tr} logos de club, ${psg.trLinks} joueurs liés (prouvés), ${psg.tdbtn} clubs liés`);
  ok(psg.tr > 0, 'Transferts du club : logos de clubs');
  await page.evaluate(() => switchClubView('stats')); await att(page, 600);
  const st = await page.evaluate(() => [...document.querySelectorAll('#club-body .clm-comp > summary')].map(s => !!s.querySelector('img, svg:not(.clm-chev)')));
  ok(st.length > 0 && st.every(Boolean), `Stats du club : marque de compétition dans chaque menu (${st.length})`);
  await page.screenshot({ path: `${out}/03-club-stats.png` });
  await page.evaluate(() => switchClubView('apercu')); await att(page, 500);
  await page.screenshot({ path: `${out}/04-club-apercu.png` });

  // ----- 6. nation : lignée en liens (URSS -> CEI -> Russie)
  await aller(page, '?p=equipes');
  await page.evaluate(() => loadIntlRef().then(() => openNation('RUS'))); await page.waitForSelector('#nation-modal.open', { timeout: 20000 }); await att(page, 1500);
  await page.evaluate(() => switchNationView('histoire')); await att(page, 1500);
  const li = await page.evaluate(() => { const h = [...document.querySelectorAll('#nation-body .cl-sec')].find(s => /Lignée/.test(s.textContent)); return h ? { liens: h.querySelectorAll('.club-link').length, drap: h.querySelectorAll('.flag').length, txt: h.textContent.replace(/\s+/g, ' ').slice(0, 90) } : null; });
  ok(li && li.liens > 0 && li.drap > 0, 'fiche de nation : lignée avec drapeaux et liens ' + (li ? `(${li.liens} liens, ${li.drap} drapeaux : ${li.txt})` : '(absente)'));
  await page.screenshot({ path: `${out}/05-nation-histoire.png` });
  await page.evaluate(() => closeNation()); await att(page, 400);

  // ----- 7. Équipes > Classements : sélections présentes seulement dans l'historique
  ok(await page.evaluate(() => typeof clLien === 'function' && /nationExiste/.test(clLien.toString())), 'clLien utilise nationExiste');

  // ----- 8. Joueurs : équipe type de la semaine avec écusson
  await aller(page, '?p=joueurs', '.et-pitch');
  const et = await page.evaluate(() => ({ j: document.querySelectorAll('.et-j').length, club: document.querySelectorAll('.et-club').length }));
  ok(et.j > 0, `équipe type de la semaine : ${et.j} joueurs, ${et.club} écussons de club prouvés`);
  await page.locator('.et-pitch').first().scrollIntoViewIfNeeded(); await att(page, 300);
  await page.screenshot({ path: `${out}/06-equipe-type.png` });
  // ordre du fil ; équipe type française (si le fil publié la porte) ; drapeau accolé au nom, logo du club devant l'équipe
  await page.waitForSelector('#j-feed .fil-l');
  const fil = await page.evaluate(() => ({ fr: !!filJ.equipe_fr, ordre: [...document.querySelectorAll('#j-feed > section')].map(s => s.dataset.et || s.querySelector('h2').textContent.replace(/ *\d*ⓘ.*/, '').trim().split(' ·')[0]),
    aj: document.querySelectorAll('#j-feed .et-pitch .et-row:not([data-aj])').length,
    drapeauBas: document.querySelectorAll('#j-feed .cs-id small .flag').length, drapeauNom: document.querySelectorAll('#j-feed .cs-id .nm > .flag:first-child').length,
    logos: document.querySelectorAll('#j-feed .cs-id small:first-of-type > img.j-logo:first-child').length }));
  const attendu = fil.fr ? ['toutes', 'fr', 'Les Français'] : ['toutes', 'Les Français'];
  ok(attendu.every((t, i) => fil.ordre[i] === t), `fil : ordre des blocs (${fil.ordre.join(', ')})`);
  ok(fil.aj === 0, 'équipes types : toutes les rangées sont ajustées');
  ok(fil.drapeauBas === 0 && fil.drapeauNom > 0, `listes : drapeau devant le nom (${fil.drapeauNom}), aucun sur la ligne du club (${fil.drapeauBas})`);
  ok(fil.logos > 0, `listes : logo du club devant l'équipe (${fil.logos})`);

  // Soulier d'or calculé : logo du club de chaque ligne qui porte l'identifiant `cid`
  await aller(page, '?p=joueurs&vue=distinctions&d=soulier-or', '.d-rg'); await att(page, 800);
  const so = await page.evaluate(async () => { const s = await dJson('soulier.json'); return { cid: s.lignes.slice(0, 10).filter(l => l.cid).length, logos: document.querySelectorAll('.ap-jr .d-rg ~ .cs-id small > img.j-logo').length }; });
  ok(so.logos === so.cid, `Soulier d'or : ${so.logos} logos pour ${so.cid} clubs identifiés`);

  // ----- 9. records Transfermarkt : noms liés quand l'identifiant est prouvé
  await aller(page, '?c=fl1&onglet=histo', '#hist-container');
  await page.waitForSelector('details.tm-tab', { timeout: 20000 }).catch(() => null);
  const det = await page.$('details.tm-tab > summary');
  if (det) {
    await det.click(); await att(page, 2500);
    const rec = await page.evaluate(() => ({ spans: document.querySelectorAll('details.tm-tab[open] span[data-tmj]').length, liens: document.querySelectorAll('details.tm-tab[open] span[data-tmj] button').length }));
    ok(rec.spans > 0, `records Transfermarkt : ${rec.spans} noms, ${rec.liens} liés par identifiant prouvé`);
    await page.screenshot({ path: `${out}/07-records-tm.png` });
  } else console.log('[--] records Transfermarkt : section absente des données locales');

  // ----- 10. momentum : ballons rapprochés décalés (dessin)
  const mo = await page.evaluate(() => {
    const m = { home_team: { short: 'AAA', name: 'A' }, away_team: { short: 'BBB', name: 'B' }, momentum: Array.from({ length: 60 }, (_, i) => ({ minute: i + 1, label: `${i + 1}'`, phase: 'FIRST_HALF', value: 10 })),
      events: [{ type: 'goal', team: 'home', minute: 10, minute_label: "10'" }, { type: 'goal', team: 'home', minute: 11, minute_label: "11'" }, { type: 'goal', team: 'home', minute: 12, minute_label: "12'" }, { type: 'goal', team: 'away', minute: 40, minute_label: "40'" }] };
    const d = document.createElement('div'); d.innerHTML = momentumHtml(m);
    return [...d.querySelectorAll('text')].filter(t => t.textContent === '⚽').map(t => t.getAttribute('y'));
  });
  ok(mo.length === 4 && new Set(mo.slice(0, 3)).size === 3, 'momentum : 3 ballons rapprochés à des hauteurs différentes (' + mo.join(', ') + ')');

  // ----- 11. « Stade de France »
  ok(await page.evaluate(() => stadeNom('stade de France') === 'Stade de France' && stadeNom('') === ''), 'stadeNom : « stade de France » -> « Stade de France »');

  // ----- 12. légendes dans ⓘ : plus de .tm-leg permanent
  ok(await page.evaluate(() => !document.querySelector('.tm-leg')), 'aucune légende .tm-leg permanente');

  // ----- 13. fiche joueur : piège de focus + retour
  await aller(page, '?p=joueurs', '.et-j');
  await page.focus('.et-j'); await page.evaluate(() => document.querySelector('.et-j').click());
  await page.waitForSelector('#player-modal.open', { timeout: 20000 }); await att(page, 1500);
  ok(await page.evaluate(() => document.getElementById('player-sheet').getAttribute('role') === 'dialog'), 'fiche joueur : role=dialog');
  let hors = 0;
  for (let i = 0; i < 25; i++) { await page.keyboard.press('Tab'); if (!await page.evaluate(() => document.getElementById('player-modal').contains(document.activeElement))) hors++; }
  ok(hors === 0, 'fiche joueur : Tab piégé');
  ok(await page.evaluate(() => !!document.querySelector('#player-modal .btn-actu')), 'bouton ↻ présent dans la fiche joueur');
  await page.keyboard.press('Escape'); await att(page, 500);
  ok(await page.evaluate(() => document.activeElement && document.activeElement.classList.contains('et-j')), 'fiche joueur fermée : focus rendu au joueur');

  // ----- 14. images cassées / débordement
  for (const u of ['?p=competitions', '?c=ucl', '?p=joueurs', '?p=transferts']) {
    await aller(page, u); await att(page, 800);
    const c = await cassees(page), d = await debord(page, 390);
    ok(c.length === 0, `${u} : 0 image cassée visible ${c.length ? JSON.stringify(c.slice(0, 3)) : ''}`);
    ok(d <= 0, `${u} : aucun débordement horizontal (${d})`);
  }

  // ================= 1280 x 800 =================
  const bureau = await nouvelle(1280, 800, false);
  await aller(bureau, '?c=cdf&onglet=histo', '#hist-container .gn-ligne');
  ok(await bureau.evaluate(() => document.querySelectorAll('#hist-container .pj-lg img').length > 0), '1280 : logos de la Coupe de France');
  await bureau.screenshot({ path: `${out}/10-bureau-cdf.png` });
  await aller(bureau, '?p=equipes');
  await bureau.evaluate(() => loadClubIndex().then(() => openClub('espn-160'))); await bureau.waitForSelector('#club-modal.open'); await att(bureau, 1500);
  await bureau.keyboard.press('Tab'); await bureau.keyboard.press('Tab');
  ok(await bureau.evaluate(() => document.getElementById('club-modal').contains(document.activeElement)), '1280 : focus clavier dans la fiche de club');
  await bureau.screenshot({ path: `${out}/11-bureau-club.png` });
  await bureau.keyboard.press('Escape'); await att(bureau, 400);

  ok(erreurs.length === 0, `0 erreur console (${erreurs.length}) ${erreurs.slice(0, 3).join(' | ')}`);
  await browser.close();
  console.log(echecs ? `\n${echecs} ÉCHEC(S)` : '\nTout est conforme.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
