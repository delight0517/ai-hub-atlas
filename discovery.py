"""Read-only Atlas discovery. Works without starting the Hub."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def registered_projects(manifest):
    projects = []
    for location in manifest.get("projects", []):
        path = Path(location).resolve()
        project = json.loads(path.read_text(encoding="utf-8"))
        for key in ("entrypoint", "checkpoint", "design"):
            target = (path.parent / project[key]).resolve()
            if target.parent != path.parent or not target.is_file():
                raise ValueError("Invalid project document")
        projects.append({**project, "manifest_path": str(path),
                         "root": str(path.parent),
                         "entrypoint_path": str(path.parent / project["entrypoint"])})
    return projects


def describe():
    manifest = json.loads((ROOT / "atlas-manifest.json").read_text(encoding="utf-8"))
    for name in ("entrypoint", "discovery_cli"):
        target = (ROOT / manifest[name]).resolve()
        if target.parent != ROOT or not target.is_file():
            raise ValueError("Invalid Atlas entrypoint")
    return {
        **manifest,
        "projects": registered_projects(manifest),
        "root": str(ROOT),
        "entrypoint_path": str(ROOT / manifest["entrypoint"]),
        "discovery_path": str(ROOT / manifest["discovery_cli"]),
        "running_server_verified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print JSON (default)")
    parser.parse_args()
    try:
        print(json.dumps(describe(), ensure_ascii=True, indent=2))
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
