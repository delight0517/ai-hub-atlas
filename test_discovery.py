import json
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.request import urlopen
from http.server import ThreadingHTTPServer
from threading import Thread
from zipfile import ZipFile
from io import BytesIO

from discovery import describe
from agent_pack import hub_pack
from server import Handler


class DiscoveryTest(unittest.TestCase):
    def test_offline_cli(self):
        root = Path(__file__).resolve().parent
        output = subprocess.check_output(
            [sys.executable, "-B", str(root / "discovery.py"), "--json"],
            cwd=root.parent, timeout=10)
        data = json.loads(output)
        self.assertEqual(data["project_id"], "ai-hub-atlas")
        self.assertEqual(Path(data["root"]), root)
        self.assertTrue(Path(data["entrypoint_path"]).is_file())
        self.assertFalse(data["running_server_verified"])

    def test_http_discovery(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"http://127.0.0.1:{server.server_port}/api/discovery", timeout=5) as response:
                    self.assertEqual(json.load(response), describe())
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_registered_game_endpoint(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"http://127.0.0.1:{server.server_port}/api/projects", timeout=5) as response:
                    projects = json.load(response)["projects"]
                game = next(p for p in projects if p["project_id"] == "secom-recity")
                self.assertTrue(Path(game["entrypoint_path"]).is_file())
                self.assertTrue((Path(game["root"]) / game["checkpoint"]).is_file())
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_portable_hub(self):
        with ZipFile(BytesIO(hub_pack())) as archive:
            self.assertTrue({"discovery.py", "atlas-manifest.json"} <= set(archive.namelist()))
            self.assertIn("discovery.py", archive.read("AGENTS.md").decode("utf-8"))
