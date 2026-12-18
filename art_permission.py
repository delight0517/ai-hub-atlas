"""Local operator grants for external art-tool adapters.

The HTTP API can consume grants only. The local OS account is the trust boundary.
"""
import argparse
from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import time

SENSITIVE = frozenset({"generate", "enhance", "composite"})
PAINT = frozenset({"palette", "brush"})


def scope(data):
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    values = tuple(data.get(k) for k in ("task", "document", "action"))
    if any(not isinstance(v, str) or not v.strip() or len(v) > 1024 for v in values):
        raise ValueError("Exact task, document and action are required")
    if values[2] not in SENSITIVE | PAINT:
        raise ValueError("Unknown action")
    return values


def default_db():
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".local" / "share")))
    return base / "AIHubAtlas" / "art-grants.sqlite3"


class GrantStore:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else default_db()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS grants (digest TEXT PRIMARY KEY, task TEXT, document TEXT, action TEXT, expires REAL)")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            with db:
                yield db

    def issue(self, request, ttl=300):
        task, document, action = scope(request)
        if action not in SENSITIVE or not 1 <= ttl <= 600:
            raise ValueError("Only sensitive actions may receive a short-lived grant")
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            db.execute("INSERT INTO grants VALUES (?, ?, ?, ?, ?)",
                       (digest, task, document, action, time.time() + ttl))
        return token

    def authorize(self, request):
        task, document, action = scope(request)
        if action in PAINT:
            return {"ok": True, "reason": "direct painting"}
        token = request.get("token")
        if not isinstance(token, str) or not token or len(token) > 256:
            return {"ok": False, "reason": "Explicit scoped approval required"}
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            cursor = db.execute(
                "DELETE FROM grants WHERE digest=? AND task=? AND document=? AND action=? AND expires>?",
                (digest, task, document, action, time.time()))
            allowed = cursor.rowcount == 1
        return {"ok": allowed, "reason": "Approved once" if allowed else "Invalid, expired or mismatched approval"}


def guarded_call(store, request, operation):
    """Adapters must use this entry point before invoking their tool."""
    result = store.authorize(request)
    if not result["ok"]:
        raise PermissionError(result["reason"])
    return operation()


def main():
    parser = argparse.ArgumentParser(description="Local operator approval for one art action")
    for name in ("task", "document", "action"):
        parser.add_argument("--" + name, required=True)
    args = vars(parser.parse_args())
    scope(args)
    if not sys.stdin.isatty():
        raise SystemExit("Interactive operator approval required")
    print("Approve exactly one action:", args)
    if input("Type APPROVE to grant: ") != "APPROVE":
        raise SystemExit("Cancelled")
    print(GrantStore().issue(args))


if __name__ == "__main__":
    main()
