"""Local Agent Hub vault. No secret material is returned by diagnostics or CLI.

Only trusted local consumers may call get/resolve. Keep this module out of the
SiYuan document renderer, plugin JS, search index, network and MCP text tools.
"""
from __future__ import annotations
import contextlib
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAX_BYTES=8*1024*1024
NAME=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$')
STATE=Path.home()/'Library'/'Application Support'/'SiYuanAgentHub'/'secure-vault'

class VaultError(Exception):
    pass

def private_directory(path:Path):
    path=Path(path)
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    s=path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:
        raise VaultError('unsafe_state_directory')

def private_file(path:Path, *, create:bytes|None=None):
    if create is not None:
        try:
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd,'wb') as fh:
                fh.write(create);fh.flush();os.fsync(fh.fileno())
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as fh:
        st=os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
            raise VaultError('unsafe_state_file')
        return fh.read() if path.name=='vault.key' else None

def parse_ref(ref):
    if not isinstance(ref,str) or not ref.startswith('secret://'):
        raise VaultError('invalid_reference')
    parts=ref[9:].split('/')
    if len(parts)!=2 or not all(NAME.fullmatch(part) for part in parts):
        raise VaultError('invalid_reference')
    return tuple(parts)

def aad(ns,k,version,kind,expires,created):
    return json.dumps(['agent-hub-v1',ns,k,version,kind,expires,created],ensure_ascii=True,separators=(',',':')).encode()

def validate(value,kind):
    if kind not in ('text','json','binary') or not isinstance(value,bytes) or len(value)>MAX_BYTES:
        raise VaultError('invalid_payload')
    if kind!='binary':
        value.decode('utf-8')
    if kind=='json':
        json.loads(value)

SCHEMA='''
CREATE TABLE IF NOT EXISTS credential_versions (
  namespace TEXT NOT NULL, secret_key TEXT NOT NULL, version INTEGER NOT NULL CHECK(version > 0),
  kind TEXT NOT NULL CHECK(kind IN ('text','json','binary')), expires_at INTEGER,
  created_at TEXT NOT NULL, ciphertext BLOB NOT NULL,
  PRIMARY KEY(namespace,secret_key,version)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS credential_audit (
  id INTEGER PRIMARY KEY, namespace TEXT NOT NULL, secret_key TEXT NOT NULL,
  version INTEGER NOT NULL, action TEXT NOT NULL CHECK(action IN ('put','get','import')),
  occurred_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS migration_receipt (
  id INTEGER PRIMARY KEY CHECK(id=1), source TEXT NOT NULL,
  version_count INTEGER NOT NULL, key_count INTEGER NOT NULL, imported_at INTEGER NOT NULL
);
'''

class AgentVault:
    def __init__(self,state:Path=STATE,*,create=False):
        self.state=Path(state)
        if create:
            private_directory(self.state)
        else:
            st=self.state.lstat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
                raise VaultError('unsafe_state_directory')
        keyfile=self.state/'vault.key'; dbfile=self.state/'vault.sqlite3'
        # Never generate a replacement key for an existing database. A partial
        # setup deliberately fails and must be recovered, not silently reset.
        if create and not keyfile.exists() and not dbfile.exists():
            key=private_file(keyfile,create=os.urandom(32))
            private_file(dbfile,create=b'')
        else:
            key=private_file(keyfile)
            private_file(dbfile)
        if len(key)!=32:
            raise VaultError('invalid_key')
        self.cipher=AESGCM(key)
        self.db=sqlite3.connect(dbfile,timeout=10,isolation_level=None)
        self.db.execute('PRAGMA trusted_schema=OFF')
        self.db.execute('PRAGMA journal_mode=DELETE')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA secure_delete=ON')
        if create:
            self.db.executescript(SCHEMA)
        else:
            self.db.execute('SELECT 1 FROM credential_versions LIMIT 1')
    def close(self):
        self.db.close()
    @contextlib.contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
    def _encrypt(self, row, value):
        nonce=os.urandom(12)
        return nonce+self.cipher.encrypt(nonce,value,aad(*row))
    def _decrypt(self,row,ciphertext):
        return self.cipher.decrypt(ciphertext[:12],ciphertext[12:],aad(*row))
    def _latest(self,ns,key):
        return self.db.execute('SELECT namespace,secret_key,version,kind,expires_at,created_at,ciphertext FROM credential_versions WHERE namespace=? AND secret_key=? ORDER BY version DESC LIMIT 1',(ns,key)).fetchone()
    def _audit(self,ns,key,version,action):
        self.db.execute('INSERT INTO credential_audit(namespace,secret_key,version,action,occurred_at) VALUES(?,?,?,?,?)',(ns,key,version,action,int(time.time())))
    def describe(self,ref):
        ns,key=parse_ref(ref);row=self._latest(ns,key)
        if row is None:
            raise VaultError('secret_not_found')
        return {'key':key,'value':ref,'version':row[2],'kind':row[3],'expires_at':row[4],'expired':row[4] is not None and row[4]<=int(time.time())}
    def put(self,ref,value,kind='text',expect_version=0,expires=None):
        ns,key=parse_ref(ref);validate(value,kind)
        if expires is not None and (type(expires) is not int or expires<=int(time.time())):
            raise VaultError('expiration_must_be_future')
        with self.transaction():
            previous=self._latest(ns,key)
            if (previous[2] if previous else 0)!=expect_version:
                raise VaultError('version_conflict')
            version=expect_version+1;created=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
            row=(ns,key,version,kind,expires,created)
            self.db.execute('INSERT INTO credential_versions VALUES(?,?,?,?,?,?,?)',(*row,self._encrypt(row,value)))
            self._audit(ns,key,version,'put')
        return {'key':key,'value':ref,'version':version,'kind':kind}
    def get(self,ref):
        ns,key=parse_ref(ref)
        with self.transaction():
            row=self._latest(ns,key)
            if row is None:
                raise VaultError('secret_not_found')
            if row[4] is not None and row[4]<=int(time.time()):
                raise VaultError('secret_expired')
            value=self._decrypt(row[:6],row[6]);self._audit(ns,key,row[2],'get')
        return value
    def resolve(self,bindings):
        return {key:self.get(ref) for key,ref in bindings.items()}
    def import_versions(self,source_rows,expected_count,source='agent-secrets-mysql'):
        """Atomic idempotent migration of ALL historical versions, incl expired.
        Source iterable yields metadata and plaintext only within this process.
        Existing divergent rows or extra target versions stop the entire import.
        """
        if type(expected_count) is not int or expected_count<0:
            raise VaultError('invalid_expected_count')
        seen=set();keys=set();new_count=0
        with self.transaction():
            for row,value in source_rows:
                ns,key,version,kind,expires,created=row
                parse_ref(f'secret://{ns}/{key}');validate(value,kind)
                if type(version) is not int or version<=0 or (expires is not None and type(expires) is not int) or not isinstance(created,str):
                    raise VaultError('invalid_source_metadata')
                pk=(ns,key,version)
                if pk in seen:
                    raise VaultError('duplicate_source_version')
                seen.add(pk);keys.add((ns,key))
                old=self.db.execute('SELECT namespace,secret_key,version,kind,expires_at,created_at,ciphertext FROM credential_versions WHERE namespace=? AND secret_key=? AND version=?',pk).fetchone()
                if old is None:
                    encrypted=self._encrypt(row,value)
                    self.db.execute('INSERT INTO credential_versions VALUES(?,?,?,?,?,?,?)',(*row,encrypted))
                    self._audit(ns,key,version,'import');new_count+=1
                    old=self.db.execute('SELECT namespace,secret_key,version,kind,expires_at,created_at,ciphertext FROM credential_versions WHERE namespace=? AND secret_key=? AND version=?',pk).fetchone()
                # Verify actual persisted row and authentication; never emit a
                # digest of a password or even a per-item match result.
                if tuple(old[:6])!=tuple(row) or not hmac.compare_digest(self._decrypt(old[:6],old[6]),value):
                    raise VaultError('migration_mismatch')
            if len(seen)!=expected_count or self.db.execute('SELECT COUNT(*) FROM credential_versions').fetchone()[0]!=expected_count:
                raise VaultError('migration_count_mismatch')
            self.db.execute('INSERT INTO migration_receipt VALUES(1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET source=excluded.source,version_count=excluded.version_count,key_count=excluded.key_count,imported_at=excluded.imported_at',(source,len(seen),len(keys),int(time.time())))
        return {'version_count':len(seen),'key_count':len(keys),'new_versions':new_count,'verified':True}
    def inventory(self):
        versions=self.db.execute('SELECT COUNT(*) FROM credential_versions').fetchone()[0]
        distinct=self.db.execute('SELECT COUNT(*) FROM (SELECT DISTINCT namespace,secret_key FROM credential_versions)').fetchone()[0]
        return {'version_count':versions,'key_count':distinct,'plaintext_output':False}
