import json
import tempfile
import unittest
from pathlib import Path
from bbs_release import ReleaseQueue, Conflict, timestamp, snapshot, deployment_status, diagnose

HEAD = "a" * 40
BASE = "b" * 40

class DiagnoseTests(unittest.TestCase):
    def run_with(self, message):
        def run(*args):
            if "annotations" in args[1]:
                return json.dumps([{"message": message}])
            return json.dumps({"check_runs": [{"id": 1, "name": "test", "conclusion": "failure"}]})
        return diagnose("owner/repo", HEAD, run)

    def test_job_that_never_started_is_not_a_code_failure(self):
        self.assertIn("코드 실패가 아니며", self.run_with(
            "The job was not started because recent account payments have failed or your spending limit needs to be increased."))
        self.assertEqual(self.run_with("Process completed with exit code 1."), "실패한 검사: test")


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = 100
        self.snap = dict(head=HEAD, base="main", base_sha=BASE, eligible=True, checks=1)
        self.merges = []
        self.q = ReleaseQueue(Path(self.tmp.name) / "q.db", inspect=lambda *a: dict(self.snap),
                              merge=lambda *a: self.merges.append(a) or "c"*40, clock=lambda: self.now)

    def tearDown(self):
        self.tmp.cleanup()

    def test_approval_schedule_pause_resume(self):
        j = self.q.enqueue("owner/repo", 1, "1970-01-01T00:03:20Z")
        self.assertIsNone(self.q.tick())
        with self.assertRaises(Conflict):
            self.q.change(j["id"], "approve", "wrong")
        self.q.change(j["id"], "approve", HEAD)
        self.q.change(j["id"], "pause")
        self.now = 210
        self.assertIsNone(self.q.tick())
        self.q.change(j["id"], "resume")
        self.assertEqual(self.q.tick()["state"], "merged")
        self.assertEqual(len(self.merges), 1)
        self.assertIsNone(self.q.tick())

    def test_changed_head_or_base_and_failed_checks_block(self):
        for change in ({"head": "d"*40}, {"base_sha": "d"*40}, {"eligible": False}):
            self.snap.update(head=HEAD, base_sha=BASE, eligible=True)
            j = self.q.enqueue("owner/repo", 1)
            self.q.change(j["id"], "approve", HEAD)
            self.snap.update(change)
            self.assertEqual(self.q.tick()["state"], "blocked")
            self.q.change(j["id"], "cancel")
        self.assertEqual(self.merges, [])

    def test_duplicate_and_failed_checks_cannot_be_approved(self):
        self.snap["eligible"] = False
        j = self.q.enqueue("owner/repo", 1)
        with self.assertRaises(Conflict):
            self.q.enqueue("owner/repo", 1)
        with self.assertRaises(Conflict):
            self.q.change(j["id"], "approve", HEAD)

    def test_merge_error_is_uncertain_and_never_retried(self):
        def fail(*args):
            raise OSError("network")
        self.q.merge = fail
        j = self.q.enqueue("owner/repo", 1)
        self.q.change(j["id"], "approve", HEAD)
        self.assertEqual(self.q.tick()["state"], "uncertain")
        self.assertIsNone(self.q.tick())
        with self.assertRaises(Conflict):
            self.q.enqueue("owner/repo", 1)

    def test_delay_and_timezone(self):
        with self.assertRaises(ValueError):
            timestamp("2026-12-29T09:00")
        j = self.q.enqueue("owner/repo", 1)
        self.q.change(j["id"], "approve", HEAD)
        self.q.change(j["id"], "delay", due="1970-01-01T00:05:00Z")
        self.assertIsNone(self.q.tick())

    def test_snapshot_requires_checks(self):
        import json
        def run(*a):
            if a[0] == "pr":
                return json.dumps(dict(headRefOid=HEAD, baseRefName="main", state="OPEN",
                    isDraft=False, mergeable="MERGEABLE", statusCheckRollup=[], url="test"))
            return json.dumps({"object": {"sha": BASE}})
        self.assertFalse(snapshot("owner/repo", 1, run)["eligible"])

    def test_no_deployment_is_unverified(self):
        self.assertTrue(deployment_status("owner/repo", HEAD, lambda *a: "[]")["note"])

if __name__ == "__main__":
    unittest.main()
