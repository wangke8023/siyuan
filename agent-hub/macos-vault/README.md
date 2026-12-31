# Native owner vault (macOS)

Separate native SwiftUI management console for the Agent Hub credential store. The ordinary SiYuan editor/Agent UI only receives aggregates; the credential console uses platform device-owner authentication before local list unlock and every reveal/copy/create/update. It reads the AES-GCM ciphertext directly in a closed local process. No raw value is returned via HTTP, Electron, MCP or logs. A user-authorized copy is cleared after 30 seconds only if the clipboard has not changed. The console preserves historical versions, uses exact CAS and atomic audited writes, and refuses expired or changed records.

First candidate supports search/pagination, namespace, kind, expiry, version, explicit owner-authenticated reveal/copy and text/JSON credential creation/rotation. Binary material remains supported through existing protected CLI file injection, not copied into ordinary UI. Browser-login collection editing and multi-device access are separate follow-up features. Device authentication needs real owner presence and cannot be inferred from unit tests.

Run `swift test` using temporary synthetic encrypted SQLite stores. Tests verify metadata, authentication tag tamper, unsafe permissions, audit, version CAS and cross-language Python decryption of a Swift-created version. `scripts/package-candidate.sh /absolute/new/AgentHubOwnerVault.app` packages a separate locally ad-hoc-signed candidate without launching/installing. Never package actual application data, key files, or private runtime receipts. Before release verify actual native UI on isolated data and trusted app launch integration; notarization/distribution is distinct from local signature.

## Integration into the Mac desktop package

The settings page exposes a narrow native “Manage” launcher. It requires a
current registered local top-level renderer and a system confirmation dialog.
The handler accepts only its exact command, checks the helper at the fixed
packaged resource path and its bundle identifier/signature, and launches that
absolute app path. There is no filesystem path, credential value, command
argument, or secret in the renderer result. This is not a security boundary
against tampering by the same OS owner; release signing and distribution
remain necessary.

Before packaging a Mac desktop distribution, `scripts/prepare-resource.sh arm64`
(or `x86_64`) builds the respective architecture, verifies it, and prepares
the ignored `dist/<arch>/AgentHubOwnerVault.app` resource. Neither script
installs an app, opens a window, or changes a real vault. The two Mac dist
scripts prepare the resource before invoking the desktop builder.

The off-screen SwiftUI tests use only a synthetic metadata database, display
locked and authorized layouts in light/dark appearances, and never trigger
LocalAuthentication or pasteboard access. The selected-fixture initializer is
compiled only in Debug. Actual owner-device authentication and the explicit
launch from a fully packaged desktop app remain release acceptance steps.
