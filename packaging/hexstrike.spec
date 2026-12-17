# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for HexStrike AI Studio (Windows / macOS / Linux)."""

import os
import sys

# PyInstaller injects SPECPATH = directory containing this spec file.
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

block_cipher = None


def _data(src, dst):
    src = os.path.join(ROOT, src)
    assert os.path.exists(src), f"missing data file: {src}"
    return (src, dst)


datas = [
    _data("hexstrike_server.py", "."),
    _data("hexstrike_mcp.py", "."),
    _data("requirements.txt", "."),
    _data("requirements-gui.txt", "."),
    _data("README.md", "."),
    _data("LICENSE", "."),
    _data("hexstrike-ai-mcp.json", "."),
    _data(os.path.join("assets", "hexstrike-logo.png"), "assets"),
]

# Heavy optional analysis stacks are never imported at module level by the
# bundled app - exclude them explicitly to keep the installer small.
excludes = [
    "mitmproxy",
    "angr",
    "pwn",
    "z3",
    "unicorn",
    "claripy",
    "pyvex",
    "capstone",
    "angr",
    "tkinter.test",
    "pytest",
    "IPython",
]

a = Analysis(
    [os.path.join(ROOT, "hexstrike_gui.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    # hexstrike_server.py / hexstrike_mcp.py are shipped as data files and
    # executed at runtime via runpy (they are not imported statically), so the
    # entry-point analysis never sees their dependencies (venv, flask, aiohttp,
    # bs4, mcp, ...).  Force modulegraph to walk both scripts' import graphs.
    hiddenimports=["hexstrike_server", "hexstrike_mcp"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# --- Ship stdlib C extensions the *build host* treats as built-in ----------
# Debian/Ubuntu compile many stdlib extensions into the interpreter binary,
# so modulegraph never sees an extension file for them and skips bundling.
# The frozen app instead loads the bundled shared libpython, in which those
# modules are regular loadable extensions - copy them into the bundle
# explicitly so `import struct`, `import socket`, `import zlib`, ... work.
# On platforms where these are normal extension files (python.org builds,
# CI runners) modulegraph already collected them and the dedupe skips them.
import glob as _glob

_EXTRA_STDLIB_EXT = [
    # compiled explicitly for Debian-built hosts (built-in there, loadable
    # extension in the bundled shared libpython)
    "_struct",
    "_socket",
    "_pickle",
    "_datetime",
    "_random",
    "_heapq",
    "_bisect",
    "_csv",
    "_posixsubprocess",
    "select",
    "binascii",
    "grp",
    "fcntl",
    "zlib",
    "_stat",
    "_opcode",
    "_statistics",
    "math",
    "cmath",
    "array",
    "spwd",
    "syslog",
    "unicodedata",
    "_md5",
    "_sha1",
    "_sha256",
    "_sha512",
    "_blake2",
    "_sha3",
    # present as .so on some hosts only - glob+dedupe makes this a no-op
    # everywhere the file does not exist or was already collected
    "_uuid",
    "audioop",
    "_lsprof",
    "_curses_panel",
    "nis",
    "ossaudiodev",
    "_sqlite3",
    "_dbm",
    "_crypt",
    "_elementtree",
    "pyexpat",
]
_have_ext = {os.path.basename(dst) for _src, dst, _kind in a.binaries}
_dynload_dir = None
try:
    import sysconfig as _sysconfig

    _dynload_dir = _sysconfig.get_config_var("DESTSHARED")
except Exception:
    _dynload_dir = None
if not _dynload_dir or not os.path.isdir(_dynload_dir):
    _dynload_dir = "/usr/lib/python3.11/lib-dynload"
for _m in _EXTRA_STDLIB_EXT:
    for _f in sorted(_glob.glob(os.path.join(_dynload_dir, _m + ".*"))):
        if _f.endswith((".py", ".pyc")):
            continue
        _base = os.path.basename(_f)
        if _base in _have_ext:
            continue
        a.binaries.append(
            (os.path.join("python3.11", "lib-dynload", _base), _f, "BINARY")
        )
        _have_ext.add(_base)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HexStrikeAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_data(os.path.join("packaging", "hexstrike.ico"), ".")[0]
    if sys.platform == "win32" and os.path.exists(os.path.join(ROOT, "packaging", "hexstrike.ico"))
    else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="HexStrikeAI",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="HexStrike AI.app",
        icon=os.path.join(ROOT, "packaging", "hexstrike.icns")
        if os.path.exists(os.path.join(ROOT, "packaging", "hexstrike.icns"))
        else None,
        bundle_identifier="ae.overthetop.hexstrikeai.studio",
        info_plist={
            "CFBundleName": "HexStrike AI Studio",
            "CFBundleDisplayName": "HexStrike AI Studio",
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
        },
    )
