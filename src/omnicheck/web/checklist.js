"use strict";

// Include flagged inconsistencies, failing checklist items, and the code review's Must fix section.
const MUST_FIX = /^(❌|🚩)/u;
const STATUS_LINE = /^(❌|⚠|✅|⬜|🚩)/u;
// Keep coverage warnings in filtered reports, including reports from older versions.
const COVERAGE = /^(?:This check didn't run:|This review (?:didn't finish:|was cut short |may be incomplete)|Not (?:checked|assessed):|⚠️? (?:The inconsistency check|Cut short,|Incomplete checks:))/u;
const isSection = (el) => /^H[12]$/.test(el.tagName);

// Group each status or subheading with its following detail lines.
function markMustFix(root) {
  let must = false;
  for (const el of root.children) {
    const text = el.textContent.trim();
    if (isSection(el)) must = el.tagName === "H2" && MUST_FIX.test(text);
    else if (/^H[3-6]$/.test(el.tagName) || STATUS_LINE.test(text)) must = MUST_FIX.test(text);
    if (must || COVERAGE.test(text)) el.dataset.must = "";
  }
}

function mustFixActive() {
  return resultState.mode === "read" && resultState.mustOnly && $("doc").querySelectorAll("[data-must] input.task").length > 0;
}

const ASSET_MD = /^(?:<https?:\/\/[^>\s]+>|\[[^\]]+\]\(https?:\/\/[^)\s]+\)|`[^`\n]+`)$/;

// Match the top-level blocks produced by render_markdown().
function markdownBlocks(text) {
  const blocks = [];
  let cur = [], fence = false;
  const flush = () => { if (cur.length) { blocks.push(cur.join("\n")); cur = []; } };
  const isList = (l) => /^\s*(?:[-*+]|\d+[.)])\s/.test(l);
  for (const line of text.replace(/\r\n/g, "\n").split("\n")) {
    if (line.trimStart().startsWith("```")) {
      if (!fence) flush();
      cur.push(line);
      fence = !fence;
      if (!fence) flush();
      continue;
    }
    if (fence) { cur.push(line); continue; }
    if (!line.trim()) { flush(); continue; }
    if (/^#{1,6}[ \t]+\S/.test(line) || /^(-{3,}|\*{3,}|_{3,})[ \t]*$/.test(line)) {
      flush();
      blocks.push(line);
      continue;
    }
    if (cur.length && isList(line) && !line.startsWith(" ") && !line.startsWith("\t") && !isList(cur[cur.length - 1])) {
      flush();
    }
    cur.push(line);
  }
  flush();
  return blocks;
}

// Apply the same filter to the display, clipboard, and downloads.
function mustFixMarkdown(text) {
  const parts = markdownBlocks(text).map((raw) => {
    if (raw.trimStart().startsWith("```")) return { raw, tag: "CODE", text: "", must: false, asset: false, hidden: false };
    const h = raw.match(/^(#{1,6})[ \t]+(.+?)[ \t]*$/);
    if (h) return { raw, tag: `H${h[1].length}`, text: h[2].replace(/^[*_`]+|[*_`]+$/g, "").trim(), must: false, asset: false, hidden: false };
    const plain = raw.replace(/^\s*(?:>\s*|[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)/, "").replace(/^[*_`]+/, "").trim();
    return { raw, tag: "BLOCK", text: plain, must: false, asset: false, hidden: false };
  });
  let must = false;
  parts.forEach((b, i) => {
    if (parts[i - 1]?.tag === "H1" && b.tag === "BLOCK" && ASSET_MD.test(b.raw.trim())) b.asset = true;
    if (b.tag === "H1" || b.tag === "H2") must = b.tag === "H2" && MUST_FIX.test(b.text);
    else if (/^H[3-6]$/.test(b.tag) || STATUS_LINE.test(b.text)) must = MUST_FIX.test(b.text);
    b.must = must || COVERAGE.test(b.text);
  });
  const isSec = (b) => b.tag === "H1" || b.tag === "H2";
  const isTitle = (b, i) => i === 1 && parts[0]?.tag === "H1" && /^omnireport$/i.test(parts[0].text)
    && b.tag === "BLOCK" && !STATUS_LINE.test(b.text) && !/^(-{3,}|\*{3,}|_{3,})[ \t]*$/.test(b.raw);
  parts.forEach((b, i) => { b.hidden = !isSec(b) && !b.must && !b.asset && !isTitle(b, i); });
  const after = (i, stop) => { const rest = parts.slice(i + 1); const end = rest.findIndex(stop); return end < 0 ? rest : rest.slice(0, end); };
  parts.forEach((b, i) => { if (b.tag === "H2" && !after(i, isSec).some((x) => !x.hidden)) b.hidden = true; });
  const out = [];
  parts.forEach((b, i) => {
    if (b.hidden) return;
    out.push(b.raw);
    if (b.tag === "H1" && i > 0 && !after(i, (x) => x.tag === "H1").some((x) => x.must)) {
      if (!parts[i + 1]?.asset) out.push("No must-fix items.");
    } else if (b.asset && i > 1 && parts[i - 1]?.tag === "H1" && !after(i - 1, (x) => x.tag === "H1").some((x) => x.must)) {
      out.push("No must-fix items.");
    }
  });
  return out.join("\n\n") + (out.length ? "\n" : "");
}

const shownMarkdown = () => (mustFixActive() ? mustFixMarkdown(resultState.text) : resultState.text);

function showMustFix() {
  const doc = $("doc");
  const fixes = doc.querySelectorAll("[data-must] input.task").length;
  const on = resultState.mode === "read" && resultState.mustOnly && fixes > 0;
  doc.querySelectorAll("[data-none]").forEach((el) => el.remove());
  const parts = [...doc.children];
  // Keep source links with their review headings.
  parts.forEach((el) => (el.hidden = on && !isSection(el) && !("must" in el.dataset) && !el.matches("h1 + p.asset")));
  const after = (i, stop) => { const rest = parts.slice(i + 1); const end = rest.findIndex(stop); return end < 0 ? rest : rest.slice(0, end); };
  if (on) {
    parts.forEach((el, i) => {
      // Hide empty sections but keep a summary for each check.
      if (el.tagName === "H2" && !after(i, isSection).some((x) => !x.hidden)) el.hidden = true;
      if (el.tagName === "H1" && i > 0 && !after(i, (x) => x.tagName === "H1").some((x) => "must" in x.dataset)) {
        (el.nextElementSibling?.matches("p.asset") ? el.nextElementSibling : el)
          .insertAdjacentHTML("afterend", '<p class="small muted" data-none>No must-fix items.</p>');
      }
    });
  }
  $("must-toggle-wrap").hidden = resultState.mode !== "read" || !fixes;
  $("must-toggle").checked = on;
  $("must-toggle-text").textContent = `Must fix only (${fixes} ${fixes === 1 ? "fix" : "fixes"})`;
  renderOutline();
}

$("must-toggle").onchange = () => {
  resultState.mustOnly = $("must-toggle").checked;
  showMustFix();
  scrollToReader();
};

// Store checkbox state as Markdown task markers in the review file.
const TASK_LINE = /^\s*[-*+]\s+/;
const DONE_LINE = /^\s*[-*+]\s+\[[xX]\]\s/;

function wireTasks() {
  const run = resultState.run;
  const path = resultState.path;
  $("doc").querySelectorAll("input.task").forEach((box) => {
    if (resultState.readonly) return void (box.disabled = true);
    box.onchange = async () => {
      const line = +box.dataset.line;
      const expect = resultState.text.split("\n")[line];
      const done = box.checked;
      box.disabled = true;
      resultState.pendingTasks++;
      syncEditButton();
      try {
        const res = await post("/api/task", { run, path, line, done, expect });
        if (resultState.run !== run || resultState.path !== path || !box.isConnected) return;
        const lines = resultState.text.split("\n");  // merge with any other completed saves
        lines[line] = res.line;
        resultState.text = lines.join("\n");
      } catch (err) {
        box.checked = !done;
        toast(err.message);
      } finally {
        box.disabled = false;
        resultState.pendingTasks--;
        syncEditButton();
      }
      if (resultState.run === run && resultState.path === path && box.isConnected) updateTaskProgress();
    };
  });
}

function taskLines(text) {
  let fence = false;
  return text.split("\n").map((line) => {
    if (line.trimStart().startsWith("```")) fence = !fence;
    const task = !fence && TASK_LINE.test(line);
    return { line, task, done: task && DONE_LINE.test(line) };
  });
}

function updateTaskProgress() {
  const tasks = taskLines(resultState.text).filter((t) => t.task);
  const done = tasks.filter((t) => t.done).length;
  const reading = resultState.mode === "read";
  $("task-progress").textContent = reading && tasks.length ? `${done} of ${tasks.length} ${tasks.length === 1 ? "fix" : "fixes"} ticked` : "";
  $("clear-ticks").hidden = !(reading && done);
}

// Lock checkboxes while clearing all ticks in one save.
$("clear-ticks").onclick = async () => {
  const { run, path } = resultState;
  if (resultState.loading || resultState.pendingTasks || !confirm("Untick every fix in this document?")) return;
  const expect = resultState.text;
  const text = taskLines(expect).map((t) => (t.done ? t.line.replace(/\[[xX]\]/, "[ ]") : t.line)).join("\n");
  const boxes = [...$("doc").querySelectorAll("input.task")];
  boxes.forEach((box) => (box.disabled = true));
  resultState.pendingTasks++;
  syncEditButton();
  try {
    await post("/api/save", { run, path, text, expect });
    if (resultState.run === run && resultState.path === path) {
      resultState.text = text;
      boxes.forEach((box) => (box.checked = false));
    }
  } catch (err) {
    toast(err.message);
  } finally {
    boxes.forEach((box) => (box.disabled = false));
    resultState.pendingTasks--;
    syncEditButton();
  }
  if (resultState.run === run && resultState.path === path) updateTaskProgress();
};
