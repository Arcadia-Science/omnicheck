"use strict";

// Uploads

function dropzone(el, onFiles) {
  el.addEventListener("click", (e) => { if (!e.target.closest("button")) onFiles(null); });
  el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onFiles(null); } });
  el.addEventListener("dragover", (e) => { e.preventDefault(); el.classList.add("over"); });
  el.addEventListener("dragleave", () => el.classList.remove("over"));
  el.addEventListener("drop", (e) => { e.preventDefault(); el.classList.remove("over"); onFiles([...e.dataTransfer.files]); });
}

// Prevent drops outside upload areas from navigating away.
const draggingFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
window.addEventListener("dragover", (e) => { if (draggingFiles(e) && !e.defaultPrevented) { e.preventDefault(); e.dataTransfer.dropEffect = "none"; } });
window.addEventListener("drop", (e) => {
  if (!draggingFiles(e) || e.defaultPrevented) return;
  e.preventDefault();
  toast("Drop files on one of the upload areas.");
});

const DROP_ONE = 'Drag a file here or <span class="textlink">choose one from your computer</span>';
const DROP_MANY = 'Drag files here or <span class="textlink">choose them from your computer</span>';

// Render an upload slot and return its action button, if present.
function renderUpload(slot, file, { label, hint, action = "Replace", kind = "file" }) {
  if (!file) {
    slot.innerHTML = `<div class="dropzone" tabindex="0" role="button" aria-label="${esc(label)}: drag a file here or choose one">
      ${icon(kind, "upload-icon")}
      <div class="upload-copy"><strong>${esc(label)}</strong>${hint ? `<span>${esc(hint)}</span>` : ""}</div>
      <span class="upload-action">${DROP_ONE}</span></div>`;
    return slot.firstElementChild;
  }
  const meta = file.uploading ? "Uploading…" : [file.size != null ? sizeText(file.size) : "", file.note || ""].filter(Boolean).join(" · ");
  slot.innerHTML = `<div class="file">
    <div class="doc">${esc(ext(file.name).toUpperCase().slice(0, 4))}</div>
    <div class="grow"><div class="name">${esc(file.name)}</div><div class="small muted">${esc(meta)}</div></div>
    ${file.uploading ? '<div class="spinner"></div>' : `<button class="textlink" type="button">${esc(action)}</button>`}
  </div>`;
  return slot.querySelector("button");
}

const PAPER_FORMATS = ["docx", "md", "markdown", "qmd", "rmd", "myst", "tex", "txt", "pdf", "zip"];
// Keep conversion advice in sync with paper.CONVERT_ADVICE.
const CONVERT_ADVICE = {
  doc: "Older Word files (.doc) can't be read. In Word, choose File → Save As → Word Document (.docx).",
  rtf: "Rich Text files can't be read. Open it in Word and save it as a Word Document (.docx).",
  odt: "OpenDocument files can't be read. In LibreOffice or Google Docs, save or download it as Word (.docx).",
  pages: "Pages files can't be read. In Pages, choose File → Export To → Word (.docx).",
  gdoc: "That's a shortcut to a Google Doc, not the document. In Google Docs, choose File → Download → Microsoft Word (.docx).",
  html: "Web pages can't be read. Save the page as PDF, or download the source document as Word (.docx).",
  htm: "Web pages can't be read. Save the page as PDF, or download the source document as Word (.docx).",
  pptx: "Slides can't be read as a paper. Export the deck as a PDF.",
  key: "Slides can't be read as a paper. Export the deck as a PDF.",
};
// Allow unsupported formats in the picker so we can show conversion instructions.
const PAPER_ACCEPT = [...PAPER_FORMATS, ...Object.keys(CONVERT_ADVICE)].map((f) => `.${f}`).join(",");
const formatAdvice = (name, accepted) => CONVERT_ADVICE[ext(name)] || `That format isn't supported. Use ${accepted}.`;
const PAPERS = { list: [], pickers: [], folder: "" };

async function loadPapers() {
  try {
    ({ papers: PAPERS.list, folder: PAPERS.folder } = await api("/api/papers"));
  } catch (err) {
    toast(err.message);
  }
  PAPERS.pickers.forEach(({ render, get, set, onChange }) => {
    const p = get();
    if (p?.id && !PAPERS.list.some((x) => x.id === p.id)) { set(null); onChange(); }
    render();
  });
  renderPaperLibrary();
}

async function uploadPaper(file) {
  if (!PAPER_FORMATS.includes(ext(file.name))) {
    toast(formatAdvice(file.name, "a Word (.docx), Markdown, LaTeX, PDF, or ZIP file"));
    return null;
  }
  const big = tooLarge(file, uploadKind(file.name));
  if (big) {
    toast(big);
    return null;
  }
  try {
    return await api(`/api/papers?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
  } catch (err) {
    toast(err.message);
    return null;
  }
}

// Saved papers (Settings)

const LIBRARY = { uploading: [] };

function renderPaperLibrary() {
  const list = $("paper-library");
  const rows = [...LIBRARY.uploading.map((name) => `<div class="file"><div class="doc">${esc(ext(name).toUpperCase().slice(0, 4))}</div>
      <div class="grow"><div class="name">${esc(name)}</div><div class="small muted">Uploading…</div></div><div class="spinner"></div></div>`),
    ...PAPERS.list.map((p) => `<div class="file"><div class="doc">${esc(ext(p.name).toUpperCase().slice(0, 4))}</div>
      <div class="grow"><div class="name">${esc(p.name)}</div><div class="small muted">${sizeText(p.size)} · Added ${esc(p.date)}${p.figures?.length ? ` · ${plural(p.figures.length, "figure")}` : ""}</div></div>
      <button class="textlink" type="button" data-delete-paper="${esc(p.id)}">Delete</button></div>`)];
  list.innerHTML = rows.length ? rows.join("") : '<p class="small muted">No papers yet.</p>';
  list.querySelectorAll("[data-delete-paper]").forEach((b) => (b.onclick = async () => {
    if (!confirm(`Delete ${b.dataset.deletePaper} from the papers folder? Completed outputs that used it are kept.`)) return;
    try {
      await post("/api/papers/delete", { name: b.dataset.deletePaper });
    } catch (err) {
      return toast(err.message);
    }
    loadPapers();
    toast("Paper deleted.");
  }));
}

function buildPaperLibrary() {
  const input = Object.assign(document.createElement("input"), { type: "file", hidden: true, multiple: true, accept: PAPER_ACCEPT });
  $("paper-library-add").after(input);
  const add = async (files) => {
    for (const file of files) {
      LIBRARY.uploading.push(file.name);
      renderPaperLibrary();
      await uploadPaper(file);
      LIBRARY.uploading.splice(LIBRARY.uploading.indexOf(file.name), 1);
      await loadPapers();
    }
  };
  input.onchange = () => { add([...input.files]); input.value = ""; };
  dropzone($("paper-library-add"), (files) => (files ? add(files) : input.click()));
}

// A shared upload slot reads and writes the selection for the active form.
function paperPicker(slot, get, set, onChange, owner = () => null) {
  const input = Object.assign(document.createElement("input"), { type: "file", hidden: true, accept: PAPER_ACCEPT });
  slot.after(input);
  const choose = (paper) => { set(paper, owner()); render(); onChange(); };
  async function add(file) {
    if (!file || !PAPER_FORMATS.includes(ext(file.name))) return file && uploadPaper(file);
    const form = owner(), placeholder = { uploading: true, name: file.name };
    choose(placeholder);
    const paper = await uploadPaper(file);
    // Ignore the upload if the originating form has a different selection.
    if (get(form) === placeholder) set(paper, form);
    if (owner() === form) { render(); onChange(); }
    loadPapers();
  }
  function render() {
    const paper = get(owner());
    if (paper) {
      const saved = PAPERS.list.find((p) => p.id === paper.id);
      const button = renderUpload(slot, { ...paper, note: saved ? `Added ${saved.date}` : "" }, { action: "Change" });
      if (button) button.onclick = () => choose(null);
      return;
    }
    dropzone(renderUpload(slot, null, { label: "Manuscript", hint: "Word, Markdown, LaTeX, PDF, or a ZIP folder." }),
      (files) => (files ? add(files[0]) : input.click()));
    if (!PAPERS.list.length) return;
    slot.insertAdjacentHTML("beforeend", `<label class="field saved-paper"><span>Or choose a paper you've added:</span>
      <select><option value="">Choose a paper</option>${PAPERS.list.map((p) => `<option value="${esc(p.id)}">${esc(p.name)} · ${esc(p.date)}</option>`).join("")}</select></label>`);
    slot.querySelector("select").onchange = (e) => choose(PAPERS.list.find((p) => p.id === e.target.value) || null);
  }
  input.onchange = () => { add(input.files[0]); input.value = ""; };
  PAPERS.pickers.push({ render, get: () => get(owner()), set: (p) => set(p, owner()), onChange });
  render();
  return render;
}
