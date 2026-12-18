"""The Manager: turns a goal into a dependency graph of tasks and hands them to the queue. Workers claim them by themselves.

Planning uses an LLM when a key is configured (DeepSeek / Anthropic); otherwise a deterministic offline planner. Either way the
plan is validated: only known roles, dependencies must point backwards, so a bad plan can never deadlock the queue.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from typing import Optional

from harness import config
from harness.activity import Activity
from harness.job_queue import JobQueue
from harness.llm import get_llm
from harness.roles import ROLES

OFFLINE_WEBSITE_PLAN = [
    {"key": "crawl",  "role": "scout",     "title": "Crawl and scrape the whole site",          "task": "crawl the whole website breadth-first and scrape every page to map the site", "after": []},
    {"key": "seo",    "role": "analyst",   "title": "On-page SEO audit",                         "task": "on-page SEO audit of the crawled pages: titles, meta descriptions, headings, images, thin content", "after": ["crawl"]},
    {"key": "links",  "role": "analyst",   "title": "Check every link",                          "task": "check every link found on the site for broken links and slow responses", "after": ["crawl"]},
    {"key": "qa",     "role": "inspector", "title": "Browse the site in a real browser",         "task": "open the site in a real browser, take screenshots, scroll, click navigation and capture console errors", "after": []},
    {"key": "report", "role": "writer",    "title": "Write the client report",                   "task": "write the final client report from the crawl, SEO audit, link check and browser QA results", "after": ["seo", "links", "qa"]},
]


def validate_plan(plan: list[dict]) -> list[dict]:
    keys: set[str] = set()
    for t in plan:
        if t["role"] not in ROLES:
            raise ValueError(f"unknown role {t['role']}")
        if any(a not in keys for a in t.get("after", [])):
            raise ValueError(f"task {t['key']} depends on a task that does not come before it")
        keys.add(t["key"])
    return plan


def llm_plan(goal: str, target: str) -> Optional[list[dict]]:
    llm = get_llm()
    if not llm:
        return None
    try:
        data = llm.json("You are the manager of a team of AI agents. Roles: " + "; ".join(f"{k} ({v['title']})" for k, v in ROLES.items())
                        + '. Plan the goal as 3-7 tasks. JSON: {"tasks":[{"key":"short","role":"...","title":"...","task":"one sentence",'
                          '"after":["keys of tasks that must finish first"]}]}. The last task should be done by the writer.',
                        f"Goal: {goal}\nTarget: {target}")
        return validate_plan(data["tasks"])
    except Exception:  # noqa: BLE001 - any LLM/plan problem falls back to the safe offline plan
        return None


def plan_goal(queue: JobQueue, activity: Activity, goal: str, target: str) -> dict:
    goal_id = uuid.uuid4().hex[:8]
    plan = llm_plan(goal, target) or OFFLINE_WEBSITE_PLAN
    planner = (get_llm().name if get_llm() and plan is not OFFLINE_WEBSITE_PLAN else "offline planner")
    ids: dict[str, str] = {}
    for t in plan:
        ids[t["key"]] = queue.enqueue(
            t["title"], kind=t["role"],
            payload={"goal_id": goal_id, "target": target, "task": t["task"], "depends_on": [ids[a] for a in t.get("after", [])], "key": t["key"]})
    with queue._tx() as c:
        c.execute("INSERT INTO goals(id,text,target,plan,created_at,state) VALUES (?,?,?,?,?, 'running')",
                  (goal_id, goal, target, json.dumps([{**t, "job_id": ids[t["key"]]} for t in plan]), time.time()))
    activity.log("manager", "thought", f"Goal: “{goal}” → {len(plan)} tasks for {len({t['role'] for t in plan})} roles ({planner})", detail=[t["title"] for t in plan])
    queue.log_event("goal_planned", f"Manager planned goal '{goal}' into {len(plan)} tasks", job_id=None)
    return {"goal_id": goal_id, "tasks": [{"job_id": ids[t["key"]], **t} for t in plan]}


def goal_progress(queue: JobQueue) -> list[dict]:
    out = []
    with queue._conn() as c:
        for g in c.execute("SELECT * FROM goals ORDER BY created_at DESC LIMIT 10"):
            plan = json.loads(g["plan"])
            states = {r["id"]: r["state"] for r in c.execute(f"SELECT id,state FROM jobs WHERE id IN ({','.join('?' * len(plan))})", [t["job_id"] for t in plan])} if plan else {}
            done = sum(1 for s in states.values() if s == "done")
            state = "failed" if "failed" in states.values() else "done" if done == len(plan) else "running"
            report = (config.goals_dir() / g["id"] / "report.md")
            out.append({"id": g["id"], "text": g["text"], "target": g["target"], "state": state, "done": done, "total": len(plan),
                        "tasks": [{**t, "state": states.get(t["job_id"], "waiting")} for t in plan], "has_report": report.exists()})
    return out
