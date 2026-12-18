"""The team. Each role = one kind of job it will claim, a persona for the dashboard, and the tools it may use."""
ROLES = {
    "scout":     {"name": "Scout", "title": "Web scraper",     "color": "#38bdf8", "tools": ["fetch_page", "crawl"]},
    "analyst":   {"name": "Atlas", "title": "SEO analyst",     "color": "#a78bfa", "tools": ["seo_audit", "check_links"]},
    "inspector": {"name": "Lens",  "title": "Browser QA",      "color": "#34d399", "tools": ["browse"]},
    "writer":    {"name": "Quill", "title": "Report writer",   "color": "#fbbf24", "tools": ["write_report"]},
}
FLEET = ["scout-1", "analyst-1", "analyst-2", "inspector-1", "writer-1"]


def role_of(agent_id: str) -> str:
    return agent_id.rsplit("-", 1)[0]
