"""Owner-directed local macOS native messaging host installation.
No browser storage migration or extension reload occurs here. Default safe plan;
--apply registers new exact-origin manifests, refuses differing existing files.
"""
from __future__ import annotations
import argparse,hashlib,json,os,shlex,sys
from pathlib import Path
from secure_vault import STATE,private_directory
from vaultfill_host import ORIGIN

HOST='com.siyuan.agenthub.vaultfill'
FILES=('secure_vault.py','vaultfill_host.py','hubctl.py','grants.py')

def write_new_or_same(path,data,mode):
    try:fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,mode)
    except FileExistsError:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as f:
            st=os.fstat(f.fileno())
            if st.st_uid!=os.getuid() or (st.st_mode&0o777)!=mode or f.read(len(data)+1)!=data:
                raise RuntimeError('existing_file_conflict')
        return False
    with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    return True

def origin(id):
    value='chrome-extension://'+id+'/'
    if not ORIGIN.fullmatch(value):raise RuntimeError('invalid_extension_origin')
    return value

def install(state,python,chrome_id,edge_id,apply=False):
    # Paths are fixed local per-user browser directories, not system-wide.
    python=Path(python)
    if not python.is_absolute() or not python.is_file():raise RuntimeError('python_missing')
    source=Path(__file__).resolve().parent
    files={name:(source/name).read_bytes() for name in FILES}
    fingerprint=hashlib.sha256(b''.join(files[name] for name in FILES)).hexdigest()[:16]
    runtime=state.parent/'runtime'/('vault-host-'+fingerprint)
    launcher=runtime/'launch-native-host'
    chrome,edge=origin(chrome_id),origin(edge_id)
    manifest_dirs=[(Path.home()/'Library'/'Application Support'/'Google'/'Chrome'/'NativeMessagingHosts',chrome),(Path.home()/'Library'/'Application Support'/'Microsoft Edge'/'NativeMessagingHosts',edge)]
    origins_data=json.dumps([chrome,edge],separators=(',',':')).encode()
    launcher_data=('#!/bin/sh\nexec '+shlex.quote(str(python))+' -E -s -B '+shlex.quote(str(runtime/'vaultfill_host.py'))+' "$@"\n').encode()
    manifests=[(directory/(HOST+'.json'), json.dumps({'name':HOST,'description':'SiYuan Agent Hub local scoped browser login bridge','path':str(launcher),'type':'stdio','allowed_origins':[allowed]},indent=2).encode()) for directory,allowed in manifest_dirs]
    plan=[(state/'native-origins.json',origins_data,0o600),*((runtime/name,data,0o600) for name,data in files.items()),(launcher,launcher_data,0o700),*((path,data,0o600) for path,data in manifests)]
    # Preflight all files before creating any. Refuse overwrite of prior host or
    # configuration, require an explicit upgrade plan instead of silent change.
    for path,data,mode in plan:
        if path.exists() or path.is_symlink():
            fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
            with os.fdopen(fd,'rb') as f:
                st=os.fstat(f.fileno())
                if st.st_uid!=os.getuid() or (st.st_mode&0o777)!=mode or f.read(len(data)+1)!=data:raise RuntimeError('existing_file_conflict')
    if apply:
        private_directory(state);private_directory(runtime.parent);private_directory(runtime)
        for directory,_ in manifest_dirs:
            if not directory.parent.is_dir():raise RuntimeError('browser_not_installed')
            directory.mkdir(mode=0o700,exist_ok=True)
            if directory.is_symlink() or directory.stat().st_uid!=os.getuid():raise RuntimeError('unsafe_browser_host_directory')
        created=[]
        try:
            for path,data,mode in plan:
                if write_new_or_same(path,data,mode):created.append(path)
        except BaseException:
            # Only files this invocation created are reversible. No existing
            # browser manifest or user data is removed.
            for path in reversed(created):path.unlink(missing_ok=True)
            raise
    return {'ok':True,'applied':apply,'browser_manifests':len(manifests),'runtime_hash_prefix':fingerprint,'profile_data_modified':False}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--python',required=True);parser.add_argument('--chrome-id',required=True);parser.add_argument('--edge-id',required=True);parser.add_argument('--apply',action='store_true');args=parser.parse_args();os.umask(0o077)
    try:print(json.dumps(install(STATE,args.python,args.chrome_id,args.edge_id,args.apply)))
    except Exception as exc:print(json.dumps({'ok':False,'category':type(exc).__name__}),file=sys.stderr);return 1
    return 0
if __name__=='__main__':sys.exit(main())
