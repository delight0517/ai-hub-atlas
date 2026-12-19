"""End-to-end two-way sync on a TEMP COPY of PangPang plus a temp folder game (headless Blender)."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path
import atlas_sync as s
import blender_push as bp

GAME_SRC = Path(r"C:\Users\delig\Desktop\app dev\brainwire-wt-3d\public\games\pangpang")
EDIT = '''
import bpy, sys
for o in bpy.data.objects:
    if o.type == "MESH": o.scale.x *= float(sys.argv[-1])
bpy.ops.wm.save_mainfile()
'''


class SyncE2E(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="synctest_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.game = self.tmp / "game"
        (self.game / "models").mkdir(parents=True)
        for f in ("world3d.js", "index.html"):
            shutil.copy2(GAME_SRC / f, self.game / f)
        (self.game / "models" / "manifest.json").write_text('{"v":1,"models":{}}')
        cfg = self.tmp / "games.json"
        cfg.write_text(json.dumps({"games": {"pp": {"asset_source": ""}, "other": {"asset_source": ""}}}))
        targets = self.tmp / "targets.json"
        targets.write_text(json.dumps({"pp": {"adapter": "pangpang", "game_dir": str(self.game)}}))
        old_targets, bp.TARGETS = bp.TARGETS, targets
        self.addCleanup(setattr, bp, "TARGETS", old_targets)
        env = {"ATLAS_ROBLOX_CONFIG": str(cfg), "ATLAS_SYNC_ROOT": str(self.tmp / "blend")}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])

    def edit(self, blend, factor):
        script = self.tmp / "edit.py"
        script.write_text(EDIT)
        subprocess.run([bp.find_blender({}), "-b", "--factory-startup", str(blend), "--python-exit-code", "1",
                        "--python", str(script), "--", str(factor)], check=True, capture_output=True, timeout=120)

    def manifest(self):
        return json.loads((self.game / "models" / "manifest.json").read_text())["models"]

    def test_two_way_and_conflict(self):
        s.new("pp/crate")
        blend = s.blend_path("pp", "crate")
        self.assertEqual(s.classify("pp", "crate"), "clean")  # placeholder never auto-pushed
        self.edit(blend, 1.2)
        self.assertEqual(s.sync_one("pp", "crate")[0], "push")
        src = s.sources("pp")["crate"]
        self.assertEqual(s.classify("pp", "crate"), "clean")
        v1 = src.read_bytes()

        self.edit(blend, 1.5)
        s.sync_one("pp", "crate")
        v2 = s.sources("pp")["crate"].read_bytes()
        s.sources("pp")["crate"].write_bytes(v1)  # "AI edits the source"
        self.assertEqual(s.sync_one("pp", "crate")[0], "import")
        self.assertEqual(s.classify("pp", "crate"), "clean")  # no echo back

        self.edit(blend, 2)
        s.sources("pp")["crate"].write_bytes(v2)
        before = (blend.read_bytes(), s.sources("pp")["crate"].read_bytes())
        out, ok = s.run("sync", "pp")
        self.assertFalse(ok)
        self.assertIn("CONFLICT", out)
        self.assertEqual(before, (blend.read_bytes(), s.sources("pp")["crate"].read_bytes()))
        s.resolve("pp/crate", "blend")
        self.assertEqual(s.classify("pp", "crate"), "clean")
        self.assertNotEqual(s.sources("pp")["crate"].read_bytes(), v2)

        self.edit(blend, 1.1)
        s.sources("pp")["crate"].write_bytes(v1)
        s.resolve("pp/crate", "source")
        self.assertEqual(s.classify("pp", "crate"), "clean")
        for i in range(5):
            s.backup(blend, "pp")
        self.assertEqual(len(list((s.sync_dir("pp") / ".backups" / "crate").glob("*.blend"))), s.KEEP)

        # folder adapter: blocked until source is set, then source -> blend -> source
        out, ok = s.run("sync", "other")
        self.assertFalse(ok)
        self.assertIn("BLOCKED", out)
        d = self.tmp / "other_assets"
        d.mkdir()
        (d / "car.glb").write_bytes(v1)
        s.set_source("other", str(d))
        self.assertEqual(s.sync_one("other", "car")[0], "import")
        self.edit(s.blend_path("other", "car"), 1.3)
        self.assertEqual(s.sync_one("other", "car")[0], "push")
        self.assertNotEqual((d / "car.glb").read_bytes(), v1)
        self.assertEqual(s.classify("other", "car"), "clean")


class Prune(unittest.TestCase):
    def test_keeps_last_three_and_referenced_models(self):
        with tempfile.TemporaryDirectory() as t:
            models = Path(t, "models")
            models.mkdir()
            name = lambda i: f"crate-{i:016x}.glb"
            man = lambda i: json.dumps({"models": {"crate": {"file": name(i)}} if i else {}})
            pushes = []
            for i in range(1, 6):  # push i: backup holds version i-1, manifest moves to i
                (models / name(i)).write_bytes(b"x")
                (models / f".atlas-backup-{i}.json").write_text(man(i - 1))
                pushes.append({"adapter": "pangpang", "backup_sha": str(i)})
            (models / "manifest.json").write_text(man(5))
            (models / "mine.glb").write_bytes(b"x")
            led = bp.prune(t, {"pushes": pushes})
            self.assertEqual([p["backup_sha"] for p in led["pushes"]], ["3", "4", "5"])
            self.assertEqual(sorted(p.name for p in models.glob("*.glb")), [name(i) for i in (2, 3, 4, 5)] + ["mine.glb"])


if __name__ == "__main__":
    unittest.main()
