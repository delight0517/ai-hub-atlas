"""HTTP adapter for Atlas BBS. Remote clients need a bearer token and a TLS proxy."""
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from bbs_release import ReleaseQueue, snapshot, deployment_status

ROOT = Path(__file__).resolve().parent / ".atlas-work"
_queue = None
_guard = threading.Lock()


def token():
    ROOT.mkdir(parents=True, exist_ok=True)
    path = ROOT / "bbs-token"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return path.read_text(encoding="ascii").strip()
    with os.fdopen(fd, "w", encoding="ascii") as f:
        value = secrets.token_urlsafe(32)
        f.write(value)
    return value


def queue():
    global _queue
    with _guard:
        if _queue is None:
            _queue = ReleaseQueue(ROOT / "releases.sqlite3")
        return _queue


def start_worker():
    def loop():
        while True:
            try:
                queue().tick()
            except Exception:
                # A claimed job remains running for manual investigation.
                pass
            time.sleep(5)
    threading.Thread(target=loop, name="atlas-bbs", daemon=True).start()


def authorized(handler):
    host = handler.headers.get("Host", "")
    try:
        hostname = urlparse("http://" + host).hostname
    except ValueError:
        return False
    if hostname not in ("localhost", "127.0.0.1", "::1"):
        return False
    bearer = handler.headers.get("Authorization", "")
    if bearer.startswith("Bearer "):
        return hmac.compare_digest(bearer[7:], token())
    # Browsers may read locally. Writes require a same-origin JSON request.
    if handler.command == "GET":
        return True
    return (handler.headers.get("Origin") == "http://" + host and
            handler.headers.get_content_type() == "application/json")


def handle(handler):
    parsed = urlparse(handler.path)
    if not parsed.path.startswith("/api/bbs/"):
        return False
    if not authorized(handler):
        handler._send_json(403, {"error": "Local origin or bearer authorization required"})
        return True
    try:
        q = queue()
        route = parsed.path.removeprefix("/api/bbs/")
        if handler.command == "GET":
            if route == "jobs":
                result = {"jobs": q.list()}
            elif route == "events":
                result = {"events": q.events(parse_qs(parsed.query)["id"][0])}
            else:
                handler._send_json(404, {"error": "Unknown endpoint"})
                return True
        elif handler.command == "POST":
            if handler.headers.get_content_type() != "application/json":
                raise ValueError("JSON required")
            size = int(handler.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                raise ValueError("Invalid request size")
            data = json.loads(handler.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Object required")
            if route == "inspect":
                result = snapshot(data["repo"], data["pr"])
            elif route == "deployment":
                result = deployment_status(data["repo"], data["sha"])
            elif route == "enqueue":
                result = q.enqueue(data["repo"], data["pr"], data.get("due"))
            elif route == "action":
                result = q.change(data["id"], data["action"], data.get("confirmation"), data.get("due"))
            else:
                handler._send_json(404, {"error": "Unknown endpoint"})
                return True
        else:
            handler._send_json(405, {"error": "Method not allowed"})
            return True
        handler._send_json(200, result)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        handler._send_json(409, {"error": str(exc)})
    except Exception:
        handler._send_json(503, {"error": "BBS unavailable"})
    return True


if __name__ == "__main__":
    print(token())
