"""Atlas roblox_release: one asset source -> Roblox project, build, validate, publish, rollback.
Safe by default: publish is dry-run unless --yes. Default version type is Saved (not public); Published needs the
same build uploaded as Saved first. API key: env ROBLOX_API_KEY or Windows Credential Manager (set-key)."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAX_BACKUPS = 3
PLACEHOLDER = re.compile(r'^\s*(print\(.*\)\s*)?$')


def cred_target():
    return os.environ.get("ATLAS_ROBLOX_CRED", "AtlasRoblox:OpenCloudApiKey")


def _cred_api():
    import ctypes
    from ctypes import wintypes as w

    class CRED(ctypes.Structure):
        _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR),
                    ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD), ("CredentialBlob", ctypes.c_void_p),
                    ("Persist", w.DWORD), ("AttributeCount", w.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR)]
    return ctypes, ctypes.WinDLL("advapi32", use_last_error=True), CRED


def read_key():
    k = os.environ.get("ROBLOX_API_KEY")
    if k or os.name != "nt":
        return k
    ctypes, adv, CRED = _cred_api()
    p = ctypes.POINTER(CRED)()
    if not adv.CredReadW(cred_target(), 1, 0, ctypes.byref(p)):
        return None
    try:
        return ctypes.string_at(p.contents.CredentialBlob, p.contents.CredentialBlobSize).decode("utf-16-le")
    finally:
        adv.CredFree(p)


def write_key(key):
    ctypes, adv, CRED = _cred_api()
    blob = key.encode("utf-16-le"); buf = ctypes.create_string_buffer(blob, len(blob))
    c = CRED(Type=1, TargetName=cred_target(), CredentialBlobSize=len(blob),
             CredentialBlob=ctypes.cast(buf, ctypes.c_void_p), Persist=2, UserName="roblox-open-cloud")
    if not adv.CredWriteW(ctypes.byref(c), 0):
        raise OSError(ctypes.get_last_error(), "CredWrite failed")


def set_key(clipboard=False):
    """The user runs this; the key never appears in argv, chat or files."""
    ps = ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command"]
    if clipboard:
        key = subprocess.run(ps + ["Get-Clipboard -Raw"], capture_output=True, text=True).stdout.strip()
    else:
        import getpass
        key = getpass.getpass("Roblox Open Cloud API key: ").strip()
    if len(key) < 40 or any(ch.isspace() for ch in key) or "ROBLOSECURITY" in key.upper():
        return "ERR that does not look like an Open Cloud API key"
    write_key(key)
    if clipboard:
        subprocess.run(ps + ["Set-Clipboard -Value ' '"], capture_output=True)
    return "OK API key saved to Windows Credential Manager"


def account(username=None, user_id=None):
    """Non-secret account info, kept out of git."""
    f = cfg_path().with_name("roblox_account.local.json")
    a = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if username or user_id:
        a.update({k: v for k, v in (("username", username), ("user_id", user_id)) if v})
        f.write_text(json.dumps(a, indent=1), encoding="utf-8")
    return "OK " + json.dumps(a)


def set_ids(gid, universe_id, place_id):
    game(gid)
    if not (str(universe_id).isdigit() and str(place_id).isdigit()):
        return "ERR universe_id and place_id must be numbers"
    set_id(gid, "universe_id", universe_id)
    set_id(gid, "place_id", place_id)
    return f"OK ids saved for {gid}"


def ids_path():
    return cfg_path().with_name("roblox_ids.json")


def load_ids():
    return json.loads(ids_path().read_text(encoding="utf-8")) if ids_path().exists() else {}


def set_id(gid, name, value):
    """name: universe_id | place_id | <passes|products|animations|sounds|meshes>.<key>; 0 = unset."""
    game(gid)
    if not str(value).isdigit():
        return "ERR id must be a number (0 = unset)"
    head, _, key = name.partition(".")
    grouped = head in ("passes", "products", "animations", "sounds", "meshes") and re.fullmatch(r"\w+", key)
    if not (grouped or (head in ("universe_id", "place_id") and not key)):
        return "ERR name must be universe_id, place_id or passes|products|animations|sounds|meshes.<key>"
    d = load_ids()
    g = d.setdefault(gid, {})
    if grouped:
        g.setdefault(head, {})[key] = int(value)
    else:
        g[head] = int(value)
    ids_path().write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    write_ids_module(gid)
    return f"OK {gid} {name}={value}"


def write_ids_module(gid):
    """Generate src/shared/Ids.luau, which the game's Config reads."""
    ids = load_ids().get(gid)
    shared = Path(game(gid)["roblox_dir"]) / "src" / "shared"
    if ids is None or not shared.is_dir():
        return
    lines = ["-- Generated from Atlas roblox_ids.json by roblox_release.py. Do not edit here.", "return {"]
    for k in ("universe_id", "place_id"):
        lines.append(f"\t{k} = {int(ids.get(k, 0))},")
    for group in ("passes", "products", "animations", "sounds", "meshes"):
        body = "".join(f" {k} = {int(v)}," for k, v in sorted(ids.get(group, {}).items()))
        lines.append(f"\t{group} = {{{body} }},")
    (shared / "Ids.luau").write_bytes(("\n".join(lines + ["}"]) + "\n").encode("utf-8"))


def playable(gid):
    """False while the only Luau code is the scaffold placeholder."""
    src = Path(game(gid)["roblox_dir"]) / "src"
    return any(not PLACEHOLDER.match(f.read_text(encoding="utf-8-sig")) for f in src.rglob("*.lua*"))


def cfg_path():
    return Path(os.environ.get("ATLAS_ROBLOX_CONFIG", ROOT / "roblox_games.json"))


def load():
    games = json.loads(cfg_path().read_text(encoding="utf-8"))["games"]
    for gid, ids in load_ids().items():
        for k in ("universe_id", "place_id"):
            if gid in games and ids.get(k):
                games[gid][k] = str(ids[k])
    return games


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
    write_ids_module(gid)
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
    key = read_key()
    missing = [n for n, v in (("universe_id", uni), ("place_id", place), ("API key (run set-key)", key),
                              ("built file", target.exists())) if not v]
    if missing:
        return "BLOCKED missing: " + ", ".join(missing)
    if version_type not in ("Saved", "Published"):
        return "ERR version_type"
    if not playable(gid):
        return "BLOCKED no gameplay code (scaffold only); refusing to upload"
    digest = f"{place}:{sha(target)}"; saved = Path(g["roblox_dir"]) / "last_saved.sha256"
    if version_type == "Published" and (not saved.exists() or saved.read_text() != digest):
        return "BLOCKED upload this exact build as Saved and check it in Studio first"
    if version_type == "Published" and g.get("gameplay_ready") is not True:
        return "BLOCKED set gameplay_ready=true in roblox_games.json after a Studio play test"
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
    except urllib.error.URLError as e:
        return f"ERR network {e.reason}"
    if version_type == "Saved":
        saved.write_text(digest)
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
                  "api_key": bool(read_key()), "playable": playable(k), "rojo": bool(shutil.which("rojo"))}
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
    ap.add_argument("cmd", choices=["status", "init", "sync", "validate", "build", "publish", "rollback", "release",
                                    "set-key", "set-ids", "set-id", "account"])
    ap.add_argument("game", nargs="?")
    ap.add_argument("ids", nargs="*", help="set-ids: universe_id place_id; set-id: name number")
    ap.add_argument("--clipboard", action="store_true", help="set-key: read the key from the clipboard, then clear it")
    ap.add_argument("--username")
    ap.add_argument("--user-id")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--version-type", default="Saved")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(status(a.game)); return 0
    if a.cmd in ("set-key", "account"):
        r = set_key(a.clipboard) if a.cmd == "set-key" else account(a.username, a.user_id)
        print(r)
        return 0 if r.startswith("OK") else 1
    if not a.game:
        ap.error("game required")
    fn = {"init": scaffold, "sync": sync_assets, "validate": validate, "build": build}.get(a.cmd)
    if fn:
        r = fn(a.game)
    elif a.cmd == "set-ids":
        if len(a.ids) != 2:
            ap.error("set-ids <game> <universe_id> <place_id>")
        r = set_ids(a.game, *a.ids)
    elif a.cmd == "set-id":
        if len(a.ids) != 2:
            ap.error("set-id <game> <name> <number>")
        r = set_id(a.game, *a.ids)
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
