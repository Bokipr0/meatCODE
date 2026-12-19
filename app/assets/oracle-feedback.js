/* Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · NEW: Like / Dislike under the answers of the ordinary Oracle, kept per person (switch oracle_feedback).
   What it does (server/oracle_feedback.py holds the rules):
   - MCOracleFeedback.attach(answerEl, turnRecord, options) puts a Like and a Dislike button at the end of one finished answer;
   - a press is sent at once to POST /api/oracle-feedback/press with the question, the answer text and the sources the person saw;
     the button lights only after the server has stored it, so what is lit is what is in the person's log;
   - the lit button again takes it back; the other button switches; a failed save lights nothing and says so;
   - the state (turnRecord.fb, turnRecord.fb_id) is kept with the saved chat, so a reopened chat shows the lit button;
   - the row is hidden by CSS unless the switch is on (body.ff-oracle_feedback), so it needs no timing with the switch list;
   - turns of the blind test (turnRecord.ab) get no row: they have their own buttons and the engine behind them is not "classic".
   The page that owns the thread calls attach() from finalizeAnswer() and from mcRenderConversation(). */
(function (root) {
  'use strict';
  var TOKEN_KEY = 'mc_oracle_ab_token_v1';        // the same browser token the blind test uses: one person, one key
  var memoryToken = '';
  var THUMB_PATH = {
    up: 'M1 21h4V9H1v12zm22-11c0-1.1-.9-2-2-2h-6.31l.95-4.57.03-.32c0-.41-.17-.79-.44-1.06L14.17 1 7.59 7.59C7.22 7.95 7 8.45 7 9v10c0 1.1.9 2 2 2h9c.83 0 1.54-.5 1.84-1.22l3.02-7.05c.09-.23.14-.47.14-.73v-2z',
    down: 'M15 3H6c-.83 0-1.54.5-1.84 1.22l-3.02 7.05c-.09.23-.14.47-.14.73v2c0 1.1.9 2 2 2h6.31l-.95 4.57-.03.32c0 .41.17.79.44 1.06L9.83 23l6.59-6.59c.36-.36.58-.86.58-1.41V5c0-1.1-.9-2-2-2zm4 0v12h4V3h-4z'
  };

  function token() {
    var value = '';
    try { value = root.localStorage.getItem(TOKEN_KEY) || ''; } catch (e) { value = ''; }
    value = value || memoryToken;
    if (!/^[A-Za-z0-9_-]{16,100}$/.test(value)) {
      var bytes = new Uint8Array(24);
      (root.crypto || root.msCrypto).getRandomValues(bytes);
      value = Array.prototype.map.call(bytes, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
      memoryToken = value;
      try { root.localStorage.setItem(TOKEN_KEY, value); } catch (e) { /* private window: kept in memory */ }
    }
    return value;
  }

  function send(payload) {
    return fetch('/api/oracle-feedback/press', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-AB-Session': token() },
      body: JSON.stringify(payload)
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok || !data.ok) throw new Error('refused');
        return data;
      });
    });
  }

  function button(choice, label) {
    return '<button type="button" class="ofb-btn" data-choice="' + choice + '" aria-pressed="false" aria-label="' + label + '" title="' + label + '">' +
      '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false"><path d="' + THUMB_PATH[choice] + '"/></svg></button>';
  }

  function sourcesOf(record) {
    return (Array.isArray(record.sources) ? record.sources : []).slice(0, 12).map(function (s) {
      return { id: String(s && s.id != null ? s.id : ''), title: String((s && (s.title || s.name)) || '') };
    });
  }

  function attach(answerEl, record, options) {
    options = options || {};
    if (!answerEl || !record || !record.a || record.ab) return null;
    var existing = answerEl.querySelector('.ofb-row');
    if (existing) return existing;                                      // finalizeAnswer can run twice for one answer
    var row = document.createElement('div');
    row.className = 'ofb-row';
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', 'Rate this answer');
    row.innerHTML = button('up', 'Like this answer') + button('down', 'Dislike this answer') +
      '<span class="ofb-status" role="status" aria-live="polite"></span>';
    answerEl.appendChild(row);
    var status = row.querySelector('.ofb-status');
    function paint() {
      Array.prototype.forEach.call(row.querySelectorAll('button[data-choice]'), function (b) {
        b.setAttribute('aria-pressed', b.dataset.choice === record.fb ? 'true' : 'false');
      });
    }
    paint();                                                            // a reopened chat shows what was pressed before
    row.addEventListener('click', function (event) {
      var pressed = event.target.closest('button[data-choice]');
      if (!pressed || row.dataset.busy === '1') return;
      var choice = pressed.dataset.choice === record.fb ? 'clear' : pressed.dataset.choice;
      row.dataset.busy = '1'; row.setAttribute('aria-busy', 'true'); status.textContent = '';
      send({
        choice: choice, oracle: 'classic', item_id: record.fb_id || undefined,
        question: record.q, answer: record.a, sources: sourcesOf(record),
        conversation_id: options.conversationId ? String(options.conversationId) : undefined
      }).then(function (reply) {
        record.fb = choice === 'clear' ? undefined : choice;
        record.fb_id = reply.item_id || record.fb_id;
        if (typeof options.save === 'function') { try { options.save(); } catch (e) { /* never break the answer over persistence */ } }
        paint();
        status.textContent = choice === 'clear' ? 'Removed.' : (choice === 'up' ? 'Liked' : 'Disliked') + '. Saved with this answer in your log.';
      }).catch(function () { status.textContent = 'Not saved. Press again to retry.'; })
        .then(function () { row.dataset.busy = ''; row.removeAttribute('aria-busy'); });
    });
    return row;
  }

  root.MCOracleFeedback = Object.freeze({ attach: attach });
})(window);
