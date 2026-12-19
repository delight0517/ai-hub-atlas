"""Blender-friendly asset layout: new | check | migrate | rollback.

Layout (see docs/ASSET_LAYOUT.md):
  <root>/<game>/<asset_id>/
      meta.json
      source/<asset_id>.blend          (+ other DCC sources)
      textures/original/  textures/baked/
      exports/<engine>/                (unreal, unity, roblox, godot, web, generic)
Original files are never deleted or overwritten: migrate COPIES, and rollback only
removes files that migrate itself created (recorded in a journal).
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 1
ENGINES = ("unreal", "unity", "roblox", "godot", "web", "generic")
STATUSES = ("draft", "wip", "review", "approved", "shipped", "deprecated")
SUBDIRS = ("source", "textures/original", "textures/baked") + tuple(
    "exports/" + e for e in ENGINES)
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
DEFAULT_CONVENTIONS = {"unit": "meter", "unit_scale": 1.0,
                       "up_axis": "Z", "forward_axis": "-Y",
                       "texture_naming": "<asset_id>_<channel>[_<udim>].png",
                       "export_naming": "<asset_id>[_lodN].<ext>"}
SOURCE_EXT = {".blend", ".spp", ".psd", ".kra", ".zpr", ".ztl", ".mb", ".ma"}
TEXTURE_EXT = {".png", ".jpg", ".jpeg", ".tga", ".exr", ".tif", ".tiff", ".bmp"}
EXPORT_EXT = {".fbx": "unreal", ".glb": "web", ".gltf": "web", ".obj": "generic",
              ".usd": "generic", ".usdz": "generic", ".uasset": "unreal"}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not s or not s[0].isalpha():
        s = "a_" + s
    return s[:63]


def asset_dir(root, game, asset_id):
    if not NAME_RE.match(game) or not NAME_RE.match(asset_id):
        raise ValueError("game/asset_id must match [a-z][a-z0-9_]{1,62}")
    return Path(root) / game / asset_id


def new_meta(game, asset_id, engines, owner, kind="prop"):
    return {"schema": SCHEMA, "asset_id": asset_id, "game": game, "kind": kind,
            "status": "draft", "version": 1, "owner": owner,
            "engines": list(engines), "conventions": dict(DEFAULT_CONVENTIONS),
            "tags": [], "created": now(), "updated": now(), "history": []}


def scaffold(root, game, asset_id, engines=("unreal",), owner="unassigned", kind="prop"):
    for e in engines:
        if e not in ENGINES:
            raise ValueError("unknown engine " + e)
    d = asset_dir(root, game, asset_id)
    if (d / "meta.json").exists():
        raise FileExistsError(str(d / "meta.json"))
    for s in SUBDIRS:
        (d / s).mkdir(parents=True, exist_ok=True)
        (d / s / ".gitkeep").touch()
    meta = new_meta(game, asset_id, engines, owner, kind)
    (d / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return d


def check(root, game=None):
    """Return list of (severity, path, message). Read-only."""
    root = Path(root)
    issues = []
    for g in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        if game and g.name != game:
            continue
        for a in sorted(p for p in g.iterdir() if p.is_dir()):
            issues += check_asset(a, g.name)
    return issues


def check_asset(d, game):
    d = Path(d)
    out = []
    aid = d.name
    if not NAME_RE.match(aid):
        out.append(("error", str(d), "asset id must be lowercase snake_case"))
    mp = d / "meta.json"
    if not mp.is_file():
        return out + [("error", str(d), "missing meta.json")]
    try:
        meta = json.loads(mp.read_text(encoding="utf-8"))
    except ValueError:
        return out + [("error", str(mp), "meta.json is not valid JSON")]
    if meta.get("asset_id") != aid:
        out.append(("error", str(mp), "asset_id does not match folder name"))
    if meta.get("game") != game:
        out.append(("error", str(mp), "game does not match parent folder"))
    if meta.get("status") not in STATUSES:
        out.append(("error", str(mp), "status must be one of " + ",".join(STATUSES)))
    if not isinstance(meta.get("version"), int) or meta["version"] < 1:
        out.append(("error", str(mp), "version must be integer >= 1"))
    conv = meta.get("conventions", {})
    if conv.get("up_axis") != "Z" or conv.get("unit") != "meter":
        out.append(("warn", str(mp), "non-standard unit/axis (expected meter, Z-up)"))
    for s in SUBDIRS:
        if not (d / s).is_dir():
            out.append(("error", str(d / s), "missing folder"))
    blends = list((d / "source").glob("*.blend")) if (d / "source").is_dir() else []
    if meta.get("status") not in ("draft",) and not blends:
        out.append(("warn", str(d / "source"), "no .blend source for non-draft asset"))
    for b in blends:
        if b.stem != aid:
            out.append(("warn", str(b), "blend name should be %s.blend" % aid))
    for e in meta.get("engines", []):
        if e not in ENGINES:
            out.append(("error", str(mp), "unknown engine " + e))
    return out


def plan_migration(src, root, game, asset_id):
    """Plan copying a loose folder into the layout. Pure; nothing is written."""
    src = Path(src)
    dest = asset_dir(root, game, asset_id)
    steps = []
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        ext = f.suffix.lower()
        if ext in SOURCE_EXT:
            sub = "source"
            name = asset_id + ext if ext == ".blend" and not steps_has(steps, "source", ".blend") else f.name
        elif ext in TEXTURE_EXT:
            sub = "textures/baked" if re.search(r"bake|baked", f.stem, re.I) else "textures/original"
            name = f.name
        elif ext in EXPORT_EXT:
            sub = "exports/" + EXPORT_EXT[ext]
            name = f.name
        else:
            continue
        steps.append({"from": str(f), "to": str(dest / sub / name),
                      "rel": sub + "/" + name})
    return {"asset_dir": str(dest), "steps": steps}


def steps_has(steps, sub, ext):
    return any(s["rel"].startswith(sub + "/") and s["rel"].endswith(ext) for s in steps)


def apply_migration(plan, game, asset_id, engines=("unreal",), owner="unassigned"):
    dest = Path(plan["asset_dir"])
    created = []
    if not (dest / "meta.json").exists():
        scaffold(dest.parent.parent, game, asset_id, engines, owner)
        created.append(str(dest / "meta.json"))
    journal = {"created_files": created, "copied": [], "when": now()}
    for s in plan["steps"]:
        t = Path(s["to"])
        if t.exists():
            continue  # never overwrite
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s["from"], t)
        journal["copied"].append({"to": s["to"], "sha256": sha256(t)})
    (dest / ".migrate_journal.json").write_text(json.dumps(journal, indent=2), encoding="utf-8")
    return journal


def rollback(asset_dir_path):
    """Remove only files migrate copied, and only if unchanged since."""
    d = Path(asset_dir_path)
    jp = d / ".migrate_journal.json"
    journal = json.loads(jp.read_text(encoding="utf-8"))
    removed, kept = [], []
    for c in journal["copied"]:
        t = Path(c["to"])
        if t.is_file() and sha256(t) == c["sha256"]:
            t.unlink()
            removed.append(str(t))
        else:
            kept.append(str(t))
    jp.rename(jp.with_name(".migrate_journal.rolled_back.json"))
    return {"removed": removed, "kept_modified_or_missing": kept}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("root"), n.add_argument("game"), n.add_argument("asset_id")
    n.add_argument("--engines", default="unreal")
    n.add_argument("--owner", default="unassigned")
    n.add_argument("--kind", default="prop")
    c = sub.add_parser("check")
    c.add_argument("root"), c.add_argument("--game")
    m = sub.add_parser("migrate")
    m.add_argument("src"), m.add_argument("root"), m.add_argument("game"), m.add_argument("asset_id")
    m.add_argument("--engines", default="unreal")
    m.add_argument("--apply", action="store_true", help="execute (default: print plan only)")
    r = sub.add_parser("rollback")
    r.add_argument("asset_dir")
    a = ap.parse_args(argv)
    if a.cmd == "new":
        d = scaffold(a.root, a.game, a.asset_id, a.engines.split(","), a.owner, a.kind)
        print(json.dumps({"created": str(d)}))
    elif a.cmd == "check":
        issues = check(a.root, a.game)
        for sev, p, msg in issues:
            print("%s\t%s\t%s" % (sev, p, msg))
        return 1 if any(i[0] == "error" for i in issues) else 0
    elif a.cmd == "migrate":
        plan = plan_migration(a.src, a.root, a.game, a.asset_id)
        if not a.apply:
            print(json.dumps(plan, indent=2, ensure_ascii=False))
            print("# dry run; add --apply to copy (originals are kept)", file=sys.stderr)
        else:
            print(json.dumps(apply_migration(plan, a.game, a.asset_id, a.engines.split(",")), indent=2))
    elif a.cmd == "rollback":
        print(json.dumps(rollback(a.asset_dir), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
