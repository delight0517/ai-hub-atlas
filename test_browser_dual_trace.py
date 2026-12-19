import unittest
from browser_dual_trace import DualTrace

class TraceTests(unittest.TestCase):
    def test_stalled_frame_with_receive(self):
        trace = DualTrace()
        trace.record("guest", "frame", 114)
        trace.record("guest", "receive", 115)
        trace.record("host", "frame", 115)
        snap = trace.snapshot()
        self.assertEqual(snap["peers"]["guest"]["counts"], {"frame": 1, "receive": 1})
        self.assertEqual([e["seq"] for e in snap["events"]], [1, 2, 3])

    def test_bounds_and_no_payload(self):
        trace = DualTrace(2)
        with self.assertRaises(ValueError):
            trace.record("guest", "js_error", "secret")
        for n in range(3):
            trace.record("host", "send", n)
        self.assertEqual(trace.snapshot()["first_seq"], 2)

if __name__ == "__main__":
    unittest.main()
