#!/usr/bin/env python3
"""Owner-only interactive setup. Never prints API token or grants access automatically."""
import getpass,json,os,re,sys
from pathlib import Path
from hub import Hub,NAME,ID,HubError
def main():
 if not sys.stdin.isatty():raise SystemExit('Owner local terminal required.')
 os.umask(0o077)
 profile=input('Profile name: ').strip()
 if not NAME.fullmatch(profile):raise SystemExit('Invalid profile.')
 d=Path.home()/'.config/siyuan-agent-hub/agents';d.mkdir(parents=True,exist_ok=True,mode=0o700)
 if d.lstat().st_mode&0o077 or d.is_symlink():raise SystemExit('Unsafe profile directory.')
 p=d/(profile+'.json');t=d/(profile+'.token')
 if p.exists() or t.exists():raise SystemExit('Existing profile; owner must review before replacing.')
 endpoint=input('Exact Agent Hub loopback endpoint http://127.0.0.1:PORT: ').strip()
 workspace=input('Exact authorized SiYuan Agent Hub workspace directory (absolute): ').strip()
 if not Path(workspace).is_absolute() or not Path(workspace).is_dir():raise SystemExit('Invalid workspace.')
 knowledge=input('Authorized knowledge notebook ID: ').strip()
 inbox=input('Separate candidate-memory notebook ID: ').strip()
 project_root=input('Authorized project source root (absolute local path; empty for non-code workspace): ').strip()
 scope=input('Exact native memory scope (workspace/personal:NAME/company:NAME/project:NAME): ').strip()
 native=input('Owner enabled native memory and consents to read this exact scope? [yes/no] ')=='yes'
 write=native and input('Allow explicitly confirmed native memory writes (may refresh via configured memory model)? [yes/no] ')=='yes'
 token=getpass.getpass('Local Agent Hub API token (hidden): ').strip()
 if not ID.fullmatch(knowledge) or not ID.fullmatch(inbox) or knowledge==inbox or not token:raise SystemExit('Invalid setup values.')
 cfg={'schema':1,'profile':profile,'endpoint':endpoint,'workspace_dir':str(Path(workspace).resolve(strict=True)),'token_file':str(t),'knowledge_notebook':knowledge,'memory_inbox_notebook':inbox,'memory_scope':scope,'native_memory_enabled':native,'allow_confirmed_memory_writes':write,'vault':{'authoritative':False}}
 if project_root:
  if not Path(project_root).is_absolute() or not Path(project_root).is_dir():raise SystemExit('Invalid project root.')
  cfg['project_root']=str(Path(project_root).resolve(strict=True))
 created_t=False;created_p=False
 try:
  fd=os.open(t,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
  created_t=True
  with os.fdopen(fd,'w') as f:f.write(token)
  fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
  created_p=True
  with os.fdopen(fd,'w') as f:json.dump(cfg,f,indent=2)
  result=Hub(profile,d).doctor()
 except Exception:
  # Remove only the fresh candidate created by this invocation, never an existing profile.
  if created_p:p.unlink()
  if created_t:t.unlink()
  raise SystemExit('Connection validation failed; no new profile retained.')
 print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
