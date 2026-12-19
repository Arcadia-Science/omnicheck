"use strict";

// API keys

function neededProviders() {
  const rowFor = (tag) => reviewState.settings.find((r) => r[0] === tag);
  const providers = new Set();
  const active = activeChecks();
  active.forEach((c) => { const row = rowFor(c.tag); if (row) providers.add(String(row[1]).toLowerCase()); });
  const cons = rowFor("consolidator");
  if (omniPlanned() && cons) providers.add(String(cons[1]).toLowerCase());
  return providers;
}

function missingKeys() {
  const needed = [...neededProviders()];
  if (activeChecks().some((c) => c.input === "protocol") && (reviewState.assets.protocol || []).some((a) => a.text)) needed.push("protocols_io");
  return needed.filter((key) => !hasKey(key));
}

// Settings

function buildSettings() {
  renderSettingsTable();
  const field = ([k, l]) => `<label class="field">
      <span>${esc(l.label)}</span>
      ${k === "max_cost_usd" ? moneyInput(`min="${l.min}" step="0.5" value="${l.value}" data-limit="${k}"`)
        : `<input type="number" min="${l.min}" step="1" value="${l.value}" data-limit="${k}">`}
    </label>`;
  const limits = Object.entries(appState.cfg.limits);
  $("cost-limit").innerHTML = limits.filter(([k]) => k === "max_cost_usd").map(field).join("");
  $("limits").innerHTML = limits.filter(([k]) => k !== "max_cost_usd").map(field).join("");
  [$("cost-limit"), $("limits")].forEach((wrap) => wrap.querySelectorAll("[data-limit]").forEach((input) => {
    reviewState.limits[input.dataset.limit] = Number(input.value);
    input.oninput = () => { reviewState.limits[input.dataset.limit] = input.value === "" ? null : Number(input.value); invalidate(); };
  }));
}

function renderReviewPresets() {
  reviewState.preset = renderPresets($("presets"), () => ({ rows: reviewState.settings, preset: reviewState.preset, where: "review" }), (rows, id) => {
    reviewState.settings = rows;
    reviewState.preset = id;
    renderSettingsTable();
    invalidate();
  });
}

function stepName(tag) {
  if (tag === "consolidator") return OMNI_LABEL;
  const c = appState.cfg.checks.find((x) => x.tag === tag);
  return c ? c.label : tag;
}

const REVIEW_COLUMNS = [1, 2, 3, 4, 5, 6];

function renderSettingsTable() {
  const head = `<thead><tr><th>Step</th>${REVIEW_COLUMNS.map(columnHead).join("")}</tr></thead>`;
  const rows = reviewState.settings.map((r, i) => `<tr data-row="${i}"><td>${esc(stepName(r[0]))}</td>${modelCells(r, REVIEW_COLUMNS)}</tr>`).join("");
  $("settings").innerHTML = `${head}<tbody>${rows}</tbody>`;
  wireModelCells($("settings"), reviewState.settings, () => { renderReviewPresets(); invalidate(); });
  renderReviewPresets();
}

// Summary panel

function form() {
  return {
    paper: reviewState.paper && reviewState.paper.id,
    assets: Object.fromEntries(Object.entries(reviewState.assets).map(([kind, list]) => [kind,
      list.filter((a) => !a.uploading).map((a) => (a.upload ? { upload: a.upload, name: a.name } : { text: a.text }))])),
    checks: [...reviewState.checks],
    omnireport: reviewState.omnireport,
    notes: reviewState.notes,
    settings: reviewState.settings,
    limits: reviewState.limits,
    keys: appState.keys,
  };
}

function renderPanel() {
  if (!appState.cfg) return;
  const panel = $("panel");
  if (reviewState.estimating && reviewState.estimateRev === reviewState.rev) {
    panel.innerHTML = `<h2>Checking your inputs</h2>
      <div class="busy"><div class="spinner"></div><span class="text">${esc(reviewState.lastLog || "Starting…")}</span></div>
      <p class="fine">Fetching your links, reading your files, and preparing everything. Nothing is sent to an AI model yet.</p>
      <button class="btn secondary wide" id="estimate-stop" ${reviewState.estimateTask && !reviewState.estimateStopped ? "" : "disabled"}>${reviewState.estimateStopped ? "Stopping…" : "Stop"}</button>`;
    $("estimate-stop").onclick = async () => {
      reviewState.estimateStopped = true;
      renderPanel();
      try { await post("/api/stop", { task: reviewState.estimateTask }); } catch (err) { reviewState.estimateStopped = false; renderPanel(); toast(err.message); }
    };
    return;
  }
  if (reviewState.plan) return renderPlan(panel);

  const paperReady = hasPaper();
  const changing = figuresChanging() || assetsUploading();
  const active = activeChecks();
  const uploading = Boolean(reviewState.paper && reviewState.paper.uploading);
  const missing = missingKeys();
  const figures = paperFigures().length;
  const anyInput = reviewState.withInput.size > 0;
  panel.innerHTML = `${PANEL_HEAD}
    ${readyList([
      [!uploading && anyInput, paperReady ? esc(reviewState.paper.name) : uploading ? "Uploading your paper…"
        : anyInput ? "No paper, so the paper checks are off" : "Add your paper, or a protocol, data, or code"],
      ...(anyInput ? [[active.length > 0, active.length ? `${plural(active.length, "check")} selected` : "Pick at least one check", "checks"]] : []),
      ...(figures ? [[true, `Figure files uploaded: ${figures}`]] : []),
      ...(assetCount() ? [[true, `Added protocols, data, and code: ${assetCount()}`]] : []),
      ...(active.length ? [[missing.length === 0, missing.length ? `Add: ${esc(missing.map(keyLabel).join(", "))}` : "API keys in place", `key:${missing[0]}`]] : []),
    ])}
    ${costLines(null, null, "")}
    ${reviewState.error ? `<div class="problem">${esc(reviewState.error)}</div>` : ""}
    <button class="btn wide" id="estimate" ${active.length && !uploading && !changing && !reviewState.estimating ? "" : "disabled"}>Check inputs and estimate cost</button>
    <p class="fine">${reviewState.estimating ? "Your inputs changed. Finishing the earlier check first…" : changing ? "Waiting for uploads to finish…" : "This fetches your links and reads your files but doesn't call a model yet."}</p>`;
  $("estimate").onclick = estimate;
  wireJumps(panel);
}

const assetCount = () => Object.values(reviewState.assets).reduce((sum, list) => sum + list.filter((a) => !a.uploading).length, 0);

const costText = (c) => (c.estimate == null ? "no price" : money(c.typical));

function renderPlan(panel) {
  const p = reviewState.plan;
  const recipient = (c, material) => `<span class="doc">${esc(material)} → ${esc(c.provider)} · ${esc(c.model)}${c.search ? " · web search enabled" : ""}</span>`;
  const material = (c) => {
    const base = c.input === "zenodo" ? (c.uploaded ? "Data files and previews" : "Dataset description and README")
      : c.input === "code" ? (p.paper ? "Repository and paper text" : "Repository")
      : ({ pub: "Paper", protocol: "Protocol" }[c.input] || c.label);
    return base + (c.visuals ? " with figures" : "");
  };
  const preview = (id) => `<button type="button" class="textlink preview-link" data-preview="${id}">Preview source input</button>`;
  const rows = p.checks.map((c) => `<li class="${c.error ? "skip" : ""}">
      <div class="what">${esc(c.label)}${c.document ? `<span class="doc">${esc(c.document)}</span>` : ""}${c.error ? "" : recipient(c, material(c))}
        ${c.error ? "" : preview(c.id)}</div>
      <span class="cost">${c.error ? "won't run" : costText(c)}</span></li>`);
  const consolidatorMaterial = "Reviews and source material" + (p.consolidator?.visuals ? " with paper figures" : "");
  if (p.consolidator) rows.push(`<li><div class="what">${OMNI_LABEL}${recipient(p.consolidator, consolidatorMaterial)}${preview("consolidator")}</div><span class="cost">${costText(p.consolidator)}</span></li>`);
  const previews = {};
  p.checks.filter((c) => !c.error).forEach((c) => (previews[c.id] = {
    title: c.document ? `${c.label}: ${c.document}` : c.label, code: c.input === "code",
    sub: `${material(c)} → ${c.provider} · ${c.model}`,
  }));
  if (p.consolidator) previews.consolidator = { title: OMNI_LABEL, sub: `${consolidatorMaterial} → ${p.consolidator.provider} · ${p.consolidator.model}` };
  const blocked = p.problems.length > 0 || figuresChanging();
  const failed = p.checks.filter((c) => c.error);
  // The middle scrolls inside the sticky panel so the total and Start stay in view.
  panel.innerHTML = `<h2>Inputs and cost</h2><p class="panel-intro">${esc(p.title)}</p>
    ${p.total == null ? `<div class="total"><span class="label">${COST_LABEL}</span><span class="big">Unknown</span></div>`
      : costLines(p.total_typical, p.total, `(${plural(p.requests, "request")})`)}
    <div class="panel-scroll">
    <ul class="plan-list">${rows.join("")}</ul>
    ${failed.map((c) => `<div class="notice"><strong>${esc(c.label)}</strong>: ${esc(c.error)}</div>`).join("")}
    ${p.checks.flatMap((c) => c.notes.map((n) => `<div class="notice"><strong>${esc(c.document || c.label)}</strong>: ${esc(n)}</div>`)).join("")}
    ${p.paper ? notices(p.paper.notes) : ""}
    <p class="fine">${TWO_FIGURES}</p>
    </div>
    <div class="panel-foot">
    ${notices(p.problems, "problem")}
    <button class="btn wide" id="start" ${blocked ? "disabled" : ""}>${failed.length ? `Start ${plural(p.checks.length - failed.length, "check")} · ${failed.length} unavailable` : "Start review"}</button>
    <p class="fine">${blocked ? "Fix the items above, then check again." : "Inputs changed?"}
      <button class="textlink" id="re-estimate" style="margin-left:6px">Check again</button></p>
    </div>`;
  const planId = reviewState.planId;
  panel.querySelectorAll("[data-preview]").forEach((button) => {
    button.onclick = () => openPreview(planId, button.dataset.preview, previews[button.dataset.preview]);
  });
  $("start").onclick = startRun;
  $("re-estimate").onclick = estimate;
  fitPlanPanel();
}

// Source input lightbox

const previewCache = { plan: null, texts: new Map() };
let previewToken = 0;

async function openPreview(planId, id, info) {
  const dialog = $("preview-dialog");
  const body = $("preview-text");
  const copy = $("preview-copy");
  const token = ++previewToken;
  if (previewCache.plan !== planId) previewCache.texts = new Map();  // keep only the current plan's texts
  previewCache.plan = planId;
  $("preview-title").textContent = info.title;
  $("preview-sub").textContent = info.sub;
  $("preview-count").textContent = "";
  body.classList.toggle("code", Boolean(info.code));
  copy.disabled = true;
  if (!dialog.open) dialog.showModal();
  let text = previewCache.texts.get(id);
  if (text == null) {
    body.textContent = "Loading…";
    body.scrollTop = 0;
    try {
      text = (await api(`/api/input-preview?plan=${encodeURIComponent(planId)}&index=${encodeURIComponent(id)}`)).text;
      previewCache.texts.set(id, text);
    } catch (err) {
      if (token === previewToken) body.textContent = err.message;
      return;
    }
    if (token !== previewToken) return;
  }
  body.textContent = text;
  body.scrollTop = 0;
  const words = (text.match(/\S+/g) || []).length;
  const count = (n, word) => `${fmt(n)} ${word}${n === 1 ? "" : "s"}`;
  $("preview-count").textContent = `${count(words, "word")} · ${count(text.length, "character")}`;
  copy.disabled = false;
  copy.onclick = () => copyText(text, "Copied the source input.");
}

// Fit the plan panel in the window, including before it sticks below the page heading.
function fitPlanPanel() {
  const sticky = $("panel").parentElement;
  const top = sticky.getBoundingClientRect().top;
  sticky.style.setProperty("--fit", `${Math.max(240, innerHeight - Math.max(top, 24) - 24)}px`);
}

function setupPlanPanel() {
  let queued = false;
  const queue = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; fitPlanPanel(); });
  };
  addEventListener("scroll", queue, { passive: true });
  addEventListener("resize", queue);
  new ResizeObserver(queue).observe($("panel").closest("aside"));  // also fires when the view is shown

  const dialog = $("preview-dialog");
  $("preview-close").innerHTML = icon("close");
  $("preview-close").onclick = () => dialog.close();
  // Close on a backdrop click, but not when a text selection drags out of the dialog.
  let downOnBackdrop = false;
  dialog.onmousedown = (e) => (downOnBackdrop = e.target === dialog);
  dialog.onclick = (e) => { if (downOnBackdrop && e.target === dialog) dialog.close(); };
  dialog.onclose = () => { previewToken++; };
}

async function estimate() {
  if (figuresChanging() || assetsUploading() || reviewState.estimating || reviewState.addingTyped) return;
  // Include typed links even if the user skipped Add.
  const typed = () => [...$("checks").querySelectorAll(".check")].filter((card) => card.querySelector("[data-role=asset-text]")?.value.trim());
  reviewState.addingTyped = true;
  try {
    for (const card of typed()) await addAssetText(appState.cfg.checks.find((c) => c.tag === card.dataset.tag).input, card);
  } finally {
    reviewState.addingTyped = false;
  }
  const left = typed().map((card) => appState.cfg.checks.find((c) => c.tag === card.dataset.tag).label);
  if (left.length) {
    reviewState.error = `Fix or clear what's typed under ${left.join(", ")} (it says why there), then check again.`;
    return renderPanel();
  }
  const rev = reviewState.rev;
  reviewState.estimating = true;
  reviewState.estimateRev = rev;
  reviewState.estimateTask = null;
  reviewState.estimateStopped = false;
  reviewState.error = "";
  reviewState.lastLog = "";
  reviewState.plan = reviewState.planId = null;  // the server invalidates the plan when estimation starts
  renderPanel();
  try {
    const { task } = await post("/api/estimate", form());
    reviewState.estimateTask = task;
    if (rev === reviewState.rev) renderPanel();
    poll(task, (ev) => {
      if (rev !== reviewState.rev) return;
      if (ev.type === "log") { reviewState.lastLog = ev.text.trim().split("\n")[0]; renderPanel(); }
      if (ev.type === "plan") { reviewState.plan = ev.plan; reviewState.planId = ev.plan_id; }
      if (ev.type === "error" && !reviewState.estimateStopped) reviewState.error = ev.message;
    }, () => { reviewState.estimating = false; reviewState.estimateTask = null; renderPanel(); });
  } catch (err) {
    reviewState.estimating = false;
    if (rev === reviewState.rev) reviewState.error = err.message;
    renderPanel();
  }
}

async function startRun() {
  if (figuresChanging() || !reviewState.planId || !reviewState.plan || reviewState.plan.problems.length) return;
  const plan = reviewState.plan;
  let task;
  try {
    ({ task } = await post("/api/run", { plan_id: reviewState.planId, keys: appState.keys }));
  } catch (err) {
    return toast(err.message);
  }
  reviewState.plan = null;
  reviewState.planId = null;
  followRun(task, plan, Date.now());
  show("run");
  poll(task, onRunEvent, onRunDone);
}
