import * as assert from "node:assert/strict";
import {execFile} from "node:child_process";
import {mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {test} from "node:test";
import {promisify} from "node:util";
import {compile} from "sass";
import {ModuleKind, ScriptTarget, transpileModule} from "../../testSupport/typescript.mjs";

const source = (path: string) => transpileModule(readFileSync(new URL(path, import.meta.url), "utf8"), {
    compilerOptions: {module: ModuleKind.CommonJS, target: ScriptTarget.ES2022},
}).outputText;

// 在隔离、不可见的实际 Electron 窗口中验证真实 IPC 收口、面板样式与交互。绝不调用真实保险库。
test("Agent Hub desktop metadata-only panel works through the native IPC channel", async () => {
    const fixture = mkdtempSync(join(tmpdir(), "siyuan-agent-hub-dom-"));
    try {
        const lang = JSON.parse(readFileSync(new URL("../../../appearance/langs/zh-CN.json", import.meta.url), "utf8"));
        const modules = {
            renderer: source("./agentHubTab.ts"), escape: source("../../util/escape.ts"),
            status: source("../../../electron/ipc/agentHub.ts"), pagePaths: source("../../../electron/shared/pagePaths.ts"),
            distribution: source("../../../electron/shared/agentHubDistribution.ts"), argv: source("../../../electron/shared/argv.ts"),
        };
        const css = compile(new URL("../../assets/scss/business/_agent-hub.scss", import.meta.url).pathname).css +
            compile(new URL("../../assets/scss/component/_button.scss", import.meta.url).pathname).css;
        const sprite = readFileSync(new URL("../../../appearance/icons/litheness/icon.js", import.meta.url), "utf8");
        const light = readFileSync(new URL("../../../appearance/themes/daylight/theme.css", import.meta.url), "utf8");
        const dark = readFileSync(new URL("../../../appearance/themes/midnight/theme.css", import.meta.url), "utf8");
        const palettes = Object.fromEntries(["hub-linen","hub-glacier","hub-forest","hub-nocturne"].map(name => [name,
            (["hub-linen","hub-glacier"].includes(name) ? light : dark) + "\n" +
            readFileSync(new URL("../../../appearance/themes/"+name+"/theme.css", import.meta.url), "utf8")]));
        for (const name of ["profile", "session", "home"]) mkdirSync(join(fixture, name));
        const setup = `async function setup(modules, lang) {
            const load = (text, loadDep) => { const result = {}; new Function("exports", "require", text)(result, loadDep); return result; };
            const safe = load(modules.escape, () => ({}));
            Object.assign(window, {hubMemoryOpened: 0, hubSearchOpened: 0, siyuan: {languages: lang, config: {ai: {embedding: {enabled: true}}}}});
            document.querySelector('[data-name="search"]').addEventListener("click", () => window.hubSearchOpened++);
            const deps = {"../../util/escape": safe, "../../util/hostCapabilities": {isRemoteKernel: () => false},
                "../../protyle/util/compatibility": {isDisabledFeature: () => false}, "../../ai/memory/manager": {openMemoryManager: () => window.hubMemoryOpened++},
                "./ai/aiMemory": {canManageMemory: () => true}, electron: require("electron"), "../../constants": {Constants: {SIYUAN_GET: "siyuan-get"}}};
            const ui = load(modules.renderer, name => deps[name]);
            await ui.mountAgentHubTab(document.getElementById("root"));
        }`;
        const script = join(fixture, "main.cjs");
        writeFileSync(script, `const assert=require("node:assert/strict"), fs=require("node:fs"), http=require("node:http"), path=require("node:path");
const {app,BrowserWindow,ipcMain}=require("electron");
app.setPath("userData",path.join(__dirname,"profile"));app.setPath("sessionData",path.join(__dirname,"session"));app.setPath("home",path.join(__dirname,"home"));
app.disableHardwareAcceleration();app.dock?.hide();
const sprite=${JSON.stringify(sprite)},setup=${JSON.stringify(setup)},modules=${JSON.stringify(modules)},lang=${JSON.stringify(lang)},css=${JSON.stringify(css)},light=${JSON.stringify(light)},dark=${JSON.stringify(dark)},palettes=${JSON.stringify(palettes)};
const loadModule=(text,load)=>{const result={};new Function("exports","require",text)(result,load);return result;};
const pagePaths=loadModule(modules.pagePaths,require);
const argv=loadModule(modules.argv,require);
const distribution=loadModule(modules.distribution,name=>name==="./argv"?argv:require(name));
const native=loadModule(modules.status,name=>name==="../shared/pagePaths"?pagePaths:name==="../shared/runtime"?{paths:{}}:name==="../shared/agentHubDistribution"?distribution:require(name));
const base={ok:true,plaintext_output:false,key_count:2,version_count:4,browser_collections:1,browser_links:2,browser_records:3};
let unsafe=false,reads=0,pairCalls=0,lastPairReuse,confirmations=0,ownerCalls=0,ownerConfirmations=0,server,win;
const readStatus=async()=>{reads++;return native.parseAgentHubStatus(JSON.stringify(unsafe?{...base,unexpected:"synthetic-forbidden"}:base));};
const handler=native.createAgentHubStatusHandler(readStatus);
const ownerHandler=native.createAgentHubOwnerVaultHandler({confirm:async()=>{ownerConfirmations++;return true;},launch:async guard=>{assert.equal(guard(),true);ownerCalls++;return true;}});
const pairHandler=native.createAgentHubPairHandler({read:readStatus,confirm:async()=>{confirmations++;return true;},notice:async()=>{},run:async reuse=>{pairCalls++;lastPairReuse=reuse;return native.parseAgentHubPairResult(JSON.stringify({ok:true,collection_id:"synthetic-collection",pair_code:"copied_to_clipboard",expires_in_seconds:600}));}});
const page='<html lang="zh-CN"><meta charset="UTF-8"><style id="theme">'+light+'</style><style>'+css+'body{margin:0;padding:18px;background:var(--b3-theme-background);font-family:-apple-system,BlinkMacSystemFont,sans-serif;box-sizing:border-box}#root{min-width:0}</style><body><div class="config__panel"><div class="config__side" hidden><button data-name="search">Search</button><button data-name="ai">AI</button></div><div id="root"></div></div></body></html>';
app.whenReady().then(async()=>{
 server=http.createServer((req,res)=>{if(!["/stage/build/app/","/stage/build/app/?theme=dark"].includes(req.url)){res.writeHead(404).end();return;}res.writeHead(200,{"content-type":"text/html;charset=utf-8"});res.end(req.url.includes("theme=dark")?page.replace(light,dark):page);});
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 const port=server.address().port,origin="http://127.0.0.1:"+port;
 ipcMain.handle("siyuan-get",(event,data)=>(data.cmd==="agentHubPairCode"?pairHandler:data.cmd==="agentHubOpenOwnerVault"?ownerHandler:handler)({data,isMainFrame:event.senderFrame===event.sender.mainFrame,initialized:true,remoteSender:false,window:win,event,kernelTarget:{mode:"local",origin,ownsKernel:true,port:String(port)}}));
 const open=async(width,height,darkMode=false)=>{
  win=new BrowserWindow({show:false,width,height,webPreferences:{nodeIntegration:true,contextIsolation:false,offscreen:true,backgroundThrottling:false}});
  assert.equal(win.isVisible(),false);
  win.webContents.session.webRequest.onBeforeRequest((details,cb)=>cb({cancel:!details.url.startsWith(origin+"/")&&!details.url.startsWith("data:")}));
  await win.loadURL(origin+"/stage/build/app/"+(darkMode?"?theme=dark":""));
  await win.webContents.executeJavaScript(sprite);
  await win.webContents.executeJavaScript('('+setup+')('+JSON.stringify(modules)+','+JSON.stringify(lang)+')');
 };
 await open(900,800);
 const capture=async(name)=>{if(!process.env.SIYUAN_AGENT_HUB_QA_OUTPUT)return;fs.mkdirSync(process.env.SIYUAN_AGENT_HUB_QA_OUTPUT,{recursive:true});
 await win.webContents.executeJavaScript('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))');
 const image=await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error("offscreen paint timeout")),5000);win.webContents.once("paint",(_event,_dirty,image)=>{clearTimeout(timer);resolve(image)});win.webContents.invalidate();});
 fs.writeFileSync(path.join(process.env.SIYUAN_AGENT_HUB_QA_OUTPUT,name),image.toPNG());};
 const badgeContrast=()=>win.webContents.executeJavaScript('(()=>{const el=document.querySelector("[data-agent-hub-status]");const rgba=str=>str.match(/[0-9.]+/g).map(Number);const card=rgba(getComputedStyle(el.closest("details")).backgroundColor);const bg=rgba(getComputedStyle(el).backgroundColor);const alpha=bg[3]===undefined?1:bg[3];const background=bg.slice(0,3).map((n,i)=>n*alpha+card[i]*(1-alpha));const luminance=rgb=>rgb.slice(0,3).map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4).reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);const fg=luminance(rgba(getComputedStyle(el).color)), b=luminance(background);return (Math.max(fg,b)+.05)/(Math.min(fg,b)+.05)})()');
 const snapshot=()=>win.webContents.executeJavaScript('({counts:[...document.querySelectorAll("[data-agent-hub-count]")].map(e=>e.textContent),status:document.querySelector("[data-agent-hub-status]").textContent,fields:document.querySelectorAll("input,textarea,[contenteditable]").length,scrollWidth:document.documentElement.scrollWidth,width:innerWidth,columns:getComputedStyle(document.querySelector(".agent-hub__row")).gridTemplateColumns.split(" ").length,visible:!!document.querySelector(".agent-hub__row").getBoundingClientRect().height,detailsOpen:document.querySelector("details").open,metricsVisible:!!document.querySelector(".agent-hub__metric").getBoundingClientRect().height,reuseVisible:!!document.querySelector("[data-agent-hub-action=pair-reuse]").getBoundingClientRect().height,mainVisible:[...document.querySelectorAll(".agent-hub__row button")].every(b=>b.getBoundingClientRect().height>0),unavailable:!document.querySelector("[data-agent-hub-unavailable]").hidden})');
 assert.deepEqual((await snapshot()).counts,["2","4","2","1","3"]);assert.equal((await snapshot()).status,lang.agentHubReady);assert.equal((await snapshot()).fields,0);assert.equal((await snapshot()).columns,3);assert.equal((await snapshot()).detailsOpen,false);assert.equal((await snapshot()).metricsVisible,false);assert.equal((await snapshot()).reuseVisible,false);assert.equal((await snapshot()).mainVisible,true);assert.equal((await snapshot()).unavailable,false);assert.equal(reads,1);
 await capture("agent-hub-settings-light.png");
 // Native disclosure is focusable, toggles without any custom ARIA emulation.
 assert.equal(await win.webContents.executeJavaScript('document.querySelector("details summary").focus();document.activeElement===document.querySelector("details summary")'),true);

 const denied=await win.webContents.executeJavaScript('require("electron").ipcRenderer.invoke("siyuan-get",{cmd:"agentHubStatus",path:"synthetic-ignored"})');assert.deepEqual(denied,{available:false});assert.equal(reads,1);
 assert.equal(await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=owner-vault]").disabled'),false);
 await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=owner-vault]").click()');
 for(let i=0;i<40&&ownerCalls===0;i++)await new Promise(r=>setTimeout(r,25));
 assert.equal(ownerCalls,1);assert.equal(ownerConfirmations,1);
 for(let i=0;i<40;i++){if(!await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=owner-vault]").disabled'))break;await new Promise(r=>setTimeout(r,25));}
 assert.equal(await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=owner-vault]").disabled'),false);
 const rejectedOwner=await win.webContents.executeJavaScript('require("electron").ipcRenderer.invoke("siyuan-get",{cmd:"agentHubOpenOwnerVault",path:"synthetic-forbidden"})');
 assert.equal(rejectedOwner,false);assert.equal(ownerCalls,1);
 await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=memory]").click();document.querySelector("[data-agent-hub-action=search]").click();document.querySelector("details summary").click()');
 assert.equal(await win.webContents.executeJavaScript('window.hubMemoryOpened'),1);assert.equal(await win.webContents.executeJavaScript('window.hubSearchOpened'),1);assert.equal(await win.webContents.executeJavaScript('document.querySelector("details").open'),true);assert.equal((await snapshot()).metricsVisible,true);assert.equal((await snapshot()).reuseVisible,true);assert.ok(await badgeContrast()>=4.5);
 assert.equal(await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=pair-reuse]").disabled'),false);
 await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=pair-reuse]").click()');
 for(let i=0;i<40;i++){if(await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-pair-status]").textContent')===lang.agentHubPairCopied)break;await new Promise(r=>setTimeout(r,25));}
 assert.equal(await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-pair-status]").textContent'),lang.agentHubPairCopied);assert.equal(pairCalls,1);assert.equal(lastPairReuse,true);assert.equal(confirmations,1);
 for(let i=0;i<40;i++){if((await snapshot()).status===lang.agentHubReady)break;await new Promise(r=>setTimeout(r,25));}
 assert.equal((await snapshot()).status,lang.agentHubReady);assert.equal(await win.webContents.executeJavaScript('document.body.innerText.includes("synthetic-collection")'),false);
 await capture("agent-hub-settings-light-advanced.png");
 // Each built-in palette must keep the advanced status text readable.
 for(const [name,palette] of Object.entries(palettes)){
  await win.webContents.executeJavaScript('document.getElementById("theme").textContent='+JSON.stringify(palette));
  assert.ok(await badgeContrast()>=4.5,name+" badge contrast");
  assert.ok((await snapshot()).scrollWidth<=(await snapshot()).width,name+" overflow");
 }
 await win.webContents.executeJavaScript('document.getElementById("theme").textContent='+JSON.stringify(light));

 unsafe=true;await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=refresh]").click()');
 for(let i=0;i<40;i++){if((await snapshot()).status===lang.agentHubUnavailable)break;await new Promise(r=>setTimeout(r,25));}
 assert.deepEqual((await snapshot()).counts,["—","—","—","—","—"]);assert.equal((await snapshot()).status,lang.agentHubUnavailable);assert.equal((await snapshot()).unavailable,true);assert.equal(await win.webContents.executeJavaScript('document.querySelector("[data-agent-hub-action=owner-vault]").disabled'),true);
 assert.equal(await win.webContents.executeJavaScript('document.body.innerText.includes("synthetic-forbidden")'),false);assert.equal(reads,4);assert.equal(win.isVisible(),false);
 const first=win;unsafe=false;await open(440,1040,true);first.destroy();
 const narrow=await snapshot();assert.equal(narrow.visible,true);assert.ok(narrow.width<500);assert.ok(narrow.scrollWidth<=narrow.width);assert.equal(narrow.columns,2);assert.equal(narrow.status,lang.agentHubReady);assert.equal(narrow.detailsOpen,false);assert.equal(narrow.mainVisible,true);
 assert.notEqual(await win.webContents.executeJavaScript('getComputedStyle(document.documentElement).getPropertyValue("--b3-theme-background").trim()'),"#ffffff");
 await capture("agent-hub-settings-dark-narrow.png");
 await win.webContents.executeJavaScript('document.querySelector("details summary").click()');
 assert.equal((await snapshot()).metricsVisible,true);assert.ok(await badgeContrast()>=4.5);
 assert.ok((await snapshot()).scrollWidth<=(await snapshot()).width);
 await capture("agent-hub-settings-dark-narrow-advanced.png");
 assert.equal(reads,5);assert.equal(win.isVisible(),false);
 console.log("Agent Hub actual IPC/DOM light, narrow dark, refresh denial passed");
 win.destroy();server.close();app.exit(0);
 }).catch(err=>{console.error(err);win?.destroy();server?.close();app.exit(1)});`);
        const {stdout} = await promisify(execFile)(require("electron") as unknown as string, [script], {
            env: {...process.env, HOME: join(fixture, "home")}, timeout: 60000, windowsHide: true,
        });
        assert.match(stdout, /Agent Hub actual IPC\/DOM light, narrow dark, refresh denial passed/);
    } finally {
        rmSync(fixture, {recursive: true, force: true});
    }
});
