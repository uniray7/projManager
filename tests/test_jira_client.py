"""jira_client.py 的單元測試：用本機 HTTP 伺服器模擬 Jira。"""
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import jira_client as jc  # noqa: E402

ISSUES = [{"key": f"X-{i}"} for i in range(5)]


class Handler(BaseHTTPRequestHandler):
    seen_auth = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        Handler.seen_auth.append(self.headers.get("Authorization"))
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path == "/rest/api/2/search":
            start, size = int(q.get("startAt", ["0"])[0]), int(q["maxResults"][0])
            body = {"total": len(ISSUES), "issues": ISSUES[start:start + size]}
        elif url.path == "/rest/api/2/serverInfo":
            body = {"version": "9.12.2"}
        else:
            self.send_response(404)
            self.end_headers()
            return
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)


class PatClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def client(self, page_size=2):
        return jc.JiraClient(jc.PatTransport(self.base, "secret-token"), page_size)

    def test_bearer_token_and_get(self):
        self.assertEqual(self.client().get("/rest/api/2/serverInfo")["version"], "9.12.2")
        self.assertEqual(Handler.seen_auth[-1], "Bearer secret-token")

    def test_search_paginates(self):
        keys = [i["key"] for i in self.client(page_size=2).search("project = X", ["summary"])]
        self.assertEqual(keys, [f"X-{i}" for i in range(5)])
        self.assertEqual(len(list(self.client().search("project = X", ["summary"], limit=3))), 3)

    def test_http_error(self):
        with self.assertRaises(jc.JiraError):
            self.client().get("/rest/api/2/nope")

    def test_connect_requires_token(self):
        profile = {"base_url": self.base, "access": {"mode": "pat", "pat_env_var": "PM_TEST_NO_SUCH_VAR"}}
        with self.assertRaises(jc.JiraError) as ctx:
            jc.connect(profile)
        self.assertIn("PM_TEST_NO_SUCH_VAR", str(ctx.exception))
        with self.assertRaises(jc.JiraError):
            jc.connect({"base_url": self.base, "access": {"mode": "csv"}})


if __name__ == "__main__":
    unittest.main()
