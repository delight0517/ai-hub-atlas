"""Cross-device (Windows <-> Mac) Antigravity work sharing & tracking store."""

from __future__ import annotations

import json
import os
import platform
import time
import uuid
from pathlib import Path
from typing import Any


def detect_platform() -> str:
    sys_name = platform.system().lower()
    if "windows" in sys_name:
        return "windows"
    if "darwin" in sys_name or "mac" in sys_name:
        return "mac"
    return sys_name or "unknown"


class CrossDeviceSyncStore:
    """Manages shared Antigravity work state across Windows and Mac."""

    def __init__(self, state_path: str | Path) -> None:
        self.state_path = Path(state_path)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.device_id = f"{detect_platform()}-{platform.node() or 'local'}"

    def _load(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {
                "account": os.environ.get("FOR_AI_USERNAME", "delight0517"),
                "last_sync_at": None,
                "items": [],
            }
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Invalid sync store format")
            data.setdefault("account", os.environ.get("FOR_AI_USERNAME", "delight0517"))
            data.setdefault("last_sync_at", None)
            data.setdefault("items", [])
            return data
        except (OSError, ValueError):
            return {
                "account": os.environ.get("FOR_AI_USERNAME", "delight0517"),
                "last_sync_at": None,
                "items": [],
            }

    def _save(self, data: dict[str, Any]) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    def status(self, ledger_works: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        data = self._load()
        items = data.get("items", [])
        return {
            "ok": True,
            "current_device": self.device_id,
            "platform": detect_platform(),
            "account": data.get("account", "delight0517"),
            "last_sync_at": data.get("last_sync_at"),
            "shared_items": items,
            "local_works": ledger_works or [],
            "counts": {
                "total": len(items),
                "active": sum(1 for i in items if i.get("status") == "active"),
                "handoff": sum(1 for i in items if i.get("status") == "handoff"),
                "done": sum(1 for i in items if i.get("status") == "done"),
            },
        }

    def push_item(
        self,
        *,
        title: str,
        project: str = "ai-hub-atlas",
        status: str = "active",
        target_platform: str = "any",
        summary: str = "",
        source_platform: str | None = None,
        item_id: str | None = None,
    ) -> dict[str, Any]:
        clean_title = (title or "").strip()
        if not clean_title:
            raise ValueError("title is required")
        valid_statuses = {"active", "handoff", "done"}
        if status not in valid_statuses:
            raise ValueError(f"status must be one of {sorted(valid_statuses)}")

        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        src = (source_platform or detect_platform()).lower()
        data = self._load()
        items: list[dict[str, Any]] = data.get("items", [])

        if item_id:
            for item in items:
                if item.get("id") == item_id:
                    item.update(
                        {
                            "title": clean_title,
                            "project": project.strip() or "general",
                            "status": status,
                            "target_platform": target_platform.lower() or "any",
                            "summary": summary.strip(),
                            "updated_at": now,
                        }
                    )
                    data["last_sync_at"] = now
                    self._save(data)
                    return {"ok": True, "item": item, "updated": True}

        new_item = {
            "id": item_id or f"sync_{uuid.uuid4().hex[:12]}",
            "title": clean_title,
            "project": project.strip() or "general",
            "source_platform": src,
            "target_platform": (target_platform or "any").lower(),
            "status": status,
            "summary": summary.strip(),
            "created_at": now,
            "updated_at": now,
        }
        items.insert(0, new_item)
        data["items"] = items[:100]
        data["last_sync_at"] = now
        self._save(data)
        return {"ok": True, "item": new_item, "updated": False}

    def merge_remote_items(self, remote_items: list[dict[str, Any]]) -> dict[str, Any]:
        data = self._load()
        existing = {item["id"]: item for item in data.get("items", []) if "id" in item}
        merged_count = 0
        for r in remote_items:
            rid = r.get("id")
            if not rid:
                continue
            if rid not in existing or r.get("updated_at", "") >= existing[rid].get("updated_at", ""):
                existing[rid] = r
                merged_count += 1
        merged_list = sorted(
            existing.values(),
            key=lambda x: x.get("updated_at", ""),
            reverse=True,
        )[:100]
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        data["items"] = merged_list
        data["last_sync_at"] = now
        self._save(data)
        return {"ok": True, "merged": merged_count, "total": len(merged_list), "last_sync_at": now}

    def ack_item(self, item_id: str, new_status: str = "done") -> dict[str, Any]:
        if new_status not in {"active", "handoff", "done"}:
            raise ValueError("invalid status")
        data = self._load()
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        for item in data.get("items", []):
            if item.get("id") == item_id:
                item["status"] = new_status
                item["updated_at"] = now
                data["last_sync_at"] = now
                self._save(data)
                return {"ok": True, "item": item}
        raise KeyError(f"item not found: {item_id}")
