import json
import tempfile
import unittest
from pathlib import Path

import asset_layout as L
import atlas_assets as A


class LayoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "assets"
        self.root.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_passes_check(self):
        L.scaffold(self.root, "resource_raid", "iron_sword", ["unreal", "roblox"])
        self.assertEqual(L.check(self.root), [])
        self.assertTrue((self.root / "resource_raid/iron_sword/exports/roblox").is_dir())

    def test_bad_names_rejected(self):
        with self.assertRaises(ValueError):
            L.scaffold(self.root, "game", "Bad Name")
        with self.assertRaises(FileExistsError):
            L.scaffold(self.root, "game", "ok_one")
            L.scaffold(self.root, "game", "ok_one")

    def test_check_detects_problems(self):
        d = L.scaffold(self.root, "g1", "crate_a")
        (d / "meta.json").write_text(json.dumps({"asset_id": "x", "game": "g1",
                                                 "status": "nope", "version": 0}))
        msgs = " ".join(m for _, _, m in L.check(self.root))
        self.assertIn("does not match folder", msgs)
        self.assertIn("status must be", msgs)

    def test_migrate_plan_apply_rollback_preserves_originals(self):
        src = Path(self.tmp.name) / "loose"
        src.mkdir()
        (src / "Sword Final.blend").write_bytes(b"blend")
        (src / "albedo.png").write_bytes(b"a")
        (src / "albedo_baked.png").write_bytes(b"b")
        (src / "sword.fbx").write_bytes(b"f")
        plan = L.plan_migration(src, self.root, "g1", "sword")
        self.assertFalse((self.root / "g1").exists())  # plan writes nothing
        rels = {s["rel"] for s in plan["steps"]}
        self.assertEqual(rels, {"source/sword.blend", "textures/original/albedo.png",
                                "textures/baked/albedo_baked.png", "exports/unreal/sword.fbx"})
        L.apply_migration(plan, "g1", "sword")
        self.assertTrue((src / "Sword Final.blend").is_file())  # original kept
        self.assertEqual(L.check(self.root), [])
        res = L.rollback(self.root / "g1" / "sword")
        self.assertEqual(len(res["removed"]), 4)
        self.assertTrue((src / "sword.fbx").is_file())

    def test_rollback_keeps_modified(self):
        src = Path(self.tmp.name) / "loose"
        src.mkdir()
        (src / "a.png").write_bytes(b"a")
        plan = L.plan_migration(src, self.root, "g1", "thing")
        L.apply_migration(plan, "g1", "thing")
        t = self.root / "g1/thing/textures/original/a.png"
        t.write_bytes(b"edited")
        res = L.rollback(self.root / "g1/thing")
        self.assertEqual(res["removed"], [])
        self.assertTrue(t.is_file())


class RegistryTest(unittest.TestCase):
    def test_list_search_status_bump(self):
        with tempfile.TemporaryDirectory() as t:
            L.scaffold(t, "g1", "oak_tree", ["unreal"], kind="prop")
            L.scaffold(t, "g2", "hero_knight", ["roblox"], kind="character")
            (Path(t) / "g2/hero_knight/source/hero_knight.blend").write_bytes(b"x")
            self.assertEqual(len(A.load(t)), 2)
            self.assertEqual([a["asset_id"] for a in A.search(t, "knight")], ["hero_knight"])
            self.assertEqual(len(A.search(t, engine="unreal")), 1)
            self.assertEqual(A.summary(t)["without_blend"], ["oak_tree"])
            self.assertEqual(A.set_status(t, "g1", "oak_tree", "review")["status"], "review")
            m = A.bump(t, "g1", "oak_tree")
            self.assertEqual(m["version"], 2)
            self.assertEqual(len(m["history"]), 2)
            with self.assertRaises(ValueError):
                A.set_status(t, "g1", "oak_tree", "bogus")


if __name__ == "__main__":
    unittest.main()
