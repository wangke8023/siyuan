#!/usr/bin/env python3
"""Strict owner-local portable Agent Hub adapter. No arbitrary API or secret export."""
from __future__ import annotations
import argparse, base64, datetime as dt, hashlib, html, json, os, re, secrets, stat, subprocess, sys, time
from pathlib import Path
import urllib.request, urllib.error, urllib.parse
# Never write Python bytecode into a signed Agent Hub application bundle.
sys.dont_write_bytecode=True

ID=re.compile(r'^[0-9]{14}-[a-z0-9]{7}$')
NAME=re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$')
REV=re.compile(r'^[a-f0-9]{64}$')
REF=re.compile(r'^secret://([a-zA-Z0-9_.-]{1,96})/([a-zA-Z0-9_.-]{1,96})$')
CATEGORIES={'project','decision','experience','failure','runbook','workflow','handoff','reference'}
KINDS={'preference','background','fact','decision'}
LIMIT=1_048_576
SECRET_PATTERNS=[
 re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----'),
 re.compile(r'(?i)(?:authorization\s*:\s*(?:bearer|basic)|(?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret[_-]?key|client[_-]?secret)\s*[=:])\s*["\']?(?!secret://|\$\{|<|\*{3})[^\s"\';,]{5,}'),
 re.compile(r'\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16})\b'),
 re.compile(r'(?i)[a-z][a-z0-9+.-]*://[^\s/:]+:[^\s/@]+@'),
]
class HubError(Exception):
 def __init__(self, code): self.code=code
def fail(code): raise HubError(code)
def digest(x): return hashlib.sha256(x.encode() if isinstance(x,str) else x).hexdigest()
def source_digest(snapshot):
 # HEAD is provenance; identical verified bytes remain valid after commit.
 return digest(json.dumps({k:snapshot[k] for k in ('schema','profile','files','tree_guard','tree')},sort_keys=True,ensure_ascii=False,separators=(',',':')))
def checked_text(x,maxlen=8192):
 if not isinstance(x,str) or not x.strip() or len(x.encode())>maxlen or '\0' in x: fail('invalid_text')
 if any(p.search(x) for p in SECRET_PATTERNS): fail('possible_secret_refused')
 return x.strip()
def identifier(x):
 if not isinstance(x,str) or not ID.fullmatch(x): fail('invalid_id')
 return x
def rev(x):
 if not isinstance(x,str) or not REV.fullmatch(x): fail('invalid_revision')
 return x
def private_bytes(path,limit=LIMIT):
 path=Path(path)
 if not path.is_absolute(): fail('private_absolute_path_required')
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
 with os.fdopen(fd,'rb') as f:
  s=os.fstat(f.fileno())
  if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077: fail('private_file_required')
  v=f.read(limit+1)
 if len(v)>limit: fail('input_too_large')
 return v
def json_input():
 data=sys.stdin.buffer.read(65537)
 if len(data)>65536: fail('input_too_large')
 try: value=json.loads(data)
 except Exception: fail('invalid_json')
 if not isinstance(value,dict): fail('invalid_json')
 return value
def utc(s):
 try:return dt.datetime.fromisoformat(s.replace('Z','+00:00')).astimezone(dt.timezone.utc)
 except Exception: fail('invalid_timestamp')
def opid():
 return dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')+'-'+''.join(secrets.choice('0123456789abcdefghijklmnopqrstuvwxyz') for _ in range(7))
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kw): fail('redirect_refused')
class Hub:
 def __init__(self,profile,config_dir,read_deadline=None):
  self.read_deadline=read_deadline
  if not NAME.fullmatch(profile): fail('invalid_profile')
  self.profile=profile
  base=Path(config_dir).expanduser().absolute()
  st=base.lstat()
  if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077: fail('private_profile_directory_required')
  self.c=json.loads(private_bytes(base/(profile+'.json'),65536))
  c=self.c
  if c.get('schema')!=1 or c.get('profile')!=profile: fail('profile_mismatch')
  url=urllib.parse.urlsplit(c.get('endpoint',''))
  if not c.get('port_file'):
   if url.scheme!='http' or url.hostname not in ('127.0.0.1','::1') or url.port is None or url.username or url.password or url.path not in ('','/') or url.query or url.fragment:fail('local_endpoint_required')
   self.base=c['endpoint'].rstrip('/')
  else:self.base=None
  self.token=private_bytes(Path(c['token_file']),4096).decode().strip()
  if not self.token or any(x in self.token for x in '\r\n'): fail('invalid_local_api_token')
  self.knowledge=identifier(c['knowledge_notebook'])
  self.inbox=identifier(c['memory_inbox_notebook'])
  if self.knowledge==self.inbox: fail('separate_inbox_required')
  self.scope=c['memory_scope']
  if not isinstance(self.scope,str) or not re.fullmatch(r'(?:workspace|(?:personal|company|project):[A-Za-z0-9_.-]{1,96})', self.scope): fail('scope_required')
  self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
  self.root=Path(c['project_root']).resolve(strict=True) if c.get('project_root') else None
  if self.root is not None and not self.root.is_dir():fail('project_root_unavailable')
  if self.base is None:self.resolve_registered_kernel()
  if c.get('workspace_dir'):
   actual=self.api('/api/system/getWorkspaceInfo',{}).get('workspaceDir')
   if not actual or Path(actual).resolve()!=Path(c['workspace_dir']).resolve():fail('workspace_identity_mismatch')
 def resolve_registered_kernel(self):
  # Only explicitly enrolled owner-local SiYuan port registry, never scan ports.
  c=self.c;path=Path(c['port_file']);exe=Path(c['trusted_kernel']).resolve(strict=True)
  if not c.get('workspace_dir') or not path.is_absolute() or path.name!='port.json' or path.resolve(strict=True)!=path or not exe.is_file():fail('invalid_kernel_registration')
  fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
  with os.fdopen(fd,'rb') as f:
   st=os.fstat(f.fileno());data=f.read(65537)
   if st.st_uid!=os.getuid() or not stat.S_ISREG(st.st_mode) or st.st_mode&0o022 or len(data)>65536:fail('untrusted_port_registry')
  registry=json.loads(data)
  if not isinstance(registry,dict) or len(registry)>30:fail('invalid_kernel_registration')
  matches=[]
  for pid,port in registry.items():
   self.time_left()
   if not str(pid).isdigit() or not str(port).isdigit() or not 1<=int(port)<=65535:continue
   try:
    if sys.platform=='darwin':
     command=subprocess.check_output(['/bin/ps','-p',str(pid),'-o','comm='],stderr=subprocess.DEVNULL,timeout=self.time_left(3)).decode().strip()
     if Path(command).resolve()!=exe:continue
     # Prove the registered process actually owns the listener; stale PID/port entries denied.
     subprocess.check_output(['/usr/sbin/lsof','-a','-p',str(pid),'-iTCP:'+str(port),'-sTCP:LISTEN','-Fp'],stderr=subprocess.DEVNULL,timeout=self.time_left(4))
    elif sys.platform.startswith('linux'):
     if Path('/proc',str(pid),'exe').resolve(strict=True)!=exe:continue
     # Explicitly use fixed endpoint on hosts where listener identity cannot be checked.
     fail('registered_port_discovery_requires_macos')
    else:fail('registered_port_discovery_requires_macos')
    self.base='http://127.0.0.1:'+str(port)
    w=self.api('/api/system/getWorkspaceInfo',{}).get('workspaceDir')
    if w and Path(w).resolve()==Path(c['workspace_dir']).resolve():matches.append(self.base)
   except (OSError,subprocess.SubprocessError,HubError):continue
  if len(matches)!=1:fail('registered_kernel_missing_or_ambiguous')
  self.base=matches[0]
 def time_left(self,default=12):
  if self.read_deadline is None:return default
  left=self.read_deadline-time.monotonic()
  if left<=0:fail('recall_time_budget_exceeded')
  return min(default,max(.05,left))
 def api(self, route, data):
  raw=json.dumps(data,ensure_ascii=False).encode()
  req=urllib.request.Request(self.base+route,raw,{'Authorization':'Token '+self.token,'Content-Type':'application/json'},method='POST')
  try:
   with self.opener.open(req,timeout=self.time_left(12)) as r:
    if r.status!=200: fail('api_refused')
    b=r.read(4*LIMIT+1)
  except (OSError,urllib.error.URLError,urllib.error.HTTPError): fail('api_unavailable_or_refused')
  if len(b)>4*LIMIT: fail('response_limit')
  try: out=json.loads(b)
  except Exception: fail('invalid_api_response')
  if not isinstance(out,dict):fail('invalid_api_response')
  if out.get('code')==3 or (isinstance(out.get('data'),dict) and out['data'].get('reason')=='indexUnavailable'):fail('native_index_not_ready')
  if out.get('code')!=0:fail('native_api_rejected')
  return out.get('data')
 def check_notebooks(self):
  data=self.api('/api/notebook/lsNotebooks',{})
  d={n.get('id'):n for n in data.get('notebooks',[]) if isinstance(n,dict)}
  for k in (self.knowledge,self.inbox):
   n=d.get(k)
   if not n or n.get('closed') is not False or n.get('encrypted') is not False: fail('notebook_missing_closed_or_restricted')
 def doctor(self):
  if self.api('/api/system/bootProgress',{}).get('progress',0)<100:fail('native_index_not_ready')
  self.check_notebooks()
  return {'ok':True,'profile':self.profile,'knowledge':True,'memory_inbox':True,'native_memory':bool(self.c.get('native_memory_enabled')),'vault':'ready' if self.c.get('vault',{}).get('authoritative') is True else 'pending_cutover'}
 def check_block(self,i,box):
  identifier(i)
  for attempt in range(12):
   try:
    data=self.api('/api/block/getBlockInfo',{'id':i});break
   except HubError as e:
    if e.code!='native_index_not_ready' or attempt==11:raise
    time.sleep(.25)
  if not isinstance(data,dict) or data.get('box')!=box or data.get('publishAccessRequired'): fail('block_scope_denied')
  return data
 def block(self,i,box):
  self.check_block(i,box)
  d=self.api('/api/block/getBlockKramdown',{'id':i})
  self.check_block(i,box)
  if not isinstance(d,dict) or d.get('id')!=i or not isinstance(d.get('kramdown'),str):fail('block_integrity_failed')
  return d['kramdown']
 def source_snapshot(self, paths, tree_guard=False):
  if getattr(self,'index_view',None) is not None:
   from git_index import IndexErrorState
   try:return self.index_view.snapshot(paths,tree_guard,self.profile)
   except IndexErrorState as e:fail(str(e))
  if self.root is None:fail('source_root_not_authorized')
  if type(tree_guard) is not bool or not isinstance(paths,list) or not 1<=len(paths)<=64 or len(set(paths))!=len(paths):fail('invalid_source_dependencies')
  hashes={};remaining=32*LIMIT
  for rel in sorted(paths):
   self.time_left()
   if not isinstance(rel,str) or len(rel)>512:fail('invalid_source_dependency')
   rp=Path(rel)
   from git_index import denied
   if denied(rel):fail('source_path_denied')
   path=self.root/rp
   try:
    if path.resolve(strict=True)!=path or not path.is_file():fail('source_path_denied')
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb') as f:
     st=os.fstat(f.fileno());size=st.st_size
     if not stat.S_ISREG(st.st_mode) or size>8*LIMIT or size>remaining:fail('source_budget_exceeded')
     h=hashlib.sha256();n=0
     for buf in iter(lambda:f.read(65536),b''):
      n+=len(buf)
      if n>size:fail('source_changed_during_read')
      h.update(buf)
     st2=os.fstat(f.fileno())
     if n!=size or (st.st_mtime_ns,st.st_size,st.st_ino)!=(st2.st_mtime_ns,st2.st_size,st2.st_ino):fail('source_changed_during_read')
    remaining-=size;hashes[rel]=h.hexdigest()
   except OSError:fail('source_missing_or_unavailable')
  commit=None;tree=None;all_paths=None
  def git(*args):
   p=subprocess.run(['git','-C',str(self.root),*args],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=self.time_left(8),check=True)
   if len(p.stdout)>4*LIMIT:fail('source_tree_budget_exceeded')
   return p.stdout
  from git_index import inside,IndexErrorState
  try:is_git=inside(self.root)
  except IndexErrorState as e:fail(str(e))
  if is_git:
   try:
    try:commit=git('rev-parse','HEAD').decode().strip()
    except subprocess.CalledProcessError:commit=None
    if commit is not None and not re.fullmatch('[a-f0-9]{40,64}',commit):fail('source_git_revision_invalid')
    if tree_guard:all_paths=sorted(set(os.fsdecode(x) for x in git('ls-files','-c','-o','--exclude-standard','-z').split(b'\0') if x))
   except (OSError,subprocess.SubprocessError):fail('source_git_unavailable')
  else:
   if tree_guard:
    all_paths=[]
    skip={'.git','node_modules','target','dist','build','.build','output','.venv','__pycache__','.cache'}
    for directory,dirs,files in os.walk(self.root,followlinks=False):
     dirs[:]=sorted(x for x in dirs if x not in skip and not x.startswith('.') and not (Path(directory)/x).is_symlink())
     for name in sorted(files):
      if name.startswith('.') or (Path(directory)/name).is_symlink():continue
      all_paths.append(str((Path(directory)/name).relative_to(self.root)))
      if len(all_paths)>20000:fail('source_tree_budget_exceeded')
  if tree_guard:
   if all_paths is None or len(all_paths)>20000:fail('source_tree_budget_exceeded')
   from git_index import CODE_SUFFIXES,NAMES,denied
   code_suffixes=CODE_SUFFIXES;names=NAMES
   manifests=[];budget=256*LIMIT;deadline=time.monotonic()+15
   for rel in sorted(all_paths):
    self.time_left()
    rp=Path(rel)
    if rp.is_absolute() or '..' in rp.parts:fail('source_tree_path_denied')
    if denied(rel,True):continue
    p=self.root/rp
    try:
     # Missing tracked file changes the manifest; never follow symlink.
     if not p.exists():manifests.append([rel,'missing']);continue
     if p.is_symlink() or p.resolve(strict=True)!=p or not p.is_file():manifests.append([rel,'nonregular']);continue
     if p.suffix.lower() not in code_suffixes and p.name not in names:manifests.append([rel,'layout']);continue
     fd=os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
     with os.fdopen(fd,'rb') as f:
      st=os.fstat(f.fileno())
      if not stat.S_ISREG(st.st_mode) or st.st_size>16*LIMIT or st.st_size>budget or time.monotonic()>deadline:fail('source_tree_budget_exceeded')
      key=(str(p),st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
      cache=getattr(self,'tree_hash_cache',{})
      if key in cache:h=cache[key]
      else:
       hasher=hashlib.sha256();n=0
       for buf in iter(lambda:f.read(65536),b''):
        self.time_left()
        n+=len(buf)
        if n>st.st_size or time.monotonic()>deadline:fail('source_tree_changed_or_budget')
        hasher.update(buf)
       after=os.fstat(f.fileno())
       if n!=st.st_size or (st.st_mtime_ns,st.st_size,st.st_ino)!=(after.st_mtime_ns,after.st_size,after.st_ino):fail('source_tree_changed_or_budget')
       h=hasher.hexdigest();cache[key]=h;self.tree_hash_cache=cache
      budget-=st.st_size;manifests.append([rel,h])
    except OSError:fail('source_tree_unavailable')
   tree=digest(json.dumps(manifests,ensure_ascii=True,separators=(',',':')))
  return {'schema':1,'profile':self.profile,'files':hashes,'git_commit':commit,'tree_guard':tree_guard,'tree':tree}
 def attrs(self,i,box):
  self.check_block(i,box)
  data=self.api('/api/attr/getBlockAttrs',{'id':i})
  return data if isinstance(data,dict) else {}
 def link_superseded(self,old,new,box):
  if not old:return
  self.check_block(new,box)
  attrs=self.attrs(old,box)
  current=attrs.get('custom-agenthub-superseded-by')
  if current and current!=new:fail('knowledge_revision_conflict')
  if current==new:return
  self.api('/api/attr/setBlockAttrs',{'id':old,'attrs':{'custom-agenthub-superseded-by':new}})
  if self.attrs(old,box).get('custom-agenthub-superseded-by')!=new:fail('revision_link_unknown')
 def doc_freshness(self,i,raw):
  successor=self.attrs(i,self.knowledge).get('custom-agenthub-superseded-by')
  if successor:
   try:identifier(successor);self.check_block(successor,self.knowledge)
   except HubError:return {'status':'unavailable','reason':'revision_target_unavailable'}
   return {'status':'superseded','replacement':successor,'citation':'siyuan://blocks/'+successor}
  return self.freshness(raw)
 def freshness(self, markdown):
  m=re.search(r'AgentHubSourceV1 ([A-Za-z0-9_-]+)',markdown)
  if not m:
   marker=re.search(r'AgentHubNoncodeV1 ([a-f0-9]{64})',markdown)
   if marker and marker.group(1)==digest(self.profile):return {'status':'noncode','reason':'noncode_evidence_must_be_checked'}
   return {'status':'unbound','reason':'no_source_fingerprint'}
  try:
   old=json.loads(base64.urlsafe_b64decode(m.group(1)+'='*(-len(m.group(1))%4)))
   if old.get('schema')!=1 or old.get('profile')!=self.profile:fail('source_scope_denied')
   current=self.source_snapshot(list(old['files']),old['tree_guard'])
   changed=sorted(k for k,v in old['files'].items() if current['files'].get(k)!=v)
   tree_changed=old['tree_guard'] and (current['tree']!=old['tree'])
   return {'status':'stale' if changed or tree_changed else 'current','changed_files':changed,'tree_changed':bool(tree_changed),'recorded_commit':old.get('git_commit'),'current_commit':current.get('git_commit')}
  except HubError as e:return {'status':'unavailable','reason':e.code}
  except Exception:return {'status':'unavailable','reason':'source_check_failed'}
 def reconcile(self,limit=40):
  self.check_notebooks()
  if self.root is None:return {'records':[],'incomplete':True,'reason':'source_root_not_authorized'}
  out=[];checked=0;partial=False;parents=[''];seen=set()
  while parents and checked<limit:
   parent=parents.pop(0);offset=0;revision=''
   while checked<limit:
    d=self.api('/api/filetree/listDocTreeRange',{'notebook':self.knowledge,'parentID':parent,'offset':offset,'limit':min(50,limit-checked),'revision':revision})
    if not isinstance(d,dict) or d.get('stale') or d.get('box')!=self.knowledge or d.get('parentID')!=parent:return {'records':out,'checked':checked,'incomplete':True,'reason':'document_directory_changed'}
    revision=d.get('revision','');files=d.get('files') or []
    for f in files:
     checked+=1
     try:
      i=identifier(f['id'])
      if i in seen:partial=True;continue
      seen.add(i)
      if f.get('subFileCount',0)>0:parents.append(i)
      fresh=self.doc_freshness(i,self.block(i,self.knowledge))
      if fresh['status'] in ('stale','unavailable','unbound'):
       out.append({'id':i,'citation':'siyuan://blocks/'+i,'freshness':fresh})
     except HubError:partial=True
    offset+=len(files)
    if offset>=d.get('total',0):break
    if not files or checked>=limit:return {'records':out,'checked':checked,'incomplete':True}
  return {'records':out,'checked':checked,'incomplete':partial or bool(parents)}
 def search(self,q,limit=12,box=None):
  self.check_notebooks();q=checked_text(q,512);box=box or self.knowledge
  res=self.api('/api/search/fullTextSearchBlock',{'query':q,'method':0,'notebook':box,'page':1,'pageSize':limit,'mergeDatabaseMirrors':False})
  if not isinstance(res,dict):fail('invalid_search_response')
  out=[];fresh_cache={};untrusted_roots={}
  for x in res.get('blocks',[]) or []:
   if self.read_deadline is not None and time.monotonic()>=self.read_deadline:return {'records':out[:limit],'incomplete':True,'reason':'recall_time_budget_exceeded'}
   if x.get('box')!=box:continue
   try:
    i=identifier(x['id']); root=identifier(x['rootID'])
    self.check_block(i,box)
    if box==self.knowledge:
     if root not in fresh_cache:
      raw_root=self.block(root,box)
      fresh_cache[root]=self.doc_freshness(root,raw_root)
      from context import suspicious
      untrusted_roots[root]=suspicious(raw_root)
     freshness=fresh_cache[root]
     if untrusted_roots.get(root):
      if not any(r.get('root_id')==root for r in out):out.append({'id':root,'root_id':root,'citation':'siyuan://blocks/'+root,'freshness':freshness,'text_withheld':True,'reason':'instruction_like_reference_review_manually'})
      continue
    else:
     state=self.attrs(root,self.inbox).get('custom-agenthub-candidate-state','pending')
     if state!='pending':continue
     freshness={'status':'candidate_only'}
    if freshness['status'] in ('stale','unavailable','superseded') or (self.root and freshness['status']=='unbound'):
     if not any(x.get('root_id')==root for x in out):out.append({'id':root,'root_id':root,'citation':'siyuan://blocks/'+root,'freshness':freshness,'text_withheld':True})
     continue
    content=checked_text(html.unescape(re.sub('<[^>]*>','',x.get('content',''))),8192)
    if content.startswith(('AgentHubSourceV1 ','AgentHub receipt ')):continue
    title=checked_text(x.get('hPath') or x.get('name') or root,1024)
   except HubError:continue
   out.append({'id':i,'root_id':root,'title':title,'text':content[:1000],'citation':'siyuan://blocks/'+i,'updated':x.get('updated'),'freshness':freshness})
  return {'records':out[:limit],'incomplete':res.get('pageCount',0)>1 or len(out)<len(res.get('blocks',[]) or [])}
 def read(self,i):
  self.check_notebooks()
  info=self.check_block(i,self.knowledge)
  root=identifier(info.get('rootID'))
  raw=self.block(root,self.knowledge);fresh=self.doc_freshness(root,raw)
  result={'id':i,'root_id':root,'citation':'siyuan://blocks/'+i,'freshness':fresh}
  if fresh['status'] in ('stale','unavailable','superseded') or (self.root and fresh['status']=='unbound'):return {**result,'text_withheld':True}
  # Metadata is for the adapter, not the model.
  body=raw if i==root else self.block(i,self.knowledge)
  body=re.sub(r'AgentHubSourceV1 [A-Za-z0-9_-]+','',body)
  return {**result,'text':checked_text(body,32768)}
 def save_doc(self,entry,proposal=False):
  self.check_notebooks()
  allowed={'operation_id','title','category','content','source','verification','applicability','supersedes','source_dependencies','tree_guard','source_noncode_reason','expected_source_digest'}
  if set(entry)-allowed:fail('unknown_input_field')
  i=identifier(entry.get('operation_id')); title=checked_text(entry.get('title'),256)
  cat=entry.get('category')
  if cat not in (KINDS if proposal else CATEGORIES):fail('invalid_category')
  body=checked_text(entry.get('content'),16000)
  src=checked_text(entry.get('source'),2048)
  evidence=checked_text(entry.get('verification'),2048)
  applies=checked_text(entry.get('applicability'),2048)
  if any('AgentHubSourceV1 ' in v or 'AgentHub receipt ' in v or 'AgentHubNoncodeV1 ' in v for v in (title,body,src,evidence,applies)):fail('reserved_record_marker')
  supersedes=entry.get('supersedes')
  if supersedes:
   identifier(supersedes)
   if supersedes==i:fail('self_revision_denied')
   old=self.attrs(supersedes,self.inbox if proposal else self.knowledge).get('custom-agenthub-superseded-by')
   if old and old!=i:fail('knowledge_revision_conflict')
  dependencies=entry.get('source_dependencies')
  snapshot=None
  if dependencies is not None:
   if proposal:fail('source_bound_memory_must_be_knowledge')
   snapshot=self.source_snapshot(dependencies,entry.get('tree_guard',False))
  elif entry.get('tree_guard'):fail('source_dependencies_required')
  elif self.root is not None and not proposal:
   checked_text(entry.get('source_noncode_reason'),512)
  expected=entry.get('expected_source_digest')
  if expected is not None:
   rev(expected)
   if snapshot is None or source_digest(snapshot)!=expected:fail('verified_source_changed')
  # Preserve the original receipt for requests without an expected source digest.
  receipt=[title,cat,body,src,evidence,applies,supersedes,self.profile,proposal,dependencies,entry.get('tree_guard',False),entry.get('source_noncode_reason')]
  if expected is not None:receipt.append(expected)
  fingerprint=digest(json.dumps(receipt,ensure_ascii=False,separators=(',',':')))
  marker='AgentHub receipt '+fingerprint
  doc='\n\n'.join([marker,'类别：'+cat,'状态：'+('待确认（不可自动注入）' if proposal else '已整理；以验证证据为准'),'内容：\n'+body,'来源：\n'+src,'验证：\n'+evidence,'适用/失效条件：\n'+applies,'替代记录：'+(supersedes or '无')])
  if snapshot is not None:
   metadata=base64.urlsafe_b64encode(json.dumps(snapshot,separators=(',',':'),ensure_ascii=False).encode()).decode().rstrip('=')
   doc=doc+'\n\nAgentHubSourceV1 '+metadata
  elif entry.get('source_noncode_reason'):
   doc=doc+'\n\n非代码依据：'+checked_text(entry['source_noncode_reason'],512)+'\n\nAgentHubNoncodeV1 '+digest(self.profile)
  box=self.inbox if proposal else self.knowledge
  safe_title=re.sub(r'[/\\\r\n]',' ',title).strip()
  path='/'+cat+' · '+safe_title+' · '+i
  # Do not trust generic rejection as proof of absence. Explicit ID avoids duplicates;
  # native create is attempted at most once; a readback with marker is mandatory.
  try:
   existing=self.block(i,box)
   if marker not in existing:fail('operation_conflict')
   if snapshot is not None and self.freshness(existing)['status']!='current':fail('old_operation_stale_create_verified_revision')
   self.link_superseded(supersedes,i,box)
   return {'saved':True,'id':i,'duplicate':True,'citation':'siyuan://blocks/'+i,'candidate':proposal}
  except HubError as e:
   if e.code not in ('native_api_rejected',):raise
  try:
   got=self.api('/api/filetree/createDocByParent',{'notebook':box,'parentID':None,'id':i,'title':{'format':'plain','text':cat+' · '+safe_title},'markdown':doc})
   if not isinstance(got,dict) or got.get('id')!=i:fail('document_id_mismatch')
  except HubError as e:
   if e.code=='native_index_not_ready':raise
   # A lost response is not permission to create again or overwrite.
   try:
    if marker not in self.block(i,box):fail('operation_conflict')
   except HubError:fail('unknown_write_readback_required')
  for _ in range(15):
   try:
    if marker in self.block(i,box):
     self.link_superseded(supersedes,i,box)
     return {'saved':True,'id':i,'duplicate':False,'citation':'siyuan://blocks/'+i,'candidate':proposal}
   except HubError:pass
   time.sleep(.2)
  fail('unknown_write_readback_required')
 def task_finish(self,payload):
  if set(payload)-{'knowledge','memory_candidates'}:fail('unknown_input_field')
  knowledge=payload.get('knowledge',[]);memory=payload.get('memory_candidates',[])
  if not isinstance(knowledge,list) or not isinstance(memory,list) or len(knowledge)+len(memory)>12:fail('task_batch_limit')
  results=[]
  for proposal,entries in ((False,knowledge),(True,memory)):
   for item in entries:
    if not isinstance(item,dict):results.append({'saved':False,'error':'invalid_json'});continue
    try:results.append(self.save_doc(item,proposal))
    except HubError as e:results.append({'saved':False,'operation_id':item.get('operation_id') if isinstance(item,dict) else None,'error':e.code})
  audit=self.reconcile(80) if self.root else {'records':[],'incomplete':False,'reason':'no_project_source_scope'}
  return {'ok':True,'saved':results,'maintenance':audit,'complete':all(r.get('saved') for r in results) and not audit['records'] and not audit['incomplete']}
 def memory_ready(self,write=False):
  if self.c.get('native_memory_enabled') is not True:fail('native_memory_not_authorized')
  if write and self.c.get('allow_confirmed_memory_writes') is not True:fail('memory_write_not_authorized')
 def eligible(self,r):
  if not isinstance(r,dict) or r.get('scope')!=self.scope or r.get('state')!='active' or not r.get('confirmed'):return False
  try:
   identifier(r['id']);rev(r['revision']);utc(r['confirmed']);content=checked_text(r['content'],16000);checked_text(r['subject'],256)
   if r.get('kind') not in KINDS:return False
   now=dt.datetime.now(dt.timezone.utc)
   if r.get('validFrom') and now<utc(r['validFrom']):return False
   if r.get('validUntil') and now>=utc(r['validUntil']):return False
   # Admin DTO is not a model-access API. Only direct user-confirmed records can
   # be exported by this local adapter; no block/conversation-derived evidence.
   sources=r.get('sources')
   return isinstance(sources,list) and bool(sources) and all(s.get('kind')=='user' for s in sources) and any(s.get('revision')==digest(content) and s.get('evidence')==content for s in sources)
  except (HubError,KeyError,TypeError):return False
 def mem_list(self,q,limit=12):
  self.memory_ready();q=checked_text(q,512)
  found=[];partial=False
  for off in range(0,1000,100):
   if self.read_deadline is not None and time.monotonic()>=self.read_deadline:return {'records':found,'incomplete':True,'reason':'recall_time_budget_exceeded'}
   d=self.api('/api/ai/memory/list',{'query':q,'offset':off,'limit':100})
   rows=d.get('records') or []
   if d.get('errors'):partial=True
   for r in rows:
    if not self.eligible(r):continue
    # Fresh exact-ID read (never return source evidence).
    try:current=self.api('/api/ai/memory/get',{'id':r['id']})['record']
    except HubError:partial=True;continue
    if not self.eligible(current) or current['revision']!=r['revision']:continue
    found.append({k:current.get(k) for k in ('id','revision','kind','subject','scope','content','confirmed','validFrom','validUntil')})
    if len(found)>=limit:return {'records':found,'incomplete':True}
   if not d.get('incomplete') or not rows:return {'records':found,'incomplete':partial}
  return {'records':found,'incomplete':True}
 def resolve_candidate(self,candidate,memory_id=None,rejected=False):
  if not candidate:return
  self.check_block(candidate,self.inbox)
  attrs=self.attrs(candidate,self.inbox)
  state='rejected' if rejected else 'confirmed'
  prior=attrs.get('custom-agenthub-candidate-state','pending')
  if prior not in ('pending',state):fail('candidate_review_conflict')
  existing=attrs.get('custom-agenthub-memory-id')
  if existing and existing!=memory_id:fail('candidate_review_conflict')
  values={'custom-agenthub-candidate-state':state}
  if memory_id:values['custom-agenthub-memory-id']=memory_id
  self.api('/api/attr/setBlockAttrs',{'id':candidate,'attrs':values})
  if any(self.attrs(candidate,self.inbox).get(k)!=v for k,v in values.items()):fail('candidate_review_unknown')
 def memory_write(self,a):
  self.memory_ready(True)
  if a.get('owner_confirmed') is not True:fail('explicit_owner_confirmation_required')
  if set(a)-{'owner_confirmed','operation_id','subject','kind','content','id','revision','action','candidate_id'}:fail('unknown_input_field')
  op=identifier(a.get('operation_id'));action=a.get('action','remember')
  candidate=a.get('candidate_id')
  if candidate:
   identifier(candidate);self.check_block(candidate,self.inbox)
   attrs=self.attrs(candidate,self.inbox)
   if attrs.get('custom-agenthub-candidate-state')=='rejected' and action!='reject_candidate':fail('candidate_review_conflict')
  if action=='reject_candidate':
   if not candidate:fail('candidate_required')
   self.resolve_candidate(candidate,rejected=True)
   return {'saved':True,'candidate_id':candidate,'state':'rejected'}
  if action not in ('remember','correct','disable','forget'):fail('invalid_action')
  old=None
  if action!='remember':
   i=identifier(a.get('id'));latest=self.api('/api/ai/memory/get',{'id':i})['record']
   if not self.eligible(latest) or latest['revision']!=rev(a.get('revision')):fail('memory_scope_or_revision_conflict')
   old=latest
   if action=='forget':
    d=self.api('/api/ai/memory/forget',{'id':i,'revision':latest['revision'],'operationId':op})
    if d.get('saved') is not True:fail('memory_not_saved')
    return {'saved':True,'id':i,'cleanupPending':bool(d.get('cleanupPending'))}
  elif 'id' in a or 'revision' in a:fail('unexpected_revision')
  subject=checked_text(a.get('subject',old['subject'] if old else None),256)
  kind=a.get('kind',old['kind'] if old else None)
  if kind not in KINDS:fail('invalid_category')
  content=checked_text(a.get('content',old['content'] if old else None),16000)
  if action=='remember':
   candidates=self.mem_list(subject,100)
   same=[x for x in candidates['records'] if x['kind']==kind and x['subject']==subject]
   if len(same)==1 and same[0]['content']==content:
    self.resolve_candidate(candidate,same[0]['id'])
    return {'saved':True,'id':same[0]['id'],'revision':same[0]['revision'],'duplicate':True}
   if same:fail('existing_memory_review_required')
   if candidates['incomplete']:fail('memory_search_incomplete')
  payload={'operationId':op,'id':old['id'] if old else '', 'revision':old['revision'] if old else 'missing', 'content':content,'kind':kind,'subject':subject,'scope':self.scope,'state':'disabled' if action=='disable' else 'active'}
  d=self.api('/api/ai/memory/save',payload)
  if not isinstance(d,dict) or d.get('saved') is not True:fail('memory_not_saved')
  result=self.api('/api/ai/memory/get',{'id':identifier(d['id'])})['record']
  if result.get('revision')!=d.get('revision') or result.get('scope')!=self.scope or result.get('content')!=content or result.get('state')!=payload['state']:fail('unknown_write_readback_required')
  if candidate and action in ('remember','correct'):self.resolve_candidate(candidate,d['id'])
  return {'saved':True,'id':d['id'],'revision':d['revision'],'overviewPending':bool(d.get('overviewPending'))}
 def vault(self):
  c=self.c.get('vault',{})
  if c.get('authoritative') is not True:fail('vault_pending_cutover')
  runtime=Path(c['runtime'])
  if not runtime.is_absolute() or not (runtime/'secure_vault.py').is_file():fail('vault_runtime_unavailable')
  sys.path.insert(0,str(runtime))
  from secure_vault import AgentVault
  return AgentVault(Path(c['state']))
 def secret_ref(self,r):
  match=REF.fullmatch(r or '')
  if not match or match.group(1) not in self.c.get('vault',{}).get('namespaces',[]):fail('credential_scope_denied')
  return r
 def secret_category(self,category):
  if category is not None and category not in self.c.get('vault',{}).get('category_ids',[]):fail('credential_category_scope_denied')
  return category
 def secret_command(self,a):
  # No new stores; owner sets authoritative only after cutover.
  v=self.vault()
  try:
   if a.cmd=='secret-describe':return v.describe(self.secret_ref(a.ref))
   if a.cmd=='secret-classification':return v.classification(self.secret_ref(a.ref))
   if a.cmd=='secret-classify':return v.classify(self.secret_ref(a.ref),a.purpose,self.secret_category(a.category),a.expect_revision)
   if a.cmd=='secret-put':
    r=self.secret_ref(a.ref)
    if a.clipboard:
     if sys.platform!='darwin':fail('clipboard_not_supported')
     p=subprocess.run(['/usr/bin/pbpaste'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=6,check=True)
     value=p.stdout
    elif a.file:value=private_bytes(Path(a.file),8*LIMIT)
    else:value=sys.stdin.buffer.read(8*LIMIT+1)
    return v.put(r,value,a.kind,a.expect_version,a.expires_at,purpose=a.purpose,category=self.secret_category(a.category),expect_classification_revision=a.expect_classification_revision) if a.purpose or a.category is not None or a.expect_classification_revision else v.put(r,value,a.kind,a.expect_version,a.expires_at)
   # Exact owner-maintained operation ticket: no arbitrary command or ticket output.
   if not NAME.fullmatch(a.operation):fail('invalid_operation')
   path=self.c.get('vault',{}).get('operations',{}).get(a.operation)
   if not path:fail('operation_not_granted')
   t=json.loads(private_bytes(Path(path),8192))
   if t.get('agent')!=self.profile or t.get('operation')!=a.operation:fail('operation_scope_denied')
   if t.get('version')==2:
    from operations import MultiGrant
    return MultiGrant(v,self.c['vault']['namespaces']).execute(t['grant_id'],t['token'],self.profile,a.operation)
   from grants import GrantManager
   return GrantManager(v).execute(t['grant_id'],t['token'],self.profile,a.operation)
  finally:v.close()

def parser():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--profile',required=True);p.add_argument('--config-dir',default=str(Path.home()/'.config/siyuan-agent-hub/agents'))
 s=p.add_subparsers(dest='cmd',required=True)
 s.add_parser('doctor');s.add_parser('new-id');r=s.add_parser('reconcile');r.add_argument('--limit',type=int,default=40);r=s.add_parser('source-guard');r.add_argument('--limit',type=int,default=200);v=r.add_mutually_exclusive_group();v.add_argument('--git-index',action='store_true',help='Verify staged bytes for Git commit');v.add_argument('--working-tree',action='store_true',help='Verify current editing files only')
 for cmd in ('recall','task-start','knowledge-search','memory-search','memory-inbox-search'):
  z=s.add_parser(cmd);z.add_argument('query');z.add_argument('--limit',type=int,default=6 if cmd in ('recall','task-start') else 12)
  if cmd in ('recall','task-start'):z.add_argument('--budget',type=int,default=8192)
  if cmd=='task-start':z.add_argument('--audit',action='store_true')
 z=s.add_parser('knowledge-read');z.add_argument('id')
 for cmd in ('knowledge-save','memory-propose','memory-confirm','task-finish','source-capture'):s.add_parser(cmd)
 z=s.add_parser('secret-describe');z.add_argument('ref')
 z=s.add_parser('secret-classification');z.add_argument('ref')
 z=s.add_parser('secret-classify');z.add_argument('ref');z.add_argument('--purpose',required=True);z.add_argument('--category');z.add_argument('--expect-revision',type=int,required=True)

 z=s.add_parser('secret-put');z.add_argument('ref');source=z.add_mutually_exclusive_group(required=True);source.add_argument('--file');source.add_argument('--clipboard',action='store_true');source.add_argument('--stdin',action='store_true');z.add_argument('--kind',choices=['text','json','binary'],default='text');z.add_argument('--expect-version',type=int,default=0);z.add_argument('--expires-at',type=int);z.add_argument('--purpose');z.add_argument('--category');z.add_argument('--expect-classification-revision',type=int,default=0)
 z=s.add_parser('secret-run');z.add_argument('operation')
 return p
def main():
 os.umask(0o077);a=parser().parse_args()
 try:
  if a.cmd=='new-id':out={'operation_id':opid()}
  else:
   compact=a.cmd in ('recall','task-start')
   if compact:
    from context import pack
    checked_text(a.query,512)
    if not 2048<=a.budget<=16384 or not 1<=a.limit<=12:fail('invalid_context_budget_or_limit')
   try:h=Hub(a.profile,a.config_dir,read_deadline=time.monotonic()+15 if compact else None)
   except Exception as e:
    if not compact:raise
    reason=e.code if isinstance(e,HubError) else type(e).__name__
    unavailable={'records':[],'unavailable':True,'reason':reason,'incomplete':True}
    print(json.dumps(pack(unavailable,unavailable,a.budget),ensure_ascii=False,separators=(',',':')));return 0
   lock=None
   if a.cmd in ('knowledge-save','memory-propose','memory-confirm','task-finish'):
    import fcntl
    lockpath=Path(a.config_dir).expanduser()/('write-'+digest(h.base+h.knowledge+h.inbox)[:24]+'.lock')
    fd=os.open(lockpath,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    lock=os.fdopen(fd,'a');fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
   if a.cmd=='doctor':out=h.doctor()
   elif a.cmd in ('reconcile','source-guard'):
    if not 1<=a.limit<=200:fail('invalid_limit')
    if a.cmd=='source-guard' and not a.working_tree:
     from git_index import inside,IndexView,IndexErrorState
     try:
      is_git=inside(h.root)
      if a.git_index and not is_git:fail('not_git_checkout')
      if is_git:h.index_view=IndexView(h.root)
     except IndexErrorState as e:fail(str(e))
    out=h.reconcile(a.limit)
    if a.cmd=='source-guard':
     view=getattr(h,'index_view',None)
     out['source_view']='git-index' if view else 'working-tree'
     if view:
      try:stable=view.unchanged()
      except Exception:stable=False
      if not stable:out['incomplete']=True;out['reason']='git_index_changed_during_check'
     out['ok']=not out.get('records') and not out.get('incomplete')
   elif a.cmd in ('knowledge-search','memory-search','recall','task-start','memory-inbox-search'):
    if not 1<=a.limit<=30:fail('invalid_limit')
    if a.cmd=='knowledge-search':out=h.search(a.query,a.limit)
    elif a.cmd=='memory-inbox-search':out=h.search(a.query,a.limit,h.inbox);out['candidate_only']=True
    elif a.cmd=='memory-search':out=h.mem_list(a.query,a.limit)
    else:
     from context import pack
     def read_or_degrade(fn):
      try:return fn()
      except Exception as e:return {'records':[],'unavailable':True,'reason':e.code if isinstance(e,HubError) else type(e).__name__,'incomplete':True}
     knowledge=read_or_degrade(lambda:h.search(a.query,a.limit))
     memory=read_or_degrade(lambda:h.mem_list(a.query,min(a.limit,4)))
     audit=read_or_degrade(lambda:h.reconcile(40)) if a.cmd=='task-start' and a.audit and h.root else None
     out=pack(knowledge,memory,a.budget,audit)
   elif a.cmd=='source-capture':
    h.check_notebooks();d=json_input()
    if set(d)!={'source_dependencies','tree_guard'}:fail('invalid_capture_fields')
    snap=h.source_snapshot(d['source_dependencies'],d['tree_guard'])
    out={'ok':True,'source_digest':source_digest(snap),'git_commit':snap.get('git_commit'),'files':list(snap['files']),'tree_guard':snap['tree_guard']}
   elif a.cmd=='knowledge-read':out=h.read(a.id)
   elif a.cmd=='knowledge-save':out=h.save_doc(json_input())
   elif a.cmd=='memory-propose':out=h.save_doc(json_input(),True)
   elif a.cmd=='memory-confirm':out=h.memory_write(json_input())
   elif a.cmd=='task-finish':out=h.task_finish(json_input())
   else:out=h.secret_command(a)
  print(json.dumps(out,ensure_ascii=False,separators=(',',':')) if a.cmd in ('recall','task-start') else json.dumps(out,ensure_ascii=False));return 0 if out.get('ok',True) else 1
 except HubError as e:print(json.dumps({'ok':False,'error':e.code}));return 1
 except Exception as e:print(json.dumps({'ok':False,'error':type(e).__name__}));return 1
if __name__=='__main__':sys.exit(main())
