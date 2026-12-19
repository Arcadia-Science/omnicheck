"use strict";

// The four manuscript tools share a form and result view.

const toolState = {
  tool: null,
  papers: {},        // paper selection by tool
  models: {},        // tool -> settings row
  presets: {},
  limits: {},
  fields: {},        // tool -> {key: value}
  plan: null,
  answerForm: null,
  error: "",
  running: null,
  task: null,
  started: 0,
  status: "",
  results: {},       // latest result per tool until its form reopens
  shown: null,
  renderPaper: null,
};
const TOOLS_SETUP_KEY = "omnicheck.tools.v1";
const TOOLS_FORM_KEY = "omnicheck.tools.form";
const toolCfg = (id = toolState.tool) => appState.cfg.tools.find((t) => t.id === id);

function saveToolSetup() {
  stored.set(TOOLS_SETUP_KEY, { models: toolState.models, presets: toolState.presets, limits: toolState.limits });
}

function toolForm(extra = {}) {
  const t = toolState.tool;
  return { tool: t, paper: toolState.papers[t]?.id || "", fields: toolState.fields[t], model: toolState.models[t], limit: toolState.limits[t], ...extra };
}

function renderToolForm() {
  const tool = toolCfg();
  const values = toolState.fields[tool.id];
  $("tool-name").textContent = tool.label;
  $("tool-description").textContent = tool.description;
  $("tool-fields").innerHTML = tool.fields.map((f) => {
    const id = `tool-field-${f.key}`;
    const value = esc(values[f.key] || "");
    const attrs = `id="${id}"${f.required ? ' aria-required="true"' : ""}${f.help ? ` aria-describedby="${id}-help"` : ""}`;
    const input = f.kind === "url" ? `<input type="text" ${attrs} value="${value}" spellcheck="false" placeholder="https://…">`
      : `<textarea ${attrs} rows="2">${value}</textarea>`;
    return `<div class="field"><label for="${id}">${esc(f.label)}${f.required ? REQUIRED : ""}</label>
      ${f.help ? `<span class="field-help" id="${id}-help">${esc(f.help).replace(/\*(.+?)\*/g, "<em>$1</em>")}</span>` : ""}${input}</div>`;
  }).join("");
  tool.fields.forEach((f) => ($(`tool-field-${f.key}`).oninput = (e) => { values[f.key] = e.target.value; refreshToolEstimate({ keep: true }); }));
  renderToolModel();
  renderToolPaperIntro();
  $("tool-customize").open = isCustom(toolState.presets[tool.id]);
  $("tool-limit").value = toolState.limits[tool.id];
  toolState.renderPaper();
}

function renderToolPaperIntro() {
  const figures = Boolean(toolState.models[toolState.tool]?.[6]);
  $("tool-paper-intro").textContent = "Add your manuscript, or choose one you've added before. " + (figures
    ? "Word and PDF files include their figures. For Markdown, Quarto, R Markdown, or LaTeX with separate figure files, add a ZIP of the folder."
    : `${toolCfg().label} reads the text, including figure legends, but not the figures themselves.`);
}

function renderToolModel() {
  const cols = [1, 2, 3, 4, 5, 6];
  $("tool-model").innerHTML = `<thead><tr>${cols.map(columnHead).join("")}</tr></thead>
    <tbody><tr data-row="0">${modelCells(toolState.models[toolState.tool], cols)}</tr></tbody>`;
  wireModelCells($("tool-model"), [toolState.models[toolState.tool]], () => { renderToolPresets(); renderToolPaperIntro(); saveToolSetup(); refreshToolEstimate(); });
  renderToolPresets();
}

function renderToolPresets() {
  const t = toolState.tool;
  toolState.presets[t] = renderPresets($("tool-presets"), () => ({ rows: [toolState.models[t]], preset: toolState.presets[t], where: t }), (rows, id) => {
    toolState.models[t] = rows[0];
    toolState.presets[t] = id;
    renderToolModel();
    saveToolSetup();
    refreshToolEstimate();
  });
}

// Sharing an estimator invalidates pending estimates when switching tools.
const estimateTool = estimator("/api/tool/estimate", toolState, () => renderToolPanel());
function refreshToolEstimate(opts) {
  const papers = Object.fromEntries(Object.entries(toolState.papers).filter(([, p]) => p?.id));
  tabStore.set(TOOLS_FORM_KEY, { fields: toolState.fields, papers });
  estimateTool(toolState.papers[toolState.tool]?.id ? toolForm() : null, opts);
}

function renderToolPanel() {
  const panel = $("tool-panel");
  const tool = toolCfg();
  if (toolState.running === toolState.tool) {
    busyPanel(panel, `Running ${tool.label}`, "tool", stopTool);
    tickTool();
    return;
  }
  const paper = toolState.papers[toolState.tool];
  const provider = String(toolState.models[toolState.tool][1]).toLowerCase();
  const items = [
    [Boolean(paper?.id), paper?.id ? `Paper: ${esc(paper.name)}` : "Add your paper"],
    [hasKey(provider), hasKey(provider) ? `${esc(PROVIDER_NAMES[provider] || provider)} API key in place` : `Add: ${esc(keyLabel(provider))}`, `key:${provider}`],
  ];
  const p = toolState.plan;
  if (p?.figures) items.push([true, `Figures: ${p.figures}`]);
  const over = p && p.estimate > p.limit;
  const ready = items.every(([ok]) => ok) && p && !over && !toolState.running;
  panel.innerHTML = `${PANEL_HEAD}
    ${readyList(items)}
    ${costLines(p?.typical, p?.estimate, p ? `(${p.requests > 1 ? `up to ${p.requests} requests` : "1 request"} to ${esc(p.model)}${p.searches > 0 ? " · web search enabled" : ""})` : paper?.id && !toolState.error ? "Estimating…" : "Add your paper to see an estimate.")}
    ${p ? notices(p.notes) : ""}
    ${over ? `<div class="notice">That's over the ${money(p.limit)} stop threshold. Raise it or choose a cheaper model.</div>` : ""}
    ${toolState.running ? `<div class="notice">${esc(toolCfg(toolState.running).label)} is running. Wait for it to finish.</div>` : ""}
    ${toolState.error ? `<div class="problem">${esc(toolState.error)}</div>` : ""}
    <button class="btn wide" id="tool-run" ${ready ? "" : "disabled"}>Run ${esc(tool.label)}</button>
    ${p ? `<p class="fine">${TWO_FIGURES}</p>` : ""}`;
  $("tool-run").onclick = () => runTool(toolForm(), (message) => { toolState.error = message; renderToolPanel(); });
  wireJumps(panel);
}

function tickTool() {
  const text = appState.view === "tool-result" ? $("tool-answer-busy-text") : $("tool-busy-text");
  if (text) text.textContent = `${toolState.status || "Starting…"} ${clock(Date.now() - toolState.started)}`;
}

async function runTool(form, onError) {
  if (toolState.running) return;
  Object.assign(toolState, { running: form.tool, task: null, started: Date.now(), status: "" });
  if (appState.view === "tool") renderToolPanel();
  const { result, error } = await followTask("/api/tool/run", form, "tool", toolState, tickTool, () => {
    if (appState.view === "tool") renderToolPanel();
  });
  toolState.running = null;
  if (appState.view === "tool-result" && toolState.shown?.questions && toolState.shown.name !== result?.name) resetAnswerForm();
  if (result) {
    toolState.results[form.tool] = result;
    if (toolState.tool === form.tool && (appState.view === "tool" || appState.view === "tool-result")) showToolResult(result, false);
    else toast(`${toolCfg(form.tool).label} finished.`);
  } else {
    onError(error || "Stopped before anything came back.");
  }
  if (appState.view === "tool") renderToolPanel();
}

const stopTool = () => stopTask(toolState.task, $("tool-stop"));

async function showToolResult(r, past) {
  outputSelection++;
  toolState.answerForm = null;
  toolState.tool = r.tool;
  toolState.shown = { ...r, past };
  show("tool-result", past ? "outputs" : r.tool, past ? routeTo("tool", r.tool, r.name) : routeTo("tool", r.tool));
  $("tool-result-back").hidden = !past;
  $("tool-result-kind").textContent = toolCfg().label;
  $("tool-result-title").textContent = r.questions ? "Hierarcher has a few questions" : r.title || "Done";
  $("tool-result-spent").textContent = [r.paper, r.model, spentText(r.spent)].filter(Boolean).join(" · ")
    + ". Check your provider's billing page for actual charges.";
  $("tool-back").hidden = past;
  $("tool-new").hidden = !past;
  $("tool-warnings").innerHTML = notices(r.warnings) + (r.answers_for
    ? `<div class="notice">These recommendations include your answers to Hierarcher's questions. <button class="textlink" type="button" id="tool-questions-open">Open the questions</button>.</div>` : "");
  if ($("tool-questions-open")) $("tool-questions-open").onclick = () => openToolRun(r.tool, r.answers_for);
  // Hierarcher needs the saved paper to process answers.
  const canAnswer = r.questions && r.paper && PAPERS.list.some((p) => p.id === r.paper);
  $("tool-answer-section").hidden = !r.questions;
  $("tool-answers").disabled = !canAnswer;
  $("tool-answers").value = "";
  $("tool-answer-error").innerHTML = r.questions && !canAnswer
    ? `<div class="notice">${esc(r.paper || "This run's paper")} is no longer in the papers folder, so Hierarcher can't run again from here. Start a new run instead.</div>` : "";
  // Link to the answer to avoid charging twice.
  $("tool-answered").innerHTML = r.questions && r.answered_by
    ? `<div class="notice">You've already answered these questions. <button class="textlink" type="button" id="tool-answered-open">Open Hierarcher's recommendations</button>. Answering again starts a new run.</div>` : "";
  if ($("tool-answered-open")) $("tool-answered-open").onclick = () => openToolRun(r.tool, r.answered_by);
  toolState.canAnswer = canAnswer;
  $("tool-answers").oninput = resetAnswerForm;
  resetAnswerForm();
  const doc = $("tool-doc");
  // Preserve one post per line in Markdown.
  doc.classList.toggle("outline", r.tool === "social_thread");
  syncMathToggle($("tool-math-toggle-wrap"), $("tool-math-toggle"), doc, false);
  if (r.tool === "social_thread") {
    doc.renderRevision = null;
    doc.textContent = r.text;
    return;
  }
  try {
    if (!(await renderInto(doc, r.text, false))) return;
  } catch (err) {
    doc.textContent = r.text;
    return toast(err.message);
  }
  renderMath(doc, true);
  syncMathToggle($("tool-math-toggle-wrap"), $("tool-math-toggle"), doc, true);
}

function resetAnswerForm() {
  toolState.answerForm = null;
  $("tool-answer-cost").textContent = "";
  $("tool-answer").textContent = "See the cost";
  $("tool-skip").hidden = false;
  $("tool-answer").disabled = $("tool-skip").disabled = !toolState.canAnswer || Boolean(toolState.running);
  const busy = $("tool-answer-busy-note");
  if (busy) busy.remove();
  if (toolState.canAnswer && toolState.running) {
    $("tool-answer-error").insertAdjacentHTML("beforebegin", `<div class="notice" id="tool-answer-busy-note">${esc(toolCfg(toolState.running).label)} is running. `
      + "You can answer once it finishes.</div>");
  }
}

// Estimate first, then run. Choosing Skip runs Hierarcher without answers.
async function answerQuestions(skip = false) {
  const r = toolState.shown;
  const answers = skip ? "" : $("tool-answers").value.trim();
  if (!skip && !answers) {
    return ($("tool-answer-error").innerHTML = '<div class="notice">Write your answers first, or skip the questions.</div>');
  }
  if (toolState.running) return resetAnswerForm();
  $("tool-answer-error").innerHTML = "";
  if (!toolState.answerForm || toolState.answerForm.skip !== skip) {
    $("tool-answer").disabled = $("tool-skip").disabled = true;
    const form = { tool: r.tool, paper: r.paper, fields: r.inputs, model: toolState.models[r.tool], limit: toolState.limits[r.tool], answers, skip,
      questions: r.text, clarifications: r.clarifications || "", questions_run: r.name };
    try {
      const plan = await post("/api/tool/estimate", form);
      if (toolState.shown !== r || (!skip && $("tool-answers").value.trim() !== answers)) return;
      $("tool-answer-cost").textContent = `Additional cost with ${plan.provider} · ${plan.model}: about ${money(plan.typical)}, high estimate ${money(plan.estimate)}. Stop threshold ${money(plan.limit)}.`;
      if (plan.searches > 0) $("tool-answer-cost").textContent += " Web search enabled.";
      // Use the current form settings for the follow-up.
      if (plan.estimate > plan.limit) throw new Error("That's over the stop threshold. Open Hierarcher in the sidebar, "
        + "choose a cheaper model or raise the threshold there, then come back to this run from Completed outputs.");
      toolState.answerForm = clone(form);
      $("tool-answer").textContent = skip ? "Run Hierarcher without answers" : "Run Hierarcher again";
      $("tool-skip").hidden = skip;
      $("tool-answer").disabled = $("tool-skip").disabled = false;
    } catch (err) {
      if (toolState.shown === r) { $("tool-answer-error").textContent = err.message; $("tool-answer").disabled = $("tool-skip").disabled = false; }
    }
    return;
  }
  const accepted = toolState.answerForm;
  toolState.answerForm = null;
  Object.assign($("tool-answer-stop"), { disabled: false, textContent: "Stop" });
  $("tool-answer-busy").hidden = $("tool-answer-awake").hidden = false;
  $("tool-answers").disabled = $("tool-answer").disabled = $("tool-skip").disabled = true;
  await runTool(accepted, (message) => ($("tool-answer-error").innerHTML = `<div class="problem">${esc(message)}</div>`));
  $("tool-answer-busy").hidden = $("tool-answer-awake").hidden = true;
  if (toolState.shown === r) {
    $("tool-answers").disabled = false;
    resetAnswerForm();
  }
}

function copyToolResult() {
  const r = toolState.shown;
  if (r.tool === "social_thread") return copyText(r.text, "Copied the thread.");
  copyRendered($("tool-doc"), r.text);
}

async function openToolRun(id, name) {
  await openOutput(() => api(`/api/tools/${id}/runs/${encodeURIComponent(name)}`), (result) => showToolResult({ ...result, name }, true));
}

// Share goals between forms without overwriting user input.
function shareFields(id) {
  const keys = toolCfg(id).fields.map((f) => f.key);
  for (const [other, values] of Object.entries(toolState.fields)) {
    if (other === id) continue;
    for (const key of keys) if (!toolState.fields[id][key]?.trim() && values[key]?.trim()) toolState.fields[id][key] = values[key];
  }
}

function showTool(id) {
  toolState.tool = id;
  shareFields(id);
  if (!toolState.papers[id] && reviewState.paper?.id) toolState.papers[id] = reviewState.paper;
  if (toolState.results[id]) return showToolResult(toolState.results[id], false);
  show("tool", id, routeTo("tool", id));
  renderToolForm();
  refreshToolEstimate();
}

function setupTools() {
  const saved = stored.get(TOOLS_SETUP_KEY) || {};
  for (const t of appState.cfg.tools) {
    const restored = restorePreset({ preset: saved.presets?.[t.id], rows: [saved.models?.[t.id]] }, t.id,
      ([row]) => Array.isArray(row) && row.length === t.model.length);
    toolState.models[t.id] = restored ? restored.rows[0] : clone(t.model);
    toolState.presets[t.id] = restored ? restored.preset : null;
    toolState.limits[t.id] = Number(saved.limits?.[t.id]) > 0 ? Number(saved.limits[t.id]) : t.limit;
    toolState.fields[t.id] = {};
  }
  const typed = tabStore.get(TOOLS_FORM_KEY) || {};
  for (const t of appState.cfg.tools) {
    if (typed.fields?.[t.id]) toolState.fields[t.id] = typed.fields[t.id];
    if (typed.papers?.[t.id]?.id) toolState.papers[t.id] = typed.papers[t.id];
  }
  toolState.tool = appState.cfg.tools[0]?.id;
  toolState.renderPaper = paperPicker($("tool-paper-slot"), (t) => toolState.papers[t], (p, t) => (toolState.papers[t] = p), refreshToolEstimate, () => toolState.tool);
  $("tool-limit").oninput = () => { toolState.limits[toolState.tool] = Number($("tool-limit").value); saveToolSetup(); refreshToolEstimate(); };
  $("tool-back").onclick = () => {
    delete toolState.results[toolState.tool];
    showTool(toolState.tool);
  };
  $("tool-new").onclick = () => { delete toolState.results[toolState.tool]; showTool(toolState.tool); };
  $("tool-answer").onclick = () => answerQuestions(Boolean(toolState.answerForm?.skip));
  $("tool-skip").onclick = () => answerQuestions(true);
  $("tool-answer-stop").onclick = () => stopTask(toolState.task, $("tool-answer-stop"));
  $("tool-copy").onclick = copyToolResult;
  wireMathToggle($("tool-math-toggle"), $("tool-doc"), true);
  wireDownload($("tool-download"), () => ({
    text: toolState.shown.text, name: toolState.shown.file.split(/[\\/]/).pop().replace(/\.md$/, ""), el: $("tool-doc"),
    docx: toolState.shown.tool === "social_thread" ? toolState.shown.text.replace(/\n/g, "  \n") : undefined,
  }));
  $("tool-edit-prompt").onclick = () => goTo("prompts", toolCfg().prompt);
  keyListeners.push(() => { if (appState.view === "tool") { renderToolPresets(); renderToolPanel(); } });
  priceListeners.push(() => { if (appState.view === "tool") { renderToolModel(); refreshToolEstimate(); } });
}
