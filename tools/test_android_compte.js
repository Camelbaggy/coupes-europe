// Essai Playwright de la connexion Google de l'appli Android (bloc `COMPTE GOOGLE` d'index.html, étape 4) : faux window.Capacitor natif + faux plugins `Compte` et `Notifs`
// dont les « téléphones » et le « serveur » vivent côté Node (deux contextes = deux téléphones partageant un compte). Le JSON envoyé au serveur est validé par le VRAI validateur
// (serveur-notifs/src/compte.js). Hors appli (Capacitor absent) : aucun bouton, aucun style.
// Usage : node tools/test_android_compte.js http://localhost:8815 [/tmp/caps_compte]   (serveur : python tools/serveur_essai.py 8815 <cache>)
const { chromium, devices } = require('playwright');
const path = require('path');
const fs = require('fs');

(async () => {
  const base = process.argv[2] || 'http://localhost:8815';
  const dossier = process.argv[3] || '/tmp/caps_compte';
  fs.mkdirSync(dossier, { recursive: true });
  const { validerDonneesCompte } = await import(path.resolve(__dirname, '../serveur-notifs/src/compte.js'));
  const browser = await chromium.launch();
  let echecs = 0;
  const ok = (c, m) => { console.log((c ? '[OK] ' : '[ÉCHEC] ') + m); if (!c) echecs++; };
  const attendre = (ms) => new Promise(r => setTimeout(r, ms));

  // « Serveur » commun : un compte (maj = horloge de l'appareil qui a écrit), refus 409 d'un PUT plus ancien, validation réelle des données.
  const serveur = { compte: null, ecritures: 0, refus: [], reseauCoupe: false, suppressions: 0 };
  const nouveauTel = (opts = {}) => ({ connecte: false, email: 'alice@example.org', nom: 'Alice Martin', uid: 'uid-alice', lie: false, notifsActif: !!opts.notifsActif, annule: false, aucunCompte: false, delies: 0, liaisons: 0 });

  async function telephone(tel, init, natif = true) {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } });
    const etatJs = () => (tel.connecte ? { disponible: true, connecte: true, uid: tel.uid, email: tel.email, nom: tel.nom, initiale: tel.nom[0].toUpperCase(), lie: tel.lie, appareil_enregistre: tel.notifsActif } : { disponible: true, connecte: false });
    const err = (code, message, data) => ({ __erreur: { code, message, data } });
    await ctx.exposeFunction('__srv', async (op, a) => {
      if (op === 'etat') return etatJs();
      if (op === 'notifs_etat') return tel.notifsActif;
      if (op === 'connecter') { if (tel.annule) return err('annule', 'Connexion annulée'); if (tel.aucunCompte) return err('aucun_compte', 'Aucun compte'); tel.connecte = true; return etatJs(); }
      if (op === 'deconnecter') { tel.connecte = false; tel.lie = false; tel.delies++; return etatJs(); }
      if (op === 'lier') { if (!tel.notifsActif) return err('non_enregistre', 'Activez d\'abord les notifications'); tel.lie = true; tel.liaisons++; return { lie: true }; }
      if (!tel.connecte) return err('non_connecte', 'Aucun compte connecté');
      if (serveur.reseauCoupe) return err('reseau', 'Serveur injoignable');
      if (op === 'lire') return serveur.compte ? { existe: true, email: tel.email, maj: serveur.compte.maj, donnees: serveur.compte.donnees } : { existe: false };
      if (op === 'ecrire') {
        const v = validerDonneesCompte(JSON.parse(a.json));
        if (!v.ok) { serveur.refus.push(v.erreurs); return err('donnees_invalides', 'refusé : ' + v.erreurs.join(' ; ')); }
        if (serveur.compte && v.maj < serveur.compte.maj) return err('conflit', 'plus récent', { maj: serveur.compte.maj, donnees: serveur.compte.donnees });
        serveur.compte = { maj: v.maj, donnees: v.donnees }; serveur.ecritures++;
        return { enregistre: true, maj: v.maj };
      }
      if (op === 'suppr') { serveur.compte = null; serveur.suppressions++; tel.lie = false; return { supprime: true }; }
      return err('serveur', 'op inconnue');
    });
    if (natif) await ctx.addInitScript(`
      window.__reglagesNotifs = [];
      const S = async (op, a) => { const r = await window.__srv(op, a); if (r && r.__erreur) { const e = new Error(r.__erreur.message); e.code = r.__erreur.code; e.data = r.__erreur.data; throw e; } return r; };
      window.Capacitor = { isNativePlatform: () => true, Plugins: {
        Reglages: { enregistrer: () => Promise.resolve(), lire: () => Promise.resolve({ valeur: null }) },
        Notifs: {
          etat: async () => { const e = await window.__srv('notifs_etat'); return { actif: e, permission: 'accordee', enregistre: e }; },
          activer: async () => ({ actif: true, permission: 'accordee' }), desactiver: async () => ({ actif: false, permission: 'accordee' }),
          lireReglages: async () => ({ reglages: null, competitions_suivies: [] }),
          enregistrerReglages: async (o) => { window.__reglagesNotifs.push(o.json); return { enregistre: true, competitions_suivies: [] }; },
        },
        Compte: { etat: () => S('etat'), connecter: () => S('connecter'), deconnecter: () => S('deconnecter'), jeton: async () => ({ jeton: 'x' }), lier: () => S('lier'),
          lireDonnees: () => S('lire'), ecrireDonnees: (o) => S('ecrire', o), supprimerDonnees: () => S('suppr') },
      } };`);
    if (init) await ctx.addInitScript(init);
    await ctx.route(/championnats\/clubs\/index\.json/, r => r.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ clubs: [{ id: 'espn-160', nom: 'Paris Saint-Germain', ligue: 'fl1', uefa_id: '52747', competitions: ['fl1'] }] }) }));
    const page = await ctx.newPage();
    const erreurs = [];
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) erreurs.push(m.text()); });
    page.on('pageerror', e => erreurs.push(String(e)));
    return { page, erreurs, ctx, tel };
  };
  const ls = (page, k) => page.evaluate((c) => { try { return JSON.parse(localStorage.getItem(c)); } catch (e) { return null; } }, k);
  const debordement = (page) => page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
  const url = base + '/?p=competitions&donnees=donnees/';
  const seed = (fav) => `try { if (!sessionStorage.getItem('__seme')) { sessionStorage.setItem('__seme', '1'); ${Object.entries(fav).map(([k, v]) => `localStorage.setItem(${JSON.stringify(k)}, ${JSON.stringify(JSON.stringify(v))});`).join(' ')} } } catch (e) {}`;
  const joueur = { n: 'Joueur Un', c: '52747', p: 'espn-1234', ids: ['espn-1234'], ph: 'https://upload.wikimedia.org/' + 'a'.repeat(1200) + '.jpg', d: 'fr' };
  const attendreSync = (page) => page.waitForFunction(() => /Synchronisé à/.test((document.querySelector('#compte-body') || {}).textContent || ''), null, { timeout: 8000 });
  // Le compte s'ouvre depuis le menu latéral ☰ (socle commun) : plus de bouton dans l'en-tête de l'appli
  const attendreEntree = (page) => page.waitForFunction(() => !!(window.menuEntrees && window.menuEntrees.compte), null, { timeout: 15000 });
  const entree = (page) => page.evaluate(() => window.menuEntrees.compte());
  const ouvrirFeuille = async (page) => { await page.click('#menu-btn'); await page.click('[data-cm-id="compte"]'); await page.waitForSelector('#compte-modal.open'); await page.waitForTimeout(250); };

  // 1. Hors appli : rien
  {
    const { page, erreurs, ctx } = await telephone(nouveauTel(), null, false);
    await page.goto(url);
    await page.waitForTimeout(1500);
    await page.click('#menu-btn');
    ok((await page.$('[data-cm-id]')) === null && (await page.$('#cpt-btn')) === null && (await page.$('#compte-modal')) === null && (await page.$('#cpt-css')) === null, 'site web : aucune entrée compte dans le menu, aucune feuille, aucun style');
    ok(erreurs.length === 0, 'site web : aucune erreur console ' + erreurs.join('|'));
    await ctx.close();
  }

  // 2. Appli, non connecté : bouton, feuille, explication, connexion annulée puis refusée sans compte Google
  const telA = nouveauTel({ notifsActif: true });
  const A = await telephone(telA, seed({ 'favoris-competitions': ['ucl', 'fl1'], 'favoris-equipes': ['c:espn-160', 'n:FRA'], 'favoris-joueurs': [joueur],
    'notifs-prefs': { v: 2, regles: [{ t: 'francais', n: 'detail', ev: ['but', 'fin'] }, { t: 'competition', comp: 'fl1', ph: 'toutes', n: 'resume', ev: [] }], exclus: [], silence: null },
    'competitions-sections-ouvertes': { europe: true } }));
  {
    const { page } = A;
    await page.goto(url);
    await attendreEntree(page);
    ok((await page.$('#cpt-btn')) === null && (await page.$('#ntf-cloche')) === null, 'appli : ni bouton compte ni cloche dans l\'en-tête');
    ok(!(await debordement(page)), 'pas de débordement horizontal (en-tête)');
    await page.screenshot({ path: dossier + '/compte-0-entete.png', clip: { x: 0, y: 0, width: 390, height: 120 } });
    await page.click('#menu-btn'); await page.waitForTimeout(350);
    ok((await page.$$eval('[data-cm-id]', l => l.map(e => e.dataset.cmId).join())) === 'compte,notifs', 'menu : Compte puis Notifications');
    ok((await page.$eval('[data-cm-id="compte"]', b => b.getAttribute('aria-label'))) === 'Compte : se connecter', 'entrée : libellé « se connecter » sans compte');
    const r = await page.$eval('[data-cm-id="compte"]', b => b.getBoundingClientRect()); ok(r.height >= 48, 'entrée : 48 px au moins');
    await page.screenshot({ path: dossier + '/compte-0-menu.png' });
    await page.keyboard.press('Escape'); await page.waitForTimeout(300);
    await ouvrirFeuille(page);
    const t = await page.textContent('#compte-body');
    ok(/Se connecter avec Google/.test(t) && /autre téléphone/.test(t) && /adresse e-mail/.test(t), 'feuille non connectée : bouton Google + phrase d\'explication');
    ok(!/Se déconnecter/.test(t), 'pas de déconnexion sans compte');
    await page.screenshot({ path: dossier + '/compte-1-deconnecte.png' });
    ok(!(await debordement(page)), 'pas de débordement (feuille ouverte)');
    telA.annule = true;
    await page.click('[data-act="connecter"]'); await page.waitForTimeout(400);
    ok(/Connexion annulée/.test(await page.textContent('#compte-body')) && !telA.connecte, 'connexion annulée : message discret, toujours déconnecté');
    telA.annule = false; telA.aucunCompte = true;
    await page.click('[data-act="connecter"]'); await page.waitForTimeout(400);
    ok(/Aucun compte Google sur cet appareil/.test(await page.textContent('#compte-body')), 'aucun compte Google : message explicite');
    ok((await page.$$('.cpt-err')).length === 1, 'message d\'erreur en alerte');
    telA.aucunCompte = false;
  }

  // 3. Connexion avec compte vide et données locales : elles partent, statut « Synchronisé à hh:mm », liaison de l'appareil
  {
    const { page } = A;
    await page.click('[data-act="connecter"]');
    await attendreSync(page);
    const t = await page.textContent('#compte-body');
    ok(telA.connecte && t.includes('alice@example.org') && /Synchronisé à \d\d:\d\d/.test(t) && /Se déconnecter/.test(t) && /Supprimer mes données en ligne/.test(t), 'connecté : adresse, « Synchronisé à hh:mm », déconnexion, suppression');
    await page.screenshot({ path: dossier + '/compte-2-connecte.png' });
    ok(serveur.compte && serveur.ecritures === 1 && serveur.refus.length === 0, 'compte vide : les données locales sont envoyées (validées par le serveur) : ' + JSON.stringify(serveur.refus));
    const d = serveur.compte.donnees;
    ok(JSON.stringify(d.favoris.competitions) === '["ucl","fl1"]' && JSON.stringify(d.favoris.equipes) === '["c:espn-160","n:FRA"]', 'favoris et ordre envoyés');
    ok(d.favoris.joueurs.length === 1 && d.favoris.joueurs[0].n === 'Joueur Un' && !('ph' in d.favoris.joueurs[0]), 'favori joueur envoyé sans la photo trop longue');
    ok(d.notifs && d.notifs.regles.length === 2 && d.notifs.regles[0].t === 'francais', 'règles de notification de la page envoyées');
    ok(d.reglages && d.reglages.version === 2 && d.reglages.regles.some(x => x.type === 'francais_continental'), 'document de réglages v2 envoyé (notifications actives)');
    ok(JSON.stringify(d.affichage) === '{"competitions-sections-ouvertes":{"europe":true}}', 'préférences d\'affichage envoyées');
    ok(telA.lie && telA.liaisons >= 1, 'appareil lié au compte');
    ok((await entree(page)).pastille === 'A', 'entrée du menu : initiale de l\'avatar en pastille');
    ok((await entree(page)).libelle.includes('alice@example.org'), 'entrée du menu : libellé avec l\'adresse');
  }

  // 4. Modification locale : file + envoi différé (~2 s) ; hors connexion : mise en attente puis rejeu
  {
    const { page } = A;
    const avant = serveur.ecritures;
    await page.evaluate(() => localStorage.setItem('favoris-competitions', JSON.stringify(['fl1', 'ucl', 'pl'])));
    await page.waitForTimeout(800);
    ok(serveur.ecritures === avant, 'envoi différé : rien avant ~2 s');
    ok(/en attente/.test(await page.textContent('#compte-body')), 'statut « modifications en attente »');
    await page.waitForFunction((n) => true, avant); await attendre(2200);
    ok(serveur.ecritures === avant + 1 && JSON.stringify(serveur.compte.donnees.favoris.competitions) === '["fl1","ucl","pl"]', 'la modification est envoyée (ordre conservé)');
    // coupure réseau
    serveur.reseauCoupe = true;
    await page.evaluate(() => localStorage.setItem('favoris-equipes', JSON.stringify(['n:FRA'])));
    await attendre(2600);
    ok(/Hors connexion/.test(await page.textContent('#compte-body')), 'hors connexion : message et file locale');
    ok(JSON.stringify((await ls(page, 'compte-sync')).dirty) === 'true', 'file locale : drapeau dirty conservé');
    await page.screenshot({ path: dossier + '/compte-3-hors-ligne.png' });
    serveur.reseauCoupe = false;
    await page.evaluate(() => window.dispatchEvent(new Event('online')));
    await attendre(1500);
    ok(JSON.stringify(serveur.compte.donnees.favoris.equipes) === '["n:FRA"]', 'réseau revenu : la file est rejouée');
    ok(/Synchronisé à/.test(await page.textContent('#compte-body')), 'statut synchronisé après rejeu');
  }

  // 5. Deuxième téléphone, vide : prend les données du compte (ordre, règles, favoris) ; sa propre liaison
  const telB = nouveauTel({ notifsActif: false });
  const B = await telephone(telB, null);
  {
    const { page } = B;
    await page.goto(url);
    await attendreEntree(page);
    await ouvrirFeuille(page);
    await page.click('[data-act="connecter"]');
    await attendreSync(page);
    ok(JSON.stringify(await ls(page, 'favoris-competitions')) === '["fl1","ucl","pl"]', 'téléphone vide : favoris de compétitions repris dans l\'ordre du compte');
    ok(JSON.stringify(await ls(page, 'favoris-equipes')) === '["n:FRA"]' && (await ls(page, 'favoris-joueurs'))[0].n === 'Joueur Un', 'équipes et joueurs repris');
    const p = await ls(page, 'notifs-prefs'); ok(p && p.v === 2 && p.regles.length === 2, 'règles de notification reprises');
    ok(!/Fusionner/.test(await page.textContent('#compte-body')), 'pas de question quand un seul côté a des données');
    ok(/Activez les notifications/.test(await page.textContent('#compte-body')) && !telB.lie, 'sans notifications activées : conseil, pas de liaison');
    await page.screenshot({ path: dossier + '/compte-4-second.png' });
    // activation des notifications ensuite : liaison
    telB.notifsActif = true;
    await page.evaluate(() => window.compteApresNotifs && window.compteApresNotifs());
    await attendre(500);
    ok(telB.lie, 'notifications activées ensuite : l\'appareil est lié au compte');
    await page.click('#cpt-x');
  }

  // 6. Relecture à l'ouverture : B modifie, A relit au rechargement (dernier écrit gagne)
  {
    await B.page.evaluate(() => localStorage.setItem('favoris-competitions', JSON.stringify(['sa', 'fl1'])));
    await attendre(2500);
    ok(JSON.stringify(serveur.compte.donnees.favoris.competitions) === '["sa","fl1"]', 'B a envoyé sa modification');
    await A.page.reload();
    await attendreEntree(A.page); await attendre(1500);
    ok(JSON.stringify(await ls(A.page, 'favoris-competitions')) === '["sa","fl1"]', 'A relit le compte à l\'ouverture : favoris de B repris');
    // conflit : le serveur contient plus récent qu'un envoi retardé de A
    await A.page.evaluate(() => { const s = JSON.parse(localStorage.getItem('compte-sync')); s.modif = 5; localStorage.setItem('compte-sync', JSON.stringify(s)); });
    await A.page.evaluate(() => localStorage.setItem('favoris-competitions', JSON.stringify(['bl'])));
    // la modification porte l'horodatage du moment : on simule un horodatage plus ancien que celui du compte
    await A.page.evaluate((m) => { const s = JSON.parse(localStorage.getItem('compte-sync')); s.modif = m; localStorage.setItem('compte-sync', JSON.stringify(s)); }, serveur.compte.maj - 100000);
    await attendre(100);
  }

  // 7. Les deux ont des données : question « Fusionner » / « Garder celles du compte »
  {
    const telC = nouveauTel({ notifsActif: false });
    const C2 = await telephone(telC, seed({ 'favoris-competitions': ['uel', 'fl1'], 'favoris-equipes': ['c:espn-999'], 'favoris-joueurs': [{ n: 'Joueur Deux', c: '1', p: 'espn-2' }, joueur],
      'notifs-prefs': { v: 2, regles: [{ t: 'france', n: 'detail', ev: ['but'] }], exclus: [], silence: null } }));
    const { page } = C2;
    await page.goto(url);
    await attendreEntree(page);
    await ouvrirFeuille(page);
    await page.click('[data-act="connecter"]');
    await page.waitForSelector('[data-act="fusionner"]');
    const t = await page.textContent('#compte-body');
    ok(/Fusionner/.test(t) && /Garder celles du compte/.test(t), 'deux côtés avec des données : question simple');
    ok((await ls(page, 'favoris-competitions')).join() === 'uel,fl1', 'rien n\'est écrit avant la réponse');
    await page.screenshot({ path: dossier + '/compte-5-fusion.png' });
    ok(!(await debordement(page)), 'pas de débordement (question de fusion)');
    const avant = serveur.ecritures;
    await page.click('[data-act="fusionner"]');
    await attendreSync(page); await attendre(300);
    ok((await ls(page, 'favoris-competitions')).join() === 'sa,fl1,uel', 'fusion : ordre du compte d\'abord, puis éléments locaux absents');
    ok((await ls(page, 'favoris-equipes')).join() === 'n:FRA,c:espn-999', 'fusion des équipes');
    const j = await ls(page, 'favoris-joueurs'); ok(j.length === 2 && j[0].n === 'Joueur Un' && j[1].n === 'Joueur Deux', 'fusion des joueurs sans doublon');
    const p = await ls(page, 'notifs-prefs'); ok(p.regles.length === 2 && p.regles[0].t === 'francais', 'réglages du compte prioritaires');
    ok(serveur.ecritures === avant + 1 && serveur.compte.donnees.favoris.competitions.join() === 'sa,fl1,uel', 'la fusion est renvoyée au compte');
    await C2.ctx.close();

    // « Garder celles du compte »
    const telD = nouveauTel();
    const D = await telephone(telD, seed({ 'favoris-competitions': ['cdm'], 'favoris-equipes': ['c:espn-1'] }));
    await D.page.goto(url);
    await attendreEntree(D.page);
    await ouvrirFeuille(D.page);
    await D.page.click('[data-act="connecter"]');
    await D.page.waitForSelector('[data-act="compte"]');
    await D.page.click('[data-act="compte"]');
    await D.page.waitForFunction(() => /Synchronisé à/.test(document.querySelector('#compte-body').textContent));
    ok((await ls(D.page, 'favoris-competitions')).join() === 'sa,fl1,uel' && (await ls(D.page, 'favoris-equipes')).join() === 'n:FRA,c:espn-999', '« Garder celles du compte » : l\'appareil reprend exactement le compte');
    // on reste connecté ; déconnexion propre
    await D.page.click('[data-act="deconnecter"]');
    await D.page.waitForFunction(() => /Se connecter avec Google/.test(document.querySelector('#compte-body').textContent));
    ok(!telD.connecte && telD.delies === 1 && (await ls(D.page, 'compte-sync')) === null, 'déconnexion : session fermée, appareil délié, état de synchronisation effacé');
    ok((await ls(D.page, 'favoris-competitions')).join() === 'sa,fl1,uel', 'déconnexion : les favoris restent sur l\'appareil');
    ok((await entree(D.page)).libelle === 'Compte : se connecter' && !(await entree(D.page)).pastille, 'entrée du menu redevenue « se connecter »');
    const av = serveur.ecritures;
    await D.page.evaluate(() => localStorage.setItem('favoris-competitions', JSON.stringify(['x1'])));
    await attendre(2600);
    ok(serveur.ecritures === av, 'déconnecté : plus aucun envoi');
    ok(D.erreurs.length === 0, 'aucune erreur console (téléphone D) ' + D.erreurs.join('|'));
    await D.ctx.close();
  }

  // 8. Suppression des données en ligne avec confirmation
  {
    const { page } = A;
    await A.page.reload();
    await attendreEntree(A.page); await attendre(1200);
    await ouvrirFeuille(page);
    await page.click('[data-act="suppr"]');
    await page.waitForSelector('[data-act="suppr-oui"]');
    await page.screenshot({ path: dossier + '/compte-6-suppression.png' });
    ok(!(await debordement(page)), 'pas de débordement (confirmation de suppression)');
    await page.click('[data-act="suppr-non"]');
    ok(serveur.compte !== null && serveur.suppressions === 0 && !!(await page.$('[data-act="suppr"]')), 'annuler : rien n\'est supprimé');
    await page.click('[data-act="suppr"]'); await page.click('[data-act="suppr-oui"]');
    await page.waitForFunction(() => /ont été supprimées/.test(document.querySelector('#compte-body').textContent));
    ok(serveur.compte === null && serveur.suppressions === 1 && !telA.connecte, 'supprimer : données effacées côté serveur, téléphone déconnecté');
    ok((await ls(page, 'favoris-competitions')) !== null, 'les favoris locaux sont conservés');
    await page.screenshot({ path: dossier + '/compte-7-supprime.png' });
    ok(A.erreurs.length === 0 && B.erreurs.length === 0, 'aucune erreur console (A, B) ' + A.erreurs.concat(B.erreurs).join('|'));
  }
  // 9. Favoris cyclisme : écrits par la page Cyclisme (hors de cette page), synchronisés dans les deux sens ; un ancien écran n'efface rien
  {
    serveur.compte = null; serveur.refus = [];
    const telE = nouveauTel(), telF = nouveauTel();
    const course = { id: 'tour de france|FRA', n: 'Tour de France', f: 'fr' }, coureur = { id: 'pogacar-tadej-19980921', n: 'Tadej Pogacar', f: 'si' };
    const E = await telephone(telE, seed({ 'velo-favoris-courses': [course], 'velo-favoris-coureurs': [coureur, { id: 'wd-Q1', n: 'Ancien' }],
      'notifs-prefs': { v: 2, regles: [], exclus: [], silence: null, velo: { profil: 'essentiel', courses: true, coureurs: false } } }));
    const ids = async (page, k) => ((await ls(page, 'velo-favoris-' + k)) || []).map(x => x.id).join();
    const distant = (k) => (serveur.compte.donnees.favoris.velo[k] || []).join();
    const connecter = async (t) => { await t.page.goto(url); await attendreEntree(t.page); await ouvrirFeuille(t.page); await t.page.click('[data-act="connecter"]'); await attendreSync(t.page); };
    const relire = async (t) => { await t.page.reload(); await attendreEntree(t.page); await attendre(1500); };
    await connecter(E);
    ok(serveur.compte && serveur.refus.length === 0 && distant('courses') === 'tour de france|FRA' && distant('coureurs') === 'pogacar-tadej-19980921', 'compte : favoris cyclisme envoyés (identifiants refusés exclus) : ' + JSON.stringify(serveur.compte && serveur.compte.donnees.favoris.velo));
    ok(serveur.compte.donnees.notifs.velo && serveur.compte.donnees.notifs.velo.profil === 'essentiel', 'compte : réglage « Les Français » envoyé');
    const F = await telephone(telF, null);
    await connecter(F);
    ok(await ids(F.page, 'courses') === 'tour de france|FRA' && await ids(F.page, 'coureurs') === 'pogacar-tadej-19980921', 'second téléphone : favoris cyclisme repris');
    ok((await ls(F.page, 'velo-favoris-coureurs'))[0].n === 'Pogacar Tadej', 'nom tiré de l\'identifiant sur un appareil qui ne le connaît pas');
    ok((await ls(F.page, 'notifs-prefs')).velo.profil === 'essentiel', 'second téléphone : réglage cyclisme repris');
    // Ajout sur E par la page Cyclisme, retrait sur F : les deux sont conservés
    await E.page.evaluate(() => { const l = JSON.parse(localStorage.getItem('velo-favoris-courses')); l.push({ id: 'paris roubaix|FRA', n: 'Paris-Roubaix', f: 'fr' }); window.__ajout = l; });
    const ajout = await E.page.evaluate(() => window.__ajout);
    await E.page.goto('about:blank');
    await F.page.evaluate(() => localStorage.setItem('velo-favoris-coureurs', '[]'));
    await attendre(2600);
    ok(distant('coureurs') === '', 'retrait sur F envoyé au compte');
    // E : écriture hors de la page (stockage modifié avant le chargement)
    await E.ctx.addInitScript(`try { if (!sessionStorage.getItem('__ajout')) { sessionStorage.setItem('__ajout', '1'); localStorage.setItem('velo-favoris-courses', ${JSON.stringify(JSON.stringify(ajout))}); } } catch (e) {}`);
    const E2 = await E.ctx.newPage();
    await E2.goto(url); await attendreEntree(E2); await attendre(1800);
    ok(distant('courses') === 'tour de france|FRA,paris roubaix|FRA' && distant('coureurs') === '', 'retour de la page Cyclisme : ajout envoyé, retrait de F gardé : ' + JSON.stringify(serveur.compte.donnees.favoris.velo));
    ok(await ids(E2, 'coureurs') === 'wd-Q1' && (await ls(E2, 'velo-favoris-courses'))[1].n === 'Paris-Roubaix', 'retrait repris sur E ; entrée locale non synchronisable et noms gardés');
    await relire(F);
    ok(await ids(F.page, 'courses') === 'tour de france|FRA,paris roubaix|FRA', 'F relit : course ajoutée sur E');
    // Ancien écran : un compte écrit sans favoris cyclisme ni réglage cyclisme n'efface rien sur l'appareil
    const sans = JSON.parse(JSON.stringify(serveur.compte.donnees)); delete sans.favoris.velo; delete sans.notifs.velo;
    serveur.compte = { maj: serveur.compte.maj + 1000, donnees: sans };
    await relire(F);
    ok(await ids(F.page, 'courses') === 'tour de france|FRA,paris roubaix|FRA' && (await ls(F.page, 'notifs-prefs')).velo.profil === 'essentiel', 'compte sans champs cyclisme : l\'appareil les garde');
    ok(serveur.refus.length === 0 && F.erreurs.length === 0, 'aucun refus du serveur, aucune erreur console ' + F.erreurs.join('|'));
    await E.ctx.close(); await F.ctx.close();
  }
  await browser.close();
  console.log(echecs ? `\n${echecs} échec(s)` : '\nTout est conforme.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
