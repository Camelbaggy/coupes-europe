/* Socle commun multi-sport OmniScore, v1 : registre des sports, menu latéral, feuilles, onglets glissants, tirage, message, favoris. Script classique, aucune dépendance, expose window.Commun.
   Rien de propre à un sport hors du registre. Toute rupture de cette interface = commun/v2/.

   Chargement (dans <head>, la feuille de style AVANT le script) :
     foot : commun/v1/commun.css + commun/v1/commun.js
     autres sports : ../coupes-europe/commun/v1/commun.css + …/commun.js

   Interface :
     Commun.SPORTS        [{ id, nom, url, couleur, picto }]
     Commun.menu({ sport, bouton, base, entrees })  -> true si le menu est en place, false sinon (la page garde alors son lien de secours)
        sport    id du sport ouvert
        bouton   le <button> ☰ de la page : laissé VIDE, il reçoit le picto et la classe cm-bouton ; son attribut `hidden` est retiré
        base     préfixe d'URL des sports (essais locaux) ; vide ou absent = déduit de l'adresse de commun.js
        entrees  () => [{ id, nom, picto, action(), pastille?, libelle? }] ; rappelée à chaque ouverture ; section absente si vide
                 pastille : true = point ; texte = petite pastille avec ce texte.  libelle : nom accessible, s'il doit en dire plus que `nom`
     Commun.ouvrirMenu()   Commun.fermerMenu()   Commun.menuOuvert()

   Page résiliente : le bouton ☰ est `hidden` dans le HTML, à côté d'un simple lien vers l'autre sport ; la page masque le lien seulement si menu() rend true.
   Fermeture du menu : voile, ✕, Échap, glissement vers la gauche, retour (bouton d'Android, navigateur).

   Retour (l'appli Android ne fait que history.back() tant que c'est possible, puis se ferme : tout ce qui est ouvert doit avoir son entrée d'historique) :
     var liberer = Commun.retour.garder(fermer)     à appeler au toucher qui ouvre un niveau (une entrée d'historique par niveau, adresse inchangée)
        retour : fermer() du niveau du DESSUS seulement ; la page ne reçoit pas ce popstate
        liberer() : à appeler quand le niveau est fermé autrement (✕, voile, Échap, glissement) ; l'entrée est retirée au tour suivant, sans effet visible,
                    ou réutilisée si un autre niveau s'ouvre aussitôt. Sans effet après un retour.
     Commun.retour.pret()     -> Promise : entrées libérées retirées (à attendre avant un history.pushState qui suit des fermetures)
     Commun.retour.reculer()  history.back() d'une entrée de la PAGE, entrées libérées en attente comprises (un seul à la fois)
   La page doit conserver l'état dans ses history.replaceState (history.replaceState(history.state, …)). Le menu et Commun.feuille s'en servent d'office.


   Composants (mêmes gestes et seuils que la page foot ; sans menu() préalable ; seules les feuilles touchent à l'historique, par Commun.retour). Un navigateur peut avoir gardé une
   ancienne version du socle en cache : tester `window.Commun && Commun.feuille`. feuille(), tirer() et message() ne font rien (null / false) si la feuille
   de style des composants n'est pas chargée : la page garde alors son affichage sans socle.

     var F = Commun.feuille({ cle, sport, etiquette, surFermer(raison), retour })     -> tiroir pleine hauteur, empilable (un nouvel objet à chaque appel) ; null sans CSS
        cle        libellé libre, recopié dans F.cle et data-cm-cle
        sport      id du registre : pose --cm-sport sur la feuille
        etiquette  nom accessible du dialogue (modifiable ensuite par F.el.setAttribute('aria-label', …))
        surFermer  appelée après CHAQUE fermeture ; raison : 'croix', 'voile', 'glisse', 'echap', 'retour', ou celle passée à fermer() ('page' par défaut)
        retour     true par défaut : la feuille a son entrée d'historique (retour la ferme) ; la page ne pousse RIEN pour elle. Pour une adresse partageable :
                   history.replaceState(history.state, '', adresse) après F.ouvrir(), et dans surFermer remettre l'adresse d'avant. false : historique à la page
        F.el       le dialogue (.cm-feuille)
        F.entete   en-tête libre, à gauche              F.corps    corps défilant
        F.actions  à droite, contient déjà la croix : AJOUTER avant elle (F.actions.prepend) sans remplacer le contenu ; boutons prêts : class="cm-action"
                   (44 px ; aria-pressed="true" remplit l'icône à la couleur du sport ; classe cm-tourne = icône en rotation)
        F.ouvrir()  (déjà ouverte : passe au premier plan)   F.fermer(raison)   F.ouverte()   F.enTete() (au premier plan)
        Glisser vers le bas depuis la poignée, l'en-tête, ou le corps en haut de course : ferme au-delà de 25 % de la hauteur ou sur un geste vif.
        Voile, ✕, Échap et retour ferment. Une feuille fermée quitte le DOM
        (ses éléments restent utilisables : F.ouvrir() la remet). Défilement de la page bloqué tant qu'une feuille est ouverte ; focus rendu à la fermeture.
     Commun.feuilles.dessus() -> F | null     .nombre()     .fermerDessus(raison) -> booléen

     Commun.glisserOnglets({ zone, onglets: () => [ids], courant: () => id, aller(id, sens) })  -> fonction d'arrêt
        zone : élément (écouteurs posés dessus : ils disparaissent avec lui) ou () => élément | null ; sens : 1 = onglet suivant, -1 = précédent
        Seuil 56 px et |dx| >= 1,5 |dy| ; pas de boucle ; ignoré sur [data-noswipe], un élément défilant en largeur et les champs de saisie.
     Commun.animerOnglet(el, sens)     arrivée du contenu depuis la droite (1) ou la gauche (-1) ; 0 : rien
     Commun.tirer({ peut: () => booléen, action: async () => {} })  -> booléen   tirage vers le bas en haut de page (70 px), indicateur rond ;
        jamais avec le menu ou une feuille ouverts. Un nouvel appel remplace peut / action.
     Commun.message(texte)  -> booléen      message bref au-dessus de la barre du bas (hauteur lue dans --bnav-h, 58 px par défaut)
     var fav = Commun.favoris(cleStockage, { max })     un même objet par clé
        fav.liste() -> copies, dans l'ordre     fav.a(id)     fav.retirer(id)     fav.deplacer(id, -1|1)     -> booléens
        fav.bascule(entree) -> true si favori après l'appel (entree = { id, … } ; false aussi quand `max` est atteint : rien n'est ajouté)
        fav.surChangement(fn) -> fonction d'arrêt ; fn(liste) après chaque changement, y compris depuis un autre onglet du navigateur
        Stockage illisible ou corrompu = liste vide, jamais d'exception ; stockage refusé = liste gardée en mémoire le temps de la page. */
(function () {
  'use strict';
  if (window.Commun) return;

  var SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">';
  var SPORTS = [
    { id: 'foot', nom: 'Football', url: '/coupes-europe/', couleur: '#38bdf8',
      picto: SVG + '<circle cx="12" cy="12" r="9"/><path d="M12 7.6l3.5 2.5-1.3 4.1H9.8l-1.3-4.1z"/><path d="M12 3v4.6M15.5 10.1l4.4-1.4M14.2 14.2l2.7 3.7M9.8 14.2l-2.7 3.7M8.5 10.1L4.1 8.7"/></svg>' },
    { id: 'velo', nom: 'Cyclisme', url: '/courses-cyclistes/', couleur: '#ffd21f',
      picto: SVG + '<circle cx="5" cy="16" r="4"/><circle cx="19" cy="16" r="4"/><path d="M5 16l4-7h6l-3.5 7zM15 9l4 7M15 9l-1-3h2.5M9 9L8 6.5M6.5 6.5h3"/></svg>' }
  ];
  var BURGER = SVG + '<path d="M4 7h16M4 12h16M4 17h16"/></svg>';

  // Préfixe des sports, d'après l'adresse de ce script : tout ce qui précède « /coupes-europe/commun/v1/ » (servi ailleurs : adresses à la racine)
  var src = (document.currentScript && document.currentScript.src) || '';
  var m = /^(.*?)\/coupes-europe\/commun\/v1\/commun\.js(?:[?#].*)?$/.exec(src);
  var BASE_AUTO = m ? m[1] : '';

  var cfg = null, racine = null, tiroir = null, ouvert = false, garde = null, minuteur = 0;
  var reduit = function () { return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches; };
  var el = function (balise, classe, texte) {
    var e = document.createElement(balise);
    if (classe) e.className = classe;
    if (texte != null) e.textContent = texte;
    return e;
  };
  var adresse = function (s) { return String((cfg && cfg.base) || BASE_AUTO).replace(/\/+$/, '') + s.url; };

  // ===== RETOUR : une entrée d'historique par niveau ouvert (menu, feuilles) =====
  // Entrée de garde : { …état de la page, cmGarde: profondeur, cmId, cmSousUrl } ; l'entrée quittée reçoit cmSous: profondeur. Un popstate sur une entrée sans
  // marque est à la page. `ids` = gardes valides de l'historique (une entrée périmée est sautée).
  var niveaux = [], ids = [], enVol = null, attentes = [], suite = 0, sansHash = false;
  var etatDe = function () { return window.history.state && typeof window.history.state === 'object' ? window.history.state : {}; };
  var copieEtat = function () { var c = {}, e = etatDe(); for (var k in e) if (!/^cm(Garde|Id|Sous|SousUrl)$/.test(k)) c[k] = e[k]; return c; };
  var profondeur = function () { var e = etatDe(); return e.cmGarde && ids[e.cmGarde - 1] === e.cmId ? e.cmGarde : 0; };
  function poser(d) {
    if (profondeur() >= d) return;   // entrée libérée juste avant : réutilisée
    try {
      var sous = copieEtat(), e = etatDe(), url = window.location.href;
      if (e.cmGarde) { sous.cmGarde = e.cmGarde; sous.cmId = e.cmId; sous.cmSousUrl = e.cmSousUrl; }
      sous.cmSous = d - 1;
      window.history.replaceState(sous, '', url);
      var g = copieEtat();
      g.cmGarde = d; g.cmId = Date.now() + '-' + (++suite); g.cmSousUrl = url;
      window.history.pushState(g, '', url);
      ids[d - 1] = g.cmId; ids.length = d;
    } catch (err) { if (window.console) console.warn('[retour]', err); }
  }
  function aller(n, pourPage) {   // traversée provoquée par le socle
    enVol = { page: pourPage, url: window.location.href, minuteur: setTimeout(function () { atterrir(); }, 1000) };
    window.history.go(n);
  }
  function atterrir() {
    var v = enVol;
    if (!v) return;
    enVol = null; clearTimeout(v.minuteur);
    if (!v.page) {
      // l'adresse affichée avant le retrait de l'entrée reste (filtres posés par la page pendant que le niveau était ouvert)
      if (window.location.href !== v.url) { try { window.history.replaceState(window.history.state, '', v.url); } catch (err) { /* aperçu hors page */ } }
      for (var d = profondeur() + 1; d <= niveaux.length; d++) poser(d);   // niveaux ouverts pendant la traversée
    }
    synchroniser();
  }
  function synchroniser() {
    if (enVol) return;
    var trop = profondeur() - niveaux.length;
    if (trop > 0) { aller(-trop, false); return; }
    attentes.splice(0).forEach(function (ok) { ok(); });
  }
  function garder(fermer) {
    var n = { fermer: fermer };
    niveaux.push(n);
    if (!enVol) poser(niveaux.length);
    var libere = function (sansHistorique) {
      var i = niveaux.indexOf(n);
      if (i < 0) return;
      niveaux.splice(i, 1);
      if (sansHistorique !== true) setTimeout(synchroniser, 0);
    };
    return libere;
  }
  function jusqua(k) {   // retour de l'utilisateur : ferme les niveaux au-dessus de k
    ids.length = Math.min(ids.length, k);
    while (niveaux.length > k) {
      var n = niveaux.pop();
      try { n.fermer(); } catch (err) { if (window.console) console.warn('[retour]', err); }
    }
  }
  var avaler = function (e) {
    e.stopImmediatePropagation();
    sansHash = true; setTimeout(function () { sansHash = false; }, 50);   // même traversée : hashchange éventuel
  };
  window.addEventListener('popstate', function (e) {
    if (enVol) { var page = enVol.page; if (!page) avaler(e); atterrir(); return; }
    var s = etatDe();
    if (s.cmGarde) {
      if (ids[s.cmGarde - 1] !== s.cmId || s.cmGarde > niveaux.length) { avaler(e); window.history.go(-1); return; }   // entrée périmée (retour avant, autre page)
      if (s.cmGarde < niveaux.length) { avaler(e); jusqua(s.cmGarde); }
    } else if (typeof s.cmSous === 'number' && s.cmSous < niveaux.length) { avaler(e); jusqua(s.cmSous); }
  }, true);
  window.addEventListener('hashchange', function (e) { if (sansHash) e.stopImmediatePropagation(); }, true);
  var retour = {
    garder: garder,
    pret: function () { return new Promise(function (ok) { attentes.push(ok); synchroniser(); }); },
    reculer: function () {
      if (enVol) return;
      aller(-(Math.max(0, profondeur() - niveaux.length) + 1), true);
    },
    // Quitter la page depuis un niveau : la nouvelle page remplace l'entrée de garde, « retour » ramène celle-ci telle qu'elle était
    partir: function (url) { if (profondeur()) window.location.replace(url); else window.location.href = url; }
  };
  // Page rechargée sur une entrée de garde : même adresse dessous = on la retire ; sinon l'entrée redevient ordinaire
  (function () {
    var s = etatDe();
    if (!s.cmGarde) return;
    if (s.cmSousUrl === window.location.href) aller(-1, false);
    else { try { window.history.replaceState(copieEtat(), '', window.location.href); } catch (err) { /* aperçu hors page */ } }
  })();

  // Une ligne du tiroir (sport : lien ; entrée de la page : bouton). `picto` est du SVG écrit par le code, jamais une donnée.
  function ligne(balise, picto, nom) {
    var l = el(balise, 'cm-ligne'), p = el('span', 'cm-picto');
    p.setAttribute('aria-hidden', 'true'); p.innerHTML = picto || '';
    l.appendChild(p); l.appendChild(el('span', 'cm-libelle', nom));
    return l;
  }

  function remplir() {
    tiroir.textContent = '';
    var tete = el('div', 'cm-tete'), x = el('button', 'cm-x', '✕');
    tete.appendChild(el('span', 'cm-nom', 'OmniScore'));
    x.type = 'button'; x.setAttribute('aria-label', 'Fermer le menu'); x.addEventListener('click', function () { fermerMenu(); });
    tete.appendChild(x); tiroir.appendChild(tete);

    var nav = el('nav', 'cm-liste'); nav.setAttribute('aria-label', 'Sports');
    SPORTS.forEach(function (s) {
      var a = ligne('a', s.picto, s.nom), ici = s.id === cfg.sport;
      a.href = adresse(s); a.setAttribute('data-cm-sport', s.id); a.style.setProperty('--cm-sport', s.couleur);
      if (ici) a.setAttribute('aria-current', 'page');
      a.addEventListener('click', function (e) {
        e.preventDefault();
        if (ici) { fermerMenu(); return; }
        fermerMenu(true);
        retour.partir(adresse(s));
      });
      nav.appendChild(a);
    });
    tiroir.appendChild(nav);

    var entrees = [];
    try { entrees = ((cfg.entrees && cfg.entrees()) || []).filter(Boolean); } catch (e) { if (window.console) console.warn('[menu]', e); }
    if (!entrees.length) return;
    tiroir.appendChild(el('hr', 'cm-filet'));
    var liste = el('div', 'cm-liste');
    entrees.forEach(function (en) {
      var b = ligne('button', en.picto, en.nom);
      b.type = 'button'; b.setAttribute('data-cm-id', en.id);
      if (en.libelle) b.setAttribute('aria-label', en.libelle);
      if (en.pastille) {
        var texte = typeof en.pastille === 'string' || typeof en.pastille === 'number';
        var p = el('span', 'cm-pastille' + (texte ? ' cm-texte' : ''), texte ? String(en.pastille) : null);
        p.setAttribute('aria-hidden', 'true'); b.appendChild(p);
      }
      // Fermer d'abord (le focus revient sur ☰) : ce que l'action ouvre rendra le focus au bon endroit
      b.addEventListener('click', function () { fermerMenu(); if (en.action) en.action(); });
      liste.appendChild(b);
    });
    tiroir.appendChild(liste);
  }

  // Glissement vers la gauche (tiroir ou voile) : le tiroir suit le doigt, se ferme au-delà d'un quart de sa largeur ou sur un geste vif
  function glissement() {
    var g = null;
    racine.addEventListener('touchstart', function (e) {
      g = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now(), actif: false, dx: 0 } : null;
    }, { passive: true });
    racine.addEventListener('touchmove', function (e) {
      if (!g) return;
      var dx = e.touches[0].clientX - g.x, dy = e.touches[0].clientY - g.y;
      if (!g.actif) {
        if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { g = null; return; }
        if (!(dx < -10 && Math.abs(dx) > 1.2 * Math.abs(dy))) return;
        g.actif = true; racine.classList.add('cm-glisse');
      }
      if (e.cancelable) e.preventDefault();
      g.dx = Math.min(0, dx);
      tiroir.style.transform = 'translateX(' + g.dx + 'px)';
      racine.firstChild.style.opacity = String(Math.max(0, 1 + g.dx / tiroir.offsetWidth));
    }, { passive: false });
    var fin = function (e) {
      var s = g; g = null;
      if (!s || !s.actif) return;
      var vif = -s.dx > 30 && -s.dx / Math.max(1, Date.now() - s.t) > 0.5;
      lacher();
      if (e.type === 'touchend' && (-s.dx > tiroir.offsetWidth / 4 || vif)) fermerMenu();
    };
    racine.addEventListener('touchend', fin, { passive: true });
    racine.addEventListener('touchcancel', fin, { passive: true });
  }
  function lacher() {
    racine.classList.remove('cm-glisse'); tiroir.style.transform = ''; racine.firstChild.style.opacity = '';
  }

  function construire() {
    racine = el('div', 'cm-racine'); racine.hidden = true;
    var voile = el('div', 'cm-voile');
    voile.addEventListener('click', function () { fermerMenu(); });
    tiroir = el('div', 'cm-tiroir'); tiroir.id = 'cm-tiroir'; tiroir.tabIndex = -1;
    tiroir.setAttribute('role', 'dialog'); tiroir.setAttribute('aria-modal', 'true'); tiroir.setAttribute('aria-label', 'Menu');
    racine.appendChild(voile); racine.appendChild(tiroir);
    glissement();
    // Les gestes et les touchers faits dans le menu ne concernent pas la page (tirage vers le bas, balayages, fermetures « à côté »)
    ['touchstart', 'touchmove', 'touchend', 'touchcancel', 'click'].forEach(function (t) {
      racine.addEventListener(t, function (e) { e.stopPropagation(); }, { passive: true });
    });
    document.body.appendChild(racine);
  }

  function ouvrirMenu() {
    if (!cfg || ouvert) return;
    ouvert = true; clearTimeout(minuteur);
    remplir(); lacher();
    racine.hidden = false;
    void racine.offsetWidth;                       // état fermé appliqué avant la transition
    racine.classList.add('cm-vu');
    document.documentElement.classList.add('cm-bloque');
    cfg.bouton.setAttribute('aria-expanded', 'true');
    tiroir.scrollTop = 0; tiroir.focus({ preventScroll: true });
    garde = garder(function () { fermerMenu(); });
  }

  function fermerMenu(sansHistorique) {
    if (!ouvert) return;
    ouvert = false;
    if (garde) { garde(sansHistorique === true); garde = null; }
    racine.classList.remove('cm-vu'); lacher();
    document.documentElement.classList.remove('cm-bloque');
    cfg.bouton.setAttribute('aria-expanded', 'false');
    var a = document.activeElement, dessous = sommet();
    if (!a || a === document.body || racine.contains(a)) (dessous ? dessous.F.el : cfg.bouton).focus({ preventScroll: true });
    minuteur = setTimeout(function () { if (!ouvert) racine.hidden = true; }, reduit() ? 0 : 220);
  }

  // Clavier : écouté sur window en capture, donc avant la page (Échap ne ferme QUE le menu, Tab reste dedans)
  window.addEventListener('keydown', function (e) {
    if (!ouvert) return;
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fermerMenu(); return; }
    if (e.key !== 'Tab') return;
    e.preventDefault(); e.stopPropagation();
    var f = Array.prototype.slice.call(tiroir.querySelectorAll('a[href], button:not([disabled])'));
    var i = f.indexOf(document.activeElement);
    if (f.length) f[i < 0 ? (e.shiftKey ? f.length - 1 : 0) : (i + (e.shiftKey ? f.length - 1 : 1)) % f.length].focus();
  }, true);
  // Un changement de page (retour arrière, lien ouvert par ailleurs, page restaurée) referme le menu
  ['popstate', 'hashchange'].forEach(function (t) { window.addEventListener(t, function () { fermerMenu(); }); });
  // Page quittée ou restaurée : jamais de traversée de l'historique à ce moment (l'entrée restée derrière sera sautée)
  ['pageshow', 'pagehide'].forEach(function (t) { window.addEventListener(t, function () { fermerMenu(true); }); });

  function menu(options) {
    var o = options || {}, b = o.bouton;
    if (cfg || !b || !document.body) return false;
    // Feuille de style absente (404, panne) : pas de tiroir illisible, la page garde son lien de secours
    if (!window.getComputedStyle(document.documentElement).getPropertyValue('--cm-version').trim()) return false;
    cfg = { sport: o.sport, bouton: b, base: o.base || '', entrees: o.entrees };
    construire();
    b.classList.add('cm-bouton');
    if (!b.firstElementChild && !b.textContent.trim()) b.innerHTML = BURGER;
    if (!b.getAttribute('aria-label')) b.setAttribute('aria-label', 'Menu');
    b.setAttribute('aria-haspopup', 'dialog'); b.setAttribute('aria-expanded', 'false'); b.setAttribute('aria-controls', 'cm-tiroir');
    b.addEventListener('click', function () { ouvrirMenu(); });
    b.hidden = false;
    return true;
  }

  // ===== COMPOSANTS (portage de la page foot : attachSheetDrag, bringToFront / closeTopSheet, attachTabSwipe / slideIn, tirage, toast, favoris) =====
  var variable = function (nom) { return window.getComputedStyle(document.documentElement).getPropertyValue(nom).trim(); };
  var habille = function () { return !!document.body && !!variable('--cm-composants'); };   // feuille de style des composants réellement chargée
  var couleurDe = function (id) { for (var i = 0; i < SPORTS.length; i++) if (SPORTS[i].id === id) return SPORTS[i].couleur; return ''; };
  var SAISIE = 'input, textarea, select, [contenteditable]:not([contenteditable="false"])';
  var FOCALISABLES = 'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';

  // ---------- Feuilles empilables ----------
  var pile = [], zHaut = 1000, hauteurSuivie = false;   // du fond vers le premier plan ; le menu (200000) reste au-dessus
  function sommet() { return pile.length ? pile[pile.length - 1] : null; }
  // Autant de gardes de retour que de feuilles qui en veulent ; « retour » ferme la plus haute d'entre elles (l'ordre peut avoir changé par ouvrir())
  var gardesFeuilles = [];
  function alignerGardes() {
    var n = pile.filter(function (x) { return x.retour; }).length;
    var ajouter = function () {
      var g = {};
      g.liberer = garder(function () {
        gardesFeuilles.splice(gardesFeuilles.indexOf(g), 1);
        for (var i = pile.length - 1; i >= 0; i--) if (pile[i].retour) { pile[i].F.fermer('retour'); return; }
      });
      gardesFeuilles.push(g);
    };
    while (gardesFeuilles.length < n) ajouter();
    while (gardesFeuilles.length > n) gardesFeuilles.pop().liberer();
  }
  function suivreHauteur() {   // hauteur réellement visible (barre d'adresse mobile, clavier)
    if (hauteurSuivie) return;
    hauteurSuivie = true;
    var poser = function () {
      var h = (window.visualViewport && window.visualViewport.height) || window.innerHeight;
      if (h) document.documentElement.style.setProperty('--cm-app-h', Math.round(h) + 'px');
    };
    poser();
    window.addEventListener('resize', poser);
    if (window.visualViewport) window.visualViewport.addEventListener('resize', poser);
  }
  var visible = function (e) { return !!e && e.isConnected && e.getClientRects().length > 0; };

  function glisserFeuille(sheet, scroller, fermer) {
    var st = null, jeton = 0;
    var rendre = function () {   // abandon d'un glissement en cours (second doigt)
      if (st && st.drag) { scroller.style.overflowY = ''; scroller.scrollTop = st.top; sheet.style.transform = ''; }
      st = null;
    };
    sheet.addEventListener('touchstart', function (e) {
      rendre();
      if (e.touches.length !== 1 || !(e.target instanceof Element)) return;
      var head = !!e.target.closest('.cm-poignee, .cm-feuille-tete');
      if (!head && !(scroller.contains(e.target) && scroller.scrollTop <= 0)) return;
      st = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now(), head: head, drag: false, dy: 0, top: scroller.scrollTop };
      jeton++;
      sheet.classList.remove('cm-pose');
    }, { passive: true });
    sheet.addEventListener('touchmove', function (e) {
      if (!st) return;
      var dx = e.touches[0].clientX - st.x, dy = e.touches[0].clientY - st.y;
      if (!st.drag) {
        if (!(dy > 8 && dy > 1.5 * Math.abs(dx))) { if (Math.abs(dx) > 12 || dy < -8) st = null; return; }
        if (!st.head && scroller.scrollTop > 0) { st = null; return; }
        st.drag = true;
        scroller.style.overflowY = 'hidden';   // le glissement de feuille possède tout le reste du geste
      }
      if (e.cancelable) e.preventDefault();
      scroller.scrollTop = st.top;
      st.dy = Math.max(0, dy);
      sheet.style.transform = 'translateY(' + st.dy + 'px)';
    }, { passive: false });
    var fin = function () {
      if (!st) return;
      var s = st; st = null;
      if (!s.drag) return;
      scroller.style.overflowY = '';
      scroller.scrollTop = s.top;
      var v = s.dy / Math.max(1, Date.now() - s.t);
      var clore = s.dy > sheet.offsetHeight * 0.25 || (v > 0.4 && s.dy > 30);
      var finir = function () { sheet.classList.remove('cm-pose'); sheet.style.transform = ''; };
      if (reduit()) { finir(); if (clore) fermer(); return; }
      sheet.classList.add('cm-pose');
      sheet.style.transform = clore ? 'translateY(100%)' : 'translateY(0)';
      var j = ++jeton;
      setTimeout(function () { if (j !== jeton) return; if (clore) fermer(); finir(); }, 230);
    };
    sheet.addEventListener('touchend', fin, { passive: true });
    sheet.addEventListener('touchcancel', fin, { passive: true });
    return function () { jeton++; st = null; sheet.classList.remove('cm-pose'); sheet.style.transform = ''; scroller.style.overflowY = ''; };
  }

  function feuille(options) {
    var o = options || {};
    if (!habille()) return null;
    var fond = el('div', 'cm-fond'), boite = el('div', 'cm-feuille'), poignee = el('div', 'cm-poignee'), tete = el('div', 'cm-feuille-tete'),
      entete = el('div', 'cm-entete'), actions = el('div', 'cm-actions'), corps = el('div', 'cm-corps'), x = el('button', 'cm-action cm-croix', '✕');
    boite.tabIndex = -1; boite.setAttribute('role', 'dialog'); boite.setAttribute('aria-modal', 'true'); boite.setAttribute('aria-label', o.etiquette || 'Détail');
    if (o.cle != null) boite.setAttribute('data-cm-cle', o.cle);
    var couleur = couleurDe(o.sport);
    if (couleur) boite.style.setProperty('--cm-sport', couleur);
    x.type = 'button'; x.setAttribute('aria-label', 'Fermer');
    actions.appendChild(x); tete.appendChild(entete); tete.appendChild(actions);
    boite.appendChild(poignee); boite.appendChild(tete); boite.appendChild(corps); fond.appendChild(boite);

    var entree = { F: null, fond: fond, ouvreur: null, retour: o.retour !== false };
    var lacherGeste = null;
    var F = {
      cle: o.cle, el: boite, entete: entete, actions: actions, corps: corps,
      ouvrir: function () {
        var i = pile.indexOf(entree);
        if (i >= 0 && i === pile.length - 1) return F;
        if (i >= 0) pile.splice(i, 1);
        else {
          var a = document.activeElement;
          entree.ouvreur = a && a !== document.body && !boite.contains(a) ? a : null;
          suivreHauteur();
          document.body.appendChild(fond);
        }
        pile.push(entree);
        fond.style.zIndex = String(++zHaut);
        document.documentElement.classList.add('cm-feuilles-bloque');
        alignerGardes();
        boite.focus({ preventScroll: true });
        return F;
      },
      fermer: function (raison) {
        var i = pile.indexOf(entree);
        if (i < 0) return;
        var dessus = i === pile.length - 1, ouvreur = entree.ouvreur;
        pile.splice(i, 1);
        // une feuille restée au-dessus, ouverte depuis celle-ci, héritera de son déclencheur
        pile.forEach(function (autre) { if (autre.ouvreur && boite.contains(autre.ouvreur)) autre.ouvreur = ouvreur; });
        lacherGeste();
        var avaitFocus = boite.contains(document.activeElement);
        fond.remove();
        if (!pile.length) document.documentElement.classList.remove('cm-feuilles-bloque');
        alignerGardes();
        if ((dessus || avaitFocus) && !ouvert) {
          var haut = sommet();
          if (visible(ouvreur) && (!haut || haut.F.el.contains(ouvreur))) ouvreur.focus({ preventScroll: true });
          else if (haut) haut.F.el.focus({ preventScroll: true });
        }
        if (o.surFermer) o.surFermer(typeof raison === 'string' ? raison : 'page');
      },
      ouverte: function () { return pile.indexOf(entree) >= 0; },
      enTete: function () { return sommet() === entree; }
    };
    entree.F = F;
    lacherGeste = glisserFeuille(boite, corps, function () { F.fermer('glisse'); });
    x.addEventListener('click', function () { F.fermer('croix'); });
    fond.addEventListener('click', function (e) { if (e.target === fond) F.fermer('voile'); });
    return F;
  }

  var feuilles = {
    dessus: function () { var h = sommet(); return h ? h.F : null; },
    nombre: function () { return pile.length; },
    fermerDessus: function (raison) { var h = sommet(); if (!h) return false; h.F.fermer(raison); return true; }
  };

  // Clavier des feuilles : sur document (le menu écoute sur window en capture et arrête la propagation tant qu'il est ouvert)
  document.addEventListener('keydown', function (e) {
    var h = sommet();
    if (!h || e.defaultPrevented) return;
    if (e.key === 'Escape') { e.preventDefault(); h.F.fermer('echap'); return; }
    if (e.key !== 'Tab') return;
    var boite = h.F.el;
    var f = Array.prototype.slice.call(boite.querySelectorAll(FOCALISABLES)).filter(function (c) {
      return !c.closest('[hidden]') && c.getClientRects().length && window.getComputedStyle(c).visibility !== 'hidden';
    });
    if (!f.length) { e.preventDefault(); return; }
    var a = document.activeElement;
    if (!boite.contains(a)) { e.preventDefault(); f[e.shiftKey ? f.length - 1 : 0].focus(); }
    else if (e.shiftKey && (a === f[0] || a === boite)) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && a === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });

  // ---------- Onglets glissants ----------
  function glisserOnglets(options) {
    var o = options || {}, parFonction = typeof o.zone === 'function';
    var cible = parFonction ? document : o.zone, sx = 0, sy = 0, zone = null;
    if (!cible) return function () {};
    var defileEnX = function (n, borne) {
      for (; n && n !== borne; n = n.parentElement) {
        if (n.hasAttribute('data-noswipe')) return true;
        if (n.scrollWidth > n.clientWidth + 1 && /(auto|scroll)/.test(window.getComputedStyle(n).overflowX)) return true;
      }
      return false;
    };
    var debut = function (e) {
      var z = parFonction ? o.zone() : o.zone, t = e.target;
      zone = null;
      if (!z || e.touches.length !== 1 || !(t instanceof Element) || !z.contains(t) || t.closest(SAISIE) || defileEnX(t, z.parentElement)) return;
      zone = z; sx = e.touches[0].clientX; sy = e.touches[0].clientY;
    };
    var annule = function () { zone = null; };
    var fin = function (e) {
      if (!zone) return;
      zone = null;
      var t = e.changedTouches[0], dx = t.clientX - sx, dy = t.clientY - sy;
      if (Math.abs(dx) < 56 || Math.abs(dx) < 1.5 * Math.abs(dy)) return;
      var liste = o.onglets(), i = liste.indexOf(o.courant()), j = i + (dx < 0 ? 1 : -1);
      if (i < 0 || j < 0 || j >= liste.length) return;
      o.aller(liste[j], dx < 0 ? 1 : -1);
    };
    var passif = { passive: true };
    cible.addEventListener('touchstart', debut, passif);
    cible.addEventListener('touchcancel', annule, passif);
    cible.addEventListener('touchend', fin, passif);
    return function () {
      cible.removeEventListener('touchstart', debut, passif);
      cible.removeEventListener('touchcancel', annule, passif);
      cible.removeEventListener('touchend', fin, passif);
    };
  }
  function animerOnglet(n, sens) {
    if (!n) return;
    n.classList.remove('cm-entre-d', 'cm-entre-g');
    if (!sens) return;
    void n.offsetWidth;
    n.classList.add(sens > 0 ? 'cm-entre-d' : 'cm-entre-g');
  }

  // ---------- Tirage vers le bas d'une page principale ----------
  var TIRAGE_PX = 70, tirage = null;
  var ACTU = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M20 12a8 8 0 1 1-2.6-5.9"/><path d="M20 4v5h-5"/></svg>';
  function tirer(options) {
    if (!habille()) return false;
    if (tirage) { tirage.o = options || {}; return true; }
    tirage = { o: options || {} };
    var rond = el('div', 'cm-ptr'); rond.setAttribute('aria-hidden', 'true'); rond.innerHTML = ACTU;
    if (cfg && couleurDe(cfg.sport)) rond.style.setProperty('--cm-sport', couleurDe(cfg.sport));
    document.body.appendChild(rond);
    document.documentElement.classList.add('cm-tirage');
    var ico = rond.firstElementChild, st = null, occupe = false;
    var poser = function (dy) {
      var p = Math.min(dy * 0.65, 92);
      rond.classList.remove('cm-retour'); rond.style.opacity = String(Math.min(1, p / 40)); rond.style.transform = 'translateY(' + (p - 52) + 'px)';
      ico.style.transform = reduit() ? '' : 'rotate(' + (dy * 3) + 'deg)';
      rond.classList.toggle('cm-arme', dy >= TIRAGE_PX);
    };
    var ranger = function () {
      rond.classList.add('cm-retour'); rond.classList.remove('cm-arme', 'cm-tourne'); rond.style.opacity = '0'; rond.style.transform = 'translateY(-64px)'; ico.style.transform = '';
    };
    var permis = function (cible) {
      if (occupe || !(cible instanceof Element) || window.scrollY > 1 || ouvert || pile.length || document.body.style.overflow === 'hidden') return false;
      if (cible.closest(SAISIE + ', [data-noswipe], #bnav, .bnav, #info-pop')) return false;
      for (var n = cible; n && n !== document.body && n !== document.documentElement; n = n.parentElement) {
        var y = window.getComputedStyle(n).overflowY;
        if ((y === 'auto' || y === 'scroll') && n.scrollHeight > n.clientHeight + 1 && n.scrollTop > 0) return false;
      }
      return !tirage.o.peut || !!tirage.o.peut();
    };
    document.addEventListener('touchstart', function (e) {
      st = null;
      if (e.touches.length !== 1 || !permis(e.target)) return;
      st = { x: e.touches[0].clientX, y: e.touches[0].clientY, actif: false, dy: 0, dx: 0 };
    }, { passive: true });
    document.addEventListener('touchmove', function (e) {
      if (!st) return;
      var dx = e.touches[0].clientX - st.x, dy = e.touches[0].clientY - st.y;
      if (!st.actif) {
        if (!(dy > 8 && dy > 1.5 * Math.abs(dx))) { if (Math.abs(dx) > 12 || dy < -8) st = null; return; }
        if (window.scrollY > 1 || e.touches.length !== 1) { st = null; return; }
        st.actif = true;
        ico.style.transform = ''; rond.classList.remove('cm-tourne');
      }
      if (e.cancelable) e.preventDefault();
      st.dy = Math.max(0, dy); st.dx = dx;
      poser(st.dy);
    }, { passive: false });
    var fin = function (e) {
      if (!st) return;
      var s = st; st = null;
      if (!s.actif) return;
      if (!(e.type === 'touchend' && s.dy >= TIRAGE_PX && s.dy > Math.abs(s.dx))) { ranger(); return; }
      occupe = true;
      rond.classList.remove('cm-arme', 'cm-retour'); rond.classList.add('cm-tourne'); rond.style.opacity = '1'; rond.style.transform = 'translateY(0)'; ico.style.transform = '';
      new Promise(function (ok) { ok(tirage.o.action && tirage.o.action()); })
        .catch(function (err) { if (window.console) console.warn('[tirage]', err); })
        .then(function () { occupe = false; ranger(); });
    };
    document.addEventListener('touchend', fin, { passive: true });
    document.addEventListener('touchcancel', fin, { passive: true });
    return true;
  }

  // ---------- Message bref ----------
  var bulle = null, bulleMinuteur = 0;
  function message(texte) {
    if (!habille()) return false;
    if (!bulle) { bulle = el('div', 'cm-message'); bulle.setAttribute('role', 'status'); document.body.appendChild(bulle); }
    bulle.textContent = String(texte); bulle.hidden = false;
    clearTimeout(bulleMinuteur); bulleMinuteur = setTimeout(function () { bulle.hidden = true; }, 2800);
    return true;
  }

  // ---------- Favoris ----------
  var carnets = {};
  function favoris(cle, options) {
    var max = options && options.max > 0 ? options.max : 0;
    if (Object.prototype.hasOwnProperty.call(carnets, cle)) { if (max) carnets[cle].max = max; return carnets[cle].api; }
    var memoire = [], sansStockage = false, ecouteurs = [], carnet = carnets[cle] = { max: max };
    var nettoyer = function (v) {
      var vus = {};
      return (Array.isArray(v) ? v : []).filter(function (x) {
        if (!x || typeof x !== 'object' || Array.isArray(x) || !(typeof x.id === 'string' ? x.id : typeof x.id === 'number')) return false;
        var k = '$' + x.id;
        if (vus[k]) return false;
        vus[k] = true;
        return true;
      });
    };
    var copie = function (v) { return JSON.parse(JSON.stringify(v)); };
    var lire = function () {
      if (sansStockage) return copie(memoire);
      var brut;
      try { brut = window.localStorage.getItem(cle); } catch (e) { return copie(memoire); }
      try { return nettoyer(JSON.parse(brut)); } catch (e) { return []; }
    };
    var prevenir = function () {
      ecouteurs.slice().forEach(function (fn) { try { fn(lire()); } catch (e) { if (window.console) console.warn('[favoris]', e); } });
    };
    var ecrire = function (l) {
      memoire = copie(l);
      try { window.localStorage.setItem(cle, JSON.stringify(l)); sansStockage = false; } catch (e) { sansStockage = true; }
      prevenir();
    };
    var rang = function (l, id) { for (var i = 0; i < l.length; i++) if (String(l[i].id) === String(id)) return i; return -1; };
    window.addEventListener('storage', function (e) { if (e.key === cle || e.key === null) prevenir(); });
    carnet.api = {
      liste: lire,
      a: function (id) { return rang(lire(), id) >= 0; },
      bascule: function (entree) {
        var l = lire(), i = entree ? rang(l, entree.id) : -1;
        if (i >= 0) { l.splice(i, 1); ecrire(l); return false; }
        var neuve;
        try { neuve = nettoyer([copie(entree)]); } catch (e) { return false; }
        if (!neuve.length || (carnet.max && l.length >= carnet.max)) return false;
        ecrire(l.concat(neuve));
        return true;
      },
      deplacer: function (id, sens) {
        var l = lire(), i = rang(l, id), j = i + sens;
        if (i < 0 || (sens !== 1 && sens !== -1) || j < 0 || j >= l.length) return false;
        var t = l[i]; l[i] = l[j]; l[j] = t;
        ecrire(l);
        return true;
      },
      retirer: function (id) {
        var l = lire(), i = rang(l, id);
        if (i < 0) return false;
        l.splice(i, 1); ecrire(l);
        return true;
      },
      surChangement: function (fn) {
        ecouteurs.push(fn);
        return function () { var i = ecouteurs.indexOf(fn); if (i >= 0) ecouteurs.splice(i, 1); };
      }
    };
    return carnet.api;
  }

  window.Commun = { SPORTS: SPORTS, menu: menu, ouvrirMenu: ouvrirMenu, fermerMenu: function () { fermerMenu(); }, menuOuvert: function () { return ouvert; }, retour: retour,
    feuille: feuille, feuilles: feuilles, glisserOnglets: glisserOnglets, animerOnglet: animerOnglet, tirer: tirer, message: message, favoris: favoris };
})();
