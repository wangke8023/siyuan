import pathlib,sys,tempfile,subprocess,unittest,json,shutil
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'agent_hub'))
from secure_vault import AgentVault
from compatibility import adapter_source
class TestCompat(unittest.TestCase):
    def test_legacy_sdk_and_cli_stay_compatible(self):
        with tempfile.TemporaryDirectory() as folder:
            base=pathlib.Path(folder);state=base/'new';v=AgentVault(state,create=True)
            v.put('secret://fixture/legacy',b'{"fixture":1}',kind='json');v.close()
            runtime=pathlib.Path(__file__).resolve().parents[1]/'agent_hub'
            oldpath=base/'vault.py';oldpath.write_bytes(adapter_source(runtime,state));oldpath.chmod(0o600)
            cmd=[sys.executable,'-B',str(oldpath)]
            result=subprocess.run(cmd+['describe','secret://fixture/legacy'],capture_output=True,check=True);self.assertEqual(json.loads(result.stdout)['version'],1);self.assertNotIn(b'"fixture":1',result.stdout)
            result=subprocess.run([sys.executable,'-B','-c','from vault import Vault,VaultError;v=Vault(); assert v.get("secret://fixture/legacy")==b\'{"fixture":1}\'; assert v.describe("secret://fixture/legacy")["kind"]=="json";v.put("secret://fixture/legacy",b\'{"fixture":2}\',kind="json",expect_version=1);v.close()'],cwd=base,capture_output=True);self.assertEqual(result.returncode,0)
            result=subprocess.run(cmd+['run','--stdin-json','TEST=secret://fixture/legacy','--',sys.executable,'-c','import sys,json;assert json.loads(json.load(sys.stdin)["TEST"])["fixture"]==2'],capture_output=True);self.assertEqual(result.returncode,0);self.assertNotIn(b'"fixture":2',result.stdout+result.stderr)
            result=subprocess.run(cmd+['describe','secret://fixture/absent'],capture_output=True);self.assertNotEqual(result.returncode,0)
if __name__=='__main__':unittest.main()
