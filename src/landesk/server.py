"""Threaded zero-dependency HTTP server and REST APIs for LanDesk."""
from __future__ import annotations

import datetime
import ipaddress
import json
import os
import re
import secrets
import socket
import socketserver
import sys
import threading
import time
import urllib.parse
from http import server as http_server
from typing import Any, Dict, List, Optional, Set, Tuple

from landesk import __version__
from landesk.qr import render_svg
from landesk.ui import render_index_html

CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming buffer
MAX_CLIPBOARD_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_SNIPPET_BODY_BYTES = 2 * 1024 * 1024
MAX_CLIPS = 50
MAX_FILENAME_BYTES = 200
CLIENT_ONLINE_SECONDS = 15
CLIENT_TTL_SECONDS = 600

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_VALID_HOST_RE = re.compile(
    r"^(?:\[[0-9A-Fa-f:]+\]|[A-Za-z0-9.-]{1,64})(?::[0-9]{1,5})?$"
)
_WIN_ILLEGAL_CHARS = set('<>:"|?*')
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_QUIET_POLL_PATHS = frozenset(
    {"/api/state", "/api/clip", "/api/files", "/api/snippets", "/api/info"}
)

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
            "2. Click 'Export' to back up your playbook, or start LanDesk with:\n"
            "   landesk --snippets ./my-snippets.json\n"
            "3. Clipboard text stays strictly in RAM and disappears when LanDesk stops."
        ),
    },
]


def _ip_priority(ip_str: str) -> int:
    """Rank candidate IPv4 addresses so real LAN subnets beat VPN/TUN/link-local ones."""
    try:
        addr = ipaddress.IPv4Address(ip_str)
    except ValueError:
        return 0
    if addr.is_loopback or addr.is_unspecified:
        return 0
    # Fake-IP proxy TUN pools (Clash/Surge default 198.18.0.0/15)
    if addr in ipaddress.IPv4Network("198.18.0.0/15"):
        return 1
    if addr.is_link_local:
        return 2
    # Carrier-grade NAT / Tailscale (100.64.0.0/10)
    if addr in ipaddress.IPv4Network("100.64.0.0/10"):
        return 3
    if addr in ipaddress.IPv4Network("192.168.0.0/16"):
        return 6
    if addr in ipaddress.IPv4Network("172.16.0.0/12"):
        return 5
    if addr in ipaddress.IPv4Network("10.0.0.0/8"):
        return 4
    return 3


def detect_lan_ip() -> str:
    """Return the preferred outbound LAN IPv4 address without external tools."""
    candidates: List[str] = []
    for target in (
        ("192.168.255.255", 1),
        ("10.255.255.255", 1),
        ("172.31.255.255", 1),
        ("8.8.8.8", 80),
    ):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                candidates.append(ip)
        except OSError:
            pass
        finally:
            sock.close()

    try:
        host_ip = socket.gethostbyname(socket.gethostname())
        if host_ip and not host_ip.startswith("127."):
            candidates.append(host_ip)
    except OSError:
        pass

    if candidates:
        candidates.sort(key=_ip_priority, reverse=True)
        return candidates[0]
    return "127.0.0.1"


def safe_filename(raw_name: str) -> str:
    """Sanitize a user-supplied filename to prevent traversal, hidden files, and OS traps."""
    name = urllib.parse.unquote(raw_name).strip()
    name = os.path.basename(name.replace("\\", "/")).strip()
    if (
        not name
        or name in (".", "..")
        or name.startswith(".")
        or name.endswith(".")
        or "/" in name
        or "\\" in name
        or any(ord(ch) < 32 or ord(ch) == 127 or ch in _WIN_ILLEGAL_CHARS for ch in name)
    ):
        return ""
    stem = name.split(".", 1)[0].upper()
    if stem in _WIN_RESERVED_NAMES:
        return ""
    if len(name.encode("utf-8")) > MAX_FILENAME_BYTES:
        return ""
    return name


def _split_ext(name: str) -> Tuple[str, str]:
    """Split filename keeping compound archive suffixes like .tar.gz intact."""
    lower = name.lower()
    for suffix in (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst"):
        if lower.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)], name[-len(suffix) :]
    dot = name.rfind(".")
    if dot > 0:
        return name[:dot], name[dot:]
    return name, ""


def _truncate_utf8(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore").rstrip(" .")


def _infer_device_label(user_agent: str, remote_ip: str) -> str:
    ua = user_agent or ""
    if "iPhone" in ua:
        os_name = "iPhone"
    elif "iPad" in ua:
        os_name = "iPad"
    elif "Android" in ua:
        os_name = "Android"
    elif "Macintosh" in ua or "Mac OS" in ua:
        os_name = "Mac"
    elif "Windows" in ua:
        os_name = "Windows"
    elif "Linux" in ua:
        os_name = "Linux"
    else:
        os_name = "Device"

    if "Edg/" in ua:
        browser = "Edge"
    elif "Firefox/" in ua:
        browser = "Firefox"
    elif "Chrome/" in ua or "CriOS/" in ua:
        browser = "Chrome"
    elif "Safari/" in ua:
        browser = "Safari"
    else:
        browser = ""

    if remote_ip in ("127.0.0.1", "::1"):
        return f"{os_name} · Local" if os_name != "Device" else "Local"
    return f"{os_name} · {browser}" if browser else os_name


class LanDeskState:
    """Thread-safe runtime state for clipboard (RAM-only), files, snippets, and clients."""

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
        self._real_files_dir = os.path.realpath(self.files_dir)
        self.prefix = prefix
        self.lan_ip = lan_ip
        self.port = port
        self.snippets_path = os.path.abspath(snippets_path) if snippets_path else None
        self.max_upload_bytes = max_upload_bytes
        self.session_id = secrets.token_hex(6)

        self._lock = threading.Lock()
        self._clips: List[Dict[str, Any]] = []
        self._clip_seq: int = 0
        self._clip_updated_at: int = 0
        self._snippets: List[Dict[str, str]] = []
        self._snippets_seq: int = 0
        self._inflight_names: Set[str] = set()
        self._file_meta: Dict[str, Dict[str, Any]] = {}
        self._clients: Dict[str, Dict[str, Any]] = {}
        self._load_initial_snippets()

    def _load_initial_snippets(self) -> None:
        if self.snippets_path and os.path.exists(self.snippets_path):
            try:
                with open(self.snippets_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
            except Exception as exc:
                raise ValueError(
                    f"Failed to load snippets from '{self.snippets_path}': {exc}. "
                    "Fix the JSON syntax or pass a different --snippets path (refusing to overwrite)."
                ) from exc
            if not isinstance(raw, list):
                raise ValueError(
                    f"Snippets file '{self.snippets_path}' must contain a JSON array."
                )
            self._snippets = self._normalize_snippets(raw)
            return
        self._snippets = [dict(item) for item in DEFAULT_SNIPPETS]

    @staticmethod
    def _normalize_snippets(items: List[Any]) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        seen: Set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title", "")).strip()
            content = str(item.get("content", ""))
            if not title and not content:
                continue
            raw_id = str(item.get("id", "")).strip()
            sid = raw_id if (_SAFE_ID_RE.match(raw_id) and raw_id not in seen) else secrets.token_hex(6)
            seen.add(sid)
            tag = str(item.get("tag", "General")).strip() or "General"
            out.append({"id": sid, "tag": tag[:24], "title": (title or "Untitled")[:120], "content": content})
        return out

    def _persist_snippets_locked(self) -> None:
        if not self.snippets_path:
            return
        parent = os.path.dirname(self.snippets_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = f"{self.snippets_path}.{secrets.token_hex(4)}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._snippets, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.snippets_path)
        except Exception:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            raise

    # ---- Client presence (RAM-only) ----
    def touch_client(self, client_id: str, label: str, remote_ip: str) -> None:
        now = time.time()
        clean_id = (client_id or "").strip()[:32]
        if not clean_id or not _SAFE_ID_RE.match(clean_id):
            clean_id = f"ip-{remote_ip}"
        clean_label = (label or "").strip()[:48] or _infer_device_label("", remote_ip)
        is_host = remote_ip in ("127.0.0.1", "::1")
        with self._lock:
            self._clients[clean_id] = {
                "id": clean_id,
                "label": clean_label,
                "ip": remote_ip,
                "is_host": is_host,
                "last_seen": now,
            }
            stale = [k for k, v in self._clients.items() if now - v["last_seen"] > CLIENT_TTL_SECONDS]
            for k in stale:
                del self._clients[k]

    def list_devices(self) -> List[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            items = []
            for v in self._clients.values():
                age = max(0, int(now - v["last_seen"]))
                items.append(
                    {
                        "id": v["id"],
                        "label": v["label"],
                        "is_host": v["is_host"],
                        "online": age <= CLIENT_ONLINE_SECONDS,
                        "last_seen_ago": age,
                    }
                )
        items.sort(key=lambda d: (not d["online"], not d["is_host"], d["last_seen_ago"]))
        return items

    # ---- Clipboard (strictly RAM-only) ----
    def get_clipboard(self, include_items: bool = True) -> Dict[str, Any]:
        with self._lock:
            latest = self._clips[0]["text"] if self._clips else ""
            res: Dict[str, Any] = {
                "text": latest,
                "updated_at": self._clip_updated_at,
                "seq": self._clip_seq,
                "session_id": self.session_id,
                "count": len(self._clips),
            }
            if include_items:
                res["items"] = [dict(c) for c in self._clips]
            return res

    def set_clipboard(self, text: str, device: str = "", clear: bool = False) -> Dict[str, Any]:
        now = int(time.time())
        clean_dev = (device or "").strip()[:48]
        with self._lock:
            if clear or text == "":
                self._clips = []
                self._clip_updated_at = now
                self._clip_seq += 1
                return {
                    "text": "",
                    "updated_at": self._clip_updated_at,
                    "seq": self._clip_seq,
                    "session_id": self.session_id,
                    "count": 0,
                    "items": [],
                }
            item = {
                "id": secrets.token_hex(6),
                "text": text,
                "device": clean_dev,
                "created_at": now,
            }
            self._clips.insert(0, item)
            if len(self._clips) > MAX_CLIPS:
                del self._clips[MAX_CLIPS:]
            self._clip_updated_at = now
            self._clip_seq += 1
            return {
                "text": text,
                "updated_at": self._clip_updated_at,
                "seq": self._clip_seq,
                "session_id": self.session_id,
                "count": len(self._clips),
                "item": dict(item),
                "items": [dict(c) for c in self._clips],
            }

    def delete_clip(self, cid: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            before = len(self._clips)
            self._clips = [c for c in self._clips if c["id"] != cid]
            if len(self._clips) == before:
                return None
            self._clip_updated_at = int(time.time())
            self._clip_seq += 1
            latest = self._clips[0]["text"] if self._clips else ""
            return {
                "ok": True,
                "deleted": cid,
                "text": latest,
                "seq": self._clip_seq,
                "session_id": self.session_id,
                "count": len(self._clips),
            }

    # ---- Snippets ----
    def get_snippets(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "snippets": [dict(s) for s in self._snippets],
                "seq": self._snippets_seq,
                "persisted": bool(self.snippets_path),
            }

    def get_snippets_meta(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "seq": self._snippets_seq,
                "count": len(self._snippets),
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
        return dict(item)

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
    def resolve_safe_file(self, fname: str) -> Optional[str]:
        """Return absolute path inside files_dir, rejecting symlinks and path escapes."""
        full = os.path.join(self.files_dir, fname)
        if os.path.islink(full):
            return None
        try:
            real_target = os.path.realpath(full)
            if os.path.commonpath([self._real_files_dir, real_target]) != self._real_files_dir:
                return None
        except ValueError:
            return None
        return full

    def reserve_upload_name(self, fname: str, overwrite: bool = False) -> Tuple[str, bool]:
        """Pick a collision-free filename under lock and reserve it until upload finishes."""
        with self._lock:
            os.makedirs(self.files_dir, exist_ok=True)
            if overwrite:
                self._inflight_names.add(fname.lower())
                return fname, False
            existing = {n.lower() for n in os.listdir(self.files_dir)} | self._inflight_names
            if fname.lower() not in existing:
                self._inflight_names.add(fname.lower())
                return fname, False
            stem, ext = _split_ext(fname)
            ext_bytes = len(ext.encode("utf-8"))
            idx = 1
            while True:
                suffix = f" ({idx})"
                max_stem = max(1, MAX_FILENAME_BYTES - ext_bytes - len(suffix.encode("utf-8")))
                cand = f"{_truncate_utf8(stem, max_stem)}{suffix}{ext}"
                if cand.lower() not in existing:
                    self._inflight_names.add(cand.lower())
                    return cand, True
                idx += 1

    def release_upload_name(self, fname: str) -> None:
        with self._lock:
            self._inflight_names.discard(fname.lower())

    def record_file_meta(self, fname: str, device: str = "", renamed: bool = False) -> None:
        with self._lock:
            self._file_meta[fname] = {"device": (device or "").strip()[:48], "renamed": bool(renamed)}

    def clear_file_meta(self, fname: str) -> None:
        with self._lock:
            self._file_meta.pop(fname, None)

    def list_files(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        if not os.path.isdir(self.files_dir):
            return items
        with self._lock:
            meta_snap = dict(self._file_meta)
        try:
            entries = os.listdir(self.files_dir)
        except OSError:
            return items
        for name in entries:
            if name.startswith(".") or name.endswith(".part"):
                continue
            full = os.path.join(self.files_dir, name)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            try:
                st = os.stat(full)
            except OSError:
                continue
            meta = meta_snap.get(name, {})
            items.append(
                {
                    "name": name,
                    "size": st.st_size,
                    "mtime": int(st.st_mtime),
                    "mtime_str": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "device": meta.get("device", ""),
                    "renamed": bool(meta.get("renamed", False)),
                }
            )
        items.sort(key=lambda x: (x["mtime"], x["name"]), reverse=True)
        return items

    def peer_url(self, host_header: Optional[str] = None) -> str:
        """Build a validated LAN-reachable URL for QR code display."""
        host = (host_header or "").strip()
        if (
            host
            and len(host) <= 80
            and _VALID_HOST_RE.match(host)
            and not host.lower().startswith(("127.0.0.1", "localhost", "[::1]", "0.0.0.0"))
        ):
            base = f"http://{host}"
        else:
            base = f"http://{self.lan_ip}:{self.port}"
        return f"{base}{self.prefix}/" if self.prefix else f"{base}/"


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http_server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _make_handler(state: LanDeskState, quiet: bool = False, verbose: bool = False):
    prefix = state.prefix  # "" when --no-auth, else "/s/<token>"
    csp_header = (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
        "base-uri 'none'; frame-ancestors 'none'"
    )

    class LanDeskHandler(http_server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 30

        def log_message(self, format: str, *args: Any) -> None:
            if quiet:
                return
            if not verbose and self.command == "GET":
                sub = self._strip_prefix(urllib.parse.urlsplit(self.path).path)
                if sub in _QUIET_POLL_PATHS:
                    return
            sys.stdout.write(f"[landesk] {self.address_string()} - {format % args}\n")
            sys.stdout.flush()

        def _client_info(self) -> Tuple[str, str]:
            remote_ip = self.client_address[0] if self.client_address else ""
            cid = (self.headers.get("X-LanDesk-Client") or "").strip()
            custom_label = urllib.parse.unquote((self.headers.get("X-LanDesk-Device") or "").strip())
            label = custom_label or _infer_device_label(self.headers.get("User-Agent", ""), remote_ip)
            return cid, label

        def _record_presence(self) -> str:
            remote_ip = self.client_address[0] if self.client_address else ""
            cid, label = self._client_info()
            if cid or self.headers.get("User-Agent"):
                state.touch_client(cid, label, remote_ip)
            return label

        def _send_bytes(
            self,
            code: int,
            content_type: str,
            body: bytes,
            extra_headers: Optional[Dict[str, str]] = None,
        ) -> None:
            try:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                self.close_connection = True

        def _send_json(self, code: int, obj: Any, extra_headers: Optional[Dict[str, str]] = None) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(code, "application/json; charset=utf-8", body, extra_headers)

        def _check_origin(self) -> bool:
            """Block cross-origin browser writes (CSRF defense under --no-auth / fixed token)."""
            origin = (self.headers.get("Origin") or "").strip()
            if not origin:
                return True
            host = (self.headers.get("Host") or "").strip().lower()
            parsed = urllib.parse.urlsplit(origin)
            if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != host:
                self._send_json(403, {"error": "Cross-origin request blocked"})
                return False
            return True

        def _read_json(self, max_bytes: int) -> Optional[Any]:
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                self.close_connection = True
                self._send_json(
                    415,
                    {"error": "Content-Type must be application/json"},
                    {"Connection": "close"},
                )
                return None
            if self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                self._send_json(411, {"error": "Content-Length required"}, {"Connection": "close"})
                return None
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.close_connection = True
                self._send_json(400, {"error": "Invalid Content-Length"}, {"Connection": "close"})
                return None
            if length < 0:
                self.close_connection = True
                self._send_json(400, {"error": "Invalid Content-Length"}, {"Connection": "close"})
                return None
            if length > max_bytes:
                self.close_connection = True
                self._send_json(413, {"error": "Payload too large"}, {"Connection": "close"})
                return None
            try:
                raw = self.rfile.read(length)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                self.close_connection = True
                return None
            if len(raw) < length:
                self.close_connection = True
                self._send_json(400, {"error": "Incomplete request body"}, {"Connection": "close"})
                return None
            try:
                return json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"error": "Invalid JSON body"})
                return None

        def _strip_prefix(self, raw_path: str) -> Optional[str]:
            if not prefix:
                return raw_path
            if len(raw_path) == len(prefix) and secrets.compare_digest(raw_path, prefix):
                return "/"
            expected = prefix + "/"
            if len(raw_path) >= len(expected) and secrets.compare_digest(raw_path[: len(expected)], expected):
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
                self._send_bytes(200, "text/html; charset=utf-8", body, {"Content-Security-Policy": csp_header})
                return

            if sub == "/api/info":
                self._record_presence()
                lan_url = state.peer_url(self.headers.get("Host"))
                self._send_json(
                    200,
                    {
                        "version": __version__,
                        "session_id": state.session_id,
                        "lan_url": lan_url,
                        "max_upload_bytes": state.max_upload_bytes,
                        "max_clipboard_bytes": MAX_CLIPBOARD_BYTES,
                        "snippets_persisted": bool(state.snippets_path),
                        "devices": state.list_devices(),
                    },
                )
                return

            if sub == "/api/state":
                self._record_presence()
                qs = urllib.parse.parse_qs(parsed.query)
                client_clip_seq = None
                try:
                    if "clip_seq" in qs:
                        client_clip_seq = int(qs["clip_seq"][0])
                except ValueError:
                    client_clip_seq = None
                clip_summary = state.get_clipboard(include_items=False)
                if client_clip_seq is None or client_clip_seq != clip_summary["seq"]:
                    clip_payload = state.get_clipboard(include_items=True)
                else:
                    clip_payload = dict(clip_summary, unchanged=True)
                self._send_json(
                    200,
                    {
                        "version": __version__,
                        "session_id": state.session_id,
                        "lan_url": state.peer_url(self.headers.get("Host")),
                        "max_upload_bytes": state.max_upload_bytes,
                        "max_clipboard_bytes": MAX_CLIPBOARD_BYTES,
                        "clip": clip_payload,
                        "files": state.list_files(),
                        "snippets": state.get_snippets_meta(),
                        "devices": state.list_devices(),
                    },
                )
                return

            if sub == "/api/qr.svg":
                lan_url = state.peer_url(self.headers.get("Host"))
                try:
                    svg = render_svg(lan_url).encode("utf-8")
                except ValueError:
                    self._send_json(422, {"error": "LAN URL exceeds QR code capacity (max 134 bytes)"})
                    return
                self._send_bytes(200, "image/svg+xml; charset=utf-8", svg)
                return

            if sub == "/api/clip":
                self._record_presence()
                self._send_json(200, state.get_clipboard(include_items=True))
                return

            if sub == "/api/snippets":
                self._record_presence()
                self._send_json(200, state.get_snippets())
                return

            if sub == "/api/files":
                self._record_presence()
                self._send_json(200, {"files": state.list_files()})
                return

            if sub.startswith("/api/files/"):
                fname = safe_filename(sub[len("/api/files/") :])
                if not fname:
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                full = state.resolve_safe_file(fname)
                if full is None:
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                try:
                    f = open(full, "rb")
                except FileNotFoundError:
                    self._send_json(404, {"error": "File not found"})
                    return
                except IsADirectoryError:
                    self._send_json(404, {"error": "File not found"})
                    return
                except OSError:
                    self._send_json(500, {"error": "Failed to open file"})
                    return
                try:
                    size = os.fstat(f.fileno()).st_size
                    encoded = urllib.parse.quote(fname)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{encoded}")
                    self.send_header("Content-Length", str(size))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Referrer-Policy", "no-referrer")
                    self.end_headers()
                    while True:
                        chunk = f.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                    self.close_connection = True
                finally:
                    f.close()
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

        def do_POST(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")
                return
            if not self._check_origin():
                return

            if sub == "/api/clip":
                device_label = self._record_presence()
                payload = self._read_json(MAX_CLIPBOARD_BYTES)
                if payload is None or not isinstance(payload, dict):
                    if payload is not None:
                        self._send_json(400, {"error": "Expected JSON object"})
                    return
                dev = str(payload.get("device") or device_label)
                res = state.set_clipboard(
                    str(payload.get("text", "")),
                    device=dev,
                    clear=bool(payload.get("clear", False)),
                )
                self._send_json(200, res)
                return

            if sub == "/api/snippets":
                self._record_presence()
                payload = self._read_json(MAX_SNIPPET_BODY_BYTES)
                if payload is None or not isinstance(payload, dict):
                    if payload is not None:
                        self._send_json(400, {"error": "Expected JSON object"})
                    return
                try:
                    item = state.add_snippet(
                        tag=str(payload.get("tag", "General")),
                        title=str(payload.get("title", "")),
                        content=str(payload.get("content", "")),
                    )
                except OSError:
                    self._send_json(500, {"error": "Failed to persist snippets"})
                    return
                self._send_json(201, item)
                return

            if sub == "/api/snippets/import":
                self._record_presence()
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
                try:
                    res = state.import_snippets(raw_items, replace=replace)
                except OSError:
                    self._send_json(500, {"error": "Failed to persist snippets"})
                    return
                self._send_json(200, res)
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

        def do_PUT(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")
                return
            if not self._check_origin():
                return

            if sub.startswith("/api/snippets/"):
                self._record_presence()
                sid = urllib.parse.unquote(sub[len("/api/snippets/") :]).strip()
                payload = self._read_json(MAX_SNIPPET_BODY_BYTES)
                if payload is None or not isinstance(payload, dict):
                    if payload is not None:
                        self._send_json(400, {"error": "Expected JSON object"})
                    return
                try:
                    updated = state.update_snippet(
                        sid=sid,
                        tag=str(payload.get("tag", "General")),
                        title=str(payload.get("title", "")),
                        content=str(payload.get("content", "")),
                    )
                except OSError:
                    self._send_json(500, {"error": "Failed to persist snippets"})
                    return
                if updated is None:
                    self._send_json(404, {"error": "Snippet not found"})
                else:
                    self._send_json(200, updated)
                return

            if sub.startswith("/api/files/"):
                device_label = self._record_presence()
                fname = safe_filename(sub[len("/api/files/") :])
                if not fname:
                    self.close_connection = True
                    self._send_json(400, {"error": "Invalid filename"}, {"Connection": "close"})
                    return
                if self.headers.get("Transfer-Encoding"):
                    self.close_connection = True
                    self._send_json(411, {"error": "Content-Length required"}, {"Connection": "close"})
                    return
                length_hdr = self.headers.get("Content-Length")
                if length_hdr is None:
                    self.close_connection = True
                    self._send_json(411, {"error": "Content-Length required"}, {"Connection": "close"})
                    return
                try:
                    remaining = int(length_hdr)
                except ValueError:
                    self.close_connection = True
                    self._send_json(400, {"error": "Invalid Content-Length"}, {"Connection": "close"})
                    return
                if remaining < 0:
                    self.close_connection = True
                    self._send_json(400, {"error": "Invalid Content-Length"}, {"Connection": "close"})
                    return
                if state.max_upload_bytes is not None and remaining > state.max_upload_bytes:
                    self.close_connection = True
                    self._send_json(
                        413,
                        {"error": "File exceeds max upload limit"},
                        {"Connection": "close"},
                    )
                    return

                qs = urllib.parse.parse_qs(parsed.query)
                overwrite = qs.get("conflict", ["rename"])[0] == "overwrite"
                final_name, renamed = state.reserve_upload_name(fname, overwrite=overwrite)
                dest = state.resolve_safe_file(final_name)
                if dest is None:
                    state.release_upload_name(final_name)
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                part = f"{dest}.{secrets.token_hex(4)}.part"
                written = 0
                client_aborted = False
                try:
                    with open(part, "wb") as f:
                        while remaining > 0:
                            try:
                                chunk = self.rfile.read(min(CHUNK_SIZE, remaining))
                            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                                client_aborted = True
                                raise
                            if not chunk:
                                client_aborted = True
                                raise EOFError("Unexpected EOF during upload")
                            f.write(chunk)
                            written += len(chunk)
                            remaining -= len(chunk)
                    os.replace(part, dest)
                    state.record_file_meta(final_name, device=device_label, renamed=renamed)
                except Exception as exc:
                    if os.path.exists(part):
                        try:
                            os.remove(part)
                        except OSError:
                            pass
                    self.close_connection = True
                    if not client_aborted:
                        if not quiet:
                            sys.stderr.write(f"[landesk] Upload error ({final_name}): {exc}\n")
                        self._send_json(500, {"error": "Upload failed"}, {"Connection": "close"})
                    return
                finally:
                    state.release_upload_name(final_name)

                self._send_json(
                    200,
                    {
                        "ok": True,
                        "name": final_name,
                        "original_name": fname,
                        "renamed": renamed,
                        "size": written,
                    },
                )
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

        def do_DELETE(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")
                return
            if not self._check_origin():
                return

            if sub == "/api/clip":
                self._record_presence()
                res = state.set_clipboard("", clear=True)
                self._send_json(200, res)
                return

            if sub.startswith("/api/clip/"):
                self._record_presence()
                cid = urllib.parse.unquote(sub[len("/api/clip/") :]).strip()
                res = state.delete_clip(cid)
                if res is None:
                    self._send_json(404, {"error": "Clip item not found"})
                else:
                    self._send_json(200, res)
                return

            if sub.startswith("/api/snippets/"):
                self._record_presence()
                sid = urllib.parse.unquote(sub[len("/api/snippets/") :]).strip()
                try:
                    deleted = state.delete_snippet(sid)
                except OSError:
                    self._send_json(500, {"error": "Failed to persist snippets"})
                    return
                if deleted:
                    self._send_json(200, {"ok": True, "deleted": sid})
                else:
                    self._send_json(404, {"error": "Snippet not found"})
                return

            if sub.startswith("/api/files/"):
                self._record_presence()
                fname = safe_filename(sub[len("/api/files/") :])
                if not fname:
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                full = state.resolve_safe_file(fname)
                if full is None:
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                try:
                    if not os.path.isfile(full):
                        self._send_json(404, {"error": "File not found"})
                        return
                    os.remove(full)
                except FileNotFoundError:
                    self._send_json(404, {"error": "File not found"})
                    return
                except PermissionError:
                    self._send_json(409, {"error": "File is currently in use"})
                    return
                except OSError:
                    self._send_json(500, {"error": "Failed to delete file"})
                    return
                state.clear_file_meta(fname)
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
    verbose: bool = False,
) -> Tuple[ThreadingHTTPServer, LanDeskState]:
    """Instantiate a configured LanDesk HTTP server without starting serve_forever()."""
    if not (0 <= port <= 65535):
        raise ValueError(f"Port must be between 0 and 65535 (got {port})")
    if max_upload_mb is not None and max_upload_mb <= 0:
        raise ValueError(f"--max-upload-mb must be a positive integer (got {max_upload_mb})")

    if no_auth:
        prefix = ""
    else:
        if token is None:
            tok = secrets.token_hex(6)
        else:
            tok = token.strip().strip("/")
            if not tok or not _SAFE_TOKEN_RE.match(tok):
                raise ValueError(
                    "Invalid --token: must be 1-64 characters using only letters, digits, '.', '_', or '-'."
                )
        prefix = f"/s/{tok}"

    detected_ip = (lan_ip or "").strip() or detect_lan_ip()
    max_bytes = (max_upload_mb * 1024 * 1024) if max_upload_mb is not None else None
    state = LanDeskState(
        files_dir=files_dir,
        prefix=prefix,
        lan_ip=detected_ip,
        port=port,
        snippets_path=snippets_path,
        max_upload_bytes=max_bytes,
    )
    handler_cls = _make_handler(state, quiet=quiet, verbose=verbose)
    httpd = ThreadingHTTPServer((host, port), handler_cls)
    actual_port = httpd.server_address[1]
    state.port = actual_port
    return httpd, state
