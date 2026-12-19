/* Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · a single answer carries LIKE / DISLIKE buttons (instead of "Was this answer useful? Yes / No"): pressed state, take it back, saved before it lights. Prev 2026-12-12 UTC · Claude (Fable 5.2) · first version: blind test of the two Oracles in the Oracle's own Ask box (switch oracle_ab).
   What it does (server/oracle_ab.py holds the rules):
   - a welcome pop-up asks the tester to agree before the first question;
   - a question goes to POST /api/oracle-ab/ask, which answers with one answer, or with two ("Answer A", "Answer B");
   - two answers are shown side by side: the tester clicks the answer they prefer and a small note pop-up submits it
     (2026-12-12, Lior: the answer itself is the button); one answer carries like / dislike buttons;
   - the page never learns which engine wrote an answer, so nothing here can show it.
   The Oracle page calls MCOracleAB.needsWelcome() / welcome() / active() / ask() from askOracle(). Switch off, or
   "Not now" in the pop-up: active() is false and the Oracle works exactly as before. */
(function () {
  'use strict';
  var TOKEN_KEY = 'mc_oracle_ab_token_v1', DECLINED_KEY = 'mc_oracle_ab_declined_v1', CODE_KEY = 'mc_research_tester_code_v1';
  var CONSENT_VERSION = '2026-12-12';
  var state = { known: false, consented: false, loading: null };
  var memoryToken = '';

  var POSITIVE = [['more_accurate', 'More accurate'], ['better_sources', 'Better sources'], ['clearer', 'Clearer'],
                  ['more_practical', 'More practical'], ['more_complete', 'More complete']];
  var NEGATIVE = [['wrong', 'Wrong'], ['off_topic', 'Off topic'], ['unclear', 'Unclear'],
                  ['too_long', 'Too long'], ['missing_source', 'Missing source']];

  function read(store, key) { try { return store.getItem(key) || ''; } catch (e) { return ''; } }
  function write(store, key, value) { try { store.setItem(key, value); } catch (e) { /* private window: kept in memory */ } }
  function token() {
    var value = read(window.localStorage, TOKEN_KEY) || memoryToken;
    if (!/^[A-Za-z0-9_-]{16,100}$/.test(value)) {
      var bytes = new Uint8Array(24);
      (window.crypto || window.msCrypto).getRandomValues(bytes);
      value = Array.prototype.map.call(bytes, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
      memoryToken = value;
      write(window.localStorage, TOKEN_KEY, value);
    }
    return value;
  }
  function testerCode() {
    var code = read(window.localStorage, CODE_KEY);
    return /^[A-Za-z0-9_-]{1,40}$/.test(code) ? code : undefined;
  }
  function switchOn() { return document.body.classList.contains('ff-oracle_ab'); }
  function declined() { return read(window.sessionStorage, DECLINED_KEY) === '1' || document.body.classList.contains('ab-declined'); }
  function active() { return switchOn() && !declined(); }
  function escape(text) {
    return String(text == null ? '' : text).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function post(action, body, extraHeaders) {
    var headers = Object.assign({ 'Content-Type': 'application/json', 'X-AB-Session': token() }, extraHeaders || {});
    return fetch('/api/oracle-ab/' + action, { method: 'POST', credentials: 'same-origin', headers: headers,
      body: JSON.stringify(Object.assign({ tester_code: testerCode() }, body || {})) })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) { return { status: res.status, ok: res.ok, data: data }; });
      });
  }

  /* ── Welcome pop-up ─────────────────────────────────────────────────────────────────────────────────── */
  function loadState() {
    if (!state.loading) {
      state.loading = post('state').then(function (reply) {
        state.known = reply.ok;
        state.consented = !!(reply.ok && reply.data.consented);
        if (!reply.ok) state.loading = null;
      }).catch(function () { state.loading = null; });
    }
    return state.loading || Promise.resolve();
  }
  function needsWelcome() { return active() && !state.consented; }

  var dialog = null, afterWelcome = null;
  function buildWelcome() {
    dialog = document.createElement('dialog');
    dialog.className = 'ab-welcome';
    dialog.setAttribute('aria-labelledby', 'abWelcomeTitle');
    dialog.innerHTML =
      '<form method="dialog" class="ab-welcome-box">' +
        '<span class="ab-eyebrow">Oracle test round</span>' +
        '<h2 id="abWelcomeTitle">Help us find the better Oracle</h2>' +
        '<p class="ab-lead">MeatCODE has two ways of answering a question. In this round you help us compare them.</p>' +
        '<ol class="ab-points">' +
          '<li><b>Ask as usual.</b><span>Your answer may come from either one. We do not say which.</span></li>' +
          '<li><b>Now and then, two answers.</b><span>They appear side by side as Answer A and Answer B. Tell us which you prefer.</span></li>' +
          '<li><b>Your choice counts.</b><span>The next answers come from the one you preferred, until the next comparison.</span></li>' +
        '</ol>' +
        '<p class="ab-consent">Your questions, the answers and your choices are saved for the MeatCODE team, to improve the Oracle. ' +
          'Please do not enter confidential information.</p>' +
        '<p class="ab-welcome-error" role="alert" hidden></p>' +
        '<div class="ab-welcome-actions">' +
          '<button type="button" class="ab-btn ab-quiet" data-ab="later">Not now</button>' +
          '<button type="button" class="ab-btn ab-primary" data-ab="agree">I agree, start</button>' +
        '</div>' +
      '</form>';
    document.body.appendChild(dialog);
    dialog.addEventListener('cancel', function (event) { event.preventDefault(); decline(); });
    dialog.querySelector('[data-ab="later"]').addEventListener('click', decline);
    dialog.querySelector('[data-ab="agree"]').addEventListener('click', agree);
  }
  function closeWelcome() {
    if (dialog && dialog.open) dialog.close();
    var next = afterWelcome; afterWelcome = null;
    if (typeof next === 'function') next();
  }
  function decline() {
    write(window.sessionStorage, DECLINED_KEY, '1');
    document.body.classList.add('ab-declined');
    closeWelcome();
  }
  function agree() {
    var button = dialog.querySelector('[data-ab="agree"]'), error = dialog.querySelector('.ab-welcome-error');
    button.disabled = true; error.hidden = true;
    post('consent', { agree: true, version: CONSENT_VERSION }).then(function (reply) {
      if (!reply.ok) throw new Error('refused');
      state.consented = true; state.known = true;
      closeWelcome();
    }).catch(function () {
      error.textContent = 'That could not be saved. Check your connection and try again.';
      error.hidden = false;
    }).then(function () { button.disabled = false; });
  }
  /* Shows the pop-up; `then` runs once the tester agreed or chose "Not now". */
  function welcome(then) {
    if (!dialog) buildWelcome();
    if (typeof then === 'function') afterWelcome = then;
    if (dialog.open) return;
    if (typeof dialog.showModal === 'function') dialog.showModal(); else dialog.setAttribute('open', '');
    var first = dialog.querySelector('[data-ab="agree"]');
    if (first) first.focus();
  }
  function onOracleScene() { return location.hash === '' || location.hash === '#' || location.hash === '#oracle'; }
  function maybeWelcome() {
    if (!active() || !onOracleScene()) return;
    loadState().then(function () {
      if (state.known && needsWelcome() && onOracleScene() && !(dialog && dialog.open)) welcome();
    });
  }

  /* ── Answers ────────────────────────────────────────────────────────────────────────────────────────── */
  function prose(text) {
    return String(text || '').split(/\n{2,}/).map(function (part) {
      var html = escape(part.trim()).replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>').replace(/\*([^*\n]+)\*/g, '<em>$1</em>').replace(/\n/g, '<br>').replace(/ ?\[(\d{1,2})\]/g, '<sup class="ab-cite">$1</sup>');
      return html ? '<p>' + html + '</p>' : '';
    }).join('');
  }
  function plain(answer) {            // for the saved conversation: no citation marks (they mean nothing outside this card)
    return [answer.short, answer.detail].filter(Boolean).join('\n\n').replace(/\[\d{1,2}\]/g, '').replace(/\*+([^*\n]+)\*+/g, '$1').replace(/[ \t]+([.,;:])/g, '$1');
  }
  function card(answer, label) {
    var sources = (answer.sources || []).map(function (s) {
      var title = escape(s.title), safe = /^https?:\/\//i.test(s.url || '');
      return '<li value="' + Number(s.n) + '">' + (safe ? '<a href="' + escape(s.url) + '" target="_blank" rel="noopener noreferrer">' + title + '</a>' : title) +
        (s.meta ? '<span class="ab-meta">' + escape(s.meta) + '</span>' : '') + '</li>';
    }).join('');
    return '<article class="ab-card" data-slot="' + escape(answer.slot) + '">' +
      '<header class="ab-card-head"><span class="ab-tag">' + escape(label) + '</span><span class="ab-pick" hidden>Your pick</span></header>' +
      '<div class="ab-short">' + prose(answer.short) + '</div>' +
      (answer.detail ? '<details class="ab-more"><summary>Show the supporting detail</summary><div class="ab-detail">' + prose(answer.detail) + '</div></details>' : '') +
      '<details class="ab-sources"' + (sources ? '' : ' hidden') + '><summary>Sources (' + (answer.sources || []).length + ')</summary><ol>' + sources + '</ol></details>' +
      (sources ? '' : '<p class="ab-nosources">No sources were cited for this answer.</p>') +
    '</article>';
  }
  function chips(list) {
    return list.map(function (item) {
      return '<button type="button" class="ab-chip" data-reason="' + item[0] + '" aria-pressed="false">' + item[1] + '</button>';
    }).join('');
  }
  function sendVote(turnId, choice, extra) {
    return post('vote', Object.assign({ turn_id: turnId, choice: choice }, extra || {})).then(function (reply) {
      if (!reply.ok) throw new Error('refused');
    });
  }
  /* The second step of a vote: optional reasons and a few words. `box` is the banner or the thumb row. */
  function reasonsStep(box, turnId, choice, list, done) {
    var step = document.createElement('div');
    step.className = 'ab-why';
    step.innerHTML = '<p class="ab-why-title">What made the difference? <span>Optional</span></p>' +
      '<div class="ab-chips">' + chips(list) + '</div>' +
      '<label class="ab-sr" for="abWhy' + turnId + '">Anything to add</label>' +
      '<textarea id="abWhy' + turnId + '" rows="2" maxlength="1000" placeholder="Anything to add? (optional)"></textarea>' +
      '<div class="ab-why-actions"><button type="button" class="ab-btn ab-primary" data-ab="send">Send</button></div>';
    box.appendChild(step);
    step.addEventListener('click', function (event) {
      var chip = event.target.closest('.ab-chip');
      if (chip) chip.setAttribute('aria-pressed', chip.getAttribute('aria-pressed') === 'true' ? 'false' : 'true');
    });
    step.querySelector('[data-ab="send"]').addEventListener('click', function () {
      var picked = Array.prototype.map.call(step.querySelectorAll('.ab-chip[aria-pressed="true"]'), function (c) { return c.dataset.reason; });
      var comment = step.querySelector('textarea').value.trim();
      var button = this; button.disabled = true;
      (picked.length || comment ? sendVote(turnId, choice, { reasons: picked, comment: comment }) : Promise.resolve())
        .then(function () { step.remove(); done(); })
        .catch(function () { button.disabled = false; button.textContent = 'Try again'; });
    });
  }
  /* The small note pop-up that follows a choice. `send(reasons, comment)` stores the vote; `cancel()` runs when the
     tester closes it without sending. */
  function notePopup(title, lead, list, send, cancel) {
    var note = document.createElement('dialog');
    note.className = 'ab-note';
    note.setAttribute('aria-labelledby', 'abNoteTitle');
    note.innerHTML = '<form method="dialog" class="ab-note-box">' +
      '<h3 id="abNoteTitle">' + escape(title) + '</h3>' +
      '<p class="ab-note-lead">' + escape(lead) + ' <span>Optional</span></p>' +
      (list.length ? '<div class="ab-chips">' + chips(list) + '</div>' : '') +
      '<label class="ab-sr" for="abNoteText">Your note</label>' +
      '<textarea id="abNoteText" rows="3" maxlength="1000" placeholder="Add a short note (optional)"></textarea>' +
      '<p class="ab-note-error" role="alert" hidden></p>' +
      '<div class="ab-note-actions">' +
        '<button type="button" class="ab-btn ab-quiet" data-ab="cancel">Cancel</button>' +
        '<button type="button" class="ab-btn ab-primary" data-ab="submit">Submit</button>' +
      '</div></form>';
    document.body.appendChild(note);
    var sent = false, error = note.querySelector('.ab-note-error'), submit = note.querySelector('[data-ab="submit"]');
    function close() { if (note.open) note.close(); note.remove(); if (!sent && typeof cancel === 'function') cancel(); }
    note.addEventListener('cancel', function (event) { event.preventDefault(); close(); });
    note.addEventListener('click', function (event) {
      if (event.target === note) return close();                    // a click on the dimmed page around the box
      var chip = event.target.closest('.ab-chip');
      if (chip) chip.setAttribute('aria-pressed', chip.getAttribute('aria-pressed') === 'true' ? 'false' : 'true');
    });
    note.querySelector('[data-ab="cancel"]').addEventListener('click', close);
    submit.addEventListener('click', function () {
      var picked = Array.prototype.map.call(note.querySelectorAll('.ab-chip[aria-pressed="true"]'), function (c) { return c.dataset.reason; });
      submit.disabled = true; error.hidden = true;
      send(picked, note.querySelector('textarea').value.trim()).then(function () { sent = true; close(); })
        .catch(function () {
          error.textContent = 'That could not be saved. Check your connection and try again.';
          error.hidden = false; submit.disabled = false;
        });
    });
    if (typeof note.showModal === 'function') note.showModal(); else note.setAttribute('open', '');
    submit.focus();
  }
  /* A pair is voted on by clicking the preferred answer itself; a small note pop-up then submits the choice.
     The banner under the pair only asks and explains; it has no buttons, so there is no tie / both poor / skip
     control: a tester who prefers neither simply asks on. */
  function voteBanner(holder, turnId, shownAt) {
    var banner = document.createElement('section');           // the question and its explanation; no buttons (Lior, 2026-12-12)
    banner.className = 'ab-vote';
    banner.setAttribute('aria-label', 'Which answer do you prefer?');
    banner.innerHTML =
      '<div class="ab-vote-ask"><p class="ab-vote-title">Which answer do you prefer?</p>' +
        '<p class="ab-vote-sub">Click the answer you prefer. Your next answers will come from it.</p></div>' +
      '<p class="ab-vote-status" role="status" aria-live="polite"></p>';
    holder.appendChild(banner);
    var cards = holder.querySelectorAll('.ab-card'), finished = false;
    function mark(choice) {
      Array.prototype.forEach.call(cards, function (el) {
        var mine = el.dataset.slot === choice, chosen = choice === 'A' || choice === 'B';
        el.classList.toggle('ab-picked', chosen && mine); el.classList.toggle('ab-passed', chosen && !mine);
        el.querySelector('.ab-pick').hidden = !(chosen && mine);
      });
    }
    function finish(choice) {
      finished = true;
      mark(choice);
      Array.prototype.forEach.call(cards, function (el) {
        el.classList.remove('ab-selectable'); el.removeAttribute('tabindex'); el.removeAttribute('role'); el.removeAttribute('aria-label');
        var hint = el.querySelector('.ab-hint'); if (hint) hint.remove();
      });
      banner.classList.add('ab-voted');
      banner.querySelector('.ab-vote-sub').remove();
      banner.querySelector('.ab-vote-title').textContent = 'You preferred Answer ' + choice + '.';
      banner.querySelector('.ab-vote-status').textContent = 'Thank you. Your choice is saved.';
    }
    function choose(choice) {
      if (finished) return;
      var spent = Date.now() - shownAt;
      mark(choice);
      notePopup('You chose Answer ' + choice, 'What made it better?', POSITIVE,
        function (reasons, comment) {
          return sendVote(turnId, choice, { decision_ms: spent, reasons: reasons, comment: comment }).then(function () { finish(choice); });
        },
        function () { if (!finished) mark(''); });
    }
    Array.prototype.forEach.call(cards, function (el) {
      var slot = el.dataset.slot, hint = document.createElement('span');
      hint.className = 'ab-hint'; hint.textContent = 'Click to choose';
      el.querySelector('.ab-card-head').appendChild(hint);
      el.classList.add('ab-selectable');
      el.setAttribute('tabindex', '0'); el.setAttribute('role', 'button'); el.setAttribute('aria-label', 'Choose Answer ' + slot);
      el.addEventListener('click', function (event) {
        if (event.target.closest('a, summary, button')) return;                 // links and "show more" keep working
        if (String(window.getSelection ? window.getSelection() : '').length) return;   // selecting text is not a vote
        choose(slot);
      });
      el.addEventListener('keydown', function (event) {
        if (event.target !== el || (event.key !== 'Enter' && event.key !== ' ')) return;
        event.preventDefault(); choose(slot);
      });
    });
  }
  /* Like / dislike under a single answer (19 Dec 2026, Lior: buttons instead of "Was this answer useful?").
     A press is sent at once and the button lights only after the server has stored it, so what is lit is what is in the
     tester's log. Pressing the lit button again takes it back ('clear'); pressing the other one switches. A dislike then
     offers the optional reasons, after it is already stored. */
  var THUMB_PATH = {
    up: 'M1 21h4V9H1v12zm22-11c0-1.1-.9-2-2-2h-6.31l.95-4.57.03-.32c0-.41-.17-.79-.44-1.06L14.17 1 7.59 7.59C7.22 7.95 7 8.45 7 9v10c0 1.1.9 2 2 2h9c.83 0 1.54-.5 1.84-1.22l3.02-7.05c.09-.23.14-.47.14-.73v-2z',
    down: 'M15 3H6c-.83 0-1.54.5-1.84 1.22l-3.02 7.05c-.09.23-.14.47-.14.73v2c0 1.1.9 2 2 2h6.31l-.95 4.57-.03.32c0 .41.17.79.44 1.06L9.83 23l6.59-6.59c.36-.36.58-.86.58-1.41V5c0-1.1-.9-2-2-2zm4 0v12h4V3h-4z'
  };
  function thumbButton(choice, label) {
    return '<button type="button" class="ab-like" data-choice="' + choice + '" aria-pressed="false" aria-label="' + label + '" title="' + label + '">' +
      '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false"><path d="' + THUMB_PATH[choice] + '"/></svg></button>';
  }
  function thumbRow(holder, turnId, shownAt) {
    var row = document.createElement('div'), current = null;
    row.className = 'ab-thumbs';
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', 'Rate this answer');
    row.innerHTML = thumbButton('up', 'Like this answer') + thumbButton('down', 'Dislike this answer') +
      '<span class="ab-vote-status" role="status" aria-live="polite"></span>';
    holder.appendChild(row);
    var status = row.querySelector('.ab-vote-status');
    function paint() {
      Array.prototype.forEach.call(row.querySelectorAll('button[data-choice]'), function (b) {
        b.setAttribute('aria-pressed', b.dataset.choice === current ? 'true' : 'false');
      });
    }
    row.addEventListener('click', function (event) {
      var button = event.target.closest('button[data-choice]');
      if (!button || row.dataset.busy === '1') return;
      var send = button.dataset.choice === current ? 'clear' : button.dataset.choice;
      row.dataset.busy = '1'; row.setAttribute('aria-busy', 'true'); status.textContent = '';
      sendVote(turnId, send, { decision_ms: Date.now() - shownAt }).then(function () {
        current = send === 'clear' ? null : send;
        paint();
        var open = row.querySelector('.ab-why'); if (open) open.remove();      // reasons belong to the dislike they were asked for
        status.textContent = send === 'clear' ? 'Removed.' : send === 'up' ? 'Liked.' : 'Disliked.';
        if (send === 'down') reasonsStep(row, turnId, 'down', NEGATIVE, function () { status.textContent = 'Thank you.'; });
      }).catch(function () { status.textContent = 'Not saved. Press again to retry.'; })
        .then(function () { row.dataset.busy = ''; row.removeAttribute('aria-busy'); });
    });
  }
  function render(slot, reply) {
    var answers = reply.answers || [], paired = reply.mode === 'paired' && answers.length === 2;
    var holder = document.createElement('div');
    holder.className = 'ab-turn' + (paired ? ' ab-paired' : ' ab-single');
    holder.innerHTML = paired
      ? '<p class="ab-compare-note"><b>Two answers to compare.</b> Read both, then click the one you prefer.</p>' +
        '<div class="ab-grid">' + card(answers[0], 'Answer A') + card(answers[1], 'Answer B') + '</div>'
      : card(answers[0], 'Answer');
    slot.innerHTML = '';
    slot.appendChild(holder);
    if (paired) voteBanner(holder, reply.turn_id, Date.now()); else thumbRow(holder, reply.turn_id, Date.now());
    return paired
      ? 'Answer A\n' + plain(answers[0]) + '\n\nAnswer B\n' + plain(answers[1])
      : plain(answers[0]);
  }
  function loading(slot) {
    slot.innerHTML = '<div class="oracle-answer ab-loading"><h3>Answer</h3><div class="oracle-loading">' +
      '<span class="dot"></span><span class="dot"></span><span class="dot"></span>' +
      '<span class="label">Working on your answer…</span></div></div>';
  }
  function fail(slot, message) {
    slot.innerHTML = '<div class="oracle-error"><span class="badge">error</span><div>' + escape(message) + '</div></div>';
  }
  /* One question. options: fileIds, conversationId, headers (the upload session), store(text), done(), scroll(). */
  function ask(question, slot, options) {
    options = options || {};
    loading(slot);
    var body = { question: question };
    /* The chat this question belongs to: the server reads a follow-up ("please elaborate") with the earlier turns of the same chat. */
    if (options.conversationId) body.conversation_id = String(options.conversationId);
    if (options.fileIds && options.fileIds.length) { body.file_ids = options.fileIds; body.conversation_id = String(options.conversationId || ''); }
    return post('ask', body, options.headers).then(function (reply) {
      if (reply.status === 401) return fail(slot, 'Your sign-in expired. Refresh the page and sign in again, then re-ask your question.');
      if (reply.status === 402) return fail(slot, 'To ask the Oracle, link your own Claude organization first: open /connect and choose "Link your Claude organization".');
      if (reply.status === 403 && reply.data.error === 'consent_required') {
        state.consented = false;
        fail(slot, 'Please agree to the test round first, then ask again.');
        return welcome();
      }
      if (!reply.ok || !reply.data.answers || !reply.data.answers.length) {
        return fail(slot, reply.data.error && reply.data.error !== 'not found' ? reply.data.error : 'The Oracle is unavailable right now. Please try again in a moment.');
      }
      var text = render(slot, reply.data);
      if (typeof options.store === 'function') options.store(text);
    }).catch(function () {
      fail(slot, 'The Oracle could not be reached. Check your connection and ask again.');
    }).then(function () {
      if (typeof options.done === 'function') options.done();
      if (typeof options.scroll === 'function') options.scroll();
    });
  }

  function start() {
    if (declined()) document.body.classList.add('ab-declined');
    maybeWelcome();
    try { new MutationObserver(maybeWelcome).observe(document.body, { attributes: true, attributeFilter: ['class'] }); } catch (e) { /* first load still works */ }
    window.addEventListener('hashchange', maybeWelcome);
  }
  window.MCOracleAB = { active: active, needsWelcome: needsWelcome, welcome: welcome, ask: ask, render: render };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
