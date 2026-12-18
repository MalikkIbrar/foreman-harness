"""FastAPI: the Panel contract (status + SSE) extended with agents, skills, live activity and browser frames; plus the demo target site.

    uvicorn harness.server:app --port 8300
"""
from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from harness import config
from harness.activity import Activity
from harness.job_queue import JobQueue
from harness.llm import get_llm
from harness.manager import goal_progress, plan_goal
from harness.roles import FLEET, ROLES, role_of
from harness.skills import load_catalog
from harness.supervisor import SubprocessLauncher, Supervisor
from harness.tools import TOOLS

ROOT = config.ROOT
S: dict = {}
DEAD_AFTER_S = float(config.env("HARNESS_DEAD_AFTER_S", "6"))


def _q() -> JobQueue:
    if "q" not in S:
        S["q"] = JobQueue(config.db_path(), lease_s=float(config.env("HARNESS_LEASE_S", "60")))
        S["act"] = Activity(S["q"])
    return S["q"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    q = _q()
    launcher = SubprocessLauncher(q.db_path)
    sup = Supervisor(q, launcher, dead_after_s=DEAD_AFTER_S, restart_delay_s=float(config.env("HARNESS_RESTART_DELAY_S", "4")), interval_s=1.0)
    S.update(launcher=launcher, sup=sup)
    n = int(config.env("HARNESS_AGENTS", str(len(FLEET))))
    for wid in FLEET[:n]:
        launcher.spawn(wid, role_of(wid))
    sup.start()
    yield
    sup.stop()
    for p in launcher.procs.values():
        p.terminate()


app = FastAPI(title="Foreman Harness", version="1.0.0", lifespan=lifespan)


class Goal(BaseModel):
    goal: str = "Audit this website and give me a client-ready report"
    target: str | None = None


@app.post("/api/goals")
def create_goal(g: Goal, request: Request) -> dict:
    target = g.target or f"http://127.0.0.1:{request.url.port or 80}/site/index.html"   # 127.0.0.1: skips slow IPv6 "localhost" lookups
    return plan_goal(_q(), S["act"], g.goal, target)


@app.get("/api/goals")
def goals() -> list[dict]:
    return goal_progress(_q())


@app.get("/api/goals/{goal_id}/report", response_class=PlainTextResponse)
def goal_report(goal_id: str) -> str:
    p = config.goals_dir() / goal_id / "report.md"
    if not p.exists():
        raise HTTPException(404, "report not written yet")
    return p.read_text(encoding="utf-8")


@app.get("/api/skills")
def skills() -> dict:
    cat = load_catalog()
    return {"catalog": [{"name": s.name, "description": s.description, "tools": s.tools, "roles": s.roles} for s in cat.values()],
            "installed": S["act"].agent_skills(), "tools": sorted(TOOLS)}


@app.get("/api/activity")
def activity(after: int = 0, agent: str | None = None, n: int = 100) -> list[dict]:
    _q()
    return S["act"].recent(n, agent, after)


# ── Panel contract + extras ──────────────────────────────────────────────────────────────────────
def snapshot() -> dict:
    q, act = _q(), S["act"]
    base = q.snapshot(50, dead_after_s=DEAD_AFTER_S)
    skills, tools, frames = act.agent_skills(), act.tool_counts(), act.latest_frames()
    raw = {w["id"]: w for w in q.list_workers()}
    for w in base["workers"]:
        r, role = raw[w["id"]], role_of(w["id"])
        w.update(role=role, name=f"{ROLES[role]['name']}", title=ROLES[role]["title"], color=ROLES[role]["color"], skills=skills.get(w["id"], []),
                 tool_calls=tools.get(w["id"], 0), action=r["current_action"], pid=r["pid"], frame=frames.get(w["id"]))
    jobs_by_id = {j["id"]: j for j in base["jobs"]}
    with q._conn() as c:
        for row in c.execute("SELECT id, kind, payload, checkpoint FROM jobs"):
            if row["id"] in jobs_by_id:
                p = json.loads(row["payload"])
                jobs_by_id[row["id"]].update(role=row["kind"], goal_id=p.get("goal_id"), depends_on=p.get("depends_on", []), key=p.get("key"))
    base.update(activity=act.recent(70), goals=goal_progress(q), llm=(get_llm().name if get_llm() else "offline planner (no API key)"),
                allowed_hosts=sorted(config.allowed_hosts()), server_time=time.time())
    return base


def _version() -> str:
    q = _q()
    with q._conn() as c:
        a = c.execute("SELECT COALESCE(MAX(id),0) FROM activity").fetchone()[0]
    return f"{q.version()}|{a}|" + ",".join(f"{w['state']}" for w in q.list_workers())


@app.get("/api/panel/status")
def panel_status() -> dict:
    return snapshot()


@app.get("/api/panel/stream")
async def panel_stream(request: Request) -> StreamingResponse:
    async def gen():
        last, sent = None, 0.0
        loop = asyncio.get_event_loop()
        while not await request.is_disconnected():
            v = await asyncio.to_thread(_version)
            now = loop.time()
            if v != last or now - sent > 1.0:   # 1 s beat keeps heartbeat ages and the ECG live
                last, sent = v, now
                yield f"event: status\ndata: {json.dumps(await asyncio.to_thread(snapshot), default=str)}\n\n"
            await asyncio.sleep(0.4)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ── chaos controls (demo) ────────────────────────────────────────────────────────────────────────
@app.post("/api/demo/kill-worker")
def kill_worker(worker_id: str | None = None) -> dict:
    q = _q()
    ws = [w for w in q.list_workers() if w["state"] != "stopped" and (not worker_id or w["id"] == worker_id)]
    if not ws:
        raise HTTPException(404, "no live worker")
    victim = next((w for w in ws if w["state"] == "working"), ws[0])
    S["launcher"].kill(victim["pid"])
    return {"killed": victim["id"], "pid": victim["pid"]}


@app.post("/api/demo/freeze")
def freeze(role: str = "scout") -> dict:
    """Mark the next waiting task of a role so its worker freezes on the first attempt (alive but no progress)."""
    q = _q()
    with q._tx() as c:
        row = c.execute("SELECT id, payload FROM jobs WHERE state='waiting' AND kind=? ORDER BY created_at LIMIT 1", (role,)).fetchone()
        if not row:
            raise HTTPException(404, f"no waiting {role} task - create a goal first")
        p = json.loads(row["payload"])
        p["chaos"] = "hang"
        c.execute("UPDATE jobs SET payload=? WHERE id=?", (json.dumps(p), row["id"]))
    return {"job": row["id"]}


# ── demo target site + frames + dashboard ────────────────────────────────────────────────────────
@app.get("/site/slow.html")
async def slow() -> FileResponse:
    await asyncio.sleep(1.3)   # a deliberately slow page for the crawler / link checker to flag
    return FileResponse(ROOT / "fixtures" / "site" / "blog.html")


app.mount("/site", StaticFiles(directory=str(ROOT / "fixtures" / "site")), name="site")
app.mount("/frames", StaticFiles(directory=str(config.frames_dir())), name="frames")
app.mount("/", StaticFiles(directory=str(ROOT / "dashboard"), html=True), name="dashboard")
