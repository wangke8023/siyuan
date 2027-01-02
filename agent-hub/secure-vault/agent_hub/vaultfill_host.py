"""VaultFill native messaging bridge: dedicated browser-login collection only.
Never queries credential_versions or exposes the general AgentVault resolver.
All secret payloads encrypted at rest; pair codes and bearer tokens are hashed.
"""
from __future__ import annotations
import base64, hashlib, hmac, json, os, re, secrets, struct, sys, time, uuid
from pathlib import Path
from urllib.parse import urlsplit
from secure_vault import AgentVault, STATE, VaultError, category_label, CATEGORY_LIMIT, CATEGORY_ID, MAX_REVISION

PROTOCOL='vf-agenthub/1'
MAX_MESSAGE=1024*1024
MAX_PAGE=16
MAX_RECORDS=10000
ID=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$')
DIGEST=re.compile(r'^[0-9a-f]{64}$')
TOKEN=re.compile(r'^[A-Za-z0-9_-]{20,128}$')
ORIGIN=re.compile(r'^chrome-extension://[a-p]{32}/$')
CATEGORY_TYPES={'website','software','server','database','platform','system'}
SCHEMA='''
CREATE TABLE IF NOT EXISTS browser_collections (
  id TEXT PRIMARY KEY, generation INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browser_pair_codes (
  code_hash BLOB PRIMARY KEY, collection_id TEXT NOT NULL, expires_at INTEGER NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browser_bindings (
  id TEXT PRIMARY KEY, collection_id TEXT NOT NULL, token_hash BLOB NOT NULL,
  vault_id TEXT NOT NULL, account_scope TEXT NOT NULL, origin TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browser_records (
  collection_id TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
  ciphertext BLOB NOT NULL, PRIMARY KEY(collection_id,id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browser_collection_identity (
  collection_id TEXT PRIMARY KEY, scope_hash BLOB NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browser_binding_identity (
  binding_id TEXT PRIMARY KEY, scope_hash BLOB NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browser_catalogs (
  collection_id TEXT PRIMARY KEY, revision INTEGER NOT NULL CHECK(revision>0),
  ciphertext BLOB NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browser_record_categories (
  collection_id TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
  category_id TEXT NOT NULL, updated_at INTEGER NOT NULL, ciphertext BLOB NOT NULL,
  PRIMARY KEY(collection_id,id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS browser_record_category_filter ON browser_record_categories(collection_id,category_id);
CREATE TABLE IF NOT EXISTS browser_export_guard (
  collection_id TEXT PRIMARY KEY
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browser_restricted_records (
  collection_id TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
  ciphertext BLOB NOT NULL, PRIMARY KEY(collection_id,id)
) WITHOUT ROWID;
-- A rollback runtime can still read/write old records and SDK keys, but cannot
-- resurrect a restricted/nonwebsite record or attach a new mismatched account.
CREATE TRIGGER IF NOT EXISTS browser_website_retired_insert_guard BEFORE INSERT ON browser_records
WHEN EXISTS(SELECT 1 FROM browser_export_guard WHERE collection_id=NEW.collection_id)
BEGIN SELECT RAISE(ABORT,'browser_website_category_retired'); END;
CREATE TRIGGER IF NOT EXISTS browser_website_retired_update_guard BEFORE UPDATE ON browser_records
WHEN EXISTS(SELECT 1 FROM browser_export_guard WHERE collection_id=NEW.collection_id)
BEGIN SELECT RAISE(ABORT,'browser_website_category_retired'); END;
CREATE TRIGGER IF NOT EXISTS browser_restricted_insert_guard BEFORE INSERT ON browser_records
WHEN EXISTS(SELECT 1 FROM browser_restricted_records WHERE collection_id=NEW.collection_id AND id=NEW.id)
BEGIN SELECT RAISE(ABORT,'browser_record_restricted'); END;
CREATE TRIGGER IF NOT EXISTS browser_restricted_update_guard BEFORE UPDATE ON browser_records
WHEN EXISTS(SELECT 1 FROM browser_restricted_records WHERE collection_id=NEW.collection_id AND id=NEW.id)
BEGIN SELECT RAISE(ABORT,'browser_record_restricted'); END;
CREATE TRIGGER IF NOT EXISTS browser_binding_identity_guard BEFORE INSERT ON browser_bindings
WHEN EXISTS(SELECT 1 FROM browser_collection_identity WHERE collection_id=NEW.collection_id)
AND NOT EXISTS(SELECT 1 FROM browser_binding_identity b JOIN browser_collection_identity c ON b.scope_hash=c.scope_hash
  WHERE b.binding_id=NEW.id AND c.collection_id=NEW.collection_id)
BEGIN SELECT RAISE(ABORT,'browser_scope_mismatch'); END;
'''
class BridgeError(Exception):pass

def digest(value):return hashlib.sha256(value.encode('utf-8')).digest()
def fail(code):raise BridgeError(code)
def text_len(value):
    try:return len(value.encode('utf-16-le'))//2
    except UnicodeError:fail('invalid_login')
def bounded(value,n,*,nonempty=False):
    if not isinstance(value,str) or '\0' in value or text_len(value)>n or (nonempty and not value):fail('invalid_login')
    return value

def canonical_login(value):
    if not isinstance(value,dict) or set(value)!={'id','name','username','password','uris'}:fail('invalid_login')
    if not isinstance(value['id'],str) or not ID.fullmatch(value['id']):fail('invalid_login')
    bounded(value['name'],512);bounded(value['username'],1024);bounded(value['password'],4096,nonempty=True)
    uris=value['uris']
    if not isinstance(uris,list) or not (1<=len(uris)<=16):fail('invalid_login')
    seen=set()
    for entry in uris:
        if not isinstance(entry,dict) or set(entry)!={'uri','match'}:fail('invalid_login')
        uri=bounded(entry['uri'],2048,nonempty=True);match=entry['match']
        if not (match is None or (type(match) is int and match in (0,1,2,3,5))):fail('invalid_login')
        identity=(uri,match)
        if identity in seen or '\\' in uri:fail('invalid_login')
        seen.add(identity)
        try:
            parsed=urlsplit(uri)
            if uri!=uri.strip() or any(ord(c)<=32 or ord(c)==127 for c in uri) or parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username is not None or parsed.password is not None or '#' in uri:fail('invalid_login')
            # Accessing port checks invalid numeric ranges as well.
            _=parsed.port
        except ValueError:fail('invalid_login')
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')

def browser_aad(collection,record_id,revision):
    return json.dumps(['agent-hub-browser-login-v1',collection,record_id,revision],separators=(',',':')).encode()

def category_id(value):
    return isinstance(value,str) and (value in CATEGORY_TYPES or CATEGORY_ID.fullmatch(value) is not None)

def canonical_catalog(value):
    if not isinstance(value,list) or len(value)>CATEGORY_LIMIT:fail('invalid_catalog')
    result=[];seen=set()
    for entry in value:
        if not isinstance(entry,dict) or set(entry) not in ({'id','name','updatedAt'},{'id','name','updatedAt','deleted'}):
            fail('invalid_catalog')
        identifier=entry['id'];updated=entry['updatedAt']
        if not category_id(identifier) or identifier in seen or type(updated) is not int or not 0<=updated<=MAX_REVISION:
            fail('invalid_catalog')
        try:label=category_label(entry['name'])
        except VaultError:fail('invalid_catalog')
        if label!=entry['name'] or ('deleted' in entry and entry['deleted'] is not True):
            fail('invalid_catalog')
        result.append({'id':identifier,'name':label,'updatedAt':updated,**({'deleted':True} if entry.get('deleted') else {})})
        seen.add(identifier)
    return result

def catalog_aad(collection,revision):
    return json.dumps(['agent-hub-browser-catalog-v1',collection,revision],separators=(',',':')).encode()
def membership_aad(collection,identifier,revision):
    return json.dumps(['agent-hub-browser-membership-v1',collection,identifier,revision],separators=(',',':')).encode()
def encoded(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')

def b64(data):return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')
def unb64(data):return base64.urlsafe_b64decode(data+'='*(-len(data)%4))

class BrowserBridge:
    def __init__(self,vault:AgentVault):
        self.vault=vault;self.db=vault.db;self.db.executescript(SCHEMA)
    def create_pair_code(self,collection_id=None,ttl=600,*,reuse_single=False):
        """Only invoke from explicit local owner UI. Never expose via native host."""
        if (collection_id is not None and reuse_single) or not 1<=ttl<=600:fail('invalid_collection')
        code=secrets.token_urlsafe(32)
        with self.vault.transaction():
            if reuse_single:
                scopes=self.db.execute('SELECT id FROM browser_collections LIMIT 2').fetchall()
                if len(scopes)!=1:fail('choose_collection_explicitly')
                collection_id=scopes[0][0]
            if collection_id is None:collection_id=str(uuid.uuid4())
            if not isinstance(collection_id,str) or not ID.fullmatch(collection_id):fail('invalid_collection')
            self.db.execute('INSERT OR IGNORE INTO browser_collections(id) VALUES(?)',(collection_id,))
            self.db.execute('DELETE FROM browser_pair_codes WHERE expires_at<=?',(int(time.time()),))
            self.db.execute('INSERT INTO browser_pair_codes VALUES(?,?,?)',(digest(code),collection_id,int(time.time())+ttl))
        return collection_id,code
    def revoke(self,binding_id):
        with self.vault.transaction():self.db.execute('UPDATE browser_bindings SET revoked=1 WHERE id=?',(binding_id,))
    def _pair(self,request,origin):
        if set(request) not in ({'protocol','op','vault_id','account_scope','pair_code'},{'protocol','op','vault_id','account_scope','pair_code','collection_scope'}):fail('invalid_request')
        vault_id,scope,code=request['vault_id'],request['account_scope'],request['pair_code']
        try:
            if str(uuid.UUID(vault_id))!=vault_id:fail('invalid_scope')
        except (ValueError,TypeError,AttributeError):fail('invalid_scope')
        if not isinstance(scope,str) or not DIGEST.fullmatch(scope) or not isinstance(code,str) or not TOKEN.fullmatch(code):fail('invalid_scope')
        row=self.db.execute('SELECT collection_id,expires_at FROM browser_pair_codes WHERE code_hash=?',(digest(code),)).fetchone()
        if not row or row[1]<=int(time.time()):fail('pair_code_invalid')
        # A new pair picks a collection by the owner's code. Scope identity
        # deliberately excludes a device-specific vault ID but includes the
        # account's E2EE identity; different accounts cannot reuse the collection.
        collection=row[0];binding=str(uuid.uuid4());token=secrets.token_urlsafe(32)
        if 'collection_scope' in request:self._claim_identity(collection,binding,request['collection_scope'])
        elif self.db.execute('SELECT 1 FROM browser_collection_identity WHERE collection_id=?',(collection,)).fetchone():
            fail('scope-mismatch')
        self.db.execute('DELETE FROM browser_pair_codes WHERE code_hash=?',(digest(code),))
        self.db.execute('INSERT INTO browser_bindings VALUES(?,?,?,?,?,?,0)',(binding,collection,digest(token),vault_id,scope,origin))
        return {'binding_id':binding,'token':token,'vault_id':vault_id,'account_scope':scope}
    def _auth(self,request,origin):
        token=request.get('token');binding=request.get('binding_id')
        if not isinstance(token,str) or not TOKEN.fullmatch(token) or not isinstance(binding,str) or not ID.fullmatch(binding):fail('unauthorized')
        row=self.db.execute('SELECT collection_id,token_hash,vault_id,account_scope,origin,revoked FROM browser_bindings WHERE id=?',(binding,)).fetchone()
        if not row or row[5] or not hmac.compare_digest(row[1],digest(token)) or row[2]!=request.get('vault_id') or row[3]!=request.get('account_scope') or row[4]!=origin:fail('unauthorized')
        return row[0],token,binding
    def _claim_identity(self,collection,binding,scope):
        if not isinstance(scope,str) or not DIGEST.fullmatch(scope):fail('invalid_scope')
        identity=digest(scope)
        known=self.db.execute('SELECT scope_hash FROM browser_collection_identity WHERE collection_id=?',(collection,)).fetchone()
        bound=self.db.execute('SELECT scope_hash FROM browser_binding_identity WHERE binding_id=?',(binding,)).fetchone()
        if (known and not hmac.compare_digest(known[0],identity)) or (bound and not hmac.compare_digest(bound[0],identity)):
            fail('scope-mismatch')
        self.db.execute('INSERT OR IGNORE INTO browser_collection_identity VALUES(?,?)',(collection,identity))
        self.db.execute('INSERT OR IGNORE INTO browser_binding_identity VALUES(?,?)',(binding,identity))
    def _check_identity(self,collection,binding):
        row=self.db.execute('SELECT b.scope_hash,c.scope_hash FROM browser_binding_identity b JOIN browser_collection_identity c WHERE b.binding_id=? AND c.collection_id=?',(binding,collection)).fetchone()
        if not row or not hmac.compare_digest(row[0],row[1]):fail('scope-mismatch')
    def _seal(self,value,aad):
        nonce=os.urandom(12);return nonce+self.vault.cipher.encrypt(nonce,encoded(value),aad)
    def _open(self,ciphertext,aad):
        try:return json.loads(self.vault.cipher.decrypt(ciphertext[:12],ciphertext[12:],aad))
        except Exception:fail('storage_integrity')
    def catalog(self,collection):
        row=self.db.execute('SELECT revision,ciphertext FROM browser_catalogs WHERE collection_id=?',(collection,)).fetchone()
        if not row:return {'revision':0,'categories':[]}
        return {'revision':row[0],'categories':canonical_catalog(self._open(row[1],catalog_aad(collection,row[0])))}
    def _category_entry(self,collection,identifier):
        return next((c for c in self.catalog(collection)['categories'] if c['id']==identifier),None)
    def _membership(self,collection,identifier):
        row=self.db.execute('SELECT revision,category_id,updated_at,ciphertext FROM browser_record_categories WHERE collection_id=? AND id=?',(collection,identifier)).fetchone()
        if not row:return {'revision':0,'category_id':'website','updated_at':0}
        value=self._open(row[3],membership_aad(collection,identifier,row[0]))
        if value!={'category_id':row[1],'updated_at':row[2]} or not category_id(row[1]) or not 0<=row[2]<=MAX_REVISION:fail('storage_integrity')
        return {'revision':row[0],**value}
    def _write_membership(self,collection,identifier,category,updated,revision):
        newrev=revision+1
        if newrev>MAX_REVISION:fail('invalid_revision')
        payload={'category_id':category,'updated_at':updated}
        self.db.execute('INSERT INTO browser_record_categories VALUES(?,?,?,?,?,?) ON CONFLICT(collection_id,id) DO UPDATE SET revision=excluded.revision,category_id=excluded.category_id,updated_at=excluded.updated_at,ciphertext=excluded.ciphertext',
                         (collection,identifier,newrev,category,updated,self._seal(payload,membership_aad(collection,identifier,newrev))))
        return {'revision':newrev,**payload}
    def _restrict(self,collection,identifier):
        # Preserve the last authorized ciphertext byte-for-byte. The older
        # runtime sees no exportable row and persistent triggers prevent its
        # accidental re-creation. No secret is destroyed on category change.
        row=self.db.execute('SELECT revision,ciphertext FROM browser_records WHERE collection_id=? AND id=?',(collection,identifier)).fetchone()
        if row:
            self.db.execute('INSERT INTO browser_restricted_records VALUES(?,?,?,?)',(collection,identifier,*row))
            self.db.execute('DELETE FROM browser_records WHERE collection_id=? AND id=?',(collection,identifier))
    def _activate(self,collection,identifier):
        row=self.db.execute('SELECT revision,ciphertext FROM browser_restricted_records WHERE collection_id=? AND id=?',(collection,identifier)).fetchone()
        if row:
            self.db.execute('DELETE FROM browser_restricted_records WHERE collection_id=? AND id=?',(collection,identifier))
            self.db.execute('INSERT INTO browser_records VALUES(?,?,?,?)',(collection,identifier,*row))
    def _catalog_put(self,collection,request):
        expected=request.get('expected_revision')
        if type(expected) is not int or not 0<=expected<MAX_REVISION:fail('invalid_request')
        categories=canonical_catalog(request.get('categories'))
        previous=self.catalog(collection)
        if previous['revision']!=expected:fail('conflict')
        incoming={c['id']:c for c in categories}
        for old in previous['categories']:
            new=incoming.get(old['id'])
            if not new or (old.get('deleted') and not new.get('deleted')) or new['updatedAt']<old['updatedAt'] or (new['updatedAt']==old['updatedAt'] and new!=old):
                fail('catalog_revision_conflict')
        if categories==previous['categories']:return previous
        revision=expected+1
        self.db.execute('INSERT INTO browser_catalogs VALUES(?,?,?) ON CONFLICT(collection_id) DO UPDATE SET revision=excluded.revision,ciphertext=excluded.ciphertext',
                        (collection,revision,self._seal(categories,catalog_aad(collection,revision))))
        # Deleting the browser's website category never deletes its secrets;
        # it removes them from the exportable set, even after old runtime rollback.
        removed=incoming.get('website')
        if removed and removed.get('deleted'):
            self.db.execute('INSERT OR IGNORE INTO browser_export_guard VALUES(?)',(collection,))
            for (identifier,) in self.db.execute('SELECT id FROM browser_records WHERE collection_id=?',(collection,)).fetchall():
                current=self._membership(collection,identifier)
                self._write_membership(collection,identifier,current['category_id'],max(current['updated_at'],removed['updatedAt']),current['revision'])
                self._restrict(collection,identifier)
        self.db.execute('UPDATE browser_collections SET generation=generation+1 WHERE id=?',(collection,))
        return {'revision':revision,'categories':categories}
    def _membership_put(self,collection,request):
        identifier=request.get('id');category=request.get('category_id');expected=request.get('expected_revision');updated=request.get('updated_at')
        if not isinstance(identifier,str) or not ID.fullmatch(identifier) or not category_id(category) or type(expected) is not int or not 0<=expected<MAX_REVISION or type(updated) is not int or not 0<=updated<=MAX_REVISION:fail('invalid_request')
        row=self.db.execute('SELECT 1 FROM browser_records WHERE collection_id=? AND id=? UNION ALL SELECT 1 FROM browser_restricted_records WHERE collection_id=? AND id=?',(collection,identifier,collection,identifier)).fetchone()
        if row is None:fail('record_not_authorized')
        current=self._membership(collection,identifier)
        if current['revision']!=expected:fail('conflict')
        entry=self._category_entry(collection,category)
        if not entry or entry.get('deleted'):fail('category_not_active')
        if updated<current['updated_at'] or (category!=current['category_id'] and updated<=current['updated_at']):fail('membership_revision_conflict')
        if current['category_id']==category and current['updated_at']==updated:return {'id':identifier,**current}
        result=self._write_membership(collection,identifier,category,updated,expected)
        if category!='website':self._restrict(collection,identifier)
        else:self._activate(collection,identifier)
        self.db.execute('UPDATE browser_collections SET generation=generation+1 WHERE id=?',(collection,))
        return {'id':identifier,**result}
    def _decode(self,collection,row):
        record_id,revision,encrypted=row
        raw=self.vault.cipher.decrypt(encrypted[:12],encrypted[12:],browser_aad(collection,record_id,revision))
        value=json.loads(raw)
        if value.get('id')!=record_id:fail('storage_integrity')
        canonical_login(value)
        return {'id':record_id,'revision':revision,'login':value}
    def _cursor(self,token,binding,generation,last):
        payload=json.dumps([binding,generation,last],separators=(',',':')).encode()
        mac=hmac.digest(token.encode(),payload,'sha256')
        return b64(payload)+'.'+b64(mac)
    def _seek(self,token,binding,generation,cursor):
        if cursor is None:return ''
        if not isinstance(cursor,str) or len(cursor)>1024:fail('invalid_cursor')
        try:
            raw,mac=cursor.split('.');payload=unb64(raw)
            if not hmac.compare_digest(hmac.digest(token.encode(),payload,'sha256'),unb64(mac)):fail('invalid_cursor')
            data=json.loads(payload)
            if not isinstance(data,list) or len(data)!=3 or data[0]!=binding or not isinstance(data[2],str) or not ID.fullmatch(data[2]):fail('invalid_cursor')
            if data[1]!=generation:fail('snapshot_changed')
            return data[2]
        except (ValueError,TypeError):fail('invalid_cursor')
    def _pull(self,collection,token,binding,request):
        limit=request.get('limit')
        if type(limit) is not int or not 1<=limit<=MAX_PAGE:fail('invalid_request')
        generation=self.db.execute('SELECT generation FROM browser_collections WHERE id=?',(collection,)).fetchone()[0]
        after=self._seek(token,binding,generation,request.get('after'))
        include=request.get('include_categories',False)
        if include is not False and include is not True:fail('invalid_request')
        if include:
            self._check_identity(collection,binding)
            rows=self.db.execute('SELECT id,revision,ciphertext,0 FROM browser_records WHERE collection_id=? AND id>? UNION ALL SELECT id,revision,ciphertext,1 FROM browser_restricted_records WHERE collection_id=? AND id>? ORDER BY id LIMIT ?',(collection,after,collection,after,limit+1)).fetchall()
        else:
            rows=self.db.execute('SELECT id,revision,ciphertext,0 FROM browser_records WHERE collection_id=? AND id>? ORDER BY id LIMIT ?',(collection,after,limit+1)).fetchall()
        records=[];size=0
        for row in rows[:limit]:
            # Never decode or return restricted payloads. Their stable ID may
            # appear only in the metadata-aware authorized collection.
            membership=self._membership(collection,row[0])
            if not row[3] and membership['category_id']!='website':fail('storage_integrity')
            record={'id':row[0],'revision':row[1],'deleted':True,'restricted':True} if row[3] else self._decode(collection,row[:3])
            if include:record['membership']=membership
            count=len(json.dumps(record,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
            if size+count>MAX_MESSAGE-8192:
                if not records:fail('record_too_large')
                break
            size+=count;records.append(record)
        next_cursor=self._cursor(token,binding,generation,records[-1]['id']) if records and len(rows)>len(records) else None
        return {'records':records,'next':next_cursor}
    def _put(self,collection,request):
        identifier=request.get('id');login=request.get('login');expected=request.get('expected_revision')
        if not isinstance(identifier,str) or not ID.fullmatch(identifier) or type(expected) is not int or expected<0:fail('invalid_request')
        plain=canonical_login(login)
        if login['id']!=identifier:fail('invalid_login')
        if self.db.execute('SELECT 1 FROM browser_restricted_records WHERE collection_id=? AND id=?',(collection,identifier)).fetchone():fail('record_restricted')
        active=self._category_entry(collection,'website')
        if active and active.get('deleted'):fail('category_not_active')
        row=self.db.execute('SELECT revision FROM browser_records WHERE collection_id=? AND id=?',(collection,identifier)).fetchone()
        if (row[0] if row else 0)!=expected:fail('conflict')
        if not row and self.db.execute('SELECT (SELECT COUNT(*) FROM browser_records WHERE collection_id=?)+(SELECT COUNT(*) FROM browser_restricted_records WHERE collection_id=?)',(collection,collection)).fetchone()[0]>=MAX_RECORDS:fail('collection_full')
        revision=expected+1;nonce=os.urandom(12);cipher=nonce+self.vault.cipher.encrypt(nonce,plain,browser_aad(collection,identifier,revision))
        self.db.execute('INSERT INTO browser_records VALUES(?,?,?,?) ON CONFLICT(collection_id,id) DO UPDATE SET revision=excluded.revision,ciphertext=excluded.ciphertext',(collection,identifier,revision,cipher))
        self.db.execute('UPDATE browser_collections SET generation=generation+1 WHERE id=?',(collection,))
        return {'id':identifier,'revision':revision}
    def handle(self,request,origin):
        try:
            if not isinstance(origin,str) or not ORIGIN.fullmatch(origin):fail('unauthorized_origin')
            if not isinstance(request,dict) or request.get('protocol')!=PROTOCOL:fail('invalid_protocol')
            common={'protocol','op','binding_id','token','vault_id','account_scope'}
            op=request.get('op')
            with self.vault.transaction():
                if op=='pair':out=self._pair(request,origin)
                else:
                    collection,token,binding=self._auth(request,origin)
                    if op=='pull' and set(request) in (common|{'after','limit'},common|{'after','limit','include_categories'}):out=self._pull(collection,token,binding,request)
                    elif op=='put' and set(request)==common|{'id','expected_revision','login'}:out=self._put(collection,request)
                    elif op=='metadata-init' and set(request)==common|{'collection_scope'}:
                        self._claim_identity(collection,binding,request['collection_scope']);out={'metadata_version':1}
                    elif op=='catalog-get' and set(request)==common:
                        self._check_identity(collection,binding);out=self.catalog(collection)
                    elif op=='catalog-put' and set(request)==common|{'expected_revision','categories'}:
                        self._check_identity(collection,binding);out=self._catalog_put(collection,request)
                    elif op=='membership-put' and set(request)==common|{'id','category_id','expected_revision','updated_at'}:
                        self._check_identity(collection,binding);out=self._membership_put(collection,request)
                    elif op=='unlink' and set(request)==common:
                        self.db.execute('UPDATE browser_bindings SET revoked=1 WHERE id=?',(binding,));out={}
                    else:fail('invalid_request')
            return {'ok':True,'protocol':PROTOCOL,**out}
        except BridgeError as exc:
            return {'ok':False,'protocol':PROTOCOL,'error':str(exc)}
        except Exception:
            return {'ok':False,'protocol':PROTOCOL,'error':'internal_error'}

def read_exact(stream,length):
    value=bytearray()
    while len(value)<length:
        chunk=stream.read(length-len(value))
        if not chunk:raise EOFError
        value.extend(chunk)
    return bytes(value)

def native_loop(bridge,origin,stdin,stdout):
    try:
        while True:
            try:header=read_exact(stdin,4)
            except EOFError:return
            length=struct.unpack('<I',header)[0]
            if not 0<length<=MAX_MESSAGE:return
            data=read_exact(stdin,length)
            try:request=json.loads(data)
            except (ValueError,UnicodeError):response={'ok':False,'protocol':PROTOCOL,'error':'invalid_request'}
            else:response=bridge.handle(request,origin)
            blob=json.dumps(response,ensure_ascii=False,separators=(',',':')).encode('utf-8')
            if len(blob)>MAX_MESSAGE:return
            stdout.write(struct.pack('<I',len(blob))+blob);stdout.flush()
    except (EOFError,BrokenPipeError):return

def allowed_origins(state):
    path=Path(state)/'native-origins.json'
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        st=os.fstat(stream.fileno())
        import stat
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:fail('unsafe_origin_config')
        data=json.loads(stream.read(4096))
    if not isinstance(data,list) or not all(isinstance(item,str) and ORIGIN.fullmatch(item) for item in data):fail('unsafe_origin_config')
    return set(data)

if __name__=='__main__':
    os.umask(0o077)
    try:
        # Browser passes its extension origin. No environment variable can
        # redirect production into a different vault or enable test mode.
        origin=sys.argv[1]
        if origin not in allowed_origins(STATE):sys.exit(1)
        v=AgentVault(STATE)
        try:native_loop(BrowserBridge(v),origin,sys.stdin.buffer,sys.stdout.buffer)
        finally:v.close()
    except Exception:sys.exit(1)
