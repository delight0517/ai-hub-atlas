import unittest
from mobile_gg import decide, task_id

class TestMobileGG(unittest.TestCase):
    def setUp(self):
        route = {"kind": "github", "repository": "owner/repo", "branch": "main"}
        req = dict(topic="game", device="mobile", task="fix", actor="owner",
                   leaseId="lease-1", baseRevision="a"*40, resource=route, paths=["game"])
        lease = dict(req, expiresAt=200, released=False)
        self.e = dict(ledger=dict(schemaVersion=1, revision=1, routes={"game":route},
                                  leases=[lease]), request=req, trustedTime=100,
                      observedResource=route, observedRevision="a"*40,
                      authenticatedActor="owner", canWrite=True, inspectionComplete=True,
                      overlap=False, instructions="fix UI")

    def test_work(self):
        self.assertEqual(decide(self.e)["state"], "work_candidate")

    def test_missing_or_changed(self):
        for key, value in [("trustedTime", 201), ("observedRevision", "b"*40),
                           ("authenticatedActor", "other"), ("canWrite", False),
                           ("inspectionComplete", False), ("overlap", True)]:
            with self.subTest(key=key):
                self.assertEqual(decide(dict(self.e, **{key:value}))["state"], "hold")

    def test_release(self):
        self.e["mode"] = "release"
        self.assertEqual(decide(self.e)["state"], "hold")
        self.e.update(ci="success", deploymentGate="open",
                      approval=dict(authorized=True, revision="a"*40,
                                    resource=self.e["observedResource"]))
        self.assertEqual(decide(self.e)["state"], "release_candidate")
        self.e["ci"] = "failure"
        self.assertEqual(decide(self.e)["state"], "hold")

    def test_bridge_deduplicates(self):
        self.e.update(mode="bridge", bridgeReadComplete=True, existingIds=[],
                      bridgeLeaseVerified=True)
        first = decide(self.e)
        self.assertEqual(first["state"], "append_candidate")
        self.e["existingIds"] = [first["taskId"]]
        self.assertEqual(decide(self.e)["state"], "already_registered")
        self.assertNotEqual(task_id("a","b","c","d"), task_id("a","b","e","d"))

    def test_invalid(self):
        self.assertEqual(decide(None)["state"], "hold")

if __name__ == "__main__":
    unittest.main()
