/* Socle commun multi-sport OmniScore, v1 : registre des sports et menu latéral. Script classique, aucune dépendance, expose window.Commun.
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
   La page doit conserver l'état dans ses history.replaceState (history.replaceState(history.state, …)). Le menu s'en sert d'office. */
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
    var a = document.activeElement;
    if (!a || a === document.body || racine.contains(a)) cfg.bouton.focus({ preventScroll: true });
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

  window.Commun = { SPORTS: SPORTS, menu: menu, ouvrirMenu: ouvrirMenu, fermerMenu: function () { fermerMenu(); }, menuOuvert: function () { return ouvert; }, retour: retour };
})();
