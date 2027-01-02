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
    def test_existing_consumer_shapes_and_file_injection(self):
        with tempfile.TemporaryDirectory() as folder:
            base=pathlib.Path(folder);state=base/'new';v=AgentVault(state,create=True)
            v.put('secret://fixture-personal/key',b'personal fixture',kind='text')
            v.put('secret://fixture-company/key',b'company fixture',kind='text')
            v.put('secret://fixture/binary',b'\x00\xfffixture',kind='binary');v.close()
            runtime=pathlib.Path(__file__).resolve().parents[1]/'agent_hub'
            oldpath=base/'vault.py';oldpath.write_bytes(adapter_source(runtime,state));oldpath.chmod(0o600)
            cmd=[sys.executable,'-B',str(oldpath)]
            # Existing ops-client uses Vault.resolve; signing/download consumers use bytes and put/describe.
            check="from vault import Vault;v=Vault();assert v.resolve({'a':'secret://fixture-personal/key','b':'secret://fixture-company/key'})=={'a':b'personal fixture','b':b'company fixture'};assert v.get('secret://fixture/binary')==bytes([0,255])+b'fixture';v.close()"
            result=subprocess.run([sys.executable,'-B','-c',check],cwd=base,capture_output=True);self.assertEqual(result.returncode,0)
            path_record=base/'issued-path.txt'
            child="import os,pathlib,stat,sys,json;p=pathlib.Path(os.environ['FILE']);assert stat.S_IMODE(p.stat().st_mode)==0o600;assert p.read_bytes()==bytes([0,255])+b'fixture';assert os.environ['TEXT']=='personal fixture';assert json.load(sys.stdin)=={'AUTH':'company fixture'};pathlib.Path(sys.argv[1]).write_text(str(p));print(p.read_bytes(),os.environ['TEXT'])"
            result=subprocess.run(cmd+['run','--file-env','FILE=secret://fixture/binary','--env','TEXT=secret://fixture-personal/key','--stdin-json','AUTH=secret://fixture-company/key','--',sys.executable,'-c',child,str(path_record)],capture_output=True)
            self.assertEqual(result.returncode,0);self.assertEqual(json.loads(result.stdout),{'ok':True,'exit_code':0,'output':'suppressed'});self.assertNotIn(b'personal fixture',result.stdout+result.stderr)
            self.assertFalse(pathlib.Path(path_record.read_text()).exists())
            result=subprocess.run(cmd+['run','--file-env','FILE=secret://fixture/missing','--',sys.executable,'-c','raise AssertionError("must not run")'],capture_output=True)
            self.assertNotEqual(result.returncode,0);self.assertNotIn(b'must not run',result.stdout+result.stderr)
    def test_signed_runtime_style_import_never_creates_bytecode(self):
        with tempfile.TemporaryDirectory() as folder:
            base=pathlib.Path(folder);state=base/'vault';v=AgentVault(state,create=True);v.close()
            runtime=base/'runtime';shutil.copytree(pathlib.Path(__file__).resolve().parents[1]/'agent_hub',runtime,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            entry=base/'vault.py';entry.write_bytes(adapter_source(runtime,state));entry.chmod(0o600)
            r=subprocess.run([sys.executable,str(entry),'doctor'],capture_output=True,check=True)
            self.assertTrue(json.loads(r.stdout)['ok'])
            self.assertFalse((runtime/'__pycache__').exists())
if __name__=='__main__':unittest.main()
