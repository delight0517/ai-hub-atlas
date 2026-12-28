import sys
import unittest
from supervise import supervise, run_child


class SuperviseTests(unittest.TestCase):
    def go(self, codes, gap=0):
        self.now, self.starts, self.waits, self.said = 0, [], [], []
        def run(command, env):
            self.starts.append(env.get("ATLAS_NO_BROWSER"))
            self.now += gap
            return codes.pop(0)
        return supervise(run=run, command=["x"], clock=lambda: self.now,
                         sleep=self.waits.append, say=self.said.append)

    def test_restarts_after_a_crash_without_opening_a_new_tab(self):
        self.assertEqual(self.go([1, 0]), 0)
        self.assertEqual(self.starts, [None, "1"])
        self.assertEqual(self.waits, [2])

    def test_gives_up_on_a_crash_loop(self):
        self.assertEqual(self.go([1] * 20), 1)
        self.assertEqual(len(self.starts), 6)
        self.assertEqual(self.waits, [2, 4, 8, 16, 32])

    def test_rare_crashes_keep_restarting(self):
        self.assertEqual(self.go([1] * 12 + [0], gap=700), 0)

    def test_real_process_exit_code(self):
        self.assertEqual(run_child([sys.executable, "-c", "raise SystemExit(3)"], None), 3)


if __name__ == "__main__":
    unittest.main()
