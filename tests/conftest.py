import functools
import http.server
import os
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_DATA", str(tmp_path / "ws"))
    monkeypatch.delenv("HARNESS_DB", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    for k, v in {"HARNESS_HEARTBEAT_S": "0.3", "HARNESS_POLL_S": "0.2", "HARNESS_STEP_PAUSE_S": "0.05", "HARNESS_STUCK_FLOOR_S": "3"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    monkeypatch.setenv("ALLOW_HOSTS", "127.0.0.1,localhost")
    return tmp_path


@pytest.fixture(scope="session")
def site():
    """The bundled demo website served on an ephemeral port (so tools can be tested against real HTTP)."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "fixtures"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/site/index.html"
    srv.shutdown()


@pytest.fixture
def queue():
    from harness import config
    from harness.activity import Activity
    from harness.job_queue import JobQueue
    q = JobQueue(config.db_path(), lease_s=30)
    return q, Activity(q)


def wait_for(pred, timeout=40.0, tick=None):
    end = time.time() + timeout
    while time.time() < end:
        if tick:
            tick()
        v = pred()
        if v:
            return v
        time.sleep(0.25)
    raise AssertionError("condition not met in %.0fs" % timeout)
