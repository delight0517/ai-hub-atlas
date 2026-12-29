"""Tell repeated GitHub Actions failures apart using run metadata only.

Reads runs, jobs, step names/results and annotations. Never reads logs, secrets or variables.
  python run_diagnostics.py owner/repo [--limit 10]
"""
import argparse
import json
import subprocess
import sys

from bbs_release import NOT_STARTED, run_gh

FAILED = ("failure", "timed_out", "startup_failure")
LABELS = {
    "billing": "시작 안 됨(결제·한도 안내 확인). 코드 실패 아님, 재실행해도 낫지 않음",
    "runner": "러너 초기화 실패 의심(작업 단계가 실행되지 않음)",
    "job": "실제 작업 실패",
    "unknown": "원인 미확인(실행 단계 기록이 없거나 실패한 단계가 없음)",
}


def classify(job, notes=()):
    """Return (kind, step). notes are annotation messages of this job."""
    steps = job.get("steps") or []
    bad = [s.get("name") or "?" for s in steps if s.get("conclusion") in FAILED]
    real = [name for name in bad if name != "Set up job"]
    if real:
        return "job", real[0]
    if any(word in (note or "") for note in notes for word in NOT_STARTED):
        return "billing", ""
    if bad:
        return "runner", bad[0]
    if not steps and not job.get("runner_id"):
        return "runner", ""
    return "unknown", ""


def job_notes(repo, job_id, run=run_gh):
    try:
        rows = json.loads(run("api", "repos/%s/check-runs/%s/annotations" % (repo, job_id)))
        return [row.get("message") for row in rows]
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
        return []


def report(repo, limit=10, run=run_gh):
    """Group the failed jobs of the latest completed runs; a group seen twice is repeating."""
    runs = json.loads(run("api", "repos/%s/actions/runs?status=completed&per_page=%d"
                          % (repo, limit)))["workflow_runs"]
    groups = {}
    for item in runs:
        if item.get("conclusion") not in FAILED:
            continue
        jobs = json.loads(run("api", "repos/%s/actions/runs/%s/jobs" % (repo, item["id"])))["jobs"]
        found = [(job.get("name"), *classify(job, job_notes(repo, job["id"], run)))
                 for job in jobs if job.get("conclusion") in FAILED]
        for name, kind, step in found or [(None, "unknown", "")]:
            key = (item.get("name"), name, kind, step)
            group = groups.setdefault(key, {"workflow": key[0], "job": name, "kind": kind,
                                            "meaning": LABELS[kind], "step": step,
                                            "count": 0, "latest_run": item["id"]})
            group["count"] += 1
    for group in groups.values():
        group["repeated"] = group["count"] >= 2
    return {"repo": repo, "runs_checked": len(runs),
            "failures": sorted(groups.values(), key=lambda g: -g["count"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("--limit", type=int, default=10, choices=range(1, 101), metavar="1-100")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(report(args.repo, args.limit), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, "진단 실패: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
