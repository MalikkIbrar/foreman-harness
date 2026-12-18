"""The tool belt. Every tool does real work (HTTP, a real browser, file output) and logs what it did to the live activity stream.

Tools only reach hosts on ALLOW_HOSTS (default: the bundled demo site) - an agent cannot wander the internet by accident.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urldefrag, urljoin, urlparse

import httpx

from harness import config
from harness.activity import Activity


@dataclass
class ToolContext:
    agent_id: str
    job_id: str
    goal_dir: Path
    target: str
    activity: Activity
    scratch: dict = field(default_factory=dict)

    def save(self, name: str, data: Any) -> Path:
        self.goal_dir.mkdir(parents=True, exist_ok=True)
        p = self.goal_dir / f"{name}.json"
        p.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
        return p

    def load(self, name: str) -> Any:
        p = self.goal_dir / f"{name}.json"
        if not p.exists():
            raise FileNotFoundError(f"'{name}' has not been produced yet (another agent must finish first)")
        return json.loads(p.read_text(encoding="utf-8"))


def check_host(url: str) -> None:
    host = (urlparse(url).hostname or "").lower()
    if host not in config.allowed_hosts():
        raise PermissionError(f"host '{host}' is not on the allow-list {sorted(config.allowed_hosts())} (set ALLOW_HOSTS to change)")


# ── HTML extraction (stdlib only) ────────────────────────────────────────────────────────────────
class _Extract(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title, self.meta, self.h1, self.h2, self.links, self.images, self.text = "", "", [], [], [], [], []
        self._tag: Optional[str] = None
        self._skip = 0
        self._buf = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        if tag in ("title", "h1", "h2"):
            self._tag, self._buf = tag, ""
        if tag == "meta" and (a.get("name") or "").lower() == "description":
            self.meta = (a.get("content") or "").strip()
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag == "img":
            self.images.append({"src": a.get("src", ""), "alt": (a.get("alt") or "").strip()})

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        if tag == self._tag:
            txt = re.sub(r"\s+", " ", self._buf).strip()
            if tag == "title":
                self.title = txt
            elif tag == "h1":
                self.h1.append(txt)
            elif tag == "h2":
                self.h2.append(txt)
            self._tag = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._tag:
            self._buf += data
        self.text.append(data)


def parse_html(url: str, html: str) -> dict:
    p = _Extract()
    p.feed(html)
    text = re.sub(r"\s+", " ", " ".join(p.text)).strip()
    links = []
    for href in p.links:
        absu = urldefrag(urljoin(url, href))[0]
        if absu.startswith("http"):
            links.append(absu)
    return {"url": url, "title": p.title, "meta_description": p.meta, "h1": p.h1, "h2": p.h2, "links": sorted(set(links)),
            "images": p.images, "word_count": len(text.split()), "text_sample": text[:240]}


# ── tools ────────────────────────────────────────────────────────────────────────────────────────
def fetch_page(ctx: ToolContext, url: str) -> dict:
    check_host(url)
    t0 = time.time()
    r = httpx.get(url, timeout=15, follow_redirects=True, headers={"User-Agent": "foreman-harness/1.0"})
    ms = int((time.time() - t0) * 1000)
    page = parse_html(str(r.url), r.text) if "html" in r.headers.get("content-type", "") else {"url": str(r.url)}
    page.update(status=r.status_code, load_ms=ms, bytes=len(r.content))
    ctx.activity.log(ctx.agent_id, "tool", f"GET {url} → {r.status_code} · {ms} ms · {len(r.content) / 1024:.1f} KB", job_id=ctx.job_id, tool="fetch_page",
                     detail={"title": page.get("title"), "links": len(page.get("links", [])), "words": page.get("word_count")}, duration_ms=ms)
    return page


def crawl(ctx: ToolContext, url: str, max_pages: int = 12, save_as: Optional[str] = None) -> dict:
    check_host(url)
    host, queue, seen, pages = urlparse(url).netloc, [url], set(), []
    while queue and len(pages) < int(max_pages):
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        try:
            page = fetch_page(ctx, u)
        except Exception as e:  # noqa: BLE001 - a dead page is data, not a crash
            pages.append({"url": u, "status": 0, "error": str(e)})
            ctx.activity.log(ctx.agent_id, "error", f"{u} failed: {e}", job_id=ctx.job_id, tool="crawl")
            continue
        pages.append(page)
        queue += [l for l in page.get("links", []) if urlparse(l).netloc == host and l not in seen and not re.search(r"\.(png|jpg|css|js|pdf)$", l)]
    out = {"start": url, "pages": pages, "count": len(pages)}
    ctx.activity.log(ctx.agent_id, "result", f"Crawled {len(pages)} pages on {host}", job_id=ctx.job_id, tool="crawl")
    if save_as:
        ctx.save(save_as, out)
    return out


def check_links(ctx: ToolContext, source: str = "crawl", save_as: Optional[str] = None) -> dict:
    pages = ctx.load(source)["pages"]
    links = sorted({l for p in pages for l in p.get("links", []) if urlparse(l).hostname in config.allowed_hosts()})
    results = []
    for l in links:
        t0 = time.time()
        try:
            r = httpx.get(l, timeout=10, follow_redirects=False)
            status = r.status_code
        except Exception:  # noqa: BLE001
            status = 0
        ms = int((time.time() - t0) * 1000)
        results.append({"url": l, "status": status, "ms": ms})
        ctx.activity.log(ctx.agent_id, "tool", f"{'✔' if 200 <= status < 400 else '✘'} {status} {l} ({ms} ms)", job_id=ctx.job_id, tool="check_links", duration_ms=ms)
    broken = [r for r in results if r["status"] >= 400 or r["status"] == 0]
    out = {"checked": len(results), "broken": broken, "results": results}
    ctx.activity.log(ctx.agent_id, "result", f"{len(broken)} broken of {len(results)} links", job_id=ctx.job_id, tool="check_links")
    if save_as:
        ctx.save(save_as, out)
    return out


def seo_audit(ctx: ToolContext, source: str = "crawl", save_as: Optional[str] = None) -> dict:
    pages = [p for p in ctx.load(source)["pages"] if p.get("status") == 200 and "title" in p]
    titles: dict[str, list] = {}
    audited = []
    for p in pages:
        issues = []
        t, m = p["title"], p["meta_description"]
        if not t:
            issues.append(("high", "Missing <title>"))
        elif not 15 <= len(t) <= 60:
            issues.append(("medium", f"Title length {len(t)} (aim for 15-60)"))
        if not m:
            issues.append(("high", "Missing meta description"))
        elif not 50 <= len(m) <= 160:
            issues.append(("low", f"Meta description length {len(m)} (aim for 50-160)"))
        if len(p["h1"]) != 1:
            issues.append(("high" if not p["h1"] else "medium", f"{len(p['h1'])} H1 tags (should be exactly 1)"))
        noalt = [i for i in p["images"] if not i["alt"]]
        if noalt:
            issues.append(("medium", f"{len(noalt)} image(s) without alt text"))
        if p["word_count"] < 150:
            issues.append(("medium", f"Thin content: {p['word_count']} words"))
        titles.setdefault(t, []).append(p["url"])
        score = max(0, 100 - sum({"high": 20, "medium": 10, "low": 4}[s] for s, _ in issues))
        audited.append({"url": p["url"], "score": score, "issues": [{"severity": s, "issue": i} for s, i in issues]})
        ctx.activity.log(ctx.agent_id, "tool", f"Audited {p['url']} → score {score}, {len(issues)} issue(s)", job_id=ctx.job_id, tool="seo_audit")
    dupes = {t: u for t, u in titles.items() if t and len(u) > 1}
    for a in audited:
        for t, urls in dupes.items():
            if a["url"] in urls:
                a["issues"].append({"severity": "medium", "issue": f"Duplicate title shared with {len(urls) - 1} other page(s)"})
    avg = round(sum(a["score"] for a in audited) / len(audited)) if audited else 0
    fixes = sorted(({"url": a["url"], **i} for a in audited for i in a["issues"]), key=lambda f: {"high": 0, "medium": 1, "low": 2}[f["severity"]])
    out = {"average_score": avg, "pages": audited, "top_fixes": fixes[:10], "duplicate_titles": dupes}
    ctx.activity.log(ctx.agent_id, "result", f"SEO score {avg}/100 across {len(audited)} pages, {len(fixes)} issues", job_id=ctx.job_id, tool="seo_audit")
    if save_as:
        ctx.save(save_as, out)
    return out


def browse(ctx: ToolContext, url: str, steps: Optional[list] = None, save_as: Optional[str] = None) -> dict:
    """Drive a REAL Chromium. Each screenshot is stored and streamed to the dashboard as this agent's live screen."""
    check_host(url)
    from playwright.sync_api import sync_playwright  # imported lazily: only the inspector needs a browser

    steps = steps or ["screenshot"]
    frames, console_errors, status = [], [], None
    with sync_playwright() as pw:
        kw = {"executable_path": config.chromium_path()} if config.chromium_path() else {}
        browser = pw.chromium.launch(headless=True, **kw)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        t0 = time.time()
        resp = page.goto(url, wait_until="load", timeout=20000)
        status, load_ms = (resp.status if resp else None), int((time.time() - t0) * 1000)
        ctx.activity.log(ctx.agent_id, "tool", f"Opened {url} → {status} in {load_ms} ms", job_id=ctx.job_id, tool="browse", duration_ms=load_ms)

        def shot(label: str) -> None:
            name = f"{ctx.agent_id}-{int(time.time() * 1000)}.png"
            page.screenshot(path=str(config.frames_dir() / name))
            frames.append(name)
            ctx.activity.log(ctx.agent_id, "frame", f"{label}: {page.url}", job_id=ctx.job_id, tool="browse", frame=name, detail={"url": page.url, "title": page.title()})

        for step in steps:
            if step == "screenshot":
                shot("screenshot")
            elif step == "scroll":
                page.mouse.wheel(0, 650)
                page.wait_for_timeout(400)
                ctx.activity.log(ctx.agent_id, "tool", "Scrolled down 650px", job_id=ctx.job_id, tool="browse")
            elif step == "click_nav":
                link = page.locator("nav a").first
                if link.count():
                    label = link.inner_text().strip()
                    link.click()
                    page.wait_for_load_state("load")
                    ctx.activity.log(ctx.agent_id, "tool", f"Clicked nav link “{label}”", job_id=ctx.job_id, tool="browse")
        title = page.title()
        browser.close()
    out = {"url": url, "status": status, "load_ms": load_ms, "title": title, "console_errors": console_errors, "frames": frames}
    ctx.activity.log(ctx.agent_id, "result", f"Browser QA: {status}, {load_ms} ms, {len(console_errors)} console error(s), {len(frames)} screenshots", job_id=ctx.job_id, tool="browse")
    if save_as:
        ctx.save(save_as, out)
    return out


def write_report(ctx: ToolContext, title: str = "Report", sources: Optional[list] = None, save_as: str = "report") -> dict:
    data = {}
    for s in sources or []:
        try:
            data[s] = ctx.load(s)
        except FileNotFoundError:
            pass
    crawl_d, audit, links, qa = data.get("crawl"), data.get("audit"), data.get("links"), data.get("qa")
    lines = [f"# {title}", f"_Target: {ctx.target} · generated by agents, no human wrote this_", ""]
    if audit:
        lines += ["## Scorecard", f"- **Average SEO score:** {audit['average_score']}/100 across {len(audit['pages'])} pages"]
    if crawl_d:
        slow = [p for p in crawl_d["pages"] if p.get("load_ms", 0) > 800]
        lines += [f"- **Pages crawled:** {crawl_d['count']} ({len([p for p in crawl_d['pages'] if p.get('status') != 200])} not OK)",
                  f"- **Slow responses (>800 ms):** {len(slow)}"]
    if links:
        lines += [f"- **Broken links:** {len(links['broken'])} of {links['checked']} checked"]
    if qa:
        lines += [f"- **Browser QA:** HTTP {qa['status']}, loaded in {qa['load_ms']} ms, {len(qa['console_errors'])} console error(s)"]
    if audit and audit["top_fixes"]:
        lines += ["", "## Top fixes (highest impact first)"]
        lines += [f"{i}. **{f['severity'].upper()}** – {f['issue']} · `{f['url']}`" for i, f in enumerate(audit["top_fixes"], 1)]
    if links and links["broken"]:
        lines += ["", "## Broken links"] + [f"- `{b['url']}` → {b['status'] or 'no response'}" for b in links["broken"]]
    if qa and qa["console_errors"]:
        lines += ["", "## Browser console errors"] + [f"- {e}" for e in qa["console_errors"][:10]]
    if qa and qa["frames"]:
        lines += ["", "## Screens captured by the Inspector agent"] + [f"![screen](/frames/{f})" for f in qa["frames"][:3]]
    md = "\n".join(lines) + "\n"
    ctx.goal_dir.mkdir(parents=True, exist_ok=True)
    (ctx.goal_dir / f"{save_as}.md").write_text(md, encoding="utf-8")
    ctx.activity.log(ctx.agent_id, "result", f"Wrote {save_as}.md ({len(md.split())} words)", job_id=ctx.job_id, tool="write_report")
    return {"path": f"{save_as}.md", "words": len(md.split())}


TOOLS: dict[str, Callable[..., Any]] = {
    "fetch_page": fetch_page, "crawl": crawl, "check_links": check_links, "seo_audit": seo_audit, "browse": browse, "write_report": write_report,
}
