#!/usr/bin/env python3
"""Real branded Electron first / cold boot with a fail-closed isolated QA profile."""
from pathlib import Path
import argparse,tempfile,socket,json,subprocess,time,urllib.request,websocket,base64
parser=argparse.ArgumentParser(description="Test a new, signed Agent Hub candidate offscreen")
parser.add_argument("--candidate",type=Path,required=True)
parser.add_argument("--out",type=Path,required=True)
args=parser.parse_args()
QA=args.out.resolve();QA.mkdir(mode=0o700,parents=True,exist_ok=True)
app=args.candidate.resolve(strict=True)
assert app.name=="SiYuan Agent Hub.app" and not any(app.is_relative_to(p) for p in (Path("/Applications"),Path.home()/"Applications"))
subprocess.run(["/usr/bin/codesign","--verify","--deep","--strict",'-R=identifier "org.siyuan.agenthub.desktop"',str(app)],check=True)
binary=app/'Contents/MacOS/SiYuan Agent Hub'
root=Path(tempfile.mkdtemp(prefix='siyuan-agenthub-qa-'));workspace=root/'workspace';workspace.mkdir(mode=0o700)
def freeport():
 with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
def start(label):
 kp,cdp=freeport(),freeport()
 cmd=[str(binary),'--agent-hub-isolated-root='+str(root),'--workspace='+str(workspace),'--port='+str(kp),'--lang=zh_CN','--openAsHidden','--remote-debugging-address=127.0.0.1','--remote-debugging-port='+str(cdp)]
 log=(QA/f'native-{label}.log').open('w')
 return subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT),cdp,log
def pages(port):
 try:
  return json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list',timeout=2))
 except Exception:return []
def find_page(port,pattern,timeout=40):
 deadline=time.monotonic()+timeout
 while time.monotonic()<deadline:
  for p in pages(port):
   if p.get('type')=='page' and pattern in p['url']:return p
  time.sleep(.2)
 raise RuntimeError('missing page '+pattern)
def call(page,method,params):
 ws=websocket.create_connection(page['webSocketDebuggerUrl'],suppress_origin=True,timeout=8)
 try:
  ws.send(json.dumps({'id':1,'method':method,'params':params},ensure_ascii=False))
  while True:
   msg=json.loads(ws.recv())
   if msg.get('id')==1:
    if 'error' in msg: raise RuntimeError(str(msg['error']))
    return msg['result']
 finally:ws.close()
def js(page,expr):
 r=call(page,'Runtime.evaluate',{'expression':expr,'returnByValue':True,'awaitPromise':True})
 if 'exceptionDetails' in r: raise RuntimeError(r['exceptionDetails'].get('text','evaluate failed'))
 return r['result'].get('value')
def wait(page,expr,seconds=25):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  try:
   if js(page,expr):return
  except Exception:pass
  time.sleep(.25)
 raise RuntimeError('condition not reached: '+expr)
def capture(page,name):
 result=call(page,'Page.captureScreenshot',{'format':'png','fromSurface':True})
 (QA/name).write_bytes(base64.b64decode(result['data']))
def verify_workspace(page):
 wait(page,'!!window.siyuan?.config && !!document.querySelector("#barMainMenu")')
 origin=js(page,'location.origin')
 assert origin.startswith(('https://127.0.0.1:','http://127.0.0.1:')),origin
 actual=js(page,'fetch("/api/system/getWorkspaceInfo",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"}).then(r=>r.json()).then(r=>r.data.workspaceDir)')
 assert Path(actual).resolve()==workspace.resolve(),actual
def clean_quit(page,proc):
 registry=root/'KernelHome/.config/siyuan/port.json'
 pids=list(json.loads(registry.read_text()))
 js(page,'(()=>{const d=document.querySelector(".b3-dialog--open .b3-dialog__scrim");if(d)d.click();return true})()')
 js(page,'document.querySelector("#barMainMenu").click();true')
 wait(page,'!!document.querySelector("#commonMenu [data-id=safeQuit]")')
 try:js(page,'document.querySelector("#commonMenu [data-id=safeQuit]").click();true')
 except Exception:pass
 assert proc.wait(timeout=45)==0
 end=time.monotonic()+12
 while time.monotonic()<end:
  live=[pid for pid in pids if subprocess.run(["/bin/ps","-p",pid],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0]
  if not live:return
  time.sleep(.2)
 raise RuntimeError("safe quit left isolated kernel alive")
def cleanup(proc):
 if proc.poll() is None:
  proc.terminate()
  try:proc.wait(timeout=8)
  except subprocess.TimeoutExpired:proc.kill();proc.wait()
proc,port,log=start('first-final')
try:
 init=find_page(port,'init.html')
 try:js(init,'require("electron").ipcRenderer.send("siyuan-first-init",'+json.dumps({'workspace':str(workspace),'lang':'zh_CN'})+');true')
 except Exception:pass
 page=find_page(port,'/stage/build/app/')
 verify_workspace(page)
 print('candidate booted',flush=True)
 # Onboarding can overlay the first boot. Native candidate uses same entry events,
 # but all screenshots/inspection remain in this offscreen QA process.
 onboarding=js(page,'[...document.querySelectorAll("button")].filter(e=>e.innerText.includes("方案")||e.innerText.includes("完成")||e.innerText.includes("开始")).map(e=>({txt:e.innerText,cl:e.className,ht:e.outerHTML.slice(0,300)}))')
 print('onboarding actions',onboarding,flush=True)
 js(page,'(()=>{const target=[...document.querySelectorAll("button")].find(e=>e.innerText.includes("完整方案"));if(target)target.click();return !!target})()')
 # Direct menu entry triggers actual openSetting from menu handlers.
 js(page,'document.querySelector("#barMainMenu").click();true')
 wait(page,'!!document.querySelector("#commonMenu [data-id=agentHub]")')
 js(page,'document.querySelector("#commonMenu [data-id=agentHub]").click();true')
 target=page
 deadline=time.monotonic()+20
 while time.monotonic()<deadline:
  for v in pages(port):
   if v.get("type")!='page':continue
   try:
    if js(v,'!!document.querySelector(".agent-hub") && !document.querySelector(".agent-hub").closest(".fn__none")'):
     target=v;break
   except Exception:pass
  else:time.sleep(.2);continue
  break
 wait(target,'!!document.querySelector(".agent-hub")')
 wait(target,'document.querySelector("[data-agent-hub-status]")?.textContent.includes("不可用")')
 assert js(target,'["owner-vault","pair-new","pair-reuse"].every(k=>document.querySelector("[data-agent-hub-action="+k+"]").disabled)')
 time.sleep(.8)
 capture(target,'native-agent-hub-isolated.png')
 js(target,'document.querySelector(".config__side [data-name=appearance]").click();true')
 wait(target,'document.querySelectorAll(".theme-gallery__card").length===6')
 js(target,'(()=>{const select=document.getElementById("appearance.__themeMode");select.value="0";select.dispatchEvent(new Event("change",{bubbles:true}));return true})()')
 wait(target,'document.documentElement.dataset.themeMode==="light"')
 time.sleep(.8)
 js(target,'document.querySelector(".theme-gallery__card[data-theme-name=hub-glacier]").click();true')
 wait(target,'document.documentElement.dataset.lightTheme==="hub-glacier" && getComputedStyle(document.documentElement).getPropertyValue("--b3-theme-background").trim()==="#fafdff"')
 time.sleep(.8)
 capture(target,'native-six-theme-gallery.png')
 wait(page,'window.siyuan.config.appearance.themeLight==="hub-glacier"')
 print('PASS native first boot, six themes and live selection, actual Agent Hub direct menu, credential controls fail closed in isolated mode',flush=True)
 clean_quit(page,proc)
finally:cleanup(proc);log.close()
proc,port,log=start('cold-final')
try:
 page=find_page(port,'/stage/build/app/')
 verify_workspace(page)
 wait(page,'document.documentElement.dataset.lightTheme==="hub-glacier" && getComputedStyle(document.documentElement).getPropertyValue("--b3-theme-background").trim()==="#fafdff"')
 assert js(page,'window.siyuan.config.appearance.lightThemes.length===3 && window.siyuan.config.appearance.darkThemes.length===3')
 clean_quit(page,proc)
 print('PASS packaged actual cold boot persisted selected color; clean exits',flush=True)
finally:cleanup(proc);log.close()
