import pathlib,sys,tempfile,unittest,subprocess,sqlite3
root=pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'agent-hub/secure-vault/agent_hub'))
from secure_vault import AgentVault,VaultError

class ClassificationTests(unittest.TestCase):
    def test_actual_legacy_roundtrip_633_645(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp=pathlib.Path(tmp); old=tmp/'old';old.mkdir();state=tmp/'vault'
            (old/'secure_vault.py').write_bytes(subprocess.check_output(['git','-C',str(root),'show','6445cb4:agent-hub/secure-vault/agent_hub/secure_vault.py']))
            def legacy(body):
                subprocess.run([sys.executable,'-B','-c','import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from secure_vault import AgentVault;state=Path(sys.argv[2]);'+body,str(old),str(state)],check=True)
            legacy("v=AgentVault(state,create=True);[v.put('secret://fixture/key-'+str(i),b'fixture') for i in range(633)];[v.put('secret://fixture/key-'+str(i),b'v2',expect_version=1) for i in range(12)];v.close()")
            def snapshot():
                with sqlite3.connect(state/'vault.sqlite3') as db:return db.execute('SELECT * FROM credential_versions ORDER BY namespace,secret_key,version').fetchall()
            original=snapshot();self.assertEqual(len(original),645)
            v=AgentVault(state);ref='secret://fixture/key-0';self.assertEqual(v.inventory()['key_count'],633);self.assertEqual(v.classification(ref)['purpose'],'unclassified')
            cat=v.save_category('synthetic-category-title');v.classify(ref,'api-key',cat['id']);self.assertEqual(v.get(ref),b'v2')
            with self.assertRaises(VaultError):v.classify(ref,'password',cat['id'])
            self.assertEqual(v.save_category('renamed-fixture',cat['id'],1)['revision'],2)
            v.close();self.assertEqual(original,snapshot())
            legacy("v=AgentVault(state);assert v.get('secret://fixture/key-0')==b'v2';v.put('secret://fixture/key-0',b'legacy-v3',expect_version=2);v.close()")
            v=AgentVault(state);self.assertEqual(v.get(ref),b'legacy-v3');self.assertEqual(v.inventory()['version_count'],646);self.assertEqual(v.classification(ref)['category_id'],cat['id']);self.assertEqual(v.list_categories()[0]['name'],'renamed-fixture');self.assertEqual(v.describe(ref)['kind'],'text');v.close()
            self.assertNotIn(b'renamed-fixture',(state/'vault.sqlite3').read_bytes())
    def test_atomic_classified_put(self):
        with tempfile.TemporaryDirectory() as tmp:
            v=AgentVault(pathlib.Path(tmp)/'vault',create=True);ref='secret://fixture/test'
            category=v.save_category('Synthetic')
            v.put(ref,b'one',purpose='password',category=category['id'])
            with self.assertRaises(VaultError):v.put(ref,b'two',expect_version=1,purpose='api-key',category=category['id'])
            self.assertEqual(v.get(ref),b'one');self.assertEqual(v.classification(ref)['purpose'],'password');v.close()
