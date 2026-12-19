"use strict";

const DIFF_CONTEXT = 3;
const MAX_DIFF_CELLS = 4e6;  // bound memory for both line and word comparisons

// Longest common subsequence diff. Each pair contains an operation and an item.
function diffSeq(a, b) {
  const n = a.length;
  const m = b.length;
  const lengths = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      lengths[i][j] = a[i] === b[j] ? lengths[i + 1][j + 1] + 1 : Math.max(lengths[i + 1][j], lengths[i][j + 1]);
    }
  }
  const ops = [];
  let i = 0;
  let j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) { ops.push(["same", a[i]]); i++; j++; }
    else if (i < n && (j >= m || lengths[i + 1][j] >= lengths[i][j + 1])) ops.push(["del", a[i++]]);  // emit deletions first on ties
    else ops.push(["add", b[j++]]);
  }
  return ops;
}

function wordDiff(before, after) {
  const words = (s) => s.match(/\s+|[\p{L}\p{N}_]+|[^\s\p{L}\p{N}_]/gu) || [];
  const a = words(before);
  const b = words(after);
  if (a.length * b.length > MAX_DIFF_CELLS) return null;
  const ops = diffSeq(a, b);
  const common = ops.filter(([op]) => op === "same").reduce((sum, [, w]) => sum + w.length, 0);
  if (common < 0.3 * Math.max(before.length, after.length)) return null;
  const side = (keep) => ops.filter(([op]) => op === "same" || op === keep)
    .map(([op, w]) => (op === "same" ? esc(w) : `<mark>${esc(w)}</mark>`)).join("");
  return { del: side("del"), add: side("add") };
}

function renderDiff(el, before, after, emptyText) {
  const a = before.split("\n");
  const b = after.split("\n");
  if (a.length * b.length > MAX_DIFF_CELLS) {
    el.innerHTML = '<div class="diff-note">These texts are too long to compare here.</div>';
    return;
  }
  // Pair consecutive deletions with the additions that follow them.
  const rows = [];
  let oldNo = 0;
  let newNo = 0;
  for (const [op, text] of diffSeq(a, b)) {
    rows.push({ op, text, html: esc(text), old: op === "add" ? "" : ++oldNo, new: op === "del" ? "" : ++newNo });
  }
  for (let k = 0; k < rows.length;) {
    if (rows[k].op !== "del") { k++; continue; }
    let end = k;
    while (end < rows.length && rows[end].op === "del") end++;
    let addEnd = end;
    while (addEnd < rows.length && rows[addEnd].op === "add") addEnd++;
    for (let d = k, x = end; d < end && x < addEnd; d++, x++) {
      const words = wordDiff(rows[d].text, rows[x].text);
      if (words) { rows[d].html = words.del; rows[x].html = words.add; }
    }
    k = addEnd;
  }
  const added = rows.filter((r) => r.op === "add").length;
  const removed = rows.filter((r) => r.op === "del").length;
  if (!added && !removed) {
    el.innerHTML = `<div class="diff-note">${esc(emptyText)}</div>`;
    return;
  }
  const near = rows.map((_, k) => rows.slice(Math.max(0, k - DIFF_CONTEXT), k + DIFF_CONTEXT + 1).some((r) => r.op !== "same"));
  const out = [`<div class="diff-head"><span class="diff-count add">+${added}</span> <span class="diff-count del">−${removed}</span>
    ${plural(added + removed, "changed line")}</div>`];
  const line = (r) => `<div class="diff-row ${r.op}"><span class="no">${r.old}</span><span class="no">${r.new}</span>`
    + `<span class="sign">${r.op === "add" ? "+" : r.op === "del" ? "−" : ""}</span><span class="text">${r.html || "&nbsp;"}</span></div>`;
  for (let k = 0; k < rows.length;) {
    if (near[k]) { out.push(line(rows[k++])); continue; }
    const start = k;
    while (k < rows.length && !near[k]) k++;
    out.push(`<button class="diff-fold" type="button" data-from="${start}" data-to="${k}">Show ${plural(k - start, "unchanged line")}</button>`);
  }
  el.innerHTML = out.join("");
  el.querySelectorAll(".diff-fold").forEach((fold) => (fold.onclick = () => {
    fold.outerHTML = rows.slice(+fold.dataset.from, +fold.dataset.to).map(line).join("");
  }));
}
