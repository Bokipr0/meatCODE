/* Last updated: 2026-12-29 22:49 UTC · Claude (Opus 5.6, advisory 2) for Lior · an answer lists the papers it cites, with links · earlier 2026-12-10 01:30 UTC · Claude (Fable 5.2) · files can be attached to a question (stored by the server, read with the answer; staging only). Prior: 2026-12-09 23:30 UTC · Claude (Fable 5.2) · an answer to a broad request shows the narrower directions to tap, and says when the reply was shortened. Prior: 2026-12-02 13:20 UTC · Claude (Fable 5.2) · status line says when questions are recorded (staging only). Prior: 2026-12-02 12:40 UTC · Claude (Fable 5.2) · status line shows whichever counts the server reports (hosted graph: entities and papers; it no longer downloads the whole graph, so there is no connection count). Prior: 2026-12-01 21:50 UTC · Claude (Fable 5.2) · research logs: each question, clarification, answer, failure and map feedback is reported to the platform's research module (parent MCResearch.startGraph / finishGraph / graphFeedback), which applies consent and the production-only gate. Prior: 2026-12-01 21:00 UTC · Claude (Fable 5.2) · direction question labelled 'Pick a direction'; answers show 'Understood as: <topic>' so a misread interest is visible and can be corrected by typing. Prior: 2026-12-01 20:10 UTC · Claude (Fable 5.2) · kitchen-style working animation (spinning glyph + rotating verb: Marinating, Searing, Flipping… + seconds + the real phase); 'Beyond the graph' note when an answer includes knowledge outside the graph. Prior: 2026-12-01 19:30 UTC · Claude (Opus 5.5) · question card as in the classic Oracle (Quick check / A quick question, 'Question n of m max', option pills, Not sure, Just answer →, 'Or type your own answer below.'); animated loading card with phase labels while the graph is searched and the model reasons. Prior: 2026-12-01 UTC · Claude (Opus 5.5) · short answer first; the supporting detail sits behind 'Expand answer' (as in the classic Oracle). Prior: 2026-11-22 UTC · Claude (Fable 5.2) · 'Open the full knowledge graph' button beside the graph's node/connection counts (address from /status). Prior: 2026-11-22 UTC · Claude (Fable 5.2) · the rail never writes into the conversation: no 'in chat' links; earlier maps open in the rail. Prior: 2026-11-22 UTC · Claude (Fable 5.2) · guided question before the answer (tap a value / skip); rail drawn by the shared process-map.js (toggle a step, info card for a component — no chat flooding). Prior: 2026-11-21 22:42 UTC · Claude (Opus 5.5) · status line names the graph source (hosted LightRAG sandbox vs local) and flags a truncated read · prev 2026-11-17 · Codex · map snapshots, graph feedback and contextual forks. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const stages = ['Precursors', 'Reactions', 'Volatiles', 'Descriptors', 'Methods'];
  // Conversations are kept per signed-in person (mc_account_uid, written by the platform page), so two people on one browser tab never share them.
  const storeKey = 'mc_graph_oracle_v1' + (() => { try { const u = localStorage.getItem('mc_account_uid'); return u ? ':u' + u : ''; } catch (_) { return ''; } })();
  let session = sessionStorage.getItem('mc_graph_session');
  if (!session) { session = crypto.randomUUID(); sessionStorage.setItem('mc_graph_session', session); }
  let chats = [], activeId, busy = false, forkMap = null, feedbackRequest = null, viewing = null;
  let seenMapId = null;                                   // the process map starts hidden; the tab shows a dot when a new map is ready
  // Session-scoped storage keeps maps tied to their server session capability.
  try { chats = JSON.parse(sessionStorage.getItem(storeKey) || '[]'); } catch (_) {}
  function button(text, fn, className) {
    const el = document.createElement('button'); el.type = 'button'; el.textContent = text;
    if (className) el.className = className;
    el.addEventListener('click', fn); return el;
  }
  function text(tag, value, className) {
    const el = document.createElement(tag); el.textContent = value;
    if (className) el.className = className; return el;
  }
  function current() { return chats.find(c => c.id === activeId); }
  function currentMap() { return current()?.maps.at(-1) || current()?.context || null; }
  // The map drawn in the rail: the newest one, unless the person opened an earlier map of this conversation.
  function railMap() { const chat = current(); return (chat && viewing && chat.maps.find(m => m.id === viewing)) || currentMap(); }
  function save() { try { sessionStorage.setItem(storeKey, JSON.stringify(chats)); } catch (_) { $('requestStatus').textContent = 'Browser storage is full. Keep this page open to retain this conversation.'; } }
  function newChat(context) {
    if (busy) return;
    const chat = { id: crypto.randomUUID(), title: context ? context.title : 'New exploration', messages: [], maps: [], context: context || null };
    chats.push(chat); activeId = chat.id; viewing = null; save(); render();
  }
  function sourceDetails(node) {
    const el = document.createElement('details'); el.className = 'source-record';
    el.append(text('summary', node.name));
    el.append(text('code', 'Entity ID: ' + node.id), text('p', node.description));
    el.append(text('p', 'Evidence chunks: ' + (node.source_ids.join(', ') || 'No chunk reference supplied')));
    el.append(text('p', 'Papers: ' + ((node.papers || []).join(', ') || 'See the connected graph for document provenance')));
    return el;
  }
  function card(title) { const el = document.createElement('article'); el.className = 'message'; el.append(text('h3', title)); return el; }
  function displayExploration(entry, container) {
    const map = entry.map, ids = entry.entity ? [entry.entity] : map.stages[entry.stage];
    const selected = new Set(ids);
    const box = card(entry.entity ? map.nodes.find(n => n.id === entry.entity)?.name || 'Entity' : entry.stage + ' · connections');
    box.append(text('p', map.title, 'hint'));
    const diagram = document.createElement('div'); diagram.className = 'diagram';
    map.nodes.filter(n => selected.has(n.id)).forEach(n => {
      diagram.append(button(n.name, () => explore(map, entry.stage, n.id)));
      if (entry.entity) box.append(sourceDetails(n));
    });
    box.append(diagram);
    const edges = map.edges.filter(e => selected.has(e.source) || selected.has(e.target));
    edges.forEach(e => {
      const edge = document.createElement('div'); edge.className = 'edge';
      edge.append(button(e.source, () => explore(map, entry.stage, e.source), 'chip'));
      edge.append(text('span', e.directed ? ' → ' : ' ↔ '));
      edge.append(button(e.target, () => explore(map, entry.stage, e.target), 'chip'));
      edge.append(text('p', e.description));
      edge.append(text('p', 'Extracted connection · ID ' + e.id + ' · chunks ' + (e.source_ids.join(', ') || 'unavailable'), 'relation-label'));
      box.append(edge);
    });
    if (!edges.length) box.append(text('p', 'No evidence-linked connection between these displayed components is available in this map.', 'hint'));
    if (!ids.length) box.append(text('p', 'The graph did not supply a supported component for this stage.', 'hint'));
    container.append(box);
  }
  function explore(map, stage, entity) {
    if (busy) return;
    current().messages.push({ kind: 'diagram', map, stage, entity }); save(); renderMessages();
    $('messages').lastElementChild?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }
  function renderMessages() {
    $('messages').replaceChildren();
    current().messages.forEach(entry => {
      if (entry.kind === 'diagram') { displayExploration(entry, $('messages')); return; }
      const box = card(entry.kind === 'user' ? 'You' : 'Graph Oracle');
      if (entry.kind === 'user') box.classList.add('user');
      if (entry.kind === 'user' && entry.files?.length) box.append(text('p', 'Attached: ' + entry.files.join(', '), 'files-note'));
      box.append(text('p', entry.text));
      if (entry.kind === 'ask') {                      // guided question, drawn like the classic Oracle's card
        box.classList.add('ask'); box.replaceChildren();
        const meta = document.createElement('div'); meta.className = 'ask-meta';
        meta.append(text('span', entry.action === 'clarify' ? 'Pick a direction' : 'A quick question', 'ask-label'));
        if (entry.asked) meta.append(text('span', 'Question ' + entry.asked + ' of ' + (entry.max || 2) + ' max', 'ask-count'));
        box.append(meta, text('p', entry.text));
        if (entry === current().messages.at(-1)) {     // only the open question is answerable
          const row = document.createElement('div'); row.className = 'ask-options';
          (entry.options || []).forEach(option => row.append(button(option, () => ask(option), 'ask-opt')));
          row.append(button('Not sure', () => ask('Not sure'), 'ask-opt quiet'));
          row.append(button('Just answer →', () => ask(entry.question || 'Just answer with what you have.', true), 'ask-skip'));
          box.append(row, text('p', 'Or type your own answer below.', 'ask-hint'));
        }
        $('messages').append(box); return;
      }
      if (entry.topic) box.insertBefore(text('p', 'Understood as: ' + entry.topic, 'understood'), box.children[1] || null);
      if (entry.detail) {                              // supporting detail stays folded, like the classic Oracle
        const more = document.createElement('details'); more.className = 'answer-detail';
        more.append(text('summary', 'Expand answer'));
        entry.detail.split(/\n\s*\n/).forEach(part => part.trim() && more.append(text('p', part.trim())));
        box.append(more);
      }
      if (entry.fileNote) box.append(text('p', entry.fileNote, 'files-note'));
      if (entry.shortened) box.append(text('p', 'This answer was shortened: the full reply ran over its length limit. Ask about one part of it for more detail.', 'beyond-note'));
      if (entry.directions?.length) {                  // a broad request: the other directions, one tap away
        const row = document.createElement('div'); row.className = 'ask-options';
        entry.directions.forEach(option => row.append(button(option, () => ask(option), 'ask-opt')));
        box.append(text('p', 'Narrow this down:', 'ask-hint'), row);
      }
      if (entry.supplemented) box.append(text('p', 'Beyond the graph: statements without a [citation] come from general flavour-chemistry knowledge, not from the graph\'s papers'
        + (entry.note ? ' (' + entry.note + ').' : '.'), 'beyond-note'));
      const cited = (entry.papers || []).filter(p => p.cited);
      if (cited.length) {                              // the numbers in the text stand for these papers
        const list = document.createElement('details'); list.className = 'answer-papers'; list.open = true;
        list.append(text('summary', 'Papers cited · ' + cited.length));
        cited.forEach(p => {
          const row = text('p', '[' + p.id + '] ' + p.title + ([p.journal, p.year].filter(Boolean).length ? ' (' + [p.journal, p.year].filter(Boolean).join(', ') + ')' : ''));
          if (/^https?:\/\//.test(p.url || '')) { const a = text('a', 'Open'); a.href = p.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; row.append(' ', a); }
          list.append(row);
        });
        box.append(list);
      }
      if (entry.evidence?.length) {
        const details = document.createElement('details'); details.append(text('summary', 'Graph evidence · ' + entry.evidence.length + ' records'));
        entry.evidence.forEach(n => details.append(sourceDetails(n))); box.append(details);
      }
      if (entry.map) box.append(button('Explore this map', () => { current().messages.push({kind:'diagram',map:entry.map,stage:entry.map.focus}); save(); renderMessages(); }));
      $('messages').append(box);
    });
    if (busy) {                                        // the graph is being searched / the model is reasoning
      const wait = card('Graph Oracle'); wait.classList.add('waiting'); wait.setAttribute('aria-busy', 'true');
      const row = document.createElement('div'); row.className = 'kg-cooking';
      const glyph = text('span', GLYPHS[0], 'kg-glyph'); glyph.setAttribute('aria-hidden', 'true');
      row.append(glyph, text('span', cookingVerb() + '…', 'kg-verb'), text('span', loadingMeta(), 'kg-meta')); wait.append(row);
      $('messages').append(wait); wait.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }
  function fork(map) { if (busy) return; forkMap = map; $('forkTitle').textContent = map.title; $('forkQuestion').value = ''; $('forkDialog').showModal(); }
  function renderRail() {
    const map = railMap(), latest = currentMap(); $('stages').replaceChildren(); $('previousMaps').replaceChildren();
    $('mapEmpty').hidden = !!map; $('mapTools').hidden = !map || (latest && map.id !== latest.id);   // refine/feedback act on the current map only
    $('mapTitle').textContent = map?.title || 'Start with an ingredient';
    if (map && map.id !== seenMapId && $('workspace')?.classList.contains('map-closed')) $('mapDot').hidden = false;   // a new map is waiting behind the tab
    if (map && !$('workspace')?.classList.contains('map-closed')) seenMapId = map.id;
    if (map) {
      // Shared rail (process-map.js): a step toggles blue, a component opens a short info card in the rail.
      // The rail follows the conversation but never writes into it.
      window.MCProcessMap.render($('stages'), map, {});
      $('revision').textContent = 'Graph ' + map.graph_version.slice(0,8) + ' · feedback revision ' + map.feedback_revision;
    }
    if (map && latest && map.id !== latest.id) {                       // looking at an earlier map: one click back
      $('stages').prepend(button('← Back to the current map', () => { viewing = null; renderRail(); }, 'rail-back'));
    }
    const previous = current().maps.filter(m => !map || m.id !== map.id).reverse();
    previous.forEach(old => {
      const details = document.createElement('details'); details.className = 'previous-map';
      details.append(text('summary', old.title));
      details.append(text('p', old.question, 'hint'));
      details.append(button('Show in this panel', () => { viewing = old.id; renderRail(); }));
      details.append(button('Ask in a new chat', () => fork(old))); $('previousMaps').append(details);
    });
  }
  function render() {
    $('chatList').replaceChildren();
    chats.slice().reverse().forEach(c => {
      const b = button(c.title, () => { if (busy) return; activeId=c.id; viewing=null; render(); });
      if(c.id===activeId)b.setAttribute('aria-current','true'); $('chatList').append(b);
    });
    renderMessages(); renderRail();
  }
  async function request(action, body) {
    const response = await fetch('/api/graph-oracle/' + action, { method: 'POST', credentials: 'same-origin', headers: {'Content-Type':'application/json','X-KG-Session':session}, body:JSON.stringify(body) });
    if (!response.ok) { const e=await response.json().catch(()=>({})); throw Error(e.error || 'Graph request failed ('+response.status+').'); }
    return response.json();
  }
  // Loading phases: what the server is doing, roughly, by elapsed time (one request covers all of it).
  const PHASES = [[0, 'Searching the knowledge graph…'], [3, 'Reading the evidence…'], [9, 'Reasoning over the records…'],
                  [25, 'Still working. A careful answer can take up to a minute…']];
  // Working animation in kitchen terms: a spinning glyph, a verb that changes every few seconds, the seconds so
  // far and (smaller) what the server is really doing.
  const GLYPHS = ['·', '✢', '✳', '✶', '✻', '✽', '✻', '✶', '✳', '✢'];
  const VERBS = ['Marinating', 'Searing', 'Flipping', 'Sizzling', 'Basting', 'Simmering', 'Browning', 'Juicing', 'Seasoning',
                 'Grilling', 'Caramelizing', 'Smoking', 'Roasting', 'Reducing', 'Tenderizing', 'Resting', 'Plating'];
  const calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let loadingStart = 0, loadingTimer = null, verbOrder = [], tick = 0;
  function loadingLabel() {
    const s = (Date.now() - loadingStart) / 1000; let label = PHASES[0][1];
    PHASES.forEach(([t, l]) => { if (s >= t) label = l; }); return label;
  }
  function cookingVerb() { return verbOrder[Math.floor((Date.now() - loadingStart) / 2600) % verbOrder.length] || VERBS[0]; }
  function loadingMeta() { return '(' + Math.floor((Date.now() - loadingStart) / 1000) + 's · ' + loadingLabel().replace(/…$/, '').toLowerCase() + ')'; }
  function startLoading() {
    loadingStart = Date.now(); tick = 0; clearInterval(loadingTimer);
    verbOrder = VERBS.slice().sort(() => Math.random() - 0.5);
    loadingTimer = setInterval(() => {
      const box = document.querySelector('.message.waiting .kg-cooking'); if (!box) return;
      tick++;
      if (!calm) box.querySelector('.kg-glyph').textContent = GLYPHS[tick % GLYPHS.length];
      const verb = cookingVerb() + '…', el = box.querySelector('.kg-verb');
      if (el.textContent !== verb) el.textContent = verb;
      box.querySelector('.kg-meta').textContent = loadingMeta();
    }, 140);
  }
  function stopLoading() { clearInterval(loadingTimer); loadingTimer = null; }
  // Research logs go through the platform page that embeds this module (same origin); standalone = no logging.
  function research() { try { const host = window.parent !== window ? window.parent : window; return host.MCResearch && host.MCResearch.startGraph ? host.MCResearch : null; } catch (_) { return null; } }
  function logged(fn) { try { return fn(); } catch (_) { return null; } }   // logging never breaks the Oracle
  async function run(action, body, userText) {
    if (busy) return;
    startLoading();
    const chatKey = current().id, log = research();
    const turn = log ? logged(() => log.startGraph(userText, chatKey, { skip: body.skip === true })) : null;
    busy=true; $('ask').disabled=true; $('revise').disabled=true; $('newChat').disabled=true;
    const chat=current();
    chat.messages.push({kind:'user',text:userText,files:body.file_names||[]}); delete body.file_names; if(chat.title==='New exploration')chat.title=userText.slice(0,55);
    render(); $('requestStatus').textContent='';
    try {
      const result=await request(action,body);
      if(result.ask){
        chat.carryFiles = body.file_ids || [];           // the files stay with the question until it is answered
        chat.messages.push({kind:'ask',text:result.ask.question,options:result.ask.options,why:result.ask.why,question:body.question,
                            action:result.ask.action,asked:result.ask.asked,max:result.ask.max});
        $('requestStatus').textContent='One short question first, so the graph is searched for the right thing.';
        if (turn) logged(() => log.finishGraph(turn, { status:'clarification', ask_action:result.ask.action, ask_options:result.ask.options,
          answer:result.ask.question+'\nOptions: '+(result.ask.options||[]).join(' | ')+' | Not sure | Just answer',
          topic:result.ask.topic, search_phrase:result.ask.search, question_type:result.ask.intent, parameters:result.ask.params }));
        return;
      }
      chat.messages.push({kind:'answer',text:result.answer,detail:result.answer_detail||'',evidence:result.evidence,map:result.map,papers:result.references||[],
                          supplemented:result.supplemented===true,note:result.supplement_note||'',topic:(result.brief&&result.brief.topic)||'',
                          shortened:result.shortened===true,directions:Array.isArray(result.directions)?result.directions.slice(0,4):[],
                          fileNote:(body.file_ids||[]).length ? ((result.files||[]).length ? 'Read with this answer: ' + result.files.map(f => f.name).join(', ')
                                    : 'The attached file could not be read for this answer.') : ''});
      chat.carryFiles = [];
      if(result.map){chat.maps.push(result.map);viewing=null;}
      if (turn) logged(() => log.finishGraph(turn, { status:'complete', answer:result.answer, answer_detail:result.answer_detail,
        entity_ids:(result.evidence||[]).map(n => n.id), evidence_count:(result.evidence||[]).length, retrieval:result.retrieval,
        topic:result.brief&&result.brief.topic, search_phrase:result.brief&&result.brief.search, question_type:result.brief&&result.brief.question_type,
        parameters:result.brief&&result.brief.parameters, supplemented:result.supplemented, supplement_note:result.supplement_note,
        map_id:result.map&&result.map.id, map_title:result.map&&result.map.title, map_stages:result.map&&result.map.stages,
        graph_version:result.graph_version || (result.map&&result.map.graph_version) }));
      if (log && action==='feedback') logged(() => log.graphFeedback({ chatKey, category:'map', map_id:body.map_id,
        rating: body.comment==='This map is useful as shown.' ? 'helpful' : null,
        comment: body.comment==='This map is useful as shown.' ? '' : body.comment, entity_ids: body.entity_ids }));
      if(action==='feedback'){refreshStatus();feedbackRequest=null;$('feedback').value='';$('feedbackForm').hidden=true;}
      $('requestStatus').textContent=result.map ? 'Answer and process map ready.' : 'Answer ready. No ingredient map was created.';
    } catch(e){ $('requestStatus').textContent=e.message;
      if (turn) logged(() => log.finishGraph(turn, { status:'failed', error_code: e instanceof TypeError ? 'network' : /unavailable|credential/i.test(e.message) ? 'model_unavailable' : 'unknown' })); }
    finally { stopLoading(); busy=false; $('ask').disabled=false;$('revise').disabled=false;$('newChat').disabled=false;save();render();
      $('messages').lastElementChild?.scrollIntoView({ behavior: 'smooth', block: 'start' }); }   // show the newest card from its top
  }
  // The conversation so far, in the shape the guided step reads (same contract as the classic Oracle's /api/ask).
  function history() {
    return current().messages.filter(m => m.kind === 'user' || m.kind === 'ask' || m.kind === 'answer').slice(-24).map(m =>
      m.kind === 'user' ? {role:'user', content:String(m.text||'').slice(0,4000)}
                        : {role:'assistant', kind:m.kind, content:String(m.text||'').slice(0,4000)});
  }
  function ask(q, skip) {
    if (!q || busy) return;
    const map = currentMap(), past = history();          // history BEFORE this turn is added by run()
    if (attached.some(a => a.pending)) { $('requestStatus').textContent = 'Wait for the file to finish uploading.'; return; }
    const ready = attached.filter(a => a.file_id), chat = current();
    const ids = [...new Set([...(chat?.carryFiles || []), ...ready.map(a => a.file_id)])].slice(0, uploadLimits.max_files || 3);
    attached = []; renderAttached();
    const body = {question:q, map_id:map?.id, guided:true, history:past, skip:!!skip};
    if (ids.length) { body.file_ids = ids; body.conversation_id = chat?.id || ''; body.file_names = ready.map(a => a.name); }
    run('ask', body, skip ? 'Just answer' : q);
  }
  // ---- attached files: sent to the server as soon as they are picked; the question then names them ----
  let attached = [], uploadLimits = {max_files: 3};
  function renderAttached() {
    const row = $('attachRow'); row.replaceChildren();
    attached.forEach(a => {
      const chip = document.createElement('span'); chip.className = 'attach-chip';
      chip.append(text('span', a.name, 'name'), text('span', a.pending ? 'uploading…' : 'attached', 'state'));
      const x = button('×', () => { attached = attached.filter(v => v !== a); renderAttached(); }); x.setAttribute('aria-label', 'Remove ' + a.name);
      chip.append(x); row.append(chip);
    });
    row.hidden = !attached.length;
  }
  async function uploadFile(file) {
    const entry = {name: file.name, pending: true}; attached.push(entry); renderAttached();
    try {
      const response = await fetch('/api/oracle/uploads', { method: 'POST', credentials: 'same-origin', body: file,
        headers: {'Content-Type': 'application/octet-stream', 'X-File-Name': encodeURIComponent(file.name), 'X-Oracle': 'graph',
                  'X-KG-Session': session, 'X-Conversation-Id': encodeURIComponent(current()?.id || '')} });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw Error(data.error || 'The file could not be uploaded (' + response.status + ').');
      entry.pending = false; entry.file_id = data.file_id; $('requestStatus').textContent = '';
    } catch (e) { attached = attached.filter(v => v !== entry); $('requestStatus').textContent = e.message; }
    renderAttached();
  }
  $('attach').addEventListener('click', () => { if (!busy) $('fileInput').click(); });
  $('fileInput').addEventListener('change', e => {
    const room = (uploadLimits.max_files || 3) - attached.length, picked = [...(e.target.files || [])];
    if (picked.length > room) $('requestStatus').textContent = 'Up to ' + (uploadLimits.max_files || 3) + ' files per question.';
    picked.slice(0, Math.max(0, room)).forEach(uploadFile); e.target.value = '';
  });
  fetch('/api/oracle/uploads/config', {credentials: 'same-origin'}).then(r => r.ok ? r.json() : {}).then(c => {
    if (c && c.enabled) { uploadLimits = c; $('attach').hidden = false; }
  }).catch(() => {});
  $('questionForm').addEventListener('submit',e=>{e.preventDefault();const q=$('question').value.trim();if(!q||busy)return;$('question').value='';ask(q);});
  $('newChat').addEventListener('click',()=>newChat());
  function setMapOpen(open) {
    $('workspace').classList.toggle('map-closed', !open); $('mapShow').setAttribute('aria-expanded', String(open));
    if (open) { $('mapDot').hidden = true; seenMapId = (railMap() || {}).id || seenMapId; $('mapHide').focus(); } else $('mapShow').focus();
  }
  $('mapShow').addEventListener('click', () => setMapOpen(true));
  $('mapHide').addEventListener('click', () => setMapOpen(false));
  $('mapHelpful').addEventListener('click', () => {
    const map = currentMap();
    if (!map || busy) return;
    run('feedback', {map_id:map.id, comment:'This map is useful as shown.', request_id:crypto.randomUUID()}, 'This map is useful as shown.');
  });
  $('feedbackOpen').addEventListener('click',()=>{$('feedbackForm').hidden=!$('feedbackForm').hidden;});
  $('feedbackForm').addEventListener('submit',e=>{e.preventDefault();const map=currentMap(),comment=$('feedback').value.trim();if(!map||!comment||busy)return;feedbackRequest ||= crypto.randomUUID();run('feedback',{map_id:map.id,comment,request_id:feedbackRequest},'Refine this map: '+comment);});
  $('feedback').addEventListener('input',()=>{feedbackRequest=null;});
  $('forkCancel').addEventListener('click',()=>$('forkDialog').close());
  $('forkForm').addEventListener('submit',e=>{e.preventDefault();const q=$('forkQuestion').value.trim();if(!q)return;const context=forkMap;$('forkDialog').close();newChat(context);run('ask',{question:q,map_id:context.id,guided:true,history:[]},q);});
  if(chats.length){activeId=chats.at(-1).id;render();}else newChat();
  function refreshStatus() {
    return fetch('/api/graph-oracle/status',{credentials:'same-origin'}).then(r=>r.json()).then(s=>{
    const count=(n,label)=>typeof n==='number' ? n.toLocaleString()+' '+label+' · ' : '';   // the hosted graph reports entities and papers; a local file entities and connections
    const message=s.ready ? count(s.nodes,'entities')+count(s.connections_known===false ? null : s.connections,'connections')+count(s.papers,'papers')+(s.source==='hosted_lightrag_graph'?'hosted LightRAG sandbox':'local LightRAG graph')+(s.retrieval==='lightrag_query'?' · search by meaning':'')+(s.graph_truncated?' · PARTIAL (graph read was truncated)':'')+(s.staging_log===true?' · staging: questions asked here are saved for the team':'') : s.message || 'Graph service unavailable.';
    $('connection').textContent=message;$('graphStatus').textContent=message;
    // Button to the graph's own viewer (opens in a new tab). Only an https address supplied by the server is used.
    const link=$('graphExplorer'), target=s.ready && typeof s.explorer_url==='string' && /^https:\/\//.test(s.explorer_url) ? s.explorer_url : '';
    if(target){ link.href=target; link.title='Opens '+new URL(target).host+' in a new tab'; }
    link.hidden=!target;
    const sync=s.feedback_sync;
    $('syncStatus').textContent=sync ? sync.message+' '+sync.synced+' contributions synchronized'+(sync.pending ? ', '+sync.pending+' pending.' : '.') : 'Feedback connection unavailable.';
    if(!s.ready){$('ask').disabled=true;$('requestStatus').textContent='Connect the graph before asking a question.';}
  }).catch(()=>{$('connection').textContent='Graph service unavailable.';$('graphExplorer').hidden=true;$('ask').disabled=true;});
  }
  refreshStatus();
  setInterval(() => { if (!document.hidden && !busy) refreshStatus(); }, 15000);
})();
