"""Durable Atlas release queue. GitHub merges require an explicitly approved snapshot."""
import argparse
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import urllib.request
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


# Automatic recovery: waits double from 1 minute up to 1 hour, then stop for a person.
MAX_ATTEMPTS = 12
STALE_RUNNING = 600
FALLBACK_FILE = Path(__file__).resolve().parent / ".atlas-work" / "fallback_checks.json"
STATUS_PAGES = {"GitHub": "https://www.githubstatus.com/api/v2/status.json",
                "Cloudflare": "https://www.cloudflarestatus.com/api/v2/status.json"}


def backoff(attempts):
    return min(60 * 2 ** (attempts - 1), 3600)


def outages(fetch=None):
    """Name providers whose public status page reports trouble. Silent when unreadable."""
    def get(url):
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.read()
    found = []
    for name, url in STATUS_PAGES.items():
        try:
            state = json.loads((fetch or get)(url))["status"]
            if state["indicator"] != "none":
                found.append(name + " 장애 공지: " + state["description"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return "; ".join(found)


def substitute_checks(repo, head, checks, passing, run=run_gh, path=FALLBACK_FILE):
    """Opt-in per repository. True only when every red check is an Actions job that never
    started (billing/limit) and a listed outside app (e.g. Cloudflare build) succeeded."""
    try:
        slugs = json.loads(Path(path).read_text(encoding="utf-8"))[repo]
        rows = json.loads(run("api", "repos/" + repo + "/commits/" + head + "/check-runs?per_page=100"))["check_runs"]
        if not any(r.get("conclusion") == "success" and r["app"]["slug"] in slugs for r in rows):
            return False
        skipped = set()
        for row in rows:
            if row.get("conclusion") != "failure":
                continue
            if row["app"]["slug"] != "github-actions":
                return False
            notes = json.loads(run("api", "repos/" + repo + "/check-runs/" + str(row["id"]) + "/annotations"))
            if not any(word in (n.get("message") or "") for n in notes for word in NOT_STARTED):
                return False
            skipped.add(row["name"])
        return all(passing(c) or c.get("name") in skipped for c in checks)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        return False


LOCAL_FILE = FALLBACK_FILE.with_name("local_checks.json")


def cloudflare_indicator(fetch=None):
    """none, minor, major or critical from the public status page; "none" when unreadable."""
    try:
        if fetch is None:
            with urllib.request.urlopen(STATUS_PAGES["Cloudflare"], timeout=5) as response:
                return json.loads(response.read())["status"]["indicator"]
        return json.loads(fetch(STATUS_PAGES["Cloudflare"]))["status"]["indicator"]
    except (OSError, ValueError, KeyError, TypeError):
        return "none"


def excused_by_provider(repo, head, checks, passing, run=run_gh, indicator=cloudflare_indicator):
    """True when nothing that is red or missing is a real test result: Actions jobs that
    never started, or Cloudflare builds stuck or failed during a Cloudflare incident."""
    try:
        bad = [c for c in checks if not passing(c)]
        if not bad:
            return not checks and indicator() != "none"
        rows = json.loads(run("api", "repos/" + repo + "/commits/" + head + "/check-runs?per_page=100"))["check_runs"]
        by_name = {}
        for row in rows:
            by_name.setdefault(row["name"], []).append(row)
        level = None
        for check in bad:
            found = by_name.get(check.get("name"))
            if not found:
                return False
            for row in found:
                if row.get("conclusion") == "success":
                    continue
                slug = row["app"]["slug"]
                if slug == "github-actions" and row.get("conclusion") == "failure":
                    notes = json.loads(run("api", "repos/" + repo + "/check-runs/" + str(row["id"]) + "/annotations"))
                    if any(word in (n.get("message") or "") for n in notes for word in NOT_STARTED):
                        continue
                    return False
                if not slug.startswith("cloudflare"):
                    return False
                level = level or indicator()
                waiting = row.get("conclusion") is None
                if level not in (("minor", "major", "critical") if waiting else ("major", "critical")):
                    return False
        return True
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        return False


def run_local_checks(repo, head, path=LOCAL_FILE, run=subprocess.run):
    """Run the commands the owner listed for this repository on a fresh copy of one commit.
    This executes the pull request's code on this computer, so only listed repositories run."""
    try:
        commands = json.loads(Path(path).read_text(encoding="utf-8"))[repo]
    except (OSError, ValueError, KeyError, TypeError):
        raise Conflict("No local checks listed for " + repo + " in " + str(path))
    if not commands or not all(isinstance(c, list) and c and all(isinstance(a, str) for a in c) for c in commands):
        raise Conflict("Local checks must be a non-empty list of argument lists")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = str(Path(tmp) / "src")
        steps = [(["gh", "repo", "clone", repo, copy], tmp),
                 (["git", "fetch", "-q", "origin", head], copy),
                 (["git", "checkout", "-q", "--detach", head], copy)]
        for command, cwd in steps + [(c, copy) for c in commands]:
            try:
                done = run(command, cwd=cwd, timeout=900, check=False)
            except (OSError, subprocess.SubprocessError) as exc:
                return False, " ".join(command) + ": " + type(exc).__name__
            if done.returncode:
                return False, " ".join(command) + ": exit " + str(done.returncode)
    return True, str(len(commands)) + " local command(s) passed"


def pull_state(repo, number, run=run_gh):
    pr = json.loads(run("api", "repos/" + repo + "/pulls/" + str(number)))
    return {"merged": bool(pr["merged"]), "open": pr["state"] == "open",
            "head": pr["head"]["sha"], "merge_sha": pr.get("merge_commit_sha")}


def job_hint(repo, row, run=run_gh):
    """Short cause note for a red Actions job; empty when it cannot be read."""
    try:
        if row["app"]["slug"] != "github-actions":
            return ""
        from run_diagnostics import LABELS, classify  # imported here to avoid a cycle
        job = json.loads(run("api", "repos/" + repo + "/actions/jobs/" + str(row["id"])))
        kind, step = classify(job)
        return " (" + LABELS[kind] + (": " + step if step else "") + ")"
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
        return ""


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
        failed = [r["name"] + job_hint(repo, r, run) for r in rows if r.get("conclusion") == "failure"]
        return "실패한 검사: " + ", ".join(failed) if failed else ""
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        return "실패 이유를 읽지 못함"


def snapshot(repo, number, run=run_gh, indicator=None):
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
    def unfinished(c):
        if "state" in c:
            return c.get("state") in ("PENDING", "EXPECTED")
        return "status" in c and c.get("status") != "COMPLETED"
    substituted = bool(checks) and not green and substitute_checks(repo, pr["headRefOid"], checks, passing, run)
    usable = pr["state"] == "OPEN" and not pr["isDraft"]
    pending = usable and pr["mergeable"] != "CONFLICTING" and (
        pr["mergeable"] == "UNKNOWN" or
        (any(map(unfinished, checks)) and all(passing(c) or unfinished(c) for c in checks)))
    why = "" if green or not checks else diagnose(repo, pr["headRefOid"], run)
    if substituted:
        why = "GitHub Actions 가 시작하지 못해 등록된 외부 빌드 검사로 대신 통과 처리"
    excused = (usable and pr["mergeable"] == "MERGEABLE" and not (green or substituted)
               and excused_by_provider(repo, pr["headRefOid"], checks, passing, run,
                                       indicator or cloudflare_indicator))
    return {"head": pr["headRefOid"], "base": base, "base_sha": ref["object"]["sha"], "excused": excused,
            "eligible": usable and pr["mergeable"] == "MERGEABLE" and (green or substituted),
            "pending": pending, "url": pr["url"], "checks": len(checks), "why": why}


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
    def __init__(self, path, inspect=snapshot, merge=None, clock=time.time,
                 pull=pull_state, status=outages, local=run_local_checks):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.inspect, self.merge, self.clock = inspect, merge or self._merge, clock
        self.pull, self.status, self.local = pull, status, local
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
            db.execute("CREATE TABLE IF NOT EXISTS local_passes (repo TEXT, head TEXT, at REAL, "
                       "PRIMARY KEY (repo, head))")
            if "attempts" not in [r["name"] for r in db.execute("PRAGMA table_info(jobs)")]:
                db.execute("ALTER TABLE jobs ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")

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

    def look(self, repo, pr):
        """Current snapshot, counting a local pass only where no real check result is red."""
        snap = self.inspect(repo, pr)
        if not snap.get("eligible") and snap.get("excused"):
            with self.db() as db:
                if db.execute("SELECT 1 FROM local_passes WHERE repo=? AND head=?", (repo, snap["head"])).fetchone():
                    snap.update(eligible=True, pending=False, why="외부 검사를 쓸 수 없어 이 PC 의 로컬 검사로 대신 통과 처리")
        return snap

    def verify(self, repo, pr):
        """Run local checks for the current head and refresh a paused job for it."""
        head = self.inspect(repo, pr)["head"]
        ok, detail = self.local(repo, head)
        with self.db() as db:
            if ok:
                db.execute("INSERT OR REPLACE INTO local_passes VALUES(?,?,?)", (repo, head, self.clock()))
            else:
                db.execute("DELETE FROM local_passes WHERE repo=? AND head=?", (repo, head))
        snap = self.look(repo, pr)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for row in db.execute("SELECT * FROM jobs WHERE repo=? AND pr=? AND state='paused' AND approved=0",
                                  (repo, pr)).fetchall():
                db.execute("UPDATE jobs SET snapshot=? WHERE id=?", (json.dumps(snap), row["id"]))
                self.event(db, row["id"], "local_pass" if ok else "local_fail")
        return {"head": head, "passed": ok, "detail": detail, "eligible": snap["eligible"]}

    def enqueue(self, repo, pr, due=None):
        snap = self.look(repo, pr)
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
                db.execute("UPDATE jobs SET approved=1,attempts=0 WHERE id=?", (job,))
            elif action == "pause" and state == "waiting":
                state = "paused"
            elif action == "resume" and state == "paused" and row["approved"]:
                state = "waiting"
                db.execute("UPDATE jobs SET attempts=0 WHERE id=?", (job,))
            elif action == "cancel" and (state in ("paused", "waiting", "blocked") or
                                         (state == "uncertain" and row["attempts"] >= MAX_ATTEMPTS)):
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

    def finish(self, job, state, detail, attempts=0, delay=None, expect="running"):
        """Store a result. Ignored if another worker already moved the job."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            done = db.execute("UPDATE jobs SET state=?,detail=?,attempts=? WHERE id=? AND state=?",
                              (state, detail, attempts, job, expect)).rowcount
            if done:
                if delay is not None:
                    db.execute("UPDATE jobs SET due=? WHERE id=?", (self.clock() + delay, job))
                self.event(db, job, state if delay is None else state + "_retry")
        return self.get(job)

    def later(self, job, reason):
        """Nothing was merged: wait and check again, keeping the same approval."""
        n = job["attempts"] + 1
        notice = self.status()
        reason += " · " + notice if notice else ""
        if n >= MAX_ATTEMPTS:
            return self.finish(job["id"], "blocked", reason + " · 자동 재시도 " + str(n) + "회 모두 실패, 직접 확인 필요", n)
        wait = backoff(n)
        return self.finish(job["id"], "waiting", reason + " · " + str(wait // 60) + "분 뒤 자동 재시도 (" + str(n) + "회)", n, wait)

    def recover(self):
        """Release jobs left running by a crash, then settle unclear merges from GitHub."""
        now = self.clock()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for row in db.execute("SELECT id FROM jobs WHERE state='running' AND "
                                  "(SELECT MAX(at) FROM events WHERE job=jobs.id)<=?", (now - STALE_RUNNING,)).fetchall():
                db.execute("UPDATE jobs SET state='uncertain',detail=?,due=? WHERE id=?",
                           ("Worker stopped while running", now, row["id"]))
                self.event(db, row["id"], "uncertain")
            row = db.execute("SELECT * FROM jobs WHERE state='uncertain' AND approved=1 AND attempts<? AND due<=? "
                             "ORDER BY due LIMIT 1", (MAX_ATTEMPTS, now)).fetchone()
            if row is None:
                return None
            job = self.decode(row)
            # Push the next look forward first, so a second worker does not read it too.
            db.execute("UPDATE jobs SET due=? WHERE id=?", (now + STALE_RUNNING, job["id"]))
        n = job["attempts"] + 1
        try:
            pr = self.pull(job["repo"], job["pr"])
        except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError):
            return self.finish(job["id"], "uncertain", "병합 결과를 아직 못 읽음; 자동 재확인", n, backoff(n), "uncertain")
        same = pr["head"] == job["snapshot"]["head"]
        if pr["merged"] and same:
            return self.finish(job["id"], "merged", "Merge commit: " + str(pr["merge_sha"]) +
                               "; 자동 확인됨; deployment unverified", expect="uncertain")
        if pr["open"] and same:
            return self.finish(job["id"], "waiting", "병합되지 않은 것을 확인; 자동 재시도", n, backoff(n), "uncertain")
        return self.finish(job["id"], "blocked", "PR이 닫혔거나 HEAD가 바뀜; 새로 등록 필요", expect="uncertain")

    def tick(self):
        recovered = self.recover()
        # Claim before network access. A crash leaves a running job for recover().
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE state='waiting' AND approved=1 AND due<=? ORDER BY due LIMIT 1",
                             (self.clock(),)).fetchone()
            if row is None:
                return recovered
            job = self.decode(row)
            db.execute("UPDATE jobs SET state='running' WHERE id=?", (job["id"],))
            self.event(db, job["id"], "claimed")
        try:
            current = self.look(job["repo"], job["pr"])
        except (ValueError, OSError, subprocess.SubprocessError, KeyError) as exc:
            return self.later(job, "Preflight failed: " + type(exc).__name__)
        old = job["snapshot"]
        if current.get("pending") and current.get("head") == old["head"]:
            return self.later(job, "검사가 아직 끝나지 않음")
        if not (current["eligible"] and all(current[k] == old[k] for k in ("head", "base", "base_sha"))):
            return self.finish(job["id"], "blocked", "Snapshot or checks changed")
        # Once a merge is attempted, errors can mean the server accepted it.
        try:
            merge_sha = self.merge(job["repo"], job["pr"], old["head"])
        except (ValueError, OSError, subprocess.SubprocessError, KeyError):
            return self.finish(job["id"], "uncertain", "Merge attempted; GitHub 결과를 자동 확인 예정",
                               job["attempts"], backoff(1))
        return self.finish(job["id"], "merged", "Merge commit: " + str(merge_sha) + "; deployment unverified")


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
    check = sub.add_parser("verify", help="run local checks when outside checks cannot run")
    check.add_argument("repo"); check.add_argument("pr", type=int)
    args = parser.parse_args()
    q = ReleaseQueue(args.db)
    try:
        if args.cmd == "worker":
            while True:
                q.tick()
                time.sleep(5)
        elif args.cmd == "list":
            result = q.list()
        elif args.cmd == "verify":
            result = q.verify(args.repo, args.pr)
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
