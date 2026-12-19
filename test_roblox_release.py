import json, os, tempfile, unittest
from pathlib import Path
d = tempfile.mkdtemp()
src = Path(d, "src"); src.mkdir(); (src / "a.glb").write_bytes(b"glTF" + b"0" * 8)
Path(d, "c.json").write_text(json.dumps({"games": {"g": {"title": "G", "asset_source": str(src), "asset_glob": ["*.glb"],
    "roblox_dir": str(Path(d, "rb")), "universe_id": "", "place_id": ""},
    "m": {"title": "M", "asset_source": "", "asset_glob": [], "roblox_dir": str(Path(d, "rm"))}}}))
os.environ["ATLAS_ROBLOX_CONFIG"] = str(Path(d, "c.json"))
os.environ.pop("ROBLOX_API_KEY", None)
os.environ["ATLAS_ROBLOX_CRED"] = "AtlasRoblox:test-%d" % os.getpid()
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

    def test_publish_guards(self):
        rr.set_ids("g", "1", "2"); rr.scaffold("g")
        rd = Path(d, "rb"); (rd / "build").mkdir(exist_ok=True); (rd / "build" / "g.rbxlx").write_text("<x/>")
        main = rd / "src/server/Main.server.luau"
        os.environ["ROBLOX_API_KEY"] = "test"
        try:
            self.assertIn("no gameplay", rr.publish("g"))
            main.write_text("local x = 1\n")
            self.assertTrue(rr.publish("g").startswith("DRY-RUN"))
            self.assertIn("as Saved", rr.publish("g", "Published", True))
            (rd / "last_saved.sha256").write_text("2:" + rr.sha(rd / "build" / "g.rbxlx"))
            self.assertIn("gameplay_ready", rr.publish("g", "Published", True))
            (rd / "last_saved.sha256").unlink()
        finally:
            os.environ.pop("ROBLOX_API_KEY")
            main.write_text('print("G server ready")\n')

    def test_set_ids_rejects_text(self):
        self.assertTrue(rr.set_ids("g", "abc", "2").startswith("ERR"))

    def test_account(self):
        self.assertIn("someone", rr.account("someone", "5"))

    @unittest.skipUnless(os.name == "nt", "Windows Credential Manager")
    def test_key_roundtrip(self):
        try:
            rr.write_key("k" * 48)
            self.assertEqual(rr.read_key(), "k" * 48)
        finally:
            _, adv, _ = rr._cred_api()
            adv.CredDeleteW(rr.cred_target(), 1, 0)


if __name__ == "__main__":
    unittest.main()
