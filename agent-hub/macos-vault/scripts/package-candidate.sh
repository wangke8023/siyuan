#!/bin/bash
set -euo pipefail
# Builds a separate, locally ad-hoc-signed candidate; no automatic install or launch.
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
if [[ $# -lt 1 || $# -gt 2 || $1 != /* || $1 != *.app || -e $1 ]]; then echo 'Usage: package-candidate.sh /absolute/new/AgentHubOwnerVault.app [arm64|x86_64]' >&2; exit 2; fi
out=$1
arch=${2:-$(uname -m)}
[[ "$arch" = arm64 || "$arch" = x86_64 ]] || exit 2
cd "$root"
swift build -c release --arch "$arch" -j 2 --product AgentHubOwnerVault
binary=$(swift build -c release --arch "$arch" --show-bin-path)/AgentHubOwnerVault
/usr/bin/lipo -verify_arch "$arch" "$binary"
stage=$(mktemp -d "$(dirname "$out")/.owner-vault-build.XXXXXX")
trap 'test ! -d "$stage" || rmdir "$stage" 2>/dev/null || true' EXIT
app="$stage/AgentHubOwnerVault.app"
mkdir -p "$app/Contents/MacOS"
cp "$binary" "$app/Contents/MacOS/AgentHubOwnerVault"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Agent Hub 安全凭据</string>
<key>CFBundleDisplayName</key><string>Agent Hub 安全凭据</string>
<key>CFBundleIdentifier</key><string>org.siyuan.agenthub.ownervault</string>
<key>CFBundleExecutable</key><string>AgentHubOwnerVault</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.1.0</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
</dict></plist>
PLIST
codesign --force --sign - --options runtime "$app"
codesign --verify --deep --strict "$app"
mv "$app" "$out"
