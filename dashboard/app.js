const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let snap = null, started = Date.now();
const ecg = {};            // agent id -> {samples, lastHb, canvas}
let shownFrame = "", reportFor = "", skillsKey = "";

// ── connection ───────────────────────────────────────────────────────────────────────────────
function connect() {
  const es = new EventSource("/api/panel/stream");
  es.addEventListener("status", (e) => { snap = JSON.parse(e.data); $("conn").textContent = "live"; $("conn").className = "chip on"; render(); });
  es.onerror = () => { $("conn").textContent = "reconnecting…"; $("conn").className = "chip off"; };
}

// ── helpers ──────────────────────────────────────────────────────────────────────────────────
const ago = (t) => (t ? Math.max(0, Math.round(Date.now() / 1000 - t)) + "s" : "—");
const hhmmss = (t) => new Date(t * 1000).toLocaleTimeString([], { hour12: false });
const ICON = { thought: "💭", tool: "🔧", skill: "📦", frame: "🖼️", result: "✅", error: "⚠️" };
const colorOf = (id) => snap?.workers.find((w) => w.id === id)?.color || "#f472b6";

function md(src) {
  const lines = esc(src).split("\n"), out = [];
  let list = false;
  for (const l of lines) {
    const item = l.match(/^(?:\d+\.|-)\s+(.*)/);
    if (item && !list) { out.push("<ul>"); list = true; } else if (!item && list) { out.push("</ul>"); list = false; }
    const inl = (t) => t.replace(/!\[[^\]]*\]\(([^)]+)\)/g, '<img src="$1">').replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>").replace(/_(.+?)_/g, "<i>$1</i>");
    if (item) out.push("<li>" + inl(item[1]) + "</li>");
    else if (l.startsWith("## ")) out.push("<h2>" + inl(l.slice(3)) + "</h2>");
    else if (l.startsWith("# ")) out.push("<h1>" + inl(l.slice(2)) + "</h1>");
    else if (l.trim()) out.push("<p>" + inl(l) + "</p>");
  }
  if (list) out.push("</ul>");
  return out.join("");
}

// ── render ───────────────────────────────────────────────────────────────────────────────────
function render() {
  const d = snap, alive = d.workers.filter((w) => w.state !== "stopped").length;
  const done = d.jobs.filter((j) => j.state === "done").length, calls = d.workers.reduce((a, w) => a + w.tool_calls, 0);
  $("llm").textContent = "planner: " + d.llm;
  $("kpis").innerHTML = [[alive + "/" + d.workers.length, "agents alive"], [done, "tasks done"], [calls, "tool calls"], [d.goals.filter((g) => g.state === "done").length, "goals done"]]
    .map(([v, l]) => `<div class="kpi"><b>${v}</b><span>${l}</span></div>`).join("");
  $("agents-n").textContent = `(${alive} alive)`;

  // manager + plan
  const g = d.goals[0];
  $("mgr-state").textContent = g ? `${g.state === "done" ? "goal complete" : "running"} — ${g.done}/${g.total} tasks done` : "idle — give me a goal";
  $("plan").innerHTML = g ? g.tasks.map((t, i) => `${i ? '<span class="arrow">›</span>' : ""}<span class="node ${t.state}" title="${esc(t.task)}">${esc(t.title)} <small>· ${esc(t.role)}</small></span>`).join("")
    : '<span class="muted">The manager will split your goal into tasks for the right agents. They claim the work themselves.</span>';

  renderAgents(d); renderBrowser(d); renderConsoles(d); renderBoard(d); renderTimeline(d); renderReport(d); renderSkills();
}

function renderAgents(d) {
  const host = $("agents");
  d.workers.forEach((w) => {
    let el = host.querySelector(`[data-id="${w.id}"]`);
    if (!el) {
      el = document.createElement("div");
      el.className = "agent glass"; el.dataset.id = w.id; el.setAttribute("data-testid", "agent-" + w.id);
      el.innerHTML = `<div class="row"><div class="avatar" style="background:${w.color};--c:${w.color}">${w.name[0]}</div><div><div class="nm">${esc(w.name)} <span class="muted">· ${esc(w.id)}</span></div><div class="ti">${esc(w.title)}</div></div><span class="badge"></span></div>
        <canvas class="ecg" width="600" height="68"></canvas><div class="action"></div><div class="meta"><span class="hb"></span><span class="tc"></span></div><div class="skillchips"></div>`;
      host.appendChild(el);
      ecg[w.id] = { samples: new Array(120).fill(0), lastHb: 0, canvas: el.querySelector("canvas"), state: w.state, color: w.color };
    }
    const av = el.querySelector(".avatar"); av.className = "avatar " + w.state;
    const b = el.querySelector(".badge"); b.className = "badge " + w.state; b.textContent = w.state.replace("_", " "); b.setAttribute("data-testid", "state-" + w.id);
    const job = d.jobs.find((j) => j.id === w.current_job_id);
    el.querySelector(".action").textContent = w.state === "stopped" ? "☠ process gone — supervisor recovering…" : job ? `▸ ${job.title}${w.action ? " · " + w.action : ""}` : "waiting for work…";
    el.querySelector(".hb").textContent = "♥ " + ago(w.last_heartbeat) + " ago · pid " + (w.pid || "—");
    el.querySelector(".tc").textContent = w.tool_calls + " tool calls";
    el.querySelector(".skillchips").innerHTML = w.skills.map((s) => `<span class="sk" title="from ${esc(s.source)}">📦 ${esc(s.skill)} ×${s.uses}</span>`).join("");
    const e = ecg[w.id]; e.state = w.state;
    if (w.last_heartbeat && w.last_heartbeat !== e.lastHb) { if (e.lastHb) e.samples.push(0.15, 0.95, -0.55, 0.2, 0); e.lastHb = w.last_heartbeat; }
  });
}

function renderBrowser(d) {
  const frames = d.workers.filter((w) => w.frame).sort((a, b) => b.frame.ts - a.frame.ts);
  if (!frames.length) return;
  const f = frames[0], img = $("shot");
  if (f.frame.frame !== shownFrame) {
    shownFrame = f.frame.frame; img.hidden = false; $("shot-ph").hidden = true;
    img.src = "/frames/" + f.frame.frame; img.style.animation = "none"; void img.offsetWidth; img.style.animation = "";
    $("urlbox").textContent = (f.frame.summary.split(": ").slice(1).join(": ")) || "about:blank";
    $("browser-agent").textContent = "● " + f.name + " is browsing";
  }
}

function renderConsoles(d) {
  const ws = d.workers.filter((w) => w.role !== "inspector");
  const host = $("consoles");
  ws.forEach((w) => {
    let el = host.querySelector(`[data-id="${w.id}"]`);
    if (!el) { el = document.createElement("div"); el.className = "console"; el.dataset.id = w.id; el.innerHTML = `<div class="h"><span>${esc(w.name)} · ${esc(w.id)}</span><span class="st"></span></div><pre></pre>`; host.appendChild(el); }
    el.querySelector(".st").textContent = w.state;
    const lines = d.activity.filter((a) => a.agent_id === w.id).slice(-8);
    el.querySelector("pre").innerHTML = lines.map((a) => `<span class="${a.type === "error" ? "e" : a.type === "skill" ? "s" : "t"}">${a.type === "tool" ? "$" : a.type === "skill" ? "pkg" : a.type === "error" ? "err" : ">"}</span> ${esc(a.summary.slice(0, 110))}`).join("\n") || "<span class='muted'>idle</span>";
  });
}

function renderBoard(d) {
  const cols = [["waiting", "Waiting"], ["in_progress", "In progress"], ["done", "Done"], ["failed", "Failed"]];
  $("board").innerHTML = cols.map(([k, label]) => {
    const js = d.jobs.filter((j) => j.state === k);
    return `<div class="bcol" data-testid="col-${k}"><h4>${label}<span>${js.length}</span></h4>${js.map((j) => `<div class="job" style="--c:${d.workers.find((w) => w.id === j.worker_id)?.color || "#475569"}" data-testid="job-${j.id}">${esc(j.title)}<small>${esc(j.worker_id || j.role || "")}${j.attempts ? " · retry " + j.attempts : ""}</small></div>`).join("")}</div>`;
  }).join("");
}

function renderTimeline(d) {
  $("timeline").innerHTML = d.activity.slice(-40).reverse().map((a) => `<li><span class="ic">${ICON[a.type] || "•"}</span><div><span class="who" style="color:${a.agent_id === "manager" ? "#f472b6" : colorOf(a.agent_id)}">${esc(a.agent_id)}</span>${esc(a.summary)}${a.duration_ms ? ` <span class="muted">(${a.duration_ms} ms)</span>` : ""}<time>${hhmmss(a.ts)}</time></div></li>`).join("");
}

async function renderReport(d) {
  const sel = $("goal-pick"), withReport = d.goals.filter((g) => g.has_report);
  const key = withReport.map((g) => g.id).join();
  if (sel.dataset.k !== key) { sel.innerHTML = withReport.map((g) => `<option value="${g.id}">${esc(g.text.slice(0, 50))}</option>`).join(""); sel.dataset.k = key; }
  const g = withReport.find((x) => x.id === sel.value) || withReport[0];
  if (g && g.state === "done" && reportFor !== g.id) {
    reportFor = g.id;
    $("report").className = "md"; $("report").innerHTML = md(await (await fetch(`/api/goals/${g.id}/report`)).text());
  }
}
$("goal-pick").onchange = () => { reportFor = ""; render(); };

async function renderSkills() {
  const installed = snap.workers.map((w) => w.skills.map((s) => s.skill).join()).join("|");
  if (skillsKey === installed) return;
  skillsKey = installed;
  const s = await (await fetch("/api/skills")).json();
  $("skills").innerHTML = s.catalog.map((k) => {
    const who = Object.entries(s.installed).filter(([, v]) => v.some((x) => x.skill === k.name)).map(([a]) => a);
    return `<div class="skill"><div><b>📦 ${esc(k.name)}</b><span>${esc(k.description.slice(0, 120))}…</span></div><div class="by">${who.length ? "installed by<br>" + who.join(", ") : "available"}</div></div>`;
  }).join("");
}

// ── ECG animation ────────────────────────────────────────────────────────────────────────────
function drawEcg() {
  Object.values(ecg).forEach((e) => {
    const ctx = e.canvas.getContext("2d"), W = e.canvas.width, H = e.canvas.height;
    e.samples.push(0); if (e.samples.length > 120) e.samples.splice(0, e.samples.length - 120);
    ctx.clearRect(0, 0, W, H);
    const col = { stopped: "#f87171", stuck: "#fbbf24", rate_limited: "#38bdf8" }[e.state] || "#34d399";
    ctx.strokeStyle = col; ctx.lineWidth = 2.2; ctx.shadowColor = col; ctx.shadowBlur = 8; ctx.beginPath();
    e.samples.forEach((v, i) => { const x = (i / 119) * W, y = H / 2 - (e.state === "stopped" ? 0 : v) * (H / 2 - 6); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
    ctx.stroke();
  });
  setTimeout(() => requestAnimationFrame(drawEcg), 70);
}

// ── actions ──────────────────────────────────────────────────────────────────────────────────
$("goal-form").onsubmit = async (e) => { e.preventDefault(); reportFor = ""; await fetch("/api/goals", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ goal: $("goal").value }) }); };
const post = (u) => fetch(u, { method: "POST" }).then(async (r) => { if (!r.ok) alert((await r.json()).detail); });
$("btn-kill").onclick = () => post("/api/demo/kill-worker");
$("btn-freeze").onclick = () => post("/api/demo/freeze?role=scout");
setInterval(() => snap && renderAgentsAges(), 1000);
function renderAgentsAges() { snap.workers.forEach((w) => { const el = $("agents").querySelector(`[data-id="${w.id}"] .hb`); if (el) el.textContent = "♥ " + ago(w.last_heartbeat) + " ago · pid " + (w.pid || "—"); }); }
connect(); drawEcg();
