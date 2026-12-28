"use strict";
const fs=require("fs"),path=require("path"),http=require("http"),os=require("os"),{spawn}=require("child_process");
const base="/",python=process.env.PYTHON_EXE;
if(!python)throw Error("Set PYTHON_EXE to Python 3.10+");
let backend;
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const assert=(b,m)=>{if(!b)throw Error(m)};
let chrome,ws;
(async()=>{
 backend=spawn(python,["-B",path.join(__dirname,"..","hosted_app.py"),"--test-loopback"],{windowsHide:true,stdio:["ignore","pipe","pipe"]});
 const portInfo=await new Promise((resolve,reject)=>{let output="";const timer=setTimeout(()=>reject(Error("Backend timed out")),15000);backend.stdout.on("data",chunk=>{output+=chunk;const m=output.match(/ready on port (\d+)/);if(m){clearTimeout(timer);resolve(m[1])}});backend.stderr.on("data",chunk=>process.stderr.write(chunk));backend.on("exit",code=>reject(Error("Backend exited "+code)))});
 const origin="http://127.0.0.1:"+portInfo;
 const profile=fs.mkdtempSync(path.join(os.tmpdir(),"saffron-chrome-qa-"));
 chrome=spawn(process.env.CHROME_EXE||"chrome",["--headless=new","--disable-gpu","--disable-background-networking","--disable-sync","--no-first-run","--remote-debugging-port=0","--user-data-dir="+profile,"about:blank"],{windowsHide:true,stdio:"ignore"});
 const portFile=path.join(profile,"DevToolsActivePort");
 for(let i=0;i<120&&!fs.existsSync(portFile);i++)await wait(100);
 assert(fs.existsSync(portFile),"Chrome DevTools startup");const port=fs.readFileSync(portFile,"utf8").split(/\r?\n/)[0];
 const targets=await (await fetch("http://127.0.0.1:"+port+"/json/list")).json();ws=new WebSocket(targets.find(t=>t.type==="page").webSocketDebuggerUrl);
 await new Promise((r,e)=>{ws.addEventListener("open",r,{once:true});ws.addEventListener("error",e,{once:true})});
 let id=0;const pending=new Map(),errors=[],requests=[];
 ws.addEventListener("message",e=>{const m=JSON.parse(e.data);if(m.id&&pending.has(m.id)){const [resolve,reject]=pending.get(m.id);pending.delete(m.id);m.error?reject(m.error):resolve(m.result)}else if(m.method==="Runtime.exceptionThrown")errors.push(m.params.exceptionDetails.text);else if(m.method==="Network.requestWillBeSent")requests.push(m.params.request.url)});
 const c=(method,params={})=>new Promise((r,e)=>{pending.set(++id,[r,e]);ws.send(JSON.stringify({id,method,params}))});
 async function evaljs(expression){const r=await c("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value}
 async function until(expr){for(let i=0;i<70;i++){if(await evaljs(expr))return;await wait(100)}throw Error("Timed out: "+expr)}
 async function go(rel=""){await c("Page.navigate",{url:origin+base+rel});await until("document.readyState === 'complete'");await wait(120)}
 await c("Page.enable");await c("Runtime.enable");await c("Network.enable");
 const qa=fs.mkdtempSync(path.join(os.tmpdir(),"saffron-hosted-qa-"));console.log("QA captures:",qa);
 for(const width of [320,390,1440]){
  await c("Emulation.setDeviceMetricsOverride",{width,height:width<500?850:950,deviceScaleFactor:1,mobile:width<500});await go();await until("document.querySelectorAll('#slots button').length > 0");
  const info=await evaljs("({width:innerWidth,scroll:document.documentElement.scrollWidth,menu:document.querySelectorAll('.dish').length,hero:document.querySelector('.hero-art img').naturalWidth})");
  assert(info.width===width&&info.scroll<=width+2,"Horizontal overflow "+JSON.stringify(info));assert(info.menu===14&&info.hero>0,"menu and image");
  const shot=await c("Page.captureScreenshot",{format:"png",captureBeyondViewport:false});fs.writeFileSync(path.join(qa,"home-"+width+".png"),Buffer.from(shot.data,"base64"));
  await evaljs("document.querySelector('#reserve').scrollIntoView({block:'start',behavior:'instant'})");await wait(150);
  const bk=await c("Page.captureScreenshot",{format:"png",captureBeyondViewport:false});fs.writeFileSync(path.join(qa,"booking-"+width+".png"),Buffer.from(bk.data,"base64"));
  await go("admin");await until("document.querySelectorAll('#diary tr').length > 0");const a=await evaljs("({width:innerWidth,scroll:document.documentElement.scrollWidth,rows:document.querySelectorAll('#diary tr').length})");
  assert(a.width===width&&a.scroll<=width+2,"Admin horizontal overflow "+JSON.stringify(a));assert(a.rows>=3,"seed session records");
  const ad=await c("Page.captureScreenshot",{format:"png"});fs.writeFileSync(path.join(qa,"diary-"+width+".png"),Buffer.from(ad.data,"base64"));console.log("Responsive width pass",width,info,a);
 }
 await c("Emulation.setDeviceMetricsOverride",{width:390,height:850,deviceScaleFactor:1,mobile:true});await go();
 await evaljs("document.querySelector('[data-category=Mains]').click();document.querySelector('#diet').value='Vegan';document.querySelector('#diet').dispatchEvent(new Event('change'))");
 assert(await evaljs("document.querySelectorAll('.dish').length")===1,"combined menu filters");
 await evaljs("fetch('/api/config').then(r=>r.json()).then(c=>fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json','X-Demo-CSRF':c.csrf},body:'{}'}))");await go();await until("document.querySelectorAll('#slots button').length > 0");
 const before=await evaljs("Number(document.querySelector('#slots button').dataset.remaining)");
 const date=await evaljs("document.querySelector('#date').value");
 const time=await evaljs("document.querySelector('#slots button').dataset.time");
 await evaljs("document.querySelector('#slots button').click();document.querySelector('#submit').click()");
 await until("!document.querySelector('#confirmation').hidden");const ref=await evaljs("document.querySelector('#summary dd').textContent");
 assert(/^[A-F0-9]{12}$/.test(ref),"unique demo reference");
 await go("admin");await until("document.querySelector('#diary').textContent.includes("+JSON.stringify(ref)+")");
 const cancelExpr="Array.from(document.querySelectorAll('#diary tr')).find(x=>x.textContent.includes("+JSON.stringify(ref)+")).querySelector('button').click()";
 await evaljs(cancelExpr);await until("document.querySelector('#cancel-dialog').open");await evaljs("document.querySelector('#cancel-yes').click()");
 await until("Array.from(document.querySelectorAll('#diary tr')).some(x=>x.textContent.includes("+JSON.stringify(ref)+")&&x.textContent.includes('Cancelled'))");
 await go();await until("document.querySelectorAll('#slots button').length > 0");assert(await evaljs("Number(document.querySelector('#slots button').dataset.remaining)")===before,"cancel released seats");
 await evaljs("fetch('/api/config').then(r=>r.json()).then(c=>fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json','X-Demo-CSRF':c.csrf},body:'{}'}))");await go();
 const storage=await evaljs("fetch('/api/config').then(r=>r.json()).then(c=>fetch('/api/admin?date='+encodeURIComponent(c.suggested))).then(r=>r.json()).then(x=>x.reservations.length)");assert(storage===3,"session reset");
 const external=requests.filter(u=>!u.startsWith(origin)&&!u.startsWith("data:")&&!u.startsWith("about:"));
 assert(!external.length,"external requests: "+JSON.stringify(external));assert(!errors.length,"runtime errors: "+errors);
 console.log("PASS: 320/390/1440; menu filter; booking; diary; cancellation; restored capacity; reset; no external fetches or JS errors",date,time,ref);
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{if(ws)ws.close();if(chrome)chrome.kill();if(backend)backend.kill()});
