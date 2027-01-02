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
import uuid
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

PURPOSES=('unclassified','password','api-key','access-token','cloud-credential','ssh-key','tls-key',
          'signing-key','encryption-key','database-credential','service-account','session-cookie','other')
CATEGORY_ID=re.compile(r'^cat-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
CATEGORY_LIMIT=2000
MAX_REVISION=2**53-1

def category_label(value):
    if not isinstance(value,str):
        raise VaultError('invalid_category_name')
    value=value.strip()
    try: length=len(value.encode('utf-16-le'))//2
    except UnicodeError: raise VaultError('invalid_category_name')
    if not 1<=length<=40 or any(ord(c)<32 or ord(c)==127 for c in value):
        raise VaultError('invalid_category_name')
    return value

def category_aad(identifier,revision):
    return json.dumps(['agent-hub-credential-category-v1',identifier,revision],separators=(',',':')).encode()

CLASSIFICATION_SCHEMA='''CREATE TABLE IF NOT EXISTS credential_categories (
  id TEXT PRIMARY KEY, revision INTEGER NOT NULL CHECK(revision>0),
  ciphertext BLOB NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS credential_classifications (
  namespace TEXT NOT NULL, secret_key TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
  purpose TEXT NOT NULL, category_id TEXT,
  PRIMARY KEY(namespace,secret_key)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS credential_classification_filter ON credential_classifications(purpose,category_id);
'''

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
        # Additive, idempotent metadata migration. Original credential rows,
        # cipher AAD and history are never rewritten, including on SDK rollback.
        self.db.executescript(CLASSIFICATION_SCHEMA)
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
    def put(self,ref,value,kind='text',expect_version=0,expires=None,*,purpose=None,category=None,expect_classification_revision=0):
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
            if purpose is not None:
                self._classify_locked(ref,purpose,category,expect_classification_revision)
            elif category is not None or expect_classification_revision!=0:
                raise VaultError('classification_purpose_required')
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
    def _category(self,row):
        identifier,revision,ciphertext=row
        if not CATEGORY_ID.fullmatch(identifier) or not 1<=revision<=MAX_REVISION:
            raise VaultError('invalid_category_metadata')
        try:
            label=self.cipher.decrypt(ciphertext[:12],ciphertext[12:],category_aad(identifier,revision)).decode('utf-8')
            if category_label(label)!=label:raise VaultError('invalid_category_metadata')
        except Exception as exc:raise VaultError('invalid_category_metadata') from exc
        return {'id':identifier,'name':label,'revision':revision}
    def list_categories(self):
        rows=self.db.execute('SELECT id,revision,ciphertext FROM credential_categories ORDER BY id LIMIT ?',(CATEGORY_LIMIT+1,)).fetchall()
        if len(rows)>CATEGORY_LIMIT:raise VaultError('category_limit')
        return sorted((self._category(row) for row in rows),key=lambda item:(item['name'].casefold(),item['id']))
    def save_category(self,name,identifier=None,expect_revision=0):
        name=category_label(name)
        if type(expect_revision) is not int or not 0<=expect_revision<MAX_REVISION:
            raise VaultError('invalid_category_revision')
        if identifier is None:
            if expect_revision!=0:raise VaultError('invalid_category_revision')
            identifier='cat-'+str(uuid.uuid4())
        elif not isinstance(identifier,str) or not CATEGORY_ID.fullmatch(identifier):
            raise VaultError('invalid_category_id')
        with self.transaction():
            rows=self.list_categories()
            current=next((row for row in rows if row['id']==identifier),None)
            if (current['revision'] if current else 0)!=expect_revision:
                raise VaultError('category_revision_conflict')
            if current is None and len(rows)>=CATEGORY_LIMIT:raise VaultError('category_limit')
            if any(row['id']!=identifier and row['name'].casefold()==name.casefold() for row in rows):
                raise VaultError('category_name_duplicate')
            revision=expect_revision+1
            nonce=os.urandom(12)
            ciphertext=nonce+self.cipher.encrypt(nonce,name.encode('utf-8'),category_aad(identifier,revision))
            self.db.execute('INSERT INTO credential_categories VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,ciphertext=excluded.ciphertext',(identifier,revision,ciphertext))
        return {'id':identifier,'name':name,'revision':revision}
    def classification(self,ref):
        ns,key=parse_ref(ref)
        if self._latest(ns,key) is None:raise VaultError('secret_not_found')
        row=self.db.execute('SELECT revision,purpose,category_id FROM credential_classifications WHERE namespace=? AND secret_key=?',(ns,key)).fetchone()
        if row is None:return {'reference':ref,'purpose':'unclassified','category_id':None,'revision':0}
        revision,purpose,category=row
        if not (1<=revision<=MAX_REVISION and purpose in PURPOSES and (category is None or CATEGORY_ID.fullmatch(category))):
            raise VaultError('invalid_classification')
        return {'reference':ref,'purpose':purpose,'category_id':category,'revision':revision}
    def _classify_locked(self,ref,purpose,category,expect_revision):
        ns,key=parse_ref(ref)
        if not isinstance(purpose,str) or purpose not in PURPOSES or (category is not None and (not isinstance(category,str) or not CATEGORY_ID.fullmatch(category))) or type(expect_revision) is not int or not 0<=expect_revision<MAX_REVISION:
            raise VaultError('invalid_classification')
        current=self.classification(ref)
        if current['revision']!=expect_revision:raise VaultError('classification_revision_conflict')
        if category is not None and self.db.execute('SELECT 1 FROM credential_categories WHERE id=?',(category,)).fetchone() is None:
            raise VaultError('category_not_found')
        revision=expect_revision+1
        self.db.execute('INSERT INTO credential_classifications VALUES(?,?,?,?,?) ON CONFLICT(namespace,secret_key) DO UPDATE SET revision=excluded.revision,purpose=excluded.purpose,category_id=excluded.category_id',(ns,key,revision,purpose,category))
        return {'reference':ref,'purpose':purpose,'category_id':category,'revision':revision}
    def classify(self,ref,purpose,category=None,expect_revision=0):
        with self.transaction():
            return self._classify_locked(ref,purpose,category,expect_revision)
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
