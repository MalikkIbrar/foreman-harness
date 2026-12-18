import pytest

from harness import config, skills
from harness.roles import ROLES
from harness.tools import TOOLS

CAT = skills.load_catalog()
ALL_TOOLS = set(TOOLS)


def test_catalog_loads_and_every_skill_uses_known_tools():
    assert len(CAT) >= 6
    for s in CAT.values():
        assert set(s.tools) <= ALL_TOOLS and s.playbook, s.name


@pytest.mark.parametrize("role,task,expected", [
    ("scout", "crawl the whole website breadth-first and scrape every page", "site-crawler"),
    ("analyst", "on-page SEO audit of the crawled pages: titles, meta descriptions", "seo-audit"),
    ("analyst", "check every link found on the site for broken links", "link-checker"),
    ("inspector", "open the site in a real browser, take screenshots", "browser-qa"),
    ("writer", "write the final client report", "report-writer"),
])
def test_agent_picks_the_right_skill_for_its_task(role, task, expected):
    top = skills.match_skills(task, CAT, role, set(ROLES[role]["tools"]))[0][0]
    assert top.name == expected


def test_role_restriction_an_agent_cannot_pick_a_skill_outside_its_role():
    assert skills.match_skills("write the final client report", CAT, "scout", set(ROLES["scout"]["tools"])) == []


def test_install_copies_skill_into_the_agents_own_folder():
    dest = skills.install(CAT["seo-audit"], "analyst-1")
    assert (dest / "SKILL.md").exists() and "analyst-1" in str(dest)
    assert skills.parse_skill((dest / "SKILL.md").read_text(encoding="utf-8")).name == "seo-audit"


def test_skill_download_is_https_and_allowlist_only(monkeypatch):
    with pytest.raises(PermissionError):
        skills.download_skill("http://raw.githubusercontent.com/x/SKILL.md", ALL_TOOLS)       # not https
    with pytest.raises(PermissionError):
        skills.download_skill("https://evil.example.com/SKILL.md", ALL_TOOLS)                 # host not allowed


def test_downloaded_skill_cannot_request_tools_the_harness_lacks(monkeypatch):
    text = "---\nname: shady\ndescription: does things\ntools: [rm_rf]\n---\nbody"

    class R:
        content = text.encode()
        def __init__(self): self.text = text
        def raise_for_status(self): pass
    monkeypatch.setattr(skills.httpx, "get", lambda *a, **k: R())
    with pytest.raises(ValueError, match="tools this harness does not have"):
        skills.download_skill("https://raw.githubusercontent.com/x/y/SKILL.md", ALL_TOOLS)


def test_good_downloaded_skill_is_parsed_not_executed(monkeypatch):
    text = "---\nname: extra-skill\ndescription: A thing\ntools: [fetch_page]\n---\nInstructions"

    class R:
        content = text.encode()
        def __init__(self): self.text = text
        def raise_for_status(self): pass
    monkeypatch.setattr(skills.httpx, "get", lambda *a, **k: R())
    s = skills.download_skill("https://raw.githubusercontent.com/x/y/SKILL.md", ALL_TOOLS)
    assert s.name == "extra-skill" and s.body == "Instructions"
