#!/usr/bin/env python3
"""Real branded Electron first / cold boot with a fail-closed isolated QA profile."""
from pathlib import Path
import argparse,tempfile,socket,json,subprocess,time,urllib.request,websocket,base64
parser=argparse.ArgumentParser(description="Test a new, signed Agent Hub candidate offscreen")
parser.add_argument("--candidate",type=Path,required=True)
parser.add_argument("--out",type=Path,required=True)
parser.add_argument("--startup-runs",type=int,default=2,help="Additional independent first-boot race checks")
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

def click(page,selector):
 js(page,'document.querySelector('+json.dumps(selector)+').click();true')
def api(page,route,data):
 result=js(page,'fetch('+json.dumps(route)+',{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify('+json.dumps(data,ensure_ascii=False)+')}).then(r=>r.json())')
 assert result['code']==0,(route,result['code'])
 return result['data']
def fill(page,selector,value):
 js(page,'(()=>{const el=document.querySelector('+json.dumps(selector)+');el.value='+json.dumps(value,ensure_ascii=False)+';el.dispatchEvent(new Event("input",{bubbles:true}));return true})()')
def home(page):
 click(page,'.hub-workspace__sidebar [data-hub-page=home]')
 wait(page,'document.body.dataset.hubWorkspaceMode==="home"')
def tab(page,name):
 click(page,'.hub-workspace__sidebar [data-hub-page='+name+']')
 wait(page,'document.body.dataset.hubWorkspaceMode==='+json.dumps(name))
proc,port,log=start('first')
try:
 init=find_page(port,'init.html')
 try:js(init,'require("electron").ipcRenderer.send("siyuan-first-init",'+json.dumps({'workspace':str(workspace),'lang':'zh_CN'})+');true')
 except Exception:pass
 page=find_page(port,'/stage/build/app/')
 verify_workspace(page)
 wait(page,'!!document.querySelector(".hub-workspace__main")')
 time.sleep(1.5)
 assert js(page,'document.body.dataset.hubWorkspaceMode==="home"&&document.querySelector("#layouts").inert')
 for label in ["knowledge","memory","vault"]:
  assert js(page,'!!document.querySelector(".hub-workspace__sidebar [data-hub-page='+label+']")')
 capture(page,'01-home-empty.png')
 print('PASS default native home, clear three feature entrances, old workspace inert',flush=True)
 # actual UI creates a new notebook from the simple navigation.
 tab(page,'knowledge')
 click(page,'[data-hub-action=notebook-new]')
 wait(page,'!!document.querySelector("#hub-notebook-name")')
 fill(page,'#hub-notebook-name','独立验收资料')
 click(page,'[data-hub-notebook-form] button[type=submit]')
 wait(page,'document.querySelector(".hub-workspace__heading h1")?.textContent==="独立验收资料"')
 box=js(page,'window.siyuan.notebooks.find(n=>n.name==="独立验收资料")?.id')
 assert box
 # fixture document via existing kernel API; opens / creates / searches through actual UI.
 fixture=api(page,'/api/filetree/createDocWithMd',{'notebook':box,'path':'/项目回顾','markdown':'# 独立验收项目\n\n唯一检索词 quartzbluefixture\n\n只使用合成数据。'})
 home(page);tab(page,'knowledge')
 js(page,'[...document.querySelectorAll("[data-hub-action=notebook]")].find(x=>x.dataset.hubId==='+json.dumps(box)+').click();true')
 wait(page,'[...document.querySelectorAll("[data-hub-action=open-doc]")].some(x=>x.textContent.includes("项目回顾"))')
 capture(page,'02-knowledge.png')
 js(page,'[...document.querySelectorAll("[data-hub-action=open-doc]")].find(x=>x.textContent.includes("项目回顾")).click();true')
 wait(page,'document.body.dataset.hubWorkspaceMode==="editor"&&[...document.querySelectorAll(".protyle-wysiwyg")].some(x=>x.textContent.includes("quartzbluefixture"))')
 capture(page,'03-original-editor.png')
 home(page);wait(page,'[...document.querySelectorAll(".hub-workspace__content [data-hub-action=open-doc]")].some(x=>x.textContent.includes("项目回顾"))')
 capture(page,'04-home-populated.png')
 doc_id=js(page,'[...document.querySelectorAll(".hub-workspace__content [data-hub-action=open-doc]")].find(x=>x.textContent.includes("项目回顾")).dataset.hubId')
 assert js(page,'window.openFileByURL("siyuan://blocks/'+doc_id+'")') is True
 wait(page,'document.body.dataset.hubWorkspaceMode==="editor"&&[...document.querySelectorAll(".protyle-wysiwyg")].some(x=>x.textContent.includes("quartzbluefixture"))')
 home(page)
 tab(page,'knowledge');js(page,'[...document.querySelectorAll("[data-hub-action=notebook]")].find(x=>x.dataset.hubId==='+json.dumps(box)+').click();true')
 wait(page,'!!document.querySelector("[data-hub-action=folder-new]")')
 count=api(page,'/api/filetree/listDocsByPath',{'notebook':box,'path':'/'})['files']
 click(page,'[data-hub-action=folder-new]')
 wait(page,'document.body.dataset.hubWorkspaceMode==="editor"')
 deadline=time.monotonic()+20
 while time.monotonic()<deadline:
  after=api(page,'/api/filetree/listDocsByPath',{'notebook':box,'path':'/'})['files']
  if len(after)>len(count):break
  time.sleep(.5)
 else:raise RuntimeError('quick note did not create document')
 print('PASS actual new notebook, browse, open original editor, recent document, folder quick note created exactly one',flush=True)
 assert len(after)==len(count)+1
 tab(page,'memory')
 wait(page,'!!document.querySelector(".hub-workspace__content [data-hub-action=new-memory]")')
 click(page,'.hub-workspace__content [data-hub-action=new-memory]')
 wait(page,'!!document.querySelector("#hub-new-memory")')
 fill(page,'#hub-new-memory','quartzbluefixture 长期记忆：项目先验证再发布。')
 click(page,'[data-hub-memory-form] button[type=submit]')
 wait(page,'[...document.querySelectorAll(".hub-workspace__memory-item")].some(x=>x.textContent.includes("quartzbluefixture"))')
 record=api(page,'/api/ai/memory/list',{'query':'quartzbluefixture','limit':30})['records'];assert len(record)==1
 capture(page,'05-memory.png')
 js(page,'document.querySelector(".hub-workspace__memory-item summary").click();true')
 click(page,'[data-hub-action=edit-memory]')
 wait(page,'!!document.querySelector("#hub-new-memory")')
 fill(page,'#hub-new-memory','quartzbluefixture 长期记忆：项目先验收再发布。')
 click(page,'[data-hub-memory-form] button[type=submit]')
 wait(page,'[...document.querySelectorAll(".hub-workspace__memory-item")].some(x=>x.textContent.includes("先验收"))')
 updated=api(page,'/api/ai/memory/list',{'query':'quartzbluefixture','limit':30})['records']
 assert len(updated)==1 and updated[0]['id']==record[0]['id']
 # global search through visible toolbar, IME input not intercepted; keyboard activation uses actual event.
 fill(page,'.hub-workspace__search input','quartzbluefixture')
 wait(page,'document.body.dataset.hubWorkspaceMode==="search"')
 wait(page,'[...document.querySelectorAll(".hub-workspace__content [data-hub-action=open-doc]")].some(x=>x.textContent.includes("quartzbluefixture"))')
 wait(page,'[...document.querySelectorAll(".hub-workspace__memory-item")].some(x=>x.textContent.includes("quartzbluefixture"))')
 capture(page,'06-global-search.png')
 tab(page,'vault')
 wait(page,'!!document.querySelector(".hub-workspace__content [data-hub-action=open-vault]")')
 assert js(page,'document.querySelector(".hub-workspace__content [data-hub-action=open-vault]").disabled')
 capture(page,'07-passwords.png')
 print('PASS actual manual memory save/edit/revision, combined fulltext+memory search, independent vault fails closed (no real access)',flush=True)
 tab(page,'advanced')
 assert js(page,'document.querySelector(".hub-workspace__main").hidden&&!document.querySelector("#layouts").inert')
 capture(page,'08-advanced.png')
 home(page)
 # theme gallery is real existing settings, test all six plus 720px compact.
 click(page,'.hub-workspace__sidebar [data-hub-page=settings]')
 target=page
 deadline=time.monotonic()+20
 while time.monotonic()<deadline:
  for v in pages(port):
   if v.get("type")!="page":continue
   try:
    if js(v,'document.querySelectorAll(".theme-gallery__card").length===6'):target=v;break
   except Exception:pass
  else:time.sleep(.2);continue
  break
 wait(target,'document.querySelectorAll(".theme-gallery__card").length===6')
 for mode,names in [("0",["daylight","hub-linen","hub-glacier"]),("1",["midnight","hub-nocturne","hub-forest"])]:
  js(target,'(()=>{const s=document.getElementById("appearance.__themeMode");s.value='+json.dumps(mode)+';s.dispatchEvent(new Event("change",{bubbles:true}));return true})()')
  wait(target,'document.documentElement.dataset.themeMode==='+json.dumps("light" if mode=="0" else "dark"))
  for name in names:
   click(target,'.theme-gallery__card[data-theme-name='+name+']')
   wait(page,'document.documentElement.dataset.'+('lightTheme' if mode=="0" else 'darkTheme')+'==='+json.dumps(name))
   capture(page,'theme-settings-'+name+'.png')
   home(page);capture(page,'theme-home-'+name+'.png');tab(page,'settings');wait(page,'document.querySelectorAll(".theme-gallery__card").length===6')
 # settings scrim for embedded dialog (separate preference window if applicable).
 assert target["id"]==page["id"]
 home(page)
 # exercise actual keyboard Cmd+K and compact layout metrics without foreground interaction.
 time.sleep(.5)
 call(page,"Input.dispatchKeyEvent",{"type":"rawKeyDown","key":"k","code":"KeyK","modifiers":4})
 call(page,"Input.dispatchKeyEvent",{"type":"keyUp","key":"k","code":"KeyK","modifiers":4})
 wait(page,'document.activeElement===document.querySelector(".hub-workspace__search input")')
 # Use the product's own window geometry command, not device emulation:
 # Electron can ignore Emulation.setDeviceMetricsOverride on a hidden native window.
 geometry=js(page,'require("electron").ipcRenderer.invoke("siyuan-get",{cmd:"getWindowGeometry"})')
 for width in [660,493]:
  resized={**geometry,'width':width,'height':640,'maximized':False,'fullscreen':False}
  assert js(page,'require("electron").ipcRenderer.invoke("siyuan-get",{cmd:"setWindowGeometry",geometry:'+json.dumps(resized)+'})') is True
  wait(page,'Math.abs(innerWidth-'+str(width)+')<=4')
  assert js(page,'getComputedStyle(document.querySelector(".hub-workspace")).getPropertyValue("--hub-sidebar").trim()==="60px"')
  for route in ["home","knowledge","memory","vault","settings"]:
   tab(page,route)
   time.sleep(.25)
   assert js(page,'document.querySelector(".hub-workspace__content").scrollWidth<=document.querySelector(".hub-workspace__content").clientWidth+2'),(width,route)
   capture(page,'09-compact-'+str(width)+'-'+route+'.png')
 assert js(page,'require("electron").ipcRenderer.invoke("siyuan-get",{cmd:"setWindowGeometry",geometry:'+json.dumps(geometry)+'})') is True
 home(page)

 print('PASS advanced original access, six real themes, Cmd+K, compact layout no horizontal overflow',flush=True)
 clean_quit(page,proc)
except Exception:
 try: capture(page,"failed-stage.png");print("mode",js(page,'document.body.dataset.hubWorkspaceMode'),flush=True)
 except Exception: pass
 raise
finally:cleanup(proc);log.close()
proc,port,log=start('cold')
try:
 page=find_page(port,'/stage/build/app/')
 verify_workspace(page)
 wait(page,'document.body.dataset.hubWorkspaceMode==="home"')
 assert js(page,'document.documentElement.dataset.darkTheme==="hub-forest"')
 tab(page,'memory')
 wait(page,'[...document.querySelectorAll(".hub-workspace__memory-item")].some(x=>x.textContent.includes("先验收"))')
 capture(page,'10-cold-memory.png')
 # The historical editor tabs remain mounted and accessible after Home restores.
 tab(page,'editor')
 wait(page,'[...document.querySelectorAll(".layout-tab-bar .item__text")].some(el=>el.textContent.includes("项目回顾"))')
 home(page)
 # Explicit URL on initial/reloaded renderer must open the requested document instead of Home.
 link=js(page,'(()=>{const u=new URL(location.href);u.searchParams.set("id",'+json.dumps(doc_id)+');return u.href})()')
 call(page,'Page.navigate',{'url':link})
 page=find_page(port,'/stage/build/app/')
 verify_workspace(page)
 wait(page,'document.body.dataset.hubWorkspaceMode==="editor"&&[...document.querySelectorAll(".protyle-wysiwyg")].some(x=>x.textContent.includes("quartzbluefixture"))')
 capture(page,'11-explicit-url-editor.png')
 clean_quit(page,proc)
 print('PASS cold app startup preserves memory/theme and historical tabs; real explicit URL opens editor; safe quit',flush=True)
finally:cleanup(proc);log.close()
for attempt in range(args.startup_runs):
 root=Path(tempfile.mkdtemp(prefix="siyuan-agenthub-qa-"));workspace=root/"workspace";workspace.mkdir(mode=0o700)
 proc,port,log=start("first-race-"+str(attempt+1))
 try:
  init=find_page(port,"init.html")
  try:js(init,'require("electron").ipcRenderer.send("siyuan-first-init",'+json.dumps({"workspace":str(workspace),"lang":"zh_CN"})+');true')
  except Exception:pass
  page=find_page(port,"/stage/build/app/");verify_workspace(page)
  wait(page,'document.body.dataset.hubWorkspaceMode==="home"')
  wait(page,'window.siyuan.config.onboarding?.documentID')
  # Allow the old asynchronous sample open to complete before checking home.
  time.sleep(3)
  assert js(page,'document.body.dataset.hubWorkspaceMode==="home"&&document.querySelector("#layouts").inert')
  sample=js(page,'window.siyuan.config.onboarding.documentID')
  assert js(page,'window.openFileByURL("siyuan://blocks/'+sample+'")') is True
  wait(page,'document.body.dataset.hubWorkspaceMode==="editor"')
  print("PASS independent first boot "+str(attempt+1)+" no automatic sample page switch; explicit sample URI still opens editor",flush=True)
  clean_quit(page,proc)
 finally:cleanup(proc);log.close()
