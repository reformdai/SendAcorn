# LanDesk

[简体中文](./README.zh-CN.md) | **English**

> **Zero-install LAN workbench for cross-device workflows.**  
> Run one command on your host machine; open a browser or scan the QR code on any phone, tablet, Windows, macOS, or Linux machine on the same Wi-Fi — **no client app, no cloud account, zero third-party dependencies.**

---

## Why LanDesk?

When setting up a new workstation, moving between macOS and Windows/WSL2, or grabbing screenshots from a phone, you constantly hit three tiny frictions at once:
1. Passing commands, SSH keys, or logs back and forth (**live clipboard**)
2. Moving installers, tarballs, or photos over LAN without chat app limits (**streaming file drop**)
3. Keeping a reusable checklist of setup commands one click away (**editable snippets**)

Existing tools either require installing an app on every device (painful on a fresh PC/iPad) or rely on third-party servers. **LanDesk** combines all three into a pure Python 3 standard-library workbench that starts in 1 second.

## Features

- **Zero Runtime Dependencies**: Pure Python 3.9+ standard library — no `pip` bloat, no external CDNs, works on completely air-gapped / offline LANs.
- **RAM-Only Live Shared Clipboard**: Two-way auto-sync every 1.5s; text lives strictly in memory and vanishes when the server stops. One-click copy works reliably over plain HTTP LAN IPs.
- **Two-Way Streaming File Drop**: Drag-and-drop multi-file uploads with live percentage & `MB/s` speed readout; streamed in 1 MiB chunks directly to disk (handles multi-GB files with minimal RAM) with atomic `.part` writes and UTF-8 filename download headers.
- **Editable Snippets Board**: Add, edit, search, delete, import, and export reusable command/text snippets as JSON (pass `--snippets ./playbook.json` to load & persist your own playbooks).
- **Built-in Offline QR Code**: Pure-Python ISO/IEC 18004 QR encoder prints a scannable QR right in your terminal and serves an offline SVG QR modal in the web UI.
- **LAN-First Security Defaults**: Random 12-hex URL path token by default (`/` returns `404`), filename sanitization against path traversal & hidden files, optional `--max-upload-mb` cap.
- **Bilingual UI**: Clean responsive interface with 1-click **English / 中文** switch.

## Quick Start

### Run with `uvx` (once published) or directly from source

```bash
git clone https://github.com/reformdai/landesk.git
cd landesk
PYTHONPATH=src python3 -m landesk
```

Or install locally as a CLI tool (`pipx` / `uv tool`):

```bash
pip install .
landesk
```

You will see your local URL, LAN URL, and a scannable QR code in the terminal:

```text
==============================================================
  LanDesk v0.1.0  (Zero-Install LAN Workbench)
--------------------------------------------------------------
  Local URL   : http://127.0.0.1:8899/s/a1b2c3d4e5f6/
  LAN URL     : http://192.168.1.42:8899/s/a1b2c3d4e5f6/
  Files Dir   : /path/to/landesk-files
  Snippets    : in-memory (pass --snippets file.json to persist)
  Stop        : Ctrl+C
==============================================================
```

Open the **LAN URL** (or scan the QR code) on any other device connected to the same Wi-Fi.

## CLI Options

| Flag | Default | Description |
| --- | --- | --- |
| `-p, --port` | `8899` | Port to listen on |
| `--host` | `0.0.0.0` | Bind interface |
| `-d, --dir` | `./landesk-files` | Directory for uploaded/shared files |
| `-t, --token` | random 12-hex | Custom URL token prefix (`/s/<token>/`) |
| `--no-auth` | `false` | Disable token prefix (serve at `/`; use only on trusted networks) |
| `-s, --snippets` | none (RAM) | JSON file path to load & persist snippets |
| `--max-upload-mb` | unlimited | Optional per-file upload cap in MB |
| `--no-qr` | `false` | Skip printing QR code in terminal |
| `-q, --quiet` | `false` | Suppress per-request access logs |

## Security Model

- Designed for **trusted local networks** (home Wi-Fi, personal hotspot, Tailscale mesh).
- Uses a random URL token by default so casual LAN port scans hitting `/` get `404`.
- **Not HTTPS**: do not expose LanDesk directly to the public internet, and avoid sending long-lived production secrets over untrusted shared Wi-Fi.
- Clipboard content is **never written to disk**; uploaded files stay in `--dir` until deleted via the UI or disk.

## Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
