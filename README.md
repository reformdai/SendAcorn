# SendAcorn

[简体中文](./README.zh-CN.md) | **English**

> **Send files and text between your phone and computer.**
> Run one command on your computer, then scan the QR code or open the link on another device on the same Wi-Fi. No receiver app or cloud account required.

---

## Why SendAcorn?

When setting up a new workstation, moving between macOS and Windows/WSL2, or grabbing screenshots from a phone, you constantly hit three tiny frictions at once:
1. Passing commands, links, or logs back and forth (**live web clipboard**)
2. Moving installers, tarballs, or photos over LAN without chat app limits (**streaming file drop**)
3. Keeping a reusable checklist of setup commands one click away (**editable snippets**)

**SendAcorn** puts all three workflows in a single browser workbench built with the Python 3 standard library and started with one command.

## Features

- **Zero Runtime Dependencies**: Pure Python 3.9+ standard library — no `pip` bloat, no external CDNs, works on completely air-gapped / offline LANs.
- **RAM-Only Live Clipboard Stream**: Multi-item web clipboard stream (newest first, up to 50 items) that shares text when you explicitly send it (not background OS clipboard syncing), with IME-safe composer, offline pending queue, new-session pause for unsent items (kept locally for manual copy/delete instead of auto-sending into a restarted session), paste-screenshot-to-upload (stored as files on disk), and honest HTTP copy fallback. Clipboard text stays strictly in server RAM and vanishes on exit.
- **Two-Way Streaming File Drop**: Global drag-and-drop & serial multi-file upload queue with live percentage, `MB/s` speed readout, cancel support, and default automatic conflict renaming (`file (1).ext`) via hidden `.sendacorn-upload-*.part` temp files and atomic no-overwrite publish. Default no-overwrite protection uses hard-link publish on non-Windows systems (returning an error rather than silently overwriting if unsupported) and non-overwriting rename on Windows; the upload API also supports explicit `?conflict=overwrite`. Streamed in 1 MiB chunks directly to disk.
- **Editable Snippets Board**: Add, edit, tag-filter, search, delete, import, and export reusable command/text snippets as JSON (pass `--snippets ./playbook.json` to persist; strictly validates JSON field types and Unicode, refusing to overwrite invalid/corrupted files).
- **Built-in Offline QR Code & Device Presence**: Pure-Python ISO/IEC 18004 QR encoder prints a scannable QR in your terminal (with Windows ASCII fallback) and serves an offline SVG QR + connected devices modal in the web UI.
- **LAN-First Security Defaults**: Random 12-hex URL path token by default (`/` returns `404`), strict filename/symlink sanitization, CSRF (`Origin` + `Content-Type`) & CSP/security headers, socket timeouts, sanitized access/error logs (client IP + fixed action categories; suppress with `-q`), and optional `--max-upload-mb` cap.
- **Bilingual & Dual-Theme UI**: Clean responsive workbench with 1-click **English / 中文** and **Light / Dark** switches.

## Quick Start

Run from the root of this checkout.

```bash
PYTHONPATH=src python3 -m sendacorn
```

Or install the command in a virtual environment.

```bash
python3 -m pip install .
sendacorn
```

You will see your local URL, LAN URL, and a scannable QR code in the terminal:

```text
==============================================================
  SendAcorn v0.1.0  (Zero-Install LAN Workbench)
--------------------------------------------------------------
  Local URL   : http://127.0.0.1:8899/s/a1b2c3d4e5f6/
  LAN URL     : http://192.168.1.42:8899/s/a1b2c3d4e5f6/
  Files Dir   : /path/to/sendacorn-files
  Snippets    : in-memory (pass --snippets file.json to persist)
  Stop        : Ctrl+C
==============================================================
```

Open the **LAN URL** (or scan the QR code) on any other device connected to the same Wi-Fi.

SendAcorn shares `./sendacorn-files` by default. To keep using an existing folder, run `sendacorn --dir ./landesk-files` from the same working directory. No files are moved automatically.

## CLI Options

| Flag | Default | Description |
| --- | --- | --- |
| `-p, --port` | `8899` | Port to listen on |
| `--host` | `0.0.0.0` | Bind interface |
| `--lan-ip` | auto-detected | Override LAN IP for URL & QR code (helpful with VPN/TUN) |
| `-d, --dir` | `./sendacorn-files` | Directory for uploaded/shared files |
| `-t, --token` | random 12-hex | Custom URL token prefix (`/s/<token>/`) |
| `--no-auth` | `false` | Disable token prefix (serve at `/`; use only on trusted networks) |
| `-s, --snippets` | none (RAM) | JSON file path to load & persist snippets |
| `--max-upload-mb` | unlimited | Optional per-file upload cap in MB |
| `--no-qr` | `false` | Skip printing QR code in terminal |
| `-q, --quiet` | `false` | Suppress access logs |
| `-v, --verbose` | `false` | Include high-frequency polling requests in access logs |

## Troubleshooting

- **Phone cannot open the QR URL**: Confirm both devices are on the same Wi-Fi without AP isolation. If a VPN/TUN proxy (e.g. Clash/Surge/Tailscale) is active, pass `--lan-ip <your-wifi-ip>`.
- **Windows**: Allow Python on Private networks in the Windows Defender Firewall prompt.
- **WSL2**: Default NAT networking is unreachable from phones; use `networkingMode=mirrored` in `.wslconfig` or run `sendacorn` directly on Windows.

## Security Model

- Run **only on trusted local networks** (home Wi-Fi, personal hotspot, Tailscale mesh).
- **Plain HTTP (unencrypted)**: never expose SendAcorn to the public internet, and do not share sensitive secrets, passwords, or private keys over SendAcorn.
- Anyone who has the access URL (including the token path) can **read, modify, and delete** all shared clipboard items, files, and snippets.
- **Operational hygiene**: point `--dir` to a **dedicated empty directory**, keep `--snippets` **outside** `--dir` (even though SendAcorn hides and blocks file-route access if placed inside), and set `--max-upload-mb` to bound uploads.
- **Storage & logs**: server clipboard text stays in RAM only (cleared on exit), while uploaded files and pasted screenshots persist in `--dir` until deleted. Startup output in your terminal shows the pairing URL and QR code for the operator. Runtime access/error logs record the client IP, fixed action categories, and status codes (not pairing tokens, raw URLs, queries, filenames, or request bodies); pass `-q` / `--quiet` to suppress them.
- **Upgrade note**: current versions use hidden `.sendacorn-upload-*.part` temp files. If upgrading from an older version that wrote `<name>.<8-hex>.part`, inspect `--dir` before first run and clean up any stale partial files manually — SendAcorn will not auto-delete them because they cannot be reliably distinguished from normal `.part` files.

## Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
