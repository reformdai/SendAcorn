"""Threaded zero-dependency HTTP server and REST APIs for LanDesk."""
from __future__ import annotations

import datetime
import json
import os
import secrets
import socket
import socketserver
import sys
import threading
import time
import urllib.parse
from http import server as http_server
from typing import Any, Dict, List, Optional, Tuple

from landesk import __version__
from landesk.qr import render_svg
from landesk.ui import render_index_html

CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming buffer
MAX_CLIPBOARD_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_SNIPPET_BODY_BYTES = 2 * 1024 * 1024

DEFAULT_SNIPPETS: List[Dict[str, str]] = [
    {
        "id": "demo-lan-ip",
        "tag": "Network",
        "title": "Check local LAN IP (macOS / Linux / Windows)",
        "content": (
            "# macOS\n"
            "ipconfig getifaddr en0\n\n"
            "# Linux / WSL2\n"
            "hostname -I\n\n"
            "# Windows PowerShell\n"
            "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.InterfaceAlias -notmatch 'Loopback'}).IPAddress"
        ),
    },
    {
        "id": "demo-welcome",
        "tag": "Tip",
        "title": "How to use Snippets across devices",
        "content": (
            "1. Click '+ New Snippet' to save frequently used commands, setup steps, or templates.\n"
            "2. Click 'Export JSON' to back up your playbook, or start LanDesk with:\n"
            "   landesk --snippets ./my-snippets.json\n"
            "3. Clipboard text stays strictly in RAM and disappears when LanDesk stops."
        ),
    },
]


def detect_lan_ip() -> str:
    """Return the preferred outbound LAN IPv4 address without external tools."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    return "127.0.0.1"


def safe_filename(raw_name: str) -> str:
    """Sanitize a user-supplied filename to prevent path traversal and hidden files."""
    name = urllib.parse.unquote(raw_name).strip()
    name = os.path.basename(name.replace("\\", "/"))
    if (
        not name
        or name in (".", "..")
        or name.startswith(".")
        or "/" in name
        or "\\" in name
        or "\x00" in name
    ):
        return ""
    return name


class LanDeskState:
    """Thread-safe runtime state for clipboard (RAM-only), files, and snippets."""

    def __init__(
        self,
        files_dir: str,
        prefix: str,
        lan_ip: str,
        port: int,
        snippets_path: Optional[str] = None,
        max_upload_bytes: Optional[int] = None,
    ) -> None:
        self.files_dir = os.path.abspath(files_dir)
        os.makedirs(self.files_dir, exist_ok=True)
        self.prefix = prefix
        self.lan_ip = lan_ip
        self.port = port
        self.snippets_path = os.path.abspath(snippets_path) if snippets_path else None
        self.max_upload_bytes = max_upload_bytes

        self._lock = threading.Lock()
        self._clipboard: Dict[str, Any] = {"text": "", "updated_at": 0, "seq": 0}
        self._snippets: List[Dict[str, str]] = []
        self._snippets_seq: int = 0
        self._load_initial_snippets()

    def _load_initial_snippets(self) -> None:
        if self.snippets_path and os.path.isfile(self.snippets_path):
            try:
                with open(self.snippets_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, list):
                    self._snippets = self._normalize_snippets(raw)
                    return
            except Exception as exc:
                sys.stderr.write(f"[landesk] Warning: failed to load snippets from {self.snippets_path}: {exc}\n")
        self._snippets = [dict(item) for item in DEFAULT_SNIPPETS]

    @staticmethod
    def _normalize_snippets(items: List[Any]) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title", "")).strip()
            content = str(item.get("content", ""))
            if not title and not content:
                continue
            sid = str(item.get("id", "")).strip() or secrets.token_hex(6)
            tag = str(item.get("tag", "General")).strip() or "General"
            out.append({"id": sid, "tag": tag[:24], "title": (title or "Untitled")[:120], "content": content})
        return out

    def _persist_snippets_locked(self) -> None:
        if not self.snippets_path:
            return
        os.makedirs(os.path.dirname(self.snippets_path), exist_ok=True)
        tmp = f"{self.snippets_path}.{secrets.token_hex(4)}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._snippets, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.snippets_path)

    # ---- Clipboard (strictly RAM-only) ----
    def get_clipboard(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._clipboard)

    def set_clipboard(self, text: str) -> Dict[str, Any]:
        with self._lock:
            self._clipboard["text"] = text
            self._clipboard["updated_at"] = int(time.time())
            self._clipboard["seq"] += 1
            return dict(self._clipboard)

    # ---- Snippets ----
    def get_snippets(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "snippets": [dict(s) for s in self._snippets],
                "seq": self._snippets_seq,
                "persisted": bool(self.snippets_path),
            }

    def add_snippet(self, tag: str, title: str, content: str) -> Dict[str, str]:
        item = {
            "id": secrets.token_hex(6),
            "tag": (tag.strip() or "General")[:24],
            "title": (title.strip() or "Untitled")[:120],
            "content": content,
        }
        with self._lock:
            self._snippets.insert(0, item)
            self._snippets_seq += 1
            self._persist_snippets_locked()
        return item

    def update_snippet(self, sid: str, tag: str, title: str, content: str) -> Optional[Dict[str, str]]:
        with self._lock:
            for item in self._snippets:
                if item["id"] == sid:
                    item["tag"] = (tag.strip() or "General")[:24]
                    item["title"] = (title.strip() or "Untitled")[:120]
                    item["content"] = content
                    self._snippets_seq += 1
                    self._persist_snippets_locked()
                    return dict(item)
        return None

    def delete_snippet(self, sid: str) -> bool:
        with self._lock:
            before = len(self._snippets)
            self._snippets = [s for s in self._snippets if s["id"] != sid]
            if len(self._snippets) != before:
                self._snippets_seq += 1
                self._persist_snippets_locked()
                return True
        return False

    def import_snippets(self, raw_items: List[Any], replace: bool = False) -> Dict[str, Any]:
        cleaned = self._normalize_snippets(raw_items)
        with self._lock:
            if replace:
                self._snippets = cleaned
            else:
                existing_ids = {s["id"] for s in self._snippets}
                for item in cleaned:
                    if item["id"] in existing_ids:
                        item["id"] = secrets.token_hex(6)
                    self._snippets.append(item)
                    existing_ids.add(item["id"])
            self._snippets_seq += 1
            self._persist_snippets_locked()
            return {"count": len(self._snippets), "imported": len(cleaned), "seq": self._snippets_seq}

    # ---- Files ----
    def list_files(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        if not os.path.isdir(self.files_dir):
            return items
        for name in os.listdir(self.files_dir):
            if name.startswith(".") or name.endswith(".part"):
                continue
            full = os.path.join(self.files_dir, name)
            if not os.path.isfile(full):
                continue
            try:
                st = os.stat(full)
            except OSError:
                continue
            items.append(
                {
                    "name": name,
                    "size": st.st_size,
                    "mtime": int(st.st_mtime),
                    "mtime_str": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                }
            )
        items.sort(key=lambda x: x["mtime"], reverse=True)
        return items

    def peer_url(self, host_header: Optional[str] = None) -> str:
        """Build the best LAN-reachable URL for QR code display."""
        host = (host_header or "").strip()
        if host and not host.startswith(("127.0.0.1", "localhost", "[::1]")):
            base = f"http://{host}"
        else:
            base = f"http://{self.lan_ip}:{self.port}"
        return f"{base}{self.prefix}/" if self.prefix else f"{base}/"


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http_server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _make_handler(state: LanDeskState, quiet: bool = False):
    prefix = state.prefix  # "" when --no-auth, else "/s/<token>"

    class LanDeskHandler(http_server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            if not quiet:
                sys.stdout.write(f"[landesk] {self.address_string()} - {format % args}\n")
                sys.stdout.flush()

        def _send_bytes(self, code: int, content_type: str, body: bytes, extra_headers: Optional[Dict[str, str]] = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, obj: Any) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(code, "application/json; charset=utf-8", body)

        def _read_json(self, max_bytes: int) -> Optional[Any]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length"})
                return None
            if length > max_bytes:
                self._send_json(413, {"error": "Payload too large"})
                return None
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"error": "Invalid JSON body"})
                return None

        def _strip_prefix(self, raw_path: str) -> Optional[str]:
            if not prefix:
                return raw_path
            if raw_path == prefix:
                return "/"
            if raw_path.startswith(prefix + "/"):
                return raw_path[len(prefix) :]
            return None

        def do_GET(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")
                return

            if sub == "/":
                lan_url = state.peer_url(self.headers.get("Host"))
                body = render_index_html(prefix=prefix, lan_url=lan_url, version=__version__)
                self._send_bytes(200, "text/html; charset=utf-8", body)
                return

            if sub == "/api/info":
                lan_url = state.peer_url(self.headers.get("Host"))
                self._send_json(
                    200,
                    {
                        "version": __version__,
                        "lan_url": lan_url,
                        "max_upload_bytes": state.max_upload_bytes,
                        "snippets_persisted": bool(state.snippets_path),
                    },
                )
                return

            if sub == "/api/qr.svg":
                lan_url = state.peer_url(self.headers.get("Host"))
                svg = render_svg(lan_url).encode("utf-8")
                self._send_bytes(200, "image/svg+xml; charset=utf-8", svg)
                return

            if sub == "/api/clip":
                self._send_json(200, state.get_clipboard())
                return

            if sub == "/api/snippets":
                self._send_json(200, state.get_snippets())
                return

            if sub == "/api/files":
                self._send_json(200, {"files": state.list_files()})
                return

            if sub.startswith("/api/files/"):
                fname = safe_filename(sub[len("/api/files/") :])
                if not fname:
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                full = os.path.join(state.files_dir, fname)
                if not os.path.isfile(full):
                    self._send_json(404, {"error": "File not found"})
                    return
                size = os.path.getsize(full)
                encoded = urllib.parse.quote(fname)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{encoded}")
                self.send_header("Content-Length", str(size))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with open(full, "rb") as f:
                    while True:
                        chunk = f.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        try:
                            self.wfile.write(chunk)
                        except BrokenPipeError:
                            break
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

        def do_POST(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")
                return

            if sub == "/api/clip":
                payload = self._read_json(MAX_CLIPBOARD_BYTES)
                if payload is None or not isinstance(payload, dict):
                    if payload is not None:
                        self._send_json(400, {"error": "Expected JSON object"})
                    return
                res = state.set_clipboard(str(payload.get("text", "")))
                self._send_json(200, res)
                return

            if sub == "/api/snippets":
                payload = self._read_json(MAX_SNIPPET_BODY_BYTES)
                if payload is None or not isinstance(payload, dict):
                    if payload is not None:
                        self._send_json(400, {"error": "Expected JSON object"})
                    return
                item = state.add_snippet(
                    tag=str(payload.get("tag", "General")),
                    title=str(payload.get("title", "")),
                    content=str(payload.get("content", "")),
                )
                self._send_json(201, item)
                return

            if sub == "/api/snippets/import":
                payload = self._read_json(MAX_SNIPPET_BODY_BYTES)
                if payload is None:
                    return
                if isinstance(payload, list):
                    raw_items, replace = payload, False
                elif isinstance(payload, dict) and isinstance(payload.get("snippets"), list):
                    raw_items = payload["snippets"]
                    replace = bool(payload.get("replace", False))
                else:
                    self._send_json(400, {"error": "Expected JSON array or {snippets: [...]}"})
                    return
                res = state.import_snippets(raw_items, replace=replace)
                self._send_json(200, res)
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

        def do_PUT(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")
                return

            if sub.startswith("/api/snippets/"):
                sid = urllib.parse.unquote(sub[len("/api/snippets/") :]).strip()
                payload = self._read_json(MAX_SNIPPET_BODY_BYTES)
                if payload is None or not isinstance(payload, dict):
                    if payload is not None:
                        self._send_json(400, {"error": "Expected JSON object"})
                    return
                updated = state.update_snippet(
                    sid=sid,
                    tag=str(payload.get("tag", "General")),
                    title=str(payload.get("title", "")),
                    content=str(payload.get("content", "")),
                )
                if updated is None:
                    self._send_json(404, {"error": "Snippet not found"})
                else:
                    self._send_json(200, updated)
                return

            if sub.startswith("/api/files/"):
                fname = safe_filename(sub[len("/api/files/") :])
                if not fname:
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                length_hdr = self.headers.get("Content-Length")
                if length_hdr is None:
                    self._send_json(411, {"error": "Content-Length required"})
                    return
                try:
                    remaining = int(length_hdr)
                except ValueError:
                    self._send_json(400, {"error": "Invalid Content-Length"})
                    return
                if remaining < 0:
                    self._send_json(400, {"error": "Invalid Content-Length"})
                    return
                if state.max_upload_bytes is not None and remaining > state.max_upload_bytes:
                    self.close_connection = True
                    body = json.dumps({"error": "File exceeds max upload limit"}).encode("utf-8")
                    self._send_bytes(413, "application/json; charset=utf-8", body, {"Connection": "close"})
                    return

                os.makedirs(state.files_dir, exist_ok=True)
                dest = os.path.join(state.files_dir, fname)
                part = f"{dest}.{secrets.token_hex(4)}.part"
                try:
                    with open(part, "wb") as f:
                        while remaining > 0:
                            chunk = self.rfile.read(min(CHUNK_SIZE, remaining))
                            if not chunk:
                                raise IOError("Unexpected EOF during upload")
                            f.write(chunk)
                            remaining -= len(chunk)
                    os.replace(part, dest)
                except Exception as exc:
                    if os.path.exists(part):
                        try:
                            os.remove(part)
                        except OSError:
                            pass
                    self._send_json(500, {"error": f"Upload failed: {exc}"})
                    return

                self._send_json(200, {"ok": True, "name": fname, "size": os.path.getsize(dest)})
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

        def do_DELETE(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")
                return

            if sub.startswith("/api/snippets/"):
                sid = urllib.parse.unquote(sub[len("/api/snippets/") :]).strip()
                if state.delete_snippet(sid):
                    self._send_json(200, {"ok": True, "deleted": sid})
                else:
                    self._send_json(404, {"error": "Snippet not found"})
                return

            if sub.startswith("/api/files/"):
                fname = safe_filename(sub[len("/api/files/") :])
                if not fname:
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                full = os.path.join(state.files_dir, fname)
                if not os.path.isfile(full):
                    self._send_json(404, {"error": "File not found"})
                    return
                os.remove(full)
                self._send_json(200, {"ok": True, "deleted": fname})
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

    return LanDeskHandler


def create_server(
    host: str = "0.0.0.0",
    port: int = 8899,
    files_dir: str = "./landesk-files",
    token: Optional[str] = None,
    no_auth: bool = False,
    snippets_path: Optional[str] = None,
    max_upload_mb: Optional[int] = None,
    lan_ip: Optional[str] = None,
    quiet: bool = False,
) -> Tuple[ThreadingHTTPServer, LanDeskState]:
    """Instantiate a configured LanDesk HTTP server without starting serve_forever()."""
    if no_auth:
        prefix = ""
    else:
        tok = (token or secrets.token_hex(6)).strip().strip("/")
        prefix = f"/s/{tok}"

    detected_ip = lan_ip or detect_lan_ip()
    max_bytes = (max_upload_mb * 1024 * 1024) if max_upload_mb else None
    state = LanDeskState(
        files_dir=files_dir,
        prefix=prefix,
        lan_ip=detected_ip,
        port=port,
        snippets_path=snippets_path,
        max_upload_bytes=max_bytes,
    )
    handler_cls = _make_handler(state, quiet=quiet)
    httpd = ThreadingHTTPServer((host, port), handler_cls)
    actual_port = httpd.server_address[1]
    state.port = actual_port
    return httpd, state
