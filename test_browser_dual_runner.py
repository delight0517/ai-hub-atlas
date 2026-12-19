import os
import time
import unittest
import tempfile
from pathlib import Path
from browser_dual_runner import DualRunner


class RunnerTests(unittest.TestCase):
    def test_initial_state(self):
        runner = DualRunner()
        self.assertFalse(runner.status()["running"])
        self.assertEqual(runner.status()["trace"]["events"], [])

    def test_rejects_changed_backend(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runner.py"
            path.write_text("raise RuntimeError('must never execute')", encoding="utf-8")
            runner = DualRunner(path)
            self.assertFalse(runner.start())
            self.assertEqual(runner.status()["error"], "ValueError")

    def test_runtime_provenance(self):
        status = DualRunner().status()
        self.assertEqual(status["runtime"], "playwright-chromium")
        self.assertFalse(status["cefsharp_verified"])

    @unittest.skipUnless(os.environ.get("ATLAS_DUAL_BROWSER_TEST") == "1", "requires Playwright Chromium")
    def test_two_isolated_peers(self):
        runner = DualRunner()
        self.assertTrue(runner.start())
        self.assertFalse(runner.start())
        deadline = time.monotonic() + 40
        while runner.status()["running"] and time.monotonic() < deadline:
            time.sleep(0.1)
        if runner.status()["running"]:
            runner.stop()
            self.fail("Browser run timed out")
        status = runner.status()
        self.assertIsNone(status["error"])
        for peer in ("host", "guest"):
            counts = status["trace"]["peers"][peer]["counts"]
            self.assertEqual(counts["send"], 80)
            self.assertEqual(counts["receive"], 80)
            self.assertGreater(counts["frame"], 0)
            self.assertNotIn("js_error", counts)
            self.assertEqual(counts["stop"], 1)


if __name__ == "__main__":
    unittest.main()
