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
   Le menu n'écrit jamais dans l'historique. Fermeture : voile, ✕, Échap, glissement vers la gauche, touche retour d'Android si CloseWatcher existe. */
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
        fermerMenu();
        if (!ici) window.location.href = adresse(s);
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
    // Touche retour d'Android : CloseWatcher quand il existe ; sinon rien (l'historique n'est jamais touché)
    if (window.CloseWatcher) {
      try { garde = new window.CloseWatcher(); garde.onclose = function () { garde = null; fermerMenu(); }; } catch (e) { garde = null; }
    }
  }

  function fermerMenu() {
    if (!ouvert) return;
    ouvert = false;
    if (garde) { var g = garde; garde = null; g.onclose = null; g.destroy(); }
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
  ['popstate', 'hashchange', 'pageshow', 'pagehide'].forEach(function (t) { window.addEventListener(t, function () { fermerMenu(); }); });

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

  window.Commun = { SPORTS: SPORTS, menu: menu, ouvrirMenu: ouvrirMenu, fermerMenu: fermerMenu, menuOuvert: function () { return ouvert; } };
})();
