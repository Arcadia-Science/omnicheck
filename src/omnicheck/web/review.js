"use strict";

const SETTINGS_LINK = '<button class="textlink" type="button" data-goto="settings">Settings</button>';
const FULL_PATH_HELP = "To copy a folder's full path on a Mac, hold Option, right-click the folder, and choose Copy as Pathname. On Windows, hold Shift, right-click it, and choose Copy as path.";
const ASSET_INPUTS = {
  protocol: {
    what: "protocols.io link",
    placeholder: "https://www.protocols.io/view/… or its DOI",
    accept: ".pdf,.docx,.md,.markdown,.txt,.json",
    tooLarge: "Save the protocol as a smaller PDF, without large images, or as a Word file.",
    folderDrop: "Folders can't be added here. Upload the protocol files themselves.",
    summary: "How to add protocols",
    help: [
      "Upload a PDF, Word, Markdown, text, or protocols.io JSON file. Each protocol is reviewed separately.",
      `For a protocols.io link or DOI, add a free protocols.io access token in ${SETTINGS_LINK}. Both public and private links need a token.`,
    ],
  },
  zenodo: {
    what: "Zenodo link",
    placeholder: "https://zenodo.org/records/… or its DOI",
    accept: "",
    tooLarge: "For a large dataset, upload its README and a small sample of each kind of file, or put it on Zenodo and add the link.",
    folderDrop: "Folders can't be added here. Upload a ZIP of the folder. On a Mac, right-click the folder and choose Compress; on Windows, right-click it and choose Send to → Compressed (zipped) folder.",
    several: "To review several files as one dataset, upload them as a ZIP. On a Mac, select the files, right-click, and choose Compress; on Windows, select them, right-click, and choose Send to → Compressed (zipped) folder.",
    summary: "How to add data and which files are read",
    help: [
      "Add a Zenodo link or DOI, or upload your data files. To review several files as one dataset, upload them as a ZIP.",
      "For Zenodo, the reviewer sees the record, file list, and up to three small READMEs. For uploads, it reads READMEs and the start of up to 10 text files, such as CSV, TSV, JSON, FASTA, BED, or GFF. Describe other files, like .xlsx or .h5, in a README.",
      `For an unpublished Zenodo draft, use its share link or add a Zenodo token in ${SETTINGS_LINK} to use the draft URL or reserved DOI.`,
      "For GEO, SRA, ENA, or other archives, upload a README or sample files. An accession in the note adds context but won't start a check or fetch data.",
    ],
  },
  code: {
    what: "GitHub repository or folder on this computer",
    placeholder: "https://github.com/you/analysis or /Users/you/code/analysis",
    accept: "",
    tooLarge: "Upload a ZIP without data files, or add the repository's GitHub link or its folder on this computer instead.",
    folderDrop: `Folders can't be dropped here. Type the folder's full path in the box and click Add, or upload a ZIP of it. ${FULL_PATH_HELP}`,
    several: "To review several files as one body of code, upload them as a ZIP, or add their folder's full path. On a Mac, select the files, right-click, and choose Compress; on Windows, select them, right-click, and choose Send to → Compressed (zipped) folder.",
    summary: "How to add code from GitHub, a folder, or a ZIP",
    help: [
      `Link to a GitHub repository or a specific branch, tag, commit, or release (for example <span class="mono">…/tree/branch-name</span>). For a private repository, add a GitHub token in ${SETTINGS_LINK}.`,
      "To review a folder on your computer, including a single folder from a repository, paste its full path or upload a ZIP of it.",
      FULL_PATH_HELP,
    ],
  },
};
const FIGURE_FORMATS = ["md", "markdown", "qmd", "rmd", "myst", "tex", "txt"];

const reviewState = {
  paper: null,          // {id, name, size, figures} | {uploading, name}
  figures: [],          // shared by all tools using this paper
  figureChanges: [],    // pending changes {paper, name, removing?}
  assets: {},           // links, folders, and uploads by input type
  checks: new Set(),    // selected reviewer tags
  withInput: new Set(), // checks with inputs at the last update
  omnireport: true,     // request cross-checking when eligible
  notes: {},
  settings: [],
  preset: null,
  limits: {},
  plan: null,
  planId: null,
  rev: 0,               // only use plans for the current form revision
  estimating: false,
  estimateRev: null,
  lastLog: "",
  error: "",
  run: null,
};

function invalidate() {
  reviewState.rev++;
  if (reviewState.plan || reviewState.error) {
    reviewState.plan = null;
    reviewState.planId = null;
    reviewState.error = "";
  }
  saveSetup();
  renderPanel();
}

const SETUP_KEY = "omnicheck.review.v1";

// Keep manuscript inputs in this tab only.
const FORM_KEY = "omnicheck.review.form";

function saveSetup() {
  if (!appState.cfg) return;
  stored.set(SETUP_KEY, { omnireport: reviewState.omnireport, settings: reviewState.settings, preset: reviewState.preset, limits: reviewState.limits });
  tabStore.set(FORM_KEY, {
    paper: reviewState.paper?.id ? reviewState.paper : null,
    assets: Object.fromEntries(Object.entries(reviewState.assets).map(([kind, list]) => [kind, list.filter((a) => !a.uploading)])),
    checks: [...reviewState.checks],
    notes: reviewState.notes,
  });
}

function restoreForm() {
  const form = tabStore.get(FORM_KEY);
  if (!form) return;
  reviewState.paper = form.paper;
  reviewState.assets = form.assets || {};
  reviewState.notes = form.notes || {};
  reviewState.figures = paperFigures();
  reviewState.checks = new Set(form.checks);
  reviewState.withInput = new Set(appState.cfg.checks.filter((c) => inputCount(c) > 0).map((c) => c.tag));
}

// Paper and figures

function renderPaper() {
  $("extras-block").hidden = !(reviewState.paper && !reviewState.paper.uploading && FIGURE_FORMATS.includes(ext(reviewState.paper.name)));
  renderExtras();
  updateChecks();
}

function paperFigures() {
  if (!reviewState.paper || !reviewState.paper.id) return [];
  return (PAPERS.list.find((p) => p.id === reviewState.paper.id) || reviewState.paper).figures || [];
}

const figuresChanging = () => reviewState.figureChanges.some((c) => c.paper === reviewState.paper?.id);

function renderExtras() {
  const slot = $("extras-slot");
  const changes = reviewState.figureChanges.filter((c) => c.paper === reviewState.paper?.id);
  const row = (name, note, action) => `<div class="file">
      <div class="doc">${esc(ext(name).toUpperCase().slice(0, 4))}</div>
      <div class="grow"><div class="name">${esc(name)}</div><div class="small muted">${note}</div></div>${action}</div>`;
  const rows = [
    ...reviewState.figures.filter((f) => !changes.some((c) => c.removing && c.name === f.name))
      .map((f) => row(f.name, sizeText(f.size), `<button class="textlink" data-remove="${esc(f.name)}">Remove</button>`)),
    ...changes.map((c) => row(c.name, c.removing ? "Removing…" : "Uploading…", '<div class="spinner"></div>')),
  ].join("");
  slot.innerHTML = `${rows}<div class="dropzone compact" tabindex="0" role="button" aria-label="Figure files: drag files here or choose them" style="${rows ? "margin-top:8px" : ""}">
    <span class="mono">+</span><span class="upload-copy">Figure files</span><span class="upload-action">${DROP_MANY}</span></div>`;
  slot.querySelectorAll("[data-remove]").forEach((b) => (b.onclick = () => removeFigure(b.dataset.remove)));
  dropzone(slot.querySelector(".dropzone"), (files) => (files ? addExtras(files) : $("extras-input").click()));
}

// Attach figures to the paper selected at upload time.
async function addExtras(files) {
  const paper = reviewState.paper && reviewState.paper.id;
  if (!paper || !files.length) return;
  const entries = Array.from(files, (file) => ({ paper, name: file.name }));
  reviewState.figureChanges.push(...entries);  // block preparation until the batch completes
  invalidate();
  renderExtras();
  for (const [i, entry] of entries.entries()) {
    try {
      const big = tooLarge(files[i], "file");
      if (big) throw new Error(big);
      const { figures } = await api(`/api/papers/figure?paper=${encodeURIComponent(paper)}&name=${encodeURIComponent(entry.name)}`,
        { method: "POST", body: files[i] });
      if (reviewState.paper?.id === paper) reviewState.figures = figures;
    } catch (err) {
      toast(err.message);
    }
    reviewState.figureChanges.splice(reviewState.figureChanges.indexOf(entry), 1);
    renderExtras();
  }
  invalidate();
  loadPapers();
}

async function removeFigure(name) {
  const paper = reviewState.paper.id;
  const entry = { paper, name, removing: true };
  reviewState.figureChanges.push(entry);
  invalidate();
  renderExtras();
  try {
    const { figures } = await post("/api/papers/figure/delete", { paper, name });
    if (reviewState.paper?.id === paper) reviewState.figures = figures;
  } catch (err) {
    toast(err.message);
  }
  reviewState.figureChanges.splice(reviewState.figureChanges.indexOf(entry), 1);
  invalidate();
  renderExtras();
  loadPapers();
}

// Protocols, data, and code

const assetsUploading = () => Object.values(reviewState.assets).some((list) => list.some((a) => a.uploading));

async function addAssetText(kind, card) {
  const field = card.querySelector("[data-role=asset-text]");
  const text = field.value.trim();
  if (!text) return;
  let found;
  try {
    found = await post("/api/links", { text, kind });
  } catch (err) {
    return toast(err.message);
  }
  const list = reviewState.assets[kind];
  const errors = [...found.messages];
  const left = [...found.unknown];
  for (const link of found.links) {
    if (link.kind !== kind) {
      const other = appState.cfg.checks.find((c) => c.input === link.kind);
      errors.push(kind === "zenodo" && link.kind === "code"
        ? `GitHub repositories are reviewed under ${other ? other.label : "Code"}. If this one holds your data, download it from GitHub (Code → Download ZIP) and upload the ZIP here: ${link.label}`
        : `That's a ${ASSET_INPUTS[link.kind].what}. Add it under ${other ? other.label : "its check"}: ${link.label}`);
      left.push(link.target);
    } else if (!list.some((a) => a.text === link.target)) {
      list.push({ text: link.target, label: link.label });
    }
  }
  field.value = left.join(" ");
  card.querySelector("[data-role=asset-error]").innerHTML = notices(errors, "problem");
  updateChecks();
  invalidate();
}

const tooLargeFor = (kind, file) => {
  const big = tooLarge(file, uploadKind(file.name));
  return big && `${big} ${ASSET_INPUTS[kind].tooLarge}`;
};

async function addAssetFiles(kind, files) {
  files = Array.from(files);
  // Each upload gets a separate review. Group related files in a ZIP.
  if (ASSET_INPUTS[kind].several && files.length > 1) return toast(ASSET_INPUTS[kind].several);
  const entries = files.map((file) => ({ name: file.name, uploading: true }));
  if (!entries.length) return;
  reviewState.assets[kind].push(...entries);
  updateChecks();
  invalidate();
  for (const [i, entry] of entries.entries()) {
    try {
      const big = tooLargeFor(kind, files[i]);
      if (big) throw new Error(big);
      const r = await api(`/api/assets/upload?name=${encodeURIComponent(entry.name)}`, { method: "POST", body: files[i] });
      Object.assign(entry, { upload: r.id, name: r.name, size: r.size, uploading: false });
    } catch (err) {
      const at = reviewState.assets[kind].indexOf(entry);
      if (at >= 0) reviewState.assets[kind].splice(at, 1);
      toast(err.message);
    }
    updateChecks();
    invalidate();
  }
}

function droppedFolders(e) {
  return [...(e.dataTransfer.items || [])].some((item) => item.kind === "file" && item.webkitGetAsEntry?.()?.isDirectory);
}

function removeAsset(kind, entry) {
  reviewState.assets[kind].splice(reviewState.assets[kind].indexOf(entry), 1);
  updateChecks();
  invalidate();
}

// Reserve button space even on rows without a Remove action.
const assetRow = (text, note = "", remove = `<button class="textlink spacer" type="button">Remove</button>`) =>
  `<li><span class="asset" title="${esc(text)}"><span class="asset-name">${esc(text)}</span>${note ? `<span class="asset-note">${note}</span>` : ""}</span>${remove}</li>`;

function renderAssetList(card, kind) {
  const ul = card.querySelector("[data-role=asset-list]");
  const list = reviewState.assets[kind];
  ul.innerHTML = list.map((a, i) => {
    const text = a.label || a.text || a.name;
    const note = a.uploading ? "Uploading…" : a.upload ? sizeText(a.size) : "";
    return assetRow(text, note, `<button class="textlink" type="button" data-i="${i}" aria-label="Remove ${esc(text)}">Remove</button>`);
  }).join("");
  ul.querySelectorAll("[data-i]").forEach((b) => (b.onclick = () => removeAsset(kind, list[Number(b.dataset.i)])));
}

function assetEntry(c) {
  const a = ASSET_INPUTS[c.input];
  if (!a) return "";
  return `<div class="asset-entry" data-role="entry">
      <details class="format-help">
        <summary>${esc(a.summary)}</summary>
        ${a.help.map((paragraph) => `<p>${paragraph}</p>`).join("")}
      </details>
      <ul class="asset-list" data-role="asset-list"></ul>
      <div class="asset-add">
        <input type="text" data-role="asset-text" spellcheck="false" placeholder="${esc(a.placeholder)}" aria-label="${esc(c.label)}: ${esc(a.what)}${c.input === "code" ? "" : " or DOI"}">
        <button class="choice" type="button" data-role="asset-add">Add</button>
        <button class="choice" type="button" data-role="asset-upload">Upload files</button>
        <input type="file" data-role="asset-file" ${a.several ? "" : "multiple"} hidden ${a.accept ? `accept="${a.accept}"` : ""}>
      </div>
      <div data-role="asset-error" aria-live="polite"></div>
    </div>`;
}

function wireAssetEntry(card, kind) {
  const entry = card.querySelector("[data-role=entry]");
  if (!entry) return;
  reviewState.assets[kind] = reviewState.assets[kind] || [];
  const field = entry.querySelector("[data-role=asset-text]");
  const picker = entry.querySelector("[data-role=asset-file]");
  entry.querySelector("[data-role=asset-add]").onclick = () => addAssetText(kind, card);
  field.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); addAssetText(kind, card); } };
  field.oninput = () => {
    if (!field.value.trim()) entry.querySelector("[data-role=asset-error]").innerHTML = "";
    if (reviewState.plan) invalidate();
  };
  entry.querySelector("[data-role=asset-upload]").onclick = () => picker.click();
  picker.onchange = () => { addAssetFiles(kind, [...picker.files]); picker.value = ""; };
  entry.addEventListener("dragover", (e) => { e.preventDefault(); entry.classList.add("over"); });
  entry.addEventListener("dragleave", (e) => { if (!entry.contains(e.relatedTarget)) entry.classList.remove("over"); });
  entry.addEventListener("drop", (e) => {
    e.preventDefault();
    entry.classList.remove("over");
    if (droppedFolders(e)) {
      entry.querySelector("[data-role=asset-error]").innerHTML = notices([ASSET_INPUTS[kind].folderDrop], "problem");
      return;
    }
    addAssetFiles(kind, [...e.dataTransfer.files]);
  });
  entry.querySelectorAll("[data-goto]").forEach((b) => (b.onclick = () => goTo(b.dataset.goto)));
}

// Checks

const noteEntry = (tag, label) => `<div class="note-row"><button class="note-btn" type="button" data-role="note-toggle" aria-controls="note-${tag}">${icon("pencil")}<span>Add a note</span></button></div>
      <textarea id="note-${tag}" data-role="note" aria-label="Note for ${esc(label)}" placeholder="Context or questions for this check" hidden></textarea>`;
const OMNI_LABEL = "Inconsistencies";

function buildChecks() {
  const wrap = $("checks");
  const cards = appState.cfg.checks.map((c) => `<div class="check" data-tag="${c.tag}">
      <label class="check-top">
        <input type="checkbox">
        <span class="box" aria-hidden="true"></span>
        <span class="check-copy"><span class="check-title">${esc(c.label)}</span><span class="check-desc">${esc(c.description)}</span></span>
      </label>
      <div class="check-foot"><span class="muted" data-role="reads"></span></div>
      ${c.input === "pub" ? `<div class="asset-entry"><ul class="asset-list" data-role="assets"></ul></div>` : assetEntry(c)}
      ${noteEntry(c.tag, c.label)}
    </div>`);
  cards.push(`<div class="check" data-tag="consolidator">
      <label class="check-top">
        <input type="checkbox">
        <span class="box" aria-hidden="true"></span>
        <span class="check-copy"><span class="check-title">${OMNI_LABEL}</span><span class="check-desc">Do your paper, its figures, and your protocols, data, and code agree with each other?</span></span>
      </label>
      <div class="check-foot"><span class="muted" data-role="reads"></span></div>
      ${noteEntry("consolidator", OMNI_LABEL)}
    </div>`);
  wrap.innerHTML = cards.join("");
  wrap.querySelectorAll(".check").forEach((card) => {
    const tag = card.dataset.tag;
    const check = appState.cfg.checks.find((c) => c.tag === tag);
    if (check && check.input !== "pub") wireAssetEntry(card, check.input);
    const box = card.querySelector("input[type=checkbox]");
    box.onchange = () => {
      if (tag === "consolidator") reviewState.omnireport = box.checked;
      else box.checked ? reviewState.checks.add(tag) : reviewState.checks.delete(tag);
      updateChecks();
      invalidate();
    };
    const note = card.querySelector("[data-role=note]");
    const toggle = card.querySelector("[data-role=note-toggle]");
    const open = (on) => { note.hidden = !on; toggle.parentElement.hidden = on; };
    note.value = reviewState.notes[tag] || "";
    open(Boolean(note.value.trim()));
    toggle.onclick = () => { open(true); note.focus(); };
    note.onblur = () => { if (!note.value.trim()) open(false); };
    note.oninput = () => { reviewState.notes[tag] = note.value; invalidate(); };
  });
  updateChecks();
}

const hasPaper = () => Boolean(reviewState.paper && reviewState.paper.id);

const checkInputs = (c) => (c.input === "pub" ? (hasPaper() ? [reviewState.paper.name] : [])
  : (reviewState.assets[c.input] || []).filter((a) => !a.uploading).map((a) => a.text || a.name));
const inputCount = (c) => checkInputs(c).length;

function activeChecks() {
  return appState.cfg.checks.filter((c) => reviewState.checks.has(c.tag) && inputCount(c) > 0);
}

const reviewCount = () => activeChecks().reduce((sum, c) => sum + inputCount(c), 0);

// Count materials as in pipeline.worth_combining().
const documentCount = () => Number(hasPaper()) + activeChecks().filter((c) => c.input !== "pub").reduce((sum, c) => sum + inputCount(c), 0);
const omniWorthIt = () => reviewCount() >= 1 && documentCount() >= 2;
const omniPlanned = () => reviewState.omnireport && omniWorthIt();

function setCheck(card, on, available) {
  const box = card.querySelector("input[type=checkbox]");
  box.checked = on;
  box.disabled = !available;
  card.classList.toggle("idle", !on);
  card.classList.toggle("empty", !available);
}

// Select a check on its first input and clear it on its last removal. Preserve manual choices in between.
function updateChecks() {
  appState.cfg.checks.forEach((c) => {
    const card = $("checks").querySelector(`[data-tag="${c.tag}"]`);
    const inputs = checkInputs(c);
    if (inputs.length && !reviewState.withInput.has(c.tag)) reviewState.checks.add(c.tag);
    if (!inputs.length) reviewState.checks.delete(c.tag);
    inputs.length ? reviewState.withInput.add(c.tag) : reviewState.withInput.delete(c.tag);
    setCheck(card, reviewState.checks.has(c.tag), inputs.length > 0);
    if (c.input === "pub") {
      const ul = card.querySelector("[data-role=assets]");
      ul.innerHTML = inputs.map((text) => assetRow(text)).join("");
      ul.parentElement.hidden = !inputs.length;
    }
    else renderAssetList(card, c.input);
    card.querySelector("[data-role=reads]").textContent = inputs.length ? "" : c.input === "pub" ? "No paper added" : "Nothing added";
  });
  const omni = $("checks").querySelector('[data-tag="consolidator"]');
  setCheck(omni, omniPlanned(), omniWorthIt());
  omni.querySelector("[data-role=reads]").textContent = !omniWorthIt() ? "Needs two or more materials"
    : reviewState.omnireport ? `Compares ${plural(documentCount(), "material")}` : "";
  renderPanel();
}

function showReview() {
  if (reviewState.run && !reviewState.run.finished) return show("run");
  setTitle("");
  show("review");
}

// Start

function setupReview() {
  reviewState.settings = clone(appState.cfg.settings.rows);
  restoreSetup();
  restoreForm();
  paperPicker($("paper-slot"), () => reviewState.paper, (p) => (reviewState.paper = p), () => { reviewState.figures = paperFigures(); renderPaper(); invalidate(); });
  $("extras-input").onchange = (e) => { addExtras([...e.target.files]); e.target.value = ""; };
  keyListeners.push(() => { renderReviewPresets(); invalidate(); });
  priceListeners.push(() => { renderSettingsTable(); invalidate(); });
  buildChecks();
  buildSettings();
  if (isCustom(reviewState.preset)) $("advanced").open = true;
  renderPaper();
  renderPanel();
  setupPlanPanel();
}

// Restore compatible settings and use defaults for unknown steps.
function restoreSetup() {
  const saved = stored.get(SETUP_KEY);
  if (!saved) return;
  if (typeof saved.omnireport === "boolean") reviewState.omnireport = saved.omnireport;
  const sameSteps = (rows) => Array.isArray(rows) && rows.length === reviewState.settings.length
    && rows.every((row, i) => Array.isArray(row) && row[0] === reviewState.settings[i][0]);
  const restored = restorePreset({ preset: saved.preset, rows: saved.settings }, "review", sameSteps);
  if (restored) ({ rows: reviewState.settings, preset: reviewState.preset } = restored);
  for (const [k, v] of Object.entries(saved.limits || {})) {
    if (appState.cfg.limits[k] && typeof v === "number" && v >= appState.cfg.limits[k].min) appState.cfg.limits[k].value = v;
  }
}
