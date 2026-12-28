"""Mobile GG decision helper. Evidence must come from live authorized tools."""
import hashlib
import json
import re
import sys
from guard import plan as lease_plan

SHA = re.compile(r"[0-9a-f]{40}")

def task_id(topic, resource, revision, instructions):
    payload = json.dumps([topic, resource, revision, instructions],
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "gg-" + hashlib.sha256(payload.encode()).hexdigest()[:24]

def decide(e):
    def hold(reason):
        return {"state": "hold", "reason": reason}
    if not isinstance(e, dict):
        return hold("invalid_evidence")
    try:
        ledger, req, now = e["ledger"], e["request"], e["trustedTime"]
        route = ledger["routes"][req["topic"]]
        if route != req["resource"] or e.get("observedResource") != route:
            return hold("route_unverified")
        if type(now) is not int or now <= 0:
            return hold("time_unverified")
        if not req.get("baseRevision") or e.get("observedRevision") != req["baseRevision"]:
            return hold("revision_changed")
        if route["kind"] == "github":
            if not SHA.fullmatch(req["baseRevision"]):
                return hold("invalid_commit")
            if e.get("authenticatedActor") != req["actor"] or e.get("canWrite") is not True:
                return hold("account_or_permission_unverified")
        elif not e.get("authenticatedActor") or e.get("canWrite") is not True:
            return hold("drive_permission_unverified")
        if e.get("inspectionComplete") is not True or e.get("overlap") is not False:
            return hold("overlap_or_unknown")
        check = lease_plan(ledger, "check", req, now)
        if check["state"] != "verified":
            return hold("lease_unverified")
        ident = task_id(req["topic"], route, req["baseRevision"], e["instructions"])
        if not isinstance(e["instructions"], str) or not e["instructions"].strip():
            return hold("instructions_missing")
        mode = e.get("mode", "work")
        if mode == "bridge":
            if e.get("bridgeReadComplete") is not True or not isinstance(e.get("existingIds"), list):
                return hold("bridge_unverified")
            if ident in e["existingIds"]:
                return {"state": "already_registered", "taskId": ident}
            if e.get("bridgeLeaseVerified") is not True:
                return hold("bridge_lease_unverified")
            return {"state": "append_candidate", "taskId": ident, "recheckRequired": True}
        if mode == "release":
            approval = e.get("approval", {})
            if (e.get("ci") != "success" or e.get("deploymentGate") != "open"
                or approval.get("revision") != req["baseRevision"]
                or approval.get("resource") != route or approval.get("authorized") is not True):
                return hold("release_gate_closed")
            return {"state": "release_candidate", "taskId": ident, "recheckRequired": True}
        if mode != "work":
            return hold("unknown_mode")
        return {"state": "work_candidate", "taskId": ident, "recheckRequired": True}
    except (KeyError, TypeError, ValueError, AttributeError):
        return hold("invalid_evidence")

if __name__ == "__main__":
    try:
        print(json.dumps(decide(json.load(sys.stdin)), ensure_ascii=False))
    except ValueError:
        print(json.dumps({"state": "hold", "reason": "invalid_json"}))
        sys.exit(2)
