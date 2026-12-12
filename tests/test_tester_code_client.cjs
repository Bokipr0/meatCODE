/* Last updated: 2026-12-12 · Claude (Opus 5.5) · dev list F1/F2: tester code from the personal link (?t=<code>), no name dialog, Oracle events tagged scene oracle, answer time and variant on each turn, Clarity tag. Replaces test_session_name_client.cjs (names are no longer asked or stored). */
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=process.env.NAME_RELEASE_ROOT||path.resolve(__dirname,'..');
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_EXECUTABLE});
try{
 const context=await browser.newContext({viewport:{width:1000,height:760}});const writes=[],errors=[];
 await context.addInitScript(()=>Object.defineProperty(navigator,'webdriver',{get:()=>false}));
 await context.route('**/*',async route=>{
  const req=route.request(),u=new URL(req.url());
  if(u.hostname==='www.clarity.ms')return route.fulfill({contentType:'application/javascript',body:''});
  if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><h1>MeatCODE Oracle</h1><script src="/app/assets/user-research.js"></script></body></html>'});
  if(u.pathname==='/api/research/config')return route.fulfill({json:{enabled:true,demo_mode:true,environment:'prod',consent_version:'2026-10-29-demo-v1',clarity_project_id:'z4upnrbddu',posthog:{enabled:false}}});
  if(u.pathname.startsWith('/api/research/')){writes.push({path:u.pathname,body:req.postDataJSON()});return route.fulfill({json:{ok:true}});}
  const file=path.join(root,u.pathname);if(fs.existsSync(file)&&fs.statSync(file).isFile())return route.fulfill({contentType:'application/javascript',body:fs.readFileSync(file)});
  return route.abort();
 });
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 // A personal link. No #oracle in the address: Oracle events must still be tagged scene oracle.
 await page.goto('http://127.0.0.1:18774/?t=Noga-01');
 await page.waitForFunction(()=>window.MCResearch&&sessionStorage.getItem('mc_research_session_v1'));
 assert.equal(await page.evaluate(()=>location.search),'','the code is taken out of the address');
 assert.equal(await page.evaluate(()=>localStorage.getItem('mc_research_tester_code_v1')),'noga-01');
 await page.waitForTimeout(300);
 assert.equal(await page.locator('#mcTesterWelcome').count(),0,'no name dialog');
 const clarity=await page.evaluate(()=>(window.clarity&&window.clarity.q||[]).map(a=>Array.from(a)));
 assert(clarity.some(a=>a[0]==='set'&&a[1]==='tester_code'&&a[2]==='noga-01'),'Clarity can filter by tester code');
 await page.evaluate(()=>{const t=MCResearch.startOracle('Fixture question','fixture-chat');MCResearch.completeOracle(t);});
 await page.waitForTimeout(600);
 const chats=writes.filter(x=>x.path.endsWith('/chat')),done=chats.find(x=>x.body.status==='complete');
 assert(done,'a completed turn is written');
 assert.equal(done.body.tester_code,'noga-01');assert.equal(done.body.variant,'B-abstracts');
 assert(Number.isInteger(done.body.duration_ms)&&done.body.duration_ms>=0,'answer time on the completed turn');
 assert.equal(chats[0].body.duration_ms,undefined,'no answer time while the turn is only submitted');
 assert(writes.every(x=>!('tester_label' in x.body)),'no name is ever sent');
 const events=writes.filter(x=>x.path.endsWith('/events')).flatMap(x=>x.body.events);
 const oracleEvents=events.filter(e=>e.name.startsWith('oracle.'));
 assert(oracleEvents.length>=2&&oracleEvents.every(e=>e.scene==='oracle'),'oracle.submitted / completed tagged oracle: '+JSON.stringify(oracleEvents.map(e=>e.scene)));
 assert(writes.filter(x=>x.path.endsWith('/events')).every(x=>x.body.tester_code==='noga-01'));
 // Return visit without the link: the code is remembered.
 await page.goto('http://127.0.0.1:18774/');await page.waitForFunction(()=>window.MCResearch);
 await page.evaluate(()=>{const t=MCResearch.startOracle('Second question','fixture-chat');MCResearch.completeOracle(t);});await page.waitForTimeout(500);
 assert.equal(writes.filter(x=>x.path.endsWith('/chat')).at(-1).body.tester_code,'noga-01');
 // Other parameters stay; an invalid code is ignored and still removed.
 const other=await context.newPage();other.on('pageerror',e=>errors.push(e.message));
 await other.goto('http://127.0.0.1:18774/?t=%3Cscript%3E&lang=he');await other.waitForFunction(()=>window.MCResearch);
 assert.equal(await other.evaluate(()=>location.search),'?lang=he');
 assert.equal(await other.evaluate(()=>localStorage.getItem('mc_research_tester_code_v1')),'noga-01','an invalid code never replaces a valid one');
 assert.deepEqual(errors,[]);
 console.log(JSON.stringify({codeFromLink:true,addressCleaned:true,noNameDialog:true,clarityTag:true,turnCodeVariantDuration:true,oracleScene:true,returnVisit:true,invalidCodeIgnored:true,errors:0}));
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
