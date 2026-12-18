"""Publish a PSD only after the external validation CLI succeeds."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def deliver(source, declarations, destination):
    if destination.suffix.lower() != ".psd" or destination.exists():
        raise ValueError("Choose an unused PSD destination")
    # Stage on the destination volume. Hard linking publishes without overwrite.
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "candidate.psd"
        manifest = Path(tmp) / "declarations.json"
        for src, dst, limit in ((source, staged, 16*1024*1024),
                                (declarations, manifest, 1024*1024)):
            with src.open("rb") as stream:
                data = stream.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Validation input exceeds size limit")
            dst.write_bytes(data)
        result = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).with_name("atlas_validate_psd.py")),
             str(staged), str(manifest)],
            capture_output=True, timeout=30, check=False)
        if result.returncode != 0:
            raise ValueError("PSD validation failed: " + result.stdout.decode("utf8", "replace"))
        os.link(staged, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "declarations", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        deliver(args.source, args.declarations, args.destination)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
