"""Run server.py and start it again when it dies. Gives up after repeated crashes."""
import os
import signal
import socket
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG = HERE / ".atlas-work" / "supervise.log"
MAX_RESTARTS = 5    # more restarts than this
WINDOW = 600        # within this many seconds stops the loop


def log(text):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + text
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def port_busy(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def run_child(command, env):
    child = subprocess.Popen(command, cwd=HERE, env=env)
    try:
        return child.wait()
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=10)


def supervise(run=run_child, command=None, clock=time.monotonic, sleep=time.sleep, say=log):
    """Return 0 after a clean stop, 1 after giving up."""
    command = command or [sys.executable, str(HERE / "server.py")]
    env = dict(os.environ)
    crashes = deque()
    while True:
        code = run(command, env)
        if code in (0, -signal.SIGINT, 0xC000013A):  # last one: Ctrl+C on Windows
            say("서버를 정상 종료함")
            return 0
        now = clock()
        crashes.append(now)
        while crashes[0] <= now - WINDOW:
            crashes.popleft()
        if len(crashes) > MAX_RESTARTS:
            say("서버가 %d분 안에 %d번 꺼져 자동 재시작을 멈춤 (종료 코드 %s). 직접 확인 필요"
                % (WINDOW // 60, len(crashes), code))
            return 1
        wait = 2 ** len(crashes)
        say("서버가 꺼짐 (종료 코드 %s). %d초 뒤 다시 시작 (%d/%d)" % (code, wait, len(crashes), MAX_RESTARTS))
        sleep(wait)
        env["ATLAS_NO_BROWSER"] = "1"  # do not open another tab on every restart


def main():
    from server import PORT
    if port_busy(PORT):
        log("포트 %d 를 이미 쓰는 서버가 있어 시작하지 않음" % PORT)
        return 1
    try:
        return supervise()
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
