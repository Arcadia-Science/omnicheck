"use strict";

// The server sanitizes Markdown and optionally turns bullets into checkboxes.
async function renderInto(el, text, tasks) {
  const revision = Symbol();
  el.renderRevision = revision;
  el.textContent = text;
  try {
    const { html } = await post("/api/render", { text, tasks });
    if (el.renderRevision !== revision) return false;
    el.innerHTML = html;
    return true;
  } catch (err) {
    if (el.renderRevision === revision) throw err;
    return false;
  }
}

const MATH_KEY = "omnicheck.formatMath";
let formatMath = stored.get(MATH_KEY) !== false;
const mathViews = [];  // { root, copyable, toggle }

function renderMath(root, copyable) {
  if (formatMath && !window.katex) {
    window.addEventListener("load", () => window.katex && renderMath(root, copyable), { once: true });
  }
  root.querySelectorAll(".math").forEach((el) => {
    const tex = el.dataset.tex;
    el.textContent = el.dataset.source;
    el.classList.toggle("raw", !formatMath);
    if (formatMath && window.katex) {
      try {
        window.katex.render(tex, el, { displayMode: el.classList.contains("display"), throwOnError: false,
          trust: false, maxExpand: 1000, maxSize: 25 });
      } catch { /* raw TeX stays */ }
    }
    const copyHere = copyable && formatMath;
    el.classList.toggle("copyable", copyHere);
    if (!copyHere) {
      el.onclick = el.onkeydown = null;
      ["tabindex", "role", "aria-label"].forEach((a) => el.removeAttribute(a));
      return;
    }
    el.tabIndex = 0;
    el.setAttribute("role", "button");
    el.setAttribute("aria-label", `Copy TeX: ${tex}`);
    const copy = async () => {
      try { await navigator.clipboard.writeText(tex); toast(`Copied the TeX: ${tex.length > 60 ? `${tex.slice(0, 57)}…` : tex}`); }
      catch { toast("Couldn't copy. Turn off Format math and select the text instead."); }
    };
    el.onclick = copy;
    el.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); copy(); } };
  });
}

function setFormatMath(on) {
  formatMath = on;
  stored.set(MATH_KEY, formatMath);
  mathViews.forEach(({ root, copyable, toggle }) => {
    if (toggle) toggle.checked = formatMath;
    renderMath(root, copyable);
  });
}

function wireMathToggle(toggle, root, copyable = true) {
  mathViews.push({ root, copyable, toggle });
  if (toggle) toggle.onchange = () => setFormatMath(toggle.checked);
}

function syncMathToggle(wrap, toggle, root, show = true) {
  wrap.hidden = !show || !root.querySelector(".math");
  toggle.checked = formatMath;
}

function plainTextFromDom(root) {
  if (!root.children?.length) return (root.innerText ?? root.textContent ?? "").trim();
  const blocks = [];
  for (const el of root.children) {
    if (el.tagName === "HR") {
      blocks.push("---");
    } else if (el.tagName === "UL" || el.tagName === "OL") {
      const items = [...(el.children || [])].map((li) => (li.textContent || "").trim()).filter(Boolean);
      blocks.push(items.length ? items.join("\n") : (el.textContent || "").trim());
    } else {
      const text = (el.textContent || "").trim();
      if (text) blocks.push(text);
    }
  }
  return blocks.filter(Boolean).join("\n\n");
}

async function copyRendered(el, markdownText, { filtered = false } = {}) {
  const copy = el.cloneNode(true);
  const hidden = copy.querySelectorAll("[hidden]");
  hidden.forEach((part) => part.remove());  // copy only visible entries
  copy.querySelectorAll(".math").forEach((m) => m.replaceWith(m.dataset.source));
  copy.querySelectorAll("input.task").forEach((box) => box.replaceWith(box.checked ? "☑ " : "☐ "));
  const plain = (hidden.length && !filtered) || markdownText == null ? plainTextFromDom(copy) : markdownText;
  try {
    await navigator.clipboard.write([new ClipboardItem({
      "text/html": new Blob([copy.innerHTML], { type: "text/html" }),
      "text/plain": new Blob([plain], { type: "text/plain" }),
    })]);
  } catch {
    try { await navigator.clipboard.writeText(plain); } catch { return toast("Couldn't copy. Use Download instead."); }
  }
  toast("Copied. Paste it into a doc, email, or message.");
}

function copyText(text, message) {
  navigator.clipboard.writeText(text).then(() => toast(message), () => toast("Couldn't copy. Use Download instead."));
}

function saveBlob(blob, filename) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);  // immediate revocation can cancel the download
}
const downloadText = (text, filename) => saveBlob(new Blob([text], { type: "text/markdown;charset=utf-8" }), filename);

async function downloadDocx(text, filename) {
  try {
    const res = await fetch("/api/export/docx", {
      method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify({ text, name: filename }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || `Something went wrong (${res.status}).`);
    saveBlob(await res.blob(), filename);
  } catch (err) {
    toast(`Couldn't make the Word file: ${err.message}`);
  }
}

function printDoc(el, title) {
  const area = $("print-area"), before = document.title;
  area.innerHTML = el.innerHTML;
  document.title = title;  // suggested PDF filename
  document.body.classList.add("printing");
  window.addEventListener("afterprint", () => {
    document.body.classList.remove("printing");
    area.innerHTML = "";
    document.title = before;
  }, { once: true });
  window.print();
}

// get() supplies {text, name, el} and optional Markdown for Word export (docx).
function wireDownload(menu, get) {
  menu.querySelectorAll("[data-format]").forEach((b) => (b.onclick = () => {
    menu.open = false;
    const { text, name, el, docx } = get();
    if (b.dataset.format === "md") downloadText(text, `${name}.md`);
    if (b.dataset.format === "docx") downloadDocx(docx ?? text, `${name}.docx`);
    if (b.dataset.format === "pdf") printDoc(el, name);
  }));
}
window.addEventListener("click", (e) => {
  document.querySelectorAll("details.menu[open]").forEach((d) => { if (!d.contains(e.target)) d.open = false; });
});
