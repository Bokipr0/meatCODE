/* Last updated: 2026-12-10 10:25 UTC · Claude (Opus 5.5) · a page the server already sent in its final look (html[data-mc-flags="server"]) is followed as sent: no second request, and a failed request can no longer switch the new look off · prev 2026-12-03 UTC · Claude (Fable 5.2, UI agent) · NEW: switches the refreshed look (app/assets/ui-refresh.css) on or off from the Release Center flag `ui_refresh`. Presentation only: it never changes what a control does. */
/* How it decides:
   - Page sent by the MeatCODE server (html[data-mc-flags="server"], 2026-12-10): the server already wrote the
     switch state into the page (classes, fonts), so the first paint is the final look. This script only adds
     what cannot be in the HTML (aria-current on the active navigation item) and asks nothing.
   - Otherwise (a copy served some other way), as before:
   - Platform page (app/meatcode_mockup.html) and module pages opened on their own: ask GET /api/flags and set
     body.ff-ui_refresh (the same class the platform's own flag pass adds) plus html.mc-ui-refresh.
   - Module pages embedded in the platform (Science, Ecosystem, Graph Oracle iframes; they do not read flags
     themselves): start from the platform page's state (same origin), then confirm with GET /api/flags.
   When on, it also loads the IBM Plex fonts (app/assets/fonts/ibm-plex/) and marks the current navigation item with aria-current.
   Flag off, request failed or flags unknown: nothing is added and the page looks exactly as before (the rollback).
   The last known state is remembered per browser tab only to avoid a flash of the old look on the next module load. */
(function () {
  'use strict';
  var FLAG = 'ui_refresh', BODY = 'ff-' + FLAG, ROOT = 'mc-ui-refresh', KEY = 'mc_ui_refresh_v1';
  var FONTS = '/app/assets/fonts/ibm-plex/ibm-plex.css';            // served by MeatCODE (2026-12-10; was Google Fonts)
  var doc = document, root = doc.documentElement;
  var platform = !!doc.querySelector('section.scene');          // the platform page (top bar + scenes)
  var path = location.pathname;                                 // which sheet section applies (modules reuse class names)
  var PAGE = platform ? 'platform' : /science\.html$/.test(path) ? 'science' : /ecosystem\.html$/.test(path) ? 'ecosystem'
           : /graph-oracle\.html$/.test(path) ? 'graph' : 'other';

  function remember(on) { try { sessionStorage.setItem(KEY, on ? '1' : '0'); } catch (e) {} }
  function remembered() { try { return sessionStorage.getItem(KEY) === '1'; } catch (e) { return false; } }

  function fonts() {
    if (doc.getElementById('mcUiRefreshFonts')) return;
    var link = doc.createElement('link');
    link.id = 'mcUiRefreshFonts'; link.rel = 'stylesheet'; link.href = FONTS;
    doc.head.appendChild(link);
  }

  /* aria-current on the active top-navigation chip, so assistive technology hears what the colour shows. */
  function markNav() {
    if (!platform) return;
    var chips = doc.querySelectorAll('.topbar .domains .domain');
    for (var i = 0; i < chips.length; i++) {
      if (chips[i].classList.contains('active')) chips[i].setAttribute('aria-current', 'page');
      else if (chips[i].getAttribute('aria-current') === 'page') chips[i].removeAttribute('aria-current');
    }
  }
  function unmarkNav() {
    var chips = doc.querySelectorAll('.topbar .domains .domain[aria-current="page"]');
    for (var i = 0; i < chips.length; i++) chips[i].removeAttribute('aria-current');
  }

  var navWatch = null;
  function apply(on) {
    on = !!on;
    root.classList.toggle(ROOT, on);
    if (doc.body) {
      doc.body.classList.toggle(BODY, on);
      if (on) doc.body.setAttribute('data-ur-page', PAGE); else doc.body.removeAttribute('data-ur-page');
    }
    remember(on);
    if (on) {
      fonts(); markNav();
      if (platform && !navWatch && window.MutationObserver) {
        navWatch = new MutationObserver(markNav);
        var bars = doc.querySelectorAll('.topbar .domains');
        for (var i = 0; i < bars.length; i++) navWatch.observe(bars[i], { subtree: true, attributes: true, attributeFilter: ['class'] });
      }
    } else {
      if (navWatch) { navWatch.disconnect(); navWatch = null; }
      unmarkNav();
    }
  }

  function fromFlags(flags) { apply(!!(flags && flags[FLAG] === true)); }
  function ask() {
    try {
      fetch('/api/flags', { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : {}; })
        .then(fromFlags)
        .catch(function () { apply(false); });
    } catch (e) { apply(false); }
  }

  /* Sent by the server in its final look: follow it as sent. */
  if (root.getAttribute('data-mc-flags') === 'server') {
    apply(!!(doc.body && doc.body.classList.contains(BODY)));
    return;
  }

  /* Every other page: start from the best guess, then follow the real flag. */
  var guess = remembered();
  try {                                                              // embedded module: the platform page already knows
    if (window.parent !== window && window.parent.document.body.classList.contains('mc-flags-ready'))
      guess = window.parent.document.body.classList.contains(BODY);
  } catch (e) {}
  if (guess) apply(true);
  ask();
})();
