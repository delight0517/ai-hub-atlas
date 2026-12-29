import base64
import json
import unittest

from bbs_lock import GitHub, Refused, change, connect

ROUTE = {"kind": "github", "repository": "o/r", "branch": "main"}


class Fake:
    """In-memory branch. reject = number of ref updates refused as concurrent."""
    def __init__(self, reject=0):
        self.ledger = {"schemaVersion": 1, "revision": 1, "routes": {"t": ROUTE}, "leases": []}
        self.reject, self.pending, self.forced = reject, None, []

    def __call__(self, args, body=None, token=None):
        if args[0] == "auth":
            return "tok-" + args[-1]
        if "-i" in args:
            return "HTTP/2.0 200 OK\nDate: Tue, 29 Dec 2026 11:00:00 GMT\n\n{}"
        path, method = args[3], args[2]
        if token == "tok-nope":
            raise Refused("HTTP 404")
        if "/git/ref/heads/" in path:
            return json.dumps({"object": {"sha": "h"}})
        if "/contents/" in path:
            raw = base64.b64encode(json.dumps(self.ledger).encode()).decode()
            return json.dumps({"content": raw})
        if "/git/trees" in path:
            self.pending = json.loads(body["tree"][0]["content"])
        if method == "PATCH":
            self.forced.append(body["force"])
            if self.reject:
                self.reject -= 1
                raise Refused("HTTP 422 not a fast forward")
            self.ledger = self.pending
        return json.dumps({"sha": "c", "tree": {"sha": "t"}})


def claim(lease_id):
    return lambda ledger: dict(topic="t", resource=ROUTE, paths=["a"], task="x", device="pc",
                               actor="me", leaseId=lease_id, baseRevision="b")


class LockTest(unittest.TestCase):
    def test_claim_second_claim_held_then_release(self):
        fake = Fake()
        api = GitHub(run=fake)
        first = change(api, "acquire", claim("l1"))
        self.assertEqual(first["state"], "done")
        self.assertEqual(change(api, "acquire", claim("l2"))["state"], "held")
        self.assertEqual(change(api, "release", lambda l: dict(l["leases"][0]))["state"], "done")
        self.assertTrue(fake.ledger["leases"][0]["released"])
        self.assertEqual(set(fake.forced), {False})

    def test_concurrent_change_is_read_again(self):
        fake = Fake(reject=1)
        self.assertEqual(change(GitHub(run=fake), "acquire", claim("l1"))["state"], "done")
        self.assertEqual(len(fake.forced), 2)

    def test_account_without_access_is_skipped(self):
        _, name, tried = connect(run=Fake(), names=["nope", "ok"])
        self.assertEqual((name, len(tried)), ("ok", 1))




class ProxyFallbackTest(unittest.TestCase):
    def test_uses_pull_request_only_when_the_proxy_forbids_ref_writes(self):
        used = []

        class Api(GitHub):
            def write_ref(self, *a):
                raise Refused(self.reason)

            def write_pr(self, *a):
                used.append(a)
                return "sha"

        api = Api()
        api.reason = "not permitted through this proxy"
        self.assertEqual(api.write("h", {}, "m"), "sha")
        api.reason = "HTTP 422"
        with self.assertRaises(Refused):
            api.write("h", {}, "m")
        self.assertEqual(len(used), 1)


if __name__ == "__main__":
    unittest.main()
