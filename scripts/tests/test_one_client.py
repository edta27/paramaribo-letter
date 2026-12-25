import contextlib
import io
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import one_client  # noqa: E402

SECRET = "sk_test_do_not_print"
READ = {"ONE_CONNECTION_KEY": "test::drive::x", "ONE_ACTION_ID": "conn_mod_def::a", "ONE_TEST_PATH": "drive/v3/files?pageSize=1"}


class Handler(BaseHTTPRequestHandler):
    requests = []
    status = 200

    def do_GET(self):
        Handler.requests.append((self.path, dict(self.headers)))
        if Handler.status == 302:
            self.send_response(302)
            self.send_header("Location", "/stolen")
            self.end_headers()
            return
        if self.path.startswith("/v1/vault/connections"):
            body = {"rows": [{"platform": "google-drive", "active": True, "key": "test::drive::x"},
                             {"platform": "gmail", "active": False}]}
        else:
            body = {"files": [{"name": "PRIVATE FILE"}]}
        self.send_response(Handler.status)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *args):
        pass


class OneClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.requests = []
        Handler.status = 200

    def run_main(self, env):
        out = io.StringIO()
        url = f"http://127.0.0.1:{self.server.server_port}"
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(one_client, "BASE_URL", url), contextlib.redirect_stdout(out):
            code = one_client.main()
        return code, out.getvalue()

    def test_no_key_skips_without_network(self):
        code, out = self.run_main({})
        self.assertEqual((code, Handler.requests), (0, []))
        self.assertIn("SKIPPED", out)

    def test_lists_only_active_apps(self):
        code, out = self.run_main({"ONE_SECRET": SECRET})
        self.assertEqual(code, 0)
        self.assertIn("Active apps: google-drive\n", out)

    def test_read_sends_headers_and_hides_contents(self):
        code, out = self.run_main({"ONE_SECRET": SECRET, **READ})
        self.assertEqual(code, 0)
        path, headers = Handler.requests[-1]
        headers = {k.lower(): v for k, v in headers.items()}
        self.assertEqual(path, "/v1/passthrough/drive/v3/files?pageSize=1")
        self.assertEqual(headers["x-one-connection-key"], READ["ONE_CONNECTION_KEY"])
        self.assertEqual(headers["x-one-action-id"], READ["ONE_ACTION_ID"])
        for private in ("PRIVATE FILE", SECRET, READ["ONE_CONNECTION_KEY"]):
            self.assertNotIn(private, out)

    def test_partial_read_settings_fail(self):
        code, _ = self.run_main({"ONE_SECRET": SECRET, "ONE_ACTION_ID": "x"})
        self.assertEqual(code, 1)

    def test_bad_key_fails_without_printing_it(self):
        Handler.status = 401
        code, out = self.run_main({"ONE_SECRET": SECRET})
        self.assertEqual(code, 1)
        self.assertIn("HTTP 401", out)
        self.assertNotIn(SECRET, out)

    def test_redirect_is_not_followed(self):
        Handler.status = 302
        code, _ = self.run_main({"ONE_SECRET": SECRET})
        self.assertEqual((code, len(Handler.requests)), (1, 1))


if __name__ == "__main__":
    unittest.main()
