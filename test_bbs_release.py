import json
import tempfile
import unittest
from pathlib import Path
from bbs_release import ReleaseQueue, Conflict, timestamp, snapshot, deployment_status, diagnose, substitute_checks, outages, excused_by_provider, run_local_checks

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
                              merge=lambda *a: self.merges.append(a) or "c"*40, clock=lambda: self.now,
                              status=lambda: "")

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

    def test_merge_error_is_uncertain_and_not_retried_blindly(self):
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
        self.assertFalse(snapshot("owner/repo", 1, run, lambda: "none")["eligible"])

    def test_no_deployment_is_unverified(self):
        self.assertTrue(deployment_status("owner/repo", HEAD, lambda *a: "[]")["note"])

class RecoveryTests(QueueTests):
    def approved(self):
        j = self.q.enqueue("owner/repo", 1)
        self.q.change(j["id"], "approve", HEAD)
        return j["id"]

    def later(self):
        self.now += 4000
        return self.q.tick()

    def broken(self, *a):
        raise Conflict("GitHub command failed")

    def test_outage_then_back_merges_without_a_person(self):
        job = self.approved()
        good, self.q.inspect = self.q.inspect, self.broken
        self.assertEqual(self.q.tick()["state"], "waiting")
        self.q.inspect = good
        self.assertIsNone(self.q.tick())  # still backing off
        self.assertEqual(self.later()["state"], "merged")

    def test_long_outage_stops_for_a_person(self):
        self.approved()
        self.q.inspect = self.broken
        states = [self.later()["state"] for _ in range(12)]
        self.assertEqual(states, ["waiting"] * 11 + ["blocked"])
        self.assertIsNone(self.later())

    def test_pending_checks_wait_but_failed_checks_block(self):
        self.approved()
        self.snap.update(eligible=False, pending=True)
        self.assertEqual(self.q.tick()["state"], "waiting")
        self.snap.update(eligible=False, pending=False)
        self.assertEqual(self.later()["state"], "blocked")
        self.assertEqual(self.merges, [])

    def test_lost_merge_response_is_settled_from_github(self):
        self.approved()
        self.q.merge = self.broken
        self.assertEqual(self.q.tick()["state"], "uncertain")
        self.q.pull = lambda *a: {"merged": True, "open": False, "head": HEAD, "merge_sha": "c"*40}
        self.assertEqual(self.later()["state"], "merged")

    def test_unmerged_after_error_is_retried_only_for_the_approved_head(self):
        job = self.approved()
        good, self.q.merge = self.q.merge, self.broken
        self.q.tick()
        self.q.merge = good
        self.q.pull = lambda *a: {"merged": False, "open": True, "head": HEAD, "merge_sha": None}
        self.assertEqual(self.later()["state"], "waiting")
        self.assertEqual(self.later()["state"], "merged")

        self.snap.update(head=HEAD)
        other = self.q.enqueue("owner/repo", 2)["id"]
        self.q.change(other, "approve", HEAD)
        self.q.merge = self.broken
        self.q.tick()
        self.q.pull = lambda *a: {"merged": False, "open": True, "head": "d"*40, "merge_sha": None}
        self.assertEqual(self.later()["state"], "blocked")

    def test_crashed_worker_is_recovered(self):
        job = self.approved()
        with self.q.db() as db:
            db.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
        self.assertIsNone(self.q.tick())
        self.q.pull = lambda *a: {"merged": True, "open": False, "head": HEAD, "merge_sha": "c"*40}
        self.assertEqual(self.later()["state"], "merged")


class LocalFallbackTests(QueueTests):
    def test_local_pass_opens_only_an_excused_head(self):
        self.q.local = lambda repo, head: (True, "ok")
        self.snap.update(eligible=False, excused=False)
        job = self.q.enqueue("owner/repo", 1)["id"]
        self.assertFalse(self.q.verify("owner/repo", 1)["eligible"])  # real red check stays red
        self.snap["excused"] = True
        self.assertTrue(self.q.verify("owner/repo", 1)["eligible"])
        self.q.change(job, "approve", HEAD)
        self.assertEqual(self.q.tick()["state"], "merged")

    def test_new_head_or_failed_run_is_not_covered(self):
        self.q.local = lambda repo, head: (True, "ok")
        self.snap.update(eligible=False, excused=True)
        self.q.verify("owner/repo", 1)
        self.snap["head"] = "d"*40
        self.assertFalse(self.q.look("owner/repo", 1)["eligible"])
        self.snap["head"] = HEAD
        self.q.local = lambda repo, head: (False, "exit 1")
        self.assertFalse(self.q.verify("owner/repo", 1)["eligible"])


class ExcuseTests(unittest.TestCase):
    def excused(self, conclusion, level, slug="cloudflare-workers-and-pages"):
        def run(*a):
            return json.dumps({"check_runs": [{"id": 1, "name": "build", "conclusion": conclusion,
                                               "app": {"slug": slug}}]})
        return excused_by_provider("owner/repo", HEAD, [{"name": "build", "ok": False}],
                                   lambda c: c["ok"], run, lambda: level)

    def test_cloudflare_is_excused_only_during_an_incident(self):
        self.assertTrue(self.excused(None, "minor"))
        self.assertTrue(self.excused("failure", "major"))
        self.assertFalse(self.excused("failure", "minor"))
        self.assertFalse(self.excused(None, "none"))
        self.assertFalse(self.excused(None, "critical", slug="other-ci"))

    def test_local_checks_need_an_owner_list_and_stop_on_failure(self):
        ran = []
        def run(command, **kw):
            ran.append(command[0])
            return type("R", (), {"returncode": 1 if command[0] == "bad" else 0})
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "l.json"
            f.write_text(json.dumps({"owner/repo": [["bad"], ["never"]]}))
            self.assertEqual(run_local_checks("owner/repo", HEAD, f, run)[0], False)
            self.assertNotIn("never", ran)
            with self.assertRaises(Conflict):
                run_local_checks("other/repo", HEAD, f, run)


class SubstituteTests(unittest.TestCase):
    def check(self, actions_note, slug="cloudflare-workers-and-pages", listed=True):
        rows = [{"id": 1, "name": "test", "conclusion": "failure", "app": {"slug": "github-actions"}},
                {"id": 2, "name": "build", "conclusion": "success", "app": {"slug": slug}}]
        def run(*a):
            if "annotations" in a[1]:
                return json.dumps([{"message": actions_note}])
            return json.dumps({"check_runs": rows})
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "f.json"
            if listed:
                f.write_text(json.dumps({"owner/repo": ["cloudflare-workers-and-pages"]}))
            checks = [{"name": r["name"], "status": "COMPLETED", "conclusion": r["conclusion"].upper()} for r in rows]
            return substitute_checks("owner/repo", HEAD, checks,
                                     lambda c: c["conclusion"] == "SUCCESS", run, f)

    def test_only_never_started_actions_with_a_listed_build(self):
        note = "not started because recent account payments have failed"
        self.assertTrue(self.check(note))
        self.assertFalse(self.check("Process completed with exit code 1."))
        self.assertFalse(self.check(note, slug="some-bot"))
        self.assertFalse(self.check(note, listed=False))

    def test_status_page_notice(self):
        page = json.dumps({"status": {"indicator": "major", "description": "Partial outage"}})
        self.assertIn("GitHub", outages(lambda url: page))
        self.assertEqual(outages(lambda url: "not json"), "")


if __name__ == "__main__":
    unittest.main()
