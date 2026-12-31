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
    def test_personal_company_same_provider_dispatch_never_fallback(self):
        # Both projects use the same display/provider/operation name. The
        # originally approved opaque grant, not UI's later selected project,
        # determines the credential. No actual cloud operation is performed.
        import unittest.mock
        self.v.put('secret://personal-huawei/account',b'fixture-only')
        self.v.put('secret://company-huawei/account',b'company-fixture-never-use')
        self.script.write_text('#!/bin/sh\ncase "$1" in personal) test "$APPROVED_CREDENTIAL" = fixture-only;; company) test "$APPROVED_CREDENTIAL" = company-fixture-never-use;; *) exit 2;; esac\n')
        personal=self.issue(agent='personal-project',operation='huawei-read',ref='secret://personal-huawei/account',arguments=['personal'],max_uses=2)
        company=self.issue(agent='company-project',operation='huawei-read',ref='secret://company-huawei/account',arguments=['company'])
        with unittest.mock.patch('grants.subprocess.run',wraps=__import__('subprocess').run) as dispatch:
            with self.assertRaises(VaultError): self.execute(personal,'company-project')
            dispatch.assert_not_called()
            self.assertTrue(self.execute(personal)['ok'])
            self.assertEqual(dispatch.call_count,1)
            self.g.revoke(personal['grant_id'])
            with self.assertRaises(VaultError): self.execute(personal)
            expired=self.issue(agent='personal-project',operation='huawei-read',ref='secret://personal-huawei/account',arguments=['personal'])
            with unittest.mock.patch('grants.time.time',return_value=expired['expires_at']+1):
                with self.assertRaises(VaultError): self.execute(expired)
            self.assertEqual(dispatch.call_count,1)
        remaining=self.g.db.execute('SELECT remaining FROM operation_grants WHERE id=?',(company['grant_id'],)).fetchone()[0]
        self.assertEqual(remaining,1)
        self.assertTrue(self.execute(company)['ok'])
        db=(self.v.state/'vault.sqlite3').read_bytes();self.assertNotIn(b'company-fixture-never-use',db);self.assertNotIn(b'fixture-only',db)
if __name__=='__main__':unittest.main()
