// Essai Playwright 390 x 844 : « Général » des saisons passées d'un championnat (champions, titres, total partiel, noms réunis).
// Usage : node tools/test_general_ligue_ui.js <url> <dossier de captures> [donnees/] [regenere|ancien]
// (serveur : python tools/serveur_essai.py 8851 <cache> ; « regenere » = données passées par historique_classements.py --identifier)
const { chromium } = require('playwright');
const [base, out, donnees = 'donnees/', mode = 'regenere'] = process.argv.slice(2);
let ko = 0;
const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) ko++; };
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|ERR_/.test(m.text())) errs.push(m.text()); });
  const neuf = mode === 'regenere';      // données avec champions d'après le palmarès Wikipédia (sinon : ancien calcul, rang 1 du tableau)
  const attendu = neuf
    ? { ksa: /Al-Hilal\D+19 titres/, sa: /Juventus\D+34 titres/, bel: /Anderlecht\D+34 titres/, mls: /Galaxy\D+6 titres/, den: /Copenhague\D+15 titres/, fl2: null, pl: /Manchester United\D+20 titres/ }
    : { ksa: /Al Hilal\D+\d+ titres/, sa: /Juventus\D+\d+ titres/, bel: null, mls: null, den: null, fl2: null, pl: /Manchester United\D+\d+ titres/ };
  for (const k of Object.keys(attendu)) {
    await p.goto(`${base}/index.html?c=${k}&vue=histo&donnees=${donnees}`);
    await p.waitForSelector('.gn', { timeout: 15000 }).catch(() => null); await p.waitForTimeout(1500);
    const txt = await p.$eval('.gn', e => e.innerText).catch(() => '');
    const partiel = await p.$eval('.gn-partiel', e => e.innerText).catch(() => '');
    const top = await p.$$eval('.gn-ligne', l => l.slice(0, 5).map(x => x.innerText.replace(/\s+/g, ' ')));
    console.log(`  ${k} | partiel : « ${partiel.replace(/\s+/g, ' ')} » | top : ${top.join(' ; ')}`);
    ok(txt.length > 0, `${k} : bloc Général affiché`);
    if (attendu[k]) ok(attendu[k].test(top.join(' ; ').replace(/\s+/g, ' ')), `${k} : total attendu`);
    if (neuf) {
      ok(/palmarès de Wikipédia/.test(txt), `${k} : champions d'après le palmarès`);
      if (['bel', 'mls', 'den', 'sa', 'pl'].includes(k)) ok(!/sans champion désigné/.test(partiel), `${k} : pas de « sans champion désigné »`);
      await p.click('.gn h3 .info-btn').catch(() => null); await p.waitForTimeout(300);
      const info = await p.$eval('#info-pop', e => e.innerText).catch(() => '');
      ok(/CC BY-SA/.test(info) && /Période couverte/.test(info), `${k} : info-bulle (licence, période)`);
      await p.screenshot({ path: `${out}/${mode}-${k}-methode.png` });
      await p.keyboard.press('Escape');
    }
    if (partiel) {
      await p.click('.gn-partiel .info-btn, .gn-partiel button').catch(() => null); await p.waitForTimeout(300);
      ok(await p.isVisible('#info-pop'), `${k} : info-bulle ouverte`);
      await p.screenshot({ path: `${out}/${mode}-${k}-info.png` });
      await p.keyboard.press('Escape');
    }
    await p.screenshot({ path: `${out}/${mode}-${k}.png` });
    ok(!(await p.evaluate(() => document.documentElement.scrollWidth > innerWidth)), `${k} : aucun débordement horizontal`);
  }
  if (neuf) {
    // Mention « à vérifier » : pas quand les écarts au décompte s'expliquent par des titres d'avant la période ; liga 1952-53 : poule de promotion écartée
    for (const [k, attendue] of [['ned', false], ['tun', false], ['arg', true]]) {
      await p.goto(`${base}/index.html?c=${k}&vue=histo&donnees=${donnees}`);
      await p.waitForSelector('.gn-per', { timeout: 15000 }).catch(() => null);
      const per = await p.$eval('.gn-per', e => e.innerText).catch(() => '');
      ok(per && /à vérifier/i.test(per) === attendue, `${k} : mention « à vérifier » ${attendue ? 'présente' : 'absente'} (${per})`);
      await p.click('.gn h3 .info-btn').catch(() => null); await p.waitForTimeout(300);
      const info = await p.$eval('#info-pop', e => e.innerText).catch(() => '');
      ok(attendue ? /à prendre avec réserve/.test(info) : /hors période/.test(info), `${k} : info-bulle du contrôle`);
      await p.keyboard.press('Escape');
    }
    await p.goto(`${base}/index.html?c=liga&vue=histo&donnees=${donnees}`);
    await p.waitForSelector('.gn', { timeout: 15000 }).catch(() => null);
    const gn = await p.$eval('.gn', e => e.innerText).catch(() => '');
    const saisons = await p.$$eval('#hs-sel option', l => l.map(o => o.value));
    ok(/1952-53\s*[^\n]*Barcelone/.test(gn), 'liga 1952-53 : champion du palmarès affiché');
    ok(saisons.length > 10 && !saisons.includes('1952-53'), 'liga 1952-53 : tableau écarté absent des saisons passées');
  }
  ok(errs.length === 0, 'aucune erreur JS ' + errs.join(' | '));
  await b.close();
  console.log(ko ? `${ko} échec(s)` : 'Tout est vert');
  process.exit(ko ? 1 : 0);
})();
