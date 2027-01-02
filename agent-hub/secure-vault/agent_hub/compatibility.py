"""Prepare, but do not silently install, the old agent-secrets API adapter.

The stable legacy CLI path and SDK import can continue to work after an explicit
cutover to the new owner-local store. Existing source is retained separately.
No fallback to an old or mismatched account/version is permitted after cutover.
"""
from __future__ import annotations
import hashlib,os,sys
from pathlib import Path


def adapter_source(runtime:Path,state:Path):
    """Generate fixed-path owner-local compatibility module, no secret values."""
    runtime=runtime.resolve(strict=True);state=state.resolve(strict=True)
    return (f'''# Generated owner-local Agent Hub adapter. No fallback to legacy data.
import sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0, {str(runtime)!r})
from secure_vault import AgentVault, VaultError, MAX_BYTES, parse_ref
from hubctl import main as _main, bindings
STATE = Path({str(state)!r})
class Vault(AgentVault):
    def __init__(self):
        super().__init__(STATE)
def main():
    return _main(['--state', str(STATE), *sys.argv[1:]])
if __name__ == '__main__':
    sys.exit(main())
''').encode('utf-8')


def source_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

# Cutover deliberately not included as a public script: the owner-side operation
# must coordinate current consumers and source snapshot, validate rollback and
# record the exact verified old file hash. This generator is purely preparatory.
