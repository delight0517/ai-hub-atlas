"""Read, claim, check and release BBS leases end to end.

  python bbs_lock.py status [--topic T]
  python bbs_lock.py claim --topic brainwire --paths public/games/expo --task expo-draft --device pc
  python bbs_lock.py check|release --lease-id ID

Rules come from guard.py. The ref is moved with force=false, so a concurrent change is refused
and read again, never overwritten. Time comes from GitHub. Expired leases are never taken over.
Nothing here merges or deploys. Tokens are never printed or saved.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import time
import uuid
from email.utils import parsedate_to_datetime
from urllib.parse import quote

from guard import plan

REPO = "delight0517/ai-hub-atlas"
BRANCH = "bbs-mobile-control"
ACCOUNTS = os.environ.get("ATLAS_GH_ACCOUNTS", "delight0517,delight0517-art").split(",")


class Refused(Exception):
    pass


def gh(args, body=None, token=None):
    env = {**os.environ, "GH_TOKEN": token} if token else None
    done = subprocess.run(["gh", *args], input=json.dumps(body) if body is not None else None,
                          capture_output=True, text=True, encoding="utf-8", timeout=90,
                          env=env, check=False)
    if done.returncode:
        raise Refused(done.stderr.strip()[:200])
    return done.stdout


class GitHub:
    def __init__(self, token=None, run=gh):
        self.token, self.run = token, run

    def call(self, path, method="GET", body=None):
        args = ["api", "-X", method, "repos/" + REPO + path]
        if body is not None:
            args += ["--input", "-"]
        return json.loads(self.run(args, body, self.token))

    def now(self):
        raw = self.run(["api", "-i", "repos/" + REPO + "/git/ref/heads/" + BRANCH], None, self.token)
        for line in raw.splitlines():
            if line.lower().startswith("date:"):
                return int(parsedate_to_datetime(line[5:].strip()).timestamp())
        raise Refused("GitHub did not send a time")

    def read(self):
        head = self.call("/git/ref/heads/" + BRANCH)["object"]["sha"]
        entry = self.call("/contents/ledger.json?ref=" + head)
        return head, json.loads(base64.b64decode(entry["content"]).decode("utf-8"))

    def write(self, head, ledger, message):
        tree = self.call("/git/commits/" + head)["tree"]["sha"]
        text = json.dumps(ledger, ensure_ascii=False, indent=2) + "\n"
        new_tree = self.call("/git/trees", "POST", {"base_tree": tree, "tree": [
            {"path": "ledger.json", "mode": "100644", "type": "blob", "content": text}]})["sha"]
        commit = self.call("/git/commits", "POST",
                           {"message": message, "tree": new_tree, "parents": [head]})["sha"]
        self.call("/git/refs/heads/" + BRANCH, "PATCH", {"sha": commit, "force": False})
        return commit


def connect(run=gh, names=ACCOUNTS):
    """First account that can read the control branch."""
    tried = []
    for name in [n.strip() for n in names if n.strip()] + [None]:
        token = None
        if name:
            try:
                token = run(["auth", "token", "--user", name], None, None).strip()
            except (Refused, OSError, subprocess.SubprocessError):
                continue
        api = GitHub(token, run)
        try:
            api.call("/git/ref/heads/" + BRANCH)
            return api, name or "current", tried
        except Refused as exc:
            tried.append("%s: %s" % (name or "current", str(exc)[:80]))
    raise Refused("No account can read %s (a 404 means it is not a collaborator). %s"
                  % (REPO, "; ".join(tried)))


def change(api, action, make_request, tries=3):
    """Read, plan, write without force, read back. Retries when someone else moved the branch."""
    for attempt in range(tries):
        head, ledger = api.read()
        request = make_request(ledger)
        result = plan(ledger, action, request, api.now())
        if result["state"] != "proposed":
            return result
        try:
            commit = api.write(head, result["ledger"], "%s lease %s" % (action, request["leaseId"]))
        except Refused:
            if attempt == tries - 1:
                raise
            time.sleep(1 + attempt)
            continue
        _, after = api.read()
        seen = next((l for l in after["leases"] if l.get("leaseId") == request["leaseId"]), None)
        if seen != result["lease"]:
            return {"state": "unknown", "reason": "written_but_not_read_back", "commit": commit}
        return {"state": "done", "lease": seen, "commit": commit}


def request_for(api, ledger, lease_id):
    lease = next((l for l in ledger["leases"] if l.get("leaseId") == lease_id), None)
    if not lease:
        raise Refused("No lease " + lease_id)
    return dict(lease)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "claim", "check", "release"])
    parser.add_argument("--topic")
    parser.add_argument("--paths", nargs="+")
    parser.add_argument("--task")
    parser.add_argument("--device", default="pc")
    parser.add_argument("--actor", default="delight0517")
    parser.add_argument("--lease-id")
    args = parser.parse_args()
    try:
        api, account, _ = connect()
        if args.action == "status":
            head, ledger = api.read()
            now = api.now()
            held = [dict(topic=l["topic"], task=l["task"], leaseId=l["leaseId"], paths=l["paths"],
                         expired=now >= l["expiresAt"])
                    for l in ledger["leases"] if not l.get("released")
                    and args.topic in (None, l["topic"])]
            result = {"state": "read", "head": head, "held": held}
        elif args.action == "claim":
            if not (args.topic and args.paths and args.task):
                parser.error("claim needs --topic, --paths and --task")
            lease_id = "%s-%s" % (args.task, uuid.uuid4().hex[:10])

            def make(ledger):
                route = ledger["routes"].get(args.topic)
                if not route:
                    raise Refused("Unknown topic. Known: " + ", ".join(ledger["routes"]))
                if route["kind"] != "github":
                    raise Refused("Drive topics need the Drive revision; not supported here")
                base = json.loads(api.run(["api", "repos/%s/git/ref/heads/%s"
                                           % (route["repository"], quote(route["branch"], safe="/"))],
                                          None, api.token))["object"]["sha"]
                return dict(topic=args.topic, resource=route, paths=args.paths, task=args.task,
                            device=args.device, actor=args.actor, leaseId=lease_id,
                            baseRevision=base)
            result = change(api, "acquire", make)
        else:
            if not args.lease_id:
                parser.error("--lease-id is required")
            make = lambda ledger: request_for(api, ledger, args.lease_id)
            if args.action == "check":
                _, ledger = api.read()
                result = plan(ledger, "check", make(ledger), api.now())
            else:
                result = change(api, "release", make)
        result["account"] = account
    except (Refused, ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        result = {"state": "unknown", "reason": str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["state"] in ("done", "read", "verified") else 2)


if __name__ == "__main__":
    main()
