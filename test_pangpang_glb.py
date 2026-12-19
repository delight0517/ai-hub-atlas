"""Round trip on a temp copy of PangPang: blend -> push -> same picture; edit -> different; FBX -> slot.
Needs Blender + Chrome + the game repo (skipped otherwise). Set ATLAS_SHOTS=<dir> to keep the screenshots."""
import json, os, shutil, struct, subprocess, tempfile, unittest
from pathlib import Path

from PIL import Image, ImageChops

import atlas_sync
import blender_push as bp
import pangpang_glb as pg

GAME = Path(bp.load_target("pangpang")["game_dir"])

EDIT = """
import bpy
for o in bpy.data.objects:
    if o.type == "MESH":
        o.scale = [v * 1.5 for v in o.scale]
bpy.ops.wm.save_mainfile()
"""
MAKE_FBX = """
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cone_add(radius1=0.4, depth=1.2, location=(3, 3, 3))
bpy.ops.export_scene.fbx(filepath=sys.argv[-1])
"""


def changed(a, b):
    d = ImageChops.difference(Image.open(a).convert("RGB"), Image.open(b).convert("RGB")).convert("L")
    return sum(d.histogram()[33:]) / (d.width * d.height)


def gltf(path):
    data = path.read_bytes()
    return json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])


@unittest.skipUnless((GAME / "world3d.js").is_file(), "game repo not present")
class RoundTrip(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pp_rt_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for name in ("pangpang", "vendor", "shared"):
            shutil.copytree(GAME.parent / name, self.tmp / "games" / name)
        self.game = self.tmp / "games" / "pangpang"
        targets, games = self.tmp / "targets.json", self.tmp / "games.json"
        targets.write_text(json.dumps({"pangpang": {"adapter": "pangpang", "game_dir": str(self.game)}}))
        games.write_text(json.dumps({"games": {"pangpang": {}}}))
        old = bp.TARGETS
        bp.TARGETS = targets
        self.addCleanup(setattr, bp, "TARGETS", old)
        env = {"ATLAS_SYNC_ROOT": str(self.tmp / "sync"), "ATLAS_ROBLOX_CONFIG": str(games)}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in env])
        self.shots = Path(os.environ.get("ATLAS_SHOTS") or self.tmp)

    def shot(self, name):
        p = self.shots / (name + ".png")
        pg.shot(self.game, p)
        return p

    def models(self):
        m = json.loads((self.game / "models" / "manifest.json").read_text(encoding="utf-8-sig"))["models"]
        return {s: self.game / "models" / e["file"] for s, e in m.items()}

    def blender(self, *args):
        subprocess.run([bp.find_blender({}), "--background", "--python-exit-code", "1", *args],
                       check=True, capture_output=True, timeout=300)

    def test_round_trip(self):
        pg.export(self.game, force=True)
        base = self.shot("base")
        out, ok = atlas_sync.run("sync", "pangpang")
        self.assertTrue(ok, out)
        for slot in self.models():
            atlas_sync.resolve("pangpang/" + slot, "blend")
        round_trip = self.shot("roundtrip")
        print("round trip changed pixels:", changed(base, round_trip))
        self.assertLess(changed(base, round_trip), 0.005)
        self.assertIn("cloth", [n.get("name") for n in gltf(self.models()["flag"])["nodes"]])

        edit = self.tmp / "edit.py"
        edit.write_text(EDIT)
        self.blender(str(atlas_sync.blend_path("pangpang", "crate")), "--python", str(edit))
        out, ok = atlas_sync.run("sync", "pangpang/crate")
        self.assertIn("pushed ['crate']", out)
        edited = self.shot("edited")
        print("after edit changed pixels:", changed(round_trip, edited))
        self.assertGreater(changed(round_trip, edited), 0.005)

        make, fbx = self.tmp / "make.py", self.tmp / "cone.fbx"
        make.write_text(MAKE_FBX)
        self.blender("--python", str(make), "--", str(fbx))
        print(atlas_sync.import_fbx("pangpang/rock", fbx))
        g = gltf(self.models()["rock"])
        lows = [a["min"][1] for a in g["accessors"] if a.get("type") == "VEC3" and "min" in a]
        offsets = [n.get("translation", [0, 0, 0])[1] for n in g["nodes"] if "mesh" in n]
        self.assertAlmostEqual(min(lows) + offsets[0], 0, delta=0.02)
        self.shot("fbx")


if __name__ == "__main__":
    unittest.main()
