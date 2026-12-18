"""Skills = SKILL.md files (YAML front-matter + instructions), the same open format other agent harnesses use.

An agent *chooses and installs its own skills*: it searches the catalog for the task at hand, copies the matching
SKILL.md into its private skills folder and records it (visible on the dashboard). Skills are TEXT plus a declared
tool allow-list and an optional offline playbook - downloaded skills never execute code.
"""
from __future__ import annotations

import math
import re
import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpx
import yaml

from harness import config

MAX_SKILL_BYTES = 40_000


@dataclass
class Skill:
    name: str
    description: str
    tools: list[str]
    body: str
    playbook: list[dict] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)
    path: Optional[Path] = None


def parse_skill(text: str, path: Optional[Path] = None) -> Skill:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not m:
        raise ValueError("SKILL.md needs YAML front-matter between --- lines")
    meta = yaml.safe_load(m.group(1)) or {}
    for key in ("name", "description"):
        if not meta.get(key):
            raise ValueError(f"SKILL.md front-matter is missing '{key}'")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", str(meta["name"])):
        raise ValueError("skill name must be lowercase letters, digits and dashes")
    return Skill(name=meta["name"], description=str(meta["description"]), tools=list(meta.get("tools") or []),
                 body=m.group(2).strip(), playbook=list(meta.get("playbook") or []), roles=list(meta.get("roles") or []), path=path)


def load_catalog(directory: Optional[Path] = None) -> dict[str, Skill]:
    out: dict[str, Skill] = {}
    for f in sorted((directory or config.catalog_dir()).glob("*/SKILL.md")):
        sk = parse_skill(f.read_text(encoding="utf-8"), f)
        out[sk.name] = sk
    return out


STOP = set("a an the and or of to in on for is are was be it this that with at by from as every all each any then than into over under".split())


def _tok(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1]


def match_skills(task: str, catalog: dict[str, Skill], role: str, known_tools: set[str], k: int = 2) -> list[tuple[Skill, float]]:
    """Rank catalog skills for a task (TF-IDF over name+description), restricted to the agent's role and the tools that exist."""
    cands = [s for s in catalog.values() if (not s.roles or role in s.roles) and set(s.tools) <= known_tools]
    if not cands:
        return []
    docs = [Counter(_tok(f"{s.name} {s.name} {s.description}")) for s in cands]
    df = Counter(w for d in docs for w in d)
    q = set(_tok(task))
    scored = []
    for s, d in zip(cands, docs):
        score = sum(math.log(1 + len(cands) / df[w]) * (1 + math.log(d[w])) for w in q if w in d)
        scored.append((s, score))
    return [(s, sc) for s, sc in sorted(scored, key=lambda x: x[1], reverse=True)[:k] if sc > 0]


def install(skill: Skill, agent_id: str) -> Path:
    """Copy a skill into the agent's private skills folder."""
    dest = config.agents_dir() / agent_id / "skills" / skill.name
    dest.mkdir(parents=True, exist_ok=True)
    if skill.path and skill.path.exists():
        shutil.copy2(skill.path, dest / "SKILL.md")
    else:
        (dest / "SKILL.md").write_text(render(skill), encoding="utf-8")
    return dest


def render(skill: Skill) -> str:
    meta = {"name": skill.name, "description": skill.description, "tools": skill.tools, "roles": skill.roles, "playbook": skill.playbook}
    return f"---\n{yaml.safe_dump(meta, sort_keys=False)}---\n{skill.body}\n"


def download_skill(url: str, known_tools: set[str]) -> Skill:
    """Fetch a SKILL.md from an allow-listed HTTPS host. Text only: parsed and validated, never executed."""
    u = urlparse(url)
    if u.scheme != "https" or (u.hostname or "").lower() not in config.skill_hosts():
        raise PermissionError(f"skill downloads are limited to https hosts {sorted(config.skill_hosts())} (got {url})")
    r = httpx.get(url, timeout=15, follow_redirects=False)
    r.raise_for_status()
    if len(r.content) > MAX_SKILL_BYTES:
        raise ValueError("skill file too large")
    skill = parse_skill(r.text)
    unknown = set(skill.tools) - known_tools
    if unknown:
        raise ValueError(f"skill asks for tools this harness does not have: {sorted(unknown)}")
    return skill
