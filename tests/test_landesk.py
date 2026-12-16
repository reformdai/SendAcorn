"""Automated unit and live HTTP integration tests for LanDesk."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from landesk import __version__
from landesk.qr import make_matrix, render_svg, render_terminal
from landesk.server import create_server, safe_filename


class TestQRCode(unittest.TestCase):
    def test_matrix_versions_and_invariants(self) -> None:
        cases = [
            (21, "http://10.0.0.1/"),
            (25, "http://192.168.1.5:8899/s/a1b2/"),
            (29, "http://192.168.146.102:8899/s/7e2d5a91c4b3/"),
            (33, "http://192.168.146.102:8899/s/7e2d5a91c4b3/?lang=zh&tab=files"),
            (37, "http://192.168.146.102:8899/s/7e2d5a91c4b3/version-5-test-url-payload-1234567890"),
            (41, "http://192.168.146.102:8899/s/7e2d5a91c4b3/version-6-two-block-interleave-verification-0123456789abcdefghijk"),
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
        url = "http://192.168.1.10:8899/s/abcdef123456/"
        svg = render_svg(url)
        self.assertTrue(svg.startswith("<svg "))
        self.assertTrue(svg.endswith("</svg>"))
        self.assertIn("<path d=", svg)
        term = render_terminal(url)
        self.assertIn("\033[30;47m", term)

    def test_payload_too_long_raises(self) -> None:
        with self.assertRaises(ValueError):
            make_matrix("a" * 200)


class TestSanitization(unittest.TestCase):
    def test_safe_filename(self) -> None:
        self.assertEqual(safe_filename("hello.txt"), "hello.txt")
        self.assertEqual(safe_filename("%E6%B5%8B%E8%AF%95%20v1.tar.gz"), "测试 v1.tar.gz")
        self.assertEqual(safe_filename("../../etc/passwd"), "passwd")
        self.assertEqual(safe_filename(".."), "")
        self.assertEqual(safe_filename(".env"), "")
        self.assertEqual(safe_filename(".DS_Store"), "")
        self.assertEqual(safe_filename(""), "")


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
            lan_ip="192.168.1.42",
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

    def _req(self, url: str, method: str = "GET", data: bytes | None = None, headers: dict | None = None):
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

    def test_auth_prefix_and_index_and_qr(self) -> None:
        code, _, _ = self._req(f"http://127.0.0.1:{self.port}/")
        self.assertEqual(code, 404)
        code, _, _ = self._req(f"http://127.0.0.1:{self.port}/s/wrongtoken/")
        self.assertEqual(code, 404)

        code, hdrs, body = self._req(f"{self.base}/")
        self.assertEqual(code, 200)
        self.assertIn("text/html", hdrs.get("Content-Type", ""))
        self.assertIn(f"v{__version__}".encode(), body)

        code, hdrs, body = self._req(f"{self.base}/api/qr.svg")
        self.assertEqual(code, 200)
        self.assertIn("image/svg+xml", hdrs.get("Content-Type", ""))
        self.assertTrue(body.startswith(b"<svg "))

    def test_clipboard_ram_only(self) -> None:
        code, _, body = self._req(f"{self.base}/api/clip")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["text"], "")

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
        # Verify nothing written to files_dir
        self.assertEqual(os.listdir(self.files_dir), [])

    def test_streaming_file_lifecycle_and_limits(self) -> None:
        # 2.5 MiB binary payload with Chinese filename
        fname = "测试安装包 v1.bin"
        enc = urllib.parse.quote(fname)
        blob = os.urandom(2 * 1024 * 1024 + 512 * 1024)
        expected_sha = hashlib.sha256(blob).hexdigest()

        code, _, body = self._req(f"{self.base}/api/files/{enc}", method="PUT", data=blob)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["size"], len(blob))

        code, _, body = self._req(f"{self.base}/api/files")
        self.assertEqual(code, 200)
        files = json.loads(body)["files"]
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]["name"], fname)

        code, hdrs, dl = self._req(f"{self.base}/api/files/{enc}")
        self.assertEqual(code, 200)
        self.assertEqual(hashlib.sha256(dl).hexdigest(), expected_sha)
        self.assertIn("filename*=UTF-8''", hdrs.get("Content-Disposition", ""))

        # Oversized upload rejected (> 5 MiB limit configured in setUp)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.putrequest("PUT", f"/s/{self.token}/api/files/too-big.bin")
        conn.putheader("Content-Length", str(6 * 1024 * 1024))
        conn.endheaders()
        resp = conn.getresponse()
        resp.read()
        self.assertEqual(resp.status, 413)
        conn.close()

        # Hidden file rejected
        code, _, _ = self._req(f"{self.base}/api/files/.env", method="PUT", data=b"SECRET=1")
        self.assertEqual(code, 400)

        # Delete file
        code, _, body = self._req(f"{self.base}/api/files/{enc}", method="DELETE")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["ok"])
        self.assertEqual(os.listdir(self.files_dir), [])

    def test_snippets_crud_import_and_persistence(self) -> None:
        # Initial demo snippets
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

        # Import merge
        code, _, body = self._req(
            f"{self.base}/api/snippets/import",
            method="POST",
            data=json.dumps([{"tag": "Git", "title": "Status", "content": "git status -sb"}]).encode(),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["imported"], 1)

        # Delete
        code, _, _ = self._req(f"{self.base}/api/snippets/{sid}", method="DELETE")
        self.assertEqual(code, 200)


if __name__ == "__main__":
    unittest.main()
