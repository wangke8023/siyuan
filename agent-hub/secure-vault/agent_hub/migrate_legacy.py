"""One-way migration into new private state; source is read-only, no secret output."""
from __future__ import annotations
import argparse,json,os,sys
from pathlib import Path
from secure_vault import AgentVault,STATE,VaultError


def legacy_import(legacy_path:Path,state:Path):
    sys.path.insert(0,str(legacy_path))
    import vault as legacy
    source=legacy.Vault();target=None
    try:
        target=AgentVault(state,create=True)
        # A read-only repeatable snapshot; old service stays intact and writable
        # by other authorized processes. Capture a new snapshot before cutover.
        with source.db.cursor() as q:
            q.execute("SET time_zone = '+00:00'")
            q.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            q.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
            q.execute("SELECT COUNT(*) FROM agent_secret_versions")
            expected=q.fetchone()[0]
        def rows():
            cursor=('', '', 0)
            while True:
                with source.db.cursor() as q:
                    q.execute('''SELECT CAST(namespace AS BINARY),CAST(secret_key AS BINARY),version,kind,expires_at,CAST(created_at AS CHAR),ciphertext
                    FROM agent_secret_versions WHERE (namespace,secret_key,version)>(%s,%s,%s) ORDER BY namespace,secret_key,version LIMIT 2''',cursor)
                    batch=q.fetchall()
                if not batch:break
                for ns,key,version,kind,expires,created,encrypted in batch:
                    ns=ns.decode('ascii');key=key.decode('ascii')
                    cursor=(ns,key,version)
                    value=legacy.unpack(source.cipher,encrypted,legacy.aad(ns,key,version,kind,expires))
                    yield (ns,key,version,kind,expires,created),value
        outcome=target.import_versions(rows(),expected)
        source.db.rollback()
        return outcome
    finally:
        if target is not None:target.close()
        source.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source-scripts',type=Path,required=True)
    parser.add_argument('--state',type=Path,default=STATE)
    parser.add_argument('--execute',action='store_true',required=True)
    args=parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(legacy_import(args.source_scripts,args.state),separators=(',',':')))
    except Exception as exc:
        # No exception values, SQL, aliases, decrypted data or tracebacks.
        print(json.dumps({'ok':False,'category':type(exc).__name__}),file=sys.stderr)
        sys.exit(1)
