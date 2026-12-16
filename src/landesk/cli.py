"""Command-line entry point for LanDesk."""
from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from landesk import __version__
from landesk.qr import render_terminal
from landesk.server import create_server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="landesk",
        description=(
            "LanDesk — Zero-dependency LAN workbench: RAM-only live clipboard, "
            "streaming file drop, editable snippets, and QR pairing."
        ),
    )
    parser.add_argument("-p", "--port", type=int, default=8899, help="Port to listen on (default: 8899)")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("-d", "--dir", dest="files_dir", default="./landesk-files", help="Directory for shared files (default: ./landesk-files)")
    parser.add_argument("-t", "--token", default=None, help="Custom URL path token (default: random 12-hex token)")
    parser.add_argument("--no-auth", action="store_true", help="Disable URL token prefix (not recommended on shared LANs)")
    parser.add_argument("-s", "--snippets", dest="snippets_path", default=None, help="Optional JSON file to load & persist custom snippets")
    parser.add_argument("--max-upload-mb", type=int, default=None, help="Optional max upload size per file in MB (default: unlimited)")
    parser.add_argument("--no-qr", action="store_true", help="Do not print QR code in terminal")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress per-request access logs")
    parser.add_argument("-V", "--version", action="version", version=f"landesk {__version__}")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    httpd, state = create_server(
        host=args.host,
        port=args.port,
        files_dir=args.files_dir,
        token=args.token,
        no_auth=args.no_auth,
        snippets_path=args.snippets_path,
        max_upload_mb=args.max_upload_mb,
        quiet=args.quiet,
    )

    local_url = f"http://127.0.0.1:{state.port}{state.prefix}/" if state.prefix else f"http://127.0.0.1:{state.port}/"
    lan_url = state.peer_url()

    print("=" * 62)
    print(f"  LanDesk v{__version__}  (Zero-Install LAN Workbench)")
    print("-" * 62)
    print(f"  Local URL   : {local_url}")
    print(f"  LAN URL     : {lan_url}")
    print(f"  Files Dir   : {state.files_dir}")
    print(f"  Snippets    : {state.snippets_path or 'in-memory (pass --snippets file.json to persist)'}")
    if args.no_auth:
        print("  WARNING     : --no-auth enabled! Anyone on your LAN can access root /.")
    print("  Stop        : Ctrl+C")
    print("=" * 62)

    if not args.no_qr:
        try:
            print()
            print(render_terminal(lan_url))
            print("  Scan with phone / tablet on the same Wi-Fi to connect.")
            print()
        except ValueError:
            pass

    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[landesk] Shutting down cleanly.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
