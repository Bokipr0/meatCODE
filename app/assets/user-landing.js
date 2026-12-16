/* Last updated: 2026-12-03 UTC · Claude (Fable 5.2) · NEW: sign-up / sign-in pop-up that gates the platform (Release Center switch `user_landing`). Shown on entering MeatCODE until the person has registered (email, password, password again) or signed in. The server enforces the same rule on its API; this is the door, not the lock. */
(function () {
  'use strict';
  if (window.MCLanding) return;
  var ME = null, mode = 'signup', busy = false, root = null;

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
  function style() {
    if (document.getElementById('mc-landing-style')) return;
    var s = el('style', { id: 'mc-landing-style' });
    s.textContent =
      '#mcLanding{--mcA:var(--wine,#00736E);--mcAd:var(--wine-deep,#005955);position:fixed;inset:0;z-index:2147483600;display:grid;place-items:center;padding:16px;background:rgba(15,23,24,.55);backdrop-filter:blur(3px);font:15px/1.5 "IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif;color:#111}' +
      'body.ff-ui_refresh #mcLanding{--mcA:#367b88;--mcAd:#265b64}' +
      '#mcLanding *{box-sizing:border-box}' +
      '#mcLanding .box{width:min(440px,100%);max-height:calc(100vh - 32px);overflow:auto;background:#fff;border-radius:16px;box-shadow:0 24px 60px rgba(0,0,0,.3);padding:26px 26px 22px;display:flex;flex-direction:column;gap:14px}' +
      '#mcLanding .eyebrow{font:500 11px/1 "IBM Plex Mono",ui-monospace,monospace;letter-spacing:.1em;color:var(--mcA)}' +
      '#mcLanding h2{margin:0;font-size:24px;font-weight:600;letter-spacing:-.4px;line-height:1.15}' +
      '#mcLanding p{margin:0;color:#4a4a4a}' +
      '#mcLanding .tabs{display:flex;gap:4px;padding:4px;background:#f3f3f3;border-radius:12px}' +
      '#mcLanding .tabs button{flex:1;min-height:40px;border:0;border-radius:9px;background:transparent;color:#4a4a4a;font:inherit;cursor:pointer}' +
      '#mcLanding .tabs button[aria-selected=true]{background:#fff;color:#111;font-weight:600;box-shadow:0 1px 3px rgba(0,0,0,.15)}' +
      '#mcLanding form{display:flex;flex-direction:column;gap:12px}' +
      '#mcLanding label{display:flex;flex-direction:column;gap:5px;font-size:13px;font-weight:600;color:#333}' +
      '#mcLanding input{min-height:44px;padding:0 14px;border:1.5px solid #cfd6d6;border-radius:10px;font:inherit;font-weight:400;color:#111;background:#fff}' +
      '#mcLanding input:focus-visible,#mcLanding button:focus-visible{outline:3px solid var(--mcA);outline-offset:2px}' +
      '#mcLanding input[aria-invalid=true]{border-color:#a8573a}' +
      '#mcLanding .hint{font-size:12.5px;font-weight:400;color:#5c5c5c}' +
      '#mcLanding .go{min-height:46px;border:0;border-radius:10px;background:var(--mcA);color:#fff;font:inherit;font-weight:600;cursor:pointer}' +
      '#mcLanding .go:hover{background:var(--mcAd)}#mcLanding .go[disabled]{opacity:.6;cursor:progress}' +
      '#mcLanding .err{min-height:20px;color:#a8573a;font-size:13.5px;font-weight:600}' +
      '#mcLanding .foot{font-size:12.5px;color:#5c5c5c}' +
      '@media (prefers-reduced-motion:no-preference){#mcLanding .box{animation:mcLandIn .25s ease}}@keyframes mcLandIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}';
    document.head.appendChild(s);
  }
  function field(labelText, name, type, auto, hint) {
    var l = el('label'); l.appendChild(document.createTextNode(labelText));
    var i = el('input', { name: name, type: type, autocomplete: auto, required: 'required' });
    l.appendChild(i);
    if (hint) l.appendChild(el('span', { class: 'hint' }, hint));
    return l;
  }
  function draw() {
    var min = (ME && ME.min_password) || 10, invite = !(ME && ME.open_signup) && ME && ME.signup_mode === 'invite';
    var closed = !(ME && ME.open_signup) && ME && ME.signup_mode === 'closed';
    var box = root.querySelector('.box'); box.textContent = '';
    box.appendChild(el('span', { class: 'eyebrow' }, 'MEATCODE'));
    box.appendChild(el('h2', { id: 'mcLandingTitle' }, mode === 'signup' ? 'Create your account' : 'Welcome back'));
    box.appendChild(el('p', null, mode === 'signup' ? 'Register once to use MeatCODE. Your history and saved items then belong to you.' : 'Sign in to continue to MeatCODE.'));
    var tabs = el('div', { class: 'tabs', role: 'tablist' });
    [['signup', 'Create account'], ['login', 'Sign in']].forEach(function (t) {
      var b = el('button', { type: 'button', role: 'tab', 'aria-selected': String(mode === t[0]) }, t[1]);
      b.addEventListener('click', function () { if (!busy) { mode = t[0]; draw(); } });
      tabs.appendChild(b);
    });
    box.appendChild(tabs);
    var form = el('form', { novalidate: 'novalidate' });
    if (mode === 'signup' && closed) {
      form.appendChild(el('p', null, 'Registration is closed on this site. If you already have an account, sign in.'));
    } else {
      form.appendChild(field('Email', 'email', 'email', mode === 'signup' ? 'email' : 'username'));
      form.appendChild(field('Password', 'password', 'password', mode === 'signup' ? 'new-password' : 'current-password',
        mode === 'signup' ? 'At least ' + min + ' characters.' : null));
      if (mode === 'signup') {
        form.appendChild(field('Password again', 'password_confirm', 'password', 'new-password'));
        if (!ME || ME.require_profile !== false) {            // mandatory: the server refuses a registration without them
          form.appendChild(field('Organisation', 'organization', 'text', 'organization', 'Company, university or institute.'));
          form.appendChild(field('Role', 'job_title', 'text', 'organization-title', 'For example: food scientist, R&D manager, student.'));
        }
        if (invite) form.appendChild(field('Invitation code', 'invite_code', 'text', 'off', 'From the MeatCODE team.'));
      }
      var err = el('div', { class: 'err', role: 'alert', 'aria-live': 'assertive' });
      form.appendChild(err);
      var go = el('button', { class: 'go', type: 'submit' }, mode === 'signup' ? 'Create account' : 'Sign in');
      form.appendChild(go);
      form.addEventListener('submit', function (e) { e.preventDefault(); submit(form, err, go, min); });
    }
    box.appendChild(form);
    box.appendChild(el('p', { class: 'foot' }, 'Your password is stored only as a one-way hash' + (ME && ME.separate_store ? ', in a database separate from the scientific data.' : '.') + ' Your sessions, questions and answers are saved with your account and can be reviewed by the MeatCODE team.'));
    var first = form.querySelector('input'); if (first) first.focus();
  }
  function submit(form, err, go, min) {
    if (busy) return;
    var v = {}; form.querySelectorAll('input').forEach(function (i) { v[i.name] = i.value; i.removeAttribute('aria-invalid'); });
    function bad(name, text) { var i = form.querySelector('[name=' + name + ']'); if (i) { i.setAttribute('aria-invalid', 'true'); i.focus(); } err.textContent = text; }
    v.email = (v.email || '').trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email)) return bad('email', 'Enter a valid email address.');
    if (mode === 'signup') {
      if ((v.password || '').length < min) return bad('password', 'Use a password of at least ' + min + ' characters.');
      if (v.password !== v.password_confirm) return bad('password_confirm', 'The two passwords do not match.');
      if (form.querySelector('[name=organization]')) {
        v.organization = (v.organization || '').trim(); v.job_title = (v.job_title || '').trim();
        if (v.organization.length < 2) return bad('organization', 'Enter your organisation.');
        if (v.job_title.length < 2) return bad('job_title', 'Enter your role.');
      }
    } else if (!v.password) return bad('password', 'Enter your password.');
    busy = true; go.disabled = true; err.textContent = '';
    api(mode === 'signup' ? '/api/account/signup' : '/api/account/login', v).then(function (r) {
      if (r.ok) {
        try { if (r.json && r.json.user && r.json.user.id != null) localStorage.setItem('mc_account_uid', String(r.json.user.id)); } catch (e) {}   // this person's own chats from the first paint
        go.textContent = 'Opening MeatCODE…';
        if (mode === 'signup' && ME && ME.features && ME.features.memory) { location.assign('/onboarding/memory'); return; }
        location.reload(); return;
      }
      busy = false; go.disabled = false;
      err.textContent = (r.json && r.json.error) || 'That did not work. Please try again.';
      if (r.status === 409) { mode = 'login'; draw(); root.querySelector('.err').textContent = 'This email already has an account. Sign in below.'; root.querySelector('[name=email]').value = v.email; }
    }).catch(function () { busy = false; go.disabled = false; err.textContent = 'Could not reach MeatCODE. Check your connection and try again.'; });
  }
  function show() {
    if (root) return;
    style();
    root = el('div', { id: 'mcLanding', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'mcLandingTitle' });
    root.appendChild(el('div', { class: 'box' }));
    Array.prototype.forEach.call(document.body.children, function (c) { if (c.tagName !== 'SCRIPT' && c.tagName !== 'STYLE') { c.setAttribute('inert', ''); c.setAttribute('data-mc-landing-inert', ''); } });
    document.body.appendChild(root);
    document.body.classList.add('mc-landing-open');
    root.addEventListener('keydown', function (e) {           // keep the keyboard inside; there is no way to dismiss
      if (e.key !== 'Tab') return;
      var f = root.querySelectorAll('button,input'); if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    });
    draw();
  }
  function start() {
    api('/api/account/me').then(function (r) {
      if (!r.ok || !r.json || !r.json.enabled) return;         // accounts off on this server: nothing to do
      ME = r.json;
      // Chats are kept per person in this browser: tell the page whose store to show (blank for a new person).
      try { if (window.mcSetOracleOwner) window.mcSetOracleOwner(ME.signed_in && ME.user ? ME.user.id : ''); } catch (e) {}
      if (ME.features && ME.features.landing && !ME.signed_in) show();
    }).catch(function () {});
  }
  window.MCLanding = Object.freeze({ open: function () { if (ME) show(); } });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
