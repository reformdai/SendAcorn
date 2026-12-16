"""Automated unit and live HTTP integration tests for LanDesk."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Optional

from landesk import __version__
from landesk.cli import build_parser, main as cli_main
from landesk.qr import make_matrix, render_svg, render_terminal
from landesk.server import create_server, safe_filename


class TestQRCode(unittest.TestCase):
    def test_matrix_versions_and_invariants(self) -> None:
        cases = [
            (21, "http://10.0.0.1/"),
            (25, "http://192.0.2.5:8899/s/a1b2/"),
            (29, "http://192.0.2.102:8899/s/7e2d5a91c4b3/"),
            (33, "http://192.0.2.102:8899/s/7e2d5a91c4b3/?lang=zh&tab=files"),
            (37, "http://192.0.2.102:8899/s/7e2d5a91c4b3/version-5-test-url-payload-1234567890abcd"),
            (41, "http://192.0.2.102:8899/s/7e2d5a91c4b3/version-6-two-block-interleave-verification-0123456789abcdefghijk1234"),
        ]
        for expected_size, payload in cases:
            m = make_matrix(payload)
            self.assertEqual(len(m), expected_size)
            self.assertTrue(all(len(r) == expected_size for r in m))
            # Dark module invariant at (size - 8, 8)
            self.assertEqual(m[expected_size - 8][8], 1)
            # Top-left finder corners
            self.assertEqual(m[0][0], 1)
            self.assertEqual(m[3][3], 1)
            self.assertEqual(m[1][1], 0)
            # Timing pattern starts dark at (6, 8) and alternates
            self.assertEqual(m[6][8], 1)
            self.assertEqual(m[6][9], 0)

    def test_svg_and_terminal_render(self) -> None:
        url = "http://192.0.2.10:8899/s/abcdef123456/"
        svg = render_svg(url)
        self.assertTrue(svg.startswith("<svg "))
        self.assertTrue(svg.endswith("</svg>"))
        self.assertIn("<path d=", svg)
        term = render_terminal(url)
        self.assertIn("\033[30;47m", term)
        ascii_qr = render_terminal(url, ascii_only=True)
        self.assertIn("##", ascii_qr)
        self.assertNotIn("\033[", ascii_qr)

    def test_payload_too_long_raises(self) -> None:
        with self.assertRaises(ValueError):
            make_matrix("a" * 200)


class TestSanitizationAndConfig(unittest.TestCase):
    def test_safe_filename(self) -> None:
        self.assertEqual(safe_filename("hello.txt"), "hello.txt")
        self.assertEqual(safe_filename("John's resume.pdf"), "John's resume.pdf")
        self.assertEqual(safe_filename("%E6%B5%8B%E8%AF%95%20v1.tar.gz"), "测试 v1.tar.gz")
        self.assertEqual(safe_filename("../../etc/passwd"), "passwd")
        self.assertEqual(safe_filename(".."), "")
        self.assertEqual(safe_filename(".env"), "")
        self.assertEqual(safe_filename(".DS_Store"), "")
        self.assertEqual(safe_filename("trailing."), "")
        self.assertEqual(safe_filename("bad:name.txt"), "")
        self.assertEqual(safe_filename("bad*name?.txt"), "")
        self.assertEqual(safe_filename("ctrl\x07.txt"), "")
        self.assertEqual(safe_filename("CON"), "")
        self.assertEqual(safe_filename("nul.txt"), "")
        self.assertEqual(safe_filename("COM1.log"), "")
        self.assertEqual(safe_filename("a" * 205 + ".txt"), "")
        self.assertEqual(safe_filename(""), "")

    def test_cli_validation_and_corrupt_snippets_refuse_overwrite(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["--lan-ip", "192.0.2.55", "-v", "--max-upload-mb", "100"])
        self.assertEqual(args.lan_ip, "192.0.2.55")
        self.assertTrue(args.verbose)
        self.assertEqual(args.max_upload_mb, 100)

        with tempfile.TemporaryDirectory() as tmp:
            bad_snip = os.path.join(tmp, "broken.json")
            raw_broken = '[{"title": "precious", "content": "keep me"},]'
            with open(bad_snip, "w", encoding="utf-8") as f:
                f.write(raw_broken)

            with self.assertRaises(ValueError):
                create_server(host="127.0.0.1", port=0, files_dir=tmp, snippets_path=bad_snip, quiet=True)
            # Original broken file must remain untouched
            with open(bad_snip, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), raw_broken)

            # CLI returns non-zero exit code cleanly
            rc = cli_main(["--host", "127.0.0.1", "-p", "0", "-d", tmp, "-s", bad_snip, "--no-qr", "-q"])
            self.assertEqual(rc, 1)

            # Invalid tokens and limits rejected
            with self.assertRaises(ValueError):
                create_server(host="127.0.0.1", port=0, files_dir=tmp, token="/", quiet=True)
            with self.assertRaises(ValueError):
                create_server(host="127.0.0.1", port=0, files_dir=tmp, token="bad token/x", quiet=True)
            with self.assertRaises(ValueError):
                create_server(host="127.0.0.1", port=0, files_dir=tmp, max_upload_mb=0, quiet=True)
            with self.assertRaises(ValueError):
                create_server(host="127.0.0.1", port=0, files_dir=tmp, max_upload_mb=-5, quiet=True)


class TestLiveServer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.files_dir = os.path.join(self.tmp.name, "files")
        self.snippets_file = os.path.join(self.tmp.name, "snippets.json")
        self.token = "testtok12345"
        self.httpd, self.state = create_server(
            host="127.0.0.1",
            port=0,
            files_dir=self.files_dir,
            token=self.token,
            snippets_path=self.snippets_file,
            max_upload_mb=5,
            lan_ip="192.0.2.42",
            quiet=True,
        )
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}/s/{self.token}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def _req(
        self,
        url: str,
        method: str = "GET",
        data: Optional[bytes] = None,
        headers: Optional[Dict[str, str]] = None,
    ):
        req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            body = e.read()
            hdrs = dict(e.headers)
            code = e.code
            e.close()
            return code, hdrs, body

    def test_auth_prefix_headers_index_and_qr(self) -> None:
        code, _, _ = self._req(f"http://127.0.0.1:{self.port}/")
        self.assertEqual(code, 404)
        code, _, _ = self._req(f"http://127.0.0.1:{self.port}/s/wrongtoken/")
        self.assertEqual(code, 404)

        code, hdrs, body = self._req(f"{self.base}/")
        self.assertEqual(code, 200)
        self.assertIn("text/html", hdrs.get("Content-Type", ""))
        self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(hdrs.get("Referrer-Policy"), "no-referrer")
        self.assertIn("default-src 'self'", hdrs.get("Content-Security-Policy", ""))
        self.assertIn(f"v{__version__}".encode(), body)
        # Ensure zero inline onclick XSS patterns remain in rendered HTML
        self.assertNotIn(b"onclick=", body)

        code, hdrs, body = self._req(f"{self.base}/api/qr.svg")
        self.assertEqual(code, 200)
        self.assertIn("image/svg+xml", hdrs.get("Content-Type", ""))
        self.assertTrue(body.startswith(b"<svg "))

        # Spoofed/overlong Host header falls back safely to configured lan_ip instead of crashing
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", f"/s/{self.token}/api/qr.svg", headers={"Host": "evil.com/phish#" + "a" * 100})
        resp = conn.getresponse()
        svg_body = resp.read()
        self.assertEqual(resp.status, 200)
        self.assertTrue(svg_body.startswith(b"<svg "))
        conn.close()

        # Oversized URL returns 422 JSON instead of crashing handler
        orig_ip = self.state.lan_ip
        self.state.lan_ip = "a" * 130
        try:
            code, _, body = self._req(f"{self.base}/api/qr.svg")
            self.assertEqual(code, 422)
            self.assertIn(b"QR", body)
        finally:
            self.state.lan_ip = orig_ip

        # State & info endpoints
        code, _, body = self._req(f"{self.base}/api/info")
        self.assertEqual(code, 200)
        info = json.loads(body)
        self.assertEqual(info["max_upload_bytes"], 5 * 1024 * 1024)
        self.assertTrue(info["snippets_persisted"])

        code, _, body = self._req(f"{self.base}/api/state")
        self.assertEqual(code, 200)
        st = json.loads(body)
        self.assertEqual(st["session_id"], self.state.session_id)
        self.assertIn("clip", st)
        self.assertIn("files", st)

    def test_clipboard_stream_ram_only_and_csrf_guards(self) -> None:
        code, _, body = self._req(f"{self.base}/api/clip")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["text"], "")

        # CSRF defense: reject text/plain POST and mismatched Origin
        code, _, _ = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=b'{"text":"evil"}',
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(code, 415)

        code, _, _ = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=b'{"text":"evil"}',
            headers={"Content-Type": "application/json", "Origin": "http://evil.example"},
        )
        self.assertEqual(code, 403)

        # Valid multi-item clip flow
        payload = json.dumps({"text": "你好 LanDesk 4090 🚀"}).encode("utf-8")
        code, _, body = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        res = json.loads(body)
        self.assertEqual(res["text"], "你好 LanDesk 4090 🚀")
        self.assertEqual(res["seq"], 1)
        cid = res["item"]["id"]
        self.assertEqual(os.listdir(self.files_dir), [])

        # Delete single clip item
        code, _, body = self._req(f"{self.base}/api/clip/{cid}", method="DELETE")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["count"], 0)

    def test_read_json_413_closes_and_negative_length_rejected(self) -> None:
        # Negative Content-Length must fail immediately with 400 (not hang)
        s = socket.create_connection(("127.0.0.1", self.port), timeout=3)
        s.settimeout(3)
        try:
            s.sendall(
                f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                "Content-Type: application/json\r\n"
                "Content-Length: -1\r\n\r\n".encode()
            )
            resp = s.recv(4096)
            self.assertIn(b"400", resp.split(b"\r\n", 1)[0])
        finally:
            s.close()

        # Oversized JSON closes connection cleanly so body cannot desync next request
        s = socket.create_connection(("127.0.0.1", self.port), timeout=3)
        s.settimeout(3)
        try:
            s.sendall(
                f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {3 * 1024 * 1024}\r\n\r\n".encode()
            )
            resp = s.recv(4096)
            self.assertIn(b"413", resp.split(b"\r\n", 1)[0])
            self.assertIn(b"Connection: close", resp)
        finally:
            s.close()

    def test_streaming_file_lifecycle_rename_symlink_and_disconnect(self) -> None:
        # 2.5 MiB binary payload with Chinese filename
        fname = "测试安装包 v1.bin"
        enc = urllib.parse.quote(fname)
        blob = os.urandom(2 * 1024 * 1024 + 512 * 1024)
        expected_sha = hashlib.sha256(blob).hexdigest()

        code, _, body = self._req(f"{self.base}/api/files/{enc}", method="PUT", data=blob)
        self.assertEqual(code, 200)
        up1 = json.loads(body)
        self.assertEqual(up1["size"], len(blob))
        self.assertFalse(up1["renamed"])

        # Same-name upload auto-renames instead of silently overwriting
        code, _, body = self._req(f"{self.base}/api/files/{enc}", method="PUT", data=b"second-copy")
        self.assertEqual(code, 200)
        up2 = json.loads(body)
        self.assertTrue(up2["renamed"])
        self.assertEqual(up2["name"], "测试安装包 v1 (1).bin")

        # Original file content untouched
        code, hdrs, dl = self._req(f"{self.base}/api/files/{enc}")
        self.assertEqual(code, 200)
        self.assertEqual(hashlib.sha256(dl).hexdigest(), expected_sha)
        self.assertIn("filename*=UTF-8''", hdrs.get("Content-Disposition", ""))

        # Symlink inside files_dir must never be listed, downloaded, or deleted
        outside = os.path.join(self.tmp.name, "secret.txt")
        with open(outside, "wb") as f:
            f.write(b"TOP_SECRET")
        link_path = os.path.join(self.files_dir, "escape.txt")
        os.symlink(outside, link_path)
        code, _, body = self._req(f"{self.base}/api/files")
        names = [item["name"] for item in json.loads(body)["files"]]
        self.assertNotIn("escape.txt", names)
        code, _, _ = self._req(f"{self.base}/api/files/escape.txt")
        self.assertEqual(code, 400)
        code, _, _ = self._req(f"{self.base}/api/files/escape.txt", method="DELETE")
        self.assertEqual(code, 400)
        os.unlink(link_path)

        # Mid-upload disconnect cleans up .part file
        s = socket.create_connection(("127.0.0.1", self.port), timeout=3)
        s.sendall(
            f"PUT /s/{self.token}/api/files/aborted.bin HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            "Content-Length: 500000\r\n\r\n".encode()
            + b"partial"
        )
        time.sleep(0.15)
        s.close()
        time.sleep(0.25)
        self.assertFalse(any(n.endswith(".part") for n in os.listdir(self.files_dir)))

        # Oversized upload rejected (> 5 MiB limit configured in setUp)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.putrequest("PUT", f"/s/{self.token}/api/files/too-big.bin")
        conn.putheader("Content-Length", str(6 * 1024 * 1024))
        conn.endheaders()
        resp = conn.getresponse()
        resp.read()
        self.assertEqual(resp.status, 413)
        conn.close()

        # Hidden & oversized filenames rejected with 400 (never 500 path leak)
        code, _, _ = self._req(f"{self.base}/api/files/.env", method="PUT", data=b"SECRET=1")
        self.assertEqual(code, 400)
        code, _, body = self._req(f"{self.base}/api/files/" + "a" * 240 + ".txt", method="PUT", data=b"x")
        self.assertEqual(code, 400)
        self.assertNotIn(self.files_dir.encode(), body)

        # Delete both files + deleting again returns 404 cleanly
        for target in (fname, up2["name"]):
            code, _, body = self._req(f"{self.base}/api/files/{urllib.parse.quote(target)}", method="DELETE")
            self.assertEqual(code, 200)
            self.assertTrue(json.loads(body)["ok"])
        code, _, _ = self._req(f"{self.base}/api/files/{enc}", method="DELETE")
        self.assertEqual(code, 404)
        self.assertEqual(os.listdir(self.files_dir), [])

    def test_snippets_crud_import_sanitization_and_persistence(self) -> None:
        code, _, body = self._req(f"{self.base}/api/snippets")
        self.assertEqual(code, 200)
        init = json.loads(body)
        self.assertGreaterEqual(len(init["snippets"]), 2)

        # Create
        code, _, body = self._req(
            f"{self.base}/api/snippets",
            method="POST",
            data=json.dumps({"tag": "Docker", "title": "List containers", "content": "docker ps -a"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 201)
        created = json.loads(body)
        sid = created["id"]

        # Update
        code, _, body = self._req(
            f"{self.base}/api/snippets/{sid}",
            method="PUT",
            data=json.dumps({"tag": "Docker", "title": "List all", "content": "docker ps -a --format table"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["title"], "List all")

        # Persisted to JSON file on disk
        self.assertTrue(os.path.isfile(self.snippets_file))
        with open(self.snippets_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        self.assertTrue(any(s["id"] == sid and s["title"] == "List all" for s in saved))

        # Import merge sanitizes malicious IDs
        code, _, body = self._req(
            f"{self.base}/api/snippets/import",
            method="POST",
            data=json.dumps([{"id": "x'-alert(1)-'", "tag": "Git", "title": "Status", "content": "git status -sb"}]).encode(),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["imported"], 1)
        code, _, body = self._req(f"{self.base}/api/snippets")
        all_ids = [s["id"] for s in json.loads(body)["snippets"]]
        self.assertFalse(any("'" in x for x in all_ids))

        # Delete
        code, _, _ = self._req(f"{self.base}/api/snippets/{sid}", method="DELETE")
        self.assertEqual(code, 200)


class TestNoAuthMode(unittest.TestCase):
    def test_no_auth_serves_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            httpd, state = create_server(host="127.0.0.1", port=0, files_dir=tmp, no_auth=True, lan_ip="192.0.2.9", quiet=True)
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
            finally:
                httpd.shutdown()
                httpd.server_close()
                t.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
