"use strict";

const TOKEN = new URLSearchParams(location.search).get("t") || "";

const OFFLINE = "Couldn't reach the app. Check that the terminal window running it is still open, then reload this page.";

async function api(path, opts = {}) {
  let res;
  try {
    res = await fetch(path, { ...opts, headers: { "X-Token": TOKEN, ...(opts.headers || {}) } });
  } catch {
    throw new Error(OFFLINE);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || `Something went wrong (${res.status}).`), { status: res.status });
  return data;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// Upload limits come from /api/state and depend on the file type.
const uploadKind = (name) => (ext(name) === "zip" ? "zip" : "file");
const limitText = (bytes) => (bytes >= 1024 ** 3 ? `${bytes / 1024 ** 3} GB` : `${bytes / 1024 ** 2} MB`);
function tooLarge(file, kind) {
  const limit = appState.cfg?.upload_limits?.[kind];
  if (!limit || file.size <= limit) return "";
  return `${file.name || "That file"} is too large (${sizeText(file.size)}). The limit is ${limitText(limit)}.`;
}
async function upload(file, kind = "document") {
  const big = tooLarge(file, kind);
  if (big) throw new Error(big);
  return api(`/api/upload?kind=${kind}&name=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
}

const MAX_POLL_FAILURES = 5;

// Keep each unsaved reply available across view changes, even after the task ends.
function offerResponse(ev) {
  const id = "unsaved-" + ev.id;
  if ($(id)) return;
  const box = document.createElement("div");
  box.className = "problem";
  box.id = id;
  box.innerHTML = `<strong>Couldn't save the response for ${esc(ev.label)}.</strong>
    Copy or download the received text before quitting. It may be incomplete.
    <div class="results-actions">
      <button class="btn secondary" type="button">Download Markdown</button>
      <button class="btn secondary" type="button">Copy text</button>
      <button class="textlink" type="button">I've saved it</button>
    </div>`;
  const [save, copy, dismiss] = box.querySelectorAll("button");
  save.onclick = () => downloadText(ev.text, "omnicheck-response.md");
  copy.onclick = () => copyText(ev.text, "Response copied.");
  dismiss.onclick = () => box.remove();
  $("unsaved-responses").append(box);
  box.scrollIntoView({ block: "nearest" });
}

function poll(task, onEvent, onDone) {
  let after = 0;
  let failures = 0;
  const tick = async () => {
    try {
      const { events, done } = await api(`/api/events?task=${task}&after=${after}`);
      failures = 0;
      after += events.length;
      events.forEach((event) => event.type === "unsaved" ? offerResponse(event) : onEvent(event));
      if (done) return onDone();
    } catch (err) {
      if ([403, 404].includes(err.status)) {
        onEvent({ type: "error", message: "This task is no longer available here. Check Completed outputs before starting again." });
        return onDone();
      }
      failures++;
      if (failures === MAX_POLL_FAILURES) toast("Lost contact. Work may still be running. Reconnecting…");
    }
    setTimeout(tick, Math.min(5000, 700 * (1 + failures)));
  };
  tick();
}

async function stopTask(task, button) {
  if (!task) return;
  Object.assign(button, { disabled: true, textContent: "Stopping…" });
  try {
    await post("/api/stop", { task });
  } catch (err) {
    Object.assign(button, { disabled: false, textContent: "Stop" });
    toast(err.message);
  }
}

// Debounce estimates and ignore stale responses. A null form cancels pending estimates.
// Keep the last estimate visible while typing to avoid layout shifts.
function estimator(path, state, render) {
  let timer;
  let seq = 0;
  return (form, { keep = false } = {}) => {
    clearTimeout(timer);
    const mine = ++seq;
    if (!(keep && form && (state.plan || state.error))) {
      state.plan = null;
      state.error = "";
      render();
    }
    if (!form) return;
    timer = setTimeout(async () => {
      let plan = null, error = "";
      try {
        plan = await post(path, form);
      } catch (err) {
        error = err.message;
      }
      if (mine !== seq) return;
      state.plan = plan;
      state.error = error;
      render();
    }, 400);
  };
}

// Follow a paid task and resolve with its result or error.
async function followTask(path, body, kind, state, tick, onStarted = () => {}) {
  let task;
  try {
    ({ task } = await post(path, { ...body, keys: appState.keys }));
  } catch (err) {
    return { error: err.message };
  }
  Object.assign(state, { task, started: Date.now(), status: "" });
  onStarted();
  const timer = setInterval(tick, 1000);
  let result = null;
  let error = "";
  await new Promise((resolve) => poll(task, (ev) => {
    if (ev.type === "log") { state.status = ev.text; tick(); }
    if (ev.type === kind) result = ev.result;
    if (ev.type === "error") error = ev.message;
  }, resolve));
  clearInterval(timer);
  state.task = null;
  return { result, error };
}
