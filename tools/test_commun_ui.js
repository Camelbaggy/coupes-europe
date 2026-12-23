// Essai Playwright des composants du socle commun/v1 (feuilles empilées, onglets glissants, tirage, message, favoris) sur une page d'essai minimale
// (fabriquée par interception, rien n'est ajouté au site), avec de vrais TouchEvent dans la page.
// Usage : node tools/test_commun_ui.js http://localhost:8871 [/tmp/caps_commun]
const { chromium } = require('playwright');
const fs = require('fs');

const PAGE = `<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<link rel="stylesheet" href="commun/v1/commun.css"><script src="commun/v1/commun.js"></script>
<style>body { margin: 0; background: #0b0f17; color: #f1f5f9; font-family: sans-serif; } .l { padding: 14px; border-bottom: 1px solid #263248; } #barre { overflow-x: auto; white-space: nowrap; }
.bnav { position: fixed; bottom: 0; left: 0; right: 0; height: 58px; background: #151c28; } .int { height: 120px; overflow-y: auto; }</style></head><body>
<button type="button" id="menu-btn" hidden></button>
<button type="button" id="declencheur">Ouvrir</button>
<div id="zone"><p class="l">Zone à onglets</p><div id="barre"><span style="display:inline-block;width:900px">défilement horizontal</span></div>
<div data-noswipe class="l" id="gelee">sans balayage</div><input id="champ" class="l"><div id="contenu" class="l">un</div></div>
<div id="interne" class="int"><div style="height:600px">zone défilante</div></div>
<div id="fond"></div><nav class="bnav">barre du bas</nav>
<script>
  for (let i = 0; i < 40; i++) document.getElementById('fond').insertAdjacentHTML('beforeend', '<div class="l">ligne ' + i + '</div>');
  window.journal = []; window.onglet = 'a'; window.actions = 0; window.permis = true;
  window.neuve = (cle, o) => {
    const F = Commun.feuille(Object.assign({ cle, sport: 'velo', etiquette: 'Feuille ' + cle, surFermer: r => journal.push(cle + ':' + r) }, o));
    F.entete.innerHTML = '<h2 style="margin:0;font-size:18px">Feuille ' + cle + '</h2>';
    F.actions.prepend(Object.assign(document.createElement('button'), { type: 'button', className: 'cm-action', id: 'etoile-' + cle, textContent: '★' }));
    F.corps.innerHTML = '<button type="button" id="suite-' + cle + '">suite</button>' + '<div class="l">contenu</div>'.repeat(60) + '<a href="#x">fin</a>';
    return F;
  };
  if (window.Commun && Commun.menu) {
    Commun.menu({ sport: 'velo', bouton: document.getElementById('menu-btn') });
    Commun.glisserOnglets({ zone: () => document.getElementById('zone'), onglets: () => ['a', 'b', 'c'], courant: () => onglet,
      aller: (id, sens) => { onglet = id; journal.push('onglet:' + id + ':' + sens); const c = document.getElementById('contenu'); c.textContent = id; Commun.animerOnglet(c, sens); } });
    Commun.tirer({ peut: () => permis, action: async () => { actions++; await new Promise(r => setTimeout(r, 300)); } });
  }
</script></body></html>`;

(async () => {
  const base = process.argv[2] || 'http://localhost:8871', out = process.argv[3] || '/tmp/caps_commun';
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const erreurs = [];

  async function page(opts = {}) {
    const ctx = await browser.newContext({ viewport: { width: opts.l || 390, height: 844 }, hasTouch: true, isMobile: true, locale: 'fr-FR', reducedMotion: opts.reduit ? 'reduce' : 'no-preference' });
    if (opts.init) await ctx.addInitScript(opts.init);
    await ctx.route(/\/essai_commun\.html/, r => r.fulfill({ contentType: 'text/html; charset=utf-8', body: PAGE }));
    if (opts.sansCss) await ctx.route(/commun\.css/, r => r.fulfill({ contentType: 'text/css', body: ':root { --cm-version: 1; }' }));
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(String(e)));
    await p.goto(`${base}/essai_commun.html`);
    return { p, ctx };
  }
  // Gestes par de vrais TouchEvent ; `retour` : point final (le doigt remonte avant de lâcher) ; `pas` : durée d'un pas
  const glisser = (p, x0, y0, x1, y1, opts = {}) => p.evaluate(async ([x0, y0, x1, y1, o]) => {
    const cible = document.elementFromPoint(x0, y0), mesures = [];
    const ev = (type, x, y) => { const t = new Touch({ identifier: 1, target: cible, clientX: x, clientY: y }); const e = new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === 'touchend' || type === 'touchcancel' ? [] : [t], changedTouches: [t] }); cible.dispatchEvent(e); return e; };
    const F = Commun.feuilles.dessus(), note = () => F && mesures.push({ tr: F.el.style.transform, top: F.corps.scrollTop, ov: F.corps.style.overflowY });
    ev('touchstart', x0, y0);
    const va = async (ax, ay, bx, by) => { for (let i = 1; i <= 10; i++) { const e = ev('touchmove', ax + (bx - ax) * i / 10, ay + (by - ay) * i / 10); mesures.push({ bloque: e.defaultPrevented }); note(); await new Promise(r => setTimeout(r, o.pas || 20)); } };
    await va(x0, y0, x1, y1);
    let fx = x1, fy = y1;
    if (o.retour) { await va(x1, y1, o.retour[0], o.retour[1]); [fx, fy] = o.retour; }
    ev(o.fin || 'touchend', fx, fy);
    return mesures;
  }, [x0, y0, x1, y1, opts]);
  const boite = (p, sel) => p.evaluate(s => { const r = document.querySelector(s).getBoundingClientRect(); return { x: r.x, y: r.y, l: r.width, h: r.height, bas: r.bottom }; }, sel);
  const etat = (p) => p.evaluate(() => ({ n: Commun.feuilles.nombre(), dom: document.querySelectorAll('.cm-fond').length, bloque: getComputedStyle(document.body).overflow, menu: Commun.menuOuvert(),
    focus: document.activeElement && (document.activeElement.id || document.activeElement.getAttribute('data-cm-cle') || document.activeElement.className), y: window.scrollY, journal: window.journal.join() }));
  const ouvrir = async (p, cle) => { await p.evaluate(c => { window['F' + c] = window['F' + c] || neuve(c); window['F' + c].ouvrir(); }, cle); await p.waitForTimeout(260); };
  const vider = (p) => p.evaluate(() => { journal.length = 0; });

  // 1. Feuilles : contenu, empilement, focus, verrou de défilement, fermetures
  {
    const { p, ctx } = await page();
    await p.evaluate(() => window.scrollTo(0, 500));
    await p.evaluate(() => window.scrollTo(0, 0));
    await p.evaluate(() => window.scrollTo(0, 300));
    await p.focus('#declencheur'); await p.evaluate(() => document.getElementById('declencheur').focus({ preventScroll: true }));
    await p.evaluate(() => window.scrollTo(0, 300));
    await ouvrir(p, 'A');
    let e = await etat(p);
    ok(e.n === 1 && e.bloque === 'hidden' && e.focus === 'A' && e.y === 300, 'ouverte : focus dans la feuille, page bloquée, défilement gardé (' + e.y + ')');
    const b = await boite(p, '.cm-feuille');
    ok(b.l === 390 && Math.abs(b.bas - 844) < 1 && Math.abs(b.y - 10) < 1.5, `tiroir pleine hauteur (haut ${b.y}, bas ${b.bas})`);
    ok(await p.evaluate(() => { const F = FA; return F.el.getAttribute('role') === 'dialog' && F.el.getAttribute('aria-modal') === 'true' && F.el.getAttribute('aria-label') === 'Feuille A' && F.ouverte() && F.enTete()
      && getComputedStyle(F.el).getPropertyValue('--cm-sport').trim() === '#ffd21f' && F.actions.lastElementChild.id !== 'x'; }), 'dialogue nommé, couleur du sport, enTete()');
    const xs = await p.$$eval('.cm-actions .cm-action', l => l.map(b => { const r = b.getBoundingClientRect(); return { x: r.x, l: r.width, h: r.height, n: b.getAttribute('aria-label') || b.textContent }; }));
    ok(xs.every(a => a.l >= 44 && a.h >= 44) && xs.find(a => a.n === 'Fermer').x > xs.find(a => a.n === '★').x, 'actions de 44 px, croix à droite');
    await p.screenshot({ path: `${out}/commun-1-feuille.png` });
    // piège de Tab
    let dedans = true;
    for (let i = 0; i < 6; i++) { await p.keyboard.press('Tab'); dedans = dedans && await p.evaluate(() => FA.el.contains(document.activeElement)); }
    for (let i = 0; i < 4; i++) { await p.keyboard.press('Shift+Tab'); dedans = dedans && await p.evaluate(() => FA.el.contains(document.activeElement)); }
    ok(dedans, 'Tab et Maj+Tab restent dans la feuille');
    // empilement
    await p.evaluate(() => document.getElementById('suite-A').focus()); await ouvrir(p, 'B');
    e = await etat(p);
    ok(e.n === 2 && e.focus === 'B' && await p.evaluate(() => FB.enTete() && !FA.enTete() && Commun.feuilles.dessus() === FB), 'deuxième feuille au-dessus');
    await p.keyboard.press('Escape'); e = await etat(p);
    ok(e.n === 1 && e.dom === 1 && e.focus === 'suite-A' && e.journal === 'B:echap' && e.bloque === 'hidden', 'Échap : seule la feuille du dessus, focus rendu au bouton d\'origine (' + e.focus + ')');
    await p.click('.cm-fond .cm-croix'); e = await etat(p);
    ok(e.n === 0 && e.dom === 0 && e.focus === 'declencheur' && e.journal === 'B:echap,A:croix' && e.bloque !== 'hidden' && e.y === 300, 'croix : fermée, focus au déclencheur, défilement retrouvé');
    // voile, fermeture programmée, fermeture d'une feuille du dessous
    await vider(p); await ouvrir(p, 'A'); await p.mouse.click(5, 4); e = await etat(p);
    ok(e.n === 0 && e.journal === 'A:voile', 'voile : fermée');
    await vider(p); await ouvrir(p, 'A'); await p.evaluate(() => document.getElementById('suite-A').focus()); await ouvrir(p, 'B'); await p.evaluate(() => FA.fermer('retour')); e = await etat(p);
    ok(e.n === 1 && e.focus === 'B' && e.journal === 'A:retour' && e.bloque === 'hidden', 'fermeture de celle du dessous : le focus reste au-dessus');
    await p.evaluate(() => Commun.feuilles.fermerDessus()); e = await etat(p);
    ok(e.n === 0 && e.journal === 'A:retour,B:page' && e.focus === 'declencheur' && e.bloque !== 'hidden', 'puis le déclencheur d\'origine est retrouvé (' + e.focus + ')');
    ok(await p.evaluate(() => Commun.feuilles.fermerDessus()) === false, 'fermerDessus() sans feuille : false');
    // remise au premier plan
    await ouvrir(p, 'A'); await ouvrir(p, 'B'); await ouvrir(p, 'A');
    ok(await p.evaluate(() => FA.enTete() && Commun.feuilles.nombre() === 2 && document.elementFromPoint(100, 100).closest('[data-cm-cle]').getAttribute('data-cm-cle') === 'A'), 'ouvrir() une feuille déjà ouverte la remet devant');
    // menu au-dessus d'une feuille : verrou partagé, Échap, focus
    await p.evaluate(() => Commun.ouvrirMenu()); await p.waitForTimeout(300);
    ok(await p.evaluate(() => !!document.elementFromPoint(60, 400).closest('.cm-tiroir')), 'le menu passe au-dessus de la feuille');
    await p.keyboard.press('Escape'); await p.waitForTimeout(300); e = await etat(p);
    ok(!e.menu && e.n === 2 && e.focus === 'A' && e.bloque === 'hidden', 'Échap : le menu seul se ferme, page toujours bloquée, focus à la feuille (' + e.focus + ')');
    await p.evaluate(() => Commun.ouvrirMenu()); await p.waitForTimeout(250);
    await p.evaluate(() => { Commun.feuilles.fermerDessus(); Commun.feuilles.fermerDessus(); }); e = await etat(p);
    ok(e.menu && e.bloque === 'hidden', 'feuilles fermées sous le menu : la page reste bloquée par le menu');
    await p.evaluate(() => Commun.fermerMenu()); await p.waitForTimeout(300);
    ok((await etat(p)).bloque !== 'hidden', 'menu fermé : page débloquée');
    await ctx.close();
  }

  // 1 bis. Retour : chaque feuille a son entrée d'historique, fermeture par un autre moyen sans reste
  {
    const { p, ctx } = await page();
    const h = () => p.evaluate(() => ({ n: history.length, g: (history.state && history.state.cmGarde) || 0, q: location.hash }));
    const n0 = (await h()).n;
    await ouvrir(p, 'A'); await p.evaluate(() => history.replaceState(history.state, '', '#a')); await ouvrir(p, 'B');
    ok((await h()).g === 2 && (await h()).n === n0 + 2, 'deux feuilles : deux entrées');
    await p.goBack(); await p.waitForTimeout(300);
    ok((await etat(p)).n === 1 && (await etat(p)).journal === 'B:retour' && (await h()).q === '#a', 'retour : la feuille du dessus, adresse de celle du dessous');
    await p.goBack(); await p.waitForTimeout(300);
    ok((await etat(p)).n === 0 && (await etat(p)).journal === 'B:retour,A:retour' && (await h()).q === '', 'retour : la suivante, adresse d\'avant');
    await vider(p);
    for (let i = 0; i < 20; i++) await p.evaluate(async () => { const F = neuve('C'); F.ouvrir(); await new Promise(r => setTimeout(r, 20)); F.fermer(); await new Promise(r => setTimeout(r, 20)); });
    await p.waitForTimeout(300);
    ok((await h()).g === 0 && (await h()).n <= n0 + 2, '20 ouvertures / fermetures : history.length ne gonfle pas (' + (await h()).n + ')');
    // raise puis retour : la feuille visible se ferme
    await vider(p); await ouvrir(p, 'A'); await ouvrir(p, 'B'); await ouvrir(p, 'A'); await p.goBack(); await p.waitForTimeout(300);
    ok((await etat(p)).journal === 'A:retour', 'feuille remise devant : retour ferme celle qu\'on voit');
    await p.goBack(); await p.waitForTimeout(300);
    ok((await etat(p)).n === 0 && (await h()).g === 0, 'puis l\'autre');
    await vider(p); await p.evaluate(() => neuve('D', { retour: false }).ouvrir());
    ok((await h()).g === 0 && (await etat(p)).n === 1, 'retour: false : historique intact');
    await ctx.close();
  }

  // 2. Glissement vers le bas
  {
    const { p, ctx } = await page();
    await p.evaluate(() => window.scrollTo(0, 0));
    await ouvrir(p, 'A'); await ouvrir(p, 'B');
    const h = (await boite(p, '[data-cm-cle="B"]')).h;
    // trop court et lent : revient
    let m = await glisser(p, 195, 22, 195, 22 + h * 0.2, { pas: 80 }); await p.waitForTimeout(350);
    ok((await etat(p)).n === 2 && m.some(x => x.tr && x.tr.startsWith('translateY')) && await p.evaluate(() => FB.el.style.transform === '' && FB.corps.style.overflowY === ''), 'court et lent : la feuille suit le doigt puis revient');
    // au-delà de 25 % : ferme
    await glisser(p, 195, 22, 195, 22 + h * 0.3, { pas: 80 }); await p.waitForTimeout(350);
    ok((await etat(p)).n === 1 && (await etat(p)).journal.endsWith('B:glisse'), 'plus de 25 % depuis la poignée : fermée, une seule');
    // geste vif depuis l'en-tête
    await ouvrir(p, 'B'); await glisser(p, 100, 60, 100, 160, { pas: 8 }); await p.waitForTimeout(350);
    ok((await etat(p)).n === 1, 'geste vif (100 px) depuis l\'en-tête : fermée');
    // depuis le corps en haut de course
    await ouvrir(p, 'B'); await glisser(p, 200, 300, 200, 300 + h * 0.4); await p.waitForTimeout(350);
    ok((await etat(p)).n === 1, 'depuis le corps à scrollTop 0 : fermée');
    // corps défilé : pas de glissement de feuille
    await ouvrir(p, 'B'); await p.evaluate(() => { FB.corps.scrollTop = 200; });
    m = await glisser(p, 200, 300, 200, 700); await p.waitForTimeout(350);
    ok((await etat(p)).n === 2 && !m.some(x => x.bloque) && !m.some(x => x.tr), 'corps défilé : geste natif, aucun preventDefault');
    // le doigt remonte : annulé, scrollTop rétabli, translation jamais négative
    await p.evaluate(() => { FB.corps.scrollTop = 0; });
    m = await glisser(p, 200, 300, 200, 650, { pas: 60, retour: [200, 100] }); await p.waitForTimeout(350);
    ok((await etat(p)).n === 2 && m.every(x => x.top === undefined || x.top === 0) && m.every(x => !x.tr || !x.tr.includes('(-')) && m.some(x => x.ov === 'hidden'), 'doigt remonté : annulé, scrollTop 0 tenu, translation >= 0');
    // second doigt pendant le geste : rien ne reste coincé
    await p.evaluate(() => {
      const c = FB.entete, t = (id, y) => new Touch({ identifier: id, target: c, clientX: 100, clientY: y });
      const ev = (type, l) => c.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: l, changedTouches: l }));
      ev('touchstart', [t(1, 60)]); ev('touchmove', [t(1, 200)]); ev('touchstart', [t(1, 200), t(2, 300)]); ev('touchend', []);
    });
    ok(await p.evaluate(() => FB.el.style.transform === '' && FB.corps.style.overflowY === '' && FB.ouverte()), 'second doigt : geste abandonné proprement');
    // vers le haut sur le corps : natif
    m = await glisser(p, 200, 600, 200, 300);
    ok(!m.some(x => x.bloque), 'vers le haut : aucun preventDefault');
    // ni tirage, ni onglets à travers une feuille
    await vider(p); await glisser(p, 195, 90, 195, 400); await p.waitForTimeout(100);
    ok(await p.evaluate(() => actions === 0 && !journal.some(j => j.startsWith('onglet'))), 'pas de tirage à travers une feuille');
    await ctx.close();
  }

  // 3. Onglets glissants
  {
    const { p, ctx } = await page();
    const c = await boite(p, '#contenu'), y = c.y + c.h / 2;
    await glisser(p, 320, y, 100, y + 10);
    ok((await etat(p)).journal === 'onglet:b:1' && await p.evaluate(() => document.getElementById('contenu').classList.contains('cm-entre-d')), 'vers la gauche : onglet suivant, sens 1');
    await glisser(p, 60, y, 300, y);
    ok((await etat(p)).journal === 'onglet:b:1,onglet:a:-1' && await p.evaluate(() => document.getElementById('contenu').classList.contains('cm-entre-g')), 'vers la droite : précédent, sens -1');
    await vider(p);
    await glisser(p, 60, y, 300, y);
    ok((await etat(p)).journal === '', 'pas de boucle au premier onglet');
    await glisser(p, 320, y, 270, y); await glisser(p, 320, y - 40, 240, y + 40);
    ok((await etat(p)).journal === '', 'sous 56 px ou trop vertical : rien');
    for (const s of ['#barre', '#gelee', '#champ']) { const r = await boite(p, s); await glisser(p, r.x + Math.min(r.l, 320) - 10, r.y + r.h / 2, r.x + 10, r.y + r.h / 2); }
    ok((await etat(p)).journal === '', 'ignoré : défilement horizontal, data-noswipe, champ');
    await glisser(p, 320, y, 100, y, { fin: 'touchcancel' });
    ok((await etat(p)).journal === '', 'touchcancel : rien');
    // zone donnée comme élément, dans une feuille ; arrêt
    await ouvrir(p, 'A');
    await p.evaluate(() => { window.stop = Commun.glisserOnglets({ zone: FA.corps, onglets: () => ['x', 'y'], courant: () => 'x', aller: (id, s) => journal.push('feuille:' + id + ':' + s) }); });
    await glisser(p, 320, 500, 80, 500);
    ok((await etat(p)).journal === 'feuille:y:1' && (await etat(p)).n === 1, 'zone = corps d\'une feuille');
    await p.evaluate(() => stop()); await vider(p); await glisser(p, 320, 500, 80, 500);
    ok((await etat(p)).journal === '', 'fonction d\'arrêt');
    await ctx.close();
  }

  // 4. Tirage
  {
    const { p, ctx } = await page();
    const ptr = () => p.evaluate(() => { const e = document.querySelector('.cm-ptr'); return { op: e.style.opacity, arme: e.classList.contains('cm-arme'), tourne: e.classList.contains('cm-tourne') }; });
    const tire = (y1, o) => glisser(p, 200, 40, 200, y1, o);
    let m = await tire(95); await p.waitForTimeout(100);
    ok(await p.evaluate(() => actions) === 0 && (await ptr()).op === '0' && m.some(x => x.bloque), 'tirage de 55 px : indicateur puis rien');
    await tire(130); await p.waitForTimeout(50);
    ok(await p.evaluate(() => actions) === 1 && (await ptr()).tourne && (await ptr()).op === '1', 'tirage de 90 px : action, indicateur qui tourne');
    await p.screenshot({ path: `${out}/commun-2-tirage.png` });
    await tire(200); await p.waitForTimeout(450);
    ok(await p.evaluate(() => actions) === 1 && (await ptr()).op === '0' && !(await ptr()).tourne, 'un seul passage à la fois, indicateur rangé');
    await tire(200, { retour: [200, 60] }); await p.waitForTimeout(100);
    ok(await p.evaluate(() => actions) === 1, 'doigt remonté : annulé');
    await tire(200, { fin: 'touchcancel' }); await p.waitForTimeout(100);
    ok(await p.evaluate(() => actions) === 1, 'touchcancel : annulé');
    await p.evaluate(() => { permis = false; }); m = await tire(250);
    ok(await p.evaluate(() => actions) === 1 && !m.some(x => x.bloque), 'peut() faux : geste natif');
    await p.evaluate(() => { permis = true; window.scrollTo(0, 100); }); await glisser(p, 200, 200, 200, 400);
    ok(await p.evaluate(() => actions) === 1, 'page défilée : rien');
    await p.evaluate(() => { window.scrollTo(0, 0); document.getElementById('interne').scrollTop = 50; });
    const r = await boite(p, '#interne'); await glisser(p, 200, r.y + 10, 200, r.y + 200);
    ok(await p.evaluate(() => actions) === 1, 'élément déjà défilé : rien');
    const bn = await boite(p, '.bnav'); await glisser(p, 200, bn.y + 5, 200, bn.y + 200);
    ok(await p.evaluate(() => actions) === 1, 'depuis la barre du bas : rien');
    await p.evaluate(() => Commun.ouvrirMenu()); await p.waitForTimeout(250); await glisser(p, 360, 40, 360, 300);
    ok(await p.evaluate(() => actions) === 1, 'menu ouvert : rien');
    await ctx.close();
  }

  // 5. Message et favoris
  {
    const { p, ctx } = await page();
    await p.evaluate(() => Commun.message('À jour <b>'));
    const t = await boite(p, '.cm-message'), bn = await boite(p, '.bnav');
    ok((await p.textContent('.cm-message')) === 'À jour <b>' && (await p.getAttribute('.cm-message', 'role')) === 'status' && t.bas <= bn.y, 'message : texte brut, au-dessus de la barre');
    await p.screenshot({ path: `${out}/commun-3-message.png` });
    await p.waitForTimeout(3000);
    ok(!(await p.isVisible('.cm-message')), 'message effacé après 2,8 s');
    const r = await p.evaluate(() => {
      const f = Commun.favoris('essai-fav', { max: 3 }), vus = [];
      const arret = f.surChangement(l => vus.push(l.map(x => x.id).join('')));
      const a = [f.bascule({ id: 'a', nom: 'A' }), f.bascule({ id: 'b' }), f.bascule({ id: 'c' }), f.bascule({ id: 'd' }), f.a('b'), f.bascule({ id: 'b' }), f.a('b'), f.deplacer('c', -1), f.deplacer('c', -1), f.retirer('zz'), f.bascule({}), f.bascule(null)].map(Number).join('');
      const l = f.liste(); l[0].id = 'modifié';
      arret(); f.retirer('a');
      return { a, vus: vus.join(), reste: f.liste().map(x => x.id).join(), meme: Commun.favoris('essai-fav') === f };
    });
    ok(r.a === '111010010000' && r.vus === 'a,ab,abc,ac,ca' && r.reste === 'c' && r.meme, 'favoris : bascule, max, ordre, abonnement, copies ' + JSON.stringify(r));
    for (const [brut, nom] of [['{', 'JSON cassé'], ['{"a":1}', 'objet'], ['[null,3,"x",{"nom":"x"},{"id":""},{"id":"k"},{"id":"k"}]', 'entrées invalides'], ['null', 'null']]) {
      const n = await p.evaluate(b => { localStorage.setItem('essai-casse', b); return Commun.favoris('essai-casse').liste().map(x => x.id).join(); }, brut);
      ok(n === (nom === 'entrées invalides' ? 'k' : ''), 'stockage ' + nom + ' : ' + (n || 'liste vide'));
    }
    const p2 = await ctx.newPage(); await p2.goto(`${base}/essai_commun.html`);
    await p.evaluate(() => { window.recu = []; Commun.favoris('essai-fav').surChangement(l => recu.push(l.map(x => x.id).join())); });
    await p2.evaluate(() => Commun.favoris('essai-fav').bascule({ id: 'z' }));
    await p.waitForTimeout(200);
    ok(await p.evaluate(() => recu.join(';')) === 'c,z', 'changement fait dans un autre onglet du navigateur');
    await ctx.close();
    const refus = await page({ init: `Object.defineProperty(window, 'localStorage', { get() { throw new Error('refusé'); } });` });
    ok(await refus.p.evaluate(() => { const f = Commun.favoris('x'); return f.liste().length === 0 && f.bascule({ id: 1 }) && f.a(1) && f.liste().length === 1; }), 'stockage refusé : mémoire, aucune exception');
    await refus.ctx.close();
  }

  // 6. Mouvement réduit, 360 px, ancienne feuille de style
  {
    const { p, ctx } = await page({ reduit: true, l: 360 });
    await ouvrir(p, 'A');
    ok(await p.evaluate(() => getComputedStyle(FA.el).animationName) === 'none' && !(await p.evaluate(() => document.documentElement.scrollWidth > 361)), 'mouvement réduit : pas d\'animation ; 360 px sans débordement');
    await p.screenshot({ path: `${out}/commun-4-360.png` });
    await glisser(p, 180, 22, 180, 500); 
    ok((await etat(p)).n === 0, 'mouvement réduit : fermeture immédiate au relâchement');
    await ctx.close();
    const vieux = await page({ sansCss: true });
    ok(await vieux.p.evaluate(() => Commun.feuille({ cle: 'x' }) === null && Commun.message('x') === false && Commun.tirer({}) === false && !document.querySelector('.cm-fond, .cm-ptr, .cm-message')), 'ancienne feuille de style : null / false, rien dans la page');
    await vieux.ctx.close();
  }

  ok(erreurs.length === 0, 'aucune erreur JavaScript ' + erreurs.join(' | '));
  await browser.close();
  console.log(echecs ? `${echecs} échec(s)` : 'Tout est bon');
  process.exit(echecs ? 1 : 0);
})();
