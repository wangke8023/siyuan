import pathlib,sys,tempfile,unittest,uuid,hashlib,json,struct,io
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'agent_hub'))
from secure_vault import AgentVault
from vaultfill_host import BrowserBridge,PROTOCOL,native_loop
ORIGIN='chrome-extension://'+'a'*32+'/'
OTHER='chrome-extension://'+'b'*32+'/'
class TestBridge(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.v=AgentVault(pathlib.Path(self.tmp.name)/'secure',create=True);self.h=BrowserBridge(self.v)
        self.collection,self.a=self.link();_,self.b=self.link(self.collection,OTHER);_,self.c=self.link()
    def tearDown(self):self.v.close();self.tmp.cleanup()
    def req(self,op,**kw):return {'protocol':PROTOCOL,'op':op,**kw}
    def link(self,collection=None,origin=ORIGIN):
        collection,code=self.h.create_pair_code(collection)
        req=self.req('pair',pair_code=code,vault_id=str(uuid.uuid4()),account_scope=hashlib.sha256(uuid.uuid4().bytes).hexdigest());result=self.h.handle(req,origin);self.assertTrue(result['ok'])
        self.assertFalse(self.h.handle(req,origin)['ok']);return collection,{k:result[k] for k in ('binding_id','token','vault_id','account_scope')}
    def login(self,id='synthetic-id',password='test-fixture-password'):
        return dict(id=id,name='Test',username='fixture',password=password,uris=[{'uri':'https://example.test/login','match':1}])
    def put(self,auth,expected=0,origin=ORIGIN,**kw):
        login=self.login(**kw);return self.h.handle(self.req('put',**auth,id=login['id'],expected_revision=expected,login=login),origin)
    def pull(self,auth,origin=ORIGIN,after=None,limit=16):return self.h.handle(self.req('pull',**auth,after=after,limit=limit),origin)
    def test_reuse_requires_explicit_unique_collection(self):
        from vaultfill_host import BridgeError
        # setUp creates two distinct collections. Never silently pick one.
        with self.assertRaises(BridgeError):self.h.create_pair_code(reuse_single=True)
        isolated=AgentVault(pathlib.Path(self.tmp.name)/'another',create=True)
        try:
            bridge=BrowserBridge(isolated)
            with self.assertRaises(BridgeError):bridge.create_pair_code(reuse_single=True)
            first,_=bridge.create_pair_code();second,_=bridge.create_pair_code(reuse_single=True)
            self.assertEqual(first,second)
        finally:isolated.close()
    def test_pair_shared_scope_cas_and_conflict(self):
        self.assertTrue(self.put(self.a)['ok']);self.assertEqual(self.pull(self.b,OTHER)['records'][0]['login'],self.login());self.assertEqual(self.pull(self.c)['records'],[])
        self.assertEqual(self.put(self.b,expected=0,origin=OTHER,password='conflict')['error'],'conflict')
        self.assertTrue(self.put(self.b,expected=1,origin=OTHER,password='changed')['ok']);self.assertEqual(self.pull(self.a)['records'][0]['revision'],2)
    def test_authorization_and_revocation(self):
        self.put(self.a);self.assertFalse(self.pull(self.a,OTHER)['ok']);self.assertFalse(self.pull({**self.a,'account_scope':'0'*64})['ok'])
        self.assertFalse(self.pull({**self.a,'token':'x'*43})['ok']);self.assertTrue(self.h.handle(self.req('unlink',**self.a),ORIGIN)['ok']);self.assertFalse(self.pull(self.a)['ok']);self.assertTrue(self.pull(self.b,OTHER)['ok'])
    def test_strict_projection_and_agent_isolation(self):
        self.v.put('secret://fixture/agent-only',b'never-browser-fixture')
        self.assertEqual(self.pull(self.a)['records'],[])
        for value in [dict(self.login(),notes='unexpected'),dict(self.login(),uris=[{'uri':'https://user:password@example.test','match':1}]),dict(self.login(),uris=[{'uri':'https://example.test/#fragment','match':1}]),dict(self.login(),uris=[{'uri':'https://example.test','match':4}]),dict(self.login(),uris=[{'uri':'https://example.test','match':1}]*2),dict(self.login(),uris=[{'uri':'https://example.test\\login','match':1}])]:
            self.assertEqual(self.h.handle(self.req('put',**self.a,id=value['id'],expected_revision=0,login=value),ORIGIN)['error'],'invalid_login')
        self.assertEqual(self.pull(self.a)['records'],[])
    def test_pagination_snapshot_and_cursor_scope(self):
        for i in range(3):self.assertTrue(self.put(self.a,id=f'fixture-{i}')['ok'])
        first=self.pull(self.a,limit=1);self.assertIsNotNone(first['next'])
        self.assertEqual(len(self.pull(self.a,after=first['next'],limit=2)['records']),2)
        self.assertEqual(self.pull(self.b,OTHER,after=first['next'])['error'],'invalid_cursor')
        self.put(self.a,expected=1,id='fixture-0',password='new')
        self.assertEqual(self.pull(self.a,after=first['next'])['error'],'snapshot_changed')
    def test_framing_and_ciphertext(self):
        self.put(self.a);data=json.dumps(self.req('pull',**self.a,after=None,limit=16)).encode();out=io.BytesIO();native_loop(self.h,ORIGIN,io.BytesIO(struct.pack('<I',len(data))+data),out)
        result=out.getvalue();self.assertEqual(struct.unpack('<I',result[:4])[0],len(result)-4);self.assertTrue(json.loads(result[4:])['ok'])
        self.assertNotIn(b'test-fixture-password',(self.v.state/'vault.sqlite3').read_bytes())
    def test_no_delete_protocol(self):
        self.put(self.a);r=self.h.handle(self.req('delete',**self.a,id='synthetic-id'),ORIGIN);self.assertFalse(r['ok']);self.assertEqual(len(self.pull(self.a)['records']),1)
if __name__=='__main__':unittest.main()
