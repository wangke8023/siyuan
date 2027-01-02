#!/usr/bin/env python3
"""Actual Chromium + branded kernel E2E; all data are synthetic, loopback only."""
from pathlib import Path
import argparse,json,socket,subprocess,tempfile,time,urllib.request
from playwright.sync_api import sync_playwright, expect
parser=argparse.ArgumentParser(description="Isolated real desktop/mobile browser acceptance (no owner data)")
parser.add_argument("--checkout",type=Path,required=True)
parser.add_argument("--kernel",type=Path,required=True,help="Agent Hub branded kernel")
parser.add_argument("--chrome",type=Path,required=True,help="Chromium browser executable")
parser.add_argument("--out",type=Path,required=True)
args=parser.parse_args()
ROOT=args.checkout.resolve(strict=True)
QA=args.out.resolve()
QA.mkdir(mode=0o700,parents=True,exist_ok=True)
assert (ROOT/"app/stage/build/desktop/index.html").is_file()
assert (ROOT/"app/stage/build/mobile/index.html").is_file()
tmp=Path(tempfile.mkdtemp(prefix='siyuan-ui-qa-',dir=QA))
with socket.socket() as s:
 s.bind(('127.0.0.1',0));port=s.getsockname()[1]
base=f'http://127.0.0.1:{port}'
home=tmp/'home'; workspace=tmp/'workspace';home.mkdir(mode=0o700);workspace.mkdir(mode=0o700)
def api(route,data):
 req=urllib.request.Request(base+route,json.dumps(data).encode(),{'Content-Type':'application/json'},method='POST')
 with urllib.request.urlopen(req,timeout=6) as r:d=json.load(r)
 if d['code']!=0:raise RuntimeError(route+': '+str(d['msg']))
 return d.get('data')
log=(tmp/'kernel.log').open('w')
k=subprocess.Popen([str(args.kernel.resolve(strict=True)),'serve','--port',str(port),'--wd',str(ROOT/'app'),'--home-dir',str(home),'--workspace',str(workspace),'--lang','zh_CN'],stdout=log,stderr=subprocess.STDOUT)
try:
 for _ in range(100):
  try:
   if api('/api/system/bootProgress',{})['progress']>=100:break
  except Exception:pass
  time.sleep(.4)
 else:raise RuntimeError('kernel not ready')
 assert Path(api('/api/system/getWorkspaceInfo',{})['workspaceDir']).resolve()==workspace.resolve()
 box=api('/api/notebook/createNotebook',{'name':'Agent Hub · 演示知识库'})['notebook']['id']
 time.sleep(5)
 doc=api('/api/filetree/createDocWithMd',{'notebook':box,'path':'/产品工作台','markdown':'# 每一次经验，成为下一次起点\n\n以真实证据沉淀项目知识，连接记忆、凭据和协作流程。\n\n## 本周重点\n\n- 检查项目结构和依赖\n- 完成主题切换验收\n\n> 独立测试数据，不包含用户资料。\n\n| 功能 | 验收 |\n| --- | --- |\n| 主题 | 进行中 |'})
 assert isinstance(doc,str)
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=str(args.chrome.resolve(strict=True)),headless=True,args=['--disable-background-networking','--no-first-run','--disable-sync','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost'])
  ctx=browser.new_context(viewport={'width':1440,'height':900},locale='zh-CN',color_scheme='light',reduced_motion='reduce')
  # No external requests allowed, independent browser profile only.
  ctx.route('**/*',lambda route:route.continue_() if route.request.url.startswith(base) or route.request.url.startswith(('data:','blob:')) else route.abort())
  page=ctx.new_page()
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(base+'/stage/build/desktop/',wait_until='domcontentloaded')
  page.wait_for_function('window.siyuan && window.siyuan.config && document.querySelector("#barMainMenu")',timeout=60000)
  page.wait_for_timeout(1500)
  # Expand synthetic notebook and open document from actual tree entry.
  notebook=page.get_by_text('Agent Hub · 演示知识库',exact=True)
  notebook.wait_for()
  notebook.click()
  target=page.get_by_text('产品工作台',exact=True)
  target.wait_for(timeout=12000)
  target.click()
  page.get_by_text('以真实证据沉淀项目知识，连接记忆、凭据和协作流程。',exact=True).wait_for(timeout=15000)
  page.screenshot(path=str(QA/'document-porcelain.png'))
  def open_appearance():
   page.locator('#barMainMenu').click()
   page.locator('#commonMenu [data-id="config"]').click()
   page.locator('.config__side [data-name="appearance"]').click()
   page.locator('.theme-gallery').wait_for()
  def close_appearance():
   page.keyboard.press('Escape')
   page.locator('.theme-gallery').wait_for(state='hidden',timeout=8000)
  open_appearance()
  mode=page.locator('select[id="appearance.__themeMode"]')
  print('mode selector',mode.count(),flush=True)
  colors={'daylight':'#ffffff','hub-linen':'#fffdf8','hub-glacier':'#fafdff','midnight':'#191b1f','hub-nocturne':'#111a29','hub-forest':'#14201d'}
  result=[]
  for i,(name,bg) in enumerate(colors.items()):
   dark=i>=3
   if name=='midnight':
    mode.select_option('1')
    page.wait_for_function('document.documentElement.dataset.themeMode==="dark"')
   card=page.locator(f'.theme-gallery__card[data-theme-name="{name}"]')
   card.scroll_into_view_if_needed()
   card.focus()
   card.press('Enter')
   attr='darkTheme' if dark else 'lightTheme'
   page.wait_for_function('([attr,name,bg])=>document.documentElement.dataset[attr]===name&&getComputedStyle(document.documentElement).getPropertyValue("--b3-theme-background").trim().toLowerCase()===bg',arg=[attr,name,bg],timeout=12000)
   expect(card).to_have_attribute('aria-pressed','true')
   page.locator('.theme-gallery').scroll_into_view_if_needed()
   page.screenshot(path=str(QA/f'gallery-{name}.png'))
   close_appearance()
   page.get_by_text('以真实证据沉淀项目知识，连接记忆、凭据和协作流程。',exact=True).wait_for()
   page.screenshot(path=str(QA/f'workspace-{name}.png'))
   result.append({"name":name,"mode":"dark" if dark else "light","background":bg})
   open_appearance()
   mode=page.locator('select[id="appearance.__themeMode"]')
  # Test system mode retains alternate light/dark choices.
  mode.select_option('2')
  page.wait_for_function('document.documentElement.dataset.themeMode==="light"')
  page.wait_for_function('document.documentElement.dataset.lightTheme==="hub-glacier"')
  page.emulate_media(color_scheme='dark')
  page.wait_for_function('document.documentElement.dataset.themeMode==="dark"')
  page.wait_for_function('document.documentElement.dataset.darkTheme==="hub-forest"')
  # Close and edit synthetic document, verify durable server data after reload.
  close_appearance()
  content=page.get_by_text('以真实证据沉淀项目知识，连接记忆、凭据和协作流程。',exact=True)
  content.click()
  page.keyboard.press('End')
  page.keyboard.type(' 2027 UI E2E',delay=20)
  page.wait_for_timeout(1200)
  page.reload(wait_until='domcontentloaded')
  page.wait_for_function('window.siyuan && window.siyuan.config && document.querySelector("#barMainMenu")',timeout=30000)
  page.get_by_text('2027 UI E2E',exact=False).wait_for(timeout=15000)
  assert page.evaluate('document.documentElement.dataset.darkTheme')=='hub-forest'
  page.screenshot(path=str(QA/'document-reloaded-dark.png'))
  # Narrow desktop settings; cards stay within own scroll panel.
  page.set_viewport_size({'width':820,'height':740})
  open_appearance()
  gallery=page.locator('.theme-gallery')
  gallery.scroll_into_view_if_needed()
  geo=gallery.evaluate('(e)=>({width:e.clientWidth,scroll:e.scrollWidth,columns:getComputedStyle(e.querySelector(".theme-gallery__row")).gridTemplateColumns.split(" ").length})')
  assert geo['scroll']<=geo['width']+1,geo
  page.screenshot(path=str(QA/'gallery-narrow.png'))
  print('THEMES',result,'narrow',geo,'errors',errors,flush=True)
  assert not errors,errors
  ctx.close()
  ctx=browser.new_context(viewport={'width':390,'height':844},locale='zh-CN',color_scheme='light',reduced_motion='reduce',is_mobile=True,has_touch=True,device_scale_factor=2)
  ctx.route('**/*',lambda route:route.continue_() if route.request.url.startswith(base) or route.request.url.startswith(('data:','blob:')) else route.abort())
  page=ctx.new_page()
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(base+'/stage/build/mobile/',wait_until='domcontentloaded')
  page.wait_for_function('window.siyuan && window.siyuan.config && document.querySelector("#toolbarMore")',timeout=60000)
  page.wait_for_timeout(1500)
  page.locator('#toolbarMore').tap()
  page.get_by_text('外观',exact=True).wait_for()
  page.get_by_text('外观',exact=True).tap()
  page.locator('.theme-gallery').wait_for()
  assert page.locator('.theme-gallery__card').count()==6
  card=page.locator('.theme-gallery__card[data-theme-name="hub-linen"]')
  card.tap()
  page.wait_for_function('document.documentElement.dataset.lightTheme==="hub-linen" && getComputedStyle(document.documentElement).getPropertyValue("--b3-theme-background").trim()==="#fffdf8"')
  gallery=page.locator('.theme-gallery')
  assert gallery.evaluate('(e)=>e.scrollWidth<=e.clientWidth')
  gallery.scroll_into_view_if_needed()
  page.screenshot(path=str(QA/'mobile-390-linen.png'))
  mode=page.locator('select[id="appearance.__themeMode"]')
  mode.select_option('1')
  page.wait_for_function('document.documentElement.dataset.themeMode==="dark"')
  card=page.locator('.theme-gallery__card[data-theme-name="hub-nocturne"]')
  card.tap()
  page.wait_for_function('document.documentElement.dataset.darkTheme==="hub-nocturne" && getComputedStyle(document.documentElement).getPropertyValue("--b3-theme-background").trim()==="#111a29"')
  gallery.scroll_into_view_if_needed()
  page.screenshot(path=str(QA/'mobile-390-nocturne.png'))
  assert not errors,errors
  print('PASS mobile 390px touch gallery, light/dark palette, no overflow; errors',errors,flush=True)
  browser.close()
finally:
 k.terminate()
 try:k.wait(timeout=8)
 except subprocess.TimeoutExpired:k.kill();k.wait()
 log.close()
