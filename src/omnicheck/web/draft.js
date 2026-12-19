"use strict";

const draftState = {
  slides: null,      // {id, name, size} | {uploading, name}
  guide: null,
  model: null,
  preset: null,
  plan: null,
  error: "",
  busy: false,
  status: "",
  task: null,
  started: 0,
  result: null,
  fresh: false,      // created in this session
  shown: null,       // displayed version {n, draft, outline}
  view: "draft",
};
const DRAFT_SETUP_KEY = "omnicheck.draft.v1";
const DRAFT_FORM_KEY = "omnicheck.draft.form";

function draftForm() {
  return {
    transcript: $("transcript").value,
    context: $("context").value,
    slides: draftState.slides?.id || "",
    guide: draftState.guide?.id || "",
    model: draftState.model,
    limit: Number($("draft-limit").value),
  };
}

function saveDraftSetup() {
  stored.set(DRAFT_SETUP_KEY, { model: draftState.model, preset: draftState.preset, limit: $("draft-limit").value });
}

function renderDraftModel() {
  const head = [1, 2, 3, 4].map(columnHead).join("");
  $("draft-model").innerHTML = `<thead><tr>${head}</tr></thead><tbody><tr data-row="0">${modelCells(draftState.model, [1, 2, 3, 4])}</tr></tbody>`;
  wireModelCells($("draft-model"), [draftState.model], () => { renderDraftPresets(); saveDraftSetup(); refreshEstimate(); });
  renderDraftPresets();
}

function renderDraftPresets() {
  draftState.preset = renderPresets($("draft-presets"), () => ({ rows: [draftState.model], preset: draftState.preset, where: "drafting" }), (rows, id) => {
    draftState.model = rows[0];
    draftState.preset = id;
    renderDraftModel();
    saveDraftSetup();
    refreshEstimate();
  });
}

function renderDraftFiles() {
  const slides = renderUpload($("slides-slot"), draftState.slides, { label: "Slides", kind: "slides", hint: "A PDF of the deck, up to 16 MB and 100 pages, or one slide image. From PowerPoint, Keynote, or Google Slides, export or download it as PDF.", action: "Remove" });
  const guide = renderUpload($("guide-slot"), draftState.guide, { label: "Outline, scoping doc, or format requirements", hint: "Steers structure and terminology, or gives a journal's format. Markdown, text, PDF, or Word.", action: "Remove" });
  if (draftState.slides) { if (slides) slides.onclick = () => { draftState.slides = null; renderDraftFiles(); refreshEstimate(); }; }
  else dropzone(slides, (files) => (files ? addDraftFile("slides", files[0], files.length) : $("slides-input").click()));
  if (draftState.guide) { if (guide) guide.onclick = () => { draftState.guide = null; renderDraftFiles(); refreshEstimate(); }; }
  else dropzone(guide, (files) => (files ? addDraftFile("guide", files[0], files.length) : $("guide-input").click()));
}

const DRAFT_FILES = {
  slides: {
    formats: ["pdf", "png", "jpg", "jpeg", "webp", "gif"],
    advice: (name) => (["pptx", "ppt", "key", "odp"].includes(ext(name))
      ? "Export the deck as a PDF first: in PowerPoint, File → Save As → PDF; in Keynote, File → Export To → PDF; in Google Slides, File → Download → PDF."
      : "Add the slides as a PDF of the deck, or as one slide image (PNG or JPEG)."),
    several: "Add one file. To use several slide images, put them in one PDF first. On a Mac, open them all in Preview, then choose File → Print → Save as PDF.",
  },
  guide: {
    formats: ["md", "markdown", "txt", "pdf", "docx"],
    advice: (name) => CONVERT_ADVICE[ext(name)] || "Add the outline or format requirements as a Markdown, text, PDF, or Word (.docx) file.",
    several: "Add one file. To use several, combine them into one document first.",
  },
};

async function addDraftFile(kind, file, count = 1) {
  if (!file) return;
  if (count > 1) return toast(DRAFT_FILES[kind].several);
  if (!DRAFT_FILES[kind].formats.includes(ext(file.name))) return toast(DRAFT_FILES[kind].advice(file.name));
  draftState[kind] = { uploading: true, name: file.name };
  renderDraftFiles();
  refreshEstimate();
  try {
    draftState[kind] = await upload(file);
  } catch (err) {
    draftState[kind] = null;
    toast(err.message);
  }
  renderDraftFiles();
  refreshEstimate();
}

function updateDraftForm() {
  const limits = appState.cfg.drafting;
  const length = $("transcript").value.length;
  $("transcript-count").textContent = `${fmt(length)} / ${fmt(limits.max_transcript)} characters`;
  $("transcript-count").classList.toggle("over", length > limits.max_transcript);
}

const estimateDraft = estimator("/api/draft/estimate", draftState, () => renderDraftPanel());

function refreshEstimate(opts) {
  updateDraftForm();
  const form = draftForm();
  tabStore.set(DRAFT_FORM_KEY, { transcript: form.transcript, context: form.context });
  const ready = form.transcript.trim().length >= appState.cfg.drafting.min_transcript
    && !draftState.slides?.uploading && !draftState.guide?.uploading;
  estimateDraft(ready ? form : null, opts);
}

function renderDraftPanel() {
  const panel = $("draft-panel");
  if (draftState.busy) {
    busyPanel(panel, "Writing the draft", "draft", stopDraft);
    tickDraft();
    return;
  }
  const f = draftForm();
  const length = f.transcript.trim().length;
  const transcriptOk = length >= appState.cfg.drafting.min_transcript && length <= appState.cfg.drafting.max_transcript;
  const provider = String(draftState.model[1]).toLowerCase();
  const items = [
    [transcriptOk, transcriptOk ? `Transcript: ${fmt(length)} characters`
      : length > appState.cfg.drafting.max_transcript ? `Shorten the transcript to ${fmt(appState.cfg.drafting.max_transcript)} characters. Remove timestamps, or leave out the Q&amp;A.`
      : length ? "Add more of the transcript" : "Add the transcript", "transcript"],
    [hasKey(provider), hasKey(provider) ? `${esc(PROVIDER_NAMES[provider] || provider)} API key in place` : `Add: ${esc(keyLabel(provider))}`, `key:${provider}`],
  ];
  const p = draftState.plan;
  if (draftState.slides?.id) items.push([true, `Slides: ${esc(draftState.slides.name)}${p?.slide_pages ? ` (${plural(p.slide_pages, "page")})` : ""}`]);
  if (draftState.guide?.id) items.push([true, `Outline or format: ${esc(draftState.guide.name)}`]);
  if (f.context.trim()) items.push([true, "Additional context added"]);
  const over = p && p.estimate > p.limit;
  const ready = items.every(([ok]) => ok) && p && !over;
  const waiting = transcriptOk && !draftState.error ? "Estimating…" : "Add a transcript to see an estimate.";
  panel.innerHTML = `${PANEL_HEAD}
    ${readyList(items)}
    ${costLines(p?.typical, p?.estimate, p ? `(${plural(p.requests, "request")} to ${esc(p.model)})` : waiting)}
    ${over ? `<div class="notice">That's over the ${money(p.limit)} stop threshold. Raise it or choose a cheaper model.</div>` : ""}
    ${draftState.error ? `<div class="problem">${esc(draftState.error)}</div>` : ""}
    ${draftState.model[5] > 0 ? notices([SEARCH_WARNING]) : ""}
    <button class="btn wide" id="generate" ${ready ? "" : "disabled"}>Generate draft</button>
    ${p ? `<p class="fine">${TWO_FIGURES}</p>` : ""}`;
  $("generate").onclick = generateDraft;
  wireJumps(panel);
}

function tickDraft() {
  const text = $("draft-busy-text") || (draftState.result && $("edit-busy-text"));
  if (text) text.textContent = `${draftState.status || "Starting…"} ${clock(Date.now() - draftState.started)}`;
}

async function runDraftTask(path, body, onError) {
  const { result, error } = await followTask(path, body, "draft", draftState, tickDraft, () => (draftState.busy = true));
  draftState.busy = false;
  // Keep the original navigation target when editing a draft.
  if (result) showDraft(result, path === "/api/draft/generate" || draftState.fresh, ["draft", "draft-result"].includes(appState.view));
  else onError(error || "Stopped before the draft was written.");
}

async function generateDraft() {
  if (draftState.busy) return;
  draftState.busy = true;
  draftState.started = Date.now();
  renderDraftPanel();
  await runDraftTask("/api/draft/generate", draftForm(), (message) => (draftState.error = message));
  renderDraftPanel();
}

async function editDraft() {
  if (draftState.shown.n !== draftState.result.versions) return;  // only the latest version is editable
  const request = $("edit-text").value.trim();
  if (!request) return ($("edit-error").innerHTML = '<div class="notice">Describe the change you want first.</div>');
  $("edit-error").innerHTML = "";
  $("edit").disabled = true;
  Object.assign($("edit-stop"), { disabled: false, textContent: "Stop" });
  $("edit-busy").hidden = $("edit-awake").hidden = false;
  draftState.started = Date.now();
  await runDraftTask("/api/draft/edit", { draft_id: draftState.result.draft_id, request, limit: Number($("edit-limit").value) },
    (message) => ($("edit-error").innerHTML = `<div class="problem">${esc(message)}</div>`));
  $("edit-busy").hidden = $("edit-awake").hidden = true;
  $("edit").disabled = draftState.shown.n !== draftState.result.versions;
}

const stopDraft = () => stopTask(draftState.task, $("draft-stop"));

// Background completions update the draft without switching views.
function showDraft(result, fresh, navigate = true) {
  outputSelection++;
  const edited = draftState.result && draftState.result.draft_id === result.draft_id;
  draftState.fresh = fresh;
  draftState.result = result;
  draftState.shown = { n: result.versions, draft: result.draft, outline: result.outline };
  draftState.view = "draft";
  if (navigate && (!edited || appState.view !== "draft-result")) {
    show("draft-result", draftState.fresh ? "draft" : "outputs", draftState.fresh ? "draft" : routeTo("draft", result.draft_id));
  }
  $("draft-back").hidden = draftState.fresh;
  $("draft-kind").textContent = "Presentation2Pub";
  $("draft-title").textContent = draftState.fresh ? "Your draft is ready" : result.title || "Draft";
  const about = [draftState.fresh && result.title, plural(result.versions, "version")].filter(Boolean).join(" · ");
  $("draft-spent").textContent = result.editable
    ? `${about}. ${money(result.spent)} approximate cost so far, of your ${money(result.limit)} stop threshold. Check your provider's billing page for actual charges.`
    : [about, result.model, result.spent != null ? `Estimated ${money(result.spent)}. Check provider usage for actual charges.` : ""].filter(Boolean).join(" · ");
  $("draft-edit-section").hidden = !result.editable;
  if (result.editable) {
    $("edit-limit").value = result.limit;
    $("edit-cost").textContent = `Estimated ${money(result.edit_typical)} per edit (high estimate ${money(result.edit_estimate)}).`;
    if (result.search) $("edit-cost").textContent += " " + SEARCH_WARNING;
  }
  if (edited) { $("edit-text").value = ""; toast("Edit applied."); }
  if (!navigate) toast(`${edited ? "Edit applied" : "Draft finished"}. Open it from ${draftState.fresh ? "Presentation2Pub" : "Completed outputs"}.`);
  renderDraftNav();
  renderDraftDoc();
}

function renderDraftNav() {
  const latest = draftState.shown.n === draftState.result.versions;
  $("edit-old").hidden = latest;
  $("edit-old").textContent = latest ? "" : `You're reading version ${draftState.shown.n}. Edits change the latest version, so open Draft to request one.`;
  $("edit").disabled = !latest || !$("edit-busy").hidden;
  $("edit-text").disabled = !latest;
  const warnings = latest ? draftState.result.warnings : draftState.shown.warnings || [];
  $("draft-warnings").innerHTML = notices(warnings);
  const item = (view, tag, label) => `<li><button data-draft-view="${view}" aria-current="${latest && draftState.view === view}">
    <span class="tag">${tag}</span>${label}</button></li>`;
  $("draft-nav").innerHTML = item("draft", "The pub", `Draft${draftState.result.versions > 1 ? ` (version ${draftState.result.versions})` : ""}`)
    + item("outline", "Headings and what each section covers", "Outline");
  const earlier = Array.from({ length: draftState.result.versions - 1 }, (_, i) => draftState.result.versions - 1 - i);
  $("draft-versions-group").hidden = !earlier.length;
  $("draft-versions").innerHTML = earlier.map((n) => `<li><button data-version="${n}" aria-current="${draftState.shown.n === n}">
    <span class="tag">${n === 1 ? "As first written" : `After edit ${n - 1}`}</span>Version ${n}</button></li>`).join("");
  $("draft-nav").querySelectorAll("[data-draft-view]").forEach((b) => (b.onclick = () => {
    draftState.shown = { n: draftState.result.versions, draft: draftState.result.draft, outline: draftState.result.outline };
    outputSelection++;
    draftState.view = b.dataset.draftView;
    renderDraftNav();
    renderDraftDoc();
  }));
  $("draft-versions").querySelectorAll("[data-version]").forEach((b) => (b.onclick = async () => {
    const n = +b.dataset.version;
    const selection = ++outputSelection;
    try {
      const version = await api(`/api/drafts/${encodeURIComponent(draftState.result.draft_id)}/version?n=${n}`);
      if (selection !== outputSelection) return;
      draftState.shown = { n, ...version };
    } catch (err) {
      return toast(err.message);
    }
    draftState.view = "draft";
    renderDraftNav();
    renderDraftDoc();
  }));
}

async function renderDraftDoc() {
  const doc = $("draft-doc");
  const text = draftState.shown[draftState.view];
  doc.classList.toggle("outline", draftState.view === "outline");
  syncMathToggle($("draft-math-toggle-wrap"), $("draft-math-toggle"), doc, false);
  if (draftState.view === "outline") {
    doc.renderRevision = null;
    doc.textContent = text;
    return;
  }
  try {
    if (!(await renderInto(doc, text, false))) return;
  } catch (err) {
    doc.textContent = text;
    return toast(err.message);
  }
  doc.querySelectorAll("strong").forEach((s) => s.classList.toggle("note", /^\[.*\]$/s.test(s.textContent.trim())));
  renderMath(doc, true);
  syncMathToggle($("draft-math-toggle-wrap"), $("draft-math-toggle"), doc, true);
}

async function openDraft(name) {
  if (draftState.busy) return toast("A draft is being written. Wait for it to finish.");
  await openOutput(() => api(`/api/drafts/${encodeURIComponent(name)}`), (result) => showDraft(result, false));
}

function newDraft() {
  if (draftState.busy) return toast("A draft is being written. Wait for it to finish.");
  draftState.result = null;
  draftState.fresh = false;
  $("edit-text").value = "";
  show("draft");
  refreshEstimate();
}

// Merge VTT and SRT cues into paragraphs by speaker.
function captionText(text) {
  const out = [];
  let speaker = null;
  for (const block of text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").split(/\n\s*\n/)) {
    const lines = block.split("\n");
    const timing = lines.findIndex((l) => l.includes("-->"));
    if (timing < 0) continue;  // skip headers, notes, and styles
    for (const raw of lines.slice(timing + 1)) {
      const tagged = raw.match(/^\s*<v(?:\.[^\s>]*)?\s+([^>]+)>/);
      let line = raw.replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim();
      if (!line) continue;
      let who = tagged ? tagged[1].trim() : null;
      const named = !who && line.match(/^([^:]{1,40}):\s+(.+)$/);  // Zoom: "Name: words"
      if (named && !/^\d/.test(named[1])) [, who, line] = named;
      if (who && who !== speaker) {
        out.push(`\n\n${who}: ${line}`);
        speaker = who;
      } else {
        out.push(` ${line}`);
      }
    }
  }
  return out.join("").trim();
}

async function addTranscriptFile(file) {
  if (!file) return;
  if (!["txt", "md", "vtt", "srt"].includes(ext(file.name))) {
    const kind = { docx: "Word", doc: "Word", pdf: "PDF", rtf: "Rich Text", odt: "OpenDocument", pages: "Pages" }[ext(file.name)];
    return toast(kind ? `${kind} transcripts can't be added as a file. Open it, select all, copy, and paste it here. `
      + "Teams and Zoom can also save the transcript as captions (.vtt), which you can add as a file."
      : "Add a transcript as a text file (.txt), or as captions (.vtt or .srt).");
  }
  if ($("transcript").value.trim() && !confirm("Replace the transcript you have here with this file?")) return;
  const text = await file.text();
  $("transcript").value = ["vtt", "srt"].includes(ext(file.name)) ? captionText(text) : text;
  refreshEstimate();
  toast(["vtt", "srt"].includes(ext(file.name)) ? "Transcript added, with the timestamps removed." : "Transcript added.");
}

function setupDraft() {
  const cfg = appState.cfg.drafting;
  draftState.model = clone(cfg.model);
  $("draft-limit").value = cfg.limit;
  const saved = stored.get(DRAFT_SETUP_KEY) || {};
  const restored = restorePreset({ preset: saved.preset, rows: [saved.model] }, "drafting",
    ([row]) => Array.isArray(row) && row.length === draftState.model.length);
  if (restored) ({ rows: [draftState.model], preset: draftState.preset } = restored);
  if (Number(saved.limit) > 0) $("draft-limit").value = saved.limit;
  const typed = tabStore.get(DRAFT_FORM_KEY);
  if (typed) { $("transcript").value = typed.transcript || ""; $("context").value = typed.context || ""; }
  $("context").maxLength = $("edit-text").maxLength = cfg.max_note;

  for (const id of ["transcript", "context", "draft-limit"]) $(id).addEventListener("input", () => refreshEstimate({ keep: true }));
  $("draft-limit").addEventListener("change", () => { saveDraftSetup(); refreshEstimate(); });
  $("transcript-file-add").onclick = () => $("transcript-file").click();
  $("transcript-file").onchange = (e) => { addTranscriptFile(e.target.files[0]); e.target.value = ""; };
  $("transcript").addEventListener("dragover", (e) => { if (draggingFiles(e)) e.preventDefault(); });
  $("transcript").addEventListener("drop", (e) => {
    if (!draggingFiles(e)) return;
    e.preventDefault();
    addTranscriptFile(e.dataTransfer.files[0]);
  });
  $("slides-input").onchange = (e) => { addDraftFile("slides", e.target.files[0]); e.target.value = ""; };
  $("guide-input").onchange = (e) => { addDraftFile("guide", e.target.files[0]); e.target.value = ""; };
  $("edit").onclick = editDraft;
  $("edit-stop").onclick = () => stopTask(draftState.task, $("edit-stop"));
  $("draft-again").onclick = newDraft;
  wireDownload($("draft-download"), () => ({ text: draftState.shown[draftState.view], name: `${draftState.result.draft_id}-v${draftState.shown.n}-${draftState.view}`, el: $("draft-doc") }));
  $("draft-copy").onclick = () => (draftState.view === "outline" ? copyText(draftState.shown.outline, "Copied the outline.") : copyRendered($("draft-doc"), draftState.shown.draft));
  wireMathToggle($("draft-math-toggle"), $("draft-doc"), true);
  $("edit-structure").onclick = () => goTo("prompts", "draft-structure-prompt.txt");
  keyListeners.push(() => { renderDraftPresets(); if (!draftState.busy) renderDraftPanel(); });
  priceListeners.push(() => { renderDraftModel(); refreshEstimate(); });
  renderDraftModel();
  if (isCustom(draftState.preset)) $("draft-customize").open = true;
  renderDraftFiles();
  refreshEstimate();
}

const transcriptionState = { file: null, timer: null, job: { state: "idle" } };

function renderRecording() {
  const button = renderUpload($("recording-slot"), transcriptionState.file, { label: "Recording", kind: "audio", hint: "Audio or video, such as M4A, MP3, WAV, MP4, or MOV, up to 4 GB.", action: "Remove" });
  if (!transcriptionState.file) dropzone(button, (files) => (files ? pickRecording(files[0]) : $("recording-input").click()));
  else if (button) button.onclick = () => { transcriptionState.file = null; renderRecording(); renderJob(); };
}

// Reject documents before downloading a speech model.
const NOT_RECORDINGS = ["txt", "md", "vtt", "srt", "docx", "doc", "pdf", "pptx", "key"];

function pickRecording(file) {
  if (!file) return;
  if (NOT_RECORDINGS.includes(ext(file.name))) {
    return toast(["txt", "md", "vtt", "srt"].includes(ext(file.name))
      ? "That's a transcript, not a recording. Add it on the Presentation2Pub page with “add a transcript file”."
      : "That's a document, not a recording. Add an audio or video file here.");
  }
  transcriptionState.file = { name: file.name, size: file.size, blob: file };
  renderRecording();
  renderJob();
}

function renderJob(job = transcriptionState.job) {
  const previous = transcriptionState.job.state;
  transcriptionState.job = job;
  const running = job.state === "running";
  $("transcribe").hidden = running;
  $("transcribe").disabled = !transcriptionState.file || !appState.cfg.transcribe.installed;
  $("transcribe").classList.toggle("secondary", job.state === "done");
  $("transcribe").textContent = job.state === "done" ? "Transcribe again" : "Transcribe";
  $("transcribe-stop").hidden = !running;
  $("transcribe-meter").hidden = !running;
  $("use-transcript").hidden = job.state !== "done";
  $("transcribe-error").innerHTML = "";

  const elapsed = clock(Date.now() - job.started * 1000);
  const status = $("transcribe-status");
  if (running && job.progress === null) status.textContent = `Loading the model… ${elapsed}. The first time, this includes a download of up to 3 GB.`;
  else if (running) status.textContent = `Transcribing ${job.name}: ${Math.round(job.progress * 100)}% after ${elapsed}.`;
  else if (job.state === "done") status.textContent = `Done: ${fmt(job.text.length)} characters from ${job.name}.`;
  else if (job.state === "stopped") status.textContent = "Stopped.";
  else if (!appState.cfg.transcribe.installed) status.textContent = "Transcription isn't installed yet. See the top of this page.";
  else status.textContent = transcriptionState.file ? "Ready to transcribe. This takes about a quarter as long as the recording." : "Add a recording to start.";
  $("transcribe-bar").style.width = `${Math.round((job.progress || 0) * 100)}%`;
  if (job.state === "error") $("transcribe-error").innerHTML = `<div class="problem">${esc(job.error)}</div>`;
  if (job.state === "done" && previous !== "done") {
    $("transcript-result").hidden = false;
    $("transcript-text").value = job.text;
  }
}

async function openTranscript(name) {
  let t;
  try {
    t = await api(`/api/transcript?name=${encodeURIComponent(name)}`);
  } catch (err) {
    return toast(err.message);
  }
  if (appState.view !== "transcribe") showTranscribe();
  $("transcript-result").hidden = false;
  $("transcript-text").value = t.text;
  $("use-transcript").hidden = false;
  $("transcript-result").scrollIntoView({ block: "start" });
}

function showTranscribe() {
  show("transcribe");
  renderTranscribeMissing();
}

// The update check provides the install command for the transcription extra.
function renderTranscribeMissing() {
  const box = $("transcribe-missing");
  box.hidden = appState.cfg.transcribe.installed;
  if (box.hidden) return;
  const command = UPDATE.state?.transcribe_command;
  const readme = "https://github.com/Arcadia-Science/omnicheck#install-the-app";
  box.innerHTML = command
    ? `<p>Transcription isn't installed. To add it, quit OmniCheck, then paste this into a terminal:</p><pre><code>${esc(command)}</code></pre>
       <p><button class="textlink" type="button" id="transcribe-missing-copy">Copy command</button>. Then open OmniCheck again. It adds about 180 MB to the install.</p>`
    : `<p>Transcription isn't installed. To add it, quit OmniCheck and run the transcription install command in the <a href="${readme}" target="_blank" rel="noopener">README</a>.</p>`;
  if (command) $("transcribe-missing-copy").onclick = () => copyText(command, "Command copied.");
}

function pollJob() {
  clearInterval(transcriptionState.timer);
  transcriptionState.timer = setInterval(async () => {
    try {
      renderJob(await api("/api/transcribe"));
      if (transcriptionState.job.state !== "running") clearInterval(transcriptionState.timer);
    } catch (err) {
      clearInterval(transcriptionState.timer);
      $("transcribe-error").innerHTML = `<div class="problem">Lost contact with the app. Is the terminal still open? (${esc(err.message)})</div>`;
    }
  }, 1000);
}

async function startTranscription() {
  $("transcribe").disabled = true;
  $("transcribe-status").textContent = "Reading the recording…";
  try {
    const { id } = await upload(transcriptionState.file.blob, "recording");
    renderJob(await post("/api/transcribe", { upload: id, model: $("whisper-model").value, terms: $("terms").value }));
    pollJob();
  } catch (err) {
    renderJob();
    $("transcribe-error").innerHTML = `<div class="problem">${esc(err.message)}</div>`;
  }
}

function useTranscript() {
  $("transcript").value = $("transcript-text").value;
  draftState.result = null;
  draftState.fresh = false;
  show("draft");
  refreshEstimate();
  toast("Transcript added.");
}

async function setupTranscribe() {
  const cfg = appState.cfg.transcribe;
  $("whisper-model").innerHTML = Object.entries(cfg.models)
    .map(([id, label]) => `<option value="${esc(id)}">${esc(label)}</option>`).join("");
  try { localStorage.removeItem("omnicheck.terms"); } catch { /* unavailable storage */ }
  $("terms").value = cfg.glossary || "";
  $("recording-input").onchange = (e) => { pickRecording(e.target.files[0]); e.target.value = ""; };
  $("transcribe").onclick = startTranscription;
  $("transcribe-stop").onclick = () => post("/api/transcribe/stop", {}).then(() => toast("Stopping after the current segment…"), (err) => toast(err.message));
  $("use-transcript").onclick = useTranscript;
  renderRecording();
  const job = await api("/api/transcribe");
  renderJob(job);
  if (job.state === "running") pollJob();
}
