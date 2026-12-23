// Essai Playwright du « retour » (bouton d'Android = history.back()) sur la page foot : menu et feuilles ont leur entrée d'historique (socle commun/v1, Commun.retour),
// retour ferme le niveau du dessus, les autres moyens de fermeture ne laissent rien, lien de notification à froid et à chaud, retour avant, rechargement, changement de sport.
// Usage : node tools/test_retour_ui.js http://localhost:8871 [/tmp/caps_retour] [donnees/]
const { chromium } = require('playwright');
const fs = require('fs');

(async () => {
  const base = process.argv[2] || 'http://localhost:8871', out = process.argv[3] || '/tmp/caps_retour', donnees = process.argv[4] || 'donnees/';
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const url = `${base}/?donnees=${donnees}`;
  const erreurs = [];
  const APPLI = `window.Capacitor = { isNativePlatform: () => true, Plugins: {
    Reglages: { enregistrer: () => Promise.resolve(), lire: () => Promise.resolve({ valeur: null }) },
    Notifs: { etat: async () => ({ actif: true, permission: 'accordee' }), lireReglages: async () => ({ reglages: null, competitions_suivies: [] }), enregistrerReglages: async () => ({ enregistre: true, competitions_suivies: [] }), lienEnAttente: async () => null },
    Compte: { etat: async () => ({ connecte: false }) } } };`;

  async function page(opts = {}) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, locale: 'fr-FR' });
    if (opts.init) await ctx.addInitScript(opts.init);
    await ctx.route(/site(\.web)?\.api\.espn\.com|sports\.core\.api\.espn\.com/, r => r.fulfill({ status: 404, body: '' }));
    await ctx.route(/\/courses-cyclistes\//, r => r.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><title>Cyclisme (essai)</title><p>vélo</p>' }));
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(String(e)));
    await charger(p, opts.url || url);
    return { p, ctx };
  }
  const pret = async (p) => { await p.waitForFunction(() => window.pageInit, null, { timeout: 30000 }); await p.evaluate(() => window.pageInit); await p.waitForTimeout(500); };
  const charger = async (p, u) => { await p.goto(u); await pret(p); };
  const etat = (p) => p.evaluate(() => ({
    f: SHEET_IDS.filter(id => document.getElementById(id).classList.contains('open')).map(id => id.replace('-modal', '')).join(),
    menu: Commun.menuOuvert(), vue, c: new URLSearchParams(location.search).get('c'), q: location.search, n: history.length, garde: (history.state && history.state.cmGarde) || 0,
    bloque: document.body.style.overflow === 'hidden',
  }));
  const attente = (p, ms = 600) => p.waitForTimeout(ms);
  const retour = async (p) => { await p.goBack().catch(() => {}); await attente(p); };
  const attendre = (p, sel) => p.waitForSelector(sel, { state: 'visible', timeout: 20000 });
  const ouvrirMenu = async (p) => { await p.tap('#menu-btn'); await attente(p, 350); };
  const ouvrirComp = async (p, k) => { await p.tap('#bnav a[data-nav="competitions"]'); await attendre(p, `.menu-ligne[data-k="${k}"]`); await p.tap(`.menu-ligne[data-k="${k}"]`); await attente(p, 1200); };
  // compétition (onglet Matchs) -> fiche de match -> fiche de club -> fiche de joueur, par de vrais touchers
  const ouvrirMatch = async (p) => { await p.tap('#comp-tabs [data-onglet="matchs"], #comp-tabs button:has-text("Matchs")'); await attente(p, 800); await p.locator('#comp-body button.mj-m:visible').first().tap(); await attendre(p, '#match-modal.open'); await attente(p); };
  const ouvrirClub = async (p) => { await p.locator('#modal-home-name button').first().tap(); await attendre(p, '#club-modal.open'); await attente(p, 900); };
  const ouvrirJoueur = async (p) => {
    await p.locator('#club-tabs button:has-text("Effectif")').tap(); await attente(p, 900);
    await p.locator('#club-body button.plink:visible, #club-body .ef-row:visible, #club-body [onclick*="openPlayer"]:visible').first().tap(); await attendre(p, '#player-modal.open'); await attente(p);
  };

  // 1. Menu
  {
    const { p, ctx } = await page();
    const n0 = (await etat(p)).n, q0 = (await etat(p)).q;
    await ouvrirMenu(p);
    let e = await etat(p);
    ok(e.menu && e.n === n0 + 1 && e.garde === 1 && e.q === q0, 'menu ouvert : une entrée d\'historique, adresse inchangée');
    await retour(p); e = await etat(p);
    ok(!e.menu && e.vue === 'accueil' && e.q === q0 && e.garde === 0 && p.url().startsWith(base), 'retour : le menu se ferme, la page reste');
    for (const [nom, fermer] of [['✕', () => p.tap('.cm-x')], ['Échap', () => p.keyboard.press('Escape')], ['voile', () => p.touchscreen.tap(370, 400)]]) {
      await ouvrirMenu(p); await fermer(); await attente(p, 400); e = await etat(p);
      ok(!e.menu && e.garde === 0 && e.q === q0, `menu fermé par ${nom} : entrée retirée`);
    }
    for (let i = 0; i < 20; i++) { await p.tap('#menu-btn'); await p.waitForTimeout(60); await p.keyboard.press('Escape'); await p.waitForTimeout(60); }
    await attente(p); e = await etat(p);
    ok(e.n === n0 + 1 && e.garde === 0 && !e.menu, `20 ouvertures / fermetures : history.length ne gonfle pas (${n0} -> ${e.n})`);
    // puis retour : page précédente (une seule fois)
    await p.tap('#bnav a[data-nav="competitions"]'); await attente(p, 800);
    await ouvrirMenu(p); await p.tap('.cm-x'); await attente(p, 400);
    await retour(p);
    ok((await etat(p)).vue === 'accueil', 'après fermeture par ✕, un seul retour revient à la page précédente');
    // le menu n'interrompt pas la page : aucun redessin au retour
    await p.evaluate(() => { window.__r = 0; const r = route; route = async function () { __r++; return r.apply(this, arguments); }; document.getElementById('accueil').dataset.temoin = '1'; });
    await ouvrirMenu(p); await retour(p);
    ok(await p.evaluate(() => __r === 0), 'retour sur le menu : la page ne reçoit pas le popstate');
    await ctx.close();
  }

  // 2. Compétition -> match -> club -> joueur, retour niveau par niveau ; puis ✕ puis retour
  {
    const { p, ctx } = await page();
    await ouvrirComp(p, 'ucl');
    await ouvrirMatch(p); await ouvrirClub(p); await ouvrirJoueur(p);
    let e = await etat(p);
    ok(e.f === 'match,club,player,comp' && e.garde === 3, `quatre feuilles ouvertes : ${e.f}, profondeur ${e.garde}`);
    await p.screenshot({ path: `${out}/retour-1-pile.png` });
    const suite = ['match,club,comp', 'match,comp', 'comp', ''];
    for (const attendu of suite) {
      await retour(p); e = await etat(p);
      ok(e.f === attendu, `retour -> feuilles « ${e.f} » (attendu « ${attendu} »)`);
    }
    ok(e.vue === 'competitions' && e.q.includes('p=competitions') && !e.c && !e.bloque, 'revenu à la page Compétitions, débloquée');
    await retour(p);
    ok((await etat(p)).vue === 'accueil', 'retour suivant : page précédente (Matchs)');
    // fermeture par ✕ : l'adresse de la compétition reste juste, puis retour ferme la compétition
    await ouvrirComp(p, 'ucl'); await ouvrirMatch(p);
    const qc = (await etat(p)).q;
    await p.tap('#match-modal .btn-close'); await attente(p);
    e = await etat(p);
    ok(e.f === 'comp' && e.garde === 0 && e.c === 'ucl' && e.q === qc, 'match fermé par ✕ : entrée retirée, adresse de la compétition inchangée (' + e.q + ')');
    await retour(p); e = await etat(p);
    ok(e.f === '' && e.vue === 'competitions', 'un seul retour ferme ensuite la compétition');
    // ✕ de la compétition avec une feuille déjà fermée juste avant
    await ouvrirComp(p, 'ucl'); await ouvrirMatch(p);
    await p.evaluate(() => { closeMatchModal(); }); await attente(p);
    await p.tap('#comp-modal .comp-x:not(.btn-actu)'); await attente(p);
    e = await etat(p);
    ok(e.f === '' && e.vue === 'competitions' && !e.c && e.garde === 0, 'compétition fermée par ✕ : ' + e.q);
    // vingt cycles match ouvert / fermé
    await ouvrirComp(p, 'ucl'); await ouvrirMatch(p); await p.tap('#match-modal .btn-close'); await attente(p);
    const n1 = (await etat(p)).n;
    for (let i = 0; i < 20; i++) { await p.locator('#comp-body button.mj-m:visible').first().tap(); await p.waitForTimeout(80); await p.tap('#match-modal .btn-close'); await p.waitForTimeout(80); }
    await attente(p); e = await etat(p);
    ok(e.n === n1 + 0 && e.f === 'comp' && e.garde === 0, `20 fiches ouvertes / fermées : history.length ${n1} -> ${e.n}`);
    // fermeture puis réouverture immédiate : l'entrée est réutilisée
    await p.evaluate(() => { document.querySelector('#comp-body button.mj-m').click(); });
    await attente(p);
    await p.evaluate(() => { closeMatchModal(); document.querySelector('#comp-body button.mj-m').click(); });
    await attente(p); e = await etat(p);
    ok(e.f === 'match,comp' && e.garde === 1 && e.n === n1, 'fermer puis rouvrir d\'un coup : même entrée');
    await retour(p);
    ok((await etat(p)).f === 'comp', 'et retour la ferme');
    // deux niveaux fermés d'un coup
    await ouvrirMatch(p); await ouvrirClub(p);
    await p.evaluate(() => { closeClub(); closeMatchModal(); }); await attente(p);
    e = await etat(p);
    ok(e.f === 'comp' && e.garde === 0 && e.c === 'ucl', 'deux fermetures d\'un coup : deux entrées retirées');
    await retour(p);
    ok((await etat(p)).f === '' && (await etat(p)).vue === 'competitions', 'puis un retour ferme la compétition');
    // menu des journées : choisir un tour, l'adresse partagée reste celle du tour choisi
    await ouvrirComp(p, 'ucl');
    const choisi = await p.evaluate(() => { const t = toursByComp.ucl.filter(x => !x.futur); openTourMenu(null, tourChoice.ucl, (id) => showTour('ucl', id)); return (t.find(x => x.id !== tourChoice.ucl) || t[0]).id; });
    await attente(p);
    await p.locator(`#tour-list [data-id="${choisi}"]`).tap(); await attente(p, 1500);
    e = await etat(p);
    ok(e.f === 'comp' && e.q.includes('tour=' + choisi) && e.garde === 0, 'journée choisie : adresse à jour après fermeture du menu (' + e.q + ')');
    await retour(p);
    ok((await etat(p)).f === '', 'retour ferme la compétition');
    // retour avant sur une garde périmée : ni blocage ni double retour
    await ouvrirComp(p, 'ucl'); await ouvrirMatch(p); await retour(p);
    await p.goForward().catch(() => {}); await attente(p, 900);
    e = await etat(p);
    ok(e.f === 'comp' && e.c === 'ucl', 'retour avant sur une entrée périmée : on reste sur la compétition (' + e.f + ')');
    await retour(p);
    ok((await etat(p)).f === '' && (await etat(p)).vue === 'competitions', 'un seul retour ensuite');
    await ctx.close();
  }

  // 3. Appli Android simulée : menu -> Compte, menu -> Notifications
  {
    const { p, ctx } = await page({ init: APPLI });
    for (const [id, modale] of [['compte', 'compte'], ['notifs', 'notif']]) {
      const n0 = (await etat(p)).n;
      await ouvrirMenu(p); await p.tap(`[data-cm-id="${id}"]`); await attente(p, 900);
      let e = await etat(p);
      ok(!e.menu && e.f === modale && e.garde === 1, `menu -> ${id} : feuille ouverte, une seule entrée (${e.f}, ${e.garde})`);
      await retour(p); e = await etat(p);
      ok(e.f === '' && !e.menu && e.vue === 'accueil' && p.url().startsWith(base), `retour ferme ${id}, la page reste`);
    }
    await ouvrirMenu(p); await p.tap('[data-cm-id="notifs"]'); await attente(p, 900);
    await p.tap('#ntf-x'); await attente(p);
    ok((await etat(p)).f === '' && (await etat(p)).garde === 0, 'notifications fermées par ✕ : entrée retirée');
    await ctx.close();
  }

  // 4. Changement de sport : retour ramène au foot tel qu'il était
  {
    const { p, ctx } = await page();
    await p.tap('#bnav a[data-nav="competitions"]'); await attente(p, 800);
    const n0 = (await etat(p)).n;
    await ouvrirMenu(p); await p.tap('[data-cm-sport="velo"]'); await p.waitForURL(/courses-cyclistes/); await attente(p);
    ok((await p.evaluate(() => history.length)) === n0 + 1, 'sport suivant : l\'entrée du menu est remplacée');
    await p.goBack().catch(() => {}); await pret(p);
    let e = await etat(p);
    ok(e.vue === 'competitions' && !e.menu && e.f === '' && e.garde === 0, 'un retour : foot, même page, menu fermé');
    await retour(p);
    ok((await etat(p)).vue === 'accueil', 'retour suivant : page précédente');
    await ctx.close();
  }

  // 5. Lien de notification à froid et à chaud, rechargement
  {
    const a = await page();
    const cible = await a.p.evaluate(async () => { const l = soireeIndex.find(x => x.competitions.ucl && x.termines); const d = await loadSoiree(l.date); return d.competitions.ucl.matches[0].match_id; });
    await a.ctx.close();
    const lien = `${url}&c=ucl&match=${cible}`;
    const { p, ctx } = await page({ url: lien });
    await attendre(p, '#match-modal.open');
    let e = await etat(p);
    ok(e.f === 'match,comp' && !e.q.includes('match=') && e.garde === 2, `à froid : compétition puis fiche (${e.f}, profondeur ${e.garde})`);
    await p.touchscreen.tap(200, 90); await attente(p, 300);
    await retour(p); e = await etat(p);
    ok(e.f === 'comp' && e.c === 'ucl', 'à froid : retour ferme la fiche (' + e.f + ')');
    await retour(p); e = await etat(p);
    ok(e.f === '' && e.vue === 'competitions' && !e.c, 'à froid : retour ferme la compétition (' + e.q + ')');
    // à chaud, avec un menu et des feuilles ouverts
    await p.tap('#bnav a[data-nav="matchs"]'); await attente(p, 900);
    await ouvrirMenu(p);
    await p.evaluate((l) => window.ouvrirLien(l), lien); await attendre(p, '#match-modal.open'); await attente(p);
    e = await etat(p);
    ok(!e.menu && e.f === 'match,comp' && e.garde === 1 && !e.q.includes('match='), `à chaud : menu fermé, fiche ouverte (${e.f}, profondeur ${e.garde})`);
    await retour(p); ok((await etat(p)).f === 'comp', 'à chaud : retour ferme la fiche');
    await retour(p); e = await etat(p);
    ok(e.f === '' && e.vue === 'accueil', 'à chaud : retour revient à la page d\'avant (' + e.q + ')');
    // lien à chaud quand une fiche est déjà ouverte : jamais deux retours pour un niveau
    await ouvrirComp(p, 'ucl'); await ouvrirMatch(p);
    await p.evaluate((l) => window.ouvrirLien(l), lien); await attente(p, 1500);
    const chemin = [];
    for (let i = 0; i < 6 && (await etat(p)).f; i++) { await retour(p); const s = await etat(p); chemin.push(s.f || s.vue); }
    ok(JSON.stringify(chemin) === '["comp","competitions"]', 'lien à chaud par-dessus une fiche : chaque retour change quelque chose ' + JSON.stringify(chemin));
    // rechargement avec une feuille ouverte (entrée de garde dans history.state)
    await p.tap('#bnav a[data-nav="competitions"]'); await attente(p, 800);
    await ouvrirMenu(p); await p.reload(); await pret(p); await attente(p, 600);
    e = await etat(p);
    ok(!e.menu && e.garde === 0 && e.vue === 'competitions', 'rechargement menu ouvert : entrée de garde retirée');
    await retour(p);
    ok((await etat(p)).vue === 'accueil', 'un seul retour : page précédente');
    await ctx.close();
  }

  ok(erreurs.length === 0, 'aucune erreur JavaScript ' + erreurs.join(' | '));
  await browser.close();
  console.log(echecs ? `${echecs} échec(s)` : 'Tout est bon');
  process.exit(echecs ? 1 : 0);
})();
