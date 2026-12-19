"""End-to-end: textured sample blend -> push -> game manifest/GLB updated -> edit texture -> push -> rollback.
Runs on a TEMP COPY of the game; real game files are never touched."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
import blender_push as bp

GAME_SRC = Path(r"C:\Users\delig\Desktop\app dev\brainwire-wt-3d\public\games\pangpang")

MAKE = '''
import bpy, sys
out, rgb = sys.argv[sys.argv.index("--")+1], [float(x) for x in sys.argv[sys.argv.index("--")+2:]]
bpy.ops.wm.read_factory_settings(use_empty=True)
img = bpy.data.images.new("tex", 8, 8); img.pixels = (rgb + [1.0]) * 64; img.filepath_raw = out + ".png"; img.file_format = "PNG"; img.save()
col = bpy.data.collections.new("PP__crate"); bpy.context.scene.collection.children.link(col)
root = bpy.data.objects.new("PP__crate", None); col.objects.link(root)
bpy.ops.mesh.primitive_cube_add(); cube = bpy.context.active_object
for c in cube.users_collection: c.objects.unlink(cube)
col.objects.link(cube)
mat = bpy.data.materials.new("m"); mat.use_nodes = True
t = mat.node_tree.nodes.new("ShaderNodeTexImage"); t.image = img
mat.node_tree.links.new(t.outputs["Color"], mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
cube.data.materials.append(mat)
bpy.ops.wm.save_as_mainfile(filepath=out)
'''


class PushE2E(unittest.TestCase):
    def test_e2e(self):
        tmp = Path(tempfile.mkdtemp(prefix="pushtest_"))
        game = tmp / "game"; shutil.copytree(GAME_SRC, game)
        (game / "models" / "manifest.json").write_text(json.dumps({"v": 1, "models": {}}), encoding="utf-8")
        cfg = tmp / "t.json"; cfg.write_text(json.dumps({"g": {"adapter": "pangpang", "game_dir": str(game)}}))
        bp.TARGETS = cfg
        exe = bp.find_blender({})
        mk = tmp / "mk.py"; mk.write_text(MAKE)
        blend = tmp / "crate.blend"
        def make(rgb):
            subprocess.run([exe, "-b", "--factory-startup", "--python", str(mk), "--", str(blend), *map(str, rgb)], check=True, timeout=120)
        make([1, 0, 0])
        man = lambda: json.loads((game / "models" / "manifest.json").read_text())["models"]
        r = bp.push("g", blend, dry=True); self.assertEqual(r["changed"], ["crate"]); self.assertEqual(man(), {})
        r = bp.push("g", blend); self.assertTrue(r["applied"] and r["verified"])
        f1 = man()["crate"]["file"]; self.assertTrue((game / "models" / f1).exists())
        self.assertFalse(bp.push("g", blend)["applied"])  # unchanged -> skipped
        make([0, 0, 1])  # "retexture"
        r = bp.push("g", blend); self.assertTrue(r["applied"])
        f2 = man()["crate"]["file"]; self.assertNotEqual(f1, f2)
        self.assertTrue((game / "models" / f1).exists())  # old version kept
        bp.rollback("g"); self.assertEqual(man()["crate"]["file"], f1)
        bp.rollback("g"); self.assertEqual(man(), {})
        print("OK versions:", f1, f2)


if __name__ == "__main__":
    unittest.main()
