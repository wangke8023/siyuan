"""Credentials-free exact Git index regression tests."""
import hashlib,os,subprocess,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from git_index import IndexView,IndexErrorState
class GitIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.git('init','-q')
        self.git('config','user.name','Fixture');self.git('config','user.email','fixture@example.invalid')
        (self.root/'app').mkdir();(self.root/'app'/'a.py').write_bytes(b'v1\n')
        (self.root/'.gitattributes').write_text('*.py text eol=lf\n')
        self.git('add','.');self.git('commit','-qm','initial')
    def tearDown(self):self.tmp.cleanup()
    def git(self,*args,env=None):
        return subprocess.check_output(['git','-C',str(self.root),*args],stderr=subprocess.DEVNULL,env=env)
    def snap(self,root=None):return IndexView(root or self.root).snapshot(['a.py'] if root else ['app/a.py'],True,'fixture')
    def test_partial_staging_and_nested(self):
        p=self.root/'app'/'a.py';p.write_bytes(b'v2\n');self.git('add','app/a.py');p.write_bytes(b'v3\n')
        self.assertEqual(self.snap()['files']['app/a.py'],hashlib.sha256(b'v2\n').hexdigest())
        self.assertEqual(self.snap(self.root/'app')['files']['a.py'],hashlib.sha256(b'v2\n').hexdigest())
    def test_alternate_index_and_relative_hook_index(self):
        temp=self.root/'.git'/ 'alternate-index'
        env={**os.environ,'GIT_INDEX_FILE':str(temp)}
        self.git('read-tree','HEAD',env=env)
        (self.root/'app'/'a.py').write_bytes(b'temporary\n');self.git('add','app/a.py',env=env)
        old=os.environ.get('GIT_INDEX_FILE');cwd=Path.cwd()
        try:
            os.chdir(self.root);os.environ['GIT_INDEX_FILE']='.git/alternate-index'
            self.assertEqual(self.snap(self.root/'app')['files']['a.py'],hashlib.sha256(b'temporary\n').hexdigest())
        finally:
            os.chdir(cwd)
            if old is None:os.environ.pop('GIT_INDEX_FILE',None)
            else:os.environ['GIT_INDEX_FILE']=old
        self.assertEqual(self.snap()['files']['app/a.py'],hashlib.sha256(b'v1\n').hexdigest())
    def test_raw_blob_vs_worktree_filter(self):
        p=self.root/'app'/'a.py';p.write_bytes(b'v2\r\n');self.git('add','app/a.py')
        self.assertEqual(self.snap()['files']['app/a.py'],hashlib.sha256(b'v2\n').hexdigest())
        self.assertNotEqual(hashlib.sha256(p.read_bytes()).hexdigest(),self.snap()['files']['app/a.py'])
    def test_intent_to_add_and_changed_index(self):
        view=IndexView(self.root);(self.root/'app'/'a.py').write_bytes(b'change');self.git('add','app/a.py')
        self.assertFalse(view.unchanged())
        (self.root/'app'/'new.py').write_bytes(b'new');self.git('add','-N','app/new.py')
        with self.assertRaisesRegex(IndexErrorState,'git_index_intent_to_add'):IndexView(self.root)
    def test_staged_delete_and_untracked(self):
        before=self.snap()['tree'];(self.root/'app'/'new.py').write_bytes(b'new')
        self.assertEqual(before,self.snap()['tree'])
        self.git('add','app/new.py');self.assertNotEqual(before,self.snap()['tree'])
        self.git('rm','-f','app/a.py')
        with self.assertRaisesRegex(IndexErrorState,'source_missing_from_git_index'):self.snap()
if __name__=='__main__':unittest.main(verbosity=2)
