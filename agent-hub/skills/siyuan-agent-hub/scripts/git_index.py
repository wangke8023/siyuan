"""Read an immutable Git staging-area view; never stage files or write the index."""
from __future__ import annotations
import hashlib,json,os,re,subprocess,time
from pathlib import Path

MIB=1048576
OID=re.compile(r'^[a-f0-9]{40}(?:[a-f0-9]{24})?$')
CODE_SUFFIXES={'.py','.go','.rs','.swift','.java','.kt','.js','.jsx','.ts','.tsx','.vue','.svelte','.css','.scss','.html','.sql','.sh','.rb','.php','.cs','.c','.h','.cpp','.hpp','.m','.mm','.toml','.yaml','.yml','.json','.xml','.properties','.gradle','.md','.txt','.proto','.graphql','.dart','.ets'}
NAMES={'Dockerfile','Makefile','Gemfile','Cargo.lock','go.mod','go.sum','pom.xml','package.json','package-lock.json','pnpm-lock.yaml'}
BASE_DENIED={'.git','.env','.ssh','.aws','node_modules','target','dist','build','__pycache__'}
TREE_DENIED=BASE_DENIED|{'output','.venv','vendor','.build'}
def denied(path,tree=False):
    rp=Path(path)
    return rp.is_absolute() or '..' in rp.parts or not rp.parts or any(
        x.lower() in (TREE_DENIED if tree else BASE_DENIED) or
        x.lower().startswith(('.env.','id_rsa','id_ed25519')) or
        x.lower().endswith(('.pem','.key','.p12','.pfx','.kdbx','.sqlite','.sqlite3')) for x in rp.parts)
def sha(data):return hashlib.sha256(data).hexdigest()
class IndexErrorState(Exception):pass
def cmd(root,*args,data=None,timeout=8):
    env=os.environ.copy()
    if env.get('GIT_INDEX_FILE') and not os.path.isabs(env['GIT_INDEX_FILE']):env['GIT_INDEX_FILE']=os.path.abspath(env['GIT_INDEX_FILE'])
    # The actual pre-commit temp index can be supplied by Git. Do not override GIT_INDEX_FILE.
    env['GIT_OPTIONAL_LOCKS']='0'
    env['GIT_NO_LAZY_FETCH']='1'
    env['GIT_TERMINAL_PROMPT']='0'
    try:
        r=subprocess.run(['git','-C',str(root),*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout,check=True,env=env)
    except (OSError,subprocess.SubprocessError) as exc:raise IndexErrorState('git_index_unavailable') from exc
    return r.stdout
def inside(root):
    if root is None:return False
    # A failing git probe must not silently turn a known checkout into a worktree-only guard.
    # Detect .git markers (including worktree gitfiles) without reading their contents.
    marker=any((p/'.git').exists() for p in [root,*root.parents])
    try:
        result=cmd(root,'rev-parse','--is-inside-work-tree').strip()
        if result==b'true':return True
    except IndexErrorState:
        if marker:raise
        return False
    if marker:raise IndexErrorState('git_index_unavailable')
    return False
class IndexView:
    def __init__(self,root):
        self.root=Path(root).resolve(strict=True)
        if not inside(self.root):raise IndexErrorState('not_git_checkout')
        top=Path(os.fsdecode(cmd(root,'rev-parse','--show-toplevel').strip())).resolve()
        if self.root!=top and top not in self.root.parents:raise IndexErrorState('git_index_scope_mismatch')
        self.raw=self._list()
        self.entries={}
        for item in self.raw.split(b'\0'):
            if not item:continue
            try:
                header,name=item.split(b'\t',1);mode,oid,stage=header.decode('ascii').split()
                rel=os.fsdecode(name);rp=Path(rel)
                if rp.is_absolute() or '..' in rp.parts or not rp.parts or stage!='0' or rel in self.entries or not OID.fullmatch(oid):raise ValueError
            except (ValueError,UnicodeError):raise IndexErrorState('git_index_unmerged_or_invalid')
            if len(self.entries)>=20000:raise IndexErrorState('source_tree_budget_exceeded')
            self.entries[rel]=(mode,oid)
        # Intent-to-add entries use an empty-blob OID but are not included in a commit.
        # Compare to Git's index->HEAD diff excluding these placeholders, including unborn HEAD.
        # diff --cached excludes intent-to-add by default; ls-files --debug is format-fragile.
        # Explicitly detect intent-to-add using diff --raw --ita-visible-in-index vs invisible.
        self._check_intent()
        try:self.commit=cmd(root,'rev-parse','HEAD').decode().strip()
        except IndexErrorState:self.commit=None
        if self.commit is not None and not OID.fullmatch(self.commit):raise IndexErrorState('git_index_revision_invalid')
        self.info={};self.hashes={}
    def _check_intent(self):
        visible=cmd(self.root,'diff','--cached','--raw','-z','--ita-visible-in-index','--','.')
        invisible=cmd(self.root,'diff','--cached','--raw','-z','--ita-invisible-in-index','--','.')
        if visible!=invisible:raise IndexErrorState('git_index_intent_to_add')
    def _list(self):
        raw=cmd(self.root,'ls-files','--stage','-z','--','.')
        if len(raw)>4*MIB:raise IndexErrorState('source_tree_budget_exceeded')
        return raw
    def unchanged(self):
        self._check_intent()
        return self._list()==self.raw
    def _sizes(self,oids,deadline):
        want=sorted(set(oids)-self.info.keys())
        if not want:return
        if time.monotonic()>deadline:raise IndexErrorState('source_tree_budget_exceeded')
        raw=cmd(self.root,'cat-file','--batch-check',data=('\n'.join(want)+'\n').encode(),timeout=min(8,max(.1,deadline-time.monotonic())))
        lines=raw.splitlines()
        if len(lines)!=len(want):raise IndexErrorState('git_index_objects_unavailable')
        for oid,line in zip(want,lines):
            fields=line.decode('ascii').split()
            if len(fields)!=3 or fields[0]!=oid or fields[1]!='blob' or not fields[2].isdigit():raise IndexErrorState('git_index_objects_unavailable')
            self.info[oid]=int(fields[2])
    def _read(self,oids,deadline):
        # Chunk raw blob batches to limit temporary memory use even on large repositories.
        pending=sorted(set(oids)-self.hashes.keys())
        while pending:
            if time.monotonic()>deadline:raise IndexErrorState('source_tree_budget_exceeded')
            count=0;size=0
            for oid in pending:
                n=self.info[oid]
                if count and size+n>8*MIB:break
                size+=n;count+=1
            batch,pending=pending[:count],pending[count:]
            raw=cmd(self.root,'cat-file','--batch',data=('\n'.join(batch)+'\n').encode(),timeout=min(8,max(.1,deadline-time.monotonic())))
            pos=0
            for oid in batch:
                end=raw.find(b'\n',pos)
                n=self.info[oid]
                if end<0 or raw[pos:end]!=f'{oid} blob {n}'.encode() or end+1+n>=len(raw) or raw[end+1+n:end+2+n]!=b'\n':raise IndexErrorState('git_index_objects_unavailable')
                self.hashes[oid]=sha(memoryview(raw)[end+1:end+1+n]);pos=end+2+n
            if pos!=len(raw):raise IndexErrorState('git_index_objects_unavailable')
    def snapshot(self,paths,tree_guard,profile):
        if type(tree_guard) is not bool or not isinstance(paths,list) or not 1<=len(paths)<=64 or not all(isinstance(p,str) and len(p)<=512 for p in paths) or len(set(paths))!=len(paths):raise IndexErrorState('invalid_source_dependencies')
        deps={}
        for rel in sorted(paths):
            if denied(rel):raise IndexErrorState('source_path_denied')
            row=self.entries.get(rel)
            if row is None:raise IndexErrorState('source_missing_from_git_index')
            mode,oid=row
            if mode not in ('100644','100755'):raise IndexErrorState('source_index_not_regular')
            deps[rel]=oid
        manifest=[];code={}
        if tree_guard:
            for rel,(mode,oid) in sorted(self.entries.items()):
                if denied(rel,True):continue
                rp=Path(rel)
                if mode not in ('100644','100755'):manifest.append([rel,'nonregular']);continue
                if rp.suffix.lower() not in CODE_SUFFIXES and rp.name not in NAMES:manifest.append([rel,'layout']);continue
                code[rel]=oid
        deadline=time.monotonic()+15
        self._sizes([*deps.values(),*code.values()],deadline)
        if any(self.info[o]>8*MIB for o in deps.values()) or sum(self.info[o] for o in deps.values())>32*MIB:raise IndexErrorState('source_budget_exceeded')
        if any(self.info[o]>16*MIB for o in code.values()) or sum(self.info[o] for o in code.values())>256*MIB:raise IndexErrorState('source_tree_budget_exceeded')
        self._read([*deps.values(),*code.values()],deadline)
        tree=None
        if tree_guard:
            manifest.extend([rel,self.hashes[oid]] for rel,oid in code.items())
            tree=sha(json.dumps(sorted(manifest),ensure_ascii=True,separators=(',',':')).encode())
        return {'schema':1,'profile':profile,'files':{p:self.hashes[o] for p,o in deps.items()},'git_commit':self.commit,'tree_guard':tree_guard,'tree':tree}
