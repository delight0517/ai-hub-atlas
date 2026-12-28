"""Durable Atlas release queue. GitHub merges require an explicitly approved snapshot."""
import argparse
import json
import os
import sqlite3
import subprocess
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class Conflict(ValueError):
    pass


def run_gh(*args):
    p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=90, check=False)
    if p.returncode:
        raise Conflict("GitHub command failed; check gh authentication and repository access")
    return p.stdout


NOT_STARTED = ("account payments", "spending limit")


def diagnose(repo, head, run=run_gh):
    """Say why checks are not green. A job that never started is not a code failure."""
    try:
        rows = json.loads(run("api", "repos/" + repo + "/commits/" + head + "/check-runs?per_page=100"))["check_runs"]
        for row in rows:
            if row.get("conclusion") != "failure":
                continue
            notes = json.loads(run("api", "repos/" + repo + "/check-runs/" + str(row["id"]) + "/annotations"))
            if any(word in (n.get("message") or "") for n in notes for word in NOT_STARTED):
                return ("GitHub Actions 작업이 시작하지 않음(결제·무료 시간 한도). 코드 실패가 아니며 재실행해도 낫지 않음. "
                        "로컬에서 검사를 돌리고 Settings > Billing 을 확인하세요.")
        failed = [r["name"] for r in rows if r.get("conclusion") == "failure"]
        return "실패한 검사: " + ", ".join(failed) if failed else ""
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        return "실패 이유를 읽지 못함"


def snapshot(repo, number, run=run_gh):
    if not isinstance(repo, str) or len(repo.split("/")) != 2 or not all(
        part and all(c.isalnum() or c in "-_." for c in part) for part in repo.split("/")
    ):
        raise ValueError("Use owner/repository")
    if type(number) is not int or number < 1:
        raise ValueError("Invalid PR number")
    pr = json.loads(run("pr", "view", str(number), "--repo", repo, "--json",
                        "headRefOid,baseRefName,state,isDraft,mergeable,statusCheckRollup,url"))
    base = pr["baseRefName"]
    from urllib.parse import quote
    ref = json.loads(run("api", "repos/" + repo + "/git/ref/heads/" + quote(base, safe="")))
    checks = pr.get("statusCheckRollup") or []
    def passing(c):
        if c.get("__typename") == "StatusContext" or "state" in c:
            return c.get("state") == "SUCCESS"
        return c.get("status") == "COMPLETED" and c.get("conclusion") == "SUCCESS"
    green = bool(checks) and all(map(passing, checks))
    return {"head": pr["headRefOid"], "base": base, "base_sha": ref["object"]["sha"],
            "eligible": pr["state"] == "OPEN" and not pr["isDraft"] and
            pr["mergeable"] == "MERGEABLE" and green,
            "url": pr["url"], "checks": len(checks),
            "why": "" if green or not checks else diagnose(repo, pr["headRefOid"], run)}


def timestamp(value):
    if value is None:
        return time.time()
    if not isinstance(value, str):
        raise ValueError("Use an ISO 8601 timestamp with timezone")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timezone is required")
    return dt.timestamp()


class ReleaseQueue:
    def __init__(self, path, inspect=snapshot, merge=None, clock=time.time):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.inspect, self.merge, self.clock = inspect, merge or self._merge, clock
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                  id TEXT PRIMARY KEY, repo TEXT NOT NULL, pr INTEGER NOT NULL,
                  snapshot TEXT NOT NULL, state TEXT NOT NULL, due REAL NOT NULL,
                  approved INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS events (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL,
                  at REAL NOT NULL, action TEXT NOT NULL);
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def event(self, db, job, action):
        db.execute("INSERT INTO events(job,at,action) VALUES(?,?,?)", (job, self.clock(), action))

    @staticmethod
    def decode(row):
        if row is None:
            raise KeyError("Unknown job")
        result = dict(row)
        result["snapshot"] = json.loads(result["snapshot"])
        return result

    def get(self, job):
        with self.db() as db:
            return self.decode(db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone())

    def list(self):
        with self.db() as db:
            return [self.decode(r) for r in db.execute("SELECT * FROM jobs ORDER BY due,id")]

    def events(self, job):
        self.get(job)
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM events WHERE job=? ORDER BY seq", (job,))]

    def enqueue(self, repo, pr, due=None):
        snap = self.inspect(repo, pr)
        when = self.clock() if due is None else timestamp(due)
        job = uuid.uuid4().hex
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM jobs WHERE repo=? AND pr=? AND state IN ('waiting','paused','running','uncertain')",
                          (repo, pr)).fetchone():
                raise Conflict("An active or unresolved job already exists")
            db.execute("INSERT INTO jobs(id,repo,pr,snapshot,state,due) VALUES(?,?,?,?,?,?)",
                       (job, repo, pr, json.dumps(snap), "paused", when))
            self.event(db, job, "created_paused")
        return self.get(job)

    def change(self, job, action, confirmation=None, due=None):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self.decode(db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone())
            state = row["state"]
            if action == "approve" and state == "paused":
                if not row["snapshot"]["eligible"]:
                    raise Conflict("Checks must pass before approval; create a fresh snapshot")
                if confirmation != row["snapshot"]["head"]:
                    raise Conflict("Confirm the full reviewed head SHA")
                state = "waiting"
                db.execute("UPDATE jobs SET approved=1 WHERE id=?", (job,))
            elif action == "pause" and state == "waiting":
                state = "paused"
            elif action == "resume" and state == "paused" and row["approved"]:
                state = "waiting"
            elif action == "cancel" and state in ("paused", "waiting", "blocked"):
                state = "cancelled"
            elif action == "delay" and state in ("paused", "waiting"):
                if due is None:
                    raise ValueError("A scheduled time is required")
                db.execute("UPDATE jobs SET due=? WHERE id=?", (timestamp(due), job))
            else:
                raise Conflict("Action is unavailable in this state")
            db.execute("UPDATE jobs SET state=? WHERE id=?", (state, job))
            self.event(db, job, action)
        return self.get(job)

    @staticmethod
    def _merge(repo, pr, head):
        response = json.loads(run_gh("api", "--method", "PUT", "repos/" + repo + "/pulls/" + str(pr) + "/merge",
                                     "-f", "sha=" + head, "-f", "merge_method=squash"))
        if not response.get("merged") or not response.get("sha"):
            raise Conflict("GitHub did not confirm the merge")
        return response["sha"]

    def tick(self):
        # Claim before network access. A crash leaves an unresolved running job.
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE state='waiting' AND approved=1 AND due<=? ORDER BY due LIMIT 1",
                             (self.clock(),)).fetchone()
            if row is None:
                return None
            job = self.decode(row)
            db.execute("UPDATE jobs SET state='running' WHERE id=?", (job["id"],))
            self.event(db, job["id"], "claimed")
        state, detail = "blocked", "Snapshot or checks changed"
        try:
            current = self.inspect(job["repo"], job["pr"])
            old = job["snapshot"]
            if current["eligible"] and all(current[k] == old[k] for k in ("head", "base", "base_sha")):
                # Once a merge is attempted, errors can mean the server accepted it.
                state, detail = "uncertain", "Merge attempted; inspect GitHub before retrying"
                merge_sha = self.merge(job["repo"], job["pr"], old["head"])
                state, detail = "merged", "Merge commit: " + str(merge_sha) + "; deployment unverified"
        except (ValueError, OSError, subprocess.SubprocessError, KeyError) as exc:
            if state == "blocked":
                detail = "Preflight failed: " + type(exc).__name__
        with self.db() as db:
            db.execute("UPDATE jobs SET state=?,detail=? WHERE id=?", (state, detail, job["id"]))
            self.event(db, job["id"], state)
        return self.get(job["id"])


def deployment_status(repo, sha, run=run_gh):
    """Read GitHub deployment statuses for an exact merge commit."""
    import re
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        raise ValueError("Full merge SHA required")
    if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Invalid repository")
    rows = json.loads(run("api", "repos/" + repo + "/deployments?sha=" + sha + "&per_page=100"))
    result = []
    for row in rows:
        if row.get("sha") != sha:
            continue
        statuses = json.loads(run("api", "repos/" + repo + "/deployments/" + str(row["id"]) + "/statuses?per_page=1"))
        result.append({"environment": row.get("environment"), "id": row["id"],
                       "state": statuses[0].get("state") if statuses else "unknown",
                       "url": statuses[0].get("environment_url") if statuses else None})
    return {"sha": sha, "deployments": result,
            "note": "No deployment record means deployment is unverified" if not result else ""}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(Path(__file__).parent / ".atlas-work" / "releases.sqlite3"))
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    add = sub.add_parser("enqueue")
    add.add_argument("repo"); add.add_argument("pr", type=int); add.add_argument("--due")
    act = sub.add_parser("action")
    act.add_argument("job"); act.add_argument("action", choices=["approve", "pause", "resume", "cancel", "delay"])
    act.add_argument("--confirmation"); act.add_argument("--due")
    sub.add_parser("tick"); sub.add_parser("worker")
    args = parser.parse_args()
    q = ReleaseQueue(args.db)
    try:
        if args.cmd == "worker":
            while True:
                q.tick()
                time.sleep(5)
        elif args.cmd == "list":
            result = q.list()
        elif args.cmd == "enqueue":
            result = q.enqueue(args.repo, args.pr, args.due)
        elif args.cmd == "action":
            result = q.change(args.job, args.action, args.confirmation, args.due)
        else:
            result = q.tick()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
