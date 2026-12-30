// Note d'intérêt : badge dans la liste du jour et bloc de la fiche de match. Playwright 390 x 844 et 360 x 740, sans réseau externe.
// Usage : node tools/test_interet_ui.js <url du serveur d'essai> [dossier de captures] [donnees/] [jour AAAA-MM-JJ]
const { chromium } = require('playwright');
const base = process.argv[2] || 'http://localhost:8830', dossier = process.argv[3] || '/tmp/caps_interet', donnees = process.argv[4] || 'donnees/', jour = process.argv[5] || '2026-10-18';
require('fs').mkdirSync(dossier, { recursive: true });
let echecs = 0;
const ok = (c, m) => { console.log((c ? 'OK   ' : 'ECHEC ') + m); if (!c) echecs++; };
(async () => {
  const b = await chromium.launch();
  for (const [w, h] of [[390, 844], [360, 740]]) {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, hasTouch: true, deviceScaleFactor: 2 });
    let couper = false;
    await ctx.route(u => !/^(localhost|127\.0\.0\.1)$/.test(u.hostname), r => r.abort());
    await ctx.route(/\/interet\//, r => couper ? r.fulfill({ status: 404, body: '' }) : r.continue());
    const p = await ctx.newPage(), err = [];
    p.on('pageerror', e => err.push(String(e)));
    await p.goto(`${base}/index.html?donnees=${donnees}&j=${jour}`);
    await p.waitForSelector('.mj-comp-h');
    await p.waitForSelector('.mj-int', { state: 'attached', timeout: 15000 });
    await p.evaluate(() => { const x = document.querySelector('.mj-comp-h[data-k="fl1"]'); if (x.getAttribute('aria-expanded') !== 'true') x.click(); });
    const R = await p.evaluate(() => {
      const L = [...document.querySelectorAll('.mj-comp[data-k="fl1"] .mj-m')];
      return { n: L.length, bad: L.filter(e => { const i = e.querySelector('.mj-int'); return i && (!/^\d{1,2},\d$/.test(i.textContent) || !e.getAttribute('aria-label').includes('intérêt ' + i.textContent)); }).length,
        notes: L.filter(e => e.querySelector('.mj-int')).length, deborde: L.filter(e => e.scrollWidth > e.clientWidth).length, page: document.documentElement.scrollWidth - innerWidth };
    });
    ok(R.notes > 0 && !R.bad, `${w} px : ${R.notes} match(s) noté(s) sur ${R.n} en Ligue 1, libellés justes`);
    ok(!R.deborde && R.page <= 0, `${w} px : aucun débordement dans la liste`);
    await p.locator('.mj-comp[data-k="fl1"]').screenshot({ path: `${dossier}/liste_${w}.png` });
    const T = await p.evaluate(() => {
      const L = [...document.querySelectorAll('#mj-liste .mj-top .mj-m')], v = L.map(e => parseFloat(e.querySelector('.mj-int').textContent.replace(',', '.')));
      const attendus = [...document.querySelectorAll('#mj-liste .mj-comp .mj-int')].filter(e => parseFloat(e.textContent.replace(',', '.')) >= 7).length;
      return { v, attendus, premier: document.querySelector('#mj-liste > *') === document.querySelector('#mj-liste .mj-top'), deborde: L.filter(e => e.scrollWidth > e.clientWidth).length };
    });
    ok(T.v.length === T.attendus && T.v.every((x, i) => x >= 7 && (!i || x <= T.v[i - 1])) && !T.deborde && (!T.v.length || T.premier), `${w} px : section « Matchs du jour » (${T.v.join(' ') || 'vide'})`);
    if (T.v.length) await p.locator('#mj-liste .mj-top').screenshot({ path: `${dossier}/avoir_${w}.png` });
    const note = await p.evaluate(() => { const e = document.querySelector('.mj-comp[data-k="fl1"] .mj-int'); const t = e.textContent; e.closest('button').click(); return t; });
    await p.waitForSelector('#match-modal.open .int-bloc');
    const F = await p.evaluate(() => { const e = document.querySelector('.int-bloc'); return { t: e.querySelector('.int-tot b').textContent, d: [...e.querySelectorAll('.int-det span')].map(x => x.textContent), o: e.scrollWidth - e.clientWidth }; });
    ok(F.t === note && F.d.length === 4 && F.d.every(x => /\d,\d$/.test(x)) && F.o <= 0, `${w} px : fiche de match, même note (${F.t}) et 4 composantes`);
    await p.waitForTimeout(400);
    await p.screenshot({ path: `${dossier}/fiche_${w}.png` });
    couper = true;   // fichiers de notes absents : la page reste entière, sans badge
    await p.goto(`${base}/index.html?donnees=${donnees}&j=${jour}`);
    await p.waitForSelector('.mj-comp-h');
    await p.waitForTimeout(800);
    ok(await p.evaluate(() => !document.querySelector('.mj-int') && !!document.querySelector('.mj-m')), `${w} px : sans fichier de notes, liste intacte et aucun badge`);
    ok(!err.length, `${w} px : aucune erreur JavaScript ${err[0] || ''}`);
    await ctx.close();
  }
  await b.close();
  console.log(echecs ? `${echecs} échec(s)` : 'Tout est bon');
  process.exit(echecs ? 1 : 0);
})();
