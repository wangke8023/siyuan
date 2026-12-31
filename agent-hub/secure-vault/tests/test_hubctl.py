import os,pathlib,subprocess,sys,tempfile,unittest,json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'agent_hub'))
from secure_vault import AgentVault
CLI=pathlib.Path(__file__).resolve().parents[1]/'agent_hub'/'hubctl.py'
class TestCLI(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.state=pathlib.Path(self.tmp.name)/'vault';v=AgentVault(self.state,create=True);v.close()
    def tearDown(self):self.tmp.cleanup()
    def cli(self,*args,input=None):return subprocess.run([sys.executable,'-B',str(CLI),'--state',str(self.state),*args],input=input,capture_output=True)
    def test_cli_no_plaintext_and_run(self):
        ref='secret://fixture/cli';value=b'synthetic-check-123'
        result=self.cli('put',ref,'--stdin',input=value);self.assertEqual(result.returncode,0);self.assertNotIn(value,result.stdout+result.stderr)
        result=self.cli('describe',ref);self.assertEqual(json.loads(result.stdout)['version'],1);self.assertNotIn(value,result.stdout+result.stderr)
        result=self.cli('run','--env','CHECK='+ref,'--',sys.executable,'-c','import os; assert os.environ["CHECK"].startswith("synthetic-check");print(os.environ["CHECK"])');self.assertEqual(result.returncode,0);self.assertNotIn(value,result.stdout+result.stderr)
        result=self.cli('run','--stdin-json','CHECK='+ref,'--',sys.executable,'-c','import sys,json;assert json.load(sys.stdin)["CHECK"].startswith("synthetic-check")');self.assertEqual(result.returncode,0)
        result=self.cli('run','--file-env','CHECK='+ref,'--',sys.executable,'-c','import os,pathlib;assert pathlib.Path(os.environ["CHECK"]).read_bytes().startswith(b"synthetic-check");assert pathlib.Path(os.environ["CHECK"]).stat().st_mode&0o777==0o600');self.assertEqual(result.returncode,0)
        self.assertEqual(list(self.state.glob('run-*')),[])
    def test_fail_closed_and_count(self):
        self.assertNotEqual(self.cli('describe','secret://fixture/missing').returncode,0)
        status=json.loads(self.cli('status').stdout);self.assertEqual(status['key_count'],0);self.assertEqual(status['browser_records'],0)
if __name__=='__main__':unittest.main()
