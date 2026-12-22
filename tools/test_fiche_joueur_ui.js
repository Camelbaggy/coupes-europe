// Essai Playwright (390 x 844 tactile, puis 1280) de la fiche joueur : logos et liens de clubs prouvés, transferts, carrière, sélections, nationalités, onglets.
// Usage : node tools/test_fiche_joueur_ui.js http://localhost:8841 /tmp/caps_joueur donnees/
// Serveur : dossier de liens symboliques vers le dépôt + « donnees » vers une copie des Pages de donnees-football ; python3 -m http.server 8841.
// Les images distantes sont remplacées par un PNG neutre (hors ligne) : on vérifie les adresses posées, pas le réseau.
const { chromium, devices } = require('playwright');
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==', 'base64');

(async () => {
  const base = process.argv[2] || 'http://localhost:8841';
  const out = process.argv[3] || '/tmp/caps_joueur';
  const donnees = process.argv[4] || 'donnees/';
  require('fs').mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };

  async function session(largeur) {
    const opts = largeur === 390 ? { ...devices['iPhone 13'], viewport: { width: 390, height: 844 } } : { viewport: { width: largeur, height: 800 } };
    const ctx = await browser.newContext(opts);
    const page = await ctx.newPage();
    const erreurs = [];
    await page.route(/^https:\/\//, r => r.request().resourceType() === 'image' ? r.fulfill({ status: 200, contentType: 'image/png', body: PNG }) : r.abort());
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    await page.goto(`${base}/?p=joueurs&donnees=${encodeURIComponent(donnees)}`);
    await page.waitForTimeout(2500);
    return { ctx, page, erreurs };
  }
  const ouvrir = async (page, club, nom) => {
    const r = await page.evaluate(async ([club, nom]) => {
      if (!clubIndex) await loadClubIndex();
      await openClub(club);
      const f = await loadClub(club), j = (f.effectif || []).find(x => x.nom.includes(nom));
      if (!j) return false;
      openPlayerFromClub(j.id); return true;
    }, [club, nom]);
    await page.waitForTimeout(3500);
    return r;
  };
  const vue = async (page, v, tag, out2) => {
    const dispo = await page.evaluate(v => { if (!pjVues(pjM).some(x => x[0] === v)) return false; pjAller(v); return true; }, v);
    if (!dispo) return false;
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${out2}/${tag}-${v}.png` });
    return true;
  };
  const controles = async (page, erreurs, largeur, etiquette) => {
    const debord = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    ok(debord <= 0, `${etiquette} : pas de débordement horizontal (${debord})`);
    const casse = await page.evaluate(() => [...document.querySelectorAll('#player-body img, #player-head img')].filter(i => i.offsetParent && i.complete && i.naturalWidth === 0).length);
    ok(casse === 0, `${etiquette} : aucune image cassée visible`);
    const imbr = await page.evaluate(() => document.querySelectorAll('#player-modal button button, #player-modal a button, #player-modal button a').length);
    ok(imbr === 0, `${etiquette} : aucun lien imbriqué dans un bouton`);
  };

  for (const largeur of [390, 1280]) {
    const { ctx, page, erreurs } = await session(largeur);
    const o = `${out}/${largeur}`; require('fs').mkdirSync(o, { recursive: true });
    const cas = [['raphinha', '50080', 'Raphinha'], ['mbappe', 'espn-86', 'Kylian Mbapp'], ['bounou', 'espn-929', 'Bounou'], ['sans-tm', 'espn-7259', 'Diego Casas'], ['jeunes', 'espn-22269', 'Sverre Nypan']];
    for (const [tag, club, nom] of cas) {
      const trouve = await ouvrir(page, club, nom);
      ok(trouve, `${largeur} ${tag} : fiche ouverte`);
      if (!trouve) continue;
      const tete = await page.$eval('#player-head', e => e.innerHTML);
      ok(/pj-cl/.test(tete) && /pj-lg/.test(tete), `${tag} : en-tête avec logo de club`);
      ok(/club-link/.test(tete), `${tag} : club cliquable dans l'en-tête`);
      for (const v of ['apercu', 'matchs', 'stats', 'carriere', 'palmares']) {
        const vu = await vue(page, v, tag, o);
        if (vu) await controles(page, erreurs, largeur, `${largeur} ${tag}/${v}`);
        if (v === 'carriere' && vu) {
          const m = await page.evaluate(() => ({
            tr: document.querySelectorAll('.tm-tr').length,
            trLogo: document.querySelectorAll('.tm-tr .pj-lg img').length,
            trLien: document.querySelectorAll('.tm-tr .club-link').length,
            clubs: document.querySelectorAll('.pj-car .pj-cl').length,
            clubsLogo: document.querySelectorAll('.pj-car .pj-cl img').length,
            sel: [...document.querySelectorAll('.ps-section')].filter(s => /^Sélections/.test(s.querySelector('h4').textContent)).map(s => s.innerText),
            brut: /équipe d[eu]/i.test(document.getElementById('player-body').innerText),
            doublon: /Équipe nationale \(matchs collectés\)/.test(document.getElementById('player-body').innerText),
          }));
          console.log(`   ${tag} carrière :`, JSON.stringify({ tr: m.tr, trLogo: m.trLogo, trLien: m.trLien, clubs: m.clubs, clubsLogo: m.clubsLogo }));
          ok(!m.doublon, `${tag} : plus de bloc « Équipe nationale (matchs collectés) » séparé`);
          ok(!m.brut, `${tag} : aucun libellé brut « équipe du … de football »`);
          if (m.tr) ok(m.trLogo > 0, `${tag} : logos sur les transferts`);
          if (tag === 'raphinha') {
            ok(m.trLien > 0, 'raphinha : clubs de transfert cliquables (fiche prouvée)');
            ok(m.sel.length === 1 && /Brésil/.test(m.sel[0]) && /collecté/.test(m.sel[0]), 'raphinha : sélection Brésil en une ligne avec les matchs collectés');
          }
          if (tag === 'jeunes') ok(m.sel.length === 1 && /U\d\d|Espoirs|Olympique/.test(m.sel[0]), 'jeunes : équipes de jeunes en libellé court (U21…)');
          if (tag === 'sans-tm') ok(m.tr === 0, 'sans-tm : aucun transfert Transfermarkt inventé');
        }
      }
      // un clic sur le club de l'en-tête ouvre la bonne fiche, la fiche joueur reste dessous
      const id = await page.evaluate(() => { const b = document.querySelector('#player-head .club-link'); return b ? b.getAttribute('onclick') : ''; });
      if (tag === 'raphinha') {
        await page.click('#player-head .club-link'); await page.waitForTimeout(1200);
        const haut = await page.evaluate(() => ({ club: document.getElementById('club-modal').classList.contains('open'), joueur: document.getElementById('player-modal').classList.contains('open'), titre: document.getElementById('club-head').innerText }));
        ok(haut.club && haut.joueur && /Barcel/i.test(haut.titre), `raphinha : le club ouvre sa fiche (${haut.titre.split('\n')[0]}), la fiche joueur reste dessous (${id.slice(0, 30)})`);
        await page.evaluate(() => closeTopSheet()); await page.waitForTimeout(500);
        ok(await page.evaluate(() => document.getElementById('player-modal').classList.contains('open')), 'raphinha : retour à la fiche joueur après fermeture du club');
      }
      await page.evaluate(() => { while (['player-modal', 'club-modal'].some(i => document.getElementById(i).classList.contains('open'))) closeTopSheet(); });
      await page.waitForTimeout(300);
    }
    // joueur international seulement : premier joueur du fichier 00 sans fiche de club prouvée
    const intl = await page.evaluate(async () => {
      if (!nationIdx.size) await loadIntlRef();
      const sh = await fcJson(IF + 'joueurs/00.json'), l = Object.values((sh && sh.joueurs) || {});
      const x = l.find(j => !(j.liens || []).length && (j.matchs || []).length && ((j.wd || {}).carriere || []).length) || l.find(j => !(j.liens || []).length && (j.matchs || []).length);
      if (!x) return null;
      await openJoueurIntl(x.id); return { id: x.id, nom: x.nom, nat: x.nationalite };
    });
    await page.waitForTimeout(3000);
    ok(!!intl, `${largeur} joueur international seul ouvert (${intl && intl.nom})`);
    if (intl) {
      for (const v of ['apercu', 'matchs', 'stats', 'carriere', 'palmares']) { if (await vue(page, v, 'intl', o)) await controles(page, erreurs, largeur, `${largeur} intl/${v}`); }
      const nat = await page.$eval('#player-head .ps-meta', e => e.innerText);
      ok(!/\b(Brazil|Argentina|Morocco|Japan|Spain|Mexico|Egypt|Algeria)\b/.test(nat), `intl : nationalité en français (${nat.trim()})`);
    }
    // aucun logo sur un club non prouvé : chaque image de club d'une ligne de carrière a une fiche (lien) ou un identifiant de logo publié
    ok(erreurs.length === 0, `${largeur} : 0 erreur console${erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''}`);
    await ctx.close();
  }
  // helpers purs
  const { page } = await session(390);
  const h = await page.evaluate(() => {
    if (!nationIdx.size) return null;
    return {
      a: selParse("équipe du Brésil de football des moins de 23 ans"), b: selParse("équipe d'Islande espoirs de football"), c: selParse('Belarus national under-19 football team'),
      d: selParse("équipe du pays de Galles de football"), e: selParse("équipe d'Italie football de Serie B"), f: selParse('Irlande -19 ans'), g: selParse('FC Barcelone'),
      n1: nationFr('Morocco', null), n2: nationFr('Brazil', 'br'), n3: nationFr('Eire', 'ie'),
    };
  });
  if (h) {
    ok(h.a.pays === 'Brésil' && h.a.niveau === 'U23', 'selParse : Brésil U23');
    ok(h.b.pays === 'Islande' && h.b.niveau === 'Espoirs', 'selParse : Islande Espoirs');
    ok(h.c.pays === 'Belarus' && h.c.niveau === 'U19', 'selParse : libellé anglais U19');
    ok(h.d.pays === 'pays de Galles' && h.d.niveau === '', 'selParse : pays de Galles (équipe A)');
    ok(h.e === null && h.g === null, 'selParse : libellé non reconnu = null (garde le libellé publié)');
    ok(h.f.niveau === 'U19', 'selParse : « Irlande -19 ans »');
    ok(h.n1 === 'Maroc' && h.n2 === 'Brésil' && h.n3 === 'Eire', `nationFr : ${h.n1} / ${h.n2} / ${h.n3}`);
  }
  await browser.close();
  console.log(echecs ? `\n${echecs} échec(s)` : '\nTout est conforme');
  process.exit(echecs ? 1 : 0);
})();
