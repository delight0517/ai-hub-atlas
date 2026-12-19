"""Atlas roblox_release: one asset source -> Roblox project, build, validate, publish, rollback.
Safe by default: publish is dry-run unless --yes AND ROBLOX_API_KEY is set. Default version type is Saved (not public)."""
import argparse, hashlib, json, os, shutil, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAX_BACKUPS = 3


def cfg_path():
    return Path(os.environ.get("ATLAS_ROBLOX_CONFIG", ROOT / "roblox_games.json"))


def load():
    return json.loads(cfg_path().read_text(encoding="utf-8"))["games"]


def game(gid):
    g = load().get(gid)
    if not g:
        raise SystemExit(f"ERR unknown game {gid}")
    return g


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def scaffold(gid):
    g = game(gid); rd = Path(g["roblox_dir"])
    for d in ("src/shared", "src/server", "src/client", "assets"):
        (rd / d).mkdir(parents=True, exist_ok=True)
    pj = rd / "default.project.json"
    if not pj.exists():
        pj.write_text(json.dumps({"name": gid, "tree": {"$className": "DataModel",
            "ReplicatedStorage": {"$className": "ReplicatedStorage", "Shared": {"$path": "src/shared"},
                                  "Assets": {"$path": "assets"}},
            "ServerScriptService": {"$className": "ServerScriptService", "Server": {"$path": "src/server"}},
            "StarterPlayer": {"$className": "StarterPlayer", "StarterPlayerScripts": {"$path": "src/client"}}}}, indent=2))
    st = rd / "src/server/Main.server.luau"
    if not st.exists():
        st.write_text('print("%s server ready")\n' % g["title"])
    return f"OK scaffold {rd}"


def sync_assets(gid):
    """Copy shared source assets into roblox_dir/assets with a sha256 manifest (idempotent)."""
    g = game(gid)
    src = g.get("asset_source")
    if not src or not Path(src).is_dir():
        return f"BLOCKED asset_source missing for {gid}: {src!r}"
    scaffold(gid)
    dst = Path(g["roblox_dir"]) / "assets"
    mf_path = dst / "asset_manifest.json"
    old = json.loads(mf_path.read_text()) if mf_path.exists() else {}
    new, changed = {}, []
    web = Path(src) / "manifest.json"  # PangPang keeps old GLB versions; ship only the ones in use
    used = {e["file"] for e in json.loads(web.read_text(encoding="utf-8-sig")).get("models", {}).values()} if web.exists() else None
    for pat in g["asset_glob"]:
        for f in sorted(Path(src).glob(pat)):
            if used is not None and f.suffix == ".glb" and f.name not in used:
                continue
            h = sha(f); new[f.name] = h
            if old.get(f.name) != h:
                shutil.copy2(f, dst / f.name); changed.append(f.name)
    for gone in set(old) - set(new):
        (dst / gone).unlink(missing_ok=True); changed.append("-" + gone)
    mf_path.write_text(json.dumps(new, indent=1, sort_keys=True))
    return f"OK synced {len(new)} files, changed {len(changed)}: {changed}"


def validate(gid):
    g = game(gid); rd = Path(g["roblox_dir"]); errs = []
    if not (rd / "default.project.json").exists():
        errs.append("no default.project.json (run init)")
    ad = rd / "assets"
    for f in (ad.glob("*.glb") if ad.is_dir() else []):
        if f.stat().st_size > 20 * 1024 * 1024:
            errs.append(f"{f.name} >20MB")
        if f.read_bytes()[:4] != b"glTF":
            errs.append(f"{f.name} not GLB")
    return ("ERR " + "; ".join(errs)) if errs else "OK valid"


def build(gid):
    r = validate(gid)
    if r.startswith("ERR"):
        return r
    rd = Path(game(gid)["roblox_dir"]); out = rd / "build"; out.mkdir(exist_ok=True)
    target = out / f"{gid}.rbxlx"
    rojo = shutil.which("rojo")
    if not rojo:
        return "BLOCKED rojo not installed"
    p = subprocess.run([rojo, "build", str(rd / "default.project.json"), "-o", str(target)],
                       capture_output=True, text=True)
    return f"OK built {target}" if p.returncode == 0 else "ERR " + p.stderr[-300:]


def publish(gid, version_type="Saved", yes=False):
    g = game(gid); uni, place = g.get("universe_id"), g.get("place_id")
    target = Path(g["roblox_dir"]) / "build" / f"{gid}.rbxlx"
    key = os.environ.get("ROBLOX_API_KEY")
    missing = [n for n, v in (("universe_id", uni), ("place_id", place), ("ROBLOX_API_KEY env", key),
                              ("built file", target.exists())) if not v]
    if missing:
        return "BLOCKED missing: " + ", ".join(missing)
    if version_type not in ("Saved", "Published"):
        return "ERR version_type"
    if not yes:
        return f"DRY-RUN would POST {target.name} to place {place} as {version_type}; add --yes"
    bk = Path(g["roblox_dir"]) / "backups"; bk.mkdir(exist_ok=True)
    shutil.copy2(target, bk / f"{time.strftime('%Y%m%d-%H%M%S')}.rbxlx")
    for old in sorted(bk.glob("*.rbxlx"))[:-MAX_BACKUPS]:
        old.unlink()
    url = f"https://apis.roblox.com/universes/v1/{uni}/places/{place}/versions?versionType={version_type}"
    req = urllib.request.Request(url, data=target.read_bytes(), method="POST",
        headers={"x-api-key": key, "Content-Type": "application/xml", "User-Agent": "atlas-roblox-release/1"})
    try:
        body = urllib.request.urlopen(req, timeout=60).read().decode()
    except urllib.error.HTTPError as e:
        return f"ERR HTTP {e.code}"
    return f"OK published {version_type} {body}"


def rollback(gid, yes=False):
    """Restore the previous backup into build/; then publish --yes (Roblox has no revert API)."""
    rd = Path(game(gid)["roblox_dir"]); bk = rd / "backups"
    files = sorted(bk.glob("*.rbxlx")) if bk.is_dir() else []
    if len(files) < 2:
        return "BLOCKED need >=2 backups"
    prev = files[-2]
    if yes:
        shutil.copy2(prev, rd / "build" / f"{gid}.rbxlx")
        return f"OK restored {prev.name} to build; now run publish --yes"
    return f"DRY-RUN would restore {prev.name}"


def status(gid=None):
    out = {}
    for k, g in load().items():
        if gid and k != gid:
            continue
        rd = Path(g["roblox_dir"]); src = g.get("asset_source")
        out[k] = {"source_ok": bool(src) and Path(src).is_dir(), "scaffolded": (rd / "default.project.json").exists(),
                  "built": (rd / "build" / f"{k}.rbxlx").exists(), "ids_set": bool(g.get("universe_id") and g.get("place_id")),
                  "api_key": bool(os.environ.get("ROBLOX_API_KEY")), "rojo": bool(shutil.which("rojo"))}
    return json.dumps(out, indent=1)


def release(gid, yes=False, version_type="Saved"):
    """One command: init -> sync -> validate -> build -> publish."""
    steps = [scaffold(gid)]
    import atlas_sync
    if atlas_sync.managed(gid):  # bring Blender edits and source edits together before shipping
        out, ok = atlas_sync.run("sync", gid)
        if not ok:
            return "\n".join(steps + [out, "BLOCKED resolve atlas_sync first"])
        steps.append(out)
    steps.append(sync_assets(gid))
    if steps[-1].startswith(("BLOCKED", "ERR")):
        return "\n".join(steps)
    for fn in (validate, build):
        steps.append(fn(gid))
        if steps[-1].startswith(("BLOCKED", "ERR")):
            return "\n".join(steps)
    steps.append(publish(gid, version_type, yes))
    return "\n".join(steps)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["status", "init", "sync", "validate", "build", "publish", "rollback", "release"])
    ap.add_argument("game", nargs="?")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--version-type", default="Saved")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(status(a.game)); return 0
    if not a.game:
        ap.error("game required")
    fn = {"init": scaffold, "sync": sync_assets, "validate": validate, "build": build}.get(a.cmd)
    if fn:
        r = fn(a.game)
    elif a.cmd == "publish":
        r = publish(a.game, a.version_type, a.yes)
    elif a.cmd == "rollback":
        r = rollback(a.game, a.yes)
    else:
        r = release(a.game, a.yes, a.version_type)
    print(r)
    return 0 if r.split("\n")[-1].startswith(("OK", "DRY")) else 1


if __name__ == "__main__":
    sys.exit(main())
