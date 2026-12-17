#!/usr/bin/env python3
"""
HexStrike AI Studio - Graphical Desktop Interface for HexStrike AI.

A cross-platform (Windows / macOS / Linux) GUI that wraps the HexStrike AI
API server and MCP client so everything can be operated visually:

  * one-click Start / Stop / Restart of the API server (port 8888)
  * live dashboard (health, version, tool availability, uptime)
  * graphical scanner forms for 15+ security tools (nmap, nuclei, sqlmap...)
  * live log viewer
  * saved targets with one-click intelligence analysis
  * MCP setup helper (generates the config for Claude / Cursor / Copilot)
  * settings (port, theme, auto-start)

Run modes (the same executable / script does it all):
  hexstrike_gui.py                 -> launch the GUI
  hexstrike_gui.py --run-server    -> run the bundled API server (headless)
  hexstrike_gui.py --run-mcp       -> run the bundled MCP client (stdio)
  hexstrike_gui.py --selftest      -> headless sanity checks (CI friendly)
  hexstrike_gui.py --smoke-gui     -> create the window, then close it (CI)
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

APP_NAME = "HexStrike AI Studio"
APP_VERSION = "1.0.0"
DEFAULT_PORT = 8888

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover - optional, fallback is os.kill
    psutil = None  # type: ignore

try:
    import requests  # type: ignore
except Exception:  # pragma: no cover
    requests = None  # type: ignore

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> str:
    """Directory that holds bundled data files (server script, assets...)."""
    if is_frozen():
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def app_data_dir() -> str:
    """Per-user writable data directory (config, logs, targets)."""
    if os.name == "nt":
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
        path = os.path.join(base, "HexStrikeAI")
    elif sys.platform == "darwin":
        path = os.path.expanduser("~/Library/Application Support/HexStrikeAI")
    else:
        xdg = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
        path = os.path.join(xdg, "HexStrikeAI")
    os.makedirs(path, exist_ok=True)
    return path


def find_server_script() -> str:
    for candidate in (
        os.path.join(bundle_dir(), "hexstrike_server.py"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "hexstrike_server.py"),
    ):
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError("hexstrike_server.py not found next to the application")


def find_mcp_script() -> str:
    for candidate in (
        os.path.join(bundle_dir(), "hexstrike_mcp.py"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "hexstrike_mcp.py"),
    ):
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError("hexstrike_mcp.py not found next to the application")


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

class Config:
    DEFAULTS = {
        "port": DEFAULT_PORT,
        "theme": "dark",
        "auto_start": False,
        "stop_on_exit": True,
        "geometry": "1280x800",
        "targets": [],
    }

    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(app_data_dir(), "config.json")
        self.data = dict(self.DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                stored = json.load(fh)
            if isinstance(stored, dict):
                self.data.update({k: v for k, v in stored.items() if k in self.DEFAULTS})
        except Exception:
            pass

    def save(self) -> None:
        try:
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=2)
        except Exception:
            pass

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value


# ---------------------------------------------------------------------------
# API client
# ---------------------------------------------------------------------------

class ApiClient:
    def __init__(self, port: int):
        self.base = f"http://127.0.0.1:{port}"

    def health(self, timeout: float = 2.5):
        if requests is None:
            return {"error": "requests library not installed"}
        try:
            resp = requests.get(f"{self.base}/health", timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            return {"error": f"HTTP {resp.status_code}"}
        except Exception as exc:
            return {"error": str(exc)}

    def post(self, endpoint: str, data: dict, timeout: float = 420):
        if requests is None:
            return {"error": "requests library not installed", "success": False}
        try:
            resp = requests.post(f"{self.base}{endpoint}", json=data, timeout=timeout)
            try:
                payload = resp.json()
            except Exception:
                payload = {"raw": resp.text[:4000]}
            if isinstance(payload, dict):
                payload.setdefault("http_status", resp.status_code)
            if resp.status_code >= 400 and isinstance(payload, dict) and "error" not in payload:
                payload["error"] = f"HTTP {resp.status_code}"
            return payload
        except Exception as exc:
            return {"error": f"Request failed: {exc}", "success": False}


# ---------------------------------------------------------------------------
# Tool definitions (map GUI forms -> server endpoints)
# ---------------------------------------------------------------------------
# field tuple: (key, label, kind, required, default)
#   kind: "entry" | "dropdown" | "checkbox"
#   dropdown: default is a list of choices (first item pre-selected)

TOOL_GROUPS: list[tuple[str, list[dict]]] = [
    ("🔍 Recon & Discovery", [
        {
            "id": "nmap", "label": "Nmap Scan", "bin": "nmap",
            "endpoint": "/api/tools/nmap",
            "hint": "Port scan & service detection",
            "fields": [
                ("target", "Target (IP / hostname)", "entry", True, ""),
                ("scan_type", "Scan type", "dropdown", False, ["-sCV", "-sV", "-sS", "-sT", "-sn", "-A", "-sU"]),
                ("ports", "Ports (e.g. 80,443,22)", "entry", False, ""),
                ("additional_args", "Extra arguments", "entry", False, "-T4 -Pn"),
            ],
        },
        {
            "id": "subfinder", "label": "Subfinder (subdomains)", "bin": "subfinder",
            "endpoint": "/api/tools/subfinder",
            "hint": "Passive subdomain enumeration",
            "fields": [
                ("domain", "Domain", "entry", True, ""),
                ("all_sources", "Query all sources", "checkbox", False, False),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "amass", "label": "Amass (subdomains)", "bin": "amass",
            "endpoint": "/api/tools/amass",
            "hint": "Attack-surface mapping",
            "fields": [
                ("domain", "Domain", "entry", True, ""),
                ("mode", "Mode", "dropdown", False, ["enum", "intel", "viz"]),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "httpx", "label": "Httpx (HTTP probe)", "bin": "httpx",
            "endpoint": "/api/tools/httpx",
            "hint": "Fast HTTP probing & tech detection",
            "fields": [
                ("target", "Target (file or URL)", "entry", True, ""),
                ("tech_detect", "Technology detection", "checkbox", False, True),
                ("status_code", "Show status codes", "checkbox", False, True),
                ("threads", "Threads", "entry", False, "50"),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "dnsenum", "label": "DNSenum (DNS)", "bin": "dnsenum",
            "endpoint": "/api/tools/dnsenum",
            "hint": "DNS enumeration & zone transfers",
            "fields": [
                ("domain", "Domain", "entry", True, ""),
                ("dns_server", "DNS server", "entry", False, ""),
                ("wordlist", "Wordlist (optional)", "entry", False, ""),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "fierce", "label": "Fierce (DNS)", "bin": "fierce",
            "endpoint": "/api/tools/fierce",
            "hint": "DNS reconnaissance",
            "fields": [
                ("domain", "Domain", "entry", True, ""),
                ("dns_server", "DNS server", "entry", False, ""),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
    ]),
    ("🌐 Web Scanners", [
        {
            "id": "nuclei", "label": "Nuclei (vulns)", "bin": "nuclei",
            "endpoint": "/api/tools/nuclei",
            "hint": "Template-based vulnerability scanner",
            "fields": [
                ("target", "Target URL", "entry", True, ""),
                ("severity", "Severity filter", "dropdown", False, ["", "info", "low", "medium", "high", "critical"]),
                ("tags", "Tags (e.g. cve,wordpress)", "entry", False, ""),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "gobuster", "label": "Gobuster (dirs)", "bin": "gobuster",
            "endpoint": "/api/tools/gobuster",
            "hint": "Directory / DNS / vhost brute-force",
            "fields": [
                ("url", "URL", "entry", True, ""),
                ("mode", "Mode", "dropdown", False, ["dir", "dns", "fuzz", "vhost"]),
                ("wordlist", "Wordlist", "entry", False, "/usr/share/wordlists/dirb/common.txt"),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "ffuf", "label": "FFuf (fuzzing)", "bin": "ffuf",
            "endpoint": "/api/tools/ffuf",
            "hint": "Fast web fuzzer",
            "fields": [
                ("url", "URL", "entry", True, ""),
                ("mode", "Mode", "dropdown", False, ["directory", "vhost", "parameter"]),
                ("wordlist", "Wordlist", "entry", False, "/usr/share/wordlists/dirb/common.txt"),
                ("match_codes", "Match codes", "entry", False, "200,204,301,302,307,401,403"),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "dirsearch", "label": "Dirsearch (dirs)", "bin": "dirsearch",
            "endpoint": "/api/tools/dirsearch",
            "hint": "Advanced directory discovery",
            "fields": [
                ("url", "URL", "entry", True, ""),
                ("extensions", "Extensions", "entry", False, "php,html,js,txt,xml,json"),
                ("threads", "Threads", "entry", False, "30"),
                ("recursive", "Recursive", "checkbox", False, False),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "dirb", "label": "Dirb (dirs)", "bin": "dirb",
            "endpoint": "/api/tools/dirb",
            "hint": "Classic directory brute-forcer",
            "fields": [
                ("url", "URL", "entry", True, ""),
                ("wordlist", "Wordlist", "entry", False, "/usr/share/wordlists/dirb/common.txt"),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "nikto", "label": "Nikto (web server)", "bin": "nikto",
            "endpoint": "/api/tools/nikto",
            "hint": "Web server misconfiguration scanner",
            "fields": [
                ("target", "Target", "entry", True, ""),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "sqlmap", "label": "SQLmap (SQLi)", "bin": "sqlmap",
            "endpoint": "/api/tools/sqlmap",
            "hint": "Automatic SQL injection detection",
            "fields": [
                ("url", "URL (with param)", "entry", True, ""),
                ("data", "POST data (optional)", "entry", False, ""),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "wpscan", "label": "WPScan (WordPress)", "bin": "wpscan",
            "endpoint": "/api/tools/wpscan",
            "hint": "WordPress vulnerability scanner",
            "fields": [
                ("url", "URL", "entry", True, ""),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
        {
            "id": "dalfox", "label": "Dalfox (XSS)", "bin": "dalfox",
            "endpoint": "/api/tools/dalfox",
            "hint": "Blind XSS scanner",
            "fields": [
                ("url", "URL", "entry", True, ""),
                ("blind", "Blind mode", "checkbox", False, False),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
    ]),
    ("🔐 Password Attacks", [
        {
            "id": "hydra", "label": "Hydra (login brute)", "bin": "hydra",
            "endpoint": "/api/tools/hydra",
            "hint": "Login brute-force against many services",
            "fields": [
                ("target", "Target (host/IP)", "entry", True, ""),
                ("service", "Service", "dropdown", True, ["ssh", "ftp", "http-get", "https-get", "mysql", "rdp", "vnc", "smtp", "pop3", "imap", "smb"]),
                ("username", "Username", "entry", False, ""),
                ("password", "Password", "entry", False, ""),
                ("additional_args", "Extra arguments", "entry", False, ""),
            ],
        },
    ]),
    ("🧠 Intelligence", [
        {
            "id": "analyze", "label": "Analyze Target", "bin": None,
            "endpoint": "/api/intelligence/analyze-target",
            "hint": "AI target profiling (attack surface, risk, IPs)",
            "fields": [
                ("target", "Target", "entry", True, ""),
                ("analysis_type", "Analysis", "dropdown", False, ["comprehensive", "quick", "passive"]),
            ],
        },
    ]),
    ("⚙️ Utility", [
        {
            "id": "command", "label": "Custom Command", "bin": None,
            "endpoint": "/api/command",
            "hint": "Run any shell command on the server host",
            "warning": "Runs arbitrary commands on THIS machine. Only use on targets you are authorized to test.",
            "fields": [
                ("command", "Command", "entry", True, ""),
                ("use_cache", "Use result cache", "checkbox", False, True),
            ],
        },
    ]),
]


def all_tool_specs() -> list[dict]:
    specs = []
    for _group, tools in TOOL_GROUPS:
        specs.extend(tools)
    return specs


# ---------------------------------------------------------------------------
# MCP config generation
# ---------------------------------------------------------------------------

def build_mcp_config(port: int) -> dict:
    """MCP client config for Claude Desktop / Cursor / VS Code Copilot."""
    if is_frozen():
        exe = os.path.abspath(sys.executable)
        command, args = exe, [exe, "--run-mcp", "--server", f"http://localhost:{port}"]
    else:
        script = os.path.abspath(find_mcp_script())
        command, args = sys.executable, [script, "--server", f"http://localhost:{port}"]
    return {
        "mcpServers": {
            "hexstrike-ai": {
                "command": command,
                "args": args,
                "description": "HexStrike AI - AI-Powered Cybersecurity Automation Platform",
                "timeout": 300,
                "alwaysAllow": [],
            }
        }
    }


# ---------------------------------------------------------------------------
# Server process management
# ---------------------------------------------------------------------------

class ServerManager:
    """Starts/stops the HexStrike API server as a child process."""

    def __init__(self, port: int, log_queue: "queue.Queue[str]"):
        self.port = port
        self.log_queue = log_queue
        self.proc: subprocess.Popen | None = None
        self.managed = False
        self.log_path = os.path.join(app_data_dir(), "hexstrike.log")
        self._tail_stop = threading.Event()
        self._tail_thread: threading.Thread | None = None

    # -- log tailing -------------------------------------------------------
    def _rotate_log(self) -> None:
        try:
            if os.path.exists(self.log_path):
                os.replace(self.log_path, self.log_path + ".old")
        except Exception:
            pass

    def _tail_log(self) -> None:
        """Tail the server log file (server writes it via logging.FileHandler)."""
        deadline = time.time() + 8.0  # wait for the file to appear
        while not self._tail_stop.is_set() and time.time() < deadline:
            if os.path.exists(self.log_path):
                break
            self._tail_stop.wait(0.3)
        offset = 0
        while not self._tail_stop.is_set():
            try:
                if not os.path.exists(self.log_path):
                    self._tail_stop.wait(0.5)
                    continue
                with open(self.log_path, "r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(offset)
                    chunk = fh.read()
                    offset = fh.tell()
                for line in chunk.splitlines():
                    line = strip_ansi(line).rstrip()
                    if line:
                        self.log_queue.put(line)
            except Exception:
                pass
            self._tail_stop.wait(0.35)

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        if self.proc and self.proc.poll() is None:
            return
        self._rotate_log()
        if is_frozen():
            cmd = [sys.executable, "--run-server", "--port", str(self.port)]
        else:
            cmd = [sys.executable, find_server_script(), "--port", str(self.port)]
        env = os.environ.copy()
        env["HEXSTRIKE_HOST"] = "127.0.0.1"
        env["HEXSTRIKE_PORT"] = str(self.port)
        env["PYTHONUNBUFFERED"] = "1"
        kwargs: dict = dict(
            cwd=app_data_dir(),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
                subprocess, "CREATE_NO_WINDOW", 0
            )
        else:
            kwargs["start_new_session"] = True
        self.log_queue.put(f"[studio] Starting server on 127.0.0.1:{self.port} ...")
        self.proc = subprocess.Popen(cmd, **kwargs)
        self.managed = True
        self._tail_stop.clear()
        self._tail_thread = threading.Thread(target=self._tail_log, daemon=True)
        self._tail_thread.start()

    def is_running(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def stop(self) -> None:
        self._tail_stop.set()
        if not self.is_running():
            self.managed = False
            return
        pid = self.proc.pid
        self.log_queue.put(f"[studio] Stopping server (pid {pid}) ...")
        try:
            if psutil is not None:
                parent = psutil.Process(pid)
                children = parent.children(recursive=True)
                for p in children + [parent]:
                    try:
                        p.terminate()
                    except Exception:
                        pass
                gone, alive = psutil.wait_procs(children + [parent], timeout=6)
                for p in alive:
                    try:
                        p.kill()
                    except Exception:
                        pass
            else:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=6)
                except Exception:
                    self.proc.kill()
        except Exception as exc:
            self.log_queue.put(f"[studio] Stop error: {exc}")
        self.proc = None
        self.managed = False
        self.log_queue.put("[studio] Server stopped.")


# ---------------------------------------------------------------------------
# Run modes: server / mcp (headless)
# ---------------------------------------------------------------------------

def _ensure_std_streams() -> None:
    """Windowed builds (console=False) launched without redirected handles
    (e.g. Windows ``Start-Process``) get ``sys.stdout``/``sys.stderr`` as
    ``None``; every ``print()`` in the server would then crash the process
    before it ever binds the port.  Point them at the null device instead."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            try:
                setattr(
                    sys, name,
                    open(os.devnull, "w", encoding="utf-8", errors="replace"),
                )
            except Exception:
                pass
        else:
            # Windows locale codecs (cp1252) choke on the emoji the server logs
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def run_server_mode() -> int:
    """Exec the bundled API server in this process (used by --run-server)."""
    script = find_server_script()
    sys.argv = [script] + [a for a in sys.argv[1:] if a != "--run-server"]
    import runpy

    _ensure_std_streams()
    try:
        sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    except Exception:
        pass
    runpy.run_path(script, run_name="__main__")
    return 0


def run_mcp_mode() -> int:
    """Exec the bundled MCP client in this process (used by --run-mcp)."""
    script = find_mcp_script()
    sys.argv = [script] + [a for a in sys.argv[1:] if a != "--run-mcp"]
    import runpy

    _ensure_std_streams()
    runpy.run_path(script, run_name="__main__")
    return 0


# ---------------------------------------------------------------------------
# Headless self-test (used by CI and by end users for troubleshooting)
# ---------------------------------------------------------------------------

def selftest() -> int:
    failures = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        status = "PASS" if ok else "FAIL"
        if not ok:
            failures += 1
        print(f"[{status}] {name}" + (f" - {detail}" if detail and not ok else ""))

    print(f"{APP_NAME} v{APP_VERSION} self-test")
    print(f"  python : {sys.version.split()[0]}")
    print(f"  frozen : {is_frozen()}")
    print(f"  data   : {app_data_dir()}")

    try:
        srv = find_server_script()
        check("server script found", os.path.isfile(srv), srv)
    except Exception as exc:
        check("server script found", False, str(exc))
        srv = ""

    try:
        mcp = find_mcp_script()
        check("mcp script found", os.path.isfile(mcp), mcp)
    except Exception as exc:
        check("mcp script found", False, str(exc))

    check("strip_ansi", strip_ansi("\x1b[31mred\x1b[0m") == "red")
    check("requests available", requests is not None)
    check("psutil available", psutil is not None)

    # tool spec sanity
    ids = [t["id"] for t in all_tool_specs()]
    check("tool ids unique", len(ids) == len(set(ids)), str(ids))
    bad = [t["id"] for t in all_tool_specs() if not t["endpoint"].startswith("/api/")]
    check("tool endpoints valid", not bad, str(bad))
    for t in all_tool_specs():
        keys = [f[0] for f in t["fields"]]
        if len(keys) != len(set(keys)):
            check(f"tool {t['id']} field keys", False, "duplicate field keys")
            break
    else:
        check("tool field keys unique", True)

    # config roundtrip
    try:
        cfg_path = os.path.join(app_data_dir(), "selftest_config.json")
        c1 = Config(cfg_path)
        c1["port"] = 9999
        c1.save()
        c2 = Config(cfg_path)
        check("config roundtrip", c2["port"] == 9999)
        os.remove(cfg_path)
    except Exception as exc:
        check("config roundtrip", False, str(exc))

    # mcp config generation
    try:
        cfg = build_mcp_config(DEFAULT_PORT)
        text = json.dumps(cfg)
        check("mcp config json", "hexstrike-ai" in text and "--run-mcp" in text or "hexstrike_mcp.py" in text)
    except Exception as exc:
        check("mcp config json", False, str(exc))

    # api client error path (nothing listening -> clean error dict)
    api = ApiClient(1)  # port 1: guaranteed closed
    result = api.health(timeout=0.5)
    check("api client error path", isinstance(result, dict) and "error" in result, str(result))

    # optional: live server check
    live = ApiClient(DEFAULT_PORT).health(timeout=1.0)
    if isinstance(live, dict) and live.get("status"):
        check("live server health", True, f"version={live.get('version')}")
    else:
        print("[INFO] no live server on port", DEFAULT_PORT, "- skipping live check")

    print("-" * 48)
    if failures:
        print(f"RESULT: {failures} check(s) FAILED")
        return 1
    print("RESULT: all checks passed")
    return 0


# ---------------------------------------------------------------------------
# GUI (requires tkinter + customtkinter - imported lazily)
# ---------------------------------------------------------------------------

def run_gui(smoke: bool = False) -> int:
    try:
        import customtkinter as ctk  # type: ignore
        from tkinter import messagebox  # type: ignore
    except ImportError as exc:
        print(
            "GUI dependencies missing (%s).\n"
            "Install them with:\n"
            "    python -m pip install -r requirements-gui.txt" % exc,
            file=sys.stderr,
        )
        return 2

    try:
        from PIL import Image  # type: ignore
    except ImportError:
        Image = None  # type: ignore

    ACCENT = "#e53935"        # blood red
    ACCENT_HOVER = "#b71c1c"
    OK_GREEN = "#43a047"
    WARN_AMBER = "#fb8c00"
    MUTED = "#9e9e9e"

    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")

    cfg = Config()
    api = ApiClient(cfg["port"])
    log_queue: "queue.Queue[str]" = queue.Queue()
    event_queue: "queue.Queue[tuple]" = queue.Queue()
    server = ServerManager(cfg["port"], log_queue)

    class HexStrikeApp(ctk.CTk):
        def __init__(self):
            super().__init__()
            self.title(f"{APP_NAME} v{APP_VERSION}")
            try:
                self.geometry(cfg["geometry"])
            except Exception:
                self.geometry("1280x800")
            self.minsize(1080, 680)
            self.protocol("WM_DELETE_WINDOW", self.on_close)

            # window icon (best effort)
            logo_path = os.path.join(bundle_dir(), "assets", "hexstrike-logo.png")
            if Image is not None and os.path.isfile(logo_path):
                try:
                    from PIL import ImageTk  # type: ignore

                    img = Image.open(logo_path).resize((64, 64))
                    self._icon = ImageTk.PhotoImage(img)
                    self.iconphoto(True, self._icon)
                except Exception:
                    pass

            self.state_ = "stopped"          # stopped | starting | running | external
            self.current_page = None
            self.pages: dict[str, object] = {}
            self.active_tool = None
            self.tool_running = False
            self.log_lines = 0
            self.last_tools_sig = None
            self._closing = False

            self._build_sidebar()
            self._build_topbar()
            self._build_pages()
            self.show_page("dashboard")

            # background workers
            self.after(150, self._drain_queues)
            threading.Thread(target=self._health_loop, daemon=True).start()

            if cfg["auto_start"]:
                self.after(400, self.start_server)

        # ---------------- layout ----------------
        def _build_sidebar(self):
            self.sidebar = ctk.CTkFrame(self, width=232, corner_radius=0, fg_color="#141414")
            self.sidebar.pack(side="left", fill="y")
            self.sidebar.pack_propagate(False)

            logo_path = os.path.join(bundle_dir(), "assets", "hexstrike-logo.png")
            if Image is not None and os.path.isfile(logo_path):
                try:
                    img = Image.open(logo_path).resize((56, 56))
                    self._logo_img = ctk.CTkImage(
                        light_image=img, dark_image=img, size=(56, 56)
                    )
                    ctk.CTkLabel(self.sidebar, text="", image=self._logo_img).pack(pady=(18, 2))
                except Exception:
                    pass
            ctk.CTkLabel(
                self.sidebar, text="HEXSTRIKE AI",
                font=ctk.CTkFont(size=19, weight="bold"),
            ).pack(pady=(4, 0))
            ctk.CTkLabel(
                self.sidebar, text="S T U D I O",
                font=ctk.CTkFont(size=12), text_color=MUTED,
            ).pack(pady=(0, 14))

            self.nav_buttons: dict[str, object] = {}
            nav = [
                ("dashboard", "🏠  Dashboard"),
                ("scanner", "🛠️  Scanner"),
                ("logs", "📜  Live Logs"),
                ("targets", "🎯  Targets"),
                ("mcp", "🤖  MCP Setup"),
                ("settings", "⚙️  Settings"),
            ]
            for key, label in nav:
                btn = ctk.CTkButton(
                    self.sidebar, text=label, anchor="w", height=40,
                    corner_radius=8, fg_color="transparent",
                    text_color="#d0d0d0",
                    font=ctk.CTkFont(size=14),
                    command=lambda k=key: self.show_page(k),
                )
                btn.pack(fill="x", padx=12, pady=3)
                self.nav_buttons[key] = btn

            # status pill + start/stop
            self.status_label = ctk.CTkLabel(
                self.sidebar, text="● STOPPED", font=ctk.CTkFont(size=13, weight="bold"),
                text_color="#ef5350",
            )
            self.status_label.pack(pady=(18, 4))
            self.port_label = ctk.CTkLabel(
                self.sidebar, text=f"127.0.0.1:{cfg['port']}",
                font=ctk.CTkFont(size=11), text_color=MUTED,
            )
            self.port_label.pack()
            self.startstop_btn = ctk.CTkButton(
                self.sidebar, text="▶  Start Server", height=34, corner_radius=8,
                fg_color=OK_GREEN, hover_color="#2e7d32",
                font=ctk.CTkFont(size=13, weight="bold"),
                command=self.toggle_server,
            )
            self.startstop_btn.pack(fill="x", padx=12, pady=(10, 16))

        def _build_topbar(self):
            self.main = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
            self.main.pack(side="right", fill="both", expand=True)

            self.topbar = ctk.CTkFrame(self.main, height=44, corner_radius=0, fg_color="#1b1b1b")
            self.topbar.pack(fill="x")
            self.topbar.pack_propagate(False)
            self.top_status = ctk.CTkLabel(
                self.topbar, text="Server offline - press ▶ Start Server",
                font=ctk.CTkFont(size=13), text_color=MUTED, anchor="w",
            )
            self.top_status.pack(side="left", padx=16)
            self.tools_status_lbl = ctk.CTkLabel(
                self.topbar, text="", font=ctk.CTkFont(size=13), anchor="e",
            )
            self.tools_status_lbl.pack(side="right", padx=16)

            self.content = ctk.CTkFrame(self.main, corner_radius=0, fg_color="transparent")
            self.content.pack(fill="both", expand=True)

        def show_page(self, key: str):
            for k, frame in self.pages.items():
                frame.pack_forget()
            page = self.pages[key]
            page.pack(fill="both", expand=True)
            # nav highlight
            for k, btn in self.nav_buttons.items():
                if k == key:
                    btn.configure(fg_color=ACCENT, text_color="#ffffff")
                else:
                    btn.configure(fg_color="transparent", text_color="#d0d0d0")
            self.current_page = key
            if key == "mcp":
                self.refresh_mcp_page()

        # ---------------- pages ----------------
        def _build_pages(self):
            self.pages["dashboard"] = self._page_dashboard()
            self.pages["scanner"] = self._page_scanner()
            self.pages["logs"] = self._page_logs()
            self.pages["targets"] = self._page_targets()
            self.pages["mcp"] = self._page_mcp()
            self.pages["settings"] = self._page_settings()

        # ---- Dashboard ----
        def _page_dashboard(self):
            page = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
            header = ctk.CTkLabel(
                page, text="Dashboard", font=ctk.CTkFont(size=24, weight="bold")
            )
            header.pack(anchor="w", padx=24, pady=(20, 12))

            cards = ctk.CTkFrame(page, fg_color="transparent")
            cards.pack(fill="x", padx=24)
            self.card_vars = {}
            for key, title in [
                ("status", "SERVER STATUS"),
                ("version", "API VERSION"),
                ("tools", "TOOLS AVAILABLE"),
                ("uptime", "UPTIME"),
            ]:
                card = ctk.CTkFrame(cards, corner_radius=12, fg_color="#1f1f1f")
                card.pack(side="left", expand=True, fill="both", padx=(0, 12))
                ctk.CTkLabel(
                    card, text=title, font=ctk.CTkFont(size=11),
                    text_color=MUTED,
                ).pack(anchor="w", padx=16, pady=(14, 2))
                val = ctk.CTkLabel(
                    card, text="—", font=ctk.CTkFont(size=22, weight="bold"),
                )
                val.pack(anchor="w", padx=16, pady=(0, 14))
                self.card_vars[key] = val

            # quick actions
            actions = ctk.CTkFrame(page, fg_color="transparent")
            actions.pack(fill="x", padx=24, pady=(18, 6))
            ctk.CTkLabel(
                actions, text="Quick actions", font=ctk.CTkFont(size=16, weight="bold")
            ).pack(anchor="w")
            row = ctk.CTkFrame(actions, fg_color="transparent")
            row.pack(fill="x", pady=8)
            ctk.CTkButton(
                row, text="▶ Start", fg_color=OK_GREEN, hover_color="#2e7d32",
                command=self.start_server,
            ).pack(side="left", padx=(0, 8))
            ctk.CTkButton(
                row, text="⏹ Stop", fg_color="#7f0000", hover_color=ACCENT_HOVER,
                command=self.stop_server,
            ).pack(side="left", padx=8)
            ctk.CTkButton(
                row, text="🔄 Restart", fg_color="#1565c0", hover_color="#0d47a1",
                command=self.restart_server,
            ).pack(side="left", padx=8)
            ctk.CTkButton(
                row, text="🌐 Open /health", fg_color="#455a64", hover_color="#37474f",
                command=self.open_health,
            ).pack(side="left", padx=8)
            ctk.CTkButton(
                row, text="🤖 MCP Setup", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                command=lambda: self.show_page("mcp"),
            ).pack(side="left", padx=8)

            # tool availability
            tools_frame = ctk.CTkFrame(page, corner_radius=12, fg_color="#1f1f1f")
            tools_frame.pack(fill="both", expand=True, padx=24, pady=(14, 24))
            self.tools_header = ctk.CTkLabel(
                tools_frame, text="Security tool availability",
                font=ctk.CTkFont(size=15, weight="bold"),
            )
            self.tools_header.pack(anchor="w", padx=16, pady=(14, 6))
            self.tools_scroll = ctk.CTkScrollableFrame(
                tools_frame, fg_color="transparent", height=240
            )
            self.tools_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 14))
            ctk.CTkLabel(
                self.tools_scroll,
                text="Start the server to detect installed tools.",
                text_color=MUTED, font=ctk.CTkFont(size=13),
            ).pack(anchor="w", padx=8, pady=6)
            return page

        # ---- Scanner ----
        def _page_scanner(self):
            page = ctk.CTkFrame(self.content, fg_color="transparent")

            left = ctk.CTkFrame(page, width=268, corner_radius=0, fg_color="#171717")
            left.pack(side="left", fill="y")
            left.pack_propagate(False)
            ctk.CTkLabel(
                left, text="TOOLS", font=ctk.CTkFont(size=13, weight="bold"),
                text_color=MUTED,
            ).pack(anchor="w", padx=14, pady=(16, 6))
            scroll = ctk.CTkScrollableFrame(left, fg_color="transparent")
            scroll.pack(fill="both", expand=True, padx=6, pady=(0, 10))
            self.tool_buttons: dict[str, object] = {}
            for group_name, tools in TOOL_GROUPS:
                ctk.CTkLabel(
                    scroll, text=group_name, font=ctk.CTkFont(size=12, weight="bold"),
                    text_color="#bdbdbd",
                ).pack(anchor="w", padx=8, pady=(10, 2))
                for spec in tools:
                    btn = ctk.CTkButton(
                        scroll, text=spec["label"], anchor="w", height=30,
                        corner_radius=6, fg_color="transparent",
                        text_color="#d0d0d0", hover_color="#2a2a2a",
                        font=ctk.CTkFont(size=13),
                        command=lambda s=spec: self.select_tool(s),
                    )
                    btn.pack(fill="x", padx=4, pady=1)
                    self.tool_buttons[spec["id"]] = btn

            right = ctk.CTkFrame(page, fg_color="transparent")
            right.pack(side="left", fill="both", expand=True)

            self.tool_title = ctk.CTkLabel(
                right, text="Select a tool from the left",
                font=ctk.CTkFont(size=20, weight="bold"),
            )
            self.tool_title.pack(anchor="w", padx=20, pady=(18, 0))
            self.tool_hint = ctk.CTkLabel(
                right, text="", text_color=MUTED, font=ctk.CTkFont(size=13),
            )
            self.tool_hint.pack(anchor="w", padx=20)

            self.form_frame = ctk.CTkScrollableFrame(
                right, fg_color="transparent", height=170
            )
            self.form_frame.pack(fill="x", padx=16, pady=(10, 4))

            btn_row = ctk.CTkFrame(right, fg_color="transparent")
            btn_row.pack(fill="x", padx=20, pady=(2, 8))
            self.run_btn = ctk.CTkButton(
                btn_row, text="▶  Run", width=150, height=38,
                fg_color=ACCENT, hover_color=ACCENT_HOVER,
                font=ctk.CTkFont(size=14, weight="bold"),
                command=self.run_tool,
            )
            self.run_btn.pack(side="left")
            self.save_target_btn = ctk.CTkButton(
                btn_row, text="＋ Save target", width=140, height=38,
                fg_color="#455a64", hover_color="#37474f",
                command=self.save_current_target,
            )
            self.save_target_btn.pack(side="left", padx=10)
            self.tool_running_lbl = ctk.CTkLabel(
                btn_row, text="", text_color=WARN_AMBER,
                font=ctk.CTkFont(size=13, weight="bold"),
            )
            self.tool_running_lbl.pack(side="left", padx=10)

            self.result_box = ctk.CTkTextbox(
                right, font=ctk.CTkFont(family="Consolas", size=13),
                wrap="none",
            )
            self.result_box.pack(fill="both", expand=True, padx=16, pady=(4, 16))
            self.result_box.insert("end", "Results will appear here...\n")
            self.result_box.configure(state="disabled")
            return page

        def select_tool(self, spec: dict):
            self.active_tool = spec
            for tid, btn in self.tool_buttons.items():
                if tid == spec["id"]:
                    btn.configure(fg_color=ACCENT, text_color="#ffffff")
                else:
                    btn.configure(fg_color="transparent", text_color="#d0d0d0")
            self.tool_title.configure(text=spec["label"])
            self.tool_hint.configure(text=spec.get("hint", ""))
            # build form
            for child in self.form_frame.winfo_children():
                child.destroy()
            self.field_widgets: dict[str, object] = {}
            for key, label, kind, required, default in spec["fields"]:
                row = ctk.CTkFrame(self.form_frame, fg_color="transparent")
                row.pack(fill="x", pady=4)
                text = label + ("  *" if required else "")
                if kind == "checkbox":
                    var = ctk.BooleanVar(value=bool(default))
                    cb = ctk.CTkCheckBox(row, text=text, variable=var)
                    cb.pack(anchor="w")
                    self.field_widgets[key] = ("checkbox", var)
                else:
                    ctk.CTkLabel(
                        row, text=text, font=ctk.CTkFont(size=12),
                        text_color=MUTED, width=210, anchor="w",
                    ).pack(side="left")
                    if kind == "dropdown":
                        widget = ctk.CTkOptionMenu(
                            row, values=[str(v) for v in default],
                            width=260, dynamic_resizing=False,
                        )
                        widget.set(str(default[0]))
                    else:
                        widget = ctk.CTkEntry(
                            row, width=430,
                            placeholder_text=str(default) if default else "",
                        )
                        if default and not isinstance(default, list):
                            widget.insert(0, str(default))
                    widget.pack(side="left", fill="x", expand=True)
                    self.field_widgets[key] = (kind, widget)
            if spec.get("warning"):
                ctk.CTkLabel(
                    self.form_frame, text="⚠ " + spec["warning"],
                    text_color=WARN_AMBER, font=ctk.CTkFont(size=12),
                    wraplength=640, justify="left",
                ).pack(anchor="w", pady=(8, 0))
            self._set_result(f"{spec['label']} ready. Fill the form and press Run.\n", readonly=True)

        # ---- Logs ----
        def _page_logs(self):
            page = ctk.CTkFrame(self.content, fg_color="transparent")
            bar = ctk.CTkFrame(page, fg_color="transparent")
            bar.pack(fill="x", padx=16, pady=(14, 6))
            ctk.CTkLabel(
                bar, text="Live server logs",
                font=ctk.CTkFont(size=20, weight="bold"),
            ).pack(side="left")
            ctk.CTkButton(
                bar, text="🧹 Clear", width=90, fg_color="#455a64",
                hover_color="#37474f", command=self.clear_logs,
            ).pack(side="right", padx=6)
            ctk.CTkButton(
                bar, text="💾 Save", width=90, fg_color="#455a64",
                hover_color="#37474f", command=self.save_logs,
            ).pack(side="right", padx=6)
            self.autoscroll_var = ctk.BooleanVar(value=True)
            ctk.CTkCheckBox(
                bar, text="Auto-scroll", variable=self.autoscroll_var,
            ).pack(side="right", padx=10)

            self.log_box = ctk.CTkTextbox(
                page, font=ctk.CTkFont(family="Consolas", size=12), wrap="none",
            )
            self.log_box.pack(fill="both", expand=True, padx=16, pady=(4, 16))
            self.log_box.insert("end", "Logs appear here once the server starts.\n")
            self.log_box.configure(state="disabled")
            return page

        # ---- Targets ----
        def _page_targets(self):
            page = ctk.CTkFrame(self.content, fg_color="transparent")
            bar = ctk.CTkFrame(page, fg_color="transparent")
            bar.pack(fill="x", padx=16, pady=(14, 6))
            ctk.CTkLabel(
                bar, text="Saved targets",
                font=ctk.CTkFont(size=20, weight="bold"),
            ).pack(side="left")
            self.target_entry = ctk.CTkEntry(
                bar, width=320, placeholder_text="example.com or 192.168.1.1"
            )
            self.target_entry.pack(side="right", padx=6)
            ctk.CTkButton(
                bar, text="＋ Add", width=80, fg_color=OK_GREEN, hover_color="#2e7d32",
                command=self.add_target,
            ).pack(side="right")
            ctk.CTkButton(
                bar, text="🧠 Analyze", width=110, fg_color=ACCENT,
                hover_color=ACCENT_HOVER, command=self.analyze_selected_target,
            ).pack(side="right", padx=6)
            ctk.CTkButton(
                bar, text="🗑 Remove", width=90, fg_color="#7f0000",
                hover_color=ACCENT_HOVER, command=self.remove_target,
            ).pack(side="right", padx=6)

            body = ctk.CTkFrame(page, fg_color="transparent")
            body.pack(fill="both", expand=True, padx=16, pady=(4, 16))
            self.target_list = ctk.CTkTextbox(
                body, width=320, font=ctk.CTkFont(family="Consolas", size=13)
            )
            self.target_list.pack(side="left", fill="both", expand=False)
            self.target_list.bind("<Button-1>", lambda e: None)
            self.target_result = ctk.CTkTextbox(
                body, font=ctk.CTkFont(family="Consolas", size=13)
            )
            self.target_result.pack(side="left", fill="both", expand=True, padx=(10, 0))
            self._refresh_target_list()
            self._set_text(self.target_result,
                           "Select/click a target above and press Analyze.\n")
            return page

        # ---- MCP ----
        def _page_mcp(self):
            page = ctk.CTkFrame(self.content, fg_color="transparent")
            ctk.CTkLabel(
                page, text="AI Client (MCP) Setup",
                font=ctk.CTkFont(size=24, weight="bold"),
            ).pack(anchor="w", padx=24, pady=(20, 4))
            ctk.CTkLabel(
                page,
                text="Connect Claude Desktop, Cursor, VS Code Copilot or any MCP client "
                     "to HexStrike. Copy the config below into your client's MCP settings.",
                text_color=MUTED, font=ctk.CTkFont(size=13), wraplength=880, justify="left",
            ).pack(anchor="w", padx=24, pady=(0, 10))

            steps = (
                "1.  Start the server (▶ Start Server on the left).\n"
                "2.  Copy the JSON config below (or press Copy Config).\n"
                "3.  Paste it into your AI client's MCP configuration "
                "(Claude Desktop: claude_desktop_config.json · Cursor: .cursor/mcp.json · "
                "VS Code: mcp.json).\n"
                "4.  Restart the AI client - it will now show HexStrike tools."
            )
            steps_box = ctk.CTkTextbox(
                page, height=110, font=ctk.CTkFont(size=13),
                text_color="#ce93d8",
            )
            steps_box.insert("1.0", steps)
            steps_box.configure(state="disabled")
            steps_box.pack(fill="x", padx=24, pady=(0, 4))

            self.mcp_box = ctk.CTkTextbox(
                page, font=ctk.CTkFont(family="Consolas", size=13)
            )
            self.mcp_box.pack(fill="both", expand=True, padx=24, pady=(10, 8))

            row = ctk.CTkFrame(page, fg_color="transparent")
            row.pack(fill="x", padx=24, pady=(0, 18))
            ctk.CTkButton(
                row, text="📋 Copy Config", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                command=self.copy_mcp_config,
            ).pack(side="left")
            ctk.CTkButton(
                row, text="💾 Save hexstrike-ai-mcp.json", fg_color="#1565c0",
                hover_color="#0d47a1", command=self.save_mcp_config,
            ).pack(side="left", padx=10)
            ctk.CTkButton(
                row, text="📂 Open data folder", fg_color="#455a64",
                hover_color="#37474f", command=self.open_data_folder,
            ).pack(side="left")
            self.mcp_status = ctk.CTkLabel(row, text="", text_color=OK_GREEN)
            self.mcp_status.pack(side="left", padx=14)
            return page

        # ---- Settings ----
        def _page_settings(self):
            page = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
            ctk.CTkLabel(
                page, text="Settings", font=ctk.CTkFont(size=24, weight="bold")
            ).pack(anchor="w", padx=24, pady=(20, 12))

            box = ctk.CTkFrame(page, corner_radius=12, fg_color="#1f1f1f")
            box.pack(fill="x", padx=24, pady=6)
            inner = ctk.CTkFrame(box, fg_color="transparent")
            inner.pack(fill="x", padx=18, pady=16)

            ctk.CTkLabel(inner, text="Server port",
                         font=ctk.CTkFont(size=14, weight="bold")).grid(
                row=0, column=0, sticky="w", pady=6)
            self.port_entry = ctk.CTkEntry(inner, width=140)
            self.port_entry.insert(0, str(cfg["port"]))
            self.port_entry.grid(row=0, column=1, sticky="w", padx=12, pady=6)

            ctk.CTkLabel(inner, text="Theme",
                         font=ctk.CTkFont(size=14, weight="bold")).grid(
                row=1, column=0, sticky="w", pady=6)
            self.theme_menu = ctk.CTkOptionMenu(
                inner, values=["dark", "light", "system"], width=140,
                command=self.apply_theme,
            )
            self.theme_menu.set(cfg["theme"])
            self.theme_menu.grid(row=1, column=1, sticky="w", padx=12, pady=6)

            self.auto_start_var = ctk.BooleanVar(value=bool(cfg["auto_start"]))
            ctk.CTkCheckBox(
                inner, text="Start server automatically when the app opens",
                variable=self.auto_start_var,
            ).grid(row=2, column=0, columnspan=2, sticky="w", pady=6)

            self.stop_exit_var = ctk.BooleanVar(value=bool(cfg["stop_on_exit"]))
            ctk.CTkCheckBox(
                inner, text="Stop the server when I close the app",
                variable=self.stop_exit_var,
            ).grid(row=3, column=0, columnspan=2, sticky="w", pady=6)

            ctk.CTkButton(
                inner, text="💾 Save settings", fg_color=OK_GREEN,
                hover_color="#2e7d32", command=self.save_settings,
            ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(12, 0))

            # data folder
            box2 = ctk.CTkFrame(page, corner_radius=12, fg_color="#1f1f1f")
            box2.pack(fill="x", padx=24, pady=6)
            ctk.CTkLabel(
                box2, text="Data & logs folder",
                font=ctk.CTkFont(size=15, weight="bold"),
            ).pack(anchor="w", padx=18, pady=(14, 2))
            ctk.CTkLabel(
                box2, text=app_data_dir(), text_color=MUTED,
                font=ctk.CTkFont(family="Consolas", size=12),
            ).pack(anchor="w", padx=18)
            ctk.CTkButton(
                box2, text="📂 Open folder", width=140, fg_color="#455a64",
                hover_color="#37474f", command=self.open_data_folder,
            ).pack(anchor="w", padx=18, pady=(10, 14))

            # install tools help
            box3 = ctk.CTkFrame(page, corner_radius=12, fg_color="#1f1f1f")
            box3.pack(fill="x", padx=24, pady=(6, 24))
            ctk.CTkLabel(
                box3, text="Installing the security tools (nmap, nuclei, sqlmap...)",
                font=ctk.CTkFont(size=15, weight="bold"),
            ).pack(anchor="w", padx=18, pady=(14, 4))
            os_name = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
            if os_name == "Windows":
                help_text = (
                    "The scanners run best on Linux. Recommended options:\n"
                    "  • WSL2 + Kali Linux:  wsl --install -d kali-rolling\n"
                    "    then inside Kali:  sudo apt install nmap nuclei gobuster sqlmap hydra\n"
                    "  • Or install tools natively via Chocolatey:  choco install nmap"
                )
            elif os_name == "macOS":
                help_text = (
                    "Install tools with Homebrew:\n"
                    "  brew install nmap masscan nikto sqlmap hydra john hashcat\n"
                    "  go install github.com/projectdiscovery/nuclei/v3@latest\n"
                    "  go install github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest"
                )
            else:
                help_text = (
                    "Debian/Ubuntu/Kali:\n"
                    "  sudo apt install nmap masscan nuclei gobuster ffuf dirsearch \\\n"
                    "      nikto sqlmap hydra john hashcat amass subfinder dnsenum fierce\n"
                    "Kali Linux includes most tools by default."
                )
            tb = ctk.CTkTextbox(box3, height=110, font=ctk.CTkFont(family="Consolas", size=12))
            tb.pack(fill="x", padx=18, pady=(0, 14))
            tb.insert("1.0", help_text)
            tb.configure(state="disabled")

            ctk.CTkLabel(
                page,
                text=f"{APP_NAME} v{APP_VERSION}  ·  HexStrike AI API v6.0  ·  "
                     f"Authorized security testing only.",
                text_color=MUTED, font=ctk.CTkFont(size=12),
            ).pack(anchor="w", padx=26, pady=(0, 20))
            return page

        # ---------------- server control ----------------
        def toggle_server(self):
            if self.state_ in ("running", "external"):
                self.stop_server()
            else:
                self.start_server()

        def start_server(self):
            if self.state_ in ("running", "starting"):
                return
            # already alive elsewhere? (attach)
            probe = api.health(timeout=1.2)
            if isinstance(probe, dict) and probe.get("status"):
                self.state_ = "external"
                self._update_status_ui()
                self._append_log("[studio] Found existing server - attached to it.")
                return
            self.state_ = "starting"
            self._update_status_ui()
            server.start()

        def stop_server(self):
            if self.state_ == "external":
                messagebox.showinfo(
                    APP_NAME,
                    "This server was not started by the app (it was already running).\n"
                    "Stop it from the terminal that launched it.",
                )
                return
            server.stop()
            self.state_ = "stopped"
            self._update_status_ui()
            self._render_tools({})

        def restart_server(self):
            if self.state_ in ("stopped",):
                self.start_server()
                return
            if self.state_ == "external":
                messagebox.showinfo(APP_NAME, "External server - cannot restart from here.")
                return

            def worker():
                server.stop()
                time.sleep(0.8)
                event_queue.put(("do_start", None))

            self.state_ = "starting"
            self._update_status_ui()
            threading.Thread(target=worker, daemon=True).start()

        def open_health(self):
            import webbrowser

            webbrowser.open(f"http://127.0.0.1:{cfg['port']}/health")

        # ---------------- background loops ----------------
        def _health_loop(self):
            while not self._closing:
                health = api.health(timeout=2.5)
                event_queue.put(("health", health))
                time.sleep(3.5)

        def _drain_queues(self):
            if self._closing:
                return
            # logs
            drained = 0
            while drained < 400:
                try:
                    line = log_queue.get_nowait()
                except queue.Empty:
                    break
                self._append_log(line)
                drained += 1
            # events
            while True:
                try:
                    kind, payload = event_queue.get_nowait()
                except queue.Empty:
                    break
                if kind == "health":
                    self._on_health(payload)
                elif kind == "result":
                    self._on_result(payload)
                elif kind == "analyze_done":
                    target, result = payload
                    text = f"── Analysis: {target} " + "─" * 30 + "\n"
                    text += json.dumps(result, indent=2, default=str)
                    self._set_text(self.target_result, text)
                elif kind == "state":
                    self.state_ = payload
                    self._update_status_ui()
                elif kind == "do_start":
                    self.start_server()
            self.after(150, self._drain_queues)

        def _on_health(self, health: dict):
            if isinstance(health, dict) and health.get("status"):
                if self.state_ == "starting":
                    self.state_ = "running" if server.managed else "external"
                    self._update_status_ui()
                elif self.state_ == "stopped":
                    # someone else started it
                    self.state_ = "external"
                    self._update_status_ui()
                # dashboard cards
                self.card_vars["status"].configure(
                    text="ONLINE", text_color=OK_GREEN)
                self.card_vars["version"].configure(
                    text=str(health.get("version", "?")))
                avail = health.get("total_tools_available", "?")
                total = health.get("total_tools_count", "?")
                self.card_vars["tools"].configure(text=f"{avail} / {total}")
                up = float(health.get("uptime", 0) or 0)
                if up < 90:
                    up_txt = f"{int(up)}s"
                elif up < 5400:
                    up_txt = f"{int(up // 60)}m"
                else:
                    up_txt = f"{up / 3600:.1f}h"
                self.card_vars["uptime"].configure(text=up_txt)
                self.tools_status_lbl.configure(
                    text=f"API v{health.get('version', '?')}  ·  "
                         f"tools {avail}/{total}",
                    text_color=OK_GREEN,
                )
                sig = (avail, total)
                if sig != self.last_tools_sig:
                    self.last_tools_sig = sig
                    self._render_tools(health.get("tools_status", {}) or {})
            else:
                if self.state_ == "running":
                    # lost the server
                    self.state_ = "stopped"
                    self._update_status_ui()
                    self._append_log("[studio] Server went offline.")
                elif self.state_ == "starting" and not server.is_running():
                    self.state_ = "stopped"
                    self._update_status_ui()
                    self._append_log(
                        "[studio] Server failed to start. Check the logs above "
                        "(missing dependencies?)."
                    )
                if self.state_ in ("stopped", "starting"):
                    self.card_vars["status"].configure(text="OFFLINE", text_color="#ef5350")
                    self.card_vars["version"].configure(text="—")
                    self.card_vars["tools"].configure(text="—")
                    self.card_vars["uptime"].configure(text="—")
                    self.tools_status_lbl.configure(text="", text_color=MUTED)

        def _update_status_ui(self):
            if self.state_ == "running":
                self.status_label.configure(text="● RUNNING", text_color=OK_GREEN)
                self.startstop_btn.configure(
                    text="⏹  Stop Server", fg_color="#7f0000", hover_color=ACCENT_HOVER)
                self.top_status.configure(
                    text=f"Server running on http://127.0.0.1:{cfg['port']}",
                    text_color=OK_GREEN)
            elif self.state_ == "external":
                self.status_label.configure(text="● RUNNING (ext)", text_color=WARN_AMBER)
                self.startstop_btn.configure(
                    text="⏹  Stop Server", fg_color="#7f0000", hover_color=ACCENT_HOVER)
                self.top_status.configure(
                    text=f"Attached to existing server on port {cfg['port']}",
                    text_color=WARN_AMBER)
            elif self.state_ == "starting":
                self.status_label.configure(text="◐ STARTING...", text_color=WARN_AMBER)
                self.startstop_btn.configure(
                    text="Starting...", fg_color="#616161", hover_color="#616161")
                self.top_status.configure(
                    text="Server starting...", text_color=WARN_AMBER)
            else:
                self.status_label.configure(text="● STOPPED", text_color="#ef5350")
                self.startstop_btn.configure(
                    text="▶  Start Server", fg_color=OK_GREEN, hover_color="#2e7d32")
                self.top_status.configure(
                    text="Server offline - press ▶ Start Server", text_color=MUTED)

        def _render_tools(self, tools: dict):
            for child in self.tools_scroll.winfo_children():
                child.destroy()
            if not tools:
                ctk.CTkLabel(
                    self.tools_scroll,
                    text="Start the server to detect installed tools.",
                    text_color=MUTED, font=ctk.CTkFont(size=13),
                ).pack(anchor="w", padx=8, pady=6)
                return
            row = None
            for i, name in enumerate(sorted(tools)):
                if i % 4 == 0:
                    row = ctk.CTkFrame(self.tools_scroll, fg_color="transparent")
                    row.pack(fill="x", pady=2)
                ok = bool(tools[name])
                dot = "●" if ok else "○"
                color = OK_GREEN if ok else "#616161"
                ctk.CTkLabel(
                    row, text=f"{dot} {name}", text_color=color,
                    font=ctk.CTkFont(size=12), width=180, anchor="w",
                ).pack(side="left", padx=(6, 0))

        # ---------------- tool execution ----------------
        def _set_result(self, text: str, readonly: bool = True):
            self.result_box.configure(state="normal")
            self.result_box.delete("1.0", "end")
            self.result_box.insert("end", text)
            if readonly:
                self.result_box.configure(state="disabled")

        def run_tool(self):
            spec = self.active_tool
            if spec is None:
                messagebox.showinfo(APP_NAME, "Select a tool first.")
                return
            if self.state_ not in ("running", "external"):
                messagebox.showwarning(APP_NAME, "Start the server first (▶ Start Server).")
                return
            if self.tool_running:
                return
            data: dict = {}
            for key, _label, kind, required, _default in spec["fields"]:
                wtype, widget = self.field_widgets[key]
                if wtype == "checkbox":
                    data[key] = bool(widget.get())
                else:
                    val = widget.get().strip() if hasattr(widget, "get") else ""
                    if required and not val:
                        messagebox.showwarning(
                            APP_NAME, f"Field '{key}' is required.")
                        return
                    if val == "" and not required:
                        continue  # let server-side defaults apply
                    data[key] = val
            self.tool_running = True
            self.run_btn.configure(state="disabled", text="⏳ Running...")
            self.tool_running_lbl.configure(text=f"Running {spec['label']} ...")
            self._set_result(f"⏳ Running {spec['label']} ...\n\nPayload:\n"
                             + json.dumps(data, indent=2))
            threading.Thread(
                target=self._tool_worker, args=(spec, data), daemon=True
            ).start()

        def _tool_worker(self, spec: dict, data: dict):
            result = api.post(spec["endpoint"], data)
            event_queue.put(("result", (spec, result)))

        def _on_result(self, payload):
            spec, result = payload
            self.tool_running = False
            self.run_btn.configure(state="normal", text="▶  Run")
            self.tool_running_lbl.configure(text="")
            text = self._format_result(spec, result)
            self._set_result(text)

        @staticmethod
        def _format_result(spec: dict, result) -> str:
            lines = [f"── {spec['label']} result " + "─" * 40]
            if not isinstance(result, dict):
                lines.append(str(result))
                return "\n".join(lines) + "\n"
            if result.get("error") and not result.get("stdout"):
                lines.append(f"ERROR: {result['error']}")
            rc = result.get("return_code")
            if rc is not None:
                lines.append(f"exit code: {rc}   "
                             f"duration: {result.get('execution_time', '?')}s   "
                             f"timed_out: {result.get('timed_out', False)}")
            stdout = result.get("stdout") or ""
            stderr = result.get("stderr") or ""
            if stdout:
                lines.append("\n── stdout " + "─" * 44)
                lines.append(stdout.rstrip())
            if stderr:
                lines.append("\n── stderr " + "─" * 44)
                lines.append(stderr.rstrip())
            lines.append("\n── raw json " + "─" * 45)
            lines.append(json.dumps(result, indent=2, default=str))
            return "\n".join(lines) + "\n"

        def save_current_target(self):
            spec = self.active_tool
            if spec is None:
                return
            target_key = None
            for key in ("target", "url", "domain"):
                if key in getattr(self, "field_widgets", {}):
                    target_key = key
                    break
            if not target_key:
                messagebox.showinfo(APP_NAME, "This tool has no target field.")
                return
            val = self.field_widgets[target_key][1].get().strip()
            if not val:
                messagebox.showinfo(APP_NAME, "Enter a target first.")
                return
            self._add_target_value(val)

        # ---------------- logs ----------------
        def _append_log(self, line: str):
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line + "\n")
            self.log_lines += 1
            if self.log_lines > 5000:
                self.log_box.delete("1.0", "1500.0")
                self.log_lines -= 1500
            if self.autoscroll_var.get():
                self.log_box.see("end")
            self.log_box.configure(state="disabled")

        def clear_logs(self):
            self.log_box.configure(state="normal")
            self.log_box.delete("1.0", "end")
            self.log_lines = 0
            self.log_box.configure(state="disabled")

        def save_logs(self):
            from tkinter import filedialog

            path = filedialog.asksaveasfilename(
                defaultextension=".log",
                initialfile="hexstrike-studio.log",
                filetypes=[("Log files", "*.log"), ("All files", "*.*")],
            )
            if not path:
                return
            content = self.log_box.get("1.0", "end")
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(content)
                self.mcp_status.configure(text=f"Saved {path}")
                messagebox.showinfo(APP_NAME, f"Logs saved to:\n{path}")
            except Exception as exc:
                messagebox.showerror(APP_NAME, f"Could not save logs:\n{exc}")

        # ---------------- targets ----------------
        def _add_target_value(self, value: str):
            targets = list(cfg["targets"])
            if value not in targets:
                targets.append(value)
                cfg["targets"] = targets
                cfg.save()
            self._refresh_target_list()

        def add_target(self):
            val = self.target_entry.get().strip()
            if not val:
                messagebox.showinfo(APP_NAME, "Enter a target to add.")
                return
            self._add_target_value(val)
            self.target_entry.delete(0, "end")

        def remove_target(self):
            sel = self._selected_target()
            if not sel:
                messagebox.showinfo(APP_NAME, "Click a target line first.")
                return
            targets = [t for t in cfg["targets"] if t != sel]
            cfg["targets"] = targets
            cfg.save()
            self._refresh_target_list()

        def _selected_target(self) -> str | None:
            try:
                pos = self.target_list.index("insert")
                line_no = int(str(pos).split(".")[0]) - 1
                targets = cfg["targets"]
                if 0 <= line_no < len(targets):
                    return targets[line_no]
            except Exception:
                pass
            return None

        def _refresh_target_list(self):
            self.target_list.configure(state="normal")
            self.target_list.delete("1.0", "end")
            targets = cfg["targets"]
            if not targets:
                self.target_list.insert("end", "(no targets yet)\n")
            for t in targets:
                self.target_list.insert("end", f"• {t}\n")
            self.target_list.configure(state="disabled")

        def analyze_selected_target(self):
            sel = self._selected_target()
            if not sel:
                # fall back to the entry box
                sel = self.target_entry.get().strip()
            if not sel:
                messagebox.showinfo(
                    APP_NAME, "Add/select a target first (or type one in the box).")
                return
            if self.state_ not in ("running", "external"):
                messagebox.showwarning(APP_NAME, "Start the server first.")
                return
            self._set_text(self.target_result, f"⏳ Analyzing {sel} ...\n")
            threading.Thread(target=self._analyze_worker, args=(sel,), daemon=True).start()

        def _analyze_worker(self, target: str):
            result = api.post(
                "/api/intelligence/analyze-target",
                {"target": target, "analysis_type": "comprehensive"},
            )
            event_queue.put(("analyze_done", (target, result)))

        def _set_text(self, box, text: str):
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("end", text)
            box.configure(state="disabled")

        # ---------------- MCP page ----------------
        def refresh_mcp_page(self):
            cfg_json = json.dumps(build_mcp_config(cfg["port"]), indent=2)
            self.mcp_box.configure(state="normal")
            self.mcp_box.delete("1.0", "end")
            self.mcp_box.insert("end", cfg_json)
            self.mcp_box.configure(state="disabled")

        def copy_mcp_config(self):
            text = self.mcp_box.get("1.0", "end").strip()
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()
            self.mcp_status.configure(text="✓ Copied to clipboard")

        def save_mcp_config(self):
            path = os.path.join(app_data_dir(), "hexstrike-ai-mcp.json")
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(self.mcp_box.get("1.0", "end").strip() + "\n")
                self.mcp_status.configure(text=f"✓ Saved to {path}")
            except Exception as exc:
                messagebox.showerror(APP_NAME, str(exc))

        def open_data_folder(self):
            import webbrowser

            webbrowser.open("file://" + app_data_dir())

        # ---------------- settings ----------------
        def apply_theme(self, choice: str):
            ctk.set_appearance_mode(choice)
            cfg["theme"] = choice
            cfg.save()

        def save_settings(self):
            try:
                new_port = int(self.port_entry.get().strip())
                if not (1 <= new_port <= 65535):
                    raise ValueError
            except ValueError:
                messagebox.showerror(APP_NAME, "Port must be a number between 1 and 65535.")
                return
            old_port = cfg["port"]
            cfg["port"] = new_port
            cfg["auto_start"] = bool(self.auto_start_var.get())
            cfg["stop_on_exit"] = bool(self.stop_exit_var.get())
            cfg["theme"] = self.theme_menu.get()
            cfg.save()
            if new_port != old_port:
                api.base = f"http://127.0.0.1:{new_port}"
                server.port = new_port
                self.port_label.configure(text=f"127.0.0.1:{new_port}")
                messagebox.showinfo(
                    APP_NAME,
                    "Port saved. Restart the server to apply the new port.",
                )
            else:
                messagebox.showinfo(APP_NAME, "Settings saved.")

        # ---------------- shutdown ----------------
        def on_close(self):
            if self._closing:
                return
            self._closing = True
            try:
                cfg["geometry"] = self.geometry()
                cfg["auto_start"] = bool(self.auto_start_var.get())
                cfg["stop_on_exit"] = bool(self.stop_exit_var.get())
                cfg.save()
            except Exception:
                pass
            if cfg["stop_on_exit"] and server.managed and server.is_running():
                threading.Thread(target=server.stop, daemon=True).start()
                time.sleep(0.6)
            self.destroy()

    app = HexStrikeApp()
    if smoke:
        app.after(700, app.destroy)
    app.mainloop()
    return 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=f"{APP_NAME} - Graphical interface for HexStrike AI",
    )
    parser.add_argument("--run-server", action="store_true",
                        help="run the bundled API server (internal)")
    parser.add_argument("--run-mcp", action="store_true",
                        help="run the bundled MCP client (internal)")
    parser.add_argument("--selftest", action="store_true",
                        help="run headless sanity checks")
    parser.add_argument("--smoke-gui", action="store_true",
                        help="open the window briefly then close (CI test)")
    parser.add_argument("--version", action="store_true",
                        help="print version and exit")
    args, _unknown = parser.parse_known_args(argv)

    if args.version:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0
    if args.run_server:
        return run_server_mode()
    if args.run_mcp:
        return run_mcp_mode()
    if args.selftest:
        return selftest()
    return run_gui(smoke=args.smoke_gui)


if __name__ == "__main__":
    sys.exit(main())
