/* Last updated: 2026-10-29 · Codex · automatic post-login demo start plus optional-mode privacy regressions. */
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const SOURCE = process.env.RESEARCH_HTML || 'app/meatcode_mockup.html';
const ROOT = process.env.RESEARCH_ROOT || path.resolve(__dirname,'..');
const PRIVATE = 'PRIVATE_QUESTION_AND_ANSWER_9287';
const COMMENT = 'EXPLICIT_FEEDBACK_COMMENT_2859';
(async function(){
 const browser = await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_EXECUTABLE ? {executablePath:process.env.PLAYWRIGHT_EXECUTABLE}: {})});
 try {
 async function fixture(options={}) {
  const context=options.context||await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage();
  const records=[],errors=[];let outcome='success',withdrawFails=false,nameFails=false;
  page.on('pageerror',e=>errors.push(e.message));
  if(options.seed)await page.addInitScript(seed=>{for(const [k,v] of Object.entries(seed))sessionStorage.setItem(k,v);},options.seed);
  if(options.oldConsent)await context.addInitScript(()=>sessionStorage.setItem('mc_research_consent_v1','2026-10-28:yes'));
  if(options.pending)await context.addInitScript(()=>sessionStorage.setItem('mc_research_withdraw_pending_v1','910fe0c3-1ef3-4d0b-8f13-39c55f2e4f76'));
  await page.route('**/*',async route=>{
   const req=route.request(),u=new URL(req.url());
   if(u.pathname==='/app/vendor/posthog/posthog.js') {
    records.push({kind:'ph-sdk'});if(options.blockPosthog)return route.abort();
    if(options.delayPosthog)await new Promise(r=>setTimeout(r,options.delayPosthog));
    return route.fulfill({contentType:'application/javascript',body:`window.__phEvents=[];window.posthog={init:function(token,config){window.__phToken=token;window.__phConfig=config;window.__phInitCount=(window.__phInitCount||0)+1;return this},capture:function(name,properties){if(window.__phOptedOut)return;var candidate={uuid:crypto.randomUUID(),event:name,properties:Object.assign({token:window.__phToken,distinct_id:'BAD_ACCOUNT_ID',$current_url:location.href,$referrer:'${PRIVATE}',$user_agent:'${PRIVATE}',$lib:'web',$lib_version:'1.442.0',$set:{email:'${PRIVATE}'}},properties),timestamp:new Date(),$set:{email:'${PRIVATE}'}};var clean=window.__phConfig.before_send(candidate);if(clean)window.__phEvents.push(clean)},opt_out_capturing:function(){window.__phOptedOut=true}};`});
   }
   if(u.hostname==='www.clarity.ms') {
    records.push({kind:'sdk',url:u.href});
    return route.fulfill({contentType:'text/javascript',body:'window.__maskAtSDK = document.body.getAttribute("data-clarity-mask"); window.__clarityCalls=(window.clarity.q||[]).map(function(x){return Array.from(x)}); window.clarity=function(){window.__clarityCalls.push(Array.from(arguments))};'});
   }
   if(u.hostname!=='127.0.0.1')return route.abort();
   if(u.pathname==='/api/research/config' && options.unauthorized)return route.fulfill({status:401,body:'Authentication required.'});
   if(u.pathname==='/api/research/config')return route.fulfill({contentType:'application/json',body:JSON.stringify({enabled:options.enabled!==false,demo_mode:options.demo===true,environment:options.environment||'prod',clarity_project_id:options.noClarity?'':'z4upnrbddu',posthog:options.noPosthog?{enabled:false}:{enabled:true,project_token:'phc_fixture_public',api_host:'https://eu.i.posthog.com'},consent_version:options.demo?'2026-10-29-demo-v1':'2026-10-29-journey-v1',retention_days:90})});
   if(u.pathname.startsWith('/api/research/')) {
    records.push({kind:'post',path:u.pathname,body:req.postDataJSON(),headers:req.headers()});
    return route.fulfill({status:(u.pathname.endsWith('/withdraw') && withdrawFails)||(u.pathname.endsWith('/name') && nameFails) ? 503 : 200,contentType:'application/json',body:'{"ok":true}'});
   }
   if(u.pathname==='/api/ask') {
    if(outcome==='network')return route.abort('failed');
    if(outcome==='http401')return route.fulfill({status:401,body:'session expired'});
    const body=outcome==='sse-error' ? 'event: error\ndata: model unavailable '+PRIVATE+'\n\nevent: done\ndata: {}\n\n' : outcome==='missingdone' ? 'event: status\ndata: answering\n\n' : 'event: sources\ndata: [{"id":1,"title":"'+PRIVATE+'"}]\n\nevent: chunk\ndata: '+PRIVATE+'\n\nevent: done\ndata: {}\n\n';
    return route.fulfill({contentType:'text/event-stream',body});
   }
   if(u.pathname==='/api/version')return route.fulfill({contentType:'application/json',body:JSON.stringify({env:options.environment||'prod'})});
   if(u.pathname==='/api/flags')return route.fulfill({contentType:'application/json',body:JSON.stringify({live_testing_dashboard:options.dashboard!==false})});
   if(u.pathname.startsWith('/api/'))return route.fulfill({contentType:'application/json',body:'{"ok":true,"rows":[],"totals":{},"phase_topics":[]}'});
   const file=u.pathname==='/app/assets/user-research.js'&&process.env.RESEARCH_CLIENT_JS?process.env.RESEARCH_CLIENT_JS:u.pathname==='/'?path.resolve(ROOT,SOURCE):path.join(ROOT,decodeURIComponent(u.pathname));
   if(fs.existsSync(file)&&fs.statSync(file).isFile())return route.fulfill({contentType:file.endsWith('.js')?'application/javascript':file.endsWith('.html')?'text/html':undefined,body:fs.readFileSync(file)});
   return route.fulfill({status:404,body:''});
  });
  await context.addInitScript(()=>{try{Object.defineProperty(navigator,'webdriver',{get:()=>false,configurable:true});}catch(_){}});
  await page.goto('http://127.0.0.1:18774/'+(options.query || '')+'#oracle');
  await page.waitForFunction(()=>!!window.MCResearch);
  const events=()=>records.filter(r=>r.path==='/api/research/events').flatMap(r=>r.body.events);
  const ask=async value=>{await page.locator('#oracleTextarea').fill(value);await page.locator('#oracleAskBtn').click();await page.waitForFunction(()=>!document.querySelector('#oracleAskBtn').disabled);await page.waitForTimeout(400);};
  return {page,context,records,errors,events,ask,outcome:value=>{outcome=value;},nameFails:value=>{nameFails=value;},withdrawFails:value=>{withdrawFails=value;}};
 }
 const development=await fixture({demo:true,environment:'dev'});await development.page.locator('#oracle .mc-dev-label').waitFor();await development.page.waitForTimeout(250);assert.equal(development.records.length,0,'development cannot collect research even if misconfigured');assert.deepEqual(development.errors,[]);await development.context.close();
 const demo=await fixture({demo:true,environment:'prod'});
 await demo.page.waitForFunction(()=>sessionStorage.getItem('mc_research_consent_v1')==='2026-10-29-demo-v1:yes');
 await demo.page.waitForTimeout(400);
 assert.equal(await demo.page.locator('#mcResearchPanel').isVisible(),false,'demo never opens a blocking modal');
 assert.equal(await demo.page.locator('[data-research-accept]').count(),0);
 assert.equal(await demo.page.locator('[data-research-decline]').count(),0);
 assert(demo.events().some(e=>e.name==='session.started'),'testing starts after authenticated config without a click');
 assert.equal(demo.records.filter(r=>r.path==='/api/research/chat').length,0,'login alone must not fabricate a chat');
 assert.equal(await demo.page.locator('.topbar .mc-toolbench-btn').count(),0);
 assert.equal(await demo.page.locator('#oracle .mc-dashboard-btn').getAttribute('href'),'/research-dashboard');
 assert(await demo.page.locator('#oracle .mc-dashboard-btn').isVisible(),'Dashboard remains visible independently of inventory flag');
 assert.equal(await demo.page.locator('#oracle .mc-dev-label').count(),0,'production must not be labelled development');
 await demo.page.locator('#mcTesterWelcome').waitFor();
 assert.equal(await demo.page.locator('#mcTesterWelcome input').count(),1,'only name is requested');
 await demo.page.keyboard.press('Escape');assert(await demo.page.locator('#mcTesterWelcome').isVisible());
 await demo.page.locator('[name=testerName]').fill('   ');await demo.page.locator('#mcTesterWelcome button').click();
 assert.equal(demo.records.filter(r=>r.path==='/api/research/name').length,0,'blank name is rejected');
 demo.nameFails(true);await demo.page.locator('[name=testerName]').fill('Alex');await demo.page.locator('#mcTesterWelcome button').click();
 await demo.page.waitForFunction(()=>document.querySelector('#mcTesterWelcome [role=status]').textContent.includes('try again'));
 assert.equal(await demo.page.evaluate(()=>JSON.parse(sessionStorage.getItem('mc_research_journey_v1')).tester_label),null,'failed save never marks the session named');
 demo.nameFails(false);await demo.page.locator('#mcTesterWelcome button').click();await demo.page.locator('#mcTesterWelcome').waitFor({state:'hidden'});
 const namedSession=await demo.page.evaluate(()=>sessionStorage.getItem('mc_research_session_v1'));
 await demo.page.reload();await demo.page.waitForTimeout(450);
 assert.equal(await demo.page.evaluate(()=>sessionStorage.getItem('mc_research_session_v1')),namedSession,'reload retains session');
 assert.equal(await demo.page.locator('#mcTesterWelcome').count(),0,'reload retains acknowledged name');
 const clonedStorage=await demo.page.evaluate(()=>Object.fromEntries(Object.entries(sessionStorage)));
 const duplicate=await fixture({demo:true,context:demo.context,seed:clonedStorage});
 await duplicate.page.locator('#mcTesterWelcome').waitFor();
 const duplicateSession=await duplicate.page.evaluate(()=>sessionStorage.getItem('mc_research_session_v1'));
 assert.notEqual(duplicateSession,namedSession,'duplicated tab gets independent session');
 await duplicate.page.locator('[name=testerName]').fill('Alex');await duplicate.page.locator('#mcTesterWelcome button').click();await duplicate.page.locator('#mcTesterWelcome').waitFor({state:'hidden'});
 assert.equal(duplicate.records.find(r=>r.path==='/api/research/name').body.session_id,duplicateSession);
 assert.equal(demo.records.find(r=>r.path==='/api/research/name').body.session_id,namedSession);
 await duplicate.page.close();
 await demo.ask(PRIVATE);
 const demoChats=demo.records.filter(r=>r.path==='/api/research/chat');
 assert(demoChats.some(r=>r.body.question===PRIVATE&&r.body.status==='complete'),'first submitted question and answer captured');
 assert(demoChats.every(r=>r.body.tester_label==='Alex'&&r.body.session_id===namedSession));
 assert(!(JSON.stringify(await demo.page.evaluate(()=>window.__clarityCalls))).includes('Alex'));
 assert(!(JSON.stringify(await demo.page.evaluate(()=>window.__phEvents))).includes('Alex'));
 assert(demoChats.every(r=>r.body.consent_version==='2026-10-29-demo-v1'&&r.body.full_chat_consent===true));
 assert(demo.events().some(e=>e.name==='session.started'));
 assert.equal(await demo.page.locator('#mcResearchPanel,.mc-testing-settings').count(),0);
 assert.equal(await demo.page.locator('#mcResearchButton').evaluate(el=>el.tagName),'SPAN');
 assert.deepEqual(demo.errors,[]);await demo.context.close();
 const demoOff=await fixture({demo:true,enabled:false});await demoOff.ask(PRIVATE);assert.equal(demoOff.records.length,0);await demoOff.context.close();
 const signedOut=await fixture({demo:true,unauthorized:true});await signedOut.ask(PRIVATE);assert.equal(signedOut.records.length,0,'failed login cannot activate testing');await signedOut.context.close();
 const history=await fixture({enabled:false,environment:'prod',dashboard:false});
 await history.page.waitForTimeout(200);assert.equal(await history.page.locator('#oracle .mc-dashboard-btn').isVisible(),false,'OFF hides production navigation');
 await history.ask('DELETE_CURRENT_CHAT_FIXTURE');
 const currentId=await history.page.evaluate(()=>oracleActiveId);
 const deleteButton=history.page.locator('#oracle [data-del-id="'+currentId+'"]');
 assert(await deleteButton.isVisible(),'delete is visible without hover');
 await deleteButton.focus();await history.page.keyboard.press('Enter');
 assert.equal(await history.page.locator('#oracle [data-chat-id="'+currentId+'"]').count(),0);
 assert(await history.page.locator('#oracleThread .oracle-empty-state').isVisible(),'active deletion returns to welcome state');
 assert.equal(await history.page.evaluate(()=>oracleActiveId),null);
 assert(!(await history.page.locator('#oracleThread').innerText()).includes('DELETE_CURRENT_CHAT_FIXTURE'));
 assert(!(await history.page.evaluate(()=>localStorage.getItem('mc_oracle_history_v1'))).includes(currentId));
 await history.ask('DELETE_PINNED_FIXTURE');
 const pinnedId=await history.page.evaluate(()=>oracleActiveId);
 await history.page.evaluate(id=>mcToggleOracleChatPin(id),pinnedId);
 await history.page.locator('#oraclePinnedList [data-del-id="'+pinnedId+'"]').click();
 assert.equal(await history.page.locator('#oraclePinnedList [data-chat-id="'+pinnedId+'"]').count(),0);
 await history.page.reload();await history.page.waitForTimeout(300);
 assert.equal(await history.page.locator('#oracle [data-chat-id="'+currentId+'"]').count(),0,'deleted chat stays deleted after reload');
 assert.equal(await history.page.locator('.mc-dev-label').count(),0,'production must not show DEV');
 await history.context.close();
 const f=await fixture();
 await f.page.locator('#mcResearchPanel').waitFor();
 assert.equal(f.records.length,0,'no SDK or research POST before opt-in');
 assert.equal(await f.page.evaluate(()=>window.MCResearch.startOracle()),null);
 await f.page.locator('[data-research-close]').click();
 await f.ask(PRIVATE);
 assert.equal(f.records.length,0,'unconsented Oracle request produces no research events');
 await f.page.locator('#mcResearchButton').click();await f.page.locator('[data-research-accept]').click();
 await f.page.waitForFunction(()=>window.__maskAtSDK==='true');
 assert.equal(await f.page.locator('[data-clarity-unmask]').count(),0);
 assert.equal(await f.page.locator('[name=rating]').inputValue(),'','rating requires explicit selection');
 await f.page.locator('[data-research-close]').click();await f.ask(PRIVATE);
 let completed=f.events().filter(e=>e.name==='oracle.completed');assert.equal(completed.length,1);assert.equal(completed[0].properties.source_count,1);
 f.outcome('sse-error');await f.ask(PRIVATE);assert.equal(f.events().filter(e=>e.name==='oracle.completed').length,1,'SSE error followed by done cannot count success');
 assert.equal(f.events().filter(e=>e.name==='oracle.failed').at(-1).properties.error_code,'model_unavailable');
 f.outcome('http401');await f.ask(PRIVATE);assert.equal(f.events().filter(e=>e.name==='oracle.failed').at(-1).properties.error_code,'session_expired');
 f.outcome('network');await f.ask(PRIVATE);assert.equal(f.events().filter(e=>e.name==='oracle.failed').at(-1).properties.error_code,'network');
 f.outcome('missingdone');await f.ask(PRIVATE);assert.equal(f.events().filter(e=>e.name==='oracle.failed').at(-1).properties.error_code,'unknown');
 await f.page.locator('#mcResearchButton').click();await f.page.locator('[name=rating]').selectOption('helpful');await f.page.locator('[name=comment]').fill(COMMENT);await f.page.locator('#mcResearchPanel [type=submit]').click();await f.page.waitForTimeout(400);
 const feedback=f.records.find(r=>r.path==='/api/research/feedback');assert.equal(feedback.body.comment,COMMENT);assert.equal(feedback.body.consent,true);
 assert(!JSON.stringify(f.events()).includes(PRIVATE));assert(!JSON.stringify(f.events()).includes(COMMENT));
 const ph=await f.page.evaluate(()=>({events:window.__phEvents,initCount:window.__phInitCount,config:{defaults:window.__phConfig.defaults,persistence:window.__phConfig.persistence,profiles:window.__phConfig.person_profiles,autocapture:window.__phConfig.autocapture,pageview:window.__phConfig.capture_pageview,recording:window.__phConfig.disable_session_recording,flags:window.__phConfig.advanced_disable_flags}}));
 assert.equal(ph.initCount,1);assert.equal(ph.config.defaults,'2026-08-30');assert.equal(ph.config.persistence,'memory');assert.equal(ph.config.profiles,'never');assert.equal(ph.config.autocapture,false);assert.equal(ph.config.pageview,false);assert.equal(ph.config.recording,true);assert.equal(ph.config.flags,true);
 assert(!JSON.stringify(ph.events).includes(PRIVATE));assert(!JSON.stringify(ph.events).includes(COMMENT));assert(!JSON.stringify(ph.events).includes('BAD_ACCOUNT_ID'));assert(!JSON.stringify(ph.events).includes('$current_url'));assert(ph.events.every(e=>e.uuid&&e.properties.token==='phc_fixture_public'));assert(ph.events.some(e=>e.event==='feedback.submitted'&&e.properties.rating==='helpful'));
 const clarity=await f.page.evaluate(()=>window.__clarityCalls);assert(!JSON.stringify(clarity).includes(PRIVATE));assert(!JSON.stringify(clarity).includes(COMMENT));assert(clarity.some(x=>x[0]==='event'&&x[1]==='oracle.failed'));assert(clarity.some(x=>x[0]==='identify'&&x[1]===feedback.body.user_ref));
 const sid=feedback.body.session_id;assert(!JSON.stringify(ph.events).includes(sid),'first-party deletion ID must not enter PostHog');assert(!JSON.stringify(clarity).includes(sid),'first-party deletion bearer ID must never go to Microsoft');
 for(const r of f.records.filter(r=>r.kind==='post')){assert.equal(r.headers['x-meatcode-research'],'1');assert.equal(r.headers['content-type'],'application/json');assert(!JSON.stringify(r.body).includes(PRIVATE));if(r.body.events)assert(r.body.events.length<=20);}
 f.withdrawFails(true);await f.page.locator('[data-research-stop]').click();await f.page.waitForTimeout(200);
 assert.equal(await f.page.evaluate(()=>window.MCResearch.startOracle()),null);assert.equal(await f.page.evaluate(()=>sessionStorage.getItem('mc_research_session_v1')),null);
 assert(await f.page.locator('[data-research-stop]').isVisible());
 f.withdrawFails(false);await f.page.locator('[data-research-stop]').click();await f.page.waitForTimeout(500);
 const lastWithdraw=f.records.map(r=>r.path).lastIndexOf('/api/research/withdraw');
 assert.equal(f.records.slice(lastWithdraw+1).filter(r=>r.kind==='post'||r.kind==='sdk'||r.kind==='ph-sdk').length,0,'no SDK reload or future collection after withdrawal');
 assert.equal(await f.page.evaluate(()=>sessionStorage.getItem('mc_research_withdraw_pending_v1')),null);
 assert.deepEqual(f.errors,[]);await f.context.close();
 const sharedContext=await browser.newContext({viewport:{width:1440,height:1000}});
 const tabA=await fixture({context:sharedContext,noPosthog:true});await tabA.page.locator('[data-research-accept]').click();await tabA.page.waitForTimeout(300);
 const tabB=await fixture({context:sharedContext,noPosthog:true});await tabB.page.locator('[data-research-accept]').click();await tabB.page.waitForTimeout(300);
 const tabAEvent=tabA.records.find(r=>r.path==='/api/research/events').body,tabBEvent=tabB.records.find(r=>r.path==='/api/research/events').body;
 assert.equal(tabAEvent.user_ref,tabBEvent.user_ref,'same browser context shares one research user across tabs');
 assert.notEqual(tabAEvent.session_id,tabBEvent.session_id,'each tab retains a separate research session');
 const tabAClarity=await tabA.page.evaluate(()=>window.__clarityCalls),tabBClarity=await tabB.page.evaluate(()=>window.__clarityCalls);
 assert(tabAClarity.some(x=>x[0]==='identify'&&x[1]===tabAEvent.user_ref));assert(tabBClarity.some(x=>x[0]==='identify'&&x[1]===tabAEvent.user_ref));
 assert.deepEqual(tabA.errors,[]);assert.deepEqual(tabB.errors,[]);await sharedContext.close();
 const disabled=await fixture({enabled:false});await disabled.page.waitForTimeout(200);assert.equal(disabled.records.length,0);assert.equal(await disabled.page.locator('#mcResearchButton').count(),0);await disabled.context.close();
 const unsafe=await fixture({query:'?question=PRIVATE_URL_VALUE'});await unsafe.page.locator('[data-research-accept]').click();await unsafe.page.waitForTimeout(300);assert.equal(unsafe.records.filter(r=>r.kind==='sdk').length,0);assert(unsafe.page.url().includes('PRIVATE_URL_VALUE'),'integration must not rewrite user URL');await unsafe.context.close();
 const old=await fixture({oldConsent:true});await old.page.locator('#mcResearchPanel').waitFor();assert.equal(old.records.length,0,'Oct28 consent must not resume after provider change');await old.context.close();
 const absent=await fixture({noPosthog:true});await absent.page.locator('[data-research-accept]').click();await absent.page.waitForTimeout(300);assert.equal(absent.records.filter(r=>r.kind==='ph-sdk').length,0);assert(absent.events().some(e=>e.name==='session.started'));await absent.context.close();
 const blocked=await fixture({blockPosthog:true});await blocked.page.locator('[data-research-accept]').click();await blocked.page.locator('[data-research-close]').click();await blocked.ask(PRIVATE);assert(blocked.events().some(e=>e.name==='oracle.completed'));assert.equal(await blocked.page.evaluate(()=>window.__phInitCount),undefined);await blocked.context.close();
 const race=await fixture({delayPosthog:600,noClarity:true});await race.page.locator('[data-research-accept]').click();await race.page.locator('[data-research-stop]').click();await race.page.waitForTimeout(850);assert.equal(await race.page.evaluate(()=>window.__phInitCount),undefined,'withdraw during SDK loading cannot initialize tracking');assert.equal(await race.page.evaluate(()=>window.MCResearch.startOracle()),null);await race.context.close();
 const pending=await fixture({enabled:false,pending:true});await pending.page.locator('#mcResearchButton').click();assert(await pending.page.locator('[data-research-stop]').isVisible());assert(await pending.page.locator('[data-research-accept]').isDisabled());await pending.page.locator('[data-research-stop]').click();await pending.page.waitForTimeout(200);assert(pending.records.some(r=>r.path==='/api/research/withdraw'));await pending.context.close();
 // Graph Oracle research logs (2026-12-01): the module reports turns through MCResearch; same production/consent gate.
 const kgDev=await fixture({demo:true,environment:'dev'});await kgDev.page.waitForTimeout(250);
 assert.equal(await kgDev.page.evaluate(()=>window.MCResearch.startGraph('burger flavour','chat-1')),null,'development never logs graph turns');
 assert.equal(kgDev.records.length,0);await kgDev.context.close();
 const kg=await fixture({demo:true,environment:'prod'});
 await kg.page.waitForFunction(()=>sessionStorage.getItem('mc_research_consent_v1')==='2026-10-29-demo-v1:yes');await kg.page.waitForTimeout(400);
 await kg.page.evaluate(()=>{
  const first=window.MCResearch.startGraph('burger flavour','chat-1');
  window.MCResearch.finishGraph(first,{status:'clarification',answer:'Which side?\nOptions: a | b',ask_action:'clarify',ask_options:['Maillard and roasted notes','Off-notes'],topic:'burger flavour'});
  const second=window.MCResearch.startGraph('Maillard and roasted notes','chat-1',{skip:false});
  window.MCResearch.finishGraph(second,{status:'complete',answer:'Combine [cysteine] with [ribose].',answer_detail:'Detail.',entity_ids:['cysteine','ribose','cysteine'],evidence_count:27,
   retrieval:'lightrag_query',topic:'roasted notes',search_phrase:'maillard roasted',question_type:'FORMULATION',parameters:[{name:'Target note',value:'roasted',status:'given'}],
   supplemented:true,supplement_note:'Strecker',map_id:crypto.randomUUID(),map_title:'Roasted',map_stages:{Precursors:['cysteine'],Sauces:['x']},graph_version:'abc'});
  window.MCResearch.graphFeedback({chatKey:'chat-1',category:'map',rating:'helpful'});
 });
 await kg.page.waitForTimeout(400);
 const kgPosts=kg.records.filter(r=>r.path==='/api/research/kg-chat').map(r=>r.body);
 assert.deepEqual(kgPosts.map(b=>[b.turn_index,b.status,b.revision]),[[1,'submitted',0],[1,'clarification',1],[2,'submitted',0],[2,'complete',1]]);
 assert.equal(new Set(kgPosts.map(b=>b.conversation_id)).size,1,'one conversation per graph chat');
 assert.equal(kgPosts[1].ask_action,'clarify');assert.deepEqual(kgPosts[1].ask_options,['Maillard and roasted notes','Off-notes']);
 const done=kgPosts[3];
 assert.deepEqual(done.entity_ids,['cysteine','ribose']);assert.equal(done.evidence_count,27);assert.equal(done.topic,'roasted notes');
 assert.equal(done.search_phrase,'maillard roasted');assert.equal(done.supplemented,true);assert.deepEqual(done.map_stages,{Precursors:['cysteine']});
 assert.equal(done.full_chat_consent,true);assert.equal(typeof done.duration_ms,'number');assert.equal(done.answer_detail,'Detail.');
 const kgFeedback=kg.records.filter(r=>r.path==='/api/research/kg-feedback').map(r=>r.body);
 assert.equal(kgFeedback.length,1);assert.equal(kgFeedback[0].rating,'helpful');assert.equal(kgFeedback[0].turn_id,done.turn_id);
 assert.deepEqual(kg.errors,[]);await kg.context.close();
 console.log(JSON.stringify({source:SOURCE,preConsentNoCollection:true,bodyMaskedBeforeSDK:true,oracleSuccessAndSSEFailures:true,feedbackOnlyFirstParty:true,explicitRating:true,withdrawStopsAndRetries:true,browserIdentitySharedAcrossTabs:true,tabSessionsRemainDistinct:true,clarityCustomIdentityAligned:true,disabledNoCollection:true,unsafeURLSkipsSDK:true,pendingDeletionWhenDisabled:true,freshProviderConsent:true,posthogStrictWhitelist:true,posthogMissingOrBlockedSafe:true,posthogOptoutRaceSafe:true,zeroPageErrors:true}));
 } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exit(1);});

