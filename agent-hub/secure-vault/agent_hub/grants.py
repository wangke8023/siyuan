"""Scoped native operation grants, never a tool returning plaintext.

Owner-only creation; trusted local Agent adapters consume opaque bearer tickets.
The host fixes the executable, hash, arguments, reference, secret version and env
binding before approval. Arbitrary same-OS-user programs are outside this trust
boundary; a subprocess sandbox is not provided by this module.
"""
from __future__ import annotations
import hashlib,hmac,json,os,re,secrets,stat,subprocess,time,uuid
from pathlib import Path
from secure_vault import AgentVault,VaultError,parse_ref

NAME=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$')
ENV=re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
SCHEMA='''
CREATE TABLE IF NOT EXISTS operation_grants (
 id TEXT PRIMARY KEY, token_hash BLOB NOT NULL, agent TEXT NOT NULL, operation TEXT NOT NULL,
 expires_at INTEGER NOT NULL, remaining INTEGER NOT NULL CHECK(remaining>=0), revoked INTEGER NOT NULL DEFAULT 0,
 ciphertext BLOB NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS operation_grant_audit (
 id INTEGER PRIMARY KEY, grant_id TEXT NOT NULL, event TEXT NOT NULL,
 occurred_at INTEGER NOT NULL, result INTEGER
);
'''

def hash_file(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as fh:
        st=os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o022 or not (st.st_mode&0o111):raise VaultError('untrusted_executable')
        digest=hashlib.sha256()
        for data in iter(lambda:fh.read(1024*1024),b''):digest.update(data)
        return digest.hexdigest()

def aad(identifier,agent,operation,expires,token_hash):
    return json.dumps(['agent-hub-operation-v1',identifier,agent,operation,expires,token_hash.hex()],separators=(',',':')).encode()

class GrantManager:
    def __init__(self,vault:AgentVault):self.vault=vault;self.db=vault.db;self.db.executescript(SCHEMA)
    def issue(self,*,agent,operation,ref,executable,arguments,environment_key,expires_at,max_uses=1,timeout=60):
        if not all(isinstance(n,str) and NAME.fullmatch(n) for n in (agent,operation)) or not ENV.fullmatch(environment_key):raise VaultError('invalid_scope')
        if environment_key in {'PATH','HOME','SHELL','BASH_ENV','ENV','PYTHONPATH','LD_PRELOAD','DYLD_INSERT_LIBRARIES'} or environment_key.startswith(('LD_','DYLD_')):raise VaultError('unsafe_environment_binding')
        if type(expires_at) is not int or not int(time.time())<expires_at<=int(time.time())+86400 or type(max_uses) is not int or not 1<=max_uses<=100 or type(timeout) is not int or not 1<=timeout<=300:raise VaultError('invalid_scope')
        if not isinstance(arguments,list) or len(arguments)>64 or not all(isinstance(a,str) and len(a)<=4096 and '\0' not in a and not a.startswith('secret://') for a in arguments):raise VaultError('invalid_arguments')
        path=Path(executable)
        if not path.is_absolute():raise VaultError('absolute_executable_required')
        path=path.resolve(strict=True)
        if path.name in {'sh','bash','zsh','fish','dash','env','sudo','osascript','node','python','python3','perl','ruby'} or path.name.startswith(('python3.','node-')):raise VaultError('general_interpreter_not_supported')
        fingerprint=hash_file(path);ns,key=parse_ref(ref)
        with self.vault.transaction():
            row=self.vault._latest(ns,key)
            if row is None or (row[4] is not None and row[4]<=int(time.time())):raise VaultError('secret_unavailable')
            spec={'ref':ref,'version':row[2],'executable':str(path),'sha256':fingerprint,'arguments':arguments,'environment_key':environment_key,'timeout':timeout}
            token=secrets.token_urlsafe(32);token_hash=hashlib.sha256(token.encode()).digest();identifier=str(uuid.uuid4());nonce=os.urandom(12)
            encrypted=nonce+self.vault.cipher.encrypt(nonce,json.dumps(spec,separators=(',',':')).encode(),aad(identifier,agent,operation,expires_at,token_hash))
            self.db.execute('INSERT INTO operation_grants VALUES(?,?,?,?,?,?,0,?)',(identifier,token_hash,agent,operation,expires_at,max_uses,encrypted))
            self._audit(identifier,'issued')
        return {'grant_id':identifier,'token':token,'agent':agent,'operation':operation,'expires_at':expires_at}
    def _audit(self,identifier,event,result=None):self.db.execute('INSERT INTO operation_grant_audit(grant_id,event,occurred_at,result) VALUES(?,?,?,?)',(identifier,event,int(time.time()),result))
    def revoke(self,identifier):
        with self.vault.transaction():
            self.db.execute('UPDATE operation_grants SET revoked=1 WHERE id=?',(identifier,));self._audit(identifier,'revoked')
    def execute(self,identifier,token,agent,operation):
        if not isinstance(token,str) or len(token)>128:raise VaultError('grant_denied')
        with self.vault.transaction():
            row=self.db.execute('SELECT token_hash,agent,operation,expires_at,remaining,revoked,ciphertext FROM operation_grants WHERE id=?',(identifier,)).fetchone()
            if row is None or row[5] or row[4]<=0 or row[3]<=int(time.time()) or row[1]!=agent or row[2]!=operation or not hmac.compare_digest(row[0],hashlib.sha256(token.encode()).digest()):raise VaultError('grant_denied')
            spec=json.loads(self.vault.cipher.decrypt(row[6][:12],row[6][12:],aad(identifier,agent,operation,row[3],row[0])))
            if hash_file(spec['executable'])!=spec['sha256']:raise VaultError('executable_changed')
            ns,key=parse_ref(spec['ref']);secret=self.vault._latest(ns,key)
            if secret is None or secret[2]!=spec['version'] or (secret[4] is not None and secret[4]<=int(time.time())):raise VaultError('credential_version_changed')
            value=self.vault._decrypt(secret[:6],secret[6]).decode('utf-8')
            if '\0' in value:raise VaultError('invalid_injection')
            # Reserve the use before starting the external command: if the process
            # crashes or the result is lost, it must not be retried implicitly.
            self.db.execute('UPDATE operation_grants SET remaining=remaining-1 WHERE id=?',(identifier,));self._audit(identifier,'reserved');self.vault._audit(ns,key,secret[2],'get')
        env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin',spec['environment_key']:value}
        try:
            code=subprocess.run([spec['executable'],*spec['arguments']],env=env,cwd=self.vault.state,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=spec['timeout'],check=False).returncode
        except subprocess.TimeoutExpired:
            with self.vault.transaction():self._audit(identifier,'unknown_timeout')
            return {'ok':False,'state':'unknown','output':'suppressed'}
        except OSError:
            with self.vault.transaction():self._audit(identifier,'launch_failed')
            return {'ok':False,'state':'launch_failed','output':'suppressed'}
        with self.vault.transaction():self._audit(identifier,'completed',code)
        return {'ok':code==0,'exit_code':code,'output':'suppressed'}
