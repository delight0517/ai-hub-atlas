import json
from pathlib import Path
import tempfile
import unittest
from drawing_runner import PROFILE, command, read_settings, save_settings


class DrawingRunnerTest(unittest.TestCase):
    def test_drawing_only_override(self):
        cmd = command("task", "codex", PROFILE)
        self.assertEqual(cmd[cmd.index("--model") + 1], "gpt-6.3-astra")
        self.assertIn('model_reasoning_effort="low"', cmd)
        self.assertIn("exec", cmd)
        default = command("task", "codex", {"model": "default", "effort": "default"})
        self.assertNotIn("--model", default)
        with self.assertRaises(ValueError):
            command("task", "codex", {"model": "gpt-6.3-astra", "effort": "medium"})

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "drawing.json"
            self.assertEqual(read_settings(path), PROFILE)
            save_settings(PROFILE, path)
            self.assertEqual(read_settings(path), PROFILE)
            with self.assertRaises(ValueError):
                save_settings({"model": "other", "effort": "high"}, path)
            self.assertEqual(json.loads(path.read_text()), PROFILE)
