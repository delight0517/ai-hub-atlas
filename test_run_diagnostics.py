import json
import unittest

from run_diagnostics import classify, report

NOTE = "The job was not started because recent account payments have failed"


class ClassifyTest(unittest.TestCase):
    def test_billing_note(self):
        self.assertEqual(classify({"steps": [], "runner_id": 0}, [NOTE]), ("billing", ""))

    def test_no_runner_and_no_steps_is_suspected_init_failure(self):
        self.assertEqual(classify({"steps": [], "runner_id": 0})[0], "runner")
        self.assertEqual(classify({"steps": [{"name": "Set up job", "conclusion": "failure"}]})[0], "runner")

    def test_failed_step_is_real_even_with_a_note(self):
        job = {"steps": [{"name": "Run tests", "conclusion": "failure"}], "runner_id": 3}
        self.assertEqual(classify(job, [NOTE]), ("job", "Run tests"))

    def test_missing_steps_on_a_runner_is_unknown(self):
        self.assertEqual(classify({"runner_id": 3})[0], "unknown")


class ReportTest(unittest.TestCase):
    def test_counts_repeats_and_marks_runs_without_jobs_unknown(self):
        calls = []

        def run(*args):
            path = args[1]
            calls.append(path)
            if "actions/runs?" in path:
                return json.dumps({"workflow_runs": [
                    {"id": i, "name": "ci", "conclusion": c}
                    for i, c in ((3, "failure"), (2, "failure"), (1, "success"), (4, "startup_failure"))]})
            if path.endswith("/annotations"):
                return "[]"
            if "/runs/4/" in path:
                return json.dumps({"jobs": []})
            return json.dumps({"jobs": [{"id": 9, "name": "test", "conclusion": "failure",
                                         "runner_id": 0, "steps": []}]})

        result = report("o/r", run=run)
        first, second = result["failures"]
        self.assertEqual((first["kind"], first["count"], first["repeated"]), ("runner", 2, True))
        self.assertEqual((second["kind"], second["repeated"]), ("unknown", False))
        self.assertFalse([c for c in calls if "logs" in c or "secrets" in c or "variables" in c])


if __name__ == "__main__":
    unittest.main()
