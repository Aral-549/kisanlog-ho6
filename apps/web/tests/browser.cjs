const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(path.resolve('work/browser-tools/node_modules/playwright'));
const base = process.env.KISANLOG_URL || 'http://127.0.0.1:8000';
const scenario = 'Paddy, sowing date 1 November 2026, tillering stage, yellow leaves, affected area 2 acres, symptoms since 2 weeks.';
const results = [];
let browser;
const failures = [];
async function check(name, run) { try { await run(); results.push(name); console.log(`PASS ${name}`); } catch (e) { failures.push(name); console.log(`FAIL ${name}: ${String(e.message).split('\n').slice(0,4).join(' | ').slice(0,240)}`); } }
async function setup({width = 1440, motion = 'no-preference', mic = 'denied', voice = false, ttsFailure = false} = {}) {
 const context = await browser.newContext({ viewport: {width, height:900}, reducedMotion:motion, serviceWorkers:'block' });
 const page = await context.newPage(); const errors = []; const api = [];
 page.on('pageerror', e => errors.push(e.message));
 page.on('request', r => { if (r.url().includes('/api/')) api.push(r.url()); });
 await page.addInitScript(({mic}) => {
   window.testAudio = {requests:0, tracks:[], contexts:[]};
   Object.defineProperty(navigator, 'mediaDevices', {value:{getUserMedia: async () => {
     window.testAudio.requests++;
     if (mic === 'denied') throw new DOMException('denied','NotAllowedError');
     if (mic === 'missing') throw new DOMException('missing','NotFoundError');
     if (mic === 'delayed') await new Promise(resolve => { window.resolveMic = resolve; });
     const track = {stopped:false,stop(){this.stopped=true;}};window.testAudio.tracks.push(track);
     return {getTracks:()=>[track]};
   }}});
   const node = () => ({connect(){},disconnect(){},frequency:{value:0},Q:{value:0},gain:{value:0},fftSize:32,frequencyBinCount:16,getByteFrequencyData(a){a.fill(0);},start(){},stop(){}});
   window.AudioContext = class {
     constructor(){this.state='running';this.sampleRate=16000;this.destination={};this.currentTime=0;this.audioWorklet={addModule:async()=>{}};window.testAudio.contexts.push(this);}
     resume(){this.state='running';return Promise.resolve();} suspend(){this.state='suspended';return Promise.resolve();} close(){this.state='closed';return Promise.resolve();}
     createOscillator(){return node();} createGain(){return node();} createMediaStreamSource(){return node();} createBiquadFilter(){return node();} createAnalyser(){return node();}
   };
   window.AudioWorkletNode = class {
     constructor(){this.port={onmessage:null};this.timer=setInterval(()=>this.port.onmessage?.({data:new Int16Array(512)}),32);}
     connect(){} disconnect(){clearInterval(this.timer);}
   };
   window.Audio = class {
     play(){this.timer=setTimeout(()=>this.onended?.(),25); return Promise.resolve();}
     pause(){clearTimeout(this.timer);}
   };
 },{mic});
 if(voice) await page.route('**/api/health', r => r.fulfill({json:{ok:true,demoMode:false,gnaniConfigured:true,streamingAvailable:false,temporaryStorage:false}}));
 await page.route('**/api/tts?*', r => r.fulfill({status:ttsFailure?503:200,contentType:'audio/wav',body:Buffer.alloc(44)}));
 await page.goto(base); await page.waitForFunction(()=>document.querySelectorAll('#demo-fields > div').length===6);
 return {context,page,errors,api};
}
// Page load legitimately resets the session and lists saved reports; nothing else (no turn/stt/tts) may be called.
const unexpectedApi = (calls) => calls.filter(u => !/\/api\/(session\/reset|reports)(\?|$)/.test(u));
async function noOverflow(page) { assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth), 'horizontal overflow'); }
async function start(page) { await page.click('#btn-hero-call'); await page.waitForFunction(()=>!document.querySelector('#call-start').disabled); await page.click('#call-start'); }
(async()=>{
 browser = await chromium.launch({executablePath:process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 fs.mkdirSync('work/browser-results',{recursive:true});
 for(const width of [1440,390,360]) await check(`landing ${width}px; local example isolation; keyboard`,async()=>{
   const {context,page,errors,api}=await setup({width});
   assert.deepEqual(unexpectedApi(api),[]);await noOverflow(page);
   assert.equal(await page.evaluate(()=>window.testAudio.requests),0);
   await page.keyboard.press('Tab');assert.equal(await page.evaluate(()=>document.activeElement.className),'skip-link');
   await page.keyboard.press('Enter');assert.equal(await page.evaluate(()=>document.activeElement.id),'main-content');
   await page.screenshot({path:`work/browser-results/landing-${width}.png`,fullPage:true});
   await page.click('#demo-next');await page.click('#demo-next');
   assert.match(await page.locator('#demo-fields').innerText(),/5 acres/);
   await page.click('#demo-next');await page.click('#demo-next');
   assert.match(await page.locator('#demo-instruction').innerText(),/No report was saved/);
   assert.deepEqual(unexpectedApi(api),[]);assert.deepEqual(errors,[]);
   await page.click('#btn-hero-call');assert.equal(await page.locator('#call-state').innerText(),'Ready');
   assert.equal(await page.evaluate(()=>window.testAudio.requests),0);
   assert.equal(await page.locator('#call-time').innerText(),'0:00');
   await noOverflow(page);await page.screenshot({path:`work/browser-results/preflight-${width}.png`});
   await page.keyboard.press('Escape');assert.equal(await page.locator('#call-screen').evaluate(e=>e.open),false);
   await context.close();
 });
 await check('reduced motion has a complete, static example',async()=>{
   const {context,page}=await setup({motion:'reduce'});
   assert.equal(await page.locator('.example-correction').evaluate(e=>getComputedStyle(e).animationName),'none');
   assert.match(await page.locator('.example-fields').first().innerText(),/5 acres/);
   await context.close();
 });
 await check('text acceptance: six fields, area-only correction, confirm, deliberate new report',async()=>{
   const {context,page,errors}=await setup({width:390});
   await page.click('#btn-start-voice-log');
   await page.waitForFunction(()=>!document.querySelector('#send-text-btn').disabled);
   assert(await page.locator('#btn-save-log').isDisabled());
   await page.fill('#text-fallback-input',scenario);await page.click('#send-text-btn');
   await page.waitForFunction(()=>document.querySelector('#report-count').textContent==='6');
   await page.waitForFunction(()=>!document.querySelector('#send-text-btn').disabled);
   const before=await page.locator('#fields-grid .field-val').allTextContents();
   await page.fill('#text-fallback-input','No, affected area is 5 acres');await page.click('#send-text-btn');
   await page.waitForFunction(()=>document.querySelector('#fields-grid').textContent.includes('5 acre'));
   const after=await page.locator('#fields-grid .field-val').allTextContents();
   for(const i of [0,1,2,3,5]) assert.equal(after[i],before[i]);
   await page.waitForFunction(()=>!document.querySelector('#btn-save-log').disabled);
   await noOverflow(page);await page.screenshot({path:'work/browser-results/report-corrected-390.png',fullPage:true});
   await page.click('#btn-save-log');
   await page.waitForFunction(()=>document.querySelector('#report-state').textContent.startsWith('Saved'));
   assert(await page.locator('#btn-save-log').isDisabled());assert(await page.locator('#send-text-btn').isDisabled());
   await page.click('#btn-new-report');await page.waitForFunction(()=>document.querySelector('#report-count').textContent==='0');
   assert.match(await page.locator('#fields-grid').innerText(),/Not provided yet/);assert.deepEqual(errors,[]);
   await context.close();
 });
 for(const mic of ['denied','missing']) await check(`${mic} microphone: Error without listening; text preserved`,async()=>{
   const {context,page,errors}=await setup({mic,voice:true});await start(page);
   await page.waitForFunction(()=>document.querySelector('#call-state').textContent==='Error');
   assert.match(await page.locator('#call-notice').innerText(),mic==='denied'?/permission denied/:/No microphone/);
   assert.equal(await page.evaluate(()=>window.testAudio.requests),1);
   assert(!await page.locator('#ptt-btn').evaluate(e=>e.classList.contains('recording')));
   await page.screenshot({path:`work/browser-results/mic-${mic}.png`});
   await page.click('#call-end');await page.click('#btn-focus-type');assert.deepEqual(errors,[]);
   await context.close();
 });
 await check('pending microphone permission is cancelled safely on End',async()=>{
   const {context,page}=await setup({mic:'delayed',voice:true});await start(page);
   await page.waitForFunction(()=>window.testAudio.requests===1);
   await page.click('#call-end');await page.evaluate(()=>window.resolveMic());
   await page.waitForFunction(()=>window.testAudio.tracks.every(t=>t.stopped));
   assert.equal(await page.locator('#call-state').innerText(),'Ended');
   assert.equal(await page.evaluate(()=>window.testAudio.requests),1);
   await context.close();
 });
 await check('mute/unmute, duplicate-send guard, End releases microphone',async()=>{
   const {context,page,errors}=await setup({mic:'success',voice:true});let sends=0;
   await page.route('**/api/stt-clip',async r=>{sends++;await new Promise(resolve=>setTimeout(resolve,300));await r.fulfill({status:503,json:{message:'synthetic service failure'}});});
   await start(page);await page.waitForFunction(()=>document.querySelector('#call-state').textContent==='Listening');
   await page.click('#call-mute');await page.waitForFunction(()=>document.querySelector('#call-state').textContent==='Muted');
   assert(await page.evaluate(()=>window.testAudio.tracks.every(t=>t.stopped)));
   await page.click('#call-mute');await page.waitForFunction(()=>window.testAudio.requests===2 && document.querySelector('#call-state').textContent==='Listening');
   await page.waitForTimeout(450);await page.click('#call-send');
   await page.locator('#call-send').evaluate(e=>{e.click();e.click();});
   await page.waitForFunction(()=>document.querySelector('#call-state').textContent==='Error');
   assert.equal(sends,1);assert(await page.evaluate(()=>window.testAudio.tracks.every(t=>t.stopped)));
   assert(!await page.locator('#call-notice').innerText().then(t=>t.includes('saved')));assert.deepEqual(errors,[]);
   await context.close();
 });
 await check('TTS failure pauses capture with an honest text fallback',async()=>{
   const {context,page}=await setup({mic:'success',voice:true,ttsFailure:true});await start(page);
   await page.waitForFunction(()=>document.querySelector('#call-state').textContent==='Muted');
   assert.match(await page.locator('#call-notice').innerText(),/audio is unavailable/);
   assert.equal(await page.evaluate(()=>window.testAudio.requests),0);await page.click('#call-end');
   await context.close();
 });
 await check('network failure preserves typed text and does not claim a save',async()=>{
   const {context,page}=await setup();await page.click('#btn-start-voice-log');
   await page.waitForFunction(()=>!document.querySelector('#send-text-btn').disabled);
   await page.route('**/api/turn-text',r=>r.abort('internetdisconnected'));
   await page.fill('#text-fallback-input','Synthetic paddy 2 acres');await page.click('#send-text-btn');
   await page.waitForFunction(()=>document.querySelector('#status-pill').textContent.includes('could not be confirmed'));
   assert.equal(await page.inputValue('#text-fallback-input'),'Synthetic paddy 2 acres');
   assert(!await page.locator('#report-state').innerText().then(t=>t.startsWith('Saved')));
   await context.close();
 });
 await check('voice report shows escalation reason and sources without claiming delivery',async()=>{
   const {context,page}=await setup({mic:'denied',voice:true});
   await page.click('#btn-start-voice-log');
   await page.waitForFunction(()=>!document.querySelector('#send-text-btn').disabled);
   await page.fill('#text-fallback-input','Paddy, sown on 1 November 2026, at tillering. Leaves yellowing across the whole plot. Affected area is 2 acres, since 2 weeks.');
   await page.click('#send-text-btn');
   await page.waitForFunction(()=>document.querySelector('#report-state').textContent.startsWith('Ready to confirm'));
   await page.click('#btn-call');
   await page.click('#call-start');
   await page.waitForFunction(()=>!document.querySelector('#call-alert').hidden);
   const alert=await page.locator('#call-alert').innerText();
   assert.match(alert,/Flagged for officer review/);
   assert.match(alert,/Reason and sources: E\d+:/);
   assert.match(alert,/no notification has been sent/);
   await page.click('#call-end');
   await context.close();
 });
 console.log(`${results.length} browser checks passed, ${failures.length} failed.`);
 fs.writeFileSync('work/browser-results/results.json',JSON.stringify({passed:results,failed:failures},null,2));
 if (failures.length) process.exitCode = 1;
 await browser.close();
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1;});
