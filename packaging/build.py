#!/usr/bin/env python3
"""
Cross-platform build script for HexStrike AI Studio installers.

    python packaging/build.py            # build + platform installer

Produces:
  Windows : dist/installers/HexStrikeAI-Setup-<version>.exe  (Inno Setup)
            or dist/installers/HexStrikeAI-<version>-windows.zip (fallback)
  macOS   : dist/installers/HexStrikeAI-<version>-macos-<arch>.dmg
  Linux   : dist/installers/HexStrikeAI-<version>-linux-<arch>.tar.gz
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.0.0"
APP = "HexStrikeAI"
INSTALLERS = ROOT / "dist" / "installers"


def run(cmd: list[str], **kw) -> None:
    print(f"  $ {' '.join(str(c) for c in cmd)}")
    subprocess.run(cmd, check=True, **kw)


def ensure_deps() -> None:
    print("==> Ensuring build dependencies")
    run([
        sys.executable, "-m", "pip", "install", "-q",
        "-r", str(ROOT / "requirements-gui.txt"),
        "-r", str(ROOT / "packaging" / "build-requirements.txt"),
    ])


def make_icons() -> None:
    """Generate .ico (Windows) from the logo using Pillow."""
    logo = ROOT / "assets" / "hexstrike-logo.png"
    ico = ROOT / "packaging" / "hexstrike.ico"
    if not logo.exists() or ico.exists():
        return
    try:
        from PIL import Image

        img = Image.open(logo).convert("RGBA")
        sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        img.save(ico, format="ICO", sizes=sizes)
        print(f"==> Generated {ico}")
    except Exception as exc:  # icon is cosmetic - never fail the build
        print(f"==> WARNING: could not generate icon: {exc}")


def pyinstaller_build() -> None:
    print("==> Running PyInstaller")
    run([
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        str(ROOT / "packaging" / "hexstrike.spec"),
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build" / "pyi"),
    ], cwd=str(ROOT))


def smoke_test(binary: Path) -> None:
    print(f"==> Smoke testing {binary}")
    run([str(binary), "--selftest"])
    run([str(binary), "--version"])


def build_windows(binary_dir: Path) -> None:
    INSTALLERS.mkdir(parents=True, exist_ok=True)
    iscc_candidates = [
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
    ]
    iscc = next((c for c in iscc_candidates if os.path.exists(c)), None)
    if iscc:
        print("==> Building installer with Inno Setup")
        run([iscc, f"/DMyAppVersion={VERSION}",
             str(ROOT / "packaging" / "windows.iss")])
        produced = ROOT / "dist" / "installers" / f"{APP}-Setup-{VERSION}.exe"
        print(f"==> Installer: {produced}")
    else:
        print("==> Inno Setup not found - creating zip archive instead")
        shutil.make_archive(
            str(INSTALLERS / f"{APP}-{VERSION}-windows"),
            "zip", root_dir=binary_dir.parent, base_dir=binary_dir.name,
        )
        print(f"==> Archive: {INSTALLERS / (APP + '-' + VERSION + '-windows.zip')}")


def build_macos(app_bundle: Path) -> None:
    INSTALLERS.mkdir(parents=True, exist_ok=True)
    # Ad-hoc sign so macOS at least sees a valid signature bundle.
    try:
        run(["codesign", "--force", "--deep", "--sign", "-", str(app_bundle)])
    except Exception as exc:
        print(f"==> WARNING: codesign failed ({exc}) - continuing")

    arch = platform.machine().lower()
    out = INSTALLERS / f"{APP}-{VERSION}-macos-{arch}.dmg"
    if out.exists():
        out.unlink()
    print("==> Creating DMG")
    run([
        "hdiutil", "create", "-volname", "HexStrike AI Studio",
        "-srcfolder", str(app_bundle), "-ov", "-format", "UDZO", str(out),
    ])
    print(f"==> DMG: {out}")


def build_linux(binary_dir: Path) -> None:
    INSTALLERS.mkdir(parents=True, exist_ok=True)
    arch = platform.machine().lower()
    out = INSTALLERS / f"{APP}-{VERSION}-linux-{arch}"
    print("==> Creating tar.gz")
    shutil.make_archive(str(out), "gztar", root_dir=binary_dir.parent,
                        base_dir=binary_dir.name)
    print(f"==> Archive: {out}.tar.gz")


def main() -> int:
    os.chdir(ROOT)
    ensure_deps()
    make_icons()
    pyinstaller_build()

    if sys.platform == "win32":
        binary = ROOT / "dist" / APP / f"{APP}.exe"
        smoke_test(binary)
        build_windows(ROOT / "dist" / APP)
    elif sys.platform == "darwin":
        app = ROOT / "dist" / "HexStrike AI.app"
        binary = app / "Contents" / "MacOS" / APP
        smoke_test(binary)
        build_macos(app)
    else:
        binary = ROOT / "dist" / APP / APP
        smoke_test(binary)
        build_linux(ROOT / "dist" / APP)

    print("\n==> DONE. Artifacts in dist/installers/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
