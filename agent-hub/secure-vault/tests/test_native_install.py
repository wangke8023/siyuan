import pathlib,sys,tempfile,unittest,json
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'agent_hub'))
from secure_vault import AgentVault
from install_native_host import install,HOST
class TestInstall(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.home=pathlib.Path(self.temp.name);self.support=self.home/'Library'/'Application Support';self.chrome=self.support/'Google'/'Chrome';self.edge=self.support/'Microsoft Edge';self.chrome.mkdir(parents=True);self.edge.mkdir(parents=True);self.state=self.support/'AgentHub'/'vault';v=AgentVault(self.state,create=True);v.close()
    def tearDown(self):self.temp.cleanup()
    def run_install(self,apply=False):
        with patch('pathlib.Path.home',return_value=self.home):return install(self.state,sys.executable,'a'*32,'b'*32,apply)
    def test_plan_and_apply_exact_origins(self):
        self.assertFalse(self.run_install()['applied']);self.assertFalse((self.state/'native-origins.json').exists());self.assertTrue(self.run_install(True)['applied']);self.assertTrue(self.run_install(True)['applied'])
        for path,identifier in [(self.chrome,'a'),(self.edge,'b')]:
            manifest=path/'NativeMessagingHosts'/(HOST+'.json');data=json.loads(manifest.read_text());self.assertEqual(data['allowed_origins'],['chrome-extension://'+identifier*32+'/']);self.assertEqual(pathlib.Path(data['path']).stat().st_mode&0o777,0o700)
        self.assertEqual((self.state/'native-origins.json').stat().st_mode&0o777,0o600)
    def test_existing_conflict_preserved(self):
        target=self.chrome/'NativeMessagingHosts'/(HOST+'.json');target.parent.mkdir();target.write_text('existing');target.chmod(0o600)
        with self.assertRaises(RuntimeError):self.run_install(True)
        self.assertEqual(target.read_text(),'existing');self.assertFalse((self.state/'native-origins.json').exists())
if __name__=='__main__':unittest.main()
