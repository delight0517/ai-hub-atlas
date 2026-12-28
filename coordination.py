"""Small, process-safe coordination ledger for Atlas work check-ins."""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class WorkLedger:
    def __init__(self, root: Path, stale_after_seconds: int = 30 * 60):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "ledger.json"
        self.lock_path = self.root / "ledger.lock"
        self.stale_after_seconds = stale_after_seconds

    @staticmethod
    def work_key(project_key: str, objective: str, output_paths: list[str]) -> str:
        payload = {
            "project": project_key.strip().lower(),
            "objective": " ".join(objective.split()).lower(),
            "outputs": sorted({str(Path(p)).replace("\\", "/").lower() for p in output_paths}),
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

    @staticmethod
    def task_key(task_id: str) -> str:
        """One stable key per For AI request, however the objective is worded."""
        return hashlib.sha256(("forai:" + task_id.strip().lower()).encode("utf-8")).hexdigest()

    @contextmanager
    def _locked(self) -> Iterator[None]:
        deadline = time.monotonic() + 5
        while True:
            try:
                fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                break
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("work ledger is busy")
                time.sleep(0.01)
        try:
            yield
        finally:
            try:
                self.lock_path.unlink()
            except FileNotFoundError:
                pass

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "works": {}}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, data: dict[str, Any]) -> None:
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.path)

    def check_in(self, *, project_key: str, objective: str, output_paths: list[str],
                 owner: str, session_id: str, task_id: str = "",
                 now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        key = self.task_key(task_id) if task_id.strip() else self.work_key(project_key, objective, output_paths)
        with self._locked():
            data = self._read()
            existing = data["works"].get(key)
            if existing and existing["status"] == "active":
                if now - existing["heartbeat_at"] <= self.stale_after_seconds:
                    return {"state": "duplicate_active", "work": existing}
                existing["status"] = "stale"
                existing["stale_at"] = now
            if existing and existing["status"] == "completed":
                return {"state": "reuse_completed", "work": existing}
            work = {
                "id": uuid.uuid4().hex,
                "work_key": key,
                "task_id": task_id.strip(),
                "project_key": project_key,
                "objective": objective,
                "output_paths": output_paths,
                "owner": owner,
                "session_id": session_id,
                "status": "active",
                "started_at": now,
                "heartbeat_at": now,
            }
            data["works"][key] = work
            self._write(data)
            return {"state": "claimed", "work": work}

    def finish(self, work_key: str, *, result: dict[str, Any], now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        with self._locked():
            data = self._read()
            work = data["works"].get(work_key)
            if not work:
                raise KeyError("unknown work key")
            work.update({"status": "completed", "completed_at": now, "result": result})
            self._write(data)
            return work

    def record_done(self, task_id: str, *, result: dict[str, Any], owner: str,
                    now: float | None = None) -> dict[str, Any]:
        """Mark a For AI task finished, including work done outside this ledger."""
        if not task_id.strip():
            raise ValueError("task_id is required")
        if not result:
            raise ValueError("evidence of completion is required")
        now = time.time() if now is None else now
        key = self.task_key(task_id)
        with self._locked():
            data = self._read()
            work = data["works"].get(key) or {
                "id": uuid.uuid4().hex, "work_key": key, "task_id": task_id.strip(),
                "project_key": "for-ai", "objective": task_id.strip(), "output_paths": [],
                "owner": owner, "session_id": "", "started_at": now, "heartbeat_at": now,
            }
            work.update({"status": "completed", "completed_at": now, "result": result})
            data["works"][key] = work
            self._write(data)
            return work

    def heartbeat(self, work_key: str, now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        with self._locked():
            data = self._read()
            work = data["works"].get(work_key)
            if not work or work["status"] != "active":
                raise KeyError("active work not found")
            work["heartbeat_at"] = now
            self._write(data)
            return work

    def list_project(self, project_key: str) -> list[dict[str, Any]]:
        with self._locked():
            return [w for w in self._read()["works"].values() if w["project_key"] == project_key]
