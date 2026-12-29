"""Get finished work onto GitHub even when one account or the BBS lease is blocked.

  python safe_push.py [--repo-dir DIR] [--title TEXT]

Tries each of your gh accounts (ATLAS_GH_ACCOUNTS, default delight0517,delight0517-art).
Only ever pushes a new branch and opens a draft PR: never forces, merges or deploys.
Running it twice for the same commit changes nothing. Tokens are never printed or saved.
It does NOT get around Actions billing: that is charged to the repository owner.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

DEFAULT_ACCOUNTS = "delight0517,delight0517-art"
TRANSIENT = ("timed out", "could not resolve", "connection", "502", "503", "504", "rpc failed")
DENIED = ("403", "404", "401", "denied", "authentication", "not found", "permission")


def classify(text):
    low = (text or "").lower()
    if "non-fast-forward" in low or "fetch first" in low:
        return "behind"
    if any(word in low for word in TRANSIENT):
        return "transient"
    if any(word in low for word in DENIED):
        return "denied"
    return "other"


def execute(args, env=None, cwd=None):
    """Return (ok, stdout, stderr)."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=180, cwd=cwd,
                              env={**os.environ, **env} if env else None, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "", type(exc).__name__
    return done.returncode == 0, done.stdout.strip(), done.stderr.strip()


def repo_from_url(url):
    found = re.search(r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url or "")
    if not found:
        raise ValueError("Cannot read owner/repository from origin")
    return found.group(1) + "/" + found.group(2)


def accounts(run, names):
    """(name, env) for each logged-in account; the current login if gh has no named ones."""
    out = []
    for name in names:
        ok, token, _ = run(["gh", "auth", "token", "--user", name])
        if ok and token:
            out.append((name, {"GH_TOKEN": token}))
    return out or [("current", None)]


def retry(run, args, sleep, **kw):
    for wait in (2, 4, 8, None):
        ok, out, err = run(args, **kw)
        if ok or classify(err) != "transient" or wait is None:
            return ok, out, err
        sleep(wait)


def publish(cwd=".", title=None, run=execute, sleep=time.sleep, names=None):
    def git(*args, **kw):
        ok, out, err = run(["git", *args], cwd=cwd, **kw)
        if not ok:
            raise ValueError("git " + args[0] + " failed: " + err[:200])
        return out

    names = names or os.environ.get("ATLAS_GH_ACCOUNTS", DEFAULT_ACCOUNTS).split(",")
    repo = repo_from_url(git("remote", "get-url", "origin"))
    head = git("rev-parse", "HEAD")
    current = git("rev-parse", "--abbrev-ref", "HEAD")
    subject = git("log", "-1", "--format=%s")
    owner = repo.split("/")[0]
    tried = []
    for name, env in accounts(run, [n.strip() for n in names if n.strip()]):
        ok, out, err = retry(run, ["gh", "api", "repos/" + repo], sleep, env=env)
        if not ok:
            tried.append({"account": name, "result": "no access (" + classify(err) + ")"})
            continue
        info = json.loads(out)
        if not info.get("permissions", {}).get("push"):
            tried.append({"account": name, "result": "read only"})
            continue
        base = info["default_branch"]
        branch = current if current not in (base, "HEAD") else "atlas/" + head[:12]
        push = ["git"]
        target = "origin"
        if env:  # use this account's token through gh's helper, never on the command line
            push += ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
            target = "https://github.com/" + repo + ".git"
        ok, _, err = retry(run, push + ["push", target, "HEAD:refs/heads/" + branch],
                           sleep, env=env, cwd=cwd)
        if not ok and classify(err) == "behind":  # someone else's commits: go beside them
            branch += "-" + head[:7]
            ok, _, err = retry(run, push + ["push", target, "HEAD:refs/heads/" + branch],
                               sleep, env=env, cwd=cwd)
        if not ok:
            tried.append({"account": name, "result": "push failed (" + classify(err) + ")"})
            continue
        ok, out, err = retry(run, ["gh", "api", "repos/%s/pulls?state=all&head=%s:%s"
                                   % (repo, owner, branch)], sleep, env=env)
        found = [p for p in json.loads(out)
                 if p["state"] == "open" or p["head"]["sha"] == head] if ok else None
        url = found[0]["html_url"] if found else None
        if found == []:
            ok, out, err = run(["gh", "api", "-X", "POST", "repos/" + repo + "/pulls",
                                "-f", "title=" + (title or subject), "-f", "head=" + branch,
                                "-f", "base=" + base, "-F", "draft=true",
                                "-f", "body=Opened by safe_push.py. Not merged or deployed."], env=env)
            url = json.loads(out)["html_url"] if ok else None
        return {"state": "published" if url else "pushed, PR not confirmed", "repo": repo,
                "branch": branch, "head": head, "account": name, "pr": url, "tried": tried}
    return {"state": "blocked", "repo": repo, "head": head, "tried": tried,
            "next": "Add one of these accounts as a collaborator, or run gh auth login for it."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-dir", default=".")
    parser.add_argument("--title")
    args = parser.parse_args()
    try:
        result = publish(args.repo_dir, args.title)
    except (ValueError, KeyError, TypeError) as exc:
        parser.exit(1, "safe_push: " + str(exc) + "\n")
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["state"] == "published" else 2)


if __name__ == "__main__":
    main()
