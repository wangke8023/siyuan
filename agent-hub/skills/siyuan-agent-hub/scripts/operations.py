"""Owner-issued multi-credential local grants. Uses existing Agent Hub AES-GCM vault."""
from __future__ import annotations
import hashlib,hmac,json,os,re,secrets,subprocess,tempfile,time,uuid
from pathlib import Path
ENV=re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
NAME=re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$')
DENIED={'PATH','HOME','SHELL','BASH_ENV','ENV','PYTHONPATH','PYTHONHOME','LD_PRELOAD','DYLD_INSERT_LIBRARIES','GIT_CONFIG','GIT_SSH_COMMAND','SSL_CERT_FILE','SSL_CERT_DIR'}
SCHEMA='''
CREATE TABLE IF NOT EXISTS skill_grants_v2 (
 id TEXT PRIMARY KEY, token_hash BLOB NOT NULL, agent TEXT NOT NULL, operation TEXT NOT NULL,
 expires INTEGER NOT NULL, remaining INTEGER NOT NULL CHECK(remaining>=0), revoked INTEGER NOT NULL DEFAULT 0,
 ciphertext BLOB NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS skill_grant_audit_v2 (
 id INTEGER PRIMARY KEY, grant_id TEXT NOT NULL, event TEXT NOT NULL, occurred INTEGER NOT NULL, result INTEGER
);
'''
def aad(i,agent,operation,expires,token_hash):return json.dumps(['agent-hub-skill-grant-v2',i,agent,operation,expires,token_hash.hex()],separators=(',',':')).encode()
class MultiGrant:
 def __init__(self,vault,allowed_namespaces):
  from secure_vault import VaultError,parse_ref
  from grants import hash_file
  self.v=vault;self.db=vault.db;self.allowed=set(allowed_namespaces);self.Error=VaultError;self.parse_ref=parse_ref;self.hash_file=hash_file
  self.db.executescript(SCHEMA)
 def audit(self,i,event,result=None):
  self.db.execute('INSERT INTO skill_grant_audit_v2(grant_id,event,occurred,result) VALUES(?,?,?,?)',(i,event,int(time.time()),result))
 def ref(self,r):
  ns,k=self.parse_ref(r)
  if ns not in self.allowed:raise self.Error('credential_scope_denied')
  return ns,k
 def issue(self,*,agent,operation,executable,arguments,bindings,expires,max_uses=1,timeout=60):
  if not NAME.fullmatch(agent) or not NAME.fullmatch(operation) or not isinstance(bindings,list) or not 1<=len(bindings)<=16:raise self.Error('invalid_grant_scope')
  if type(expires) is not int or not int(time.time())<expires<=int(time.time())+86400 or type(max_uses) is not int or not 1<=max_uses<=100 or type(timeout) is not int or not 1<=timeout<=300:raise self.Error('invalid_grant_scope')
  if not isinstance(arguments,list) or len(arguments)>64 or not all(isinstance(a,str) and len(a)<=4096 and '\0' not in a and not a.startswith('secret://') for a in arguments):raise self.Error('invalid_arguments')
  path=Path(executable)
  if not path.is_absolute():raise self.Error('absolute_executable_required')
  path=path.resolve(strict=True)
  if path.name in {'sh','bash','zsh','fish','dash','env','sudo','osascript','node','python','python3','perl','ruby','php','pwsh','powershell'} or path.name.startswith(('python3.','node-')):raise self.Error('general_interpreter_not_supported')
  fingerprint=self.hash_file(path)
  names=set();specs=[]
  with self.v.transaction():
   for b in bindings:
    if set(b)!={'mode','name','ref'} or b['mode'] not in ('env','file','stdin-json') or not ENV.fullmatch(b['name']) or b['name'] in names or b['name'] in DENIED or b['name'].startswith(('LD_','DYLD_','PYTHON','GIT_CONFIG')):raise self.Error('invalid_binding')
    names.add(b['name']);ns,k=self.ref(b['ref']);row=self.v._latest(ns,k)
    if row is None or (row[4] is not None and row[4]<=int(time.time())):raise self.Error('secret_unavailable')
    if b['mode']!='file' and row[3]=='binary':raise self.Error('binary_requires_file')
    specs.append({**b,'version':row[2]})
   spec={'executable':str(path),'sha256':fingerprint,'arguments':arguments,'bindings':specs,'timeout':timeout}
   t=secrets.token_urlsafe(32);th=hashlib.sha256(t.encode()).digest();i=str(uuid.uuid4());nonce=os.urandom(12)
   encrypted=nonce+self.v.cipher.encrypt(nonce,json.dumps(spec,separators=(',',':')).encode(),aad(i,agent,operation,expires,th))
   self.db.execute('INSERT INTO skill_grants_v2 VALUES(?,?,?,?,?,?,0,?)',(i,th,agent,operation,expires,max_uses,encrypted));self.audit(i,'issued')
  return {'version':2,'grant_id':i,'token':t,'agent':agent,'operation':operation,'expires_at':expires}
 def revoke(self,i):
  with self.v.transaction():
   self.db.execute('UPDATE skill_grants_v2 SET revoked=1 WHERE id=?',(i,));self.audit(i,'revoked')
 def execute(self,i,token,agent,operation):
  if not isinstance(token,str) or len(token)>128:raise self.Error('grant_denied')
  values=[]
  with self.v.transaction():
   row=self.db.execute('SELECT token_hash,agent,operation,expires,remaining,revoked,ciphertext FROM skill_grants_v2 WHERE id=?',(i,)).fetchone()
   if row is None or row[5] or row[4]<=0 or row[3]<=int(time.time()) or row[1]!=agent or row[2]!=operation or not hmac.compare_digest(row[0],hashlib.sha256(token.encode()).digest()):raise self.Error('grant_denied')
   spec=json.loads(self.v.cipher.decrypt(row[6][:12],row[6][12:],aad(i,agent,operation,row[3],row[0])))
   if self.hash_file(spec['executable'])!=spec['sha256']:raise self.Error('executable_changed')
   for b in spec['bindings']:
    ns,k=self.ref(b['ref']);secret=self.v._latest(ns,k)
    if not secret or secret[2]!=b['version'] or (secret[4] is not None and secret[4]<=int(time.time())):raise self.Error('credential_version_changed')
    raw=self.v._decrypt(secret[:6],secret[6])
    if b['mode']!='file':
     raw=raw.decode('utf-8')
     if '\0' in raw:raise self.Error('binary_requires_file')
    values.append((b,raw));self.v._audit(ns,k,secret[2],'get')
   self.db.execute('UPDATE skill_grants_v2 SET remaining=remaining-1 WHERE id=?',(i,));self.audit(i,'reserved')
  env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin'};stdin_data={}
  try:
   with tempfile.TemporaryDirectory(prefix='skill-grant-',dir=self.v.state) as tmp:
    for n,(b,raw) in enumerate(values):
     if b['mode']=='env':env[b['name']]=raw
     elif b['mode']=='stdin-json':stdin_data[b['name']]=raw
     else:
      path=Path(tmp)/str(n)
      fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
      with os.fdopen(fd,'wb') as f:f.write(raw)
      env[b['name']]=str(path)
    inp=json.dumps(stdin_data,ensure_ascii=False).encode() if stdin_data else None
    r=subprocess.run([spec['executable'],*spec['arguments']],env=env,cwd=self.v.state,stdin=None if inp is not None else subprocess.DEVNULL,input=inp,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=spec['timeout'],check=False)
  except subprocess.TimeoutExpired:
   with self.v.transaction():self.audit(i,'unknown_timeout')
   return {'ok':False,'state':'unknown','output':'suppressed'}
  except Exception:
   with self.v.transaction():self.audit(i,'unknown_or_launch_failed')
   return {'ok':False,'state':'unknown','output':'suppressed'}
  with self.v.transaction():self.audit(i,'completed',r.returncode)
  return {'ok':r.returncode==0,'exit_code':r.returncode,'output':'suppressed'}
