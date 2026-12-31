#!/bin/bash
set -euo pipefail
# Generated application resource only; never touches an installed app or vault.
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
[[ $# = 1 && ( "$1" = arm64 || "$1" = x86_64 ) ]] || exit 2
dest="$root/dist/$1"
mkdir -p "$dest"
stage=$(mktemp -d "$dest/.resource.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
"$root/scripts/package-candidate.sh" "$stage/AgentHubOwnerVault.app" "$1"
target="$dest/AgentHubOwnerVault.app"
if [[ -e "$target" ]]; then mv "$target" "$stage/previous.app"; fi
if ! mv "$stage/AgentHubOwnerVault.app" "$target"; then
    if [[ -e "$stage/previous.app" ]]; then mv "$stage/previous.app" "$target"; fi
    exit 1
fi
/usr/bin/codesign --verify --deep --strict -R='identifier "org.siyuan.agenthub.ownervault"' "$target"
