"""Command-line entry point for SendAcorn."""
from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

from sendacorn import __version__
from sendacorn.qr import render_terminal
from sendacorn.server import create_server


def _enable_windows_vt() -> bool:
    """Best-effort enable ANSI escape sequences on Windows consoles."""
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def _can_print_utf8_blocks() -> bool:
    enc = (getattr(sys.stdout, "encoding", None) or "").lower()
    if "utf" in enc:
        return True
    try:
        "█▀▄".encode(enc or "ascii")
        return True
    except (LookupError, UnicodeEncodeError):
        return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sendacorn",
        description=(
            "SendAcorn — Zero-dependency LAN workbench: RAM-only live clipboard, "
            "streaming file drop, editable snippets, and QR pairing."
        ),
    )
    parser.add_argument("-p", "--port", type=int, default=8899, help="Port to listen on (default: 8899)")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument(
        "--lan-ip",
        dest="lan_ip",
        default=None,
        help="Override detected LAN IP for URL & QR code (useful when VPN/TUN is active)",
    )
    parser.add_argument(
        "-d", "--dir", dest="files_dir", default="./sendacorn-files",
        help="Directory for shared files (default: ./sendacorn-files)",
    )
    parser.add_argument(
        "-t", "--token", default=None,
        help="Custom URL path token (default: random 12-hex token)",
    )
    parser.add_argument(
        "--no-auth", action="store_true",
        help="Disable URL token prefix (not recommended on shared LANs)",
    )
    parser.add_argument(
        "-s", "--snippets", dest="snippets_path", default=None,
        help="Optional JSON file to load & persist custom snippets",
    )
    parser.add_argument(
        "--max-upload-mb", type=int, default=None,
        help="Optional max upload size per file in MB (default: unlimited)",
    )
    parser.add_argument("--no-qr", action="store_true", help="Do not print QR code in terminal")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress access logs")
    parser.add_argument("-v", "--verbose", action="store_true", help="Include polling requests in access logs")
    parser.add_argument("-V", "--version", action="version", version=f"sendacorn {__version__}")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        httpd, state = create_server(
            host=args.host,
            port=args.port,
            files_dir=args.files_dir,
            token=args.token,
            no_auth=args.no_auth,
            snippets_path=args.snippets_path,
            max_upload_mb=args.max_upload_mb,
            lan_ip=args.lan_ip,
            quiet=args.quiet,
            verbose=args.verbose,
        )
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"[sendacorn] Error: {exc}\n")
        return 1

    local_url = f"http://127.0.0.1:{state.port}{state.prefix}/" if state.prefix else f"http://127.0.0.1:{state.port}/"
    lan_url = state.peer_url()

    print("=" * 62)
    print(f"  SendAcorn v{__version__}  (Zero-Install LAN Workbench)")
    print("-" * 62)
    print(f"  Local URL   : {local_url}")
    print(f"  LAN URL     : {lan_url}")
    print(f"  Files Dir   : {state.files_dir}")
    print(f"  Snippets    : {state.snippets_path or 'in-memory (pass --snippets file.json to persist)'}")
    if state.max_upload_bytes is not None:
        print(f"  Max Upload  : {args.max_upload_mb} MB per file")
    if args.no_auth:
        print("  WARNING     : --no-auth enabled! Anyone on your LAN can access root /.")
    print("  Stop        : Ctrl+C")
    print("=" * 62)

    if not args.no_qr:
        try:
            use_ascii = not (_enable_windows_vt() and _can_print_utf8_blocks())
            qr_art = render_terminal(lan_url, ascii_only=use_ascii)
            print()
            print(qr_art)
            print("  Scan with phone / tablet on the same Wi-Fi to connect.")
            print()
        except (ValueError, UnicodeEncodeError) as exc:
            sys.stderr.write(f"[sendacorn] Skipping terminal QR: {exc}\n")

    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[sendacorn] Shutting down cleanly.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
