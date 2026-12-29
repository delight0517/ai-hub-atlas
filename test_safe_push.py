import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from safe_push import classify, execute, publish, repo_from_url


def fake(push_errors=None, denied=(), existing=None, log=None):
    """Fake git/gh. Accounts a and b both have logins."""
    errors = list(push_errors or [])

    def run(args, env=None, cwd=None):
        who = (env or {}).get("GH_TOKEN", "")
        if log is not None:
            log.append((who, args))
        if args[:3] == ["gh", "auth", "token"]:
            return True, "tok-" + args[-1], ""
        if args[0] == "git" and args[1] == "remote":
            return True, "git@github.com:o/r.git", ""
        if args[0] == "git" and args[1] == "rev-parse":
            return True, "main" if "--abbrev-ref" in args else "a" * 40, ""
        if args[0] == "git" and args[1] == "log":
            return True, "work", ""
        if "push" in args:
            error = errors.pop(0) if errors else None
            return (error is None), "", error or ""
        if args[2] == "repos/o/r":
            if who in denied:
                return False, "", "gh: Not Found (HTTP 404)"
            return True, json.dumps({"default_branch": "main", "permissions": {"push": True}}), ""
        if "-X" in args:
            return True, json.dumps({"html_url": "u/new"}), ""
        return True, json.dumps(existing or []), ""
    return run


class SafePushTest(unittest.TestCase):
    def go(self, **kw):
        return publish(run=fake(**kw), sleep=lambda s: None, names=["a", "b"])

    def test_first_account_denied_uses_second(self):
        result = self.go(denied=("tok-a",))
        self.assertEqual((result["account"], result["state"]), ("b", "published"))
        self.assertEqual(result["tried"][0]["account"], "a")

    def test_refused_push_switches_and_never_forces(self):
        log = []
        result = self.go(push_errors=["remote: Permission denied (403)"], log=log)
        self.assertEqual(result["account"], "b")
        self.assertFalse([a for _, a in log if "--force" in a or "-f" == a[-1] or "merge" in a])
        self.assertFalse([a for _, a in log if any("tok-" in part for part in a)])

    def test_transient_is_retried_and_behind_goes_to_new_branch(self):
        self.assertEqual(self.go(push_errors=["Connection reset"])["account"], "a")
        result = self.go(push_errors=["! [rejected] (non-fast-forward)"])
        self.assertEqual(result["branch"], "atlas/aaaaaaaaaaaa-aaaaaaa")

    def test_second_run_makes_no_second_pr(self):
        log = []
        done = [{"state": "closed", "head": {"sha": "a" * 40}, "html_url": "u/old"}]
        self.assertEqual(self.go(existing=done, log=log)["pr"], "u/old")
        self.assertFalse([a for _, a in log if "-X" in a])

    def test_all_blocked(self):
        self.assertEqual(self.go(denied=("tok-a", "tok-b"))["state"], "blocked")

    def test_helpers(self):
        self.assertEqual(repo_from_url("https://github.com/o/r.git"), "o/r")
        self.assertEqual(classify("HTTP 503"), "transient")


@unittest.skipUnless(shutil.which("git"), "git needed")
class RealGitTest(unittest.TestCase):
    """The behind-branch path against a real git remote; only gh is faked."""
    def test_keeps_the_other_persons_commit(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            remote, one, two = (str(Path(tmp) / n) for n in ("remote.git", "one", "two"))
            def git(cwd, *args):
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                                      cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
            git(tmp, "init", "-q", "--bare", remote)
            for path, name in ((one, "first"), (two, "second")):
                git(tmp, "init", "-q", path)
                git(path, "remote", "add", "origin", remote)
                git(path, "checkout", "-q", "-b", "work")
                Path(path, name).write_text(name)
                git(path, "add", name)
                git(path, "commit", "-qm", name)
            git(one, "push", "-q", "origin", "work")

            def run(args, env=None, cwd=None):
                if args[0] == "git" and args[1] != "remote":
                    return execute(args, env, cwd)
                if args[0] == "git":
                    return True, "https://github.com/o/r.git" if args[2] == "get-url" else "", ""
                if args[:3] == ["gh", "auth", "token"]:
                    return False, "", ""
                if args[2] == "repos/o/r":
                    return True, json.dumps({"default_branch": "main", "permissions": {"push": True}}), ""
                return True, json.dumps({"html_url": "u"} if "-X" in args else []), ""

            result = publish(two, run=run, sleep=lambda s: None, names=["a"])
            self.assertTrue(result["branch"].startswith("work-"))
            heads = git(remote, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
            self.assertEqual(sorted(heads), sorted(["work", result["branch"]]))
            self.assertEqual(git(remote, "log", "-1", "--format=%s", "work"), "first")


if __name__ == "__main__":
    unittest.main()
