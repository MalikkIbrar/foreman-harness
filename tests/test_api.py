import os

from fastapi.testclient import TestClient

from harness import server


def client():
    server.S.clear()
    return TestClient(server.app)


def test_panel_contract_and_goal_flow(monkeypatch, site):
    monkeypatch.setenv("HARNESS_AGENTS", "0")
    with client() as c:
        g = c.post("/api/goals", json={"goal": "audit", "target": site}).json()
        assert len(g["tasks"]) == 5 and g["tasks"][-1]["after"] == ["seo", "links", "qa"]
        s = c.get("/api/panel/status").json()
        assert {"workers", "jobs", "events", "activity", "goals"} <= set(s)
        assert {"id", "title", "state", "worker_id", "claimed_at", "attempts", "result_summary", "error"} <= set(s["jobs"][0])
        assert len(s["jobs"]) == 5 and all(j["state"] == "waiting" for j in s["jobs"])
        assert s["goals"][0]["total"] == 5


def test_skills_endpoint_and_demo_site(monkeypatch):
    monkeypatch.setenv("HARNESS_AGENTS", "0")
    with client() as c:
        sk = c.get("/api/skills").json()
        assert {k["name"] for k in sk["catalog"]} >= {"seo-audit", "browser-qa", "report-writer"}
        assert "Brightside" in c.get("/site/index.html").text


def test_stream_emits_status(monkeypatch):
    monkeypatch.setenv("HARNESS_AGENTS", "0")
    import json
    with client() as c, c.stream("GET", "/api/panel/stream") as r:
        line = next(l for l in r.iter_lines() if l.startswith("data:"))
        assert "workers" in json.loads(line[5:])
