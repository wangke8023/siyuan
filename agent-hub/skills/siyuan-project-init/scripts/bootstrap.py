#!/usr/bin/env python3
"""One-time, scoped project bootstrap. Read-only inventory and explicit verified baseline plan."""
from __future__ import annotations
import argparse, collections, hashlib, json, os, re, stat, subprocess, sys, time
from pathlib import Path
LIMIT=1048576
DENIED={'.git','.env','.ssh','.aws','node_modules','target','dist','build','output','.venv','vendor','__pycache__','.build','.cache','credentials','secrets'}
FILE_NAMES={'README','README.md','AGENTS.md','CLAUDE.md','CONTRIBUTING.md','LICENSE','Dockerfile','compose.yaml','compose.yml','docker-compose.yml','Makefile','package.json','pyproject.toml','requirements.txt','Cargo.toml','go.mod','pom.xml','build.gradle','settings.gradle','Package.swift','Gemfile','tsconfig.json','vite.config.ts','webpack.config.js','Justfile','CMakeLists.txt','Info.plist'}
SUFFIXES={'.py','.go','.rs','.swift','.java','.kt','.js','.jsx','.ts','.tsx','.vue','.svelte','.cs','.c','.h','.cpp','.hpp','.m','.mm','.sql','.sh','.php','.rb','.dart','.ets','.proto','.graphql'}
class Error(Exception):pass
def fail(code):raise Error(code)
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def sha(x):return hashlib.sha256(canonical(x)).hexdigest()
def rootdir(path):
 p=Path(path).expanduser().resolve(strict=True)
 if not p.is_dir() or p==Path.home().resolve() or p==Path(p.anchor):fail('explicit_project_root_required')
 return p
def permitted(rel):
 p=Path(rel)
 return not p.is_absolute() and '..' not in p.parts and bool(p.parts) and not any(x.lower() in DENIED or x.lower().startswith(('.env.','id_rsa','id_ed25519','credential','secret','token.')) or x.lower().endswith(('.pem','.key','.p12','.pfx','.kdbx','.sqlite','.sqlite3','.jks')) for x in p.parts)
def git(root,*args):
 env={**os.environ,'GIT_OPTIONAL_LOCKS':'0','GIT_NO_LAZY_FETCH':'1','GIT_TERMINAL_PROMPT':'0'}
 p=subprocess.run(['git','-C',str(root),*args],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,check=True,env=env)
 if len(p.stdout)>4*LIMIT:fail('inventory_budget_exceeded')
 return p.stdout
def inventory(root):
 is_git=False;head=None;dirty=None;paths=[];nested_skipped=0
 try:is_git=git(root,'rev-parse','--is-inside-work-tree').strip()==b'true'
 except (OSError,subprocess.SubprocessError):
  if any((p/'.git').exists() for p in [root,*root.parents]):fail('project_git_unavailable')
 if is_git:
  try:head=git(root,'rev-parse','HEAD').decode().strip()
  except subprocess.CalledProcessError:head=None
  paths=sorted(set(os.fsdecode(v) for v in git(root,'ls-files','-c','-o','--exclude-standard','-z','--','.').split(b'\0') if v));dirty=bool(git(root,'status','--porcelain','--untracked-files=normal','--','.'))
 else:
  deadline=time.monotonic()+10;visited=0
  for directory,dirs,files in os.walk(root,followlinks=False):
   visited+=1
   if visited>20000 or time.monotonic()>deadline:fail('inventory_budget_exceeded')
   children=[]
   for x in dirs:
    p=Path(directory)/x
    if not permitted(str(p.relative_to(root))) or p.is_symlink() or x.startswith('.'):continue
    if (p/'.git').exists():nested_skipped+=1;continue
    children.append(x)
   dirs[:]=sorted(children)
   for n in sorted(files):
    rel=str((Path(directory)/n).relative_to(root))
    if permitted(rel):paths.append(rel)
   if len(paths)>20000:fail('inventory_budget_exceeded')
 if len(paths)>20000:fail('inventory_budget_exceeded')
 counts=collections.Counter();lang=collections.Counter();candidates=[];entrypoints=[]
 for rel in paths:
  if not permitted(rel):continue
  p=root/rel
  try:
   if p.resolve(strict=True)!=p or not p.is_file():continue
  except OSError:continue
  rp=Path(rel);counts[rp.parts[0] if len(rp.parts)>1 else '.']+=1
  if rp.suffix.lower() in SUFFIXES:lang[rp.suffix.lower()]+=1
  if rp.name in FILE_NAMES or (rp.name.lower().startswith('readme') and rp.suffix.lower() in ('.md','.txt','')):candidates.append(rel)
  elif rp.suffix.lower() in SUFFIXES and rp.stem.lower() in ('main','app','index','server','router','routes','application','entry','bootstrap'):entrypoints.append(rel)
 def ordered(xs):return sorted(xs,key=lambda x:(len(Path(x).parts),x))[:60]
 return {'project':root.name,'git':is_git,'git_head':head,'dirty_worktree':dirty,'nested_repos_skipped':nested_skipped,'eligible_files':sum(counts.values()),'top_level':dict(counts.most_common(40)),'source_extensions':dict(lang.most_common(20)),'manifest_candidates':ordered(candidates),'entrypoint_candidates':ordered(entrypoints),'partial_preview':len(candidates)>60 or len(entrypoints)>60 or len(counts)>40}
def json_input():
 raw=sys.stdin.buffer.read(LIMIT+1)
 if len(raw)>LIMIT:fail('input_too_large')
 v=json.loads(raw)
 if not isinstance(v,dict):fail('invalid_json')
 return v
def runtime(args):
 p=Path(args.runtime_dir or (Path(__file__).resolve().parents[2]/'siyuan-agent-hub')).expanduser().resolve(strict=True)
 if not (p/'scripts/hub.py').is_file() or not (p/'scripts/git_index.py').is_file():fail('daily_skill_required')
 sys.path.insert(0,str(p/'scripts'))
 from hub import Hub,HubError,checked_text,source_digest,opid,identifier,rev
 return Hub,HubError,checked_text,source_digest,opid,identifier,rev
def note_ids(h,limit=200):
 # Traverse actual scoped document metadata, not potentially delayed FTS.
 h.check_notebooks();seen=set();items=[];parents=['']
 while parents:
  parent=parents.pop(0);offset=0;revision=''
  while True:
   d=h.api('/api/filetree/listDocTreeRange',{'notebook':h.knowledge,'parentID':parent,'offset':offset,'limit':50,'revision':revision})
   if not isinstance(d,dict) or d.get('stale') or d.get('box')!=h.knowledge or d.get('parentID')!=parent:fail('knowledge_directory_changed')
   revision=d.get('revision','');files=d.get('files') or []
   for f in files:
    i=f.get('id')
    if not isinstance(i,str) or not re.fullmatch(r'[0-9]{14}-[a-z0-9]{7}',i) or i in seen:fail('knowledge_directory_invalid')
    seen.add(i);items.append({'id':i,'title':str(f.get('name') or '')[:200]})
    if len(seen)>limit:fail('knowledge_directory_too_large')
    if f.get('subFileCount',0)>0:parents.append(i)
   offset+=len(files)
   if offset>=d.get('total',0):break
   if not files:fail('knowledge_directory_incomplete')
 return items
def status(h,checked_text):
 items=note_ids(h);audit=h.reconcile(200)
 preview=[]
 for row in items[:50]:
  try:title=checked_text(row['title'],200)
  except Exception:title='[withheld]'
  preview.append({'id':row['id'],'title':title})
 return {'ok':True,'profile':h.profile,'notes':len(items),'existing_records':preview,'more_records':len(items)>50,'maintenance':audit,'eligible_for_daily_use':bool(items) and not audit.get('records') and not audit.get('incomplete')}
def validate_entry(h,e,source_digest,checked_text,opid,identifier,rev,existing,seen):
 allowed={'operation_id','title','category','content','source','verification','applicability','supersedes','source_dependencies','tree_guard','source_noncode_reason','expected_source_digest','existing_review_reason'}
 if not isinstance(e,dict) or set(e)-allowed:fail('invalid_entry_fields')
 e=dict(e);e['operation_id']=identifier(e.get('operation_id') or opid())
 if e['operation_id'] in seen or e['operation_id'] in existing:fail('duplicate_operation_id')
 seen.add(e['operation_id'])
 for key,cap in [('title',256),('content',16000),('source',2048),('verification',2048),('applicability',2048)]:checked_text(e.get(key),cap)
 if e.get('category') not in ('project','decision','experience','failure','runbook','workflow','handoff','reference'):fail('invalid_category')
 old=e.get('supersedes')
 if old:
  identifier(old)
  if old not in existing:fail('supersedes_outside_current_knowledge')
  attrs=h.attrs(old,h.knowledge)
  if attrs.get('custom-agenthub-superseded-by'):fail('review_latest_revision')
 elif existing:checked_text(e.get('existing_review_reason'),512)
 e.pop('existing_review_reason',None)
 deps=e.get('source_dependencies')
 if deps is not None:
  expected=rev(e.get('expected_source_digest'))
  actual=source_digest(h.source_snapshot(deps,e.get('tree_guard',False)))
  if expected!=actual:fail('verified_source_changed')
 else:
  if e.get('tree_guard') or e.get('expected_source_digest'):fail('invalid_source_evidence')
  checked_text(e.get('source_noncode_reason'),512)
 return e
def verify_source(h,entries,source_digest):
 for e in entries:
  deps=e.get('source_dependencies')
  if deps is not None and source_digest(h.source_snapshot(deps,e.get('tree_guard',False)))!=e['expected_source_digest']:fail('verified_source_changed')
def private_plan(path):
 p=Path(path).expanduser()
 if not p.is_absolute():fail('private_absolute_plan_required')
 parent=p.parent.resolve(strict=True);st=parent.stat()
 if st.st_uid!=os.getuid() or st.st_mode&0o077:fail('private_plan_directory_required')
 if p.parent!=parent and p.parent.resolve()!=parent:fail('plan_parent_mismatch')
 return parent/p.name
def read_plan(path):
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
 with os.fdopen(fd,'rb') as f:
  st=os.fstat(f.fileno())
  if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>LIMIT:fail('private_plan_required')
  d=json.load(f)
 if not isinstance(d,dict) or set(d)!={'plan','digest'} or sha(d['plan'])!=d['digest']:fail('plan_integrity_failed')
 return d['plan'],d['digest']
def parser():
 p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--profile');p.add_argument('--config-dir',default=str(Path.home()/'.config/siyuan-agent-hub/agents'));p.add_argument('--runtime-dir')
 s=p.add_subparsers(dest='cmd',required=True)
 for c in ('inventory','status','capture'):s.add_parser(c)
 r=s.add_parser('prepare');r.add_argument('--plan',required=True)
 r=s.add_parser('apply');r.add_argument('--plan',required=True);r.add_argument('--confirm',action='store_true')
 return p
def main():
 os.umask(0o077);a=parser().parse_args()
 try:
  root=rootdir(a.root)
  if a.cmd=='inventory':out=inventory(root)
  else:
   if not a.profile:fail('authorized_profile_required')
   Hub,HubError,checked_text,source_digest,opid,identifier,rev=runtime(a)
   h=Hub(a.profile,a.config_dir)
   if h.root!=root:fail('project_profile_root_mismatch')
   h.doctor()
   if a.cmd=='status':out=status(h,checked_text)
   elif a.cmd=='capture':
    d=json_input()
    if set(d)!={'source_dependencies','tree_guard'}:fail('invalid_capture_fields')
    snap=h.source_snapshot(d['source_dependencies'],d['tree_guard']);out={'ok':True,'source_digest':source_digest(snap),'git_commit':snap.get('git_commit'),'files':list(snap['files']),'tree_guard':snap['tree_guard']}
   elif a.cmd=='prepare':
    d=json_input()
    if set(d)-{'reviewed_existing','knowledge'} or not isinstance(d.get('knowledge'),list) or not 1<=len(d['knowledge'])<=12:fail('invalid_plan_entries')
    existing_rows=note_ids(h);existing={x['id'] for x in existing_rows}
    if existing and d.get('reviewed_existing') is not True:fail('existing_knowledge_review_required')
    seen=set();entries=[validate_entry(h,e,source_digest,checked_text,opid,identifier,rev,existing,seen) for e in d['knowledge']]
    if len({e['title'].strip().casefold() for e in entries})!=len(entries):fail('duplicate_plan_titles')
    for e in entries:
     if e.get('supersedes'):continue
     t=e['title'].strip().casefold()
     for row in existing_rows:
      rt=row['title'].strip().casefold()
      if rt in (t,(e['category']+' · '+e['title']).strip().casefold()):
       fail('existing_title_review_revision')
    old=[e['supersedes'] for e in entries if e.get('supersedes')]
    if len(old)!=len(set(old)):fail('duplicate_superseded_record')
    plan={'schema':1,'profile':h.profile,'project_root':str(root),'knowledge_notebook':h.knowledge,'before_ids':sorted(existing),'knowledge':entries}
    checksum=sha(plan);path=private_plan(a.plan)
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'wb') as f:f.write(canonical({'plan':plan,'digest':checksum}));f.flush();os.fsync(f.fileno())
    out={'ok':True,'plan_digest':checksum,'records':len(entries),'existing_reviewed':len(existing),'operations':[{'id':e['operation_id'],'title':e['title'],'supersedes':e.get('supersedes')} for e in entries]}
   else:
    if not a.confirm:fail('explicit_apply_required')
    path=private_plan(a.plan);plan,checksum=read_plan(path)
    if plan.get('schema')!=1 or plan.get('profile')!=h.profile or plan.get('project_root')!=str(root) or plan.get('knowledge_notebook')!=h.knowledge:fail('plan_scope_mismatch')
    # Use the same notebook write lock as normal adapter; no concurrent Agent bootstrap writes.
    import fcntl
    from hub import digest
    lockpath=Path(a.config_dir).expanduser()/('write-'+digest(h.base+h.knowledge+h.inbox)[:24]+'.lock')
    fd=os.open(lockpath,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'a') as lock:
     fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
     entries=plan['knowledge'];before=set(plan['before_ids']);ops={e['operation_id'] for e in entries};now={x['id'] for x in note_ids(h)}
     if not before<=now or not now<=before|ops:fail('knowledge_changed_review_plan')
     verify_source(h,entries,source_digest)
     out=h.task_finish({'knowledge':entries,'memory_candidates':[]});out['plan_digest']=checksum
     try:verify_source(h,entries,source_digest)
     except Exception:out['complete']=False;out['reason']='verified_source_changed_during_apply'
   if a.cmd=='apply' and not out.get('complete'):out['ok']=False
  print(json.dumps(out,ensure_ascii=False));return 0 if out.get('ok',True) else 1
 except Exception as e:
  code=e.code if hasattr(e,'code') else str(e) if isinstance(e,Error) else type(e).__name__
  print(json.dumps({'ok':False,'error':code}));return 1
if __name__=='__main__':sys.exit(main())
