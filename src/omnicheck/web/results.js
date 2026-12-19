"use strict";

// Match file responses to the latest selection so Save targets the displayed document.
const resultState = {
  retry: {},
  run: null,
  path: null,
  text: "",
  mode: "read",
  dirty: false,
  previewTimer: null,
  pendingTasks: 0,
  loadSeq: 0,
  loading: false,
  readonly: false,
};

const RUN_STATUS = { partial: "Partially completed", running: "Still running", stopped: "Stopped", failed: "Failed", interrupted: "Interrupted" };
const ENDED_TITLES = { failed: "The review failed", partial: "Some feedback is available", stopped: "The run was stopped" };
const endedTitle = (...statuses) => ENDED_TITLES[statuses.find((s) => ENDED_TITLES[s])] || "Your feedback is ready";

async function openRun(name, fresh = false) {
  if (!(await leaveEditor())) return;
  resultState.run = name;
  resultState.loadSeq++;
  if (!fresh) setTitle("");
  show("results", fresh ? "review" : "outputs", routeTo("results", name));
  $("results-back").hidden = fresh;
  $("results-title").textContent = fresh ? endedTitle(reviewState.run?.status) : "";
  $("results-kind").textContent = "";
  $("again").hidden = !fresh;
  $("zip").href = `/api/runs/${encodeURIComponent(name)}/zip?t=${encodeURIComponent(TOKEN)}`;
  $("outline-group").hidden = true;
  $("doc").innerHTML = '<div class="busy"><div class="spinner"></div></div>';
  let data;
  try {
    data = await api(`/api/runs/${encodeURIComponent(name)}/files`);
  } catch (err) {
    if (resultState.run === name) $("doc").innerHTML = `<p class="empty">${esc(err.message)}</p>`;
    return;
  }
  if (resultState.run !== name || (fresh && !reviewState.run)) return;  // selection changed during loading
  resultState.path = null;
  showRunFiles(data, fresh);
}

// The reader shows the report. Individual files remain in the run folder.
function showRunFiles(data, fresh) {
  const ok = data.reviews || 0;
  const took = fresh && reviewState.run ? ` · ${clock(Date.now() - reviewState.run.started)}` : "";
  $("results-title").textContent = fresh ? endedTitle(data.status, reviewState.run?.status) : data.title;
  $("results-kind").textContent = data.check || "OmniReport";
  const unfinished = data.unfinished.length ? ` · ${data.status === "running" ? "Still running" : "Didn't finish"}: ${data.unfinished.join(", ")}` : "";
  const status = !fresh && RUN_STATUS[data.status] ? `${RUN_STATUS[data.status]} · ` : "";
  $("results-paper").textContent = `${fresh ? `${data.title} · ` : status}${plural(ok, "check")} saved${took}${unfinished}`;
  $("results-cost").textContent = data.example ? `This example reviews a fictitious paper. It cost about ${money(data.spent)} to run.`
    : data.uncertain ? "Cost uncertain after an interruption. Check provider billing before paying for another request."
    : `Approximate cost: ${money(data.spent)}. Check your provider's billing page for actual charges.`;
  const recovery = $("results-recovery");
  recovery.hidden = data.status !== "interrupted";
  recovery.textContent = (data.attempts ? `The app recorded ${plural(data.attempts, "request attempt")}. ` : "")
    + "Before rerunning, open Download → All files (ZIP) and check the responses folder for complete or partial replies.";
  resultState.readonly = Boolean(data.example);  // the bundled example is read-only
  syncEditButton();
  if (resultState.retry.run !== resultState.run) resultState.retry = { run: resultState.run, state: "idle" };
  resultState.retry.offered = data.retry;
  renderRetry();
  if (resultState.path) return;
  if (data.report) return openFile(data.report.path);
  // Clear actions and counts when there is no document.
  resultState.text = "";
  $("doc").innerHTML = `<p class="empty">${data.status === "running" ? "The report appears here when the run finishes."
    : ok ? "This run has no report. Its reviews are in Download → All files (ZIP)."
    : data.status === "interrupted" ? "The run stopped before a report was saved."
    : `No reviews were written.${data.error ? ` ${esc(data.error)}` : ""}`}</p>`;
  showMustFix();
  updateTaskProgress();
  updateMathToggle();
}

// Refresh the header and report while the run is open.
async function refreshRun(name) {
  if (appState.view !== "results" || resultState.run !== name || resultState.mode === "edit") return;
  let data;
  try { data = await api(`/api/runs/${encodeURIComponent(name)}/files`); } catch { return; }
  if (appState.view === "results" && resultState.run === name && resultState.mode !== "edit") showRunFiles(data, false);
}

// Retry consolidation with the saved reviews.
function renderRetry() {
  const box = $("retry-box");
  const t = resultState.retry;
  box.hidden = !t.offered && t.state !== "running" && t.state !== "starting" && !t.error;
  if (box.hidden) return;
  const error = t.error ? `<p class="problem">${esc(t.error)}</p>` : "";
  if (t.state === "starting" || t.state === "running") {
    box.innerHTML = `<div class="busy"><div class="spinner"></div><span class="text">Running the inconsistency check. This can take several minutes.</span></div>
      <p class="fine">Keep your computer awake and its lid open until it finishes. If it sleeps, the request can fail and still be charged.</p>
      <div class="results-actions"><button class="btn secondary" id="retry-stop" ${t.task ? "" : "disabled"}>Stop</button></div>
      <p class="fine">${STOP_HELP}</p>`;
    $("retry-stop").onclick = () => stopTask(t.task, $("retry-stop"));
    return;
  }
  if (t.state === "confirm") {
    const p = t.plan;
    const allowance = p.allowance ?? p.limit;
    box.innerHTML = `<p>Retrying sends the saved material to ${esc(p.model)}. Estimated cost: about ${money(p.typical)}, high estimate ${money(p.estimate)}.</p>
      <p>The retry has a separate ${money(allowance)} stop threshold. ${p.uncertain ? "Previous spending is uncertain." : `Estimated cost so far: ${money(p.spent)}.`} The failed attempt may already have been charged.</p>
      ${p.estimate > allowance ? `<p>The high estimate is over the retry's ${money(allowance)} limit.</p>` : ""}
      ${p.note ? `<p>${esc(p.note)}</p>` : ""}
      <div class="results-actions"><button class="btn" id="retry-go" ${p.estimate > allowance ? "disabled" : ""}>Start paid retry</button>
      <button class="btn secondary" id="retry-cancel">Cancel</button></div>`;
    $("retry-go").onclick = startRetry;
    $("retry-cancel").onclick = () => { resultState.retry.state = "idle"; renderRetry(); };
    return;
  }
  box.innerHTML = error + (!t.offered ? "" : `<p>The inconsistency check didn't finish. You can run it again from the reviews already written, without paying for them again. The OmniReport is then rewritten with its findings.</p>
    <div class="results-actions"><button class="btn secondary" id="retry-check" ${t.state === "checking" ? "disabled" : ""}>${t.state === "checking" ? "Checking the cost…" : "Retry inconsistency check"}</button></div>`);
  if (t.offered) $("retry-check").onclick = checkRetry;
}

async function checkRetry() {
  const t = resultState.retry;
  Object.assign(t, { state: "checking", error: "" });
  renderRetry();
  try {
    t.plan = await post("/api/omnireport/estimate", { run: t.run });
    t.state = "confirm";
  } catch (err) {
    Object.assign(t, { state: "idle", error: err.message });
  }
  if (resultState.retry === t) renderRetry();
}

async function startRetry() {
  const t = resultState.retry;
  if (t.state !== "confirm") return;  // ignore double clicks
  t.state = "starting";
  renderRetry();
  let task;
  try {
    ({ task } = await post("/api/omnireport/retry", { run: t.run, plan: t.plan, keys: appState.keys }));
  } catch (err) {
    Object.assign(t, { state: "idle", error: err.message });
    return renderRetry();
  }
  Object.assign(t, { state: "running", task });
  if (resultState.retry === t) renderRetry();
  poll(task, (ev) => { if (ev.type === "error") t.error = ev.message; }, async () => {
    t.state = "idle";
    if (resultState.run !== t.run || appState.view !== "results") return;
    if (resultState.path === "omnireport.md" && resultState.mode !== "edit") resultState.path = null;  // reload unless the editor is open
    await refreshRun(t.run);
    renderRetry();
  });
}

const docName = () => ($("doc").querySelector("h1")?.textContent || (resultState.path || "review").split("/").pop().replace(/\.md$/, "")).trim().toLowerCase().replace(/\W+/g, "-");
wireDownload($("download-one"), () => ({
  text: shownMarkdown(),
  name: docName(),
  el: resultState.mode === "edit" ? $("editor-preview") : $("doc"),
}));
$("zip").addEventListener("click", () => ($("download-one").open = false));

function updateNavFade() {
  const nav = $("results-nav");
  nav.classList.toggle("more-above", nav.scrollTop > 4);
  nav.classList.toggle("more-below", nav.scrollTop + nav.clientHeight < nav.scrollHeight - 4);
}
$("results-nav").addEventListener("scroll", updateNavFade, { passive: true });
window.addEventListener("resize", updateNavFade);

// Build the outline from visible sections, excluding the report title.
const OMNI_SECTIONS = /^(inconsistencies|summary of individual check results$)/i;
function renderOutline() {
  const heads = [...$("doc").querySelectorAll("h1, h2")]
    .filter((h, i) => (h.tagName === "H1" ? i > 0 : OMNI_SECTIONS.test(h.textContent.trim())))
    .filter((h) => !h.hidden);  // respect the active filter
  heads.forEach((h, i) => (h.id = `section-${i}`));
  resultState.sections = heads;
  $("outline").innerHTML = heads.map((h, i) => `<li><button data-section="${i}">${esc(h.textContent)}</button></li>`).join("");
  $("outline").querySelectorAll("[data-section]").forEach((b) => (b.onclick = () => {
    heads[+b.dataset.section].scrollIntoView({ behavior: "smooth", block: "start" });
  }));
  $("outline-group").hidden = resultState.mode === "edit" || heads.length < 2;
  updateOutline();
  updateNavFade();
}

function updateOutline() {
  if (appState.view !== "results" || !resultState.sections || !resultState.sections.length) return;
  let current = 0;
  resultState.sections.forEach((h, i) => { if (h.getBoundingClientRect().top < 120) current = i; });
  const buttons = [...$("outline").querySelectorAll("[data-section]")];
  buttons.forEach((b, i) => b.setAttribute("aria-current", String(i === current)));
  const nav = $("results-nav"), b = buttons[current];
  if (b && (b.offsetTop < nav.scrollTop || b.offsetTop + b.offsetHeight > nav.scrollTop + nav.clientHeight)) {
    nav.scrollTop = b.offsetTop - nav.clientHeight / 3;
  }
}
window.addEventListener("scroll", updateOutline, { passive: true });

function scrollToReader() {
  const top = document.querySelector(".results-body").getBoundingClientRect().top + window.scrollY - 16;
  if (window.scrollY > top) window.scrollTo({ top });
}

function syncEditButton() {
  $("mode-edit").disabled = resultState.readonly || resultState.loading || resultState.pendingTasks > 0 || !resultState.path;
  $("copy-doc").disabled = !resultState.path;
  $("download-one").querySelectorAll("[data-format]").forEach((b) => (b.disabled = !resultState.path));
}

async function openFile(path) {
  const seq = ++resultState.loadSeq;
  const run = resultState.run;
  resultState.path = path;
  resultState.text = "";
  resultState.sections = [];
  resultState.loading = true;
  setMode("read");
  syncEditButton();
  scrollToReader();
  $("doc").innerHTML = '<div class="busy"><div class="spinner"></div></div>';
  try {
    const data = await api(`/api/runs/${encodeURIComponent(run)}/render?path=${encodeURIComponent(path)}`);
    if (seq !== resultState.loadSeq) return;
    resultState.text = data.text;
    $("doc").innerHTML = data.html;
    markAssets($("doc"));
    markMustFix($("doc"));
    renderMath($("doc"), true);
    wireTasks();
  } catch (err) {
    if (seq !== resultState.loadSeq) return;
    $("doc").innerHTML = `<p class="empty">${esc(err.message)}</p>`;
  }
  resultState.loading = false;
  syncEditButton();
  showMustFix();
  updateTaskProgress();
  updateMathToggle();
}

// Display the source link below a review heading as a bar.
function markAssets(root) {
  root.querySelectorAll("h1 + p").forEach((p) => {
    const only = p.children.length === 1 ? p.firstElementChild : null;
    if (only && only.matches("a, code") && only.textContent === p.textContent.trim()) p.classList.add("asset");
  });
}

function updateMathToggle() {
  syncMathToggle($("math-toggle-wrap"), $("math-toggle"), $("doc"), resultState.mode === "read");
}

wireMathToggle($("math-toggle"), $("doc"), true);
wireMathToggle(null, $("editor-preview"), false);

function setMode(mode) {
  resultState.mode = mode;
  resultState.dirty = false;
  const editing = mode === "edit";
  $("mode-read").setAttribute("aria-pressed", String(!editing));
  $("mode-edit").setAttribute("aria-pressed", String(editing));
  $("doc").hidden = editing;
  $("editor").hidden = !editing;
  $("outline-group").hidden = editing || !(resultState.sections && resultState.sections.length >= 2);
  $("save-file").hidden = !editing;
  $("cancel-edit").hidden = !editing;
  $("save-file").disabled = true;
  $("edit-status").textContent = editing ? "Markdown on the left, preview on the right" : "";
  $("edit-status").classList.remove("unsaved");
  $("copy-doc").hidden = editing;
  showMustFix();
  updateTaskProgress();
  updateMathToggle();
  if (editing) {
    $("editor-text").value = resultState.text;
    updatePreview();
    $("editor-text").focus();
  }
}

function updatePreview() {
  clearTimeout(resultState.previewTimer);
  resultState.previewTimer = setTimeout(async () => {
    try {
      if (!(await renderInto($("editor-preview"), $("editor-text").value, true))) return;
      markAssets($("editor-preview"));
      $("editor-preview").querySelectorAll("input.task").forEach((box) => (box.disabled = true));
      renderMath($("editor-preview"), false);
    } catch (err) {
      toast(err.message);
    }
  }, 250);
}

async function leaveEditor() {
  if (resultState.mode !== "edit") return true;
  if (resultState.dirty && !confirm("You have unsaved changes to this review. Discard them?")) return false;
  setMode("read");
  return true;
}

$("mode-read").onclick = async () => { if (await leaveEditor()) setMode("read"); };
$("mode-edit").onclick = () => { if (resultState.mode !== "edit") setMode("edit"); };
$("editor-text").oninput = () => {
  resultState.dirty = $("editor-text").value !== resultState.text;
  $("save-file").disabled = !resultState.dirty;
  $("edit-status").textContent = resultState.dirty ? "Unsaved changes" : "No changes";
  $("edit-status").classList.toggle("unsaved", resultState.dirty);
  updatePreview();
};
$("cancel-edit").onclick = async () => { if (await leaveEditor()) setMode("read"); };
$("save-file").onclick = async () => {
  // Use the original text to detect conflicting edits.
  const { run, path, text: expect } = resultState;
  const text = $("editor-text").value;
  const editor = $("editor-text");
  const current = () => resultState.run === run && resultState.path === path && resultState.mode === "edit";
  $("save-file").disabled = true;
  editor.readOnly = true;  // reloading after save would discard new edits
  try {
    await post("/api/save", { run, path, text, expect });
  } catch (err) {
    if (current()) $("save-file").disabled = false;
    return toast(err.message);
  } finally {
    editor.readOnly = false;
  }
  const saved = "Saved. The model's original is kept in the run's originals folder.";
  if (!current()) return toast(saved);
  resultState.text = text;
  setMode("read");
  await openFile(path);
  toast(saved);
};
$("again").onclick = async () => {
  if (!(await leaveEditor())) return;
  reviewState.run = null;
  setTitle("");
  show("review");
  renderPanel();
};
$("copy-doc").onclick = () => copyRendered($("doc"), shownMarkdown(), { filtered: mustFixActive() });
