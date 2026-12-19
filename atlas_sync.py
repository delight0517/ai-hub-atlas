"""atlas_sync: two-way, on-demand sync between game asset source (GLB) and one .blend per asset.
No watcher/daemon: runs only when you call it (or from Blender 'Push' / roblox_release release).

  python atlas_sync.py status [game[/asset]]
  python atlas_sync.py sync   [game[/asset]]        # one side changed -> applied; both -> CONFLICT
  python atlas_sync.py resolve game/asset --take blend|source
  python atlas_sync.py new game/asset               # starter .blend for an asset with no source yet
  python atlas_sync.py set-source <game> <dir>      # where that game's GLB source lives
  python atlas_sync.py fbx game/asset <file.fbx>    # FBX -> blend -> GLB into the game (Blender does the FBX part)

Games come from roblox_games.json (asset_source); adapter 'pangpang' from push_targets.json.
Files: <root>/<game>/sync/<asset>.blend + state.json (last synced hashes) + .backups (3 per asset).
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

try:
    import bpy
    INSIDE = True
except ImportError:
    INSIDE = False

HERE = Path(__file__).resolve().parent
KEEP = 3


# ---- inside Blender -------------------------------------------------------
def worker(job_p):
    job = json.loads(Path(job_p).read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if job["src"].lower().endswith(".fbx"):
        from mathutils import Matrix, Vector
        bpy.ops.import_scene.fbx(filepath=job["src"])
        bpy.context.view_layer.update()
        pts = [o.matrix_world @ Vector(c) for o in bpy.data.objects if o.type == "MESH" for c in o.bound_box]
        if not pts:
            raise SystemExit("No meshes in FBX")
        lo, hi = [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]
        move = Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))  # origin = bottom center
        for o in [o for o in bpy.data.objects if o.parent is None]:
            o.matrix_world = move @ o.matrix_world
    elif job["src"]:
        bpy.ops.import_scene.gltf(filepath=job["src"])
    else:
        bpy.ops.mesh.primitive_cube_add(size=0.85, location=(0, 0, 0.425))
    new = list(bpy.data.objects)
    col = bpy.data.collections.new(job["collection"])
    bpy.context.scene.collection.children.link(col)
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
    if job["root"]:  # PangPang exporter needs a root object named like the collection (bottom-center origin)
        root = bpy.data.objects.new(job["collection"], None)
        col.objects.link(root)
        for o in new:
            if o.parent is None:
                o.parent = root
    bpy.ops.wm.save_as_mainfile(filepath=job["blend"], compress=True)


# ---- outside --------------------------------------------------------------
if not INSIDE:
    import blender_push as bp


def read_json(p, default=None):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.is_file() else default


def write_json(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def games_path():
    return Path(os.environ.get("ATLAS_ROBLOX_CONFIG") or HERE / "roblox_games.json")


def games():
    return read_json(games_path())["games"]


def sync_root():
    env = os.environ.get("ATLAS_SYNC_ROOT")
    return Path(env) if env else Path(read_json(HERE / "blend_registry.json")["root"])


def target_of(game):
    g = games().get(game)
    if g is None:
        raise SystemExit(f"ERR unknown game {game} (known: {', '.join(games())})")
    t = (read_json(bp.TARGETS) or {}).get(game, {})
    if t.get("adapter") == "pangpang":
        return t
    src = g.get("asset_source")
    return {"adapter": "folder", "dest": src, "blender": t.get("blender")} if src else {"adapter": "folder"}


def sync_dir(game):
    return sync_root() / game / "sync"


def managed(game):
    return (sync_dir(game) / "state.json").is_file()


def state(game):
    return read_json(sync_dir(game) / "state.json", {})


def source_dir(game):
    t = target_of(game)
    if t["adapter"] == "pangpang":
        return Path(t["game_dir"]) / "models"
    return Path(t["dest"]) if t.get("dest") else None


def sources(game):
    """asset name -> source GLB currently used by the game."""
    d = source_dir(game)
    if d is None or not d.is_dir():
        raise SystemExit(f"BLOCKED {game}: asset source not found ({str(d or 'not set')}); "
                         f"run: python atlas_sync.py set-source {game} <dir>")
    if target_of(game)["adapter"] == "pangpang":
        models = read_json(d / "manifest.json", {}).get("models", {})
        return {s: d / e["file"] for s, e in models.items() if (d / e["file"]).is_file()}
    return {p.stem: p for p in sorted(d.glob("*.glb"))}


def blend_path(game, name):
    return sync_dir(game) / f"{name}.blend"


def digest(p):
    return bp.sha(p) if p and Path(p).is_file() else None


def assets(game, only=""):
    names = set(sources(game)) | set(state(game)) | {p.stem for p in sync_dir(game).glob("*.blend")}
    return sorted(n for n in names if not only or n == only)


def classify(game, name):
    s = digest(sources(game).get(name))
    b = digest(blend_path(game, name))
    base = state(game).get(name)
    if base is None:
        if s and b:
            return "conflict"
        return "import" if s else ("push" if b else "clean")
    if b is None:
        return "import" if s else "clean"
    changed_s, changed_b = s != base["src"], b != base["blend"]
    if s is None and base["src"]:
        return "conflict" if changed_b else "source-removed"
    if changed_s and changed_b:
        return "conflict"
    return "import" if changed_s else ("push" if changed_b else "clean")


def record(game, name):
    st = state(game)
    st[name] = {"src": digest(sources(game).get(name)), "blend": digest(blend_path(game, name)),
                "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    write_json(sync_dir(game) / "state.json", st)


def record_if_managed(game, blend):
    """Called after a direct blender_push so it is not later seen as a conflict."""
    blend = Path(blend).resolve()
    if game in games() and blend.parent == sync_dir(game).resolve():
        record(game, blend.stem)


def backup(path, game):
    if not path or not Path(path).is_file():
        return
    d = sync_dir(game) / ".backups" / Path(path).stem
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, d / f"{time.time_ns()}{Path(path).suffix}")
    for old in sorted(d.glob("*" + Path(path).suffix))[:-KEEP]:
        old.unlink()


def make_blend(game, name, src):
    out = blend_path(game, name)
    out.parent.mkdir(parents=True, exist_ok=True)
    pp = target_of(game)["adapter"] == "pangpang"
    job = {"src": str(src) if src else "", "blend": str(out), "root": pp,
           "collection": ("PP__" if pp else "ATLAS__") + name}
    with tempfile.TemporaryDirectory() as t:
        jp = Path(t, "job.json")
        jp.write_text(json.dumps(job), encoding="utf-8")
        tmp_blend = Path(t, "out.blend")
        jp.write_text(json.dumps({**job, "blend": str(tmp_blend)}), encoding="utf-8")
        p = subprocess.run([bp.find_blender(target_of(game)), "--background", "--factory-startup",
                            "--python-exit-code", "1", "--python", str(Path(__file__).resolve()), "--", str(jp)],
                           capture_output=True, text=True, timeout=300,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        if p.returncode or not tmp_blend.is_file():
            raise SystemExit(f"ERR import {game}/{name}: {(p.stderr or p.stdout)[-300:]}")
        backup(out, game)
        shutil.move(str(tmp_blend), out)


def do_push(game, name):
    backup(sources(game).get(name), game)
    r = bp.push(game, blend_path(game, name), target=target_of(game))
    record(game, name)
    return f"pushed {r['changed']}" if r.get("applied") else "no export change"


def do_import(game, name):
    make_blend(game, name, sources(game)[name])
    record(game, name)
    return "blend updated from source"


def sync_one(game, name):
    kind = classify(game, name)
    if kind == "push":
        return kind, do_push(game, name)
    if kind == "import":
        return kind, do_import(game, name)
    hint = {"conflict": f"both sides changed, nothing overwritten: resolve {game}/{name} --take blend|source",
            "source-removed": f"source gone; restore it or: resolve {game}/{name} --take blend"}
    return kind, hint.get(kind, "")


def run(cmd, spec=""):
    """status|sync for all games or game[/asset]. Returns (lines, ok)."""
    only_game, _, only = spec.partition("/")
    lines, ok = [], True
    for game in ([only_game] if only_game else list(games())):
        if not only_game and source_dir(game) is None:
            lines.append(f"{game}: parked (no source set)")
            continue
        try:
            names = assets(game, only)
            if not names:
                lines.append(f"{game}: no assets yet")
            for n in names:
                kind, msg = (classify(game, n), "") if cmd == "status" else sync_one(game, n)
                ok &= kind not in ("conflict", "source-removed")
                lines.append(f"{game}/{n}: {kind.upper() if kind == 'conflict' else kind} {msg}".rstrip())
        except SystemExit as e:
            lines.append(str(e))
            ok = False
    return "\n".join(lines), ok


def split(spec):
    game, _, name = spec.partition("/")
    if not name or not name.replace("_", "").replace("-", "").isalnum():
        raise SystemExit("ERR use game/asset")
    target_of(game)
    return game, name


def resolve(spec, take):
    game, name = split(spec)
    if take == "blend":
        if not blend_path(game, name).is_file():
            raise SystemExit("ERR no blend for " + spec)
        return f"{spec}: {do_push(game, name)}"
    if name not in sources(game):
        raise SystemExit("ERR no source for " + spec)
    return f"{spec}: {do_import(game, name)} (old blend in .backups)"


def new(spec):
    game, name = split(spec)
    if blend_path(game, name).exists() or name in sources(game):
        raise SystemExit("ERR exists: use sync")
    if target_of(game)["adapter"] == "pangpang" and name not in bp.load_roundtrip().SLOTS:
        raise SystemExit("ERR PangPang slots: " + ", ".join(sorted(bp.load_roundtrip().SLOTS)))
    make_blend(game, name, None)
    record(game, name)  # placeholder cube is not pushed until you edit and save
    return f"OK {blend_path(game, name)}"


def import_fbx(spec, fbx):
    game, name = split(spec)
    src = Path(fbx).resolve()
    if not src.is_file() or src.suffix.lower() != ".fbx":
        raise SystemExit(f"ERR not an FBX file: {src}")
    if target_of(game)["adapter"] == "pangpang" and name not in bp.load_roundtrip().SLOTS:
        raise SystemExit("ERR PangPang slots: " + ", ".join(sorted(bp.load_roundtrip().SLOTS)))
    make_blend(game, name, src)  # old blend goes to .backups
    return f"{spec}: {do_push(game, name)}"


def set_source(game, directory):
    data = read_json(games_path())
    if game not in data["games"]:
        raise SystemExit("ERR unknown game " + game)
    d = Path(directory).resolve()
    if not d.is_dir():
        raise SystemExit(f"ERR not a folder: {d}")
    g = data["games"][game]
    g["asset_source"] = d.as_posix()
    g.pop("note", None)
    write_json(games_path(), data)
    return f"OK {game} source = {d}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["status", "sync", "resolve", "new", "set-source", "fbx"])
    ap.add_argument("spec", nargs="?", default="")
    ap.add_argument("directory", nargs="?")
    ap.add_argument("--take", choices=["blend", "source"])
    a = ap.parse_args(argv)
    if a.cmd in ("status", "sync"):
        out, ok = run(a.cmd, a.spec)
        print(out)
        return 0 if ok else 2
    if a.cmd == "resolve":
        if not a.take:
            ap.error("--take blend|source required")
        print(resolve(a.spec, a.take))
    elif a.cmd == "new":
        print(new(a.spec))
    elif a.cmd == "fbx":
        if not a.directory:
            ap.error("FBX file required")
        print(import_fbx(a.spec, a.directory))
    else:
        if not a.directory:
            ap.error("directory required")
        print(set_source(a.spec, a.directory))
    return 0


if INSIDE and "--" in sys.argv:
    worker(sys.argv[sys.argv.index("--") + 1])
elif __name__ == "__main__":
    sys.exit(main())
