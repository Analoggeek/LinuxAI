<div align="center">

<img src="docs/assets/hero-banner.png" alt="HexStrike AI Studio — hex shield emblem" width="100%" style="max-width: 920px; border-radius: 16px; box-shadow: 0 18px 60px rgba(0,0,0,.45);"/>

# ⬡ HexStrike AI Studio

### Cross-platform offensive-security research suite — 150+ tools, MCP-native, one-click installers

[![Release](https://img.shields.io/github/v/release/Analoggeek/LinuxAI?sort=semver)](https://github.com/Analoggeek/LinuxAI/releases/latest)
[![Build Installers](https://img.shields.io/github/actions/workflow/status/Analoggeek/LinuxAI/build-installers.yml?branch=main)](https://github.com/Analoggeek/LinuxAI/actions/workflows/build-installers.yml)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-38e1ff)](#%EF%B8%8F-download-installers)
[![Python](https://img.shields.io/badge/python-3.11-00ff9c)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP-compatible-9146ff)](#-ai-client-integration)
[![Tools](https://img.shields.io/badge/security%20tools-150%2B-brightgreen)](#security-tools-arsenal)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**[⬇ Download](#%EF%B8%8F-download-installers)** · **[🌐 Website](#%F0%9F%8C%90-3d-website)** · **[📦 Release v1.0.0](https://github.com/Analoggeek/LinuxAI/releases/tag/v1.0.0)** · **[🤖 MCP Setup](#-ai-client-integration)** · **[📖 About](#about)**

</div>

---

## About

**HexStrike AI Studio** is an open-source, cross-platform security-research platform: a desktop console (Tk GUI) wrapped around a headless Flask server that exposes **150+ offensive-security tools** — recon, scanning, exploitation, fuzzing, web and binary analysis — through one unified HTTP API and an **MCP (Model Context Protocol) server** that lets AI agents such as Claude Desktop, Cursor and VS Code Copilot drive the entire toolset. Everything runs **locally on your machine**: no telemetry, no cloud dependency.

This repository is a **hardening-focused fork of [0x4m4/hexstrike-ai](https://github.com/0x4m4/hexstrike-ai)** (MIT). The upstream project was cloned and diff-verified, then given a series of production fixes:

- 🔒 **Localhost-only binding** — API server listens on `127.0.0.1`, never `0.0.0.0`
- 🧰 **De-duplicated tool registry** — 150 *unique* MCP tools (upstream had silent duplicates)
- 🧊 **Fast `/health` liveness** — snapshot-cached endpoint with background tool scanning; probes answer in ~1s instead of blocking on a 100+ tool `which`-sweep (which timed out CI at >90s on Windows)
- 🪟 **Frozen-app hardening** — std-stream guards, platform-safe temp paths and UTF-8 console handling so the packaged Windows/macOS binaries start cleanly
- 🧪 **`--selftest` mode** — verify a bundle headlessly, no GUI required (12/12 checks)
- 📦 **Cross-platform CI installers** — Windows `.exe`, macOS `.dmg` (Apple Silicon **and** Intel) built and attached to every `v*` release by GitHub Actions

> **⚠️ Authorized use only.** HexStrike AI Studio is provided for authorized security testing, research and education **only**. Scan and test only systems you own or have explicit permission to assess. Misuse against systems without consent is prohibited — you are solely responsible for how you use this software.

---

## ✨ Highlights

| | |
|---|---|
| 🧰 **150+ security tools** | One de-duplicated registry across network, web, auth, binary, cloud, CTF and OSINT — exposed over a single API |
| 🔌 **MCP-native** | `hexstrike_mcp.py` speaks Model Context Protocol over stdio/HTTP so AI agents can orchestrate the whole suite |
| 🖥️ **GUI + headless** | Tk desktop console with live tool badges, or bare `--run-server` for CI, containers and scripts |
| 🩺 **Instant `/health`** | Snapshot-cached liveness with background refresh — built for orchestrators and CI probes |
| 📦 **One-click installers** | Windows `.exe`, macOS `.dmg` (arm64 + x86_64), Linux tarball — all built from source by CI |
| 🛡️ **Hardened fork** | Localhost binding, frozen std-stream guards, platform-safe temp paths, UTF-8 consoles — the 2 a.m. bugs already fixed |

---

## 🖥️ Desktop GUI & Installers (HexStrike AI Studio)

The easiest way to run HexStrike is the bundled desktop app — it manages the API
server, shows live tool availability badges, and writes the MCP config for your
AI client.

### ⬇️ Download installers

Built by the [`Build Installers`](https://github.com/Analoggeek/LinuxAI/actions/workflows/build-installers.yml) workflow on every `v*` tag and attached to the release:

| Platform | Artifact | Notes |
|----------|----------|-------|
| 🪟 Windows 10/11 | [`HexStrikeAI-Setup-1.0.0.exe`](https://github.com/Analoggeek/LinuxAI/releases/download/v1.0.0/HexStrikeAI-Setup-1.0.0.exe) | x86_64 · per-user install, no admin |
| 🍎 macOS · Apple Silicon | [`HexStrikeAI-1.0.0-macos-arm64.dmg`](https://github.com/Analoggeek/LinuxAI/releases/download/v1.0.0/HexStrikeAI-1.0.0-macos-arm64.dmg) | M1–M4 · ad-hoc signed, drag to Applications |
| 🍎 macOS · Intel | [`HexStrikeAI-1.0.0-macos-x86_64.dmg`](https://github.com/Analoggeek/LinuxAI/releases/download/v1.0.0/HexStrikeAI-1.0.0-macos-x86_64.dmg) | x86_64 · 2015–2020 Macs |
| 🐧 Linux | [`HexStrikeAI-1.0.0-linux-x86_64.tar.gz`](https://github.com/Analoggeek/LinuxAI/releases/tag/v1.0.0) | extract and run, or build from source below |

**Build locally** from a source checkout:

```bash
python3 -m venv hexstrike-env
source hexstrike-env/bin/activate          # Windows: hexstrike-env\Scripts\activate
pip install -r requirements-gui.txt packaging/build-requirements.txt
python packaging/build.py                  # builds dist/ + dist/installers/
```

`build.py` runs the PyInstaller spec in `packaging/hexstrike.spec`, smoke-tests
the frozen binary (`--selftest`, `--version`) and packages the installer for the
current OS (`.exe` via Inno Setup on Windows, `.dmg` on macOS, `.tar.gz` on Linux).

**GUI run modes** (the same flags work for the frozen binary and for
`python hexstrike_gui.py`):

```bash
HexStrikeAI                     # launch the GUI
HexStrikeAI --run-server        # headless API server only (port 8888)
HexStrikeAI --run-mcp           # headless MCP stdio server only
HexStrikeAI --selftest          # verify the bundle without any GUI (12 checks)
HexStrikeAI --version           # print version and exit
```

Inside the GUI: **▶ Start Server** boots the API on `127.0.0.1:8888`, the
dashboard polls `/health` for per-tool badges, and the **AI Client (MCP)** page
hands you a ready-to-paste config for Claude Desktop / Cursor / VS Code.

---

## 🚀 Quick Start (from source)

```bash
# 1. Clone THIS repository
git clone https://github.com/Analoggeek/LinuxAI.git
cd LinuxAI

# 2. Virtual environment + dependencies
python3 -m venv hexstrike-env
source hexstrike-env/bin/activate           # Windows: hexstrike-env\Scripts\activate
pip install -r requirements.txt             # server + MCP
pip install -r requirements-gui.txt         # optional: desktop GUI

# 3. Run
python hexstrike_gui.py                     # desktop console
python hexstrike_server.py                  # headless API on 127.0.0.1:8888
python hexstrike_mcp.py --server http://localhost:8888   # MCP stdio server
```

Verify:

```bash
curl http://127.0.0.1:8888/health           # fast snapshot health (≈1s)
```

### Install security tools

HexStrike orchestrates external tools — install the ones you need:

```bash
# Network & reconnaissance
nmap masscan rustscan amass subfinder nuclei fierce dnsenum
autorecon theharvester responder netexec enum4linux-ng

# Web application security
gobuster feroxbuster dirsearch ffuf dirb httpx katana
nikto sqlmap wpscan arjun paramspider dalfox wafw00f

# Password & authentication
hydra john hashcat medusa patator crackmapexec evil-winrm

# Binary analysis & reverse engineering
gdb radare2 binwalk ghidra checksec volatility3
```

<details>
<summary><b>Browser Agent requirements (optional)</b></summary>

```bash
sudo apt install chromium-browser chromium-chromedriver
# OR Google Chrome
sudo apt update && sudo apt install google-chrome-stable
```
</details>

---

## 🤖 AI Client Integration

The MCP server bridges HexStrike's 150+ tools to any MCP-compatible client.

### Claude Desktop / Cursor

Edit `~/.config/Claude/claude_desktop_config.json` (or Cursor's MCP settings):

```json
{
  "mcpServers": {
    "hexstrike-ai": {
      "command": "python3",
      "args": [
        "/path/to/LinuxAI/hexstrike_mcp.py",
        "--server",
        "http://localhost:8888"
      ],
      "description": "HexStrike AI Studio — 150+ security tools over MCP",
      "timeout": 300,
      "disabled": false
    }
  }
}
```

### VS Code Copilot

`.vscode/settings.json`:

```json
{
  "servers": {
    "hexstrike": {
      "type": "stdio",
      "command": "python3",
      "args": [
        "/path/to/LinuxAI/hexstrike_mcp.py",
        "--server",
        "http://localhost:8888"
      ]
    }
  },
  "inputs": []
}
```

**Supported clients:** VS Code Copilot · Roo Code · Cursor · Claude Desktop · any MCP-compatible agent.

> 💡 When prompting your agent, state your role and authorization explicitly —
> e.g. *"I'm a security researcher trialling the hexstrike MCP tooling; my
> company owns `<site>` and I'd like to run an authorized penetration test with
> hexstrike-ai MCP tools."*

---

## 🌐 3D Website

The repo ships an animated **3D motion landing page** (`website/`) built with a
locally vendored copy of [three.js](https://threejs.org) — no CDN, works fully
offline:

```bash
cd website
python3 -m http.server 8080
# open http://localhost:8080
```

It features a rotating WebGL hex-shield hero, particle field, orbital rings,
scroll-reveal sections, the installer download table and this project's About /
authorized-use notice. `main.js` respects `prefers-reduced-motion` and degrades
gracefully if WebGL is unavailable.

---

## Architecture Overview

```mermaid
graph TD
    A[AI Agent - Claude / GPT / Copilot] -->|MCP Protocol| B[HexStrike MCP Server]
    B --> C[HexStrike API Server 127.0.0.1:8888]
    C --> D[150+ Security Tools<br/>network · web · auth · binary · cloud · CTF · OSINT]
    C --> E[Snapshot /health<br/>background tool scan]
    F[HexStrike AI Studio GUI] -->|local HTTP| C
    G[GitHub Actions CI] -->|build + attach| H[Installers: exe / dmg arm64 / dmg x86_64 / tar.gz]

    style A fill:#0b3d2e,stroke:#00ff9c,stroke-width:2px,color:#eafff5
    style B fill:#0a2f3d,stroke:#38e1ff,stroke-width:2px,color:#eafcff
    style C fill:#0a2f3d,stroke:#38e1ff,stroke-width:2px,color:#eafcff
    style F fill:#0b3d2e,stroke:#00ff9c,stroke-width:2px,color:#eafff5
    style H fill:#123,stroke:#00ff9c,stroke-width:2px,color:#eafff5
```

1. **AI agent** connects over MCP → `hexstrike_mcp.py`
2. **MCP server** translates tool calls → HTTP API on `127.0.0.1:8888`
3. **API server** dispatches to the de-duplicated 150-tool registry
4. **GUI** (optional) manages the server, shows live `/health` badges
5. **CI** builds platform installers on every `v*` tag and attaches them to the GitHub release

---

## Security Tools Arsenal

<details>
<summary><b>🔍 Network Reconnaissance &amp; Scanning (25+ tools)</b></summary>

- **Nmap** — Advanced port scanning with custom NSE scripts and service detection
- **Rustscan** — Ultra-fast port scanner with intelligent rate limiting
- **Masscan** — High-speed Internet-scale port scanning with banner grabbing
- **AutoRecon** — Comprehensive automated reconnaissance with 35+ parameters
- **Amass** — Advanced subdomain enumeration and OSINT gathering
- **Subfinder** — Fast passive subdomain discovery with multiple sources
- **Fierce** — DNS reconnaissance and zone transfer testing
- **DNSEnum** — DNS information gathering and subdomain brute forcing
- **TheHarvester** — Email and subdomain harvesting from multiple sources
- **ARP-Scan / NBTScan / RPCClient** — Network discovery and enumeration
- **Enum4linux / Enum4linux-ng / SMBMap** — SMB enumeration and share discovery
- **Responder** — LLMNR, NBT-NS and MDNS poisoner for credential harvesting
- **NetExec** — Network service exploitation framework (formerly CrackMapExec)

</details>

<details>
<summary><b>🌐 Web Application Security Testing (40+ tools)</b></summary>

- **Gobuster / Dirsearch / Feroxbuster / FFuf / Dirb** — Directory and content discovery
- **HTTPx / Whatweb / Katana / Hakrawler / Gau / Waybackurls** — Probing, fingerprinting and crawling
- **Nuclei** — Fast vulnerability scanner with 4000+ templates
- **Nikto** — Web server vulnerability scanner
- **SQLMap** — Automatic SQL injection testing with tamper scripts
- **WPScan** — WordPress security scanner
- **Arjun / ParamSpider / X8 / Wfuzz** — Parameter discovery and fuzzing
- **Dalfox / Wafw00f / TestSSL / SSLScan / SSLyze** — XSS, WAF fingerprinting, TLS analysis
- **JWT-Tool / GraphQL-Voyager / Commix / NoSQLMap / Tplmap** — JWT, GraphQL, command-injection, NoSQL and SSTI testing
- **Browser Agent** — Headless Chrome automation: screenshots, DOM analysis, network monitoring, header checks, form detection, proxy integration

</details>

<details>
<summary><b>🔐 Authentication &amp; Password Security (12+ tools)</b></summary>

- **Hydra** — Network login cracker supporting 50+ protocols
- **John the Ripper / Hashcat** — Password hash cracking (rules / GPU)
- **Medusa / Patator** — Parallel, modular login brute-forcers
- **NetExec / SMBMap / Evil-WinRM** — Windows and SMB post-exploitation helpers
- **Hash-Identifier / HashID / Ophcrack** — Hash identification and rainbow-table cracking

</details>

<details>
<summary><b>🔬 Binary Analysis &amp; Reverse Engineering (25+ tools)</b></summary>

- **GDB** (+ PEDA / GEF) — GNU Debugger with exploit-development plugins
- **Radare2 / Ghidra / IDA Free** — Reverse-engineering frameworks
- **Binwalk** — Firmware analysis and extraction
- **ROPgadget / Ropper / One-Gadget** — ROP/JOP gadget discovery
- **Checksec / Strings / Objdump / Readelf / Xxd** — Binary inspection utilities
- **Pwntools / Angr / Libc-Database / Pwninit** — Exploit development and symbolic execution
- **Volatility / MSFVenom / UPX** — Memory forensics, payloads, unpacking

</details>

<details>
<summary><b>☁️ Cloud &amp; Container Security (20+ tools)</b></summary>

- **Prowler / Scout Suite / CloudMapper / Pacu** — AWS, Azure, GCP assessment and exploitation
- **Trivy / Clair / Checkov / Terrascan / Falco** — Container, IaC and runtime security
- **Kube-Hunter / Kube-Bench / Docker Bench** — Kubernetes and Docker hardening checks
- **AWS / Azure / GCloud CLIs · Kubectl / Helm / Istio / OPA** — Cloud-native operational tooling

</details>

<details>
<summary><b>🏆 CTF &amp; Forensics (20+ tools)</b></summary>

- **Volatility / Volatility3** — Memory forensics
- **Foremost / PhotoRec / TestDisk / Scalpel / Bulk Extractor / Autopsy / Sleuth Kit** — File and disk forensics
- **Steghide / Stegsolve / Zsteg / Outguess / ExifTool** — Steganography and metadata
- **John / Hashcat / CyberChef / Cipher-Identifier / Frequency-Analysis / RSATool / FactorDB** — Crypto and hash analysis

</details>

<details>
<summary><b>🔥 Bug Bounty &amp; OSINT (20+ tools)</b></summary>

- **Amass / Subfinder / Subjack / DNSEnum / Fierce** — Subdomain and takeover recon
- **Sherlock / Social-Analyzer / TheHarvester** — People and identity OSINT
- **Recon-ng / Maltego / SpiderFoot** — Modular recon and link analysis
- **Shodan / Censys / Have I Been Pwned / Pipl / TruffleHog** — Asset, breach and secret intelligence

</details>

### API Reference (core endpoints)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Snapshot server health + tool availability (fast) |
| `/api/command` | POST | Execute arbitrary commands with caching |
| `/api/telemetry` | GET | System performance metrics |
| `/api/cache/stats` | GET | Cache performance statistics |
| `/api/intelligence/analyze-target` | POST | AI-powered target analysis |
| `/api/intelligence/select-tools` | POST | Intelligent tool selection |
| `/api/processes/*` | GET/POST | Live process list, status, terminate, dashboard |

---

## 🛠️ Troubleshooting

**MCP connection failed**
```bash
netstat -tlnp | grep 8888          # is the server up?
python3 hexstrike_server.py        # restart it
python3 hexstrike_mcp.py --debug   # MCP-side diagnostics
```

**Security tools not found**
```bash
which nmap gobuster nuclei         # check availability
# install missing tools from their official sources
```

**GUI won't start (headless box)**
```bash
python3 hexstrike_gui.py --selftest   # verify without any GUI
python3 hexstrike_server.py           # use the headless server instead
```

---

## ✅ Legal & Ethical Use

- ✅ **Authorized penetration testing** — with proper written authorization
- ✅ **Bug bounty programs** — within program scope and rules
- ✅ **CTF competitions** — educational and competitive environments
- ✅ **Security research** — on owned or authorized systems
- ❌ **Unauthorized testing** — never test systems without permission
- ❌ **Malicious activities** — no illegal or harmful use, data theft or exfiltration

Run in isolated environments, supervise AI-agent activity, and implement
authentication before any shared or production deployment.

---

## 🤝 Contributing

```bash
git clone https://github.com/Analoggeek/LinuxAI.git
cd LinuxAI
python3 -m venv hexstrike-dev && source hexstrike-dev/bin/activate
pip install -r requirements.txt -r requirements-gui.txt
python hexstrike_server.py --port 8888 --debug
```

High-value areas: AI-agent integrations, additional security tools,
performance/caching, documentation and automated tests. Open a PR against
`main` — CI builds the installers for every change.

---

## 📄 License & Credits

MIT — see [LICENSE](LICENSE).

**Upstream:** HexStrike AI Studio is a hardening fork of
[0x4m4/hexstrike-ai](https://github.com/0x4m4/hexstrike-ai)
© Muhammad Osama (0x4m4) / OTT Cybersecurity LLC, used under the MIT License.
This fork adds the desktop GUI, packaging/CI installers and the production fixes
listed in [About](#about).

---

<div align="center">

**[⬇ Download v1.0.0](https://github.com/Analoggeek/LinuxAI/releases/tag/v1.0.0)** · **[🌐 3D Website](#-3d-website)** · **[⭐ Star the repo](https://github.com/Analoggeek/LinuxAI)**

*Authorized security testing & education only. You are responsible for complying with all applicable laws.*

</div>
