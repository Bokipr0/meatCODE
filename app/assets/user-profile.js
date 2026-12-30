/* Last updated: 2026-12-30 06:25 UTC · Yochai (PM) with Claude (Opus 5.6) · administrators also get "Usage and feedback" (switch usage_dashboard) · Prev 2026-12-19 UTC · Claude (Sonnet 5.5) · the sidebar's bottom-left card becomes the signed-in person's own banner (name, role · organisation, initials; click opens the personal card upwards) — without Claude linking. Prior 2026-12-03 · Claude (Fable 5.2) · NEW: personal card and profile (Release Center switch `user_profile`). An initials button at the right of the top bar opens a pop-out card (who you are, sign out); "Profile" opens a dialog to edit name, organisation and role and to change the password. Separate from the sign-up pop-up (user-landing.js): either can be on without the other. */
(function () {
  'use strict';
  if (window.MCProfile) return;
  var ME = null, card = null, dialog = null, anchor = null;

  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === 'class') e.className = attrs[k]; else e.setAttribute(k, attrs[k]); });
    if (text != null) e.textContent = text;
    return e;
  }
  function api(path, body) {
    return fetch(path, { method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin',
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, json: j }; }); });
  }
  function initials(name) {
    var p = String(name || '?').trim().split(/[\s._-]+/).filter(Boolean);
    return ((p[0] || '?')[0] + (p.length > 1 ? p[p.length - 1][0] : '')).toUpperCase();
  }
  function since(iso) {
    var d = new Date(iso); if (isNaN(d)) return '';
    return d.toLocaleDateString([], { year: 'numeric', month: 'short', day: 'numeric' });
  }
  function style() {
    if (document.getElementById('mc-profile-style')) return;
    var s = el('style', { id: 'mc-profile-style' });
    s.textContent =
      ':root{--mcP:var(--wine,#00736E);--mcPd:var(--wine-deep,#005955);--mcPs:#E0F0EE}body.ff-ui_refresh{--mcP:#367b88;--mcPd:#265b64;--mcPs:#dbedf0}' +
      '.mc-profile-btn{flex:none;width:36px;height:36px;border-radius:999px;border:0;background:var(--mcPd);color:#fff;font:600 12.5px/1 "IBM Plex Sans",system-ui,sans-serif;display:inline-grid;place-items:center;cursor:pointer;margin-left:6px;letter-spacing:.02em}' +
      '.mc-profile-btn:hover{background:var(--mcP)}.mc-profile-btn:focus-visible{outline:3px solid var(--mcP);outline-offset:2px}' +
      '.mc-profile-btn.signin{width:auto;padding:0 14px;background:#fff;color:var(--mcP);border:1.5px solid var(--mcP);font-size:13.5px}' +
      '.mc-profile-card{position:fixed;z-index:2147483200;width:300px;max-width:calc(100vw - 24px);background:#fff;color:#111;border:1px solid #e4e4e4;border-radius:16px;box-shadow:0 18px 50px rgba(0,0,0,.2);font:14px/1.45 "IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif;overflow:hidden}' +
      '.mc-profile-card *,.mc-profile-dialog *{box-sizing:border-box}' +
      '.mc-profile-card .who{display:flex;gap:12px;align-items:center;padding:16px}' +
      '.mc-profile-card .av,.mc-profile-dialog .av{flex:none;width:46px;height:46px;border-radius:999px;background:var(--mcPs);color:var(--mcPd);display:grid;place-items:center;font-weight:600}' +
      '.mc-profile-card .nm{font-weight:600;font-size:15.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '.mc-profile-card .sub{color:#5c5c5c;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '.mc-profile-card .meta{padding:0 16px 12px;color:#5c5c5c;font:500 11px/1.5 "IBM Plex Mono",ui-monospace,monospace;letter-spacing:.06em}' +
      '.mc-profile-card .acts{display:flex;gap:8px;padding:12px 16px 16px;border-top:1px solid #eee}' +
      '.mc-pbtn{flex:1;min-height:40px;padding:0 14px;border-radius:10px;border:1.5px solid var(--mcP);background:#fff;color:var(--mcP);font:inherit;font-weight:600;cursor:pointer}' +
      '.mc-pbtn.pri{background:var(--mcP);color:#fff}.mc-pbtn.pri:hover{background:var(--mcPd)}.mc-pbtn.quiet{border-color:#d0d0d0;color:#4a4a4a}' +
      '.mc-pbtn:focus-visible,.mc-profile-dialog input:focus-visible{outline:3px solid var(--mcP);outline-offset:2px}.mc-pbtn[disabled]{opacity:.6;cursor:progress}' +
      '.mc-profile-dialog{border:0;border-radius:16px;padding:0;width:min(520px,calc(100vw - 24px));max-height:calc(100vh - 24px);color:#111;font:15px/1.5 "IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif;box-shadow:0 24px 60px rgba(0,0,0,.3)}' +
      '.mc-profile-dialog::backdrop{background:rgba(15,23,24,.5)}' +
      '.mc-profile-dialog .head{display:flex;align-items:center;gap:14px;padding:20px 22px;border-bottom:1px solid #eee}' +
      '.mc-profile-dialog h2{margin:0;font-size:21px;font-weight:600;letter-spacing:-.3px}.mc-profile-dialog h3{margin:0 0 2px;font-size:15px;font-weight:600}' +
      '.mc-profile-dialog .x{margin-left:auto;width:40px;height:40px;border-radius:10px;border:1px solid #e4e4e4;background:#fff;font-size:20px;cursor:pointer}' +
      '.mc-profile-dialog form{display:flex;flex-direction:column;gap:12px;padding:18px 22px;border-bottom:1px solid #eee}' +
      '.mc-profile-dialog label{display:flex;flex-direction:column;gap:5px;font-size:13px;font-weight:600;color:#333}' +
      '.mc-profile-dialog input{min-height:42px;padding:0 12px;border:1.5px solid #cfd6d6;border-radius:10px;font:inherit;font-weight:400;color:#111;background:#fff}' +
      '.mc-profile-dialog input[readonly]{background:#f6f6f6;color:#5c5c5c}' +
      '.mc-profile-dialog .row{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:520px){.mc-profile-dialog .row{grid-template-columns:1fr}}' +
      '.mc-profile-dialog .msg{min-height:20px;font-size:13.5px;font-weight:600}.mc-profile-dialog .msg.ok{color:#1e6b3a}.mc-profile-dialog .msg.err{color:#a8573a}' +
      '.mc-profile-dialog .foot{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:16px 22px}.mc-profile-dialog .note{font-size:12.5px;color:#5c5c5c}' +
      '.mc-profile-dialog .mc-pbtn{flex:none}' +
      '.user-card.mc-me{cursor:pointer}.user-card.mc-me:hover{box-shadow:0 0 0 2px var(--mcPs)}.user-card.mc-me:focus-visible{outline:3px solid var(--mcP);outline-offset:2px}' +
      '.user-card.mc-me .user-name,.user-card.mc-me .user-role,.user-card.mc-me .user-org{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '.user-card.mc-me .user-org:empty{display:none}' +
      '.mc-me-initials{display:grid;place-items:center;width:100%;height:100%;background:var(--mcPs);color:var(--mcPd);font:700 15px/1 "IBM Plex Sans",system-ui,sans-serif;letter-spacing:.02em}';
    document.head.appendChild(s);
  }
  function user() { return (ME && ME.user) || {}; }
  function closeCard() { if (card) { card.remove(); card = null; if (anchor) anchor.setAttribute('aria-expanded', 'false'); } }
  function signOut(btn) {
    if (btn) btn.disabled = true;
    try { localStorage.removeItem('mc_account_uid'); } catch (e) {}      // the next person on this browser starts on a blank rail
    api('/api/account/logout', {}).then(function () { location.reload(); }).catch(function () { location.reload(); });
  }
  function openCard(btn) {
    if (card) { closeCard(); return; }
    var u = user(); anchor = btn;
    card = el('div', { class: 'mc-profile-card', role: 'dialog', 'aria-label': 'Your account' });
    var who = el('div', { class: 'who' });
    who.appendChild(el('span', { class: 'av', 'aria-hidden': 'true' }, initials(u.display_name || u.email)));
    var t = el('div', { style: 'min-width:0' });
    t.appendChild(el('div', { class: 'nm' }, u.display_name || 'Your account'));
    if (u.email) t.appendChild(el('div', { class: 'sub' }, u.email));
    var line = [u.job_title, u.organization].filter(Boolean).join(' · ');
    if (line) t.appendChild(el('div', { class: 'sub' }, line));
    who.appendChild(t); card.appendChild(who);
    if (u.created_at) card.appendChild(el('div', { class: 'meta' }, 'MEMBER SINCE ' + since(u.created_at).toUpperCase()));
    var acts = el('div', { class: 'acts' });
    var p = el('button', { type: 'button', class: 'mc-pbtn pri' }, 'Profile');
    p.addEventListener('click', function () { closeCard(); openProfile(); });
    var o = el('button', { type: 'button', class: 'mc-pbtn quiet' }, 'Sign out');
    o.addEventListener('click', function () { signOut(o); });
    acts.appendChild(p); acts.appendChild(o); card.appendChild(acts);
    if (ME && ME.audit_admin) {                                // only for the people named in AUDIT_ADMIN_EMAILS
      var au = el('a', { class: 'mc-paudit', href: '/app/internal/user-audit.html' }, 'User audit');
      au.style.cssText = 'display:block;padding:0 16px 14px;font-size:13px;color:var(--mcP)';
      card.appendChild(au);
      if (document.body.classList.contains('ff-usage_dashboard')) {
        var ud = el('a', { class: 'mc-paudit', href: '/app/internal/usage-dashboard.html' }, 'Usage and feedback');
        ud.style.cssText = au.style.cssText;
        card.appendChild(ud);
      }
    }
    document.body.appendChild(card);
    var r = btn.getBoundingClientRect();
    if (r.top > window.innerHeight / 2) {                         // the bottom-left banner: the card opens above it
      card.style.top = Math.max(12, Math.round(r.top - card.offsetHeight - 8)) + 'px';
      card.style.left = Math.max(12, Math.round(Math.min(r.left, window.innerWidth - 312))) + 'px';
    } else {
      card.style.top = Math.round(r.bottom + 8) + 'px';
      card.style.left = Math.max(12, Math.round(Math.min(r.right - 300, window.innerWidth - 312))) + 'px';
    }
    btn.setAttribute('aria-expanded', 'true');
    p.focus();
  }
  function input(labelText, name, type, value, extra) {
    var l = el('label'); l.appendChild(document.createTextNode(labelText));
    var i = el('input', Object.assign({ name: name, type: type }, extra || {})); if (value) i.value = value;
    l.appendChild(i); return l;
  }
  function send(form, path, msg, btn, okText, after) {
    var body = {}; form.querySelectorAll('input:not([readonly])').forEach(function (i) { body[i.name] = i.value; });
    msg.className = 'msg'; msg.textContent = ''; btn.disabled = true;
    api(path, body).then(function (r) {
      btn.disabled = false;
      if (!r.ok) { msg.className = 'msg err'; msg.textContent = (r.json && r.json.error) || 'That did not work. Please try again.'; return; }
      msg.className = 'msg ok'; msg.textContent = okText; if (after) after(r.json, body);
    }).catch(function () { btn.disabled = false; msg.className = 'msg err'; msg.textContent = 'Could not reach MeatCODE. Try again.'; });
  }
  function openProfile() {
    var u = user();
    if (dialog) dialog.remove();
    dialog = el('dialog', { class: 'mc-profile-dialog', 'aria-labelledby': 'mcProfileTitle' });
    var head = el('div', { class: 'head' });
    head.appendChild(el('span', { class: 'av', 'aria-hidden': 'true' }, initials(u.display_name || u.email)));
    head.appendChild(el('h2', { id: 'mcProfileTitle' }, 'Your profile'));
    var x = el('button', { type: 'button', class: 'x', 'aria-label': 'Close profile' }, '×');
    x.addEventListener('click', function () { dialog.close(); });
    head.appendChild(x); dialog.appendChild(head);

    var f1 = el('form', { novalidate: 'novalidate' });
    f1.appendChild(el('h3', null, 'About you'));
    f1.appendChild(input('Name', 'display_name', 'text', u.display_name, { maxlength: '80', autocomplete: 'name', required: 'required' }));
    if (u.email) f1.appendChild(input('Email (used to sign in)', 'email_shown', 'email', u.email, { readonly: 'readonly' }));
    var row = el('div', { class: 'row' });
    row.appendChild(input('Organisation', 'organization', 'text', u.organization, { maxlength: '120', autocomplete: 'organization' }));
    row.appendChild(input('Role', 'job_title', 'text', u.job_title, { maxlength: '80', autocomplete: 'organization-title' }));
    f1.appendChild(row);
    var m1 = el('div', { class: 'msg', role: 'status' }), b1 = el('button', { type: 'submit', class: 'mc-pbtn pri' }, 'Save');
    f1.appendChild(m1); f1.appendChild(b1);
    f1.addEventListener('submit', function (e) {
      e.preventDefault();
      send(f1, '/api/account/profile', m1, b1, 'Saved.', function (json, body) {
        ME.user.display_name = json.display_name; ME.user.organization = body.organization; ME.user.job_title = body.job_title; mount();
      });
    });
    dialog.appendChild(f1);

    if (u.has_credentials) {
      var min = (ME && ME.min_password) || 10;
      var f2 = el('form', { novalidate: 'novalidate' });
      f2.appendChild(el('h3', null, 'Change password'));
      f2.appendChild(input('Current password', 'current_password', 'password', '', { autocomplete: 'current-password', required: 'required' }));
      var row2 = el('div', { class: 'row' });
      row2.appendChild(input('New password (' + min + '+ characters)', 'new_password', 'password', '', { autocomplete: 'new-password', required: 'required' }));
      row2.appendChild(input('New password again', 'new_password_confirm', 'password', '', { autocomplete: 'new-password', required: 'required' }));
      f2.appendChild(row2);
      var m2 = el('div', { class: 'msg', role: 'status' }), b2 = el('button', { type: 'submit', class: 'mc-pbtn' }, 'Change password');
      f2.appendChild(m2); f2.appendChild(b2);
      f2.addEventListener('submit', function (e) {
        e.preventDefault();
        var a = f2.querySelector('[name=new_password]').value, c = f2.querySelector('[name=new_password_confirm]').value;
        if (a !== c) { m2.className = 'msg err'; m2.textContent = 'The two passwords do not match.'; return; }
        send(f2, '/api/account/password', m2, b2, 'Password changed. Other devices were signed out.', function () { f2.reset(); });
      });
      dialog.appendChild(f2);
    }
    var foot = el('div', { class: 'foot' });
    foot.appendChild(el('span', { class: 'note' }, u.created_at ? 'Member since ' + since(u.created_at) + '.' : ''));
    var out = el('button', { type: 'button', class: 'mc-pbtn quiet' }, 'Sign out');
    out.addEventListener('click', function () { signOut(out); });
    foot.appendChild(out); dialog.appendChild(foot);
    document.body.appendChild(dialog);
    dialog.addEventListener('close', function () { dialog.remove(); dialog = null; });
    dialog.showModal();
  }
  /* The card at the bottom of the left sidebar (.user-card) is the signed-in person's own banner: their name, role and
     organisation and their initials. Hidden for everyone else (the hard-coded sample person has its own switch).
     With Individual accounts on, account-menu.js already makes this card the account menu: leave it alone then. */
  function personalizeCards() {
    if (!ME || !ME.signed_in || (ME.features && ME.features.accounts)) return;
    var u = user(), name = u.display_name || String(u.email || '').split('@')[0] || 'You';
    document.querySelectorAll('.user-card').forEach(function (side) {
      if (side.classList.contains('mc-acct')) return;
      var set = function (sel, text) { var n = side.querySelector(sel); if (n) n.textContent = text; };
      set('.user-name', name); set('.user-role', u.job_title || u.email || ''); set('.user-org', u.organization || '');
      var av = side.querySelector('.user-avatar');
      if (av) { av.textContent = ''; av.appendChild(el('span', { class: 'mc-me-initials', 'aria-hidden': 'true' }, initials(name))); }
      if (side.classList.contains('mc-me')) return;                      // wired once; the texts above refresh after a profile edit
      side.classList.add('mc-me'); side.setAttribute('role', 'button'); side.tabIndex = 0;
      side.setAttribute('aria-haspopup', 'dialog'); side.setAttribute('aria-expanded', 'false');
      side.setAttribute('aria-label', 'Your account: ' + name); side.title = 'Your account';
      side.addEventListener('click', function (e) { e.stopPropagation(); openCard(side); });
      side.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); openCard(side); } });
    });
  }
  function mount() {
    personalizeCards();
    document.querySelectorAll('.mc-profile-btn').forEach(function (b) { b.remove(); });
    var bars = document.querySelectorAll('.topbar-right');
    bars.forEach(function (bar) {
      var b;
      if (ME.signed_in) {
        var u = user();
        b = el('button', { type: 'button', class: 'mc-profile-btn', 'aria-haspopup': 'dialog', 'aria-expanded': 'false',
          'aria-label': 'Your account: ' + (u.display_name || u.email || ''), title: u.display_name || u.email || 'Your account' }, initials(u.display_name || u.email));
        b.addEventListener('click', function (e) { e.stopPropagation(); openCard(b); });
      } else {
        b = el('a', { class: 'mc-profile-btn signin', href: '/login' }, 'Sign in');
        if (window.MCLanding && ME.features && ME.features.landing) b.addEventListener('click', function (e) { e.preventDefault(); window.MCLanding.open(); });
      }
      bar.appendChild(b);
    });
  }
  function start() {
    api('/api/account/me').then(function (r) {
      if (!r.ok || !r.json || !r.json.enabled || !(r.json.features && r.json.features.profile)) return;
      ME = r.json; style(); mount();
      document.addEventListener('click', function (e) { if (card && !card.contains(e.target)) closeCard(); });
      document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && card) { closeCard(); if (anchor) anchor.focus(); } });
      window.addEventListener('resize', closeCard);
    }).catch(function () {});
  }
  window.MCProfile = Object.freeze({ open: function () { if (ME && ME.signed_in) openProfile(); } });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
