"""Read-only PSD validation for external producers. Exit 0 valid, 1 invalid."""
import argparse
import json
from pathlib import Path
import sys

from psd_reader import validate_psd


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("psd", type=Path)
    parser.add_argument("declarations", type=Path)
    args = parser.parse_args(argv)
    try:
        with args.psd.open("rb") as stream:
            data = stream.read(16 * 1024 * 1024 + 1)
        with args.declarations.open("rb") as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError("Declarations exceed 1 MiB")
        result = validate_psd(data, json.loads(raw))
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        result = {"ok": False, "errors": [str(exc)]}
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
