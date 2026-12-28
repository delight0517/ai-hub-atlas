import multiprocessing
import tempfile
import unittest
from pathlib import Path

from coordination import WorkLedger


def claim(root: str, output: str, queue) -> None:
    ledger = WorkLedger(Path(root))
    queue.put(ledger.check_in(
        project_key="atlas", objective="same objective", output_paths=[output],
        owner="worker", session_id="session",
    )["state"])


class WorkLedgerTests(unittest.TestCase):
    def test_same_work_has_one_atomic_winner_across_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            queue = multiprocessing.Queue()
            processes = [multiprocessing.Process(target=claim, args=(tmp, "out.py", queue)) for _ in range(2)]
            for process in processes:
                process.start()
            for process in processes:
                process.join(5)
            states = sorted(queue.get(timeout=2) for _ in processes)
            self.assertEqual(states, ["claimed", "duplicate_active"])

    def test_completed_work_is_reusable(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = WorkLedger(Path(tmp))
            first = ledger.check_in(project_key="atlas", objective="build", output_paths=["a"], owner="a", session_id="1")
            ledger.finish(first["work"]["work_key"], result={"artifact": "a.zip"})
            second = ledger.check_in(project_key="atlas", objective="build", output_paths=["a"], owner="b", session_id="2")
            self.assertEqual(second["state"], "reuse_completed")
            self.assertEqual(second["work"]["result"]["artifact"], "a.zip")

    def test_different_output_scope_can_run_in_parallel(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = WorkLedger(Path(tmp))
            left = ledger.check_in(project_key="atlas", objective="build", output_paths=["left"], owner="a", session_id="1")
            right = ledger.check_in(project_key="atlas", objective="build", output_paths=["right"], owner="b", session_id="2")
            self.assertEqual(left["state"], "claimed")
            self.assertEqual(right["state"], "claimed")

    def test_stale_active_work_can_be_reclaimed(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = WorkLedger(Path(tmp), stale_after_seconds=10)
            ledger.check_in(project_key="atlas", objective="repair", output_paths=["a"], owner="old", session_id="1", now=100)
            result = ledger.check_in(project_key="atlas", objective="repair", output_paths=["a"], owner="new", session_id="2", now=111)
            self.assertEqual(result["state"], "claimed")

    def test_task_id_is_one_key_however_the_objective_is_worded(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = WorkLedger(Path(tmp))
            first = ledger.check_in(project_key="a", objective="fix upload", output_paths=["x"], owner="a", session_id="1", task_id="row-1")
            second = ledger.check_in(project_key="b", objective="upload repair", output_paths=["y"], owner="b", session_id="2", task_id="ROW-1 ")
            self.assertEqual(first["state"], "claimed")
            self.assertEqual(second["state"], "duplicate_active")

    def test_task_done_elsewhere_is_never_claimed_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = WorkLedger(Path(tmp))
            ledger.record_done("row-2", result={"commit": "abc123"}, owner="cloud")
            again = ledger.check_in(project_key="a", objective="anything", output_paths=[], owner="pc", session_id="3", task_id="row-2")
            self.assertEqual(again["state"], "reuse_completed")
            with self.assertRaises(ValueError):
                ledger.record_done("row-3", result={}, owner="cloud")


if __name__ == "__main__":
    unittest.main()
