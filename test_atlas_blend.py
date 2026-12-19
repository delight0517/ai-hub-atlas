import json, os, tempfile, unittest
from pathlib import Path

d = tempfile.mkdtemp()
Path(d, "r.json").write_text(json.dumps({"root": d, "limits": {"max_blend_mb": 25, "max_assets": 2, "max_src_mb": 12},
                                         "prefix": {}, "assets": {}}))
os.environ["ATLAS_BLEND_REGISTRY"] = str(Path(d, "r.json"))
import atlas_blend as ab  # noqa: E402


class T(unittest.TestCase):
    def test_register(self):
        f = Path(d, "a.obj"); f.write_text("o x\n")
        self.assertTrue(ab.register("gm", "m1", "z1", "one", str(f)).startswith("OK added"))
        self.assertTrue(ab.register("gm", "m1", "z1", "one", str(f)).startswith("OK updated"))
        self.assertTrue(ab.register("gm", "m1", "z1", "two", str(f)).startswith("OK"))
        self.assertIn("full", ab.register("gm", "m1", "z1", "three", str(f)))
        self.assertIn("bad id", ab.register("G", "m1", "z1", "x1", str(f)))
        self.assertIn("ERR", ab.register("gm", "m1", "z2", "x1", str(Path(d, "no.obj"))))


if __name__ == "__main__":
    unittest.main()
