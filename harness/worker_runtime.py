"""An agent process: claims jobs of its role by itself, beats a heartbeat from its own thread.

    python -m harness.worker_runtime --id scout-1 --db workspace/harness.db
"""
from __future__ import annotations

import argparse
import os
import threading
import time
import traceback

from harness import config
from harness.activity import Activity
from harness.agent_runner import run_task
from harness.errors import classify_exception
from harness.job_queue import JobQueue
from harness.roles import role_of

HEARTBEAT_S = float(os.environ.get("HARNESS_HEARTBEAT_S", 1))
POLL_S = float(os.environ.get("HARNESS_POLL_S", 0.5))
STEP_PAUSE_S = float(os.environ.get("HARNESS_STEP_PAUSE_S", 0.4))   # small pause between tool steps so the dashboard is watchable


class LeaseLost(Exception):
    pass


def run_worker(agent_id: str, db: str, max_jobs: int | None = None) -> None:
    q, role = JobQueue(db), role_of(agent_id)
    act = Activity(q)
    q.register_worker(agent_id, role, os.getpid())
    cur: dict = {"job": None, "lost": threading.Event()}
    stop = threading.Event()

    def beat() -> None:
        while not stop.is_set():
            try:
                job = cur["job"]
                if not q.heartbeat(agent_id, job["id"] if job else None) and job:
                    cur["lost"].set()
            except Exception:  # noqa: BLE001
                pass
            stop.wait(HEARTBEAT_S)

    threading.Thread(target=beat, daemon=True).start()
    done = 0
    try:
        while max_jobs is None or done < max_jobs:
            w = q.get_worker(agent_id) or {}
            if w.get("state") == "rate_limited" and (w.get("rate_limit_reset_at") or 0) > time.time():
                time.sleep(POLL_S)
                continue
            job = q.claim(agent_id, [role])
            if not job:
                time.sleep(POLL_S)
                continue
            cur["job"], cur["lost"] = job, threading.Event()

            def progress(action: str, expected_s: float = 0) -> None:
                if cur["lost"].is_set():
                    raise LeaseLost()
                if not q.heartbeat(agent_id, job["id"], progress=True, action=action, expected_completion=(time.time() + expected_s) if expected_s else 0):
                    raise LeaseLost()
                time.sleep(STEP_PAUSE_S)

            try:
                summary = run_task(job, agent_id, act, progress)
                q.complete(agent_id, job["id"], summary)
                done += 1
            except LeaseLost:
                act.log(agent_id, "error", "lost the lease on its task - abandoning it", job_id=job["id"])
            except Exception as exc:  # noqa: BLE001 - report, never crash the agent process
                rl = classify_exception(exc)
                act.log(agent_id, "error", f"{type(exc).__name__}: {str(exc)[:200]}", job_id=job["id"])
                if rl:
                    q.release_rate_limited(agent_id, job["id"], rl.reset_at, str(rl)[:200])
                else:
                    q.release_failed(agent_id, job["id"], f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=2)}")
            finally:
                cur["job"] = None
                q.heartbeat(agent_id, None, expected_completion=0)
    finally:
        stop.set()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--db", default=config.db_path())
    a = ap.parse_args()
    run_worker(a.id, a.db)
