"""Automated unit and live HTTP integration tests for SendAcorn."""
from __future__ import annotations

import errno
import hashlib
import http.client
import io
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Optional

from sendacorn import __version__
from sendacorn.cli import build_parser, main as cli_main
from sendacorn.qr import make_matrix, render_svg, render_terminal
from sendacorn import server as sendacorn_server
from sendacorn.server import create_server, safe_filename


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
        n = len(make_matrix(url))
        term_lines = [line.replace("\033[30;47m", "").replace("\033[0m", "") for line in term.splitlines()]
        self.assertEqual(len(term_lines), (n + 8 + 1) // 2)
        self.assertTrue(all(len(line) == n + 8 for line in term_lines))
        self.assertTrue(all(line == " " * (n + 8) for line in term_lines[:2] + term_lines[-2:]))
        self.assertTrue(all(line.startswith("    ") and line.endswith("    ") for line in term_lines))

        ascii_qr = render_terminal(url, ascii_only=True)
        self.assertIn("##", ascii_qr)
        self.assertNotIn("\033[", ascii_qr)
        ascii_lines = ascii_qr.splitlines()
        self.assertEqual(len(ascii_lines), n + 8)
        full_light = "#" * (2 * (n + 8))
        self.assertTrue(all(line == full_light for line in ascii_lines[:4] + ascii_lines[-4:]))
        self.assertTrue(all(line.startswith("#" * 8) and line.endswith("#" * 8) for line in ascii_lines))
        self.assertEqual(len(render_terminal(url, border=2, ascii_only=True).splitlines()), n + 4)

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

    def test_publish_no_overwrite_windows_branch(self) -> None:
        with mock.patch.object(sendacorn_server.os, "name", "nt"), mock.patch(
            "sendacorn.server.os.rename"
        ) as rename_mock, mock.patch("sendacorn.server.os.replace") as replace_mock:
            sendacorn_server._publish_no_overwrite("tmp.part", "dest.bin")
            rename_mock.assert_called_once_with("tmp.part", "dest.bin")
            replace_mock.assert_not_called()

            rename_mock.side_effect = FileExistsError("exists")
            with self.assertRaises(FileExistsError):
                sendacorn_server._publish_no_overwrite("tmp.part", "dest.bin")
            replace_mock.assert_not_called()

    def test_cli_validation_and_corrupt_snippets_refuse_overwrite(self) -> None:
        parser = build_parser()
        self.assertEqual(parser.prog, "sendacorn")
        self.assertEqual(parser.parse_args([]).files_dir, "./sendacorn-files")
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

    def test_snippets_file_validation_and_empty_array_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Empty array file is valid and must stay empty (not replaced by defaults)
            empty_file = os.path.join(tmp, "empty.json")
            with open(empty_file, "w", encoding="utf-8") as f:
                f.write("[]")
            httpd, state = create_server(
                host="127.0.0.1", port=0, files_dir=tmp, snippets_path=empty_file, quiet=True
            )
            try:
                self.assertEqual(state.get_snippets()["snippets"], [])
                created = state.add_snippet("Ops", "Uptime", "uptime")
                self.assertEqual(len(state.get_snippets()["snippets"]), 1)
                with open(empty_file, "r", encoding="utf-8") as f:
                    self.assertEqual(json.load(f), [created])
            finally:
                httpd.server_close()

            # Valid array file preserves entries and regenerates unsafe/duplicate IDs
            compat_file = os.path.join(tmp, "compat.json")
            with open(compat_file, "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {"id": "x'-alert(1)-'", "tag": "Git", "title": "Status", "content": "git status"},
                        {"id": "dup-id", "title": "First", "content": "echo 1"},
                        {"id": "dup-id", "tag": "", "content": "echo 2"},
                        {"title": "Title Only"},
                    ],
                    f,
                )
            httpd, state = create_server(
                host="127.0.0.1", port=0, files_dir=tmp, snippets_path=compat_file, quiet=True
            )
            try:
                loaded = state.get_snippets()["snippets"]
                self.assertEqual(len(loaded), 4)
                ids = [s["id"] for s in loaded]
                self.assertEqual(len(set(ids)), 4)
                self.assertFalse(any("'" in sid for sid in ids))
                self.assertEqual(loaded[1]["id"], "dup-id")
                self.assertNotEqual(loaded[2]["id"], "dup-id")
                self.assertEqual(loaded[2]["tag"], "General")
                self.assertEqual(loaded[2]["title"], "Untitled")
                self.assertEqual(loaded[3]["title"], "Title Only")
                self.assertEqual(loaded[3]["content"], "")
            finally:
                httpd.server_close()

            # Any invalid entry or invalid JSON root must reject the whole file untouched
            invalid_contents = [
                "null",
                '[{"title": "keep", "content": "ok"}, "bad"]',
                '[{"title": "keep", "content": "ok"}, null]',
                '[{"title": "keep", "content": "ok"}, {}]',
                '[{"title": "keep", "content": "ok"}, {"title": "  ", "content": "  "}]',
                '[{"tag": 123, "title": "keep", "content": "ok"}]',
                '[{"title": null, "content": "ok"}]',
                '[{"title": "keep", "content": []}]',
                '[{"id": 99, "title": "keep", "content": "ok"}]',
                '[{"id": null, "title": "keep", "content": "ok"}]',
                '[{"title": "keep", "content": "\\ud800"}]',
            ]
            for idx, raw_text in enumerate(invalid_contents):
                bad_path = os.path.join(tmp, f"invalid-{idx}.json")
                with open(bad_path, "w", encoding="utf-8") as f:
                    f.write(raw_text)
                with self.subTest(case=idx, raw=raw_text):
                    with self.assertRaises(ValueError):
                        create_server(
                            host="127.0.0.1", port=0, files_dir=tmp, snippets_path=bad_path, quiet=True
                        )
                    with open(bad_path, "r", encoding="utf-8") as f:
                        self.assertEqual(f.read(), raw_text)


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
        self.assertIn(b'<span class="wordmark">SendAcorn</span>', body)
        self.assertIn(b'<title>SendAcorn', body)
        self.assertIn(b'<img class="mark" src="data:image/svg+xml;base64,', body)
        self.assertIn(b'<link rel="icon" type="image/svg+xml"', body)
        self.assertIn(b'href="data:image/svg+xml;base64,', body)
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

    def test_device_headers_prefer_sendacorn_and_accept_legacy(self) -> None:
        headers = {"X-LanDesk-Client": "old-test", "X-LanDesk-Device": "Old%20Tab"}
        code, _, body = self._req(f"{self.base}/api/state", headers=headers)
        self.assertEqual(code, 200)
        devices = {d["id"]: d["label"] for d in json.loads(body)["devices"]}
        self.assertEqual(devices["old-test"], "Old Tab")

        headers.update({"X-SendAcorn-Client": "new-test", "X-SendAcorn-Device": "New%20Tab"})
        code, _, body = self._req(f"{self.base}/api/state", headers=headers)
        self.assertEqual(code, 200)
        devices = {d["id"]: d["label"] for d in json.loads(body)["devices"]}
        self.assertEqual(devices["new-test"], "New Tab")
        self.assertEqual(devices["old-test"], "Old Tab")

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
        payload = json.dumps({"text": "你好 SendAcorn 4090 🚀"}).encode("utf-8")
        code, _, body = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        res = json.loads(body)
        self.assertEqual(res["text"], "你好 SendAcorn 4090 🚀")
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

    def test_clipboard_validation_invalid_unicode_and_explicit_clear(self) -> None:
        json_hdr = {"Content-Type": "application/json"}
        code, _, body = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=json.dumps({"text": "keep-this-clip"}).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        baseline = json.loads(body)
        baseline_seq = baseline["seq"]

        invalid_payloads = [
            b"null",
            b"[]",
            b'"plain-string"',
            b"123",
            b"{}",
            b'{"clear": false}',
            b'{"device": "Mac"}',
            b'{"text": ""}',
            b'{"text": "", "clear": false}',
            b'{"text": null}',
            b'{"text": 123}',
            b'{"text": true}',
            b'{"text": ["a"]}',
            b'{"text": "ok", "device": null}',
            b'{"text": "ok", "device": 42}',
            b'{"text": "ok", "clear": "false"}',
            b'{"text": "ok", "clear": 1}',
            b'{"clear": "true"}',
            b'{"clear": 1}',
            b'{"clear": null}',
            b'{"clear": true, "text": null}',
            b'{"clear": true, "text": 123}',
            b'{"clear": true, "device": 123}',
            b'{"text": "\\ud800"}',
            b'{"text": "\\udc00"}',
            b'{"text": "ok", "device": "\\ud800"}',
            b'{"text": "\xff"}',
        ]
        for raw in invalid_payloads:
            with self.subTest(payload=raw):
                code, _, _ = self._req(
                    f"{self.base}/api/clip", method="POST", data=raw, headers=json_hdr
                )
                self.assertEqual(code, 400)

        # Clipboard and /api/state remain usable and completely unchanged
        code, _, body = self._req(f"{self.base}/api/clip")
        self.assertEqual(code, 200)
        cur = json.loads(body)
        self.assertEqual(cur["text"], "keep-this-clip")
        self.assertEqual(cur["seq"], baseline_seq)
        self.assertEqual(cur["count"], 1)

        code, _, body = self._req(f"{self.base}/api/state")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["clip"]["seq"], baseline_seq)

        # Valid surrogate pair, custom device, and clear=false stay compatible
        code, _, body = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=b'{"text": "\\ud83d\\ude80", "device": "iPhone", "clear": false}',
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        pushed = json.loads(body)
        self.assertEqual(pushed["text"], "🚀")
        self.assertEqual(pushed["item"]["device"], "iPhone")
        self.assertEqual(pushed["count"], 2)

        # Explicit clear via POST {"clear": true}
        code, _, body = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=b'{"clear": true}',
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["count"], 0)

        # Explicit clear via POST {"clear": true, "text": ""}
        code, _, _ = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=b'{"text": "second"}',
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        code, _, body = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=b'{"clear": true, "text": ""}',
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["count"], 0)

        # Explicit clear via DELETE /api/clip
        code, _, _ = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=b'{"text": "third"}',
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        code, _, body = self._req(f"{self.base}/api/clip", method="DELETE")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["count"], 0)

    def test_snippets_validation_batch_rejection_and_compatibility(self) -> None:
        json_hdr = {"Content-Type": "application/json"}
        # Seed a persisted snippet so disk file exists
        code, _, body = self._req(
            f"{self.base}/api/snippets",
            method="POST",
            data=json.dumps({"tag": "Docker", "title": "Seed", "content": "docker ps"}).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 201)
        seed = json.loads(body)
        sid = seed["id"]

        code, _, body = self._req(f"{self.base}/api/snippets")
        self.assertEqual(code, 200)
        baseline = json.loads(body)
        with open(self.snippets_file, "r", encoding="utf-8") as f:
            baseline_disk = json.load(f)
        self.assertEqual(baseline["snippets"], baseline_disk)

        invalid_snippet_bodies = [
            b"null",
            b"[]",
            b"{}",
            b'{"tag": "Ops"}',
            b'{"title": "", "content": ""}',
            b'{"title": "   ", "content": " \\t\\n "}',
            b'{"tag": null, "title": "a", "content": "b"}',
            b'{"tag": 123, "title": "a", "content": "b"}',
            b'{"title": null, "content": "b"}',
            b'{"title": 123, "content": "b"}',
            b'{"title": "a", "content": null}',
            b'{"title": "a", "content": ["b"]}',
            b'{"title": "ok", "content": "\\ud800"}',
            b'{"title": "\\ud800", "content": "ok"}',
            b'{"tag": "\\udc00", "title": "ok", "content": "ok"}',
        ]
        for raw in invalid_snippet_bodies:
            with self.subTest(endpoint="POST /api/snippets", payload=raw):
                code, _, _ = self._req(
                    f"{self.base}/api/snippets", method="POST", data=raw, headers=json_hdr
                )
                self.assertEqual(code, 400)
            with self.subTest(endpoint="PUT /api/snippets/<id>", payload=raw):
                code, _, _ = self._req(
                    f"{self.base}/api/snippets/{sid}", method="PUT", data=raw, headers=json_hdr
                )
                self.assertEqual(code, 400)

        invalid_import_bodies = [
            b"null",
            b"123",
            b"{}",
            b'{"snippets": null}',
            b'{"snippets": "bad"}',
            b'{"snippets": [{"title": "a", "content": "b"}], "replace": "false"}',
            b'{"snippets": [{"title": "a", "content": "b"}], "replace": "true"}',
            b'{"snippets": [{"title": "a", "content": "b"}], "replace": 1}',
            b'{"snippets": [{"title": "a", "content": "b"}], "replace": 0}',
            b'{"snippets": [{"title": "a", "content": "b"}], "replace": null}',
            b'{"snippets": ["bad"], "replace": true}',
            b'{"snippets": [{}], "replace": true}',
            b'{"snippets": [null], "replace": true}',
            b'{"snippets": [{"title": "Good", "content": "1"}, {}], "replace": true}',
            b'[{"title": "Good", "content": "1"}, {}]',
            b'[{"title": "Good", "content": "1"}, "bad"]',
            b'[{"title": "Good", "content": "1"}, null]',
            b'[{"title": "Good", "content": "1"}, {"title": "Bad", "content": null}]',
            b'[{"title": "Good", "content": "1"}, {"id": 123, "title": "Bad", "content": "2"}]',
            b'[{"title": "Good", "content": "1"}, {"id": null, "title": "Bad", "content": "2"}]',
            b'[{"title": "Good", "content": "1"}, {"title": "Bad", "content": "\\ud800"}]',
        ]
        for raw in invalid_import_bodies:
            with self.subTest(endpoint="POST /api/snippets/import", payload=raw):
                code, _, _ = self._req(
                    f"{self.base}/api/snippets/import", method="POST", data=raw, headers=json_hdr
                )
                self.assertEqual(code, 400)

        # Memory, seq, /api/state, and disk must remain completely unchanged
        code, _, body = self._req(f"{self.base}/api/snippets")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), baseline)
        code, _, body = self._req(f"{self.base}/api/state")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["snippets"]["seq"], baseline["seq"])
        with open(self.snippets_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), baseline_disk)

        # Valid title-only & content-only snippets remain supported
        code, _, body = self._req(
            f"{self.base}/api/snippets",
            method="POST",
            data=b'{"title": "Title Only"}',
            headers=json_hdr,
        )
        self.assertEqual(code, 201)
        self.assertEqual(json.loads(body)["content"], "")

        code, _, body = self._req(
            f"{self.base}/api/snippets",
            method="POST",
            data=b'{"content": "echo hi"}',
            headers=json_hdr,
        )
        self.assertEqual(code, 201)
        self.assertEqual(json.loads(body)["title"], "Untitled")

        # Valid array import regenerates unsafe, intra-batch duplicate, and existing colliding IDs
        code, _, body = self._req(
            f"{self.base}/api/snippets/import",
            method="POST",
            data=json.dumps(
                [
                    {"id": "bad id!'", "tag": "Git", "title": "Unsafe", "content": "git log -1"},
                    {"id": "dup-batch", "title": "Dup 1", "content": "echo 1"},
                    {"id": "dup-batch", "title": "Dup 2", "content": "echo 2"},
                    {"id": sid, "title": "Colliding", "content": "echo 3"},
                ]
            ).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["imported"], 4)
        code, _, body = self._req(f"{self.base}/api/snippets")
        snips = json.loads(body)["snippets"]
        ids = [s["id"] for s in snips]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(any("'" in x or " " in x for x in ids))
        self.assertTrue(any(s["id"] == sid and s["title"] == "Seed" for s in snips))
        self.assertTrue(any(s["id"] != sid and s["title"] == "Colliding" for s in snips))

        # Valid boolean replace import works cleanly
        code, _, body = self._req(
            f"{self.base}/api/snippets/import",
            method="POST",
            data=json.dumps(
                {
                    "snippets": [{"id": "rep-1", "tag": "Ops", "title": "Replaced", "content": "uptime"}],
                    "replace": True,
                }
            ).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["count"], 1)
        with open(self.snippets_file, "r", encoding="utf-8") as f:
            disk_after = json.load(f)
        self.assertEqual(len(disk_after), 1)
        self.assertEqual(disk_after[0]["id"], "rep-1")

    def test_snippets_atomic_persistence_fault_injection(self) -> None:
        json_hdr = {"Content-Type": "application/json"}
        # Create baseline persisted state on disk
        code, _, body = self._req(
            f"{self.base}/api/snippets",
            method="POST",
            data=json.dumps({"tag": "Docker", "title": "Original", "content": "docker ps"}).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 201)
        sid = json.loads(body)["id"]

        code, _, body = self._req(f"{self.base}/api/snippets")
        self.assertEqual(code, 200)
        baseline = json.loads(body)
        baseline_snips = baseline["snippets"]
        baseline_seq = baseline["seq"]
        with open(self.snippets_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), baseline_snips)

        def assert_unchanged() -> None:
            c, _, b = self._req(f"{self.base}/api/snippets")
            self.assertEqual(c, 200)
            cur = json.loads(b)
            self.assertEqual(cur["snippets"], baseline_snips)
            self.assertEqual(cur["seq"], baseline_seq)
            c, _, b = self._req(f"{self.base}/api/state")
            self.assertEqual(c, 200)
            st_snips = json.loads(b)["snippets"]
            self.assertEqual(st_snips["seq"], baseline_seq)
            self.assertEqual(st_snips["count"], len(baseline_snips))
            with open(self.snippets_file, "r", encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), baseline_snips)
            self.assertFalse(any(n.endswith(".tmp") for n in os.listdir(self.tmp.name)))

        with mock.patch("sendacorn.server.os.replace", side_effect=OSError("simulated disk full")):
            # 1. Add fails atomically
            code, _, _ = self._req(
                f"{self.base}/api/snippets",
                method="POST",
                data=json.dumps({"tag": "Fail", "title": "Should Not Exist", "content": "echo no"}).encode("utf-8"),
                headers=json_hdr,
            )
            self.assertEqual(code, 500)
            assert_unchanged()

            # 2. Update fails atomically without mutating existing dict in place (no shallow-copy pollution)
            code, _, _ = self._req(
                f"{self.base}/api/snippets/{sid}",
                method="PUT",
                data=json.dumps({"tag": "Mutated", "title": "Polluted", "content": "bad"}).encode("utf-8"),
                headers=json_hdr,
            )
            self.assertEqual(code, 500)
            assert_unchanged()

            # 3. Delete fails atomically
            code, _, _ = self._req(f"{self.base}/api/snippets/{sid}", method="DELETE")
            self.assertEqual(code, 500)
            assert_unchanged()

            # 4. Import merge fails atomically
            code, _, _ = self._req(
                f"{self.base}/api/snippets/import",
                method="POST",
                data=json.dumps([{"id": "imp-1", "tag": "Git", "title": "Merge Fail", "content": "git status"}]).encode("utf-8"),
                headers=json_hdr,
            )
            self.assertEqual(code, 500)
            assert_unchanged()

            # 5. Import replace fails atomically
            code, _, _ = self._req(
                f"{self.base}/api/snippets/import",
                method="POST",
                data=json.dumps(
                    {
                        "snippets": [{"id": "rep-fail", "tag": "Ops", "title": "Replace Fail", "content": "id"}],
                        "replace": True,
                    }
                ).encode("utf-8"),
                headers=json_hdr,
            )
            self.assertEqual(code, 500)
            assert_unchanged()

        # Subsequent successful writes advance seq monotonically and keep memory == disk
        code, _, body = self._req(
            f"{self.base}/api/snippets/{sid}",
            method="PUT",
            data=json.dumps({"tag": "Docker", "title": "Recovered", "content": "docker ps -a"}).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["title"], "Recovered")

        code, _, body = self._req(f"{self.base}/api/snippets")
        self.assertEqual(code, 200)
        after_update = json.loads(body)
        self.assertEqual(after_update["seq"], baseline_seq + 1)
        with open(self.snippets_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), after_update["snippets"])

        code, _, body = self._req(
            f"{self.base}/api/snippets",
            method="POST",
            data=json.dumps({"tag": "Ops", "title": "After Recovery", "content": "df -h"}).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 201)
        added_id = json.loads(body)["id"]

        code, _, body = self._req(
            f"{self.base}/api/snippets/import",
            method="POST",
            data=json.dumps([{"id": "after-imp", "tag": "Git", "title": "After Import", "content": "git diff"}]).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["seq"], baseline_seq + 3)

        code, _, _ = self._req(f"{self.base}/api/snippets/{added_id}", method="DELETE")
        self.assertEqual(code, 200)

        code, _, body = self._req(f"{self.base}/api/snippets")
        self.assertEqual(code, 200)
        final = json.loads(body)
        self.assertEqual(final["seq"], baseline_seq + 4)
        self.assertTrue(any(s["id"] == sid and s["title"] == "Recovered" for s in final["snippets"]))
        self.assertTrue(any(s["id"] == "after-imp" for s in final["snippets"]))
        self.assertFalse(any(s["id"] == added_id for s in final["snippets"]))
        with open(self.snippets_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), final["snippets"])

    def test_file_upload_atomic_no_overwrite_race_and_conflicts(self) -> None:
        # 1. Mid-upload external write must never be overwritten by default rename upload
        tmp_ready = threading.Event()
        created_temps = []
        orig_create_tmp = sendacorn_server._create_exclusive_temp_file

        def tracked_create_tmp(directory: str):
            path, fh = orig_create_tmp(directory)
            created_temps.append(path)
            tmp_ready.set()
            return path, fh

        with mock.patch("sendacorn.server._create_exclusive_temp_file", side_effect=tracked_create_tmp):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                conn.putrequest("PUT", f"/s/{self.token}/api/files/race.txt")
                conn.putheader("Content-Length", "10")
                conn.endheaders()
                conn.send(b"hello")
                self.assertTrue(tmp_ready.wait(timeout=5))

                # Hidden temp file exists in files_dir but must not appear in file listing
                self.assertEqual(len(created_temps), 1)
                tmp_base = os.path.basename(created_temps[0])
                self.assertTrue(tmp_base.startswith("."))
                code, _, body = self._req(f"{self.base}/api/files")
                self.assertEqual(code, 200)
                self.assertEqual(json.loads(body)["files"], [])

                # Concurrent conflict=overwrite for the same (or case-equivalent) name is rejected with 409
                for variant in ("race.txt", "RACE.TXT"):
                    code, _, _ = self._req(
                        f"{self.base}/api/files/{variant}?conflict=overwrite",
                        method="PUT",
                        data=b"hijack",
                    )
                    self.assertEqual(code, 409)

                # External program writes race.txt while upload is still streaming
                race_path = os.path.join(self.files_dir, "race.txt")
                with open(race_path, "wb") as ext_f:
                    ext_f.write(b"EXTERNAL_WINNER")

                # Finish original upload
                conn.send(b"world")
                resp = conn.getresponse()
                resp_body = resp.read()
                self.assertEqual(resp.status, 200)
                up = json.loads(resp_body)
                self.assertTrue(up["renamed"])
                self.assertEqual(up["name"], "race (1).txt")
                self.assertEqual(up["size"], 10)
            finally:
                conn.close()

        with open(os.path.join(self.files_dir, "race.txt"), "rb") as f:
            self.assertEqual(f.read(), b"EXTERNAL_WINNER")
        with open(os.path.join(self.files_dir, "race (1).txt"), "rb") as f:
            self.assertEqual(f.read(), b"helloworld")
        self.assertFalse(any(n.startswith(".") for n in os.listdir(self.files_dir)))

        # 2. Explicit conflict=overwrite still overwrites once no upload is in-flight
        code, _, body = self._req(
            f"{self.base}/api/files/race.txt?conflict=overwrite",
            method="PUT",
            data=b"EXPLICIT_OVERWRITE",
        )
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(body)["renamed"])
        with open(os.path.join(self.files_dir, "race.txt"), "rb") as f:
            self.assertEqual(f.read(), b"EXPLICIT_OVERWRITE")

        # 3. Persistent publish collision returns explicit 409 and cleans up temp file
        with mock.patch("sendacorn.server._publish_no_overwrite", side_effect=FileExistsError("occupied")):
            code, _, _ = self._req(f"{self.base}/api/files/busy.txt", method="PUT", data=b"data")
            self.assertEqual(code, 409)
        self.assertFalse(os.path.exists(os.path.join(self.files_dir, "busy.txt")))
        self.assertFalse(any(n.startswith(".") for n in os.listdir(self.files_dir)))

        # 4. Unsupported atomic publish filesystem fails explicitly without falling back to os.replace
        if os.name != "nt":
            with mock.patch(
                "sendacorn.server.os.link",
                side_effect=OSError(errno.EOPNOTSUPP, "hard links unsupported"),
            ), mock.patch("sendacorn.server.os.replace") as replace_mock:
                code, _, _ = self._req(f"{self.base}/api/files/noatomic.txt", method="PUT", data=b"data")
                self.assertEqual(code, 500)
                replace_mock.assert_not_called()
            self.assertFalse(os.path.exists(os.path.join(self.files_dir, "noatomic.txt")))
            self.assertFalse(any(n.startswith(".") for n in os.listdir(self.files_dir)))

        # 5. Canonically equivalent Unicode upload in-flight also rejects conflict=overwrite with 409
        nfd_conflict_name = urllib.parse.quote("cafe\u0301.txt", safe="")
        self.state.reserve_upload_name("caf\u00e9.txt", overwrite=False)
        try:
            code, _, _ = self._req(
                f"{self.base}/api/files/{nfd_conflict_name}?conflict=overwrite",
                method="PUT",
                data=b"nfd-conflict",
            )
            self.assertEqual(code, 409)
        finally:
            self.state.release_upload_name("caf\u00e9.txt")

    def test_unicode_equivalence_long_ext_part_and_percent_filenames(self) -> None:
        # 1. Unicode canonical equivalence (NFC vs NFD) and case collisions auto-rename instead of overwriting
        nfc = "caf\u00e9.txt"
        nfd = "cafe\u0301.txt"
        upper = "CAF\u00c9.TXT"

        code, _, body = self._req(
            f"{self.base}/api/files/{urllib.parse.quote(nfc, safe='')}",
            method="PUT",
            data=b"nfc-original",
        )
        self.assertEqual(code, 200)
        up1 = json.loads(body)
        self.assertFalse(up1["renamed"])

        code, _, body = self._req(
            f"{self.base}/api/files/{urllib.parse.quote(nfd, safe='')}",
            method="PUT",
            data=b"nfd-copy",
        )
        self.assertEqual(code, 200)
        up2 = json.loads(body)
        self.assertTrue(up2["renamed"])
        self.assertNotEqual(up2["name"], nfc)

        code, _, body = self._req(
            f"{self.base}/api/files/{urllib.parse.quote(upper, safe='')}",
            method="PUT",
            data=b"upper-copy",
        )
        self.assertEqual(code, 200)
        up3 = json.loads(body)
        self.assertTrue(up3["renamed"])

        # Original NFC file must remain untouched, and all copies are downloadable
        for target_name, expected_data in (
            (up1["name"], b"nfc-original"),
            (up2["name"], b"nfd-copy"),
            (up3["name"], b"upper-copy"),
        ):
            code, _, dl = self._req(f"{self.base}/api/files/{urllib.parse.quote(target_name, safe='')}")
            self.assertEqual(code, 200)
            self.assertEqual(dl, expected_data)

        # 2. 200-byte filenames with long extensions (ASCII & multibyte UTF-8) rename within <=200 UTF-8 bytes
        long_cases = [
            "a." + "b" * 198,          # 200 bytes, 199-byte extension
            "中." + "文" * 65 + "a",    # 200 bytes, multibyte UTF-8 long extension
            "中." + "b" * 193,          # 197 bytes, remaining stem budget (2 bytes) < 3-byte char
        ]
        for idx, long_name in enumerate(long_cases):
            enc_long = urllib.parse.quote(long_name, safe="")
            first_bytes = f"first-{idx}".encode()
            second_bytes = f"second-{idx}".encode()
            code, _, body = self._req(f"{self.base}/api/files/{enc_long}", method="PUT", data=first_bytes)
            self.assertEqual(code, 200)
            self.assertFalse(json.loads(body)["renamed"])

            code, _, body = self._req(f"{self.base}/api/files/{enc_long}", method="PUT", data=second_bytes)
            self.assertEqual(code, 200)
            renamed_up = json.loads(body)
            self.assertTrue(renamed_up["renamed"])
            self.assertNotEqual(renamed_up["name"], long_name)
            self.assertLessEqual(len(renamed_up["name"].encode("utf-8")), 200)

            # Renamed file must be downloadable with exact content
            code, _, dl = self._req(f"{self.base}/api/files/{urllib.parse.quote(renamed_up['name'], safe='')}")
            self.assertEqual(code, 200)
            self.assertEqual(dl, second_bytes)

        # 3. Normal user .part files are visible & downloadable; hidden residual temp files are hidden & rejected
        code, _, body = self._req(f"{self.base}/api/files/video.part", method="PUT", data=b"video-v1")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["name"], "video.part")

        code, _, body = self._req(f"{self.base}/api/files/video.part", method="PUT", data=b"video-v2")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["name"], "video (1).part")

        residual_tmp = ".sendacorn-upload-deadbeef0011223344556677.part"
        with open(os.path.join(self.files_dir, residual_tmp), "wb") as f:
            f.write(b"stale-temp")

        # 4. OS filenames with literal %XX are not double-URL-decoded; un-downloadable OS names are excluded
        literal_percent_files = {
            "100%20real.txt": b"pct-space",
            "a%2Fb.txt": b"pct-slash",
            "bad%3Aname.txt": b"pct-colon",
        }
        for pname, pdata in literal_percent_files.items():
            with open(os.path.join(self.files_dir, pname), "wb") as f:
                f.write(pdata)

        invalid_os_names = [" leading.txt", "x" * 205 + ".txt", "trailing."]
        if os.name != "nt":
            invalid_os_names.append("bad:name.txt")
        for bad_name in invalid_os_names:
            try:
                with open(os.path.join(self.files_dir, bad_name), "wb") as f:
                    f.write(b"invalid")
            except OSError:
                pass

        code, _, body = self._req(f"{self.base}/api/files")
        self.assertEqual(code, 200)
        listed = json.loads(body)["files"]
        listed_names = [item["name"] for item in listed]

        self.assertIn("video.part", listed_names)
        self.assertIn("video (1).part", listed_names)
        self.assertNotIn(residual_tmp, listed_names)
        for pname in literal_percent_files:
            self.assertIn(pname, listed_names)
        for bad_name in invalid_os_names:
            self.assertNotIn(bad_name, listed_names)

        # Every listed file must be downloadable under its exact listed name
        for item in listed:
            code, _, dl = self._req(f"{self.base}/api/files/{urllib.parse.quote(item['name'], safe='')}")
            self.assertEqual(code, 200)
            self.assertEqual(len(dl), item["size"])
            if item["name"] in literal_percent_files:
                self.assertEqual(dl, literal_percent_files[item["name"]])

        # Residual hidden temp file is also rejected on direct GET
        code, _, _ = self._req(f"{self.base}/api/files/{residual_tmp}")
        self.assertEqual(code, 400)

    def test_download_regular_file_only_exact_length_and_truncation_closes(self) -> None:
        # 1. Non-regular files (directory & FIFO) are never listed, downloaded, or deleted
        subdir = os.path.join(self.files_dir, "subdir")
        os.mkdir(subdir)
        fifo_path = os.path.join(self.files_dir, "pipe.bin")
        has_fifo = hasattr(os, "mkfifo")
        if has_fifo:
            os.mkfifo(fifo_path)

        code, _, body = self._req(f"{self.base}/api/files")
        self.assertEqual(code, 200)
        listed_names = [item["name"] for item in json.loads(body)["files"]]
        self.assertNotIn("subdir", listed_names)
        self.assertNotIn("pipe.bin", listed_names)

        code, _, _ = self._req(f"{self.base}/api/files/subdir")
        self.assertEqual(code, 404)
        code, _, _ = self._req(f"{self.base}/api/files/subdir", method="DELETE")
        self.assertEqual(code, 404)
        if has_fifo:
            code, _, _ = self._req(f"{self.base}/api/files/pipe.bin")
            self.assertEqual(code, 404)
            code, _, _ = self._req(f"{self.base}/api/files/pipe.bin", method="DELETE")
            self.assertEqual(code, 404)

        chunk = max(io.DEFAULT_BUFFER_SIZE * 2, 16384)
        orig_open = sendacorn_server._open_regular_file

        class _HookedReader:
            def __init__(self, inner, on_first_read) -> None:
                self._inner = inner
                self._on_first_read = on_first_read
                self._fired = False

            def read(self, size: int = -1) -> bytes:
                data = self._inner.read(size)
                if not self._fired:
                    self._fired = True
                    self._on_first_read()
                return data

            def close(self) -> None:
                self._inner.close()

        # 2. Growing file streams only the initially declared Content-Length and keeps HTTP/1.1 framing valid
        grow_path = os.path.join(self.files_dir, "grow.bin")
        initial_grow = b"A" * (chunk * 2)
        with open(grow_path, "wb") as f:
            f.write(initial_grow)

        def open_growing(path: str):
            fh, st = orig_open(path)
            if path == grow_path:
                def append_more() -> None:
                    with open(grow_path, "ab") as extra:
                        extra.write(b"Z" * chunk)

                return _HookedReader(fh, append_more), st
            return fh, st

        with mock.patch("sendacorn.server.CHUNK_SIZE", chunk), mock.patch(
            "sendacorn.server._open_regular_file", side_effect=open_growing
        ):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                conn.request("GET", f"/s/{self.token}/api/files/grow.bin")
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.getheader("Content-Length"), str(len(initial_grow)))
                body = resp.read()
                self.assertEqual(body, initial_grow)

                # Same keep-alive connection remains synchronized for the next request
                conn.request("GET", f"/s/{self.token}/api/info")
                resp2 = conn.getresponse()
                self.assertEqual(resp2.status, 200)
                self.assertIn("version", json.loads(resp2.read()))
            finally:
                conn.close()

        # 3. Shrinking/truncated file closes connection immediately instead of hanging or desyncing
        shrink_path = os.path.join(self.files_dir, "shrink.bin")
        initial_shrink = b"B" * (chunk * 2)
        with open(shrink_path, "wb") as f:
            f.write(initial_shrink)

        def open_shrinking(path: str):
            fh, st = orig_open(path)
            if path == shrink_path:
                return _HookedReader(fh, lambda: os.truncate(shrink_path, chunk)), st
            return fh, st

        with mock.patch("sendacorn.server.CHUNK_SIZE", chunk), mock.patch(
            "sendacorn.server._open_regular_file", side_effect=open_shrinking
        ):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                conn.request("GET", f"/s/{self.token}/api/files/shrink.bin")
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.getheader("Content-Length"), str(len(initial_shrink)))
                with self.assertRaises(http.client.IncompleteRead) as ctx:
                    resp.read()
                self.assertEqual(ctx.exception.partial, b"B" * chunk)
                self.assertEqual(ctx.exception.expected, chunk)
            finally:
                conn.close()

    def test_state_polling_unchanged_session_change_and_updates(self) -> None:
        json_hdr = {"Content-Type": "application/json"}
        big_text = "X" * (256 * 1024)

        # Empty initial state with explicit mismatched session_id must return empty items[]
        code, _, body = self._req(f"{self.base}/api/state?session_id=old-session&clip_seq=0")
        self.assertEqual(code, 200)
        st0 = json.loads(body)
        self.assertNotIn("unchanged", st0["clip"])
        self.assertEqual(st0["clip"]["items"], [])
        self.assertEqual(st0["clip"]["text"], "")

        # Post a large clip (seq=1)
        code, _, body = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=json.dumps({"text": big_text}).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        seq1 = json.loads(body)["seq"]
        sid = self.state.session_id

        # 1. Same session + same seq returns lightweight metadata without text/items
        code, _, body = self._req(f"{self.base}/api/state?session_id={sid}&clip_seq={seq1}")
        self.assertEqual(code, 200)
        self.assertLess(len(body), 4096)
        clip_same = json.loads(body)["clip"]
        self.assertTrue(clip_same.get("unchanged"))
        self.assertNotIn("text", clip_same)
        self.assertNotIn("items", clip_same)
        self.assertEqual(clip_same["seq"], seq1)

        # Legacy client sending only clip_seq still gets lightweight unchanged response
        code, _, body = self._req(f"{self.base}/api/state?clip_seq={seq1}")
        self.assertEqual(code, 200)
        self.assertLess(len(body), 4096)
        clip_legacy = json.loads(body)["clip"]
        self.assertTrue(clip_legacy.get("unchanged"))
        self.assertNotIn("text", clip_legacy)
        self.assertNotIn("items", clip_legacy)

        # Full /api/state (no params) and /api/clip remain compatible
        code, _, body = self._req(f"{self.base}/api/state")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["clip"]["text"], big_text)
        code, _, body = self._req(f"{self.base}/api/clip")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["text"], big_text)

        # 2. Cross-session poll with identical seq must return full items
        code, _, body = self._req(f"{self.base}/api/state?session_id=prev-session&clip_seq={seq1}")
        self.assertEqual(code, 200)
        clip_restarted = json.loads(body)["clip"]
        self.assertNotIn("unchanged", clip_restarted)
        self.assertEqual(clip_restarted["text"], big_text)
        self.assertEqual(len(clip_restarted["items"]), 1)

        # 3. Normal update on same session returns new items when seq advances
        code, _, body = self._req(
            f"{self.base}/api/clip",
            method="POST",
            data=json.dumps({"text": "updated-clip"}).encode("utf-8"),
            headers=json_hdr,
        )
        self.assertEqual(code, 200)
        seq2 = json.loads(body)["seq"]
        code, _, body = self._req(f"{self.base}/api/state?session_id={sid}&clip_seq={seq1}")
        self.assertEqual(code, 200)
        clip_upd = json.loads(body)["clip"]
        self.assertNotIn("unchanged", clip_upd)
        self.assertEqual(clip_upd["seq"], seq2)
        self.assertEqual(clip_upd["text"], "updated-clip")
        self.assertEqual(len(clip_upd["items"]), 2)

    def _raw_exchange(self, raw_bytes: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.settimeout(2.0)
            sock.sendall(raw_bytes)
            chunks = []
            while True:
                try:
                    data = sock.recv(65536)
                except socket.timeout:
                    break
                if not data:
                    break
                chunks.append(data)
            return b"".join(chunks)

    def test_http_framing_close_on_early_reject_and_malformed_inputs(self) -> None:
        # 1. Cross-origin POST with unconsumed body must close connection so body is never parsed as next request
        smuggled = f"GET /s/{self.token}/api/info HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n".encode("ascii")
        req = (
            f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            f"Origin: http://evil.example\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(smuggled)}\r\n"
            f"\r\n"
        ).encode("ascii") + smuggled
        raw_resp = self._raw_exchange(req)
        self.assertTrue(raw_resp.startswith(b"HTTP/1.1 403"))
        self.assertIn(b"Connection: close\r\n", raw_resp)
        self.assertEqual(raw_resp.count(b"HTTP/1.1 "), 1)

        # 2. Unknown POST path (404) with unconsumed body closes connection
        req_404 = (
            f"POST /wrong-prefix/api/clip HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            f"Content-Length: {len(smuggled)}\r\n"
            f"\r\n"
        ).encode("ascii") + smuggled
        raw_404 = self._raw_exchange(req_404)
        self.assertTrue(raw_404.startswith(b"HTTP/1.1 404"))
        self.assertIn(b"Connection: close\r\n", raw_404)
        self.assertEqual(raw_404.count(b"HTTP/1.1 "), 1)

        # 3. Duplicate Content-Length, non-decimal/overlong Content-Length, Transfer-Encoding, CL+TE are rejected & closed
        bad_framing_cases = [
            (
                f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: 2\r\n"
                f"Content-Length: 2\r\n\r\n{{}}",
                b"HTTP/1.1 400",
            ),
            (
                f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: +2\r\n\r\n{{}}",
                b"HTTP/1.1 400",
            ),
            (
                f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: 1_0\r\n\r\n0123456789",
                b"HTTP/1.1 400",
            ),
            (
                f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: {'9' * 5000}\r\n\r\n",
                b"HTTP/1.1 400",
            ),
            (
                f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Content-Type: application/json\r\n"
                f"Transfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
                b"HTTP/1.1 411",
            ),
            (
                f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: 5\r\n"
                f"Transfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
                b"HTTP/1.1 400",
            ),
        ]
        for raw_req, expected_status in bad_framing_cases:
            resp = self._raw_exchange(raw_req.encode("ascii"))
            self.assertTrue(resp.startswith(expected_status), f"Expected {expected_status!r}, got {resp[:60]!r}")
            self.assertIn(b"Connection: close\r\n", resp)

        # 4. GET and DELETE reject non-empty bodies and close; GET with Content-Length: 0 still works with keep-alive
        for method in ("GET", "DELETE"):
            raw_body_req = (
                f"{method} /s/{self.token}/api/clip HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Content-Length: 5\r\n\r\nhello"
            ).encode("ascii")
            resp = self._raw_exchange(raw_body_req)
            self.assertTrue(resp.startswith(b"HTTP/1.1 400"))
            self.assertIn(b"Connection: close\r\n", resp)

        # 5. Malformed Origin and malformed request path are handled cleanly with 403/400 + close
        bad_origin = (
            f"POST /s/{self.token}/api/clip HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            f"Origin: http://[::1\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: 2\r\n\r\n{{}}"
        ).encode("ascii")
        resp_origin = self._raw_exchange(bad_origin)
        self.assertTrue(resp_origin.startswith(b"HTTP/1.1 403"))
        self.assertIn(b"Connection: close\r\n", resp_origin)

        for bad_target in ("http://[::1/bad", "http://evil.example/foo", "//[bad", "//evil.example/foo"):
            bad_path = (
                f"GET {bad_target} HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n\r\n"
            ).encode("ascii")
            resp_path = self._raw_exchange(bad_path)
            self.assertTrue(resp_path.startswith(b"HTTP/1.1 400"), f"Target {bad_target!r}: {resp_path[:60]!r}")
            self.assertIn(b"Connection: close\r\n", resp_path)

        # Non-ASCII raw prefix paths return 404 cleanly (never TypeError/500), while percent-encoded paths work
        for raw_non_ascii in (
            f"GET /s/\xe4\xb8\xad123456789 HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nConnection: close\r\n\r\n".encode("latin-1"),
            f"GET /s/\xff/api/info HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nConnection: close\r\n\r\n".encode("latin-1"),
        ):
            resp_non_ascii = self._raw_exchange(raw_non_ascii)
            self.assertTrue(resp_non_ascii.startswith(b"HTTP/1.1 404"), f"Got {resp_non_ascii[:60]!r}")

        code, _, _ = self._req(
            f"{self.base}/api/files/{urllib.parse.quote('中文.txt', safe='')}",
            method="PUT",
            data=b"ok",
        )
        self.assertEqual(code, 200)
        code, _, dl = self._req(f"{self.base}/api/files/{urllib.parse.quote('中文.txt', safe='')}")
        self.assertEqual(code, 200)
        self.assertEqual(dl, b"ok")
        self._req(f"{self.base}/api/files/{urllib.parse.quote('中文.txt', safe='')}", method="DELETE")

        # 6. Normal keep-alive still reuses connection across requests
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("GET", f"/s/{self.token}/api/info", headers={"Content-Length": "0"})
            r1 = conn.getresponse()
            self.assertEqual(r1.status, 200)
            r1.read()
            body = json.dumps({"text": "keepalive-ok"}).encode("utf-8")
            conn.request(
                "POST",
                f"/s/{self.token}/api/clip",
                body=body,
                headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
            )
            r2 = conn.getresponse()
            self.assertEqual(r2.status, 200)
            self.assertEqual(json.loads(r2.read())["text"], "keepalive-ok")
        finally:
            conn.close()

    def test_sanitized_logs_and_quiet_verbose_modes(self) -> None:
        secret_tok = "tokSECRET123"
        secret_file = "private-report-999.txt"
        secret_query = "secretQueryVal"
        secret_exc = "SECRET_DISK_ERROR_TEXT\x1b[31m"

        for mode_quiet, mode_verbose in ((False, False), (False, True), (True, False)):
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with tempfile.TemporaryDirectory() as tmp:
                httpd, _ = create_server(
                    host="127.0.0.1",
                    port=0,
                    files_dir=tmp,
                    token=secret_tok,
                    lan_ip="192.0.2.8",
                    quiet=mode_quiet,
                    verbose=mode_verbose,
                )
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    with mock.patch("sys.stdout", out_buf), mock.patch("sys.stderr", err_buf):
                        # High-frequency poll GET
                        with urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/s/{secret_tok}/api/state?q={secret_query}",
                            timeout=5,
                        ) as resp:
                            self.assertEqual(resp.status, 200)

                        # Normal upload + download
                        req = urllib.request.Request(
                            f"http://127.0.0.1:{port}/s/{secret_tok}/api/files/{secret_file}?k={secret_query}",
                            data=b"hello",
                            method="PUT",
                        )
                        with urllib.request.urlopen(req, timeout=5) as resp:
                            self.assertEqual(resp.status, 200)

                        # Malformed request line with token, query, and ANSI control chars
                        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
                            s.sendall(
                                f"BAD /s/{secret_tok}/{secret_file}?q={secret_query}\x1b[31m\r\n\r\n".encode("latin-1")
                            )
                            s.recv(4096)

                        # Upload exception must not leak filename or exception text
                        with mock.patch(
                            "sendacorn.server._create_exclusive_temp_file",
                            side_effect=OSError(secret_exc),
                        ):
                            bad_up = urllib.request.Request(
                                f"http://127.0.0.1:{port}/s/{secret_tok}/api/files/fail-{secret_file}",
                                data=b"boom",
                                method="PUT",
                            )
                            with self.assertRaises(urllib.error.HTTPError) as ctx:
                                urllib.request.urlopen(bad_up, timeout=5)
                            self.assertEqual(ctx.exception.code, 500)

                        # Timeout error logging via handler.log_error must not leak exception text
                        handler_inst = httpd.RequestHandlerClass.__new__(httpd.RequestHandlerClass)
                        handler_inst.client_address = ("127.0.0.1", 12345)
                        handler_inst.log_error("Request timed out: %r", TimeoutError(secret_exc))
                finally:
                    httpd.shutdown()
                    httpd.server_close()
                    t.join(timeout=2)

            combined = out_buf.getvalue() + err_buf.getvalue()
            # Never leak token, filename, query, exception text, or control chars (other than \n)
            for forbidden in (secret_tok, secret_file, secret_query, "SECRET_DISK_ERROR_TEXT", "\x1b"):
                self.assertNotIn(forbidden, combined)
            self.assertFalse(any(ord(ch) < 32 and ch != "\n" for ch in combined))

            if mode_quiet:
                self.assertEqual(combined, "")
            else:
                self.assertIn("PUT files.upload 200", out_buf.getvalue())
                self.assertIn("ERROR upload_failed", err_buf.getvalue())
                self.assertIn("ERROR timeout", err_buf.getvalue())
                if mode_verbose:
                    self.assertIn("GET state 200", out_buf.getvalue())
                else:
                    self.assertNotIn("GET state 200", out_buf.getvalue())

    def test_list_files_nfc_index_linear_complexity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st = sendacorn_server.SendAcornState(files_dir=tmp, prefix="", lan_ip="192.0.2.1", port=8899)
            # Populate 200 metadata entries (including one NFD key) and 200 unmatched files + 1 NFC file
            st.record_file_meta("cafe\u0301.txt", device="NFD-Phone", renamed=False)
            for i in range(199):
                st.record_file_meta(f"meta-only-{i}.txt", device="Host", renamed=False)
            with open(os.path.join(tmp, "caf\u00e9.txt"), "wb") as f:
                f.write(b"x")
            for i in range(200):
                with open(os.path.join(tmp, f"plain-{i}.txt"), "wb") as f:
                    f.write(b"y")

            orig_norm = sendacorn_server.unicodedata.normalize
            with mock.patch("sendacorn.server.unicodedata.normalize", wraps=orig_norm) as norm_spy:
                items = st.list_files()
            # Linear: ~200 meta keys + ~201 unmatched entries (~401), far below quadratic 200*200 = 40,000
            self.assertLess(norm_spy.call_count, 600)
            cafe = next((it for it in items if orig_norm("NFC", it["name"]) == "caf\u00e9.txt"), None)
            self.assertIsNotNone(cafe)
            self.assertEqual(cafe["device"], "NFD-Phone")

    def test_snippets_inside_files_dir_hidden_and_protected(self) -> None:
        # 1. Outside snippets file (self.snippets_file) does not block same-name file inside files_dir
        code, _, body = self._req(f"{self.base}/api/files/snippets.json", method="PUT", data=b"user-file")
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(body)["renamed"])
        code, _, dl = self._req(f"{self.base}/api/files/snippets.json")
        self.assertEqual(code, 200)
        self.assertEqual(dl, b"user-file")
        code, _, _ = self._req(f"{self.base}/api/files/snippets.json", method="DELETE")
        self.assertEqual(code, 200)

        # 2. Snippets file placed inside files_dir: hidden, read/delete/overwrite blocked, default upload renamed
        with tempfile.TemporaryDirectory() as tmp:
            shared_dir = os.path.join(tmp, "shared")
            inside_snip = os.path.join(shared_dir, "playbook.json")
            httpd, _ = create_server(
                host="127.0.0.1",
                port=0,
                files_dir=shared_dir,
                token="insidetok123",
                snippets_path=inside_snip,
                lan_ip="192.0.2.7",
                quiet=True,
            )
            port = httpd.server_address[1]
            base = f"http://127.0.0.1:{port}/s/insidetok123"
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                # Before first write to disk: reserved name still protected and default upload auto-renames
                self.assertFalse(os.path.exists(inside_snip))
                for variant in ("playbook.json", "PLAYBOOK.JSON"):
                    code, _, _ = self._req(f"{base}/api/files/{variant}")
                    self.assertEqual(code, 400)
                    code, _, _ = self._req(f"{base}/api/files/{variant}", method="DELETE")
                    self.assertEqual(code, 400)
                    code, _, _ = self._req(
                        f"{base}/api/files/{variant}?conflict=overwrite", method="PUT", data=b"evil"
                    )
                    self.assertEqual(code, 400)

                code, _, body = self._req(f"{base}/api/files/playbook.json", method="PUT", data=b"upload-1")
                self.assertEqual(code, 200)
                up = json.loads(body)
                self.assertTrue(up["renamed"])
                self.assertEqual(up["name"], "playbook (1).json")

                # Persist snippets to disk via API; temp file uses hidden exclusive prefix
                created_tmp_names = []
                orig_create = sendacorn_server._create_exclusive_temp_file

                def spy_create(*args, **kwargs):
                    path, fh = orig_create(*args, **kwargs)
                    created_tmp_names.append(os.path.basename(path))
                    return path, fh

                with mock.patch("sendacorn.server._create_exclusive_temp_file", side_effect=spy_create):
                    code, _, body = self._req(
                        f"{base}/api/snippets",
                        method="POST",
                        data=json.dumps({"tag": "Ops", "title": "Disk", "content": "df -h"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                self.assertEqual(code, 201)
                self.assertTrue(os.path.isfile(inside_snip))
                self.assertTrue(any(n.startswith(".sendacorn-snippets-") for n in created_tmp_names))

                # After write: playbook.json stays hidden from listing and protected on all file routes
                code, _, body = self._req(f"{base}/api/files")
                self.assertEqual(code, 200)
                names = [item["name"] for item in json.loads(body)["files"]]
                self.assertEqual(names, ["playbook (1).json"])

                for method, suffix, data in (
                    ("GET", "", None),
                    ("DELETE", "", None),
                    ("PUT", "?conflict=overwrite", b"clobber"),
                ):
                    code, _, _ = self._req(f"{base}/api/files/playbook.json{suffix}", method=method, data=data)
                    self.assertEqual(code, 400)

                with open(inside_snip, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                self.assertTrue(any(s["title"] == "Disk" for s in saved))
            finally:
                httpd.shutdown()
                httpd.server_close()
                t.join(timeout=2)

    def test_ui_accessibility_clear_race_and_copy_guards(self) -> None:
        html_text = sendacorn_server.render_index_html(
            "/s/tok", "http://192.0.2.1:8899/s/tok/", "0.1.0"
        ).decode("utf-8")
        # Toast status role & dialog modal/a11y hooks
        self.assertIn('id="toast" role="status"', html_text)
        self.assertIn('aria-modal="true"', html_text)
        self.assertIn("deleteClipLabel", html_text)
        self.assertIn("deleteFileLabel", html_text)
        self.assertIn("editSnipLabel", html_text)
        self.assertIn("deleteSnipLabel", html_text)
        self.assertIn("trapDialogFocus", html_text)
        self.assertIn("closeQrDialog", html_text)
        # Clear race protection & non-destructive dismiss
        self.assertIn("const pendingIds = new Set(pendingClips.map", html_text)
        self.assertIn("const heldIds = new Set(heldClips.map", html_text)
        self.assertIn("staleBannerDismissed = true", html_text)
        # Do not encourage pasting secrets/keys in English placeholder
        self.assertNotIn("Paste commands, links, keys, or logs", html_text)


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
