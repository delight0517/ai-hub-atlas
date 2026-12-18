import json
from concurrent.futures import ThreadPoolExecutor
from http.server import HTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from art_permission import GrantStore, guarded_call


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = GrantStore(Path(self.temp.name) / "grants.db")
        self.scope = {"task": "task-1", "document": "doc-1", "action": "generate"}

    def test_default_deny_and_direct_paint(self):
        for action in ("generate", "enhance", "composite"):
            self.assertFalse(self.store.authorize(dict(self.scope, action=action, approved=True))["ok"])
        for action in ("palette", "brush"):
            self.assertTrue(self.store.authorize(dict(self.scope, action=action))["ok"])
        with self.assertRaises(ValueError):
            self.store.authorize(dict(self.scope, action="unknown"))

    def test_scope_expiry_and_single_use(self):
        token = self.store.issue(self.scope)
        request = dict(self.scope, token=token)
        for key, value in (("task", "other"), ("document", "other"), ("action", "enhance")):
            self.assertFalse(self.store.authorize(dict(request, **{key: value}))["ok"])
        self.assertTrue(self.store.authorize(request)["ok"])
        self.assertFalse(self.store.authorize(request)["ok"])
        token = self.store.issue(self.scope)
        with patch("art_permission.time.time", return_value=10**12):
            self.assertFalse(self.store.authorize(dict(self.scope, token=token))["ok"])

    def test_concurrent_consumption(self):
        request = dict(self.scope, token=self.store.issue(self.scope))
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.store.authorize(request)["ok"], range(16)))
        self.assertEqual(sum(results), 1)

    def test_adapter_never_calls_tool_on_denial(self):
        calls = []
        with self.assertRaises(PermissionError):
            guarded_call(self.store, self.scope, lambda: calls.append("generate"))
        self.assertEqual(calls, [])
        guarded_call(self.store, dict(self.scope, action="brush"), lambda: calls.append("brush"))
        self.assertEqual(calls, ["brush"])

    def test_http_denies_and_validates(self):
        from server import Handler
        with patch("server.GrantStore", return_value=self.store):
            with HTTPServer(("127.0.0.1", 0), Handler) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = f"http://127.0.0.1:{server.server_port}/api/art/authorize"
                    def post(data):
                        req = urllib.request.Request(url, json.dumps(data).encode(),
                                                     {"Content-Type": "application/json"})
                        with urllib.request.urlopen(req, timeout=3) as response:
                            return json.load(response)
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        post(self.scope)
                    self.assertEqual(error.exception.code, 403)
                    self.assertTrue(post(dict(self.scope, action="brush"))["ok"])
                    self.assertTrue(post(dict(self.scope, token=self.store.issue(self.scope)))["ok"])
                finally:
                    server.shutdown()
                    thread.join(timeout=3)
