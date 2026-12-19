"use strict";

function runList(ul, rows, onOpen) {
  ul.innerHTML = rows.map((r, i) => `<li><button class="run-row" data-i="${i}">
      <span class="label">${esc(r.date)}</span>
      <span><span class="title">${esc(r.title)}</span><br><span class="meta">${esc(r.meta)}</span></span>
      <span class="open">Open →</span>${r.sum ? `<span class="sum"><span class="sum-title">Issue summary</span>${esc(r.sum)}</span>` : ""}
    </button></li>`).join("");
  ul.querySelectorAll("[data-i]").forEach((b) => (b.onclick = () => onOpen(rows[+b.dataset.i])));
}

// Completed outputs

const OUTPUTS = { items: [], filter: "all" };
const spentText = (spent) => (spent != null ? `${money(spent)} approximate cost` : "");

async function showOutputs() {
  setTitle("");
  show("outputs");
  $("outputs").innerHTML = '<li class="busy"><div class="spinner"></div></li>';
  // Load each list independently so one failure leaves the others visible.
  const lists = await Promise.allSettled([api("/api/runs"), api("/api/drafts"), api("/api/transcripts"),
    ...appState.cfg.tools.map((t) => api(`/api/tools/${t.id}/runs`))]);
  const failed = lists.find((l) => l.status === "rejected");
  const [reviews, drafts, transcripts, ...toolRuns] = lists.map((l) => l.value || { runs: [], drafts: [], transcripts: [], folder: "" });
  if (failed && lists.every((l) => l.status === "rejected")) {
    $("outputs").innerHTML = `<li class="problem">${esc(failed.reason.message)}</li>`;
    return;
  }
  if (failed) toast(`Some outputs couldn't be listed: ${failed.reason.message}`);
  // Use label for filtering and meta for the visible row.
  const row = (kind, label, r, meta, open, sum = "") => ({ kind, label, date: r.example ? "Example" : r.date, example: Boolean(r.example),
    title: r.title || r.name, meta: [kind === "review" ? null : label, ...meta].filter(Boolean).join(" · "), sum, open });
  OUTPUTS.items = [
    ...reviews.runs.map((r) => row("review", "OmniReport", r, [r.check || "OmniReport", RUN_STATUS[r.status], r.check ? "" : `${plural(r.reviews, "check")} saved`,
      r.partial && `${r.partial} incomplete`, r.failed && `${r.failed} didn't finish`, r.uncertain ? "Cost uncertain" : spentText(r.spent)],
    () => openRun(r.name), r.summary.replace(/ across \d+ reviews?/, "").split("\n").filter(Boolean).slice(0, 2).join("\n"))),
    ...drafts.drafts.map((d) => row("draft", "Presentation2Pub", d, [plural(d.versions, "version"), d.model, spentText(d.spent)],
      () => openDraft(d.name))),
    ...appState.cfg.tools.flatMap((t, i) => toolRuns[i].runs.map((r) => row(t.id, t.label, r,
      [r.questions && (r.answered ? "Questions you answered" : "Questions for you"), r.paper, r.model, spentText(r.spent)], () => openToolRun(t.id, r.name)))),
    ...transcripts.transcripts.map((t) => row("transcript", "Transcript", t, [`${fmt(t.chars)} characters`], () => openTranscript(t.name))),
  ].sort((a, b) => a.example - b.example || b.date.localeCompare(a.date));
  renderOutputs();
}

function renderOutputs() {
  const order = ["review", "draft", ...appState.cfg.tools.map((t) => t.id), "transcript"];
  const kinds = [...new Map(OUTPUTS.items.map((o) => [o.kind, o.label])).entries()].sort(([a], [b]) => order.indexOf(a) - order.indexOf(b));
  if (!kinds.some(([k]) => k === OUTPUTS.filter)) OUTPUTS.filter = "all";
  $("output-filter").hidden = kinds.length < 2;
  $("output-filter").innerHTML = [["all", "All"], ...kinds].map(([k, label]) =>
    `<button class="pill${k === OUTPUTS.filter ? " ok" : ""}" type="button" data-kind="${esc(k)}" aria-pressed="${k === OUTPUTS.filter}">${esc(label)}</button>`).join("");
  $("output-filter").querySelectorAll("[data-kind]").forEach((b) => (b.onclick = () => { OUTPUTS.filter = b.dataset.kind; renderOutputs(); }));
  const shown = OUTPUTS.items.filter((o) => OUTPUTS.filter === "all" || o.kind === OUTPUTS.filter);
  if (!shown.length) {
    $("outputs").innerHTML = '<li class="empty">Nothing yet. What you make with each tool will appear here.</li>';
    return;
  }
  runList($("outputs"), shown, (o) => o.open());
}
