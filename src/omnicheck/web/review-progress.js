"use strict";

function followRun(task, plan, started) {
  const steps = plan.checks.map((c) => ({ id: c.id, label: c.label, doc: c.document, state: c.error ? "bad" : "queued", summary: c.error ? `Couldn't run: ${c.error}` : "" }));
  if (plan.consolidator) steps.push({ id: "consolidator", label: OMNI_LABEL, doc: "", state: "waiting", summary: "" });
  reviewState.run = { task, plan, steps, started, spent: 0, log: [], runDir: null, stopped: false };
  $("run-title").textContent = "Running checks";
  $("run-paper").textContent = plan.title;
  $("stat-estimate").textContent = money(plan.total_typical);
  $("stat-estimate").title = maxText(plan.total);
  $("log").textContent = "";
  $("stop").disabled = false;
  $("stop").textContent = "Stop";
  $("stop-note").textContent = STOP_NOTE;
  renderSteps();
  reviewState.run.timer = setInterval(tickRun, 1000);
}

function tickRun() {
  const r = reviewState.run;
  if (!r) return;
  $("stat-elapsed").textContent = clock(Date.now() - r.started);
  r.steps.filter((s) => s.state === "running").forEach((s) => {
    const el = document.querySelector(`[data-step="${s.id}"] .side`);
    if (el) el.textContent = clock(Date.now() - s.since);
  });
}

const STATUS_TEXT = { queued: "Waiting for a free slot", waiting: "Starts when the other checks finish", running: "Working…", skip: "Didn't run" };

function renderSteps() {
  const r = reviewState.run;
  $("steps").innerHTML = r.steps.map((s) => {
    const side = s.state === "running" ? clock(Date.now() - s.since) : s.cost != null ? money(s.cost) : "";
    return `<li class="step ${s.state}" data-step="${s.id}">
      <span class="dot" aria-hidden="true"></span>
      <div><div class="name">${esc(s.label)}</div>${s.doc ? `<div class="doc">${esc(s.doc)}</div>` : ""}
        ${STATUS_TEXT[s.state] ? `<div class="status">${STATUS_TEXT[s.state]}</div>` : ""}</div>
      <span class="side">${s.state !== "running" && s.cost != null ? '<span class="visually-hidden">Estimated cost: </span>' : ""}${side}</span>
      ${s.summary ? `<div class="summary">${esc(s.summary)}</div>` : ""}
    </li>`;
  }).join("");
  const done = r.steps.filter((s) => ["ok", "partial", "bad", "skip"].includes(s.state)).length;
  if (!r.finished) setTitle(`(${done}/${r.steps.length})`);
  $("stat-spent").textContent = money(r.spent);
  $("meter").style.width = `${Math.min(100, (100 * r.spent) / Math.max(r.plan.total_typical ?? r.plan.total, 0.01))}%`;
}

function onRunEvent(ev) {
  const r = reviewState.run;
  const step = r.steps.find((s) => String(s.id) === String(ev.id));
  if (ev.type === "log") {
    r.log.push(ev.text);
    const pre = $("log");
    const atBottom = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8;
    pre.textContent = r.log.join("\n");
    if (atBottom) pre.scrollTop = pre.scrollHeight;
    return;
  }
  if (ev.type === "started" && step) { step.state = "running"; step.since = Date.now(); }
  if (ev.type === "finished" && step) {
    step.state = !ev.ok ? "bad" : ev.incomplete ? "partial" : "ok";
    step.cost = ev.cost;
    step.summary = ev.summary;
    r.spent = ev.spent;
  }
  if (ev.type === "skipped" && step) { step.state = "skip"; step.summary = `Not written: ${ev.reason}.`; }
  if (ev.type === "folder") r.folder = ev.run_dir.split(/[\\/]/).pop();
  if (ev.type === "finished" && r.folder) refreshRun(r.folder);
  if (ev.type === "done") { r.runDir = ev.run_dir; r.spent = ev.spent; r.stopped = ev.stopped; r.status = ev.status; }
  if (ev.type === "error") { r.error = ev.message; toast(ev.message); }
  renderSteps();
}

function onRunDone() {
  const r = reviewState.run;
  clearInterval(r.timer);
  tickRun();
  r.finished = true;
  if (r.runDir) {
    setTitle(RUN_STATUS[r.status] || (r.stopped ? "Stopped" : "✓ Done"));
    const name = r.runDir.split(/[\\/]/).pop();
    if (appState.view === "run") return openRun(name, true);
    if (appState.view === "results" && resultState.run === name) {
      refreshRun(name);
      return toast(`Review ${RUN_STATUS[r.status]?.toLowerCase() || (r.stopped ? "stopped" : "finished")}.`);
    }
    return toast(`Review ${RUN_STATUS[r.status]?.toLowerCase() || (r.stopped ? "stopped" : "finished")}. Open it from Completed outputs.`);
  }
  setTitle(r.error ? "✗ Failed" : "Stopped");
  $("run-title").textContent = r.error ? "The run failed" : "The run was stopped";
  $("stop").disabled = true;
  $("stop-note").innerHTML = `${r.error ? `The run failed: ${esc(r.error)}` : "The run ended early."} <button class="textlink" id="back">Back to setup</button>`;
  $("back").onclick = () => { reviewState.run = null; setTitle(""); show("review"); renderPanel(); };
}

const STOP_NOTE = $("stop-note").textContent;
$("stop").onclick = async () => {
  if (!reviewState.run) return;
  $("stop").disabled = true;
  $("stop").textContent = "Stopping…";
  try { await post("/api/stop", { task: reviewState.run.task }); } catch (err) {
    $("stop").disabled = false;
    $("stop").textContent = "Stop";
    toast(err.message);
  }
};
