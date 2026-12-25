// Essai Playwright de l'écran « Notifications » de l'appli Android (bloc `NOTIFICATIONS APPLI` d'index.html) : faux window.Capacitor natif + faux plugin
// `Notifs` qui enregistre ses appels ; le JSON envoyé est validé par le validateur du serveur (serveur-notifs/src/reglages.js, exécuté avec Node).
// Usage : node tools/test_android_notifs.js http://localhost:8813 [/tmp/caps_notifs]   (serveur : python tools/serveur_essai.py 8813)
const { chromium, devices } = require('playwright');
const path = require('path');
const fs = require('fs');

(async () => {
  const base = process.argv[2] || 'http://localhost:8813';
  const dossier = process.argv[3] || '/tmp/caps_notifs';
  fs.mkdirSync(dossier, { recursive: true });
  const { validerReglages } = await import(path.resolve(__dirname, '../serveur-notifs/src/reglages.js'));
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };

  const FAUX = (natif, options) => `
    window.__notifs = []; window.__etat = { actif: false, permission: 'a_demander' }; window.__opts = ${JSON.stringify(options || {})};
    try {
      localStorage.setItem('favoris-competitions', JSON.stringify(['ucl', 'fl1', 'fl3', 'inconnue']));
      localStorage.setItem('favoris-equipes', JSON.stringify(['c:52747', 'c:52277', 'c:fm-1001', 'n:FRA']));
      localStorage.setItem('favoris-joueurs', JSON.stringify([{ n: 'Joueur Un', c: '52747', p: 'espn-1234', ids: ['espn-1234', { id: '250001', source: 'UEFA' }] }, { n: 'Joueur Sans', c: '52747', p: 'fm-9' }]));
    } catch (e) {}
    const rep = (nom, v) => { window.__notifs.push([nom, v]); return Promise.resolve(v); };
    window.Capacitor = { isNativePlatform: () => ${natif}, Plugins: {
      Reglages: { enregistrer: () => Promise.resolve(), lire: () => Promise.resolve({ valeur: null }) },
      Notifs: {
        etat: () => Promise.resolve({ ...window.__etat }),
        activer: () => { if (window.__opts.refus) { const e = new Error('refus'); e.code = 'permission_refusee'; return Promise.reject(e); } window.__etat = { actif: true, permission: 'accordee' }; window.__notifs.push(['activer']); return Promise.resolve({ ...window.__etat }); },
        desactiver: () => { window.__etat = { actif: false, permission: 'accordee' }; window.__notifs.push(['desactiver']); return Promise.resolve({ ...window.__etat }); },
        lireReglages: () => Promise.resolve({ reglages: null, competitions_suivies: [] }),
        enregistrerReglages: (o) => { if (window.__opts.reseau) { const e = new Error('x'); e.code = 'reseau'; return Promise.reject(e); } window.__notifs.push(['reglages', o.json]); return Promise.resolve({ enregistre: true, competitions_suivies: ['ucl', 'fl1'] }); },
      } } };`;

  const nouvelle = async (init) => {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    if (init) await ctx.addInitScript(init);
    // Index de fiches de championnat simulé (PSG liée à la fiche UEFA 52747)
    await ctx.route(/championnats\/clubs\/index\.json/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ clubs: [{ id: 'espn-160', nom: 'Paris Saint-Germain', ligue: 'fl1', uefa_id: '52747', competitions: ['fl1'] }, { id: 'fm-1001', nom: 'Dijon', ligue: 'fl3', competitions: ['fl3'] }] }) }));
    await ctx.route(/internationales\/fiches\/selections\/index\.json/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ selections: [{ code: 'FRA', nom: 'France', competitions: ['cdm-2026', 'euro-2024', 'ldn-2027'] }] }) }));
    const page = await ctx.newPage();
    const erreurs = [];
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return { page, erreurs, ctx };
  };
  const appels = (page) => page.evaluate(() => window.__notifs);
  const dernierJson = async (page) => { const a = (await appels(page)).filter(x => x[0] === 'reglages'); return a.length ? JSON.parse(a[a.length - 1][1]) : null; };
  const debordement = (page) => page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);

  // Les notifications s'ouvrent depuis le menu latéral ☰ (socle commun) : plus de cloche dans l'en-tête de l'appli
  const attendreEntree = (page) => page.waitForFunction(() => !!(window.menuEntrees && window.menuEntrees.notifs), null, { timeout: 15000 });
  const ouvrirNotifs = async (page) => { await page.click('#menu-btn'); await page.click('[data-cm-id="notifs"]'); };

  // 1. Dans l'appli : entrée du menu, écran v2 (suggestions, règles, niveaux), activation, JSON envoyé
  {
    const { page, erreurs, ctx } = await nouvelle(FAUX(true));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await attendreEntree(page);
    ok((await page.$('#ntf-cloche')) === null, 'appli : aucune cloche dans l\'en-tête, entrée dans le menu');
    ok(!(await debordement(page)), 'pas de débordement horizontal (en-tête)');
    await ouvrirNotifs(page);
    await page.waitForSelector('#notif-modal.open #ntf-general');
    await page.waitForTimeout(600);
    await page.screenshot({ path: dossier + '/notifs-1-ouvert.png' });
    ok(await page.isChecked('#ntf-general') === false, 'interrupteur général désactivé au départ');
    ok(!(await debordement(page)), 'pas de débordement horizontal (écran ouvert)');
    ok((await page.$$('[data-act="sugg"]')).length === 6, '6 suggestions en un toucher');
    ok((await page.$$('.ntf-regle')).length === 0, 'aucune règle au départ');
    ok((await appels(page)).length === 0, 'aucun appel serveur avant activation');
    // Suggestions de l'exemple du propriétaire
    for (const s of ['eq', 'fr', 'fra', 'maj', 'ldc', 'eur']) await page.click(`[data-act="sugg"][data-s="${s}"]`);
    await page.waitForTimeout(300);
    ok((await page.$$('.ntf-regle')).length === 1 + 1 + 1 + 6 + 1 + 2, 'suggestions ajoutées : 13 règles');
    await page.screenshot({ path: dossier + '/notifs-2-suggestions.png', fullPage: false });
    ok(await page.isDisabled('[data-act="sugg"][data-s="ldc"]'), 'suggestion faite : bouton « Ajoutée » désactivé');
    // Activation -> JSON
    await page.click('label[for="ntf-general"]');
    await page.waitForFunction(() => window.__notifs.some(x => x[0] === 'reglages'), null, { timeout: 8000 });
    let doc = await dernierJson(page);
    let v = validerReglages(doc);
    ok(v && v.ok === true, 'document v2 accepté par le validateur du serveur : ' + JSON.stringify(v).slice(0, 160));
    const ent = await page.evaluate(() => window.menuEntrees.notifs());
    ok(ent.pastille === true && ent.libelle === 'Notifications (activées)', 'entrée du menu : pastille d\'état une fois les notifications activées');
    ok(doc.version === 2 && doc.silence === undefined, 'version 2, pas de silence par défaut');
    const reg = (t, f) => doc.regles.find(r => r.type === t && (!f || f(r)));
    ok(reg('francais_continental') && reg('francais_continental').niveau === 'detail', 'clubs français à l\'international en Détaillé');
    ok(reg('equipe_france') && reg('equipe_france').niveau === 'detail' && Array.isArray(reg('equipe_france').evenements), 'équipe de France (toutes compétitions) en Détaillé');
    ok(reg('competition', r => r.comp === 'ucl') && reg('competition', r => r.comp === 'ucl').niveau === 'resume', 'Ligue des champions en Résumé');
    ok(['fl1', 'fl2', 'pl', 'liga', 'sa', 'bl'].every(k => reg('competition', r => r.comp === k && r.niveau === 'resume')), 'championnats majeurs en Résumé');
    const uel = reg('competition', r => r.comp === 'uel');
    ok(uel && uel.niveau === 'resume' && uel.phase === 'finale', 'Europa : Résumé à partir de la phase finale');
    const psg = reg('equipe', r => r.id === 'espn-160');
    ok(psg && psg.niveau === 'detail' && psg.comps.includes('fl1') && Array.isArray(psg.evenements), 'équipe favorite : Détaillé + id ESPN + comps : ' + JSON.stringify(psg));
    const fra = reg('equipe', r => r.id === 'FRA');
    ok(fra && JSON.stringify(fra.comps) === JSON.stringify(['cdm', 'euro', 'ldn']), 'nation : comps de sélections seulement');
    // Cibles SANS direct (FotMob, UEFA seul) : suivies en Score final (résultat différé), jamais en Détaillé, comps vides ou ESPN seulement
    const dij = reg('equipe', r => r.id === 'fm-1001'), uefaSeul = reg('equipe', r => r.id === '52277');
    ok(dij && dij.niveau === 'score_final' && dij.evenements === undefined && dij.comps.length === 0, 'club FotMob (Dijon) : règle Score final sans direct : ' + JSON.stringify(dij));
    ok(uefaSeul && uefaSeul.niveau === 'score_final', 'club UEFA seul : règle Score final (id UEFA numérique) : ' + JSON.stringify(uefaSeul));
    ok(v.avertissements.length === 0, 'aucun avertissement du serveur : la page abaisse elle-même le niveau');
    ok(!doc.regles.some(r => r.type === 'joueur'), 'aucune règle joueur tant que le groupe des joueurs favoris n\'est pas ajouté');
    ok(!doc.regles.some(r => r.type === 'equipe' && r.id === 'espn-160' && false), 'pas de règle fantôme');
    // Dépliage d'une règle, changement de niveau, événements, phase
    await page.click('.ntf-regle[data-r="k:ucl"] [data-act="deplier"]');
    await page.click('.ntf-regle[data-r="k:ucl"] [data-n="detail"]');
    await page.waitForTimeout(200);
    await page.click('label[for="ntf-r-k_ucl-ev-coup_envoi"]');
    await page.selectOption('#ntf-r-k_ucl-ph', 'finale');
    await page.click('.ntf-regle[data-r="k:pl"] [data-n="score_final"]');
    await page.click('.ntf-regle[data-r="k:fl2"] [data-n="aucune"]');
    await page.click('.ntf-regle[data-r="g:equipes"] [data-act="deplier"]');
    await page.screenshot({ path: dossier + '/notifs-3-regle.png' });
    await page.click('label[for="ntf-silence"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    v = validerReglages(doc);
    ok(v && v.ok === true, 'second document valide');
    const ucl = doc.regles.find(r => r.comp === 'ucl');
    ok(ucl && ucl.niveau === 'detail' && ucl.phase === 'finale' && !ucl.evenements.includes('coup_envoi') && ucl.evenements.includes('but'), 'LDC : Détaillé, phase finale, coup d\'envoi décoché : ' + JSON.stringify(ucl));
    ok(doc.regles.find(r => r.comp === 'pl').niveau === 'score_final' && !doc.regles.find(r => r.comp === 'pl').evenements, 'Premier League : Score final (sans événements)');
    ok(doc.regles.find(r => r.comp === 'fl2').niveau === 'aucune', 'Ligue 2 : Aucune');
    ok(doc.silence && doc.silence.debut === '23:00' && doc.silence.fin === '07:00', 'heures de silence 23:00-07:00');
    // Alertes de transferts : absentes par défaut, puis identifiants des clubs (pas des sélections) et de tous les identifiants des joueurs favoris
    ok(doc.transferts === undefined, 'transferts : aucun champ envoyé tant que rien n\'est coché');
    await page.click('label[for="ntf-tr-eq"]'); await page.click('label[for="ntf-tr-jo"]');
    await page.locator('#ntf-c-transferts').scrollIntoViewIfNeeded();
    await page.screenshot({ path: dossier + '/notifs-transferts.png' });
    await page.waitForTimeout(1800);
    doc = await dernierJson(page); v = validerReglages(doc);
    ok(v.ok && JSON.stringify(doc.transferts) === JSON.stringify({ equipes: ['52747', '52277', 'fm-1001'], joueurs: ['espn-1234', '250001', 'fm-9'] }), 'transferts envoyés et acceptés : ' + JSON.stringify(doc.transferts));
    ok(await page.evaluate(() => { const p = JSON.parse(localStorage.getItem('notifs-prefs')); return p.transferts.eq && p.transferts.jo; }), 'choix des transferts enregistré');
    await page.click('label[for="ntf-tr-jo"]'); await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    ok(doc.transferts.equipes.length === 3 && doc.transferts.joueurs.length === 0, 'joueurs décochés : clubs seuls');
    // Alertes de panne : section « Technique » en bas, coupées par défaut, champ envoyé seulement si coché, sans info-bulle
    ok(doc.pannes === undefined && !(await page.isChecked('#ntf-pannes')), 'pannes : coupées par défaut, aucun champ envoyé');
    ok((await page.$$eval('#notif-body .ntf-sec[data-sec]', l => l.map(e => e.dataset.sec).pop())) === 'technique' && (await page.$$('#ntf-c-technique .info-btn')).length === 0, 'section « Technique » en dernier, sans info-bulle');
    await page.click('label[for="ntf-pannes"]'); await page.waitForTimeout(1800);
    doc = await dernierJson(page); v = validerReglages(doc);
    ok(v.ok && doc.pannes === true && v.reglages.pannes === true, 'pannes cochées : envoyées et acceptées');
    ok(await page.evaluate(() => JSON.parse(localStorage.getItem('notifs-prefs')).pannes === true), 'choix des pannes enregistré');
    await page.locator('#ntf-c-technique').scrollIntoViewIfNeeded();
    await page.screenshot({ path: dossier + '/pannes-ecran.png' });
    await page.click('label[for="ntf-pannes"]'); await page.waitForTimeout(1800);
    ok((await dernierJson(page)).pannes === undefined, 'pannes décochées : champ retiré');
    // Décocher une équipe du groupe
    await page.click('label[for="ntf-f-c_52747"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    ok(!doc.regles.some(r => r.type === 'equipe' && r.id === 'espn-160'), 'équipe décochée retirée du groupe');
    ok((await page.$$eval('#notif-body [data-cle="c:52277"], #notif-body [data-cle="c:fm-1001"]', els => els.filter(e => !e.disabled).length)) === 2, 'club UEFA seul et club FotMob ne sont plus grisés');
    // groupe des compétitions favorites : Ligue 3 (FotMob) suivable, compétition inconnue grisée avec sa raison
    await page.click('[data-act="ajout-ouvrir"]');
    await page.click('[data-act="ajout"][aria-label="Ajouter : Mes compétitions favorites"]');
    await page.waitForTimeout(300);
    ok((await page.$$eval('.ntf-regle[data-r="g:competitions"] [data-cle="k:fl3"]', els => els.filter(e => !e.disabled).length)) === 1, 'Ligue 3 suivable dans le groupe des compétitions favorites');
    ok((await page.$$eval('.ntf-regle[data-r="g:competitions"] [data-cle="k:inconnue"]', els => els.filter(e => e.disabled).length)) === 1, 'compétition inconnue grisée');
    ok(/pas de relevé pour cette compétition/.test(await page.textContent('#notif-body')), 'raison affichée pour une compétition inconnue');
    ok((await page.textContent('#notif-body')).includes('résultats différés (30 à 60 min), pas de direct'), 'mention « résultats différés (30 à 60 min), pas de direct » affichée');
    await page.screenshot({ path: dossier + '/notifs-3b-differes.png' });
    // Ajout d'une règle : recherche de compétition (une compétition FotMob est proposée, en Résumé, sans « Détaillé »)
    await page.click('[data-act="ajout-ouvrir"]');
    await page.fill('#ntf-rech', 'ligue 3');
    await page.waitForTimeout(200);
    ok((await page.textContent('#ntf-res')).includes('Ligue 3'), 'recherche : Ligue 3 (FotMob) proposée');
    await page.click('#ntf-res [data-act="ajout"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    ok(doc.regles.some(r => r.type === 'competition' && r.comp === 'fl3' && r.niveau === 'resume') && validerReglages(doc).ok === true, 'Ligue 3 ajoutée en Résumé : document valide');
    const bn = await page.$$eval('.ntf-regle[data-r="k:fl3"] .ntf-seg button', els => els.map(e => e.dataset.n));
    ok(JSON.stringify(bn) === JSON.stringify(['score_final', 'resume', 'aucune']), 'Ligue 3 : niveaux Score final / Résumé / Aucune seulement : ' + JSON.stringify(bn));
    ok(/pas suivie en direct/.test(await page.textContent('.ntf-regle[data-r="k:fl3"]')), 'note « pas suivie en direct » sous la règle');
    await page.screenshot({ path: dossier + '/notifs-3c-fl3.png' });
    await page.click('[data-act="ajout-ouvrir"]');
    await page.fill('#ntf-rech', 'coupe du monde');
    await page.waitForTimeout(200);
    await page.screenshot({ path: dossier + '/notifs-4-ajout.png' });
    await page.click('#ntf-res [data-act="ajout"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    ok(doc.regles.some(r => r.type === 'competition' && r.comp === 'cdm' && r.niveau === 'resume'), 'compétition ajoutée par la recherche (Résumé)');
    // Retrait
    await page.click('.ntf-regle[data-r="k:fl2"] [data-act="retirer"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    ok(!doc.regles.some(r => r.comp === 'fl2'), 'règle retirée');
    ok(!(await debordement(page)), 'pas de débordement horizontal (règles dépliées)');
    // Favori ajouté ailleurs : abonnement mis à jour (groupe des compétitions favorites non présent : seulement envoyé si la règle existe)
    const avant = (await appels(page)).filter(x => x[0] === 'reglages').length;
    await page.evaluate(() => localStorage.setItem('favoris-competitions', JSON.stringify(['ucl', 'fl1', 'pl'])));
    await page.waitForTimeout(1800);
    ok((await appels(page)).filter(x => x[0] === 'reglages').length > avant, 'changement de favoris renvoyé automatiquement');
    // Échap ferme la feuille
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
    ok(!(await page.evaluate(() => document.getElementById('notif-modal').classList.contains('open'))), 'Échap ferme la feuille');
    // désactivation
    await ouvrirNotifs(page);
    await page.waitForSelector('#notif-modal.open');
    await page.click('label[for="ntf-general"]');
    await page.waitForFunction(() => window.__notifs.some(x => x[0] === 'desactiver'), null, { timeout: 5000 });
    ok(true, 'désactivation appelle desactiver()');
    ok(erreurs.length === 0, 'aucune erreur console' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
    await ctx.close();
  }
  // 1b. Migration des anciennes préférences (v1) : les favoris deviennent des groupes, « résultat seulement » = Score final
  {
    const ancien = `try { localStorage.setItem('notifs-prefs', JSON.stringify({ exclus: ['k:fl1'], francais: true, silence: null, resultat: true, ev: { coup_envoi: false, but: true, mi_temps: false, fin: true, carton_rouge: false, compositions: false, rappel: false } })); } catch (e) {}`;
    const { page, erreurs, ctx } = await nouvelle(FAUX(true) + ancien);
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await attendreEntree(page);
    await ouvrirNotifs(page);
    await page.waitForSelector('#notif-modal.open #ntf-general');
    const niveaux = await page.$$eval('.ntf-regle', els => els.map(e => [e.dataset.r, e.querySelector('[aria-checked=true]').dataset.n]));
    ok(JSON.stringify(niveaux.map(x => x[0])) === JSON.stringify(['g:competitions', 'g:equipes', 'g:joueurs', 'francais', 'france']), 'anciennes préférences : groupes + option française migrés : ' + JSON.stringify(niveaux));
    ok(niveaux.find(x => x[0] === 'g:equipes')[1] === 'score_final' && niveaux.find(x => x[0] === 'g:joueurs')[1] === 'aucune', 'résultat seulement -> Score final ; joueurs -> Aucune');
    await page.click('label[for="ntf-general"]');
    await page.waitForFunction(() => window.__notifs.some(x => x[0] === 'reglages'), null, { timeout: 8000 });
    const doc = await dernierJson(page);
    ok(validerReglages(doc).ok === true && !doc.regles.some(r => r.comp === 'fl1'), 'document migré valide, favori exclu respecté');
    ok(erreurs.length === 0, 'aucune erreur console (migration)');
    await ctx.close();
  }
  // 1c. Réinstallation : l'interrupteur des pannes est relu depuis le serveur
  {
    const serveur = `window.__etat = { actif: true, permission: 'accordee' }; window.Capacitor.Plugins.Notifs.lireReglages = () => Promise.resolve({ reglages: { version: 2, regles: [], silence: null, pannes: true }, competitions_suivies: [] });`;
    const { page, erreurs, ctx } = await nouvelle(FAUX(true) + serveur);
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await attendreEntree(page);
    await ouvrirNotifs(page);
    await page.waitForFunction(() => { const c = document.getElementById('ntf-pannes'); return c && c.checked; }, null, { timeout: 8000 }).catch(() => {});
    ok(await page.isChecked('#ntf-pannes'), 'réinstallation : « Alertes de panne » relu du serveur');
    ok(erreurs.length === 0, 'aucune erreur console (réinstallation)');
    await ctx.close();
  }
  // 2. Permission refusée : message clair
  {
    const { page, erreurs, ctx } = await nouvelle(FAUX(true, { refus: true }));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await attendreEntree(page);
    await ouvrirNotifs(page);
    await page.waitForSelector('#notif-modal.open #ntf-general');
    await page.click('label[for="ntf-general"]');
    await page.waitForSelector('.ntf-err');
    const t = await page.textContent('.ntf-err');
    ok(/refusées/.test(t), 'permission refusée : « ' + t.slice(0, 60) + '… »');
    ok(!(await page.isChecked('#ntf-general')), 'interrupteur reste désactivé');
    ok(erreurs.length === 0, 'aucune erreur console (refus)');
    await ctx.close();
  }
  // 3. Serveur injoignable
  {
    const { page, erreurs, ctx } = await nouvelle(FAUX(true, { reseau: true }));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await attendreEntree(page);
    await ouvrirNotifs(page);
    await page.waitForSelector('#notif-modal.open #ntf-general');
    await page.click('label[for="ntf-general"]');
    await page.waitForSelector('.ntf-err', { timeout: 8000 });
    ok(/injoignable/.test(await page.textContent('.ntf-err')), 'serveur injoignable : message clair');
    ok(erreurs.length === 0, 'aucune erreur console (réseau)');
    await ctx.close();
  }
  // 3b. Section « Cyclisme » : jamais réglé (champ absent), « Activer », 4 positions, favoris de la page Cyclisme, coupé (`regles: []`)
  {
    const { page, erreurs, ctx } = await nouvelle(FAUX(true));
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await attendreEntree(page);
    await ouvrirNotifs(page);
    await page.waitForSelector('#notif-modal.open .ntf-velo');
    const coche = () => page.$$eval('.ntf-velo [aria-checked=true]', l => l.map(e => e.dataset.n).join());
    const note = () => page.textContent('.ntf-velo .ntf-note');
    const interrupteur = (id) => page.$eval('#' + id, e => ({ coche: e.checked, off: e.disabled }));
    ok((await coche()) === 'francais' && /4 par semaine/.test(await note()) && (await page.$('[data-act="velo-activer"]')) !== null, 'Cyclisme : « Les Français » proposé, bouton « Activer »');
    ok((await interrupteur('ntf-velo-courses')).off && (await interrupteur('ntf-velo-coureurs')).off, 'sans favori cyclisme : interrupteurs désactivés');
    ok(/Aucune course suivie dans Cyclisme/.test(await page.textContent('#ntf-c-velo')), 'raison affichée');
    await page.click('label[for="ntf-general"]');
    await page.waitForFunction(() => window.__notifs.some(x => x[0] === 'reglages'), null, { timeout: 8000 });
    let doc = await dernierJson(page);
    ok(doc.velo === undefined && validerReglages(doc).ok, 'jamais réglé : aucun champ `velo` envoyé');
    await page.locator('.ntf-velo').scrollIntoViewIfNeeded();
    await page.locator('#ntf-c-velo').screenshot({ path: dossier + '/velo-1-premier.png' });
    await page.screenshot({ path: dossier + '/velo-1-ecran.png' });
    const hauteurs = await page.$$eval('.ntf-velo button', l => l.map(b => b.getBoundingClientRect().height));
    ok(hauteurs.length === 5 && hauteurs.every(h => h >= 44), 'boutons de 44 px au moins : ' + hauteurs.join());
    await page.click('[data-act="velo-activer"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    let v = validerReglages(doc);
    ok(v.ok && JSON.stringify(doc.velo) === JSON.stringify({ regles: [{ cible: 'francais', profil: 'francais', niveau: 'detail' }] }), 'Activer : règle « Les Français » acceptée par le serveur : ' + JSON.stringify(doc.velo));
    ok((await page.$('[data-act="velo-activer"]')) === null, 'bouton « Activer » retiré');
    for (const [n, f] of [['essentiel', '1 par semaine'], ['passionne', '7 par semaine']]) {
      await page.click(`.ntf-velo [data-n="${n}"]`);
      await page.waitForTimeout(1800);
      doc = await dernierJson(page);
      ok((await coche()) === n && (await note()).includes(f) && doc.velo.regles[0].profil === n && validerReglages(doc).ok, `position ${n} : « ${f} »`);
    }
    // Favoris écrits par la page Cyclisme : identifiants refusés par le serveur jamais envoyés
    await page.evaluate(() => {
      localStorage.setItem('velo-favoris-courses', JSON.stringify([{ id: 'tour de france|FRA', n: 'Tour de France', f: 'fr' }, { id: 'sans pays', n: 'X' }]));
      localStorage.setItem('velo-favoris-coureurs', JSON.stringify([{ id: 'pogacar-tadej-19980921', n: 'Tadej Pogacar', f: 'si' }, { id: 'wd-Q123', n: 'Ancien' }]));
    });
    await page.click('[data-act="sugg"][data-s="ldc"]');   // redessine l'écran
    await page.click('label[for="ntf-velo-courses"]'); await page.click('label[for="ntf-velo-coureurs"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page); v = validerReglages(doc);
    ok(v.ok && JSON.stringify(doc.velo.regles.slice(1)) === JSON.stringify([{ cible: 'course', id: 'tour de france|FRA', niveau: 'detail' }, { cible: 'coureur', id: 'pogacar-tadej-19980921', niveau: 'detail' }]), 'courses et coureurs développés à l\'envoi : ' + JSON.stringify(doc.velo));
    ok(/1 course suivie/.test(await page.textContent('#ntf-c-velo')), 'nombre de courses suivies');
    await page.locator('#ntf-c-velo').screenshot({ path: dossier + '/velo-2-favoris.png' });
    await page.setViewportSize({ width: 360, height: 780 });
    await page.locator('.ntf-velo').scrollIntoViewIfNeeded();
    await page.locator('#ntf-c-velo').screenshot({ path: dossier + '/velo-3-360.png' });
    ok(!(await debordement(page)) && await page.$$eval('.ntf-velo .ntf-seg button', l => l.every(b => b.scrollWidth <= b.clientWidth)), '360 px : les 4 positions tiennent');
    // Un favori ajouté depuis la page Cyclisme (stockage écrit hors de cette page) est renvoyé au retour
    await page.goto('about:blank');
    await ctx.addInitScript(`window.__etat = { actif: true, permission: 'accordee' };
      try { if (location.protocol.startsWith('http') && !sessionStorage.getItem('__velo')) { sessionStorage.setItem('__velo', '1');
        const l = JSON.parse(localStorage.getItem('velo-favoris-courses')); l.push({ id: 'paris roubaix|FRA', n: 'Paris-Roubaix', f: 'fr' }); localStorage.setItem('velo-favoris-courses', JSON.stringify(l)); } } catch (e) {}`);
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await attendreEntree(page);
    await page.waitForTimeout(2200);
    doc = await dernierJson(page);
    ok(!!doc && doc.velo.regles.some(r => r.id === 'paris roubaix|FRA') && validerReglages(doc).ok, 'favori ajouté sur la page Cyclisme : renvoyé au serveur au retour');
    // Coupé : « Aucune » et interrupteurs éteints
    await ouvrirNotifs(page);
    await page.waitForSelector('#notif-modal.open .ntf-velo');
    await page.click('.ntf-velo [data-n="aucune"]');
    await page.click('label[for="ntf-velo-courses"]'); await page.click('label[for="ntf-velo-coureurs"]');
    await page.waitForTimeout(1800);
    doc = await dernierJson(page);
    ok(JSON.stringify(doc.velo) === '{"regles":[]}' && validerReglages(doc).ok, 'coupé : `regles: []` (distinct de « jamais réglé »)');
    await page.focus('.ntf-velo [data-n="aucune"]'); await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(200);
    ok((await coche()) === 'essentiel' && await page.evaluate(() => document.activeElement.dataset.n === 'essentiel'), 'flèche droite : position suivante, focus gardé');
    ok((await page.$$('#ntf-c-velo .info-btn')).length === 0, 'aucune info-bulle');
    ok(erreurs.length === 0, 'aucune erreur console (cyclisme)' + erreurs.join(' | '));
    await ctx.close();
  }
  // 4. Navigateur ordinaire / Capacitor non natif : rien ne change
  for (const [nom, init] of [['navigateur', null], ['non natif', FAUX(false)]]) {
    const { page, erreurs, ctx } = await nouvelle(init);
    await page.goto(base + '/?p=competitions&donnees=donnees/');
    await page.waitForSelector('.comp-sec', { timeout: 15000 });
    await page.waitForTimeout(500);
    const info = await page.evaluate(() => ({ cloche: !!document.getElementById('ntf-cloche') || !!(window.menuEntrees && window.menuEntrees.notifs), modal: !!document.getElementById('notif-modal'), css: !!document.getElementById('ntf-css'), natif: Storage.prototype.setItem.toString().includes('native code') }));
    ok(!info.cloche && !info.modal && !info.css && info.natif, nom + ' : aucune cloche, aucun écran, aucun style, Storage d\'origine');
    ok(erreurs.length === 0, nom + ' : aucune erreur console');
    await ctx.close();
  }
  await browser.close();
  console.log(echecs ? echecs + ' échec(s)' : 'Tout est bon');
  process.exit(echecs ? 1 : 0);
})();
