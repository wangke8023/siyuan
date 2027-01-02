# SiYuan Agent Hub — simple personal workspace

This local macOS product redesign changes navigation and common task flows, not the owner vault's encrypted storage, access policy, VaultFill pairing protocol, memory scope, or original document engine.

- Home: three large task-oriented destinations (knowledge, long-term memory, passwords and keys), immediate creation, actual recently viewed documents.
- Knowledge: browse available notebooks, navigate folders, create a notebook or note using the existing kernel and open the original editor. Locked notebooks are not read; unlocking and other professional operations remain in the advanced workspace.
- Memory: actual bounded query/list, explicit/manual record creation and editing with the existing version-checked authenticated API. No credentials in memory/search, no model calls introduced by the new UI. Automatic memory, model configuration, and full memory maintenance remain in the original settings.
- Passwords: independent native owner-authentication workflow. No plaintext, identifiers, or credential details are read into the primary renderer; existing aggregate status and owner-launch IPC guards are unchanged.
- Settings: daily preferences include light/dark/system mode, six visual theme presets, connection settings and a distinct advanced settings route. No original setting removed.
- Advanced workspace: the original editor, tab tree, docks, plugins, settings, and command surface remain mounted and can be returned to. The compact leading rail supports a direct return to home without mutating the user's layout configuration.
- Native password UI: leading navigation, selectable list, detail, disclosure of technical fields; existing authentication and encryption operations retained.

Visual and interaction references (Apple Human Interface Guidelines):
- [Designing for macOS](https://developer.apple.com/design/human-interface-guidelines/designing-for-macos)
- [Sidebars](https://developer.apple.com/design/human-interface-guidelines/sidebars)
- [Split views](https://developer.apple.com/design/human-interface-guidelines/split-views)
- [Search fields](https://developer.apple.com/design/human-interface-guidelines/search-fields)
- [Toolbars](https://developer.apple.com/design/human-interface-guidelines/toolbars)
- [Typography](https://developer.apple.com/design/human-interface-guidelines/typography)
- [Settings](https://developer.apple.com/design/human-interface-guidelines/settings)

The HIG informs simple top-level stable navigation, system-font hierarchy, list/detail relationships, compact collapse, familiar search focus, and placing technical controls behind disclosure. It is not an Apple certification.

## Verification

`product/tests/simple-workspace-macos-e2e.py` starts a signed local application with an explicit private temporary workspace, kernel home and isolated profile and no production vault or browser. It exercises actual notebook creation, document and editor, recent list, new note, long-term memory save and edit, combined search, fail-closed owner entry, advanced workbench, all six themes, compact width, keyboard focus, cold boot and safe quit. The native owner UI fixture exercises separately encrypted synthetic records; no real owner authentication or revealed password is used. Foreground VoiceOver, physical keyboard/IME, Touch ID and the real daily workspace need owner-side validation after any approved installation.
