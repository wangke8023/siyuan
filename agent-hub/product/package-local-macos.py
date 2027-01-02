#!/usr/bin/env python3
"""Build an owner-local ad-hoc signed, independent macOS arm64 distribution.

Only explicitly built/static source resources are copied. No user data, credentials,
profiles, checkout contents, or actual vault DB may be deliverables. No installation.
"""
from __future__ import annotations

import argparse
import hashlib
import runpy
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import zipfile

PRODUCT = "SiYuan Agent Hub"
BUNDLE = "org.siyuan.agenthub.desktop"


def run(*args: str | Path) -> None:
    subprocess.run([str(a) for a in args], check=True)


def copy(src: Path, dst: Path) -> None:
    if not src.exists():
        raise FileNotFoundError(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", ".git", "*.pyc"))
    else:
        shutil.copy2(src, dst)


def module_path(base: Path, name: str) -> Path:
    if not name or name.startswith((".", "/")) or ".." in name.split("/"):
        raise ValueError("invalid module name")
    for folder in [base, *base.parents]:
        candidate = folder / "node_modules" / name
        if (candidate / "package.json").is_file():
            return candidate.resolve()
    raise FileNotFoundError(f"production dependency missing: {name}")


def copy_module(source_base: Path, target_modules: Path, name: str, ancestors: dict[str, Path]) -> None:
    module = module_path(source_base, name)
    if ancestors.get(name) == module:
        # Node will resolve the already copied ancestor rather than recurse a cycle.
        return
    target = target_modules / name
    meta = json.loads((module / "package.json").read_text())
    if target.exists():
        if json.loads((target / "package.json").read_text())["version"] != meta["version"]:
            raise RuntimeError(f"dependency resolution collision: {name}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(module, target, symlinks=True, ignore=shutil.ignore_patterns("node_modules", ".git", ".DS_Store"))
    updated = {**ancestors, name: module}
    for dep in meta.get("dependencies", {}):
        copy_module(module, target / "node_modules", dep, updated)
    for dep in meta.get("optionalDependencies", {}):
        try:
            module_path(module, dep)
        except FileNotFoundError:
            continue
        copy_module(module, target / "node_modules", dep, updated)


def plist_file(p: Path, changes: dict, remove: tuple[str, ...] = ()) -> None:
    with p.open("rb") as f:
        data = plistlib.load(f)
    for key in remove:
        data.pop(key, None)
    data.update(changes)
    with p.open("wb") as f:
        plistlib.dump(data, f, fmt=plistlib.FMT_XML)


def secure_extract(archive: Path, target: Path) -> None:
    target.mkdir()
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            if not (target / item.filename).resolve().is_relative_to(target.resolve()):
                raise ValueError("archive path traversal")
        z.extractall(target)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkout", type=Path, required=True, help="isolated checkout with all frontend builds and node_modules")
    p.add_argument("--kernel", type=Path, required=True, help="arm64 fts5/sqlcipher kernel built with AgentHubDistribution=1")
    p.add_argument("--owner-vault", type=Path, required=True, help="verified release native owner helper")
    p.add_argument("--secure-vault-source", type=Path, required=True, help="agent_hub Python source directory only")
    p.add_argument("--output", type=Path, required=True, help="new .app candidate, never an installed app")
    args = p.parse_args()
    root = args.checkout.resolve(); frontend = root / "app"; output = args.output.absolute()
    if output.name != PRODUCT + ".app" or output.exists() or not output.parent.is_dir():
        raise ValueError("output must be a new explicit candidate named SiYuan Agent Hub.app")
    if any(output.is_relative_to(Path(base)) for base in ["/Applications", str(Path.home() / "Applications")]):
        raise ValueError("packaging may not install an app")
    for build in ("app", "desktop", "mobile", "markdown"):
        if not (frontend / "stage" / "build" / build / "index.html").is_file():
            raise FileNotFoundError(f"frontend build {build} was not completed")
    if not (frontend / "stage/build/export/protyle-method.js").is_file():
        raise FileNotFoundError("frontend export build was not completed")
    # A complete desktop candidate includes the pinned official OCR assets, not a runtime download.
    ocr = runpy.run_path(str(root / "scripts/prepare-ocr.py"))
    for entry in ocr["MANIFEST"]["models"]:
        model = frontend / "stage/ocr/models" / entry["path"]
        with model.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != entry["sha256"] or model.stat().st_size != entry["size"]:
                raise ValueError("OCR model digest mismatch")
    if not ocr["runtime_is_verified"](ocr["MANIFEST"]["runtime"]["darwin-arm64"], frontend / "stage/ocr/runtime/darwin-arm64"):
        raise ValueError("OCR runtime is not verified")
    buildinfo = subprocess.check_output(["go", "version", "-m", args.kernel], text=True)
    if "github.com/siyuan-note/siyuan/kernel/util.AgentHubDistribution=1" not in buildinfo:
        raise ValueError("kernel is not a branded Agent Hub build")
    for binary in (args.kernel, args.owner_vault / "Contents/MacOS/AgentHubOwnerVault"):
        if subprocess.check_output(["/usr/bin/lipo", "-archs", binary], text=True).strip() != "arm64":
            raise ValueError("candidate requires native arm64 binaries")
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", '-R=identifier "org.siyuan.agenthub.ownervault"', args.owner_vault)
    runtime = frontend / "node_modules/electron/dist/Electron.app"
    run("/usr/bin/ditto", runtime, output)
    resources = output / "Contents/Resources"; bundle_app = resources / "app"
    if (resources / "default_app.asar").is_file():
        (resources / "default_app.asar").unlink()
    bundle_app.mkdir()
    package = json.loads((frontend / "package.json").read_text())
    package_meta = {"name": "siyuan-agent-hub", "productName": PRODUCT, "version": package["version"], "main": "electron-dist/main.js", "private": True}
    (bundle_app / "package.json").write_text(json.dumps(package_meta), encoding="utf-8")
    copy(frontend / "electron-dist", bundle_app / "electron-dist")
    for name in package.get("dependencies", {}):
        copy_module(frontend, bundle_app / "node_modules", name, {})
    copy(args.kernel, resources / "kernel/SiYuan-Kernel")
    copy(frontend / "stage", resources / "stage")
    for name in ("changelogs", "guide"):
        copy(frontend / name, resources / name)
    for name in ("boot", "covers", "icons", "langs", "emojis", "fonts"):
        copy(frontend / "appearance" / name, resources / "appearance" / name)
    for name in ("daylight", "midnight", "hub-linen", "hub-glacier", "hub-nocturne", "hub-forest"):
        copy(frontend / "appearance/themes" / name, resources / "appearance/themes" / name)
    secure_extract(frontend / "pandoc/pandoc-darwin-arm64.zip", resources / "pandoc")
    (resources / "pandoc/bin/pandoc").chmod(0o755)
    copy(frontend / "pandoc/pandoc-resources", resources / "pandoc-resources")
    copy(root / "LICENSE", resources / "LICENSE")
    copy(root / "THIRD_PARTY_NOTICES.md", resources / "THIRD_PARTY_NOTICES.md")
    copy(frontend / "src/assets/icon.icns", resources / "agent-hub.icns")
    copy(args.owner_vault, resources / "agent-hub/owner-vault/AgentHubOwnerVault.app")
    for name in ("hubctl.py", "secure_vault.py", "vaultfill_host.py", "grants.py", "compatibility.py"):
        src = args.secure_vault_source / name
        if src.is_symlink():
            raise ValueError("unexpected vault source symlink")
        copy(src, resources / "agent-hub/secure-vault/agent_hub" / name)
    # No default protocol/file handling, no official app updater, and no shared bundle identity.
    plist_file(output / "Contents/Info.plist", {"CFBundleIdentifier": BUNDLE, "CFBundleName": PRODUCT,
        "CFBundleDisplayName": PRODUCT, "CFBundleExecutable": PRODUCT, "CFBundleShortVersionString": package["version"],
        "CFBundleVersion": package["version"], "CFBundleIconFile": "agent-hub.icns", "LSMinimumSystemVersion": "13.0.0"},
        ("CFBundleURLTypes", "CFBundleDocumentTypes", "UTImportedTypeDeclarations", "UTExportedTypeDeclarations"))
    # Electron's packaged identity is based on its executable and product-specific
    # helpers; leaving the stock Electron binary reports app.isPackaged=false.
    macos = output / "Contents/MacOS"
    (macos / "Electron").rename(macos / PRODUCT)
    frameworks = output / "Contents/Frameworks"
    helper_ids = {"": "", " (Renderer)": ".renderer", " (GPU)": ".gpu", " (Plugin)": ".plugin"}
    for suffix, id_suffix in helper_ids.items():
        raw = "Electron Helper" + suffix
        branded = PRODUCT + " Helper" + suffix
        helper = frameworks / (raw + ".app")
        if not helper.is_dir():
            raise FileNotFoundError(helper)
        helper_mac = helper / "Contents/MacOS"
        (helper_mac / raw).rename(helper_mac / branded)
        plist_file(helper / "Contents/Info.plist", {
            "CFBundleIdentifier": BUNDLE + ".helper" + id_suffix,
            "CFBundleExecutable": branded, "CFBundleName": branded,
            "CFBundleDisplayName": branded, "CFBundleVersion": package["version"]})
        helper.rename(frameworks / (branded + ".app"))
    # Refuse any packaged symlink escaping the bundle before signing. Electron Framework internal symlinks remain valid.
    for entry in output.rglob("*"):
        if entry.is_symlink() and not entry.resolve().is_relative_to(output.resolve()):
            raise ValueError("package contains an external symlink")
    run("/usr/bin/codesign", "--force", "--deep", "--sign", "-", "--timestamp=none", output)
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", f'-R=identifier "{BUNDLE}"', output)
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", '-R=identifier "org.siyuan.agenthub.ownervault"',
        resources / "agent-hub/owner-vault/AgentHubOwnerVault.app")
    print("Independent arm64 ad-hoc signed local candidate; not installed or notarized.")


if __name__ == "__main__":
    main()
