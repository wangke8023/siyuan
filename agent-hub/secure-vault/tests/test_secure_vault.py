import pathlib,sys,tempfile,time,unittest,os,sqlite3
from cryptography.exceptions import InvalidTag
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'agent_hub'))
from secure_vault import AgentVault,VaultError

class TestVault(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.state=pathlib.Path(self.tmp.name)/'vault';self.v=AgentVault(self.state,create=True)
    def tearDown(self):self.v.close();self.tmp.cleanup()
    def test_versions_and_cas(self):
        ref='secret://fixture/test';self.v.put(ref,b'fixture-one');self.v.put(ref,b'fixture-two',expect_version=1)
        self.assertEqual(self.v.get(ref),b'fixture-two');self.assertEqual(self.v.describe(ref)['version'],2)
        with self.assertRaises(VaultError):self.v.put(ref,b'wrong',expect_version=1)
        self.assertEqual(self.v.inventory()['version_count'],2)
    def test_import_history_expiry_and_idempotency(self):
        ns='fixture';key='history';now=int(time.time());rows=[((ns,key,1,'text',None,'2020-01-01'),b'old-synthetic'),((ns,key,2,'binary',now-1,'2020-01-02'),b'\x00\x01\xff'),((ns,'json',1,'json',None,'2020-01-02'),b'{"fixture":true}')]
        self.assertEqual(self.v.import_versions(iter(rows),3)['new_versions'],3)
        self.assertEqual(self.v.import_versions(iter(rows),3)['new_versions'],0)
        with self.assertRaises(VaultError):self.v.get('secret://fixture/history')
        self.assertEqual(self.v.get('secret://fixture/json'),rows[2][1]);self.assertEqual(self.v.inventory()['key_count'],2)
        self.assertNotIn(b'old-synthetic',(self.state/'vault.sqlite3').read_bytes())
    def test_conflict_atomic(self):
        rows=[(('fixture','x',1,'text',None,'a'),b'original-synthetic')];self.v.import_versions(rows,1)
        with self.assertRaises(VaultError):self.v.import_versions([(('fixture','new',1,'text',None,'b'),b'new'),(rows[0][0],b'bad')],2)
        self.assertEqual(self.v.inventory()['version_count'],1)
        self.assertEqual(self.v.get('secret://fixture/x'),b'original-synthetic')
    def test_missing_count_rollback(self):
        with self.assertRaises(VaultError):self.v.import_versions([(('fixture','x',1,'text',None,'a'),b'one')],2)
        self.assertEqual(self.v.inventory()['version_count'],0)
    def test_metadata_tamper_fails(self):
        self.v.put('secret://fixture/x',b'synthetic');self.v.db.execute("UPDATE credential_versions SET created_at='modified'")
        with self.assertRaises(InvalidTag):self.v.get('secret://fixture/x')
    def test_restart_and_permissions(self):
        self.v.put('secret://fixture/x',b'synthetic');self.v.close();self.v=AgentVault(self.state)
        self.assertEqual(self.v.get('secret://fixture/x'),b'synthetic')
        for name in ('vault.key','vault.sqlite3'):self.assertEqual((self.state/name).stat().st_mode&0o777,0o600)
    def test_missing_master_never_recreated(self):
        self.v.close();(self.state/'vault.key').unlink()
        with self.assertRaises(FileNotFoundError):AgentVault(self.state,create=True)
        self.assertFalse((self.state/'vault.key').exists())
        self.v=type('Noop',(),{'close':lambda self:None})()
    def test_source_generator_failure_rolls_back(self):
        def fail():
            yield (('fixture','x',1,'text',None,'a'),b'synthetic')
            raise RuntimeError('fixture failure')
        with self.assertRaises(RuntimeError):self.v.import_versions(fail(),2)
        self.assertEqual(self.v.inventory()['version_count'],0)
if __name__=='__main__':unittest.main()
