import json

import pytest

from harness import config
from harness.manager import OFFLINE_WEBSITE_PLAN, plan_goal, validate_plan
from harness.tools import ToolContext, check_host, crawl, check_links, seo_audit, write_report, fetch_page


def ctx(queue, site):
    q, act = queue
    return ToolContext("scout-1", "j1", config.goals_dir() / "g1", site, act)


def test_plan_validation_rejects_unknown_roles_and_forward_dependencies():
    with pytest.raises(ValueError):
        validate_plan([{"key": "a", "role": "wizard", "after": []}])
    with pytest.raises(ValueError):
        validate_plan([{"key": "a", "role": "scout", "after": ["b"]}, {"key": "b", "role": "writer", "after": []}])
    assert validate_plan(OFFLINE_WEBSITE_PLAN)


def test_tasks_are_claimable_only_when_their_dependencies_are_done(queue):
    q, act = queue
    plan = plan_goal(q, act, "audit the site", "http://127.0.0.1:1/site/index.html")
    by_key = {t["key"]: t["job_id"] for t in plan["tasks"]}
    for w, role in [("scout-1", "scout"), ("analyst-1", "analyst"), ("writer-1", "writer")]:
        q.register_worker(w, role, pid=1)
    assert q.claim("analyst-1", ["analyst"]) is None            # needs the crawl first
    assert q.claim("writer-1", ["writer"]) is None              # needs seo + links + qa
    assert q.claim("scout-1", ["scout"])["id"] == by_key["crawl"]
    q.complete("scout-1", by_key["crawl"], "ok")
    assert q.claim("analyst-1", ["analyst"]) is not None        # unlocked


def test_agents_cannot_leave_the_allow_list():
    with pytest.raises(PermissionError):
        check_host("https://www.example.com/")


def test_real_crawl_seo_audit_and_link_check_on_the_demo_site(queue, site):
    c = ctx(queue, site)
    pages = crawl(c, site, 12, save_as="crawl")
    assert pages["count"] >= 7
    audit = seo_audit(c, save_as="audit")
    fixes = " | ".join(f"{f['issue']} {f['url']}" for f in audit["top_fixes"])
    assert "Missing meta description" in fixes and "pricing.html" in fixes      # planted flaw found
    assert any("Duplicate title" in i["issue"] for p in audit["pages"] for i in p["issues"])
    assert any("2 H1" in i["issue"] for p in audit["pages"] for i in p["issues"])
    links = check_links(c, save_as="links")
    assert any(b["url"].endswith("old-offer.html") and b["status"] == 404 for b in links["broken"])   # planted dead link
    rep = write_report(c, "T", ["crawl", "audit", "links"])
    md = (c.goal_dir / "report.md").read_text(encoding="utf-8")
    assert f"{audit['average_score']}/100" in md and "old-offer.html" in md and rep["words"] > 50


def test_activity_log_records_what_tools_really_did(queue, site):
    q, act = queue
    fetch_page(ctx(queue, site), site)
    rows = act.recent(10)
    assert rows and rows[-1]["tool"] == "fetch_page" and "200" in rows[-1]["summary"] and rows[-1]["duration_ms"] is not None
