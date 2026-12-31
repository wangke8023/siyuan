# Agent Hub secure vault (local-only)

This component belongs to the SiYuan Agent Hub distribution, not the note or memory index. It carries over existing `secret://namespace/key` references, all historical versions and expiry metadata into a separate AES-256-GCM encrypted local store. The independent master key and ciphertext database are restricted to the macOS account (0700 directory, 0600 files), outside the repository. No credential payload, key, real database, browser storage, migration receipt, user metadata, or token belongs in Git.

## Use and trust boundaries

- `hubctl.py doctor` and `status` return aggregate health/counts only; `describe` returns a reference, version and expiry, not material. `put` reads stdin, explicit clipboard, protected input file or hidden terminal; `run` injects an authorized reference in a child process, suppressing both stdout and stderr. `get`/`resolve` are strictly trusted local SDK methods, never accessible through ordinary HTTP, note rendering, plugins, remote MCP text, or LLM outputs. A caller's ability to use the local CLI does not authorize an external operation.
- The first migration reads legacy MySQL using its official-client wrapper in a read-only consistent snapshot; values are decrypted/re-encrypted in local memory, including expired historical versions. Destination rows are checked, conflicts roll back, exact retries are idempotent; source records remain intact. Original audit stays in the source until separately archived.
- VaultFill's native messaging bridge has a **distinct browser-login collection**, with AES-GCM ciphertext and opaque account/collection binding. No SQL path to Agent credentials. Chrome/Edge can join the same explicit collection via independent expiring, one-time pairing and revocable scoped tokens. `pull` is bounded and cursor-snapshot-checked; `put` is CAS-protected; automatic deletion is not offered. No password/token may appear in an ordinary SiYuan DOM or general web API.
- Local owner chooses pair-code generation and copies the expiring one-time code directly to clipboard; native host accepts only configured exact extension origins. Browser-side changes are applied only when its vault is unlocked and linked, and never silently resolve concurrent differing changes. Existing cloud E2EE remains independent of this local bridge.
- OS-user compromise remains outside the at-rest threat model; future distribution should integrate platform Keychain, signed executable packaging, explicit per-tool grants, separate personal/company collections and audited short-lived operations. The current implementation is local only and is not an authorization sandbox for arbitrary subprocesses.

## Test

```sh
python3 -m unittest discover -s tests -v
```

Tests use isolated synthetic stores and mock credentials. Do not run migration in CI. The migration entry point is `agent_hub/migrate_legacy.py` with explicit legacy scripts directory and a private local state. Review rollback and verify exact row counts before changing any live compatibility entrypoint. Do not replace a live vault key on failure. An existing database is never silently initialized with a new master key.

The `grants.py` prototype restricts a credential operation to an owner-issued agent/operation identity, exact approved executable hash and arguments, pinned credential version, limited uses and short expiry. Consumption is reserved atomically before launch; lost result/timeouts never implicitly replay. It is a local trusted-host component, not a security boundary against the same OS user or arbitrary subprocess dependencies. Do not expose its `issue` or raw ticket to a model or web API.
