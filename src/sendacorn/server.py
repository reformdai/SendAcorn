"""Threaded zero-dependency HTTP server and REST APIs for SendAcorn."""
from __future__ import annotations

import datetime
import errno
import ipaddress
import json
import os
import re
import secrets
import socket
import socketserver
import stat
import sys
import threading
import time
import unicodedata
import urllib.parse
from http import HTTPStatus, server as http_server
from typing import Any, Dict, List, Optional, Set, Tuple

from sendacorn import __version__
from sendacorn.qr import render_svg
from sendacorn.ui import render_index_html

CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming buffer
MAX_CLIPBOARD_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_SNIPPET_BODY_BYTES = 2 * 1024 * 1024
MAX_CLIPS = 50
MAX_FILENAME_BYTES = 200
MAX_PUBLISH_ATTEMPTS = 16
CLIENT_ONLINE_SECONDS = 15
CLIENT_TTL_SECONDS = 600
_UNSUPPORTED_LINK_ERRNOS = frozenset(
    e
    for e in (
        getattr(errno, "EPERM", None),
        getattr(errno, "EOPNOTSUPP", None),
        getattr(errno, "ENOTSUP", None),
        getattr(errno, "ENOSYS", None),
        getattr(errno, "EXDEV", None),
        getattr(errno, "EINVAL", None),
    )
    if e is not None
)

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_DECIMAL_INT_RE = re.compile(r"^[0-9]+$")
_SAFE_IP_RE = re.compile(r"^[0-9A-Fa-f.:%_-]{1,64}$")
_ALLOWED_LOG_METHODS = frozenset({"GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS"})
_VALID_HOST_RE = re.compile(
    r"^(?:\[[0-9A-Fa-f:]+\]|[A-Za-z0-9.-]{1,64})(?::[0-9]{1,5})?$"
)
_WIN_ILLEGAL_CHARS = set('<>:"|?*')
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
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
            "2. Click 'Export' to back up your playbook, or start SendAcorn with:\n"
            "   sendacorn --snippets ./my-snippets.json\n"
            "3. Clipboard text stays strictly in RAM and disappears when SendAcorn stops."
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


class UploadConflictError(Exception):
    """Raised when an upload target conflicts with an active upload or occupied path."""


class AtomicPublishUnsupportedError(OSError):
    """Raised when the filesystem cannot atomically publish without overwriting."""


def _is_valid_filename(name: str) -> bool:
    """Validate a literal (non-URL-encoded) filename without transforming it."""
    if (
        not name
        or name != name.strip()
        or name in (".", "..")
        or name.startswith(".")
        or name.endswith(".")
        or "/" in name
        or "\\" in name
        or any(ord(ch) < 32 or ord(ch) == 127 or ch in _WIN_ILLEGAL_CHARS for ch in name)
    ):
        return False
    stem = name.split(".", 1)[0].rstrip(" ").upper()
    if stem in _WIN_RESERVED_NAMES:
        return False
    try:
        encoded = name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return len(encoded) <= MAX_FILENAME_BYTES


def _filename_key(name: str) -> str:
    """Canonical-equivalent, case-insensitive comparison key for filenames (Unicode D145)."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", name).casefold())


def safe_filename(raw_name: str) -> str:
    """Sanitize a user-supplied filename to prevent traversal, hidden files, and OS traps."""
    name = urllib.parse.unquote(raw_name).strip()
    name = os.path.basename(name.replace("\\", "/")).strip()
    return name if _is_valid_filename(name) else ""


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
    if max_bytes <= 0:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore").rstrip(" .")


def _make_collision_name(fname: str, idx: int) -> str:
    """Build a valid, <= MAX_FILENAME_BYTES collision filename for fname and suffix index."""
    suffix = f" ({idx})"
    suffix_bytes = len(suffix.encode("utf-8"))
    stem, ext = _split_ext(fname)
    ext_bytes = len(ext.encode("utf-8"))

    max_stem = MAX_FILENAME_BYTES - ext_bytes - suffix_bytes
    if ext and max_stem > 0:
        trunc_stem = _truncate_utf8(stem, max_stem)
        if trunc_stem:
            cand = f"{trunc_stem}{suffix}{ext}"
            if _is_valid_filename(cand):
                return cand

    max_whole = MAX_FILENAME_BYTES - suffix_bytes
    if max_whole > 0:
        trunc_whole = _truncate_utf8(fname, max_whole)
        if trunc_whole:
            cand = f"{trunc_whole}{suffix}"
            if _is_valid_filename(cand):
                return cand

    fallback = f"file{suffix}"
    if _is_valid_filename(fallback):
        return fallback
    raise ValueError("Cannot construct valid collision filename")


def _create_exclusive_temp_file(
    directory: str,
    *,
    prefix: str = ".sendacorn-upload-",
    suffix: str = ".part",
    mode: str = "wb",
    encoding: Optional[str] = None,
) -> Tuple[str, Any]:
    """Exclusively create a hidden random temporary file inside directory."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if "b" in mode:
        flags |= getattr(os, "O_BINARY", 0)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    for _ in range(32):
        tmp_name = f"{prefix}{secrets.token_hex(12)}{suffix}"
        tmp_path = os.path.join(directory, tmp_name)
        try:
            fd = os.open(tmp_path, flags, 0o666)
        except FileExistsError:
            continue
        try:
            if "b" in mode:
                return tmp_path, os.fdopen(fd, mode)
            return tmp_path, os.fdopen(fd, mode, encoding=encoding)
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
    raise OSError("Failed to create exclusive temporary file")


def _publish_no_overwrite(tmp_path: str, dest_path: str) -> None:
    """Atomically publish tmp_path to dest_path without overwriting an existing target."""
    if os.name == "nt":
        os.rename(tmp_path, dest_path)
        return
    try:
        os.link(tmp_path, dest_path)
    except FileExistsError:
        raise
    except OSError as exc:
        if exc.errno in _UNSUPPORTED_LINK_ERRNOS:
            raise AtomicPublishUnsupportedError(
                exc.errno,
                "Filesystem does not support atomic no-overwrite publish",
            ) from exc
        raise
    try:
        os.unlink(tmp_path)
    except OSError:
        pass


def _open_regular_file(path: str) -> Tuple[Any, os.stat_result]:
    """Open path only if it is a regular file (never following symlinks or blocking on FIFOs)."""
    lst = os.lstat(path)
    if stat.S_ISLNK(lst.st_mode):
        raise ValueError("Symlink rejected")
    if not stat.S_ISREG(lst.st_mode):
        raise FileNotFoundError("Not a regular file")

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK

    try:
        fd = os.open(path, flags)
    except IsADirectoryError as exc:
        raise FileNotFoundError("Not a regular file") from exc
    except OSError as exc:
        if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)):
            raise ValueError("Symlink rejected") from exc
        raise

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise FileNotFoundError("Not a regular file")
        return os.fdopen(fd, "rb"), st
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _validate_unicode_text(value: str, field: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"Field '{field}' contains invalid Unicode text") from exc
    return value


def _contains_invalid_unicode(obj: Any) -> bool:
    stack: List[Any] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, str):
            try:
                cur.encode("utf-8")
            except UnicodeEncodeError:
                return True
        elif isinstance(cur, dict):
            stack.extend(cur.keys())
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return False


def _validate_optional_str(payload: Dict[str, Any], field: str, default: str = "") -> str:
    if field not in payload:
        return default
    val = payload[field]
    if not isinstance(val, str):
        raise ValueError(f"Field '{field}' must be a string")
    return _validate_unicode_text(val, field)


def _validate_snippet_fields(tag: Any, title: Any, content: Any) -> Tuple[str, str, str]:
    if not isinstance(tag, str):
        raise ValueError("Field 'tag' must be a string")
    if not isinstance(title, str):
        raise ValueError("Field 'title' must be a string")
    if not isinstance(content, str):
        raise ValueError("Field 'content' must be a string")
    _validate_unicode_text(tag, "tag")
    _validate_unicode_text(title, "title")
    _validate_unicode_text(content, "content")

    clean_title = title.strip()
    if not clean_title and not content.strip():
        raise ValueError("Snippet requires a non-empty title or content")

    clean_tag = (tag.strip() or "General")[:24]
    final_title = (clean_title or "Untitled")[:120]
    return clean_tag, final_title, content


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


class SendAcornState:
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
        self._reserved_file_keys: Set[str] = set()
        if self.snippets_path:
            for cand_path in (self.snippets_path, os.path.realpath(self.snippets_path)):
                if os.path.realpath(os.path.dirname(cand_path)) == self._real_files_dir:
                    base = os.path.basename(cand_path)
                    if base:
                        self._reserved_file_keys.add(_filename_key(base))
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
            if _contains_invalid_unicode(raw):
                raise ValueError(
                    f"Snippets file '{self.snippets_path}' contains invalid Unicode text. "
                    "Fix the file or pass a different --snippets path (refusing to overwrite)."
                )
            try:
                self._snippets = self._normalize_snippets(raw)
            except ValueError as exc:
                raise ValueError(
                    f"Invalid snippets in '{self.snippets_path}': {exc}. "
                    "Fix the file or pass a different --snippets path (refusing to overwrite)."
                ) from exc
            return
        self._snippets = [dict(item) for item in DEFAULT_SNIPPETS]

    @staticmethod
    def _normalize_snippets(items: List[Any]) -> List[Dict[str, str]]:
        if not isinstance(items, list):
            raise ValueError("Snippets must be a JSON array")
        out: List[Dict[str, str]] = []
        seen: Set[str] = set()
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValueError(f"Snippet at index {idx} must be a JSON object")
            try:
                tag = _validate_optional_str(item, "tag", "General")
                title = _validate_optional_str(item, "title", "")
                content = _validate_optional_str(item, "content", "")
                clean_tag, final_title, clean_content = _validate_snippet_fields(tag, title, content)
                raw_id = _validate_optional_str(item, "id", "").strip()
            except ValueError as exc:
                raise ValueError(f"Invalid snippet at index {idx}: {exc}") from exc
            if _SAFE_ID_RE.match(raw_id) and raw_id not in seen:
                sid = raw_id
            else:
                sid = secrets.token_hex(6)
                while sid in seen:
                    sid = secrets.token_hex(6)
            seen.add(sid)
            out.append(
                {
                    "id": sid,
                    "tag": clean_tag,
                    "title": final_title,
                    "content": clean_content,
                }
            )
        return out

    def _persist_snippets_locked(self, snippets: Optional[List[Dict[str, str]]] = None) -> None:
        if not self.snippets_path:
            return
        data = self._snippets if snippets is None else snippets
        parent = os.path.dirname(self.snippets_path) or "."
        os.makedirs(parent, exist_ok=True)
        tmp_path: Optional[str] = None
        try:
            tmp_path, f = _create_exclusive_temp_file(
                parent,
                prefix=".sendacorn-snippets-",
                suffix=".tmp",
                mode="w",
                encoding="utf-8",
            )
            with f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, self.snippets_path)
            tmp_path = None
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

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

    def get_clipboard_state(
        self,
        since_seq: Optional[int] = None,
        since_session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            session_ok = since_session_id is None or since_session_id == self.session_id
            if since_seq is not None and session_ok and since_seq == self._clip_seq:
                return {
                    "updated_at": self._clip_updated_at,
                    "seq": self._clip_seq,
                    "session_id": self.session_id,
                    "count": len(self._clips),
                    "unchanged": True,
                }
            latest = self._clips[0]["text"] if self._clips else ""
            return {
                "text": latest,
                "updated_at": self._clip_updated_at,
                "seq": self._clip_seq,
                "session_id": self.session_id,
                "count": len(self._clips),
                "items": [dict(c) for c in self._clips],
            }

    def set_clipboard(self, text: str, device: str = "", clear: bool = False) -> Dict[str, Any]:
        if not isinstance(clear, bool):
            raise ValueError("Field 'clear' must be a boolean")
        if not isinstance(text, str):
            raise ValueError("Field 'text' must be a string")
        _validate_unicode_text(text, "text")
        if not isinstance(device, str):
            raise ValueError("Field 'device' must be a string")
        _validate_unicode_text(device, "device")
        if not clear and text == "":
            raise ValueError("Field 'text' cannot be empty unless clear is true")

        now = int(time.time())
        clean_dev = device.strip()[:48]
        with self._lock:
            if clear:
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
        clean_tag, final_title, clean_content = _validate_snippet_fields(tag, title, content)
        with self._lock:
            existing_ids = {s["id"] for s in self._snippets}
            sid = secrets.token_hex(6)
            while sid in existing_ids:
                sid = secrets.token_hex(6)
            item = {
                "id": sid,
                "tag": clean_tag,
                "title": final_title,
                "content": clean_content,
            }
            candidate = [dict(item), *(dict(s) for s in self._snippets)]
            self._persist_snippets_locked(candidate)
            self._snippets = candidate
            self._snippets_seq += 1
        return dict(item)

    def update_snippet(self, sid: str, tag: str, title: str, content: str) -> Optional[Dict[str, str]]:
        clean_tag, final_title, clean_content = _validate_snippet_fields(tag, title, content)
        with self._lock:
            target_idx: Optional[int] = None
            for idx, item in enumerate(self._snippets):
                if item["id"] == sid:
                    target_idx = idx
                    break
            if target_idx is None:
                return None
            updated = {
                "id": sid,
                "tag": clean_tag,
                "title": final_title,
                "content": clean_content,
            }
            candidate = [dict(s) for s in self._snippets]
            candidate[target_idx] = updated
            self._persist_snippets_locked(candidate)
            self._snippets = candidate
            self._snippets_seq += 1
        return dict(updated)

    def delete_snippet(self, sid: str) -> bool:
        with self._lock:
            candidate = [dict(s) for s in self._snippets if s["id"] != sid]
            if len(candidate) == len(self._snippets):
                return False
            self._persist_snippets_locked(candidate)
            self._snippets = candidate
            self._snippets_seq += 1
        return True

    def import_snippets(self, raw_items: List[Any], replace: bool = False) -> Dict[str, Any]:
        if not isinstance(replace, bool):
            raise ValueError("Field 'replace' must be a boolean")
        cleaned = self._normalize_snippets(raw_items)
        with self._lock:
            if replace:
                candidate = [dict(item) for item in cleaned]
            else:
                candidate = [dict(s) for s in self._snippets]
                existing_ids = {s["id"] for s in candidate}
                for item in cleaned:
                    entry = dict(item)
                    while entry["id"] in existing_ids:
                        entry["id"] = secrets.token_hex(6)
                    candidate.append(entry)
                    existing_ids.add(entry["id"])
            self._persist_snippets_locked(candidate)
            self._snippets = candidate
            self._snippets_seq += 1
            return {"count": len(self._snippets), "imported": len(cleaned), "seq": self._snippets_seq}

    # ---- Files ----
    def is_reserved_filename(self, fname: str) -> bool:
        return bool(self._reserved_file_keys) and _filename_key(fname) in self._reserved_file_keys

    def resolve_safe_file(self, fname: str) -> Optional[str]:
        """Return absolute path inside files_dir, rejecting reserved files, symlinks, and escapes."""
        if not _is_valid_filename(fname) or self.is_reserved_filename(fname):
            return None
        full = os.path.join(self.files_dir, fname)
        if os.path.islink(full):
            return None
        try:
            real_target = os.path.realpath(full)
            if (
                real_target == self._real_files_dir
                or os.path.commonpath([self._real_files_dir, real_target]) != self._real_files_dir
            ):
                return None
        except ValueError:
            return None
        return full

    def reserve_upload_name(self, fname: str, overwrite: bool = False) -> Tuple[str, bool]:
        """Pick a collision-free filename under lock and reserve it until upload finishes."""
        key = _filename_key(fname)
        with self._lock:
            os.makedirs(self.files_dir, exist_ok=True)
            if overwrite:
                if key in self._inflight_names:
                    raise UploadConflictError("An upload with this filename is already in progress")
                self._inflight_names.add(key)
                return fname, False
            existing = (
                {_filename_key(n) for n in os.listdir(self.files_dir)}
                | self._inflight_names
                | self._reserved_file_keys
            )
            if key not in existing:
                self._inflight_names.add(key)
                return fname, False
            idx = 1
            while True:
                cand = _make_collision_name(fname, idx)
                cand_key = _filename_key(cand)
                if cand_key not in existing:
                    self._inflight_names.add(cand_key)
                    return cand, True
                idx += 1

    def reroute_upload_name(
        self,
        original_name: str,
        current_name: str,
        occupied_keys: Set[str],
    ) -> Tuple[str, bool]:
        """Atomically swap an inflight reservation to the next free collision name."""
        with self._lock:
            os.makedirs(self.files_dir, exist_ok=True)
            existing = (
                {_filename_key(n) for n in os.listdir(self.files_dir)}
                | self._inflight_names
                | self._reserved_file_keys
                | occupied_keys
            )
            idx = 1
            while True:
                cand = _make_collision_name(original_name, idx)
                cand_key = _filename_key(cand)
                if cand_key not in existing:
                    self._inflight_names.discard(_filename_key(current_name))
                    self._inflight_names.add(cand_key)
                    return cand, True
                idx += 1

    def release_upload_name(self, fname: str) -> None:
        with self._lock:
            self._inflight_names.discard(_filename_key(fname))

    def record_file_meta(self, fname: str, device: str = "", renamed: bool = False) -> None:
        with self._lock:
            self._file_meta[fname] = {"device": (device or "").strip()[:48], "renamed": bool(renamed)}

    def clear_file_meta(self, fname: str) -> None:
        with self._lock:
            if fname in self._file_meta:
                del self._file_meta[fname]
            else:
                key = _filename_key(fname)
                for k in [k for k in self._file_meta if _filename_key(k) == key]:
                    del self._file_meta[k]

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
        meta_by_nfc: Dict[str, Dict[str, Any]] = {}
        if meta_snap:
            for k, v in meta_snap.items():
                meta_by_nfc.setdefault(unicodedata.normalize("NFC", k), v)
        for name in entries:
            if not _is_valid_filename(name) or self.is_reserved_filename(name):
                continue
            full = os.path.join(self.files_dir, name)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            meta = meta_snap.get(name)
            if meta is None and meta_by_nfc:
                meta = meta_by_nfc.get(unicodedata.normalize("NFC", name))
            if meta is None:
                meta = {}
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
    _quiet: bool = False

    def handle_error(self, request: Any, client_address: Any) -> None:
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, TimeoutError, OSError)):
            return
        if not self._quiet:
            sys.stderr.write("[sendacorn] ERROR internal\n")
            sys.stderr.flush()


def _make_handler(state: SendAcornState, quiet: bool = False, verbose: bool = False):
    prefix = state.prefix  # "" when --no-auth, else "/s/<token>"
    csp_header = (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
        "base-uri 'none'; frame-ancestors 'none'"
    )

    class SendAcornHandler(http_server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 30

        def _safe_client_ip(self) -> str:
            addr = self.client_address[0] if self.client_address else ""
            if isinstance(addr, str) and _SAFE_IP_RE.fullmatch(addr):
                return addr
            return "unknown"

        def _write_log(self, entry: str, *, err: bool = False) -> None:
            if quiet:
                return
            stream = sys.stderr if err else sys.stdout
            stream.write(f"[sendacorn] {self._safe_client_ip()} {entry}\n")
            stream.flush()

        def _raw_request_target(self) -> Optional[str]:
            req_line = getattr(self, "requestline", None)
            if isinstance(req_line, str) and req_line:
                parts = req_line.split()
                if len(parts) >= 2:
                    return parts[1]
            raw_path = getattr(self, "path", None)
            return raw_path if isinstance(raw_path, str) else None

        def _classify_request(self) -> Tuple[str, str, bool]:
            raw_cmd = getattr(self, "command", None)
            method = raw_cmd if raw_cmd in _ALLOWED_LOG_METHODS else "INVALID"
            raw_target = self._raw_request_target()
            if not raw_target or not raw_target.startswith("/") or raw_target.startswith("//"):
                return method, "bad_request", False
            raw_path = getattr(self, "path", None)
            if not isinstance(raw_path, str) or not raw_path.startswith("/") or raw_path.startswith("//"):
                return method, "bad_request", False
            try:
                parsed = urllib.parse.urlsplit(raw_path)
            except ValueError:
                return method, "bad_request", False
            if parsed.scheme or parsed.netloc:
                return method, "bad_request", False
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                return method, "not_found", False
            if method == "GET":
                if sub == "/":
                    return method, "ui", False
                if sub == "/api/info":
                    return method, "info", True
                if sub == "/api/state":
                    return method, "state", True
                if sub == "/api/qr.svg":
                    return method, "qr", False
                if sub == "/api/clip":
                    return method, "clip.list", True
                if sub == "/api/snippets":
                    return method, "snippets.list", True
                if sub == "/api/files":
                    return method, "files.list", True
                if sub.startswith("/api/files/"):
                    return method, "files.download", False
                return method, "not_found", False
            if method == "POST":
                if sub == "/api/clip":
                    return method, "clip.post", False
                if sub == "/api/snippets":
                    return method, "snippets.create", False
                if sub == "/api/snippets/import":
                    return method, "snippets.import", False
                return method, "not_found", False
            if method == "PUT":
                if sub.startswith("/api/snippets/"):
                    return method, "snippets.update", False
                if sub.startswith("/api/files/"):
                    return method, "files.upload", False
                return method, "not_found", False
            if method == "DELETE":
                if sub == "/api/clip":
                    return method, "clip.clear", False
                if sub.startswith("/api/clip/"):
                    return method, "clip.delete", False
                if sub.startswith("/api/snippets/"):
                    return method, "snippets.delete", False
                if sub.startswith("/api/files/"):
                    return method, "files.delete", False
                return method, "not_found", False
            return method, "unsupported", False

        def log_request(self, code: Any = "-", size: Any = "-") -> None:
            if quiet:
                return
            method, action, is_poll = self._classify_request()
            if isinstance(code, int):
                status = str(code)
            elif isinstance(code, str) and code.isdigit():
                status = code
            else:
                status = "0"
            if not verbose and is_poll and status.startswith("2"):
                return
            self._write_log(f"{method} {action} {status}")

        def log_error(self, format: str, *args: Any) -> None:
            if quiet:
                return
            if (isinstance(format, str) and "timed out" in format.lower()) or any(
                isinstance(a, (TimeoutError, socket.timeout)) for a in args
            ):
                self._write_log("ERROR timeout", err=True)
                return
            self._write_log("ERROR protocol", err=True)

        def log_message(self, format: str, *args: Any) -> None:
            self._write_log("EVENT")

        def send_error(
            self,
            code: int,
            message: Optional[str] = None,
            explain: Optional[str] = None,
        ) -> None:
            try:
                phrase = HTTPStatus(code).phrase
            except ValueError:
                phrase = "Error"
            self._send_bytes(
                code,
                "text/plain; charset=utf-8",
                f"{code} {phrase}\n".encode("ascii", errors="replace"),
                close=True,
            )

        def _client_info(self) -> Tuple[str, str]:
            remote_ip = self.client_address[0] if self.client_address else ""
            cid = (self.headers.get("X-SendAcorn-Client") or self.headers.get("X-LanDesk-Client") or "").strip()
            label_header = self.headers.get("X-SendAcorn-Device") or self.headers.get("X-LanDesk-Device")
            custom_label = urllib.parse.unquote((label_header or "").strip())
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
            *,
            close: bool = False,
        ) -> None:
            if close:
                self.close_connection = True
            try:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                has_connection_hdr = False
                if extra_headers:
                    for k, v in extra_headers.items():
                        if k.lower() == "connection":
                            has_connection_hdr = True
                        self.send_header(k, v)
                if close and not has_connection_hdr:
                    self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                self.close_connection = True

        def _send_json(
            self,
            code: int,
            obj: Any,
            extra_headers: Optional[Dict[str, str]] = None,
            *,
            close: bool = False,
        ) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(code, "application/json; charset=utf-8", body, extra_headers, close=close)

        def _validate_request_framing(self, allow_body: bool) -> Tuple[bool, Optional[int]]:
            """Reject Transfer-Encoding, duplicate/non-decimal Content-Length, or GET/DELETE bodies."""
            te_headers = self.headers.get_all("Transfer-Encoding") or []
            cl_headers = self.headers.get_all("Content-Length") or []
            if te_headers:
                if cl_headers:
                    self._send_json(400, {"error": "Ambiguous request framing"}, close=True)
                elif not allow_body:
                    self._send_json(400, {"error": "Request body not supported"}, close=True)
                else:
                    self._send_json(411, {"error": "Content-Length required"}, close=True)
                return False, None
            if len(cl_headers) > 1:
                self._send_json(400, {"error": "Invalid Content-Length"}, close=True)
                return False, None
            if len(cl_headers) == 1:
                raw_cl = cl_headers[0].strip()
                if len(raw_cl) > 20 or not _DECIMAL_INT_RE.fullmatch(raw_cl):
                    self._send_json(400, {"error": "Invalid Content-Length"}, close=True)
                    return False, None
                try:
                    length = int(raw_cl)
                except ValueError:
                    self._send_json(400, {"error": "Invalid Content-Length"}, close=True)
                    return False, None
                if not allow_body and length > 0:
                    self._send_json(400, {"error": "Request body not supported"}, close=True)
                    return False, None
                return True, length
            return True, None

        def _parse_request_target(self, *, close_on_error: bool = True) -> Optional[urllib.parse.SplitResult]:
            raw_target = self._raw_request_target()
            if not raw_target or not raw_target.startswith("/") or raw_target.startswith("//"):
                self._send_json(400, {"error": "Invalid request path"}, close=close_on_error)
                return None
            raw_path = getattr(self, "path", "")
            if not isinstance(raw_path, str) or not raw_path.startswith("/") or raw_path.startswith("//"):
                self._send_json(400, {"error": "Invalid request path"}, close=close_on_error)
                return None
            try:
                parsed = urllib.parse.urlsplit(raw_path)
            except ValueError:
                self._send_json(400, {"error": "Invalid request path"}, close=close_on_error)
                return None
            if parsed.scheme or parsed.netloc:
                self._send_json(400, {"error": "Invalid request path"}, close=close_on_error)
                return None
            return parsed

        def _check_origin(self) -> bool:
            """Block cross-origin browser writes (CSRF defense under --no-auth / fixed token)."""
            origins = self.headers.get_all("Origin") or []
            if not origins:
                return True
            if len(origins) > 1:
                self._send_json(403, {"error": "Cross-origin request blocked"}, close=True)
                return False
            origin = origins[0].strip()
            if not origin:
                return True
            host = (self.headers.get("Host") or "").strip().lower()
            if not host:
                self._send_json(403, {"error": "Cross-origin request blocked"}, close=True)
                return False
            try:
                parsed = urllib.parse.urlsplit(origin)
            except ValueError:
                self._send_json(403, {"error": "Cross-origin request blocked"}, close=True)
                return False
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.netloc
                or "@" in parsed.netloc
                or parsed.path not in ("", "/")
                or parsed.query
                or parsed.fragment
                or parsed.netloc.lower() != host
            ):
                self._send_json(403, {"error": "Cross-origin request blocked"}, close=True)
                return False
            return True

        def _read_json(self, max_bytes: int, content_length: Optional[int]) -> Tuple[bool, Any]:
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                self._send_json(
                    415,
                    {"error": "Content-Type must be application/json"},
                    close=True,
                )
                return False, None
            length = 0 if content_length is None else content_length
            if length > max_bytes:
                self._send_json(413, {"error": "Payload too large"}, close=True)
                return False, None
            try:
                raw = self.rfile.read(length)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                self.close_connection = True
                return False, None
            if len(raw) < length:
                self._send_json(400, {"error": "Incomplete request body"}, close=True)
                return False, None
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"error": "Invalid JSON body"})
                return False, None
            if _contains_invalid_unicode(data):
                self._send_json(400, {"error": "Invalid Unicode text in JSON body"})
                return False, None
            return True, data

        def _strip_prefix(self, raw_path: str) -> Optional[str]:
            if not prefix:
                return raw_path
            if len(raw_path) == len(prefix):
                if not raw_path.isascii():
                    return None
                return "/" if secrets.compare_digest(raw_path, prefix) else None
            expected = prefix + "/"
            if len(raw_path) >= len(expected):
                head = raw_path[: len(expected)]
                if not head.isascii():
                    return None
                if secrets.compare_digest(head, expected):
                    return raw_path[len(prefix) :]
            return None

        def do_GET(self) -> None:
            ok, _ = self._validate_request_framing(allow_body=False)
            if not ok:
                return
            parsed = self._parse_request_target()
            if parsed is None:
                return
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
                qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                client_clip_seq = None
                try:
                    if "clip_seq" in qs:
                        client_clip_seq = int(qs["clip_seq"][0])
                except ValueError:
                    client_clip_seq = None
                client_session_id = qs["session_id"][0] if "session_id" in qs else None
                clip_payload = state.get_clipboard_state(
                    since_seq=client_clip_seq,
                    since_session_id=client_session_id,
                )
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
                    f, st = _open_regular_file(full)
                except ValueError:
                    self._send_json(400, {"error": "Invalid filename"})
                    return
                except FileNotFoundError:
                    self._send_json(404, {"error": "File not found"})
                    return
                except OSError:
                    self._send_json(500, {"error": "Failed to open file"})
                    return
                try:
                    remaining = st.st_size
                    encoded = urllib.parse.quote(fname, safe="")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{encoded}")
                    self.send_header("Content-Length", str(remaining))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Referrer-Policy", "no-referrer")
                    self.end_headers()
                    while remaining > 0:
                        chunk = f.read(min(CHUNK_SIZE, remaining))
                        if not chunk:
                            self.close_connection = True
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                    self.close_connection = True
                finally:
                    f.close()
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

        def do_POST(self) -> None:
            ok, content_length = self._validate_request_framing(allow_body=True)
            if not ok:
                return
            parsed = self._parse_request_target()
            if parsed is None:
                return
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n", close=True)
                return
            if not self._check_origin():
                return

            if sub == "/api/clip":
                device_label = self._record_presence()
                ok, payload = self._read_json(MAX_CLIPBOARD_BYTES, content_length)
                if not ok:
                    return
                if not isinstance(payload, dict):
                    self._send_json(400, {"error": "Expected JSON object"})
                    return
                try:
                    raw_clear = payload.get("clear", False)
                    if not isinstance(raw_clear, bool):
                        raise ValueError("Field 'clear' must be a boolean")
                    raw_dev = _validate_optional_str(payload, "device", "")
                    dev = raw_dev.strip() or device_label
                    if raw_clear:
                        if "text" in payload:
                            _validate_optional_str(payload, "text", "")
                        res = state.set_clipboard("", device=dev, clear=True)
                    else:
                        if "text" not in payload:
                            raise ValueError("Field 'text' is required")
                        text = _validate_optional_str(payload, "text", "")
                        if text == "":
                            raise ValueError("Field 'text' cannot be empty unless clear is true")
                        res = state.set_clipboard(text, device=dev, clear=False)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                self._send_json(200, res)
                return

            if sub == "/api/snippets":
                self._record_presence()
                ok, payload = self._read_json(MAX_SNIPPET_BODY_BYTES, content_length)
                if not ok:
                    return
                if not isinstance(payload, dict):
                    self._send_json(400, {"error": "Expected JSON object"})
                    return
                try:
                    tag = _validate_optional_str(payload, "tag", "General")
                    title = _validate_optional_str(payload, "title", "")
                    content = _validate_optional_str(payload, "content", "")
                    item = state.add_snippet(tag=tag, title=title, content=content)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                except OSError:
                    self._send_json(500, {"error": "Failed to persist snippets"})
                    return
                self._send_json(201, item)
                return

            if sub == "/api/snippets/import":
                self._record_presence()
                ok, payload = self._read_json(MAX_SNIPPET_BODY_BYTES, content_length)
                if not ok:
                    return
                if isinstance(payload, list):
                    raw_items, replace = payload, False
                elif isinstance(payload, dict):
                    raw_items = payload.get("snippets")
                    if not isinstance(raw_items, list):
                        self._send_json(400, {"error": "Field 'snippets' must be a JSON array"})
                        return
                    raw_replace = payload.get("replace", False)
                    if not isinstance(raw_replace, bool):
                        self._send_json(400, {"error": "Field 'replace' must be a boolean"})
                        return
                    replace = raw_replace
                else:
                    self._send_json(400, {"error": "Expected JSON array or {snippets: [...]}"})
                    return
                try:
                    res = state.import_snippets(raw_items, replace=replace)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                except OSError:
                    self._send_json(500, {"error": "Failed to persist snippets"})
                    return
                self._send_json(200, res)
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n", close=True)

        def do_PUT(self) -> None:
            ok, content_length = self._validate_request_framing(allow_body=True)
            if not ok:
                return
            parsed = self._parse_request_target()
            if parsed is None:
                return
            sub = self._strip_prefix(parsed.path)
            if sub is None:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n", close=True)
                return
            if not self._check_origin():
                return

            if sub.startswith("/api/snippets/"):
                self._record_presence()
                sid = urllib.parse.unquote(sub[len("/api/snippets/") :]).strip()
                ok, payload = self._read_json(MAX_SNIPPET_BODY_BYTES, content_length)
                if not ok:
                    return
                if not isinstance(payload, dict):
                    self._send_json(400, {"error": "Expected JSON object"})
                    return
                try:
                    tag = _validate_optional_str(payload, "tag", "General")
                    title = _validate_optional_str(payload, "title", "")
                    content = _validate_optional_str(payload, "content", "")
                    updated = state.update_snippet(
                        sid=sid,
                        tag=tag,
                        title=title,
                        content=content,
                    )
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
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
                    self._send_json(400, {"error": "Invalid filename"}, close=True)
                    return
                if content_length is None:
                    self._send_json(411, {"error": "Content-Length required"}, close=True)
                    return
                remaining = content_length
                if state.max_upload_bytes is not None and remaining > state.max_upload_bytes:
                    self._send_json(
                        413,
                        {"error": "File exceeds max upload limit"},
                        close=True,
                    )
                    return

                qs = urllib.parse.parse_qs(parsed.query)
                overwrite = qs.get("conflict", ["rename"])[0] == "overwrite"
                try:
                    final_name, renamed = state.reserve_upload_name(fname, overwrite=overwrite)
                except UploadConflictError as exc:
                    self._send_json(409, {"error": str(exc)}, close=True)
                    return
                dest = state.resolve_safe_file(final_name)
                if dest is None:
                    state.release_upload_name(final_name)
                    self._send_json(400, {"error": "Invalid filename"}, close=True)
                    return
                tmp_path: Optional[str] = None
                written = 0
                client_aborted = False
                try:
                    tmp_path, tmp_file = _create_exclusive_temp_file(state.files_dir)
                    with tmp_file as f:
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
                    if overwrite:
                        dest = state.resolve_safe_file(final_name)
                        if dest is None:
                            raise ValueError("Invalid filename")
                        os.replace(tmp_path, dest)
                        tmp_path = None
                    else:
                        occupied_keys: Set[str] = set()
                        for attempt in range(MAX_PUBLISH_ATTEMPTS):
                            dest = state.resolve_safe_file(final_name)
                            if dest is None:
                                occupied_keys.add(_filename_key(final_name))
                                if attempt + 1 >= MAX_PUBLISH_ATTEMPTS:
                                    raise UploadConflictError("Target filename became occupied during upload")
                                final_name, renamed = state.reroute_upload_name(fname, final_name, occupied_keys)
                                continue
                            try:
                                _publish_no_overwrite(tmp_path, dest)
                                tmp_path = None
                                break
                            except FileExistsError:
                                occupied_keys.add(_filename_key(final_name))
                                if attempt + 1 >= MAX_PUBLISH_ATTEMPTS:
                                    raise UploadConflictError("Target filename became occupied during upload")
                                final_name, renamed = state.reroute_upload_name(fname, final_name, occupied_keys)
                    state.record_file_meta(final_name, device=device_label, renamed=renamed)
                except UploadConflictError as exc:
                    self._send_json(409, {"error": str(exc)}, close=True)
                    return
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)}, close=True)
                    return
                except AtomicPublishUnsupportedError:
                    self._send_json(
                        500,
                        {"error": "Filesystem does not support atomic no-overwrite publish"},
                        close=True,
                    )
                    return
                except Exception:
                    self.close_connection = True
                    if not client_aborted:
                        self._write_log("ERROR upload_failed", err=True)
                        self._send_json(500, {"error": "Upload failed"}, close=True)
                    return
                finally:
                    if tmp_path is not None:
                        try:
                            os.unlink(tmp_path)
                        except OSError:
                            pass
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

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n", close=True)

        def do_DELETE(self) -> None:
            ok, _ = self._validate_request_framing(allow_body=False)
            if not ok:
                return
            parsed = self._parse_request_target()
            if parsed is None:
                return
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
                    st = os.lstat(full)
                    if stat.S_ISLNK(st.st_mode):
                        self._send_json(400, {"error": "Invalid filename"})
                        return
                    if not stat.S_ISREG(st.st_mode):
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

    return SendAcornHandler


def create_server(
    host: str = "0.0.0.0",
    port: int = 8899,
    files_dir: str = "./sendacorn-files",
    token: Optional[str] = None,
    no_auth: bool = False,
    snippets_path: Optional[str] = None,
    max_upload_mb: Optional[int] = None,
    lan_ip: Optional[str] = None,
    quiet: bool = False,
    verbose: bool = False,
) -> Tuple[ThreadingHTTPServer, SendAcornState]:
    """Instantiate a configured SendAcorn HTTP server without starting serve_forever()."""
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
    state = SendAcornState(
        files_dir=files_dir,
        prefix=prefix,
        lan_ip=detected_ip,
        port=port,
        snippets_path=snippets_path,
        max_upload_bytes=max_bytes,
    )
    handler_cls = _make_handler(state, quiet=quiet, verbose=verbose)
    httpd = ThreadingHTTPServer((host, port), handler_cls)
    httpd._quiet = quiet
    actual_port = httpd.server_address[1]
    state.port = actual_port
    return httpd, state
