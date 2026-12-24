# SendAcorn Project Rules

## Project Goal
Zero-dependency Python 3 LAN cross-device workbench (`sendacorn`): two-way RAM-only live clipboard, streaming file transfer, editable snippets board, and offline QR code pairing — requiring zero installation on receiving devices.

## Directory Layout
- `src/sendacorn/` — pure Python 3.9+ standard-library package (zero third-party runtime dependencies)
  - `cli.py` — CLI entry point & argument validation
  - `qr.py` — pure-Python ISO 18004 QR encoder (terminal UTF-8/ASCII + inline SVG)
  - `server.py` — threaded HTTP server, LAN IP discovery, & REST APIs
  - `ui.py` — responsive single-page web UI (ZH/EN + Light/Dark toggle)
- `tests/` — stdlib `unittest` suite covering unit + live HTTP end-to-end flows

## Commands
- Run locally: `PYTHONPATH=src python3 -m sendacorn`
- Run tests: `PYTHONPATH=src python3 -m unittest discover -s tests -v`
- Build package: `python3 -m build` (optional)

## Engineering & Security Conventions
- Keep zero third-party runtime dependencies; do not pull external CDNs in the UI (must work on fully offline LANs).
- Clipboard content stays in RAM only; never persist clipboard text to disk.
- Keep token-prefix auth enabled by default (`/` returns `404`).
- Strictly sanitize uploaded/downloaded/deleted filenames (`basename` only, block traversal and hidden files).
- Never commit personal IPs, device IDs, real tokens, or private repository URLs into this open-source repo.
