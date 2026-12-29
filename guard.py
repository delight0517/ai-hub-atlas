"""Pure planner. The GitHub ref compare-and-swap must be performed separately."""
import json
import re
import sys
import unicodedata

KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
RETENTION_SECONDS = 30 * 24 * 60 * 60
# A lease lasts 15 minutes; one not renewed for this long after that is abandoned.
STALE_GRACE_SECONDS = 60 * 60


def resource_identity(resource):
    if not isinstance(resource, dict):
        raise ValueError("invalid_resource")
    if resource.get("kind") == "github":
        repo = resource.get("repository")
        if not isinstance(repo, str) or not REPO.fullmatch(repo) or any(x in (".", "..") for x in repo.split("/")):
            raise ValueError("invalid_repository")
        # A different branch can still edit the same eventual source file.
        return ("github", repo.lower())
    if resource.get("kind") == "drive":
        file_id = resource.get("fileId")
        if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", file_id):
            raise ValueError("invalid_drive_file")
        return ("drive", file_id)
    raise ValueError("invalid_resource")


def prune_released(ledger, now):
    # Only explicitly released, old entries are eligible. Unknown/expired
    # ownership is not evidence that a worker has stopped.
    if type(now) is not int or now <= 0:
        raise ValueError("trusted_time_required")
    kept = []
    for lease in ledger["leases"]:
        released_at = lease.get("releasedAt")
        if released_at is not None and (type(released_at) is not int or released_at <= 0):
            raise ValueError("invalid_release_time")
        if not (lease.get("released") is True and released_at is not None
                and released_at <= now - RETENTION_SECONDS):
            kept.append(lease)
    return kept


def scopes(paths):
    if not isinstance(paths, list) or not 1 <= len(paths) <= 100:
        raise ValueError("invalid_paths")
    out = set()
    for p in paths:
        if not isinstance(p, str) or not p or any(c in p for c in "\\:*?[]{}") or any(ord(c)<32 for c in p):
            raise ValueError("invalid_path")
        if p != "." and any(s in ("", ".", "..") for s in p.split("/")):
            raise ValueError("invalid_path")
        out.add(unicodedata.normalize("NFC", p).casefold())
    return sorted(p for p in out if not any(q != p and (q == "." or p.startswith(q+"/")) for q in out))


def contains(a, b):
    return a == "." or a == b or b.startswith(a + "/")


def plan(ledger, action, request, now=None):
    if ledger.get("schemaVersion") != 1 or not isinstance(ledger.get("leases"), list):
        raise ValueError("invalid_ledger")
    if action not in ("acquire", "check", "renew", "release"):
        raise ValueError("invalid_action")
    for field in ("topic","device","task","actor"):
        if not isinstance(request.get(field), str) or not KEY.fullmatch(request[field]):
            raise ValueError("invalid_" + field)
    route = ledger["routes"].get(request["topic"])
    if not route or route != request.get("resource"):
        return {"state":"unknown","reason":"route_mismatch"}
    paths = scopes(request.get("paths"))
    if route["kind"] == "drive" and paths != ["."]:
        raise ValueError("drive_requires_whole_file")
    if not request.get("baseRevision"):
        return {"state":"unknown","reason":"base_revision_missing"}
    # Freshly expired leases still block; abandoned ones are released on the next acquire.
    identity = resource_identity(route)
    active = [l for l in ledger["leases"] if not l.get("released")
              and resource_identity(l["resource"]) == identity]
    if action == "acquire":
        conflicts = [l for l in active if any(contains(a,b) or contains(b,a)
                     for a in paths for b in scopes(l["paths"]))]
        clock = type(now) is int and now > 0
        stale = [l for l in conflicts if clock and type(l.get("expiresAt")) is int
                 and now >= l["expiresAt"] + STALE_GRACE_SECONDS]
        if len(stale) < len(conflicts):
            return {"state":"held","blockers":[l for l in conflicts if l not in stale]}
        if not clock or not request.get("leaseId") or not KEY.fullmatch(request["leaseId"]):
            raise ValueError("trusted_time_and_unique_lease_id_required")
        if any(l.get("leaseId")==request["leaseId"] for l in ledger["leases"]):
            raise ValueError("duplicate_lease_id")
        lease = {k:request[k] for k in ("topic","device","task","actor","leaseId","baseRevision")}
        lease.update(resource=route,paths=paths,expiresAt=now+900,released=False)
        closed = {**ledger,"leases":[{**l,"released":True,"releasedAt":now,"releasedBy":"expired"}
                  if l in stale else l for l in ledger["leases"]]}
        return {"state":"proposed","ledger":{**ledger,"revision":ledger["revision"]+1,
                "leases":[*prune_released(closed,now),lease]},"lease":lease}
    lease = next((l for l in active if all(l.get(k)==request.get(k)
                  for k in ("leaseId","topic","device","task","actor"))), None)
    if not lease or not all(any(contains(a,b) for a in scopes(lease["paths"])) for b in paths):
        return {"state":"unknown","reason":"owner_or_scope_mismatch"}
    if action == "check":
        if now is None or now >= lease["expiresAt"]:
            return {"state":"unknown","reason":"time_unverified_or_expired"}
        return {"state":"verified","lease":lease}
    if paths != scopes(lease["paths"]):
        return {"state":"unknown","reason":"scope_mismatch"}
    if action == "renew" and (type(now) is not int or now <= 0 or now >= lease["expiresAt"]):
        return {"state":"unknown","reason":"time_unverified_or_expired"}
    if action == "release" and (type(now) is not int or now <= 0):
        return {"state":"unknown","reason":"time_unverified"}
    updated = {**lease, **({"released":True,"releasedAt":now} if action=="release" else {"expiresAt":now+900})}
    next_ledger = {**ledger,"leases":[updated if l["leaseId"]==lease["leaseId"] else l for l in ledger["leases"]]}
    return {"state":"proposed","lease":updated,"ledger":{**ledger,"revision":ledger["revision"]+1,
            "leases":prune_released(next_ledger,now)}}


if __name__ == "__main__":
    try:
        data=json.load(sys.stdin)
        print(json.dumps(plan(data["ledger"],data["action"],data["request"],data.get("trustedTime")),ensure_ascii=False))
    except (KeyError,TypeError,ValueError) as e:
        print(json.dumps({"state":"unknown","reason":str(e)}))
        sys.exit(2)
