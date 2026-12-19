"""Atlas Blender readiness/import driver (headless, never touches the desktop UI).
 python blender_game_import.py census [--game ID]
 python blender_game_import.py import --game ID [--limit N] [--save-blend PATH]
 python blender_game_import.py report --limit 6 --out docs/BLENDER_READINESS.json
"""
import argparse, json, os, subprocess, sys, tempfile, time, collections
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
SCAN_BUDGET_S = 25  # per-game walk budget; result flagged truncated if exceeded
HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER = os.environ.get("BLENDER_EXE", r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")
MODEL = {".fbx", ".glb", ".gltf", ".obj", ".blend", ".usd", ".usdc", ".usda", ".dae", ".stl"}
TEX = {".png", ".jpg", ".jpeg", ".tga", ".exr", ".psd", ".tif", ".tiff"}
SKIP = {"node_modules", ".git", "Intermediate", "Binaries", "DerivedDataCache", "Saved", ".venv", "__pycache__", "_cache", "obj", "bin"}


def is_text_obj(p):
    try:
        h = open(p, "rb").read(256)
        return b"\x00" not in h and h.lstrip()[:1] in (b"#", b"v", b"o", b"m", b"g")
    except OSError:
        return False


def scan(root, budget=SCAN_BUDGET_S):
    models, tex = [], 0
    t0 = time.time()
    for d, dirs, files in os.walk(root):
        if time.time() - t0 > budget:
            models.append("")  # sentinel: truncated
            break
        dirs[:] = [x for x in dirs if x not in SKIP]
        for f in files:
            p = os.path.join(d, f)
            e = os.path.splitext(f)[1].lower()
            if e in MODEL and (e != ".obj" or is_text_obj(p)):
                models.append(p)
            elif e in TEX:
                tex += 1
    return models, tex


def games(only=None):
    g = json.load(open(os.path.join(HERE, "games_registry.json"), encoding="utf-8"))["games"]
    return [x for x in g if not only or x["id"] == only]


def run_blender(files, save=""):
    with tempfile.TemporaryDirectory() as t:
        jp, op = os.path.join(t, "job.json"), os.path.join(t, "out.json")
        json.dump({"files": files, "save_blend": save}, open(jp, "w", encoding="utf-8"))
        p = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", os.path.join(HERE, "blender_import_worker.py"), "--", jp, op],
                           capture_output=True, text=True, timeout=900, creationflags=0x08000000 if os.name == "nt" else 0)
        if not os.path.exists(op):
            return {"error": (p.stderr or p.stdout)[-400:], "results": []}
        return json.load(open(op, encoding="utf-8"))


def sample(models, n):
    by = collections.defaultdict(list)
    for m in models:
        by[os.path.splitext(m)[1].lower()].append(m)
    out = []
    for e, l in by.items():
        out += sorted(l, key=os.path.getsize)[:max(1, n // max(1, len(by)))]
    return out[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("--game")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--save-blend", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    rep = []
    for g in games(a.game):
        if not os.path.isdir(g["root"]):
            rep.append({**g, "status": "NO", "reason": "root missing"})
            continue
        models, tex = scan(g["root"], g.get("scan_budget_s", SCAN_BUDGET_S))
        truncated = "" in models
        models = [m for m in models if m]
        fm = collections.Counter(os.path.splitext(m)[1].lower() for m in models)
        r = {**g, "model_formats": dict(fm), "models": len(models), "texture_files": tex, "scan_truncated": truncated}
        if not models:
            r.update(status="NO", reason="3D 모델 파일 없음" + (" (텍스처만)" if tex else ""))
        elif a.cmd == "census":
            r["status"] = "?"
        else:
            batch = models if (a.cmd == "import" and not a.limit) else sample(models, a.limit or 6)
            out = run_blender(batch, a.save_blend if a.cmd == "import" else "")
            ok = [x for x in out["results"] if x["ok"]]
            r["tested"] = len(batch)
            r["ok"] = len(ok)
            r["failures"] = [{"file": x["file"], "error": x.get("error")} for x in out["results"] if not x["ok"]][:5]
            if out.get("error"):
                r["blender_error"] = out["error"]
            r["warnings"] = {k: sum(x.get(k, 0) for x in ok) for k in ("meshes_without_material", "meshes_without_uv", "missing_textures")}
            r["status"] = "OK" if ok and len(ok) == len(batch) else ("PARTIAL" if ok else "NO")
        rep.append(r)
    s = json.dumps(rep, ensure_ascii=False, indent=1)
    print(s)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(s)


main()
