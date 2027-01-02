#!/usr/bin/env python3
"""Agent Hub local CLI, compatible with agent-secrets references; output redacted."""
from __future__ import annotations
import argparse,getpass,json,os,re,subprocess,sys,tempfile
from pathlib import Path
from secure_vault import AgentVault,STATE,VaultError,MAX_BYTES,parse_ref,PURPOSES
from vaultfill_host import BrowserBridge
ENV=re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

def bindings(items):
    result={}
    for item in items:
        name,sep,ref=item.partition('=')
        if not sep or not ENV.fullmatch(name) or name in result:raise VaultError('invalid_binding')
        parse_ref(ref);result[name]=ref
    return result

def run(vault,args):
    cmd=args.command[1:] if args.command and args.command[0]=='--' else args.command
    if not cmd:raise VaultError('missing_command')
    envrefs,filerefs=bindings(args.env),bindings(args.file_env)
    if set(envrefs)&set(filerefs):raise VaultError('duplicate_binding')
    env=os.environ.copy()
    env.pop('BASH_ENV',None);env.pop('ENV',None)
    for name,ref in envrefs.items():
        value=vault.get(ref).decode('utf-8')
        if '\0' in value:raise VaultError('use_file_for_nul_or_binary')
        env[name]=value
    stdin=json.dumps({name:vault.get(ref).decode('utf-8') for name,ref in bindings(args.stdin_json).items()},ensure_ascii=False).encode() if args.stdin_json else None
    with tempfile.TemporaryDirectory(prefix='run-',dir=vault.state) as directory:
        for n,(name,ref) in enumerate(filerefs.items()):
            path=Path(directory)/str(n)
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb') as f:f.write(vault.get(ref))
            env[name]=str(path)
        result=subprocess.run(cmd,env=env,input=stdin,stdin=subprocess.DEVNULL if stdin is None else None,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=args.timeout,check=False)
    return {'ok':result.returncode==0,'exit_code':result.returncode,'output':'suppressed'}

def parser():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--state',type=Path,default=STATE,help=argparse.SUPPRESS)
    sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('doctor');sub.add_parser('status');d=sub.add_parser('describe');d.add_argument('ref')
    meta=sub.add_parser('classification');meta.add_argument('ref')
    classify=sub.add_parser('classify');classify.add_argument('ref');classify.add_argument('--purpose',choices=PURPOSES,required=True);classify.add_argument('--category');classify.add_argument('--expect-revision',type=int,required=True)
    sub.add_parser('categories')
    category=sub.add_parser('category-save');category.add_argument('--name',required=True);category.add_argument('--id');category.add_argument('--expect-revision',type=int,default=0)

    s=sub.add_parser('put');s.add_argument('ref');source=s.add_mutually_exclusive_group(required=True);source.add_argument('--file',type=Path);source.add_argument('--clipboard',action='store_true');source.add_argument('--prompt',action='store_true');source.add_argument('--stdin',action='store_true');s.add_argument('--kind',choices=['text','json','binary'],default='text');s.add_argument('--expect-version',type=int,default=0);s.add_argument('--expires-at',type=int);s.add_argument('--purpose',choices=PURPOSES);s.add_argument('--category');s.add_argument('--expect-classification-revision',type=int,default=0)
    r=sub.add_parser('run');r.add_argument('--env',action='append',default=[]);r.add_argument('--file-env',action='append',default=[]);r.add_argument('--stdin-json',action='append',default=[]);r.add_argument('--timeout',type=int,default=300);r.add_argument('command',nargs=argparse.REMAINDER)
    pair=sub.add_parser('browser-pair-code');choice=pair.add_mutually_exclusive_group();choice.add_argument('--collection');choice.add_argument('--reuse-single-collection',action='store_true');pair.add_argument('--clipboard',action='store_true',required=True)
    revoke=sub.add_parser('browser-unlink');revoke.add_argument('binding_id')
    return p

def main(argv=None):
    args=parser().parse_args(argv);os.umask(0o077);vault=None
    try:
        vault=AgentVault(args.state)
        if args.action=='doctor':out={'ok':True,'database':'siyuan-agent-hub','encryption':'AES-256-GCM',**vault.inventory()}
        elif args.action=='status':
            bridge=BrowserBridge(vault)
            # Only counts. No item names, paths, origin identities or payloads.
            out={'ok':True,**vault.inventory(),'browser_collections':bridge.db.execute('SELECT COUNT(*) FROM browser_collections').fetchone()[0],'browser_links':bridge.db.execute('SELECT COUNT(*) FROM browser_bindings WHERE revoked=0').fetchone()[0],'browser_records':bridge.db.execute('SELECT (SELECT COUNT(*) FROM browser_records)+(SELECT COUNT(*) FROM browser_restricted_records)').fetchone()[0]}
        elif args.action=='describe':out=vault.describe(args.ref)
        elif args.action=='classification':out=vault.classification(args.ref)
        elif args.action=='classify':out=vault.classify(args.ref,args.purpose,args.category,args.expect_revision)
        elif args.action=='categories':out={'ok':True,'categories':vault.list_categories()}
        elif args.action=='category-save':out=vault.save_category(args.name,args.id,args.expect_revision)

        elif args.action=='put':
            if args.file:
                with args.file.open('rb') as f:value=f.read(MAX_BYTES+1)
            elif args.clipboard:value=subprocess.run(['/usr/bin/pbpaste'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True).stdout
            elif args.prompt:
                if not sys.stdin.isatty():raise VaultError('prompt_requires_local_terminal')
                value=getpass.getpass('Secret (hidden): ').encode()
            else:value=sys.stdin.buffer.read(MAX_BYTES+1)
            out=vault.put(args.ref,value,args.kind,args.expect_version,args.expires_at,purpose=args.purpose,category=args.category,expect_classification_revision=args.expect_classification_revision)
        elif args.action=='browser-pair-code':
            bridge=BrowserBridge(vault);collection,code=bridge.create_pair_code(args.collection,reuse_single=args.reuse_single_collection)
            # Explicit owner action only. Secret passed directly to clipboard
            # process stdin; never printed or passed in argv/env.
            subprocess.run(['/usr/bin/pbcopy'],input=code.encode(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
            out={'ok':True,'collection_id':collection,'pair_code':'copied_to_clipboard','expires_in_seconds':600}
        elif args.action=='browser-unlink':BrowserBridge(vault).revoke(args.binding_id);out={'ok':True}
        else:out=run(vault,args)
        print(json.dumps(out,ensure_ascii=False));return 0 if out.get('ok',True) else 1
    except Exception as exc:
        print(json.dumps({'ok':False,'error':str(exc) if type(exc) is VaultError else type(exc).__name__}));return 1
    finally:
        if vault is not None:vault.close()
if __name__=='__main__':sys.exit(main())
