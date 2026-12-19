"""Bounded, payload-free diagnostics for two independent browser sessions."""
from collections import deque
from threading import Lock
from time import monotonic_ns

class DualTrace:
    kinds = frozenset({"send", "receive", "frame", "js_error", "start", "stop"})

    def __init__(self, capacity=2048):
        self._events = deque(maxlen=capacity)
        self._lock = Lock()
        self._epoch = monotonic_ns()
        self._seq = 0

    def record(self, peer, kind, value=0):
        if peer not in ("host", "guest") or kind not in self.kinds:
            raise ValueError("Invalid peer or event kind")
        if type(value) is not int or not 0 <= value <= 2**53 - 1:
            raise ValueError("Invalid numeric counter")
        with self._lock:
            self._seq += 1
            event = dict(seq=self._seq, ms=(monotonic_ns()-self._epoch)/1e6,
                         peer=peer, kind=kind, value=value)
            self._events.append(event)
            return event.copy()

    def snapshot(self):
        with self._lock:
            events = [e.copy() for e in self._events]
        peers = {p: {"counts": {}, "last_frame_ms": None} for p in ("host", "guest")}
        for e in events:
            p = peers[e["peer"]]
            p["counts"][e["kind"]] = p["counts"].get(e["kind"], 0) + 1
            if e["kind"] == "frame":
                p["last_frame_ms"] = e["ms"]
        return {"events": events, "peers": peers, "first_seq": events[0]["seq"] if events else None}
