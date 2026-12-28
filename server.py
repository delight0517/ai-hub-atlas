import http.server
import json
import os
import socketserver
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from coordination import WorkLedger
from psd_contract import INSTRUCTIONS, validate_manifest
from art_permission import GrantStore
from drawing_runner import read_settings as drawing_settings, save_settings as save_drawing_settings
from psd_reader import validate_psd

from browser_dual_runner import DualRunner

DUAL_RUNNER = DualRunner()

PORT = 3849
GEMINI_RULES_DIR = Path(r"C:\Users\delig\.gemini\config\rules")
CODEX_POLICY_DIR = Path(r"C:\Users\delig\.codex\policy-reference")
MOASIS_MANIFEST = Path(r"C:\Users\delig\AppData\Local\moasis-mcp\bundles\agent-rules-pack\manifest.json")
APP_DIR = Path(__file__).resolve().parent
WORK_LEDGER = WorkLedger(APP_DIR / ".atlas-work")


def scan_rules():
    items = []

    if GEMINI_RULES_DIR.exists():
        for p in sorted(GEMINI_RULES_DIR.iterdir()):
            if p.name.endswith(".md") or p.name.endswith(".md.disabled"):
                enabled = p.name.endswith(".md")
                base_name = p.name[:-9] if not enabled else p.name
                items.append({
                    "id": f"gemini:{base_name}",
                    "source": "Antigravity",
                    "name": base_name,
                    "path": str(p),
                    "enabled": enabled,
                    "size": p.stat().st_size,
                })

    if CODEX_POLICY_DIR.exists():
        for p in sorted(CODEX_POLICY_DIR.iterdir()):
            if p.is_file() and (p.name.endswith(".md") or p.name.endswith(".md.disabled")):
                enabled = p.name.endswith(".md")
                base_name = p.name[:-9] if not enabled else p.name
                items.append({
                    "id": f"codex:{base_name}",
                    "source": "Codex",
                    "name": base_name,
                    "path": str(p),
                    "enabled": enabled,
                    "size": p.stat().st_size,
                })

    if MOASIS_MANIFEST.exists():
        try:
            manifest = json.loads(MOASIS_MANIFEST.read_text(encoding="utf-8"))
            for r in manifest.get("rules", []):
                install_name = r.get("installName", "")
                target = GEMINI_RULES_DIR / install_name
                disabled_target = GEMINI_RULES_DIR / f"{install_name}.disabled"
                enabled = target.exists()
                items.append({
                    "id": f"moasis:{r.get('id')}",
                    "source": "Moasis Bundle",
                    "name": install_name,
                    "summary": r.get("summary", ""),
                    "path": str(target if enabled else disabled_target),
                    "enabled": enabled,
                    "size": target.stat().st_size if enabled else (disabled_target.stat().st_size if disabled_target.exists() else 0),
                })
        except Exception:
            pass

    return items


def toggle_rule(path_str: str, enable: bool):
    p = Path(path_str)
    if enable:
        if p.name.endswith(".md.disabled"):
            target = p.with_name(p.name[:-9])
            if p.exists():
                p.rename(target)
                return str(target), True
        elif p.exists():
            return str(p), True
    else:
        if p.name.endswith(".md"):
            target = p.with_name(p.name + ".disabled")
            if p.exists():
                p.rename(target)
                return str(target), False
        elif p.exists():
            return str(p), False
    raise FileNotFoundError(f"Rule file not found: {path_str}")


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APP_DIR), **kwargs)

    def _send_json(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        from urllib.parse import unquote
        if any(part.startswith(".") for part in unquote(urlparse(self.path).path).replace("\\", "/").split("/") if part):
            self._send_json(403, {"error": "Private path"})
            return
        from bbs_api import handle as bbs_handle
        if bbs_handle(self):
            return
        if urlparse(self.path).path == "/downloads/atlas-hub.zip":
            from agent_pack import hub_pack
            data = hub_pack()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="atlas-hub.zip"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if urlparse(self.path).path == "/downloads/atlas-agent-pack.zip":
            from agent_pack import pack
            data = pack()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="atlas-agent-pack.zip"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        parsed = urlparse(self.path)
        if parsed.path == "/api/browser-dual":
            self._send_json(200, DUAL_RUNNER.status())
            return
        if parsed.path == "/api/projects":
            from discovery import describe
            try:
                self._send_json(200, {"projects": describe()["projects"]})
            except (OSError, ValueError, KeyError):
                self._send_json(503, {"error": "Project registry unavailable"})
            return
        if parsed.path == "/api/discovery":
            from discovery import describe
            self._send_json(200, describe())
            return
        if parsed.path == "/api/drawing/profile":
            try:
                self._send_json(200, {"profile": drawing_settings(), "scope": "drawing-only"})
            except (ValueError, OSError):
                self._send_json(503, {"error": "Drawing profile unavailable"})
            return
        if parsed.path == "/api/psd/contract":
            self._send_json(200, {"version": 1, "instructions": INSTRUCTIONS,
                                  "counting": "all layers including groups",
                                  "inspection": {"endpoint": "/api/psd/inspect",
                                      "format": "PSD v1, base64, maximum 16 MiB",
                                      "layer_ids": "zero-based record indices as strings",
                                      "pixel_colors_verified": False}})
            return
        if parsed.path == "/api/rules":
            self._send_json(200, {"rules": scan_rules()})
            return
        if parsed.path == "/api/work":
            project_key = parse_qs(parsed.query).get("project_key", [""])[0]
            self._send_json(200, {"works": WORK_LEDGER.list_project(project_key)})
            return
        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        from bbs_api import handle as bbs_handle
        if bbs_handle(self):
            return
        parsed = urlparse(self.path)
        if parsed.path in ("/api/browser-dual/start", "/api/browser-dual/stop"):
            origin = self.headers.get("Origin")
            if origin != "http://" + self.headers.get("Host", "") or self.headers.get_content_type() != "application/json":
                self._send_json(403, {"error": "Same-origin JSON required"})
                return
            if parsed.path.endswith("/start"):
                if not DUAL_RUNNER.start():
                    self._send_json(409, {"error": "Already running"})
                    return
            else:
                DUAL_RUNNER.stop()
            self._send_json(200, DUAL_RUNNER.status())
            return

        if parsed.path == "/api/drawing/profile":
            try:
                origin = self.headers.get("Origin")
                if origin and origin != "http://" + self.headers.get("Host", ""):
                    raise ValueError("Same-origin client required")
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("Local JSON client required")
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1024:
                    raise ValueError("Invalid profile size")
                save_drawing_settings(json.loads(self.rfile.read(size)))
                self._send_json(200, {"ok": True})
            except (ValueError, TypeError, OSError) as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            return
        if parsed.path == "/api/art/authorize":
            try:
                if self.headers.get("Origin") or self.headers.get_content_type() != "application/json":
                    raise ValueError("Local JSON adapter required")
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("Invalid request size")
                request = json.loads(self.rfile.read(length))
                result = GrantStore().authorize(request)
                self._send_json(200 if result["ok"] else 403, result)
            except (ValueError, TypeError, UnicodeError) as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception:
                self._send_json(503, {"ok": False, "error": "Approval store unavailable"})
            return
        if parsed.path == "/api/psd/inspect":
            import base64
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 24 * 1024 * 1024:
                    raise ValueError("Invalid PSD request size")
                payload = json.loads(self.rfile.read(length))
                data = base64.b64decode(payload["psd_base64"], validate=True)
                result = validate_psd(data, payload["declarations"])
                self._send_json(200 if result["ok"] else 422, result)
            except (ValueError, TypeError, KeyError, UnicodeError) as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            return
        if parsed.path == "/api/psd/validate":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1048576:
                    raise ValueError("Invalid manifest size")
                manifest = json.loads(self.rfile.read(length))
                result = validate_manifest(manifest)
                self._send_json(200 if result["ok"] else 422, result)
            except (ValueError, TypeError, UnicodeError) as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            return
        if parsed.path == "/api/rules/toggle":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            try:
                new_path, enabled = toggle_rule(data["path"], bool(data["enable"]))
                self._send_json(200, {"ok": True, "path": new_path, "enabled": enabled})
            except Exception as e:
                self._send_json(400, {"ok": False, "error": str(e)})
            return
        if parsed.path in {"/api/work/check-in", "/api/work/finish", "/api/work/heartbeat", "/api/work/done"}:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            try:
                if parsed.path == "/api/work/check-in":
                    result = WORK_LEDGER.check_in(**data)
                elif parsed.path == "/api/work/done":
                    result = {"state": "completed", "work": WORK_LEDGER.record_done(
                        data.get("task_id", ""), result=data.get("result", {}), owner=data.get("owner", ""))}
                elif parsed.path == "/api/work/finish":
                    result = {"state": "completed", "work": WORK_LEDGER.finish(data["work_key"], result=data.get("result", {}))}
                else:
                    result = {"state": "active", "work": WORK_LEDGER.heartbeat(data["work_key"])}
                self._send_json(200, result)
            except (KeyError, TimeoutError, ValueError) as e:
                self._send_json(409, {"state": "rejected", "error": str(e)})
            return
        self._send_json(404, {"ok": False, "error": "Not found"})


if __name__ == "__main__":
    from bbs_api import start_worker
    start_worker()
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), Handler) as httpd:
        url = f"http://127.0.0.1:{PORT}"
        print(f"AI Hub Atlas running at {url}")
        if not os.environ.get("ATLAS_NO_BROWSER"):
            webbrowser.open(url)
        httpd.serve_forever()
