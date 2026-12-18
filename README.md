# Foreman Harness — a manager that runs a team of AI agents, live

Foreman started as an "AI software factory" (one brain, coders/reviewers/QA, build me an app). **Harness** is what it grew into:
a general **manager → agents → skills** runtime where the work is *any* job — scraping, SEO audits, browser QA, reporting — and the
whole operation is visible on one live **mission-control dashboard**: who is doing what, what their browser sees, what they scraped,
which skills they downloaded, and whether each agent is alive, stuck or dead. No human writes a status report; the dashboard reads the machines.

![mission control](docs/demo.gif)

## What you see on the dashboard
| | |
|---|---|
| **Manager** | You type a goal; it plans a dependency graph of tasks (LLM planner when a key is set, deterministic offline planner otherwise) |
| **Agents** | Scout (scraper) · Atlas ×2 (SEO analysts) · Lens (browser QA) · Quill (writer). Live avatar, state badge, **heartbeat ECG**, current action, skills, tool-call count, pid |
| **Live browser** | The Inspector drives a **real Chromium**; every screenshot streams into a browser window as it is taken |
| **Agent consoles** | Per-agent terminal of real HTTP fetches, link checks and audits (status codes, milliseconds, KB) |
| **Job board + plan** | waiting → in progress → done / failed, with the manager's task graph above it |
| **Timeline** | Every thought, skill download and tool call, with durations |
| **Result** | The final client report, written by the Writer from the other agents' data files |
| **Skill library** | Which skills exist and which agent downloaded them |

## How it works
```mermaid
flowchart LR
  G[Goal] --> M[Manager<br/>plan = task DAG]
  M --> Q[(SQLite queue<br/>leases · attempts · depends_on)]
  Q -->|claims by itself| A1[Scout]
  Q --> A2[Atlas x2]
  Q --> A3[Lens]
  Q --> A4[Quill]
  A1 & A2 & A3 & A4 --> T[Tools: fetch · crawl · link check · SEO audit · real browser · report]
  A1 & A2 & A3 & A4 -. install .-> S[(Skill catalog<br/>SKILL.md)]
  A1 & A2 & A3 & A4 -. heartbeat .-> Q
  SUP[Supervisor] -- dead / stuck? restart · requeue --> Q
  Q & T --> P[FastAPI panel + SSE] --> D[Dashboard]
```

* **Self-claiming**: agents pull tasks of their role; a task is a lease renewed by the agent's heartbeat; a task whose dependencies are not done cannot be claimed.
* **Skills (SKILL.md)**: instructions + declared tool allow-list + an offline playbook. For each task the agent searches the catalog, **downloads the best match into its own folder**
  and uses it. Skills can also be downloaded from allow-listed HTTPS hosts — they are parsed as text, validated (only known tools) and **never executed**.
* **Supervision (the part that keeps it running unattended)**: the supervisor tells **DEAD** (process gone / no heartbeat) from **STUCK** (alive and beating but no progress, using the same activity-aware
  rules as Foreman: an expected long call, CPU use or tool progress is *not* stuck) and from **RATE-LIMITED** (model API 429 / quota → waits for the reset, burns no attempt). It restarts dead agents, kills frozen ones and returns their task to the queue
  (hand-off to another agent of the same role; 3 failures → `failed` with an alert). A worker that lost its lease is fenced out and cannot overwrite the result.
* **Safety**: agents can only reach hosts on `ALLOW_HOSTS` (default: the bundled demo site). Everything runs in a container if you use Docker.

> Honest note on "reasoning": without an API key the manager uses an offline planner and each agent follows its skill's playbook, so the **work is real** (real HTTP, real Chromium, real files) but the **decisions are scripted**.
> With `DEEPSEEK_API_KEY` or `ANTHROPIC_API_KEY` the manager plans with the LLM and the writer adds an LLM-written executive summary. Everything is plain HTTPS — no keys in code.

## Run
```bash
python -m venv .venv && .venv/Scripts/activate        # or source .venv/bin/activate
pip install -r requirements.txt && playwright install chromium
uvicorn harness.server:app --port 8300                  # http://localhost:8300
```
Docker (recommended - agents are sandboxed, non-root, no capabilities): `docker compose up --build`

Then click **Assign goal**. Try the chaos buttons while it runs: **kill -9 an agent** (it shows *stopped*, its task returns to *waiting*, the supervisor restarts it, the goal still completes) and **Freeze an agent** (alive but stuck → detected, killed, replaced).

Point it at a real site: `ALLOW_HOSTS=yourdomain.com` and give the goal a target (`POST /api/goals {"goal": "...", "target": "https://yourdomain.com"}`).
The demo target is a fictional plumbing site with planted flaws (missing meta description, duplicate titles, two H1s, a dead link, a slow page) so you can see the agents find them.

## Tests
```bash
pytest        # 21 tests: skill matching/installing/download safety, DAG claiming, real crawl+SEO+link audit, API, and real kill -9 / freeze recovery
```

## Layout
```
harness/   manager · agent_runner · skills · tools · supervisor · worker_runtime · job_queue (ported from Foreman) · activity · server
skills_catalog/   6 SKILL.md skills     fixtures/site/   the demo website     dashboard/   no-build UI
```
Inspired by the plugin-style "everything is a plugin" agent harness design (models, tools, skills as swappable parts); this project is an independent implementation.
