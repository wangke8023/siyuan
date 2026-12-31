import pathlib,sys,tempfile,unittest,time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'agent_hub'))
from secure_vault import AgentVault,VaultError
from grants import GrantManager
class TestGrant(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.v=AgentVault(pathlib.Path(self.tmp.name)/'vault',create=True);self.g=GrantManager(self.v);self.ref='secret://fixture/token';self.v.put(self.ref,b'fixture-only')
        self.script=pathlib.Path(self.tmp.name)/'approved-operation';self.script.write_text('#!/bin/sh\ntest "$APPROVED_CREDENTIAL" = fixture-only\n');self.script.chmod(0o700)
    def tearDown(self):self.v.close();self.tmp.cleanup()
    def issue(self,**kw):
        args=dict(agent='fixture-agent',operation='read-only-check',ref=self.ref,executable=str(self.script),arguments=[],environment_key='APPROVED_CREDENTIAL',expires_at=int(time.time())+60);args.update(kw);return self.g.issue(**args)
    def execute(self,record,agent=None):return self.g.execute(record['grant_id'],record['token'],agent or record['agent'],record['operation'])
    def test_single_use_scope_and_output(self):
        record=self.issue()
        with self.assertRaises(VaultError):self.execute(record,'other-agent')
        self.assertEqual(self.execute(record),{'ok':True,'exit_code':0,'output':'suppressed'})
        with self.assertRaises(VaultError):self.execute(record)
    def test_revoke_and_rotation(self):
        record=self.issue();self.g.revoke(record['grant_id'])
        with self.assertRaises(VaultError):self.execute(record)
        record=self.issue();self.v.put(self.ref,b'changed-fixture',expect_version=1)
        with self.assertRaises(VaultError):self.execute(record)
    def test_executable_change(self):
        record=self.issue();self.script.write_text('#!/bin/sh\nexit 0\n')
        with self.assertRaises(VaultError):self.execute(record)
    def test_disallow_arbitrary_shell(self):
        with self.assertRaises(VaultError):self.issue(executable='/bin/sh',arguments=['-c','true'])
        with self.assertRaises(VaultError):self.issue(environment_key='PATH')
if __name__=='__main__':unittest.main()
