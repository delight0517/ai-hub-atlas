"""Run a drawing-only Codex session with its own model settings."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
SETTINGS = ROOT / ".atlas-work" / "drawing-model.json"
PROFILE = {"model": "gpt-6.3-astra", "effort": "low"}


def read_settings(path=SETTINGS):
    if not path.exists():
        return dict(PROFILE)
    data = json.loads(path.read_text(encoding="utf8"))
    validate_profile(data)
    return data


def validate_profile(data):
    if data not in (PROFILE, {"model": "default", "effort": "default"}):
        raise ValueError("Unsupported drawing profile")


def save_settings(data, path=SETTINGS):
    validate_profile(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent,
                                     delete=False) as f:
        json.dump(data, f)
        temporary = f.name
    os.replace(temporary, path)


def command(workspace, executable, settings=None):
    profile = read_settings() if settings is None else settings
    validate_profile(profile)
    override = (["--model", profile["model"], "-c", 'model_reasoning_effort="low"']
                if profile == PROFILE else [])
    return [str(executable), "exec", *override, "--cd", str(workspace),
            "--sandbox", "workspace-write", "--json", "-"]


def find_codex():
    exe = (shutil.which("codex.exe") or shutil.which("codex.cmd")
           or shutil.which("codex"))
    if not exe:
        raise FileNotFoundError("Codex CLI unavailable")
    return exe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--prompt-file", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    workspace = args.workspace.resolve(strict=True)
    if not workspace.is_dir():
        parser.error("Workspace must be a directory")
    prompt = args.prompt_file.read_text(encoding="utf8")
    if not prompt.strip():
        parser.error("Drawing prompt is empty")
    cmd = command(workspace, find_codex())
    if args.dry_run:
        print(json.dumps(cmd, ensure_ascii=False))
        return
    # The host session is untouched. Pass only the drawing assignment on stdin.
    result = subprocess.run(cmd, input="Drawing-only task. Do not change host model settings.\n\n" + prompt,
                            text=True, encoding="utf8", cwd=workspace, shell=False)
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
