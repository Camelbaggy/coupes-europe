// Compos de match : photo du joueur dans la pastille, numéro en repli (sans photo ou image en échec), aucun chevauchement. Playwright 390 x 844 et 360 x 740.
// Les images externes sont simulées (aucun réseau) : portrait de synthèse, une sur sept en échec.
// Usage : node tools/test_compos_photos_ui.js <url du serveur d'essai> [dossier de captures] [donnees/]
const { chromium } = require('playwright');
const base = process.argv[2] || 'http://localhost:8820', dossier = process.argv[3] || '/tmp/caps_compos', donnees = process.argv[4] || 'donnees/';
require('fs').mkdirSync(dossier, { recursive: true });
let echecs = 0;
const ok = (c, m) => { console.log((c ? 'OK   ' : 'ECHEC ') + m); if (!c) echecs++; };
const SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="38" r="20" fill="#c68642"/><path d="M12 100c0-30 18-40 38-40s38 10 38 40z" fill="#1e3a8a"/></svg>';
const mesurer = () => {
  const N = [...document.querySelectorAll('#pitch .player-node')], P = document.getElementById('pitch').getBoundingClientRect();
  const B = N.map(n => [n.querySelector('.player-dot'), n.querySelector('.player-label'), n.querySelector('.pn-rating'), n.querySelector('.pn-out')].filter(Boolean).map(e => e.getBoundingClientRect()));
  let chev = 0, hors = 0;
  B.forEach((a, i) => {
    a.forEach(r => { if (r.left < P.left - 0.5 || r.right > P.right + 0.5 || r.top < P.top - 0.5 || r.bottom > P.bottom + 0.5) hors++; });
    B.slice(i + 1).forEach(b => { if (a.some(r => b.some(q => Math.min(r.right, q.right) - Math.max(r.left, q.left) > 1 && Math.min(r.bottom, q.bottom) - Math.max(r.top, q.top) > 1))) chev++; });
  });
  // Alignement : photos d'une même rangée à la même hauteur, rangée centrée sur l'axe, gardien seul au milieu
  const C = N.map(n => { const q = n.querySelector('.player-dot').getBoundingClientRect(); return { y: Math.round(q.top - P.top), x: q.left + q.width / 2 - P.left - P.width / 2 }; });
  const rangs = {}; C.forEach(c => (rangs[c.y] = rangs[c.y] || []).push(c.x));
  const decentre = Object.values(rangs).filter(r => Math.abs(r.reduce((a, b) => a + b, 0) / r.length) > 1).length, L = Object.keys(rangs).map(Number).sort((a, b) => a - b);
  const gardiens = rangs[L[0]].length === 1 && rangs[L[L.length - 1]].length === 1;
  // Étiquette de chaque équipe : dans sa moitié de terrain, sans toucher un joueur
  const mil = P.top + P.height / 2, E = ['home', 'away'].map(c => document.querySelector('#pitch .pitch-eq.' + c)).map(e => e && e.getBoundingClientRect());
  const etiq = E.every(Boolean) && E[0].bottom < mil && E[1].top > mil && E[0].left > P.left && E[1].right < P.right && E.every(e => e.width > 20)
    && !E.some(e => B.some(a => a.some(q => Math.min(e.right, q.right) > Math.max(e.left, q.left) && Math.min(e.bottom, q.bottom) > Math.max(e.top, q.top))));
  const etoiles = (document.getElementById('modal-body-content').textContent.match(/⭐/g) || []).length;
  const ph = [...document.querySelectorAll('#modal-body-content .pn-ph')];
  return { etoiles, etiq, decentre, rangs: L.length, gardiens, n: N.length, chev, hors, haut: Math.round(P.height), photos: ph.filter(e => e.querySelector('img')).length, total: ph.length,
    cassees: ph.filter(e => { const i = e.querySelector('img'); return i && i.complete && !i.naturalWidth; }).length,
    sansNumero: ph.filter(e => !e.querySelector('img') && !/\d/.test(e.textContent)).length,
    deborde: document.getElementById('modal-body-content').scrollWidth - document.getElementById('modal-body-content').clientWidth };
};
(async () => {
  const b = await chromium.launch();
  for (const [w, h] of [[390, 844], [360, 740]]) {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, hasTouch: true, deviceScaleFactor: 2 });
    let bloquer = false;
    await ctx.route(u => !/^(localhost|127\.0\.0\.1)$/.test(u.hostname), r => {
      const u = r.request().url();
      if (r.request().resourceType() !== 'image' || bloquer) return r.abort();
      let s = 0; for (const c of u) s = (s * 31 + c.charCodeAt(0)) >>> 0;
      return s % 7 === 0 ? r.abort() : r.fulfill({ contentType: 'image/svg+xml', body: SVG });
    });
    const p = await ctx.newPage(), err = [];
    p.on('pageerror', e => err.push(String(e)));
    await p.goto(`${base}/index.html?donnees=${donnees}`);
    await p.waitForFunction(() => window.pageInit);
    await p.evaluate(async () => { await window.pageInit; await phCharger(); });
    // Matchs lus dans la dernière soirée de coupe et dans les fichiers de jour des championnats
    const matchs = await p.evaluate(async (D) => {
      const out = [], prendre = (d) => { for (const [k, c] of Object.entries((d && d.competitions) || {})) for (const m of c.matches || []) if (m.lineups && (m.lineups.home || []).length === 11 && (m.lineups.away || []).length === 11) { out.push([k, m.match_id, d]); } };
      const I = await fetchJson('soirees/index.json');
      for (const s of I.slice().sort((a, b) => b.date.localeCompare(a.date)).slice(0, 2)) prendre(await fetchJson(`soirees/${s.date}.json`).catch(() => null));
      for (const k of ['fl1', 'por', 'sa', 'pl', 'uae', 'kor', 'sui', 'cyp', 'fl3', 'uru']) {
        const L = await fetchJson(`${D}championnats/${k}/2026-27/index.json`).catch(() => null), S = JSON.stringify(L || {}).match(/20\d\d-\d\d-\d\d/g) || [];
        for (const j of [...new Set(S)].sort().reverse().slice(0, 3)) prendre(await fetchJson(`${D}championnats/${k}/2026-27/${j}.json`).catch(() => null));
      }
      window.__M = out; return out.map(x => [x[0], x[1]]);
    }, donnees);
    ok(matchs.length > 5, `${w} px : ${matchs.length} matchs à onze contre onze`);
    let chev = 0, hors = 0, cassees = 0, dec = 0, gar = 0, etq = 0, et0 = 0, et2 = 0, rmax = 0, sansNum = 0, deb = 0, photos = 0, total = 0, hmax = 0; const vus = {};
    for (let i = 0; i < matchs.length; i++) {
      await p.evaluate((i) => { const [k, id, d] = window.__M[i]; openMatchModal(id, d, k); switchModalView('lineups'); }, i);
      await p.waitForTimeout(60);
      await p.waitForFunction(() => ![...document.querySelectorAll('#modal-body-content .pn-ph img')].some(i => !i.complete || !i.naturalWidth), null, { timeout: 3000 }).catch(() => {});
      const r = await p.evaluate(mesurer);
      chev += r.chev; dec += r.decentre; gar += !r.gardiens; etq += !r.etiq; et0 += !r.etoiles; et2 += r.etoiles > 1; rmax = Math.max(rmax, r.rangs); hors += r.hors; cassees += r.cassees; sansNum += r.sansNumero; deb = Math.max(deb, r.deborde); photos += r.photos; total += r.total; hmax = Math.max(hmax, r.haut);
      if (!vus[matchs[i][0]]) { vus[matchs[i][0]] = 1; await p.screenshot({ path: `${dossier}/compos-${w}-${matchs[i][0]}.png` }); }
    }
    ok(chev === 0 && hors === 0, `${w} px : aucun chevauchement (${chev}) ni élément hors terrain (${hors}), hauteur max ${hmax}`);
    ok(dec === 0 && gar === 0 && rmax <= 12, `${w} px : rangées droites et centrées (décentrées ${dec}, gardien mal placé ${gar}, au plus ${rmax} rangées)`);
    ok(etq === 0, `${w} px : étiquette de chaque équipe dans sa moitié, sans toucher un joueur (${etq} en défaut)`);
    ok(et2 === 0 && et0 < matchs.length / 3, `${w} px : un seul homme du match par compo (doubles ${et2}, sans ${et0})`);
    ok(photos / total > 0.7, `${w} px : photos affichées ${photos}/${total} (une sur sept en échec volontaire)`);
    ok(cassees === 0 && sansNum === 0, `${w} px : image en échec = numéro (cassées ${cassees}, sans numéro ${sansNum})`);
    ok(deb <= 0, `${w} px : pas de débordement horizontal (${deb})`);
    // Homme du match : UEFA prioritaire ; sinon meilleure note, ex aequo départagés (équipe gagnante, buts + passes, détail de la note)
    const hm = await p.evaluate(() => {
      const j = (id, team, rating, x) => ({ id, team, rating, minutes: 90, stats: {}, factors: [], ...x });
      const match = (liste) => ({ finished: true, home_team: { score: 2 }, away_team: { score: 1 }, players: Object.fromEntries([...liste, ...Array.from({ length: 14 }, (_, i) => j('z' + i, 'home', 5))].map(x => [x.id, x])) });
      const id = (l, plus) => (hommeDuMatch({ ...match(l), ...plus }) || {}).id || null;
      return [id([j('a', 'away', 8), j('b', 'home', 8)]), id([j('a', 'home', 8, { minutes: 70, stats: { goals: 1 } }), j('b', 'home', 8)]),
        id([j('a', 'home', 8, { factors: [{ value: 0.4 }] }), j('b', 'home', 8, { factors: [{ value: 0.9 }] })]), id([j('a', 'away', 9), j('b', 'home', 8)]),
        id([j('a', 'home', 9), j('b', 'away', 6, { potm: true })]), id([j('a', 'home', 9)], { finished: false, status: 'En direct' })];
    });
    ok(JSON.stringify(hm) === JSON.stringify(['b', 'b', 'b', 'a', 'b', null]), `${w} px : départage du titre ${JSON.stringify(hm)}`);
    // photos.json pas encore chargé : les photos arrivent ensuite, sans doublon
    await p.evaluate(() => { phMap = null; phProm = null; phOrdre = null; const [k, id, d] = window.__M[0]; openMatchModal(id, d, k); switchModalView('lineups'); });
    await p.waitForFunction(() => phMap && !document.querySelector('#modal-body-content [data-ph-id]'), null, { timeout: 10000 }).catch(() => {});
    const t = await p.evaluate(() => [...document.querySelectorAll('#modal-body-content .pn-ph')].map(e => e.querySelectorAll('img').length));
    ok(Math.max(...t) === 1 && t.filter(Boolean).length / t.length > 0.6, `${w} px : table des photos arrivée après coup, une image par joueur`);
    await p.click('#pitch .player-dot >> nth=0');
    ok(await p.waitForSelector('#player-modal.open', { timeout: 5000 }).then(() => true, () => false), `${w} px : toucher la photo ouvre la fiche du joueur`);
    ok(err.length === 0, 'aucune erreur de page : ' + err.join(' | '));
    await ctx.close();
  }
  await b.close();
  console.log(echecs ? echecs + ' échec(s)' : 'Tout est bon'); process.exit(echecs ? 1 : 0);
})();
