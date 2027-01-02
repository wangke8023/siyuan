"""Verify bootstrap with the actual installed kernel, isolated synthetic repo/profile."""
import json,os,secrets,socket,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
os.umask(0o077)
SKILL=Path(__file__).resolve().parents[1]
RUNTIME=SKILL.parent/'siyuan-agent-hub'
APP=Path('/Applications/SiYuan Agent Hub.app/Contents/Resources')
def main():
 with tempfile.TemporaryDirectory(prefix='siyuan-project-init-e2e-') as tmp:
  root=Path(tmp).resolve();root.chmod(0o700)
  for n in ('workspace','home','profiles','code','plans'):(root/n).mkdir(mode=0o700)
  code=root/'code';profiles=root/'profiles';plans=root/'plans';src=code/'main.py';src.write_text('print(1)\n')
  (code/'README.md').write_text('Synthetic instructions');(code/'.env').write_text('ONLY_SYNTHETIC_NEVER_OUTPUT')
  git=lambda *args:subprocess.run(['git','-C',str(code),*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
  git('init','-q');git('add','main.py','README.md');git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','initial')
  token=secrets.token_hex(24);s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close();endpoint=f'http://127.0.0.1:{port}'
  with (root/'kernel.log').open('w') as log:
   p=subprocess.Popen([str(APP/'kernel/SiYuan-Kernel'),'serve','--port',str(port),'--wd',str(APP),'--home-dir',str(root/'home'),'--workspace',str(root/'workspace'),'--lang','zh_CN'],stdout=log,stderr=subprocess.STDOUT)
   try:
    def api(route,data,auth=True):
     hdr={'Content-Type':'application/json'}
     if auth:hdr['Authorization']='Token '+token
     req=urllib.request.Request(endpoint+route,json.dumps(data).encode(),hdr,method='POST')
     with urllib.request.urlopen(req,timeout=6) as r:d=json.load(r)
     assert d['code']==0,route
     return d['data']
    for _ in range(80):
     try:
      if api('/api/system/bootProgress',{},False)['progress']>=100:break
     except Exception:pass
     time.sleep(.5)
    else:raise RuntimeError('boot failed')
    api('/api/system/setAPIToken',{'token':token},False)
    tf=profiles/'project.token';tf.write_text(token)
    boxes=[api('/api/notebook/createNotebook',{'name':'Init fixture '+str(i)})['notebook']['id'] for i in range(2)]
    cfg={'schema':1,'profile':'project','endpoint':endpoint,'workspace_dir':str(root/'workspace'),'token_file':str(tf),'knowledge_notebook':boxes[0],'memory_inbox_notebook':boxes[1],'memory_scope':'project:fixture','native_memory_enabled':False,'allow_confirmed_memory_writes':False,'project_root':str(code),'vault':{'authoritative':False}}
    (profiles/'project.json').write_text(json.dumps(cfg));time.sleep(4)
    def call(cmd,*args,obj=None,ok=True,project=code):
     r=subprocess.run([sys.executable,str(SKILL/'scripts/bootstrap.py'),'--root',str(project),'--profile','project','--config-dir',str(profiles),'--runtime-dir',str(RUNTIME),cmd,*[str(x) for x in args]],input=json.dumps(obj).encode() if obj is not None else None,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=45)
     d=json.loads(r.stdout);assert (r.returncode==0)==ok,(cmd,d)
     return d
    def capture():return call('capture',obj={'source_dependencies':['main.py','README.md'],'tree_guard':True})['source_digest']
    inv=call('inventory');assert inv['git'] and inv['eligible_files']==2 and '.env' not in json.dumps(inv) and 'ONLY_SYNTHETIC' not in json.dumps(inv)
    assert call('status')['notes']==0
    assert call('status',project=root,ok=False)['error']=='project_profile_root_mismatch'
    d1=capture()
    cli=subprocess.run([sys.executable,str(RUNTIME/'scripts/hub.py'),'--profile','project','--config-dir',str(profiles),'source-capture'],input=json.dumps({'source_dependencies':['main.py','README.md'],'tree_guard':True}).encode(),stdout=subprocess.PIPE,timeout=25,check=True)
    assert json.loads(cli.stdout)['source_digest']==d1
    base={'title':'Current architecture','category':'project','content':'Synthetic code and entrypoint verified','source':'main.py and README.md','verification':'inspected fixture source','applicability':'Current verified source tree','source_dependencies':['main.py','README.md'],'tree_guard':True,'expected_source_digest':d1}
    src.write_text('print(2)\n')
    assert call('prepare','--plan',plans/'old.json',obj={'knowledge':[base]},ok=False)['error']=='verified_source_changed'
    d2=capture();plan=plans/'old.json';call('prepare','--plan',plan,obj={'knowledge':[{**base,'expected_source_digest':d2}]})
    assert call('status')['notes']==0
    assert call('apply','--plan',plan,ok=False)['error']=='explicit_apply_required'
    src.write_text('print(3)\n')
    assert call('apply','--plan',plan,'--confirm',ok=False)['error']=='verified_source_changed'
    assert call('status')['notes']==0
    d3=capture();v3={**base,'content':'Synthetic current architecture version three','expected_source_digest':d3}
    current=plans/'current.json';prepared=call('prepare','--plan',current,obj={'knowledge':[v3]});assert prepared['records']==1
    assert call('prepare','--plan',current,obj={'knowledge':[v3]},ok=False)['error']=='FileExistsError'
    out=call('apply','--plan',current,'--confirm');assert out['complete'] and out['saved'][0]['saved']
    orig=out['saved'][0]['id'];assert call('apply','--plan',current,'--confirm')['saved'][0]['duplicate']
    st=call('status');assert st['notes']==1 and st['eligible_for_daily_use']
    assert call('prepare','--plan',plans/'unreviewed.json',obj={'knowledge':[v3]},ok=False)['error']=='existing_knowledge_review_required'
    assert call('prepare','--plan',plans/'duplicate.json',obj={'reviewed_existing':True,'knowledge':[{**v3,'existing_review_reason':'synthetic claim no duplicate'}]},ok=False)['error']=='existing_title_review_revision'
    # Direct guard at daily writer refuses the source proof captured before current code.
    def daily(entry):
     r=subprocess.run([sys.executable,str(RUNTIME/'scripts/hub.py'),'--profile','project','--config-dir',str(profiles),'knowledge-save'],input=json.dumps(entry).encode(),stdout=subprocess.PIPE,timeout=25)
     return r.returncode,json.loads(r.stdout)
    src.write_text('print(4)\n')
    rc,denied=daily({**v3,'operation_id':'20270102090000-abcd123'});assert rc and denied['error']=='verified_source_changed'
    d4=capture();replacement=plans/'replacement.json'
    call('prepare','--plan',replacement,obj={'reviewed_existing':True,'knowledge':[{**v3,'content':'Synthetic updated version four','expected_source_digest':d4,'supersedes':orig}]})
    result=call('apply','--plan',replacement,'--confirm');assert result['complete'] and call('status')['notes']==2
    print('PASS bounded secret-safe inventory, explicit root/profile, dry-run, source-change denial, plan integrity/idempotency, baseline native save, revision and daily writer source proof',flush=True)
   finally:
    p.terminate()
    try:p.wait(12)
    except subprocess.TimeoutExpired:p.kill();p.wait()
if __name__=='__main__':main()
