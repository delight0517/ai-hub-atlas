import json, os, tempfile, unittest
from pathlib import Path
d = tempfile.mkdtemp()
src = Path(d, "src"); src.mkdir(); (src / "a.glb").write_bytes(b"glTF" + b"0" * 8)
Path(d, "c.json").write_text(json.dumps({"games": {"g": {"title": "G", "asset_source": str(src), "asset_glob": ["*.glb"],
    "roblox_dir": str(Path(d, "rb")), "universe_id": "", "place_id": ""},
    "m": {"title": "M", "asset_source": "", "asset_glob": [], "roblox_dir": str(Path(d, "rm"))}}}))
os.environ["ATLAS_ROBLOX_CONFIG"] = str(Path(d, "c.json"))
os.environ.pop("ROBLOX_API_KEY", None)
import roblox_release as rr  # noqa: E402


class T(unittest.TestCase):
    def test_sync_idempotent(self):
        self.assertIn("changed 1", rr.sync_assets("g"))
        self.assertIn("changed 0", rr.sync_assets("g"))
        self.assertEqual(rr.validate("g"), "OK valid")

    def test_missing_source_blocked(self):
        self.assertTrue(rr.sync_assets("m").startswith("BLOCKED"))

    def test_publish_blocked_without_key(self):
        self.assertTrue(rr.publish("g").startswith("BLOCKED"))

    def test_rollback_needs_backups(self):
        self.assertTrue(rr.rollback("g").startswith("BLOCKED"))


if __name__ == "__main__":
    unittest.main()
