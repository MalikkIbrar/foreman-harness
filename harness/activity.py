"""Live activity stream: every thought, tool call, skill install and frame an agent produces, from real execution."""
from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Optional

from harness.job_queue import JobQueue

DDL = """
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, agent_id TEXT NOT NULL, job_id TEXT,
    type TEXT NOT NULL,            -- thought | tool | skill | frame | result | error
    tool TEXT, summary TEXT NOT NULL, detail TEXT, duration_ms INTEGER, frame TEXT
);
CREATE TABLE IF NOT EXISTS agent_skills (agent_id TEXT NOT NULL, skill TEXT NOT NULL, source TEXT NOT NULL, installed_at REAL NOT NULL, uses INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(agent_id, skill));
CREATE TABLE IF NOT EXISTS goals (id TEXT PRIMARY KEY, text TEXT NOT NULL, target TEXT, plan TEXT, created_at REAL NOT NULL, state TEXT NOT NULL DEFAULT 'planning');
"""


class Activity:
    def __init__(self, queue: JobQueue):
        self.q = queue
        with self.q._conn() as c:
            c.executescript(DDL)

    def log(self, agent_id: str, type_: str, summary: str, *, job_id: Optional[str] = None, tool: Optional[str] = None,
            detail: Any = None, duration_ms: Optional[int] = None, frame: Optional[str] = None) -> int:
        with self.q._tx() as c:
            cur = c.execute("INSERT INTO activity(ts,agent_id,job_id,type,tool,summary,detail,duration_ms,frame) VALUES (?,?,?,?,?,?,?,?,?)",
                            (time.time(), agent_id, job_id, type_, tool, summary,
                             json.dumps(detail, default=str)[:4000] if detail is not None else None, duration_ms, frame))
            return cur.lastrowid

    def recent(self, n: int = 80, agent_id: Optional[str] = None, after: int = 0) -> list[dict]:
        sql, args = "SELECT * FROM activity WHERE id>?", [after]
        if agent_id:
            sql, args = sql + " AND agent_id=?", args + [agent_id]
        with self.q._conn() as c:
            rows = [dict(r) for r in c.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, n))][::-1]
        return rows

    def latest_frames(self) -> dict[str, dict]:
        with self.q._conn() as c:
            rows = c.execute("SELECT a.* FROM activity a JOIN (SELECT agent_id, MAX(id) mid FROM activity WHERE frame IS NOT NULL GROUP BY agent_id) m "
                             "ON a.id=m.mid").fetchall()
        return {r["agent_id"]: {"frame": r["frame"], "ts": r["ts"], "summary": r["summary"]} for r in rows}

    # skills
    def record_skill(self, agent_id: str, skill: str, source: str) -> bool:
        with self.q._tx() as c:
            cur = c.execute("INSERT OR IGNORE INTO agent_skills(agent_id,skill,source,installed_at) VALUES (?,?,?,?)",
                            (agent_id, skill, source, time.time()))
            return cur.rowcount == 1

    def use_skill(self, agent_id: str, skill: str) -> None:
        with self.q._tx() as c:
            c.execute("UPDATE agent_skills SET uses=uses+1 WHERE agent_id=? AND skill=?", (agent_id, skill))

    def agent_skills(self) -> dict[str, list[dict]]:
        with self.q._conn() as c:
            out: dict[str, list[dict]] = {}
            for r in c.execute("SELECT * FROM agent_skills ORDER BY installed_at"):
                out.setdefault(r["agent_id"], []).append({"skill": r["skill"], "source": r["source"], "uses": r["uses"]})
            return out

    def tool_counts(self) -> dict[str, int]:
        with self.q._conn() as c:
            return {r["agent_id"]: r["n"] for r in c.execute("SELECT agent_id, COUNT(*) n FROM activity WHERE type='tool' GROUP BY agent_id")}
