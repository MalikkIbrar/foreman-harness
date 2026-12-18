"""One agent working one task: pick skills from the catalog, install them, run their playbooks with real tools.

Reasoning: with an LLM key the *manager* plans and the writer adds an executive summary; the per-step playbooks come from the skills
themselves (SKILL.md), so the work is reproducible. Every thought, skill download and tool call is logged to the live activity stream.
"""
from __future__ import annotations

import time
from typing import Callable

from harness import config
from harness.activity import Activity
from harness.llm import get_llm
from harness.roles import ROLES, role_of
from harness.skills import install, load_catalog, match_skills
from harness.tools import TOOLS, ToolContext


def run_task(job: dict, agent_id: str, activity: Activity, progress: Callable[[str, float], None]) -> str:
    role, payload = role_of(agent_id), job["payload"]
    task, target = payload["task"], payload["target"]
    ctx = ToolContext(agent_id, job["id"], config.goals_dir() / payload["goal_id"], target, activity)
    persona = ROLES[role]
    activity.log(agent_id, "thought", f"{persona['name']} picked up “{job['title']}” - {task}", job_id=job["id"])
    progress("reading task", 0)

    # 1. choose + download skills for THIS task (only ones within the role's tools)
    catalog = load_catalog()
    allowed = set(persona["tools"])
    matches = match_skills(task, catalog, role, allowed)
    if not matches:
        raise RuntimeError(f"no skill in the catalog fits this task for role {role}")
    chosen = [m for m in matches if m[1] >= matches[0][1] * 0.6][:1]   # best match (ties allowed to add a second via later tasks)
    for skill, score in chosen:
        if activity.record_skill(agent_id, skill.name, "catalog"):
            install(skill, agent_id)
            activity.log(agent_id, "skill", f"Downloaded skill “{skill.name}” from the catalog (match {score:.1f}) → {skill.description[:90]}…", job_id=job["id"], detail={"tools": skill.tools})
        else:
            activity.log(agent_id, "skill", f"Already has skill “{skill.name}” - reusing it", job_id=job["id"])
        activity.use_skill(agent_id, skill.name)

    # 2. execute the skill's playbook with real tools
    last = ""
    for skill, _ in chosen:
        for step in skill.playbook:
            args = {k: (v.format(target=target) if isinstance(v, str) else v) for k, v in (step.get("args") or {}).items()}
            if step["tool"] not in allowed or step["tool"] not in TOOLS:
                raise PermissionError(f"{agent_id} may not use tool {step['tool']}")
            activity.log(agent_id, "thought", step.get("thought", f"Using {step['tool']}"), job_id=job["id"])
            progress(f"{step['tool']}", 20 if step["tool"] == "browse" else 0)
            if payload.get("chaos") == "hang" and job["attempts"] == 0:
                activity.log(agent_id, "error", "(chaos) this agent is about to freeze", job_id=job["id"])
                time.sleep(100_000)
            result = TOOLS[step["tool"]](ctx, **args)
            progress(f"{step['tool']} done", 0)
            last = _summ(step["tool"], result)
    if role == "writer":
        _executive_summary(ctx, activity, agent_id, job["id"])
    activity.log(agent_id, "result", f"Finished “{job['title']}” - {last}", job_id=job["id"])
    return last


def _summ(tool: str, r: dict) -> str:
    if tool == "crawl":
        return f"{r['count']} pages scraped"
    if tool == "seo_audit":
        return f"SEO score {r['average_score']}/100, {len(r['top_fixes'])} top fixes"
    if tool == "check_links":
        return f"{len(r['broken'])} broken of {r['checked']} links"
    if tool == "browse":
        return f"HTTP {r['status']} in {r['load_ms']} ms, {len(r['frames'])} screenshots, {len(r['console_errors'])} console errors"
    if tool == "write_report":
        return f"report written ({r['words']} words)"
    return "done"


def _executive_summary(ctx: ToolContext, activity: Activity, agent_id: str, job_id: str) -> None:
    llm = get_llm()
    if not llm:
        return
    try:
        md = (ctx.goal_dir / "report.md").read_text(encoding="utf-8")
        summary = llm.complete("You write a 3-sentence executive summary for a client. Use only the numbers in the report.", md, 250)
        (ctx.goal_dir / "report.md").write_text(md.replace("## Scorecard", f"## Executive summary\n{summary.strip()}\n\n## Scorecard", 1), encoding="utf-8")
        activity.log(agent_id, "thought", f"Added an executive summary written by {llm.name}", job_id=job_id)
    except Exception as e:  # noqa: BLE001 - the report stands without the summary
        activity.log(agent_id, "error", f"LLM summary skipped: {e}", job_id=job_id)
