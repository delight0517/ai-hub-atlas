"""Atlas asset registry: list / search / status / bump over asset_layout trees.

Read-mostly. The only writes are to an asset's own meta.json (status, version,
history), and only through set_status/bump, which keep a history trail.
Root comes from --root or the ATLAS_ASSET_ROOT environment variable.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import asset_layout as L


def _count(d):
    return sum(1 for p in Path(d).rglob("*") if p.is_file() and p.name != ".gitkeep")


def load(root, game=None):
    root = Path(root)
    out = []
    if not root.is_dir():
        return out
    for g in sorted(p for p in root.iterdir() if p.is_dir()):
        if game and g.name != game:
            continue
        for a in sorted(p for p in g.iterdir() if p.is_dir()):
            mp = a / "meta.json"
            if not mp.is_file():
                continue
            try:
                meta = json.loads(mp.read_text(encoding="utf-8"))
            except ValueError:
                continue
            blends = sorted(x.name for x in (a / "source").glob("*.blend"))
            out.append({**meta, "path": str(a), "blend_files": blends,
                        "texture_count": _count(a / "textures"),
                        "export_count": _count(a / "exports"),
                        "has_blend": bool(blends)})
    return out


def search(root, query="", game=None, status=None, engine=None):
    q = query.lower()
    res = []
    for a in load(root, game):
        if status and a.get("status") != status:
            continue
        if engine and engine not in a.get("engines", []):
            continue
        hay = " ".join([a["asset_id"], a.get("kind", ""), a.get("owner", ""),
                        " ".join(a.get("tags", []))]).lower()
        if q in hay:
            res.append(a)
    return res


def summary(root):
    items = load(root)
    by_status, by_game = {}, {}
    for a in items:
        by_status[a["status"]] = by_status.get(a["status"], 0) + 1
        by_game[a["game"]] = by_game.get(a["game"], 0) + 1
    return {"total": len(items), "by_status": by_status, "by_game": by_game,
            "without_blend": [a["asset_id"] for a in items if not a["has_blend"]]}


def _meta_path(root, game, asset_id):
    return L.asset_dir(root, game, asset_id) / "meta.json"


def _write(root, game, asset_id, mutate, note):
    mp = _meta_path(root, game, asset_id)
    meta = json.loads(mp.read_text(encoding="utf-8"))
    mutate(meta)
    meta["updated"] = L.now()
    meta.setdefault("history", []).append({"at": meta["updated"], "note": note,
                                           "status": meta["status"], "version": meta["version"]})
    mp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def set_status(root, game, asset_id, status):
    if status not in L.STATUSES:
        raise ValueError("status must be one of " + ",".join(L.STATUSES))
    return _write(root, game, asset_id, lambda m: m.update(status=status), "status=" + status)


def bump(root, game, asset_id, note="new version"):
    return _write(root, game, asset_id, lambda m: m.update(version=m["version"] + 1), note)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=os.environ.get("ATLAS_ASSET_ROOT"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list"); s.add_argument("--game")
    f = sub.add_parser("search"); f.add_argument("query", nargs="?", default="")
    f.add_argument("--game"); f.add_argument("--status"); f.add_argument("--engine")
    sub.add_parser("summary")
    st = sub.add_parser("status"); st.add_argument("game"); st.add_argument("asset_id"); st.add_argument("status")
    b = sub.add_parser("bump"); b.add_argument("game"); b.add_argument("asset_id"); b.add_argument("--note", default="new version")
    a = ap.parse_args(argv)
    if not a.root:
        print("error: --root or ATLAS_ASSET_ROOT required", file=sys.stderr)
        return 2
    if a.cmd == "list":
        r = load(a.root, a.game)
    elif a.cmd == "search":
        r = search(a.root, a.query, a.game, a.status, a.engine)
    elif a.cmd == "summary":
        r = summary(a.root)
    elif a.cmd == "status":
        r = set_status(a.root, a.game, a.asset_id, a.status)
    else:
        r = bump(a.root, a.game, a.asset_id, a.note)
    print(json.dumps(r, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
