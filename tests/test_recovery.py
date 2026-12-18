"""The 24/7 promise with REAL agent processes: kill -9 and freeze agents mid-goal; the goal still completes untouched."""
import pytest

from harness.manager import goal_progress, plan_goal
from harness.supervisor import SubprocessLauncher, Supervisor
from tests.conftest import wait_for

pytestmark = pytest.mark.slow

NO_BROWSER_PLAN = [  # the inspector needs a Chromium binary; recovery logic doesn't - keep CI light
    {"key": "crawl", "role": "scout", "title": "Crawl", "task": "crawl the whole website breadth-first and scrape every page", "after": []},
    {"key": "seo", "role": "analyst", "title": "SEO", "task": "on-page SEO audit of the crawled pages", "after": ["crawl"]},
    {"key": "links", "role": "analyst", "title": "Links", "task": "check every link found on the site for broken links", "after": ["crawl"]},
    {"key": "report", "role": "writer", "title": "Report", "task": "write the final client report", "after": ["seo", "links"]},
]


@pytest.fixture
def fleet(queue, monkeypatch):
    q, act = queue
    monkeypatch.setattr("harness.manager.llm_plan", lambda *a, **k: NO_BROWSER_PLAN)
    monkeypatch.setattr("harness.manager.OFFLINE_WEBSITE_PLAN", NO_BROWSER_PLAN)
    launcher = SubprocessLauncher(q.db_path)
    sup = Supervisor(q, launcher, dead_after_s=2.0, restart_delay_s=0.5, interval_s=0.3)
    for wid, role in [("scout-1", "scout"), ("analyst-1", "analyst"), ("analyst-2", "analyst"), ("writer-1", "writer")]:
        launcher.spawn(wid, role)
    yield q, act, launcher, sup
    for w in q.list_workers():
        launcher.kill(w["pid"])
    for p in launcher.procs.values():
        p.kill()


def goal_state(q):
    return goal_progress(q)[0]["state"]


def test_killed_agent_mid_goal_goal_still_completes(fleet, site):
    q, act, launcher, sup = fleet
    plan_goal(q, act, "audit", site)
    wait_for(lambda: any(w["state"] == "working" for w in q.list_workers()), 20)
    victim = next(w for w in q.list_workers() if w["state"] == "working")
    launcher.kill(victim["pid"])                                       # kill -9 a busy agent
    wait_for(lambda: goal_state(q) == "done", 90, tick=sup.check_once)
    kinds = [e["kind"] for e in q.snapshot(200)["events"]]
    assert "worker_stopped" in kinds and "worker_restarted" in kinds and "job_requeued" in kinds
    assert "Executive" not in (act.recent(1) or [{"summary": ""}])[0]["summary"]      # offline mode: no LLM text invented


def test_frozen_agent_is_detected_as_stuck_and_replaced(fleet, site):
    q, act, launcher, sup = fleet
    plan = plan_goal(q, act, "audit", site)
    scout_job = plan["tasks"][0]["job_id"]
    import json
    with q._tx() as c:                                                 # make the first attempt of the crawl freeze
        p = json.loads(c.execute("SELECT payload FROM jobs WHERE id=?", (scout_job,)).fetchone()[0])
        p["chaos"] = "hang"
        c.execute("UPDATE jobs SET payload=? WHERE id=?", (json.dumps(p), scout_job))
    wait_for(lambda: goal_state(q) == "done", 120, tick=sup.check_once)
    assert "worker_stuck" in [e["kind"] for e in q.snapshot(200)["events"]]
    assert q.get_job(scout_job)["attempts"] == 1
