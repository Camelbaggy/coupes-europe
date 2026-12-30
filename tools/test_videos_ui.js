// Résumé vidéo de la fiche de match : aperçu, lecteur au toucher, vidéo non intégrable, absence. Playwright 390 x 844 et 360 x 740, sans réseau externe (fichiers de vidéos simulés).
// Usage : node tools/test_videos_ui.js <url du serveur d'essai> [dossier de captures] [donnees/] [jour AAAA-MM-JJ]
const { chromium } = require('playwright');
const base = process.argv[2] || 'http://localhost:8830', dossier = process.argv[3] || '/tmp/caps_videos', donnees = process.argv[4] || 'donnees/', jour = process.argv[5] || '2026-10-18';
require('fs').mkdirSync(dossier, { recursive: true });
let echecs = 0;
const ok = (c, m) => { console.log((c ? 'OK   ' : 'ECHEC ') + m); if (!c) echecs++; };
(async () => {
  const b = await chromium.launch();
  for (const [w, h] of [[390, 844], [360, 740]]) {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, hasTouch: true, deviceScaleFactor: 2 });
    let video = ['abcdefghijk', 'Ligue 1 <b>', 'fr', 1], refs = [];
    await ctx.route(u => !/^(localhost|127\.0\.0\.1)$/.test(u.hostname), r => r.abort());
    await ctx.route(/youtube-nocookie\.com/, r => { refs.push([r.request().url(), r.request().headers().referer || '']); r.fulfill({ contentType: 'text/html', body: '<body style="background:#123">lecteur</body>' }); });
    await ctx.route(/\/championnats\/videos\/fl1\.json/, r => video ? r.fulfill({ json: { version: 1, matchs: Object.fromEntries(ids.map(i => [i, video])) } }) : r.fulfill({ status: 404, body: '' }));
    let ids = [];
    const p = await ctx.newPage(), err = [];
    p.on('pageerror', e => err.push(String(e)));
    const ouvrir = async () => {
      await p.goto(`${base}/index.html?donnees=${donnees}&j=${jour}`);
      await p.waitForSelector('.mj-comp-h[data-k="fl1"]');
      await p.evaluate(() => { const x = document.querySelector('.mj-comp-h[data-k="fl1"]'); if (x.getAttribute('aria-expanded') !== 'true') x.click(); });
      await p.waitForSelector('.mj-comp[data-k="fl1"] .mj-m');
      await p.evaluate(() => document.querySelector('.mj-comp[data-k="fl1"] .mj-m').click());
      await p.waitForSelector('#match-modal.open .event-row');
      await p.waitForTimeout(500);
    };
    await ouvrir();
    ids = [await p.evaluate(() => activeMatch.match_id)];
    await ouvrir();
    const L = await p.evaluate(() => { const l = [...document.querySelectorAll('.mj-comp[data-k="fl1"] .mj-m')], a = l[0], s = a.querySelector('.mj-tv'), r = s && s.getBoundingClientRect(), n = a.querySelector('.mj-scs').getBoundingClientRect(), q = a.querySelector('.mj-eqs').getBoundingClientRect();
      return { nb: l.length, tv: document.querySelectorAll('.mj-tv').length, place: !!r && r.left >= q.right && r.right <= n.left && r.top >= a.getBoundingClientRect().top, lu: /résumé vidéo disponible/.test(a.getAttribute('aria-label')), o: a.scrollWidth - a.clientWidth }; });
    ok(L.nb > 1 && L.tv === 1 && L.place && L.lu && L.o <= 0, `${w} px : petite télé sur le seul match qui a un résumé, entre les équipes et le score ${JSON.stringify(L)}`);
    const R = await p.evaluate(() => { const e = document.querySelector('.vid-bloc'), s = e && e.querySelector('.vid-ecran').getBoundingClientRect(), a = e && e.querySelector('.vid-pied a');
      return e && { t: e.querySelector('.vid-pied span').textContent, tag: e.querySelector('.vid-ecran').tagName, w: s.width, h: s.height, o: e.scrollWidth - e.clientWidth, lien: a.href, ha: a.getBoundingClientRect().height, iframe: !!e.querySelector('iframe'), avant: !!e.nextElementSibling }; });
    ok(R && R.t === 'Résumé vidéo · Ligue 1 <b>' && R.tag === 'BUTTON' && !R.iframe && !refs.length, `${w} px : aperçu, chaîne échappée, aucun lecteur chargé d'avance`);
    ok(R && R.w >= 200 && R.h >= 200 && R.o <= 0 && R.ha >= 44 && R.lien === 'https://www.youtube.com/watch?v=abcdefghijk', `${w} px : ${R && Math.round(R.w)} x ${R && Math.round(R.h)}, sans débordement, lien YouTube`);
    await p.screenshot({ path: `${dossier}/apercu_${w}.png` });
    await p.click('.vid-ecran');
    await p.waitForSelector('.vid-ecran iframe');
    await p.waitForTimeout(400);
    ok(refs.length === 1 && refs[0][0].includes('/embed/abcdefghijk?autoplay=1') && refs[0][1].startsWith(base), `${w} px : lecteur chargé au toucher, avec l'adresse de la page`);
    ok(await p.evaluate(() => { const i = document.querySelector('.vid-ecran iframe'); return videoEnLecture() && document.activeElement === i; }), `${w} px : lecture reconnue (pas de nouveau dessin), focus sur le lecteur`);
    await p.evaluate(() => { switchModalView('stats'); });
    ok(await p.evaluate(() => !document.querySelector('#modal-body-content iframe')), `${w} px : changer d'onglet arrête la vidéo`);
    video = ['abcdefghijk', 'Premier League', 'en', 0]; await ouvrir();
    ok(await p.evaluate(() => { const e = document.querySelector('.vid-ecran'); return e.tagName === 'A' && e.target === '_blank' && /en anglais/.test(document.querySelector('.vid-pied').textContent); }), `${w} px : lecture refusée = ouverture dans YouTube, langue écrite`);
    video = ['"><script>', 'x', 'fr', 1]; await ouvrir();
    ok(await p.evaluate(() => !document.querySelector('.vid-bloc')), `${w} px : identifiant invalide = rien`);
    video = null; await ouvrir();
    ok(await p.evaluate(() => !document.querySelector('.vid-bloc') && !document.querySelector('.mj-tv') && !!document.querySelector('.event-row')), `${w} px : sans fichier, fiche intacte`);
    ok(!err.length, `${w} px : aucune erreur JavaScript ${err[0] || ''}`);
    await ctx.close();
  }
  await b.close();
  console.log(echecs ? `${echecs} échec(s)` : 'Tout est bon');
  process.exit(echecs ? 1 : 0);
})();
