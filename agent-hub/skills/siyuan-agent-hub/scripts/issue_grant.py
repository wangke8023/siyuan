#!/usr/bin/env python3
"""Owner-only: provision exact pre-approved local operation; ticket written to private file."""
import argparse, json, os, sys, time
from pathlib import Path
from hub import Hub,NAME
def main():
 if not sys.stdin.isatty():raise SystemExit('Owner local terminal required.')
 p=argparse.ArgumentParser();p.add_argument('profile');p.add_argument('operation');p.add_argument('executable');p.add_argument('--reference');p.add_argument('--env-name');p.add_argument('--arguments-json',default='[]');p.add_argument('--env',action='append',default=[]);p.add_argument('--file-env',action='append',default=[]);p.add_argument('--stdin-json',action='append',default=[]);p.add_argument('--minutes',type=int,default=10);p.add_argument('--uses',type=int,default=1);a=p.parse_args()
 if not NAME.fullmatch(a.operation) or not 1<=a.minutes<=1440 or not 1<=a.uses<=100:raise SystemExit('Invalid operation.')
 os.umask(0o077);d=Path.home()/'.config/siyuan-agent-hub/agents';h=Hub(a.profile,d)
 if bool(a.reference)!=bool(a.env_name):raise SystemExit('reference and env-name must be paired.')
 args=json.loads(a.arguments_json)
 bindings=[]
 if a.reference:
  h.secret_ref(a.reference);bindings.append({'mode':'env','name':a.env_name,'ref':a.reference})
 for mode,items in (('env',a.env),('file',a.file_env),('stdin-json',a.stdin_json)):
  for item in items:
   key,sep,ref=item.partition('=')
   if not sep:raise SystemExit('Invalid binding.')
   h.secret_ref(ref);bindings.append({'mode':mode,'name':key,'ref':ref})
 if not bindings:raise SystemExit('At least one credential binding required.')
 ticket_path=d/(a.profile+'.'+a.operation+'.ticket.json')
 if ticket_path.exists():raise SystemExit('Existing ticket; revoke and replace explicitly.')
 print('Profile:',a.profile,'Operation:',a.operation,'Reference:',a.reference,'Executable:',a.executable,'Argument list:',args,'Bindings:',bindings,'Uses:',a.uses,'Minutes:',a.minutes)
 if input('Approve this exact operation? Type YES: ')!='YES':return
 v=h.vault()
 try:
  from operations import MultiGrant
  manager=MultiGrant(v,h.c['vault']['namespaces'])
  t=manager.issue(agent=a.profile,operation=a.operation,executable=a.executable,arguments=args,bindings=bindings,expires=int(time.time())+a.minutes*60,max_uses=a.uses)
  try:
   fd=os.open(ticket_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
   with os.fdopen(fd,'w') as f:json.dump(t,f)
  except Exception:
   manager.revoke(t['grant_id']);raise
  print('Ticket created in profile directory. Owner must register the file path under vault.operations; never copy ticket contents to an Agent.')
 finally:v.close()
if __name__=='__main__':
 try:main()
 except Exception:raise SystemExit('Owner grant creation failed; check scope, exact executable, and vault state.')
