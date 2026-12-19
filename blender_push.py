"""Blender 'Push': saved .blend -> headless export -> game project (changed assets only,
backed up, rollbackable, verified).

  python blender_push.py push <game> <blend> [--dry-run]
  python blender_push.py rollback <game>
  python blender_push.py status <game>

Targets live in push_targets.json (next to this file):
  {"<game>": {"adapter": "pangpang"|"folder", "game_dir"/"dest": "...", "blender": "optional exe"}}
adapter 'pangpang': collections PP__<slot> (see ue-asset-atlas docs/PANGPANG_ROUNDTRIP.md),
                    updates models/manifest.json (web game reads it with no-cache -> refresh = live).
adapter 'folder'  : collections ATLAS__<asset> -> <asset>.glb copied into dest (Roblox/Unreal
                    import folder etc.). Textures are packed inside the GLB.
Never touches Blender UI: always `blender --background`.
"""
import argparse, hashlib, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGETS = Path(os.environ.get("ATLAS_PUSH_TARGETS") or HERE / "push_targets.json")
UE_ATLAS = HERE.parent / "ue-asset-atlas"

FOLDER_EXPORT = r'''
import bpy, sys, json, hashlib
from pathlib import Path
stage = Path(sys.argv[sys.argv.index("--") + 1]); stage.mkdir(parents=True, exist_ok=True)
rows = {}
for col in bpy.data.collections:
    if not col.name.startswith("ATLAS__"): continue
    name = col.name[7:]
    meshes = [o for o in col.all_objects if o.type == "MESH"]
    if not meshes: raise SystemExit("No meshes in " + col.name)
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes: o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    p = stage / (name + ".glb")
    bpy.ops.export_scene.gltf(filepath=str(p), export_format="GLB", use_selection=True, export_apply=True)
    rows[name] = {"file": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
if not rows: raise SystemExit("No ATLAS__ collections found")
(stage / "stage.json").write_text(json.dumps({"models": rows}, indent=2))
'''


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_target(game):
    cfg = json.loads(TARGETS.read_text(encoding="utf-8"))
    if game not in cfg:
        raise SystemExit(f"Unknown game '{game}'. Known: {', '.join(cfg)}")
    return cfg[game]


def find_blender(t):
    if t.get("blender") and os.path.isfile(t["blender"]):
        return t["blender"]
    root = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation"
    for d in sorted(root.glob("Blender *"), reverse=True):
        if (d / "blender.exe").is_file():
            return str(d / "blender.exe")
    raise SystemExit("Blender not found; set 'blender' in push_targets.json")


def load_roundtrip():
    p = UE_ATLAS / "Tools" / "pangpang_roundtrip.py"
    spec = importlib.util.spec_from_file_location("pangpang_roundtrip", p)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def run_blender(exe, blend, script, stage, extra=()):
    subprocess.run([exe, "--background", "--factory-startup", str(blend), "--python-exit-code", "1",
                    "--python", str(script), "--", *extra, str(stage)] if script.name == "folder_export.py"
                   else [exe, "--background", "--factory-startup", str(blend), "--python-exit-code", "1",
                         "--python", str(script), "--", "--stage", str(stage)],
                   check=True, timeout=300, capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0)


def ledger_path(root):
    return Path(root) / ".atlas-push" / "ledger.json"


def read_ledger(root):
    p = ledger_path(root)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"pushes": []}


def write_ledger(root, led):
    p = ledger_path(root); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(led, indent=2), encoding="utf-8")


KEEP = 3


def prune(root, led):
    """Keep only the last KEEP pushes' backups (and, for PangPang, the GLB versions they reference)."""
    drop, led["pushes"] = led["pushes"][:-KEEP], led["pushes"][-KEEP:]
    if not drop:
        return led
    root = Path(root)
    for old in drop:
        if old.get("backup_dir"):
            shutil.rmtree(old["backup_dir"], ignore_errors=True)
    if led["pushes"][-1]["adapter"] == "pangpang":
        models = root / "models"
        keep = {models / (".atlas-backup-" + p["backup_sha"] + ".json") for p in led["pushes"]}
        used = set()
        for m in [models / "manifest.json", *keep]:
            if m.is_file():
                used |= {e["file"] for e in json.loads(m.read_text(encoding="utf-8-sig"))["models"].values()}
        for old in drop:
            b = models / (".atlas-backup-" + old["backup_sha"] + ".json")
            if b in keep or not b.is_file():
                continue
            for e in json.loads(b.read_text(encoding="utf-8-sig"))["models"].values():
                if e["file"] not in used and re.fullmatch(r"\w+-[0-9a-f]{16}\.glb", e["file"]):
                    (models / e["file"]).unlink(missing_ok=True)
            b.unlink()
    return led


def push(game, blend, dry=False, stage_dir=None, target=None):
    t = target or load_target(game)
    blend = Path(blend).resolve(strict=True)
    exe = find_blender(t)
    stage = Path(stage_dir or tempfile.mkdtemp(prefix="atlas_push_"))
    if t["adapter"] == "pangpang":
        rt = load_roundtrip()
        subprocess.run([exe, "--background", "--factory-startup", str(blend), "--python-exit-code", "1",
                        "--python", str(UE_ATLAS / "Integrations/Blender/pangpang_export.py"), "--", "--stage", str(stage)],
                       check=True, timeout=300, capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0)
        game_dir = Path(t["game_dir"])
        proposal, token, models, current = rt.plan(stage, game_dir)
        changed = {s: c for s, c in proposal["changes"].items()
                   if current["models"].get(s, {}).get("file") != c["file"]}
        report = {"game": game, "changed": sorted(changed), "unchanged": sorted(set(proposal["changes"]) - set(changed))}
        if dry or not changed:
            return {**report, "applied": False, "reason": "dry-run" if dry else "no changes"}
        before = rt.sha(models / "manifest.json")
        res = rt.apply(stage, game_dir, token)
        # verify: manifest now points at existing, hash-matching files
        cur = rt.read_json(models / "manifest.json")
        for s, c in changed.items():
            assert cur["models"][s]["file"] == c["file"] and rt.sha(models / c["file"]) == c["sha256"], "verify failed " + s
        led = read_ledger(game_dir)
        led["pushes"].append({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "blend": str(blend), "adapter": "pangpang",
                              "slots": sorted(changed), "backup_sha": before, "manifest_sha": res["manifest_sha256"]})
        write_ledger(game_dir, prune(game_dir, led))
        return {**report, "applied": True, "backup": res["backup"], "verified": True}
    # folder adapter
    script = stage.parent / "folder_export.py"
    script.write_text(FOLDER_EXPORT, encoding="utf-8")
    out = stage / "out"
    run_blender(exe, blend, script, out, extra=())
    models = json.loads((out / "stage.json").read_text())["models"]
    dest = Path(t["dest"]); dest.mkdir(parents=True, exist_ok=True)
    changed = [n for n, e in models.items() if not (dest / e["file"]).exists() or sha(dest / e["file"]) != e["sha256"]]
    report = {"game": game, "changed": sorted(changed), "unchanged": sorted(set(models) - set(changed))}
    if dry or not changed:
        return {**report, "applied": False, "reason": "dry-run" if dry else "no changes"}
    bdir = dest / ".atlas-push" / "backups" / time.strftime("%Y%m%d-%H%M%S")
    bdir.mkdir(parents=True)
    rec = {}
    for n in changed:
        f = dest / models[n]["file"]
        rec[n] = {"file": f.name, "had_previous": f.exists()}
        if f.exists():
            shutil.copy2(f, bdir / f.name)
        shutil.copy2(out / f.name, f)
        assert sha(f) == models[n]["sha256"], "verify failed " + n
    led = read_ledger(dest)
    led["pushes"].append({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "blend": str(blend), "adapter": "folder",
                          "backup_dir": str(bdir), "assets": rec})
    write_ledger(dest, prune(dest, led))
    return {**report, "applied": True, "backup": str(bdir), "verified": True}


def rollback(game):
    t = load_target(game)
    root = Path(t.get("game_dir") or t["dest"])
    led = read_ledger(root)
    if not led["pushes"]:
        raise SystemExit("Nothing to roll back")
    last = led["pushes"][-1]
    if last["adapter"] == "pangpang":
        rt = load_roundtrip()
        models = root / "models"
        if rt.sha(models / "manifest.json") != last["manifest_sha"]:
            raise SystemExit("Manifest changed since last push; refusing blind rollback")
        rt.atomic_json(models / "manifest.json", rt.read_json(models / (".atlas-backup-" + last["backup_sha"] + ".json")))
    else:
        for n, r in last["assets"].items():
            f = root / r["file"]
            if r["had_previous"]:
                shutil.copy2(Path(last["backup_dir"]) / r["file"], f)
            elif f.exists():
                f.unlink()
    led["pushes"].pop(); write_ledger(root, led)
    return {"rolled_back": last["ts"]}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("push"); p.add_argument("game"); p.add_argument("blend"); p.add_argument("--dry-run", action="store_true")
    sub.add_parser("rollback").add_argument("game")
    sub.add_parser("status").add_argument("game")
    a = ap.parse_args()
    if a.cmd == "push":
        out = push(a.game, a.blend, a.dry_run)
        if out.get("applied"):
            import atlas_sync
            atlas_sync.record_if_managed(a.game, a.blend)
    elif a.cmd == "rollback":
        out = rollback(a.game)
    else:
        t = load_target(a.game); out = read_ledger(t.get("game_dir") or t["dest"])
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
