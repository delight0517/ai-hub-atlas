"""Atlas adapter for the single 3F repository diagnostic backend."""
import hashlib
from pathlib import Path
from threading import Lock
from types import ModuleType

from browser_dual_trace import DualTrace

BACKEND_SHA256 = "50a244c2b424615dc220a284c7d3ac4fe42c9dbaffff6c58353c7da271acac43"
BACKEND_ID = "3f-dual-lab/playwright-chromium/v1"


def load_backend(path):
    # Execute exactly the verified bytes. Normalize Git's Windows line endings.
    source = Path(path).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(source).hexdigest() != BACKEND_SHA256:
        raise ValueError("Diagnostic backend changed; review and update the pin")
    module = ModuleType("verified_3f_dual_lab")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)
    if module.BACKEND_ID != BACKEND_ID:
        raise ValueError("Unexpected diagnostic backend")
    return module


class DualRunner:
    def __init__(self, backend_path=None):
        self.trace = DualTrace()
        self.lock = Lock()
        self.lab = None
        self.load_error = None
        path = backend_path or (Path(__file__).resolve().parent.parent / "3F.Browser"
                                / "tools" / "dual-browser-lab" / "runner.py")
        try:
            backend = load_backend(path)
            if backend.RUNTIME_KIND != "playwright-chromium":
                raise ValueError("Unexpected runtime")
            owner = self

            class TracedLab(backend.Lab):
                def record(self, peer, kind, value=0):
                    super().record(peer, kind, value)
                    owner.trace.record(peer, kind, value)

            self.lab = TracedLab()
        except (OSError, ValueError, SyntaxError, AttributeError) as exc:
            self.load_error = type(exc).__name__

    def status(self):
        with self.lock:
            state = self.lab.snapshot() if self.lab else {}
            return dict(running=state.get("running", False),
                        error=self.load_error or state.get("error"),
                        backend=BACKEND_ID, runtime="playwright-chromium",
                        cefsharp_verified=False, trace=self.trace.snapshot())

    def start(self):
        with self.lock:
            if self.lab is None or self.lab.snapshot()["running"]:
                return False
            self.trace = DualTrace()
            return self.lab.start()

    def stop(self):
        if self.lab:
            self.lab.stop()
