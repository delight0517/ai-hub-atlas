"""atlas_blend: register game assets once, get small per-zone .blend files (headless Blender).

  python atlas_blend.py register <game> <map> <zone> <asset> <file>   # 1 line out
  python atlas_blend.py build [game[/map[/zone]]]    # only zones whose source hash changed
  python atlas_blend.py index | check | list [prefix]

Id = game/map/zone/asset (lowercase [a-z0-9_]). Registry: blend_registry.json (sources are read, never edited).
Output: <root>/<game>/<map>/<zone>.blend ; collection ATLAS__<asset> (PP__<slot> when game adapter=pangpang).
Textures stay external. Limits: <=25MB and <=40 assets per zone.
"""
import hashlib, json, os, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REG = Path(os.environ.get("ATLAS_BLEND_REGISTRY") or HERE / "blend_registry.json")
ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
EXTS = {".fbx", ".glb", ".gltf", ".obj"}
try:
    import bpy
    INSIDE = True
except ImportError:
    INSIDE = False


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()[:16]


# ---- inside Blender -------------------------------------------------------
def worker(job_p, out_p):
    job = json.load(open(job_p, encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rep = {"assets": {}, "errors": []}
    for name, src in job["assets"].items():
        before = set(bpy.data.objects.keys())
        e = os.path.splitext(src)[1].lower()
        try:
            if e == ".fbx":
                bpy.ops.import_scene.fbx(filepath=src)
            elif e in (".glb", ".gltf"):
                bpy.ops.import_scene.gltf(filepath=src)
            else:
                bpy.ops.wm.obj_import(filepath=src, forward_axis='NEGATIVE_Z', up_axis='Y')
        except Exception as ex:
            rep["errors"].append(name + ": " + str(ex).strip().splitlines()[-1][:160]); continue
        new = [o for o in bpy.data.objects if o.name not in before]
        col = bpy.data.collections.new(job["prefix"] + name)
        bpy.context.scene.collection.children.link(col)
        for o in new:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            col.objects.link(o)
        m = [o for o in new if o.type == 'MESH']
        rep["assets"][name] = len(m)
        if not m:
            rep["errors"].append(name + ": no meshes")
    os.makedirs(os.path.dirname(job["blend"]), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=job["blend"], compress=True)
    json.dump(rep, open(out_p, "w"))


# ---- outside --------------------------------------------------------------
def load():
    return json.loads(REG.read_text(encoding="utf-8"))


def save(r):
    REG.write_text(json.dumps(r, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def zones(r, only=""):
    z = {}
    for k, a in r["assets"].items():
        if k.startswith(only):
            z.setdefault("/".join(k.split("/")[:3]), {})[k.split("/")[3]] = a
    return z


def blend_of(r, zkey):
    return Path(r["root"]) / (zkey + ".blend")


def register(g, m, z, a, f):
    r = load()
    for part in (g, m, z, a):
        if not ID_RE.match(part):
            return f"ERR bad id '{part}' (use [a-z][a-z0-9_]{{1,62}})"
    p = Path(f).resolve()
    if p.suffix.lower() not in EXTS or not p.is_file():
        return f"ERR source must be existing {sorted(EXTS)}"
    key = f"{g}/{m}/{z}/{a}"
    zk = "/".join(key.split("/")[:3])
    lim = r["limits"]
    if key not in r["assets"] and len(zones(r).get(zk, {})) >= lim["max_assets"]:
        return f"ERR zone {zk} full ({lim['max_assets']} assets): pick another zone"
    if p.stat().st_size > lim["max_src_mb"] * 1e6:
        return f"ERR source >{lim['max_src_mb']}MB: split it or use a smaller zone"
    new = key not in r["assets"]
    r["assets"][key] = {"src": str(p), "sha": sha(p), "built": r["assets"].get(key, {}).get("built", "")}
    save(r)
    return f"OK {'added' if new else 'updated'} {key} -> {zk}.blend (run build)"


def find_blender():
    base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation"
    for d in sorted(base.glob("Blender *"), reverse=True):
        if (d / "blender.exe").is_file():
            return str(d / "blender.exe")
    raise SystemExit("ERR blender.exe not found")


def build(only=""):
    r, exe, out = load(), None, []
    for zk, assets in zones(r, only).items():
        stale = [a for a, v in assets.items()
                 if not Path(v["src"]).is_file() or sha(v["src"]) != v["built"]] or \
                ([] if blend_of(r, zk).exists() else list(assets))
        if not stale:
            continue
        miss = [a for a, v in assets.items() if not Path(v["src"]).is_file()]
        if miss:
            out.append(f"{zk}: SKIP missing source {miss[0]}"); continue
        exe = exe or find_blender()
        pref = r["prefix"].get(zk.split("/")[0], "ATLAS__")
        with tempfile.TemporaryDirectory() as t:
            jp, op = Path(t, "j.json"), Path(t, "o.json")
            jp.write_text(json.dumps({"assets": {a: v["src"] for a, v in assets.items()},
                                      "prefix": pref, "blend": str(blend_of(r, zk))}))
            p = subprocess.run([exe, "--background", "--factory-startup", "--python-exit-code", "1",
                                "--python", str(Path(__file__).resolve()), "--", str(jp), str(op)],
                               capture_output=True, text=True, timeout=900)
            if p.returncode or not op.exists():
                out.append(f"{zk}: FAIL {(p.stderr or p.stdout)[-120:]!r}"); continue
            rep = json.loads(op.read_text())
        mb = blend_of(r, zk).stat().st_size / 1e6
        for a in assets:
            if a in rep["assets"]:
                r["assets"][f"{zk}/{a}"]["built"] = r["assets"][f"{zk}/{a}"]["sha"]
        out.append(f"{zk}: {len(rep['assets'])} assets {mb:.1f}MB" + (f" WARN {rep['errors'][:2]}" if rep["errors"] else "")
                   + (f" OVER {r['limits']['max_blend_mb']}MB" if mb > r["limits"]["max_blend_mb"] else ""))
    save(r)
    return "\n".join(out) or "up to date"


def check():
    r, bad = load(), []
    for zk, assets in zones(r).items():
        p = blend_of(r, zk)
        if not p.exists():
            bad.append(zk + ": not built"); continue
        if p.stat().st_size / 1e6 > r["limits"]["max_blend_mb"]:
            bad.append(zk + ": over size")
        if any(v["built"] != v["sha"] for v in assets.values()):
            bad.append(zk + ": stale")
    return "\n".join(bad) or "OK", not bad


def index():
    r = load()
    rows = ["| zone | blend | assets | MB |", "|---|---|---|---|"]
    j = {}
    for zk, assets in sorted(zones(r).items()):
        p = blend_of(r, zk)
        mb = round(p.stat().st_size / 1e6, 2) if p.exists() else None
        j[zk] = {"blend": str(p), "assets": sorted(assets), "mb": mb}
        rows.append(f"| {zk} | `{p.name}` | {', '.join(sorted(assets))} | {mb} |")
    root = Path(r["root"])
    root.mkdir(parents=True, exist_ok=True)
    (root / "index.json").write_text(json.dumps(j, indent=1), encoding="utf-8")
    (root / "INDEX.md").write_text("# Blender asset index\n\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return f"{len(j)} zones -> {root / 'INDEX.md'}"


def main(a):
    c = a[0] if a else ""
    if c == "register" and len(a) == 6:
        print(register(*a[1:]))
    elif c == "build":
        print(build(a[1] if len(a) > 1 else ""))
    elif c == "index":
        print(index())
    elif c == "check":
        s, ok = check(); print(s); sys.exit(0 if ok else 1)
    elif c == "list":
        print("\n".join(sorted(k for k in load()["assets"] if k.startswith(a[1] if len(a) > 1 else ""))))
    else:
        print(__doc__)


if INSIDE and "--" in sys.argv:
    worker(*sys.argv[sys.argv.index("--") + 1:][:2])
elif __name__ == "__main__":
    main(sys.argv[1:])
