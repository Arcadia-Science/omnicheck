"use strict";

const promptState = { list: [], name: null, current: null, dirty: false, folder: "", loadSeq: 0, loading: false };
const SAVED_IN = "<br><br>Edited prompts are saved in {folder}. You can edit these files in another app or share them with your lab.";
const PROMPT_HELP = {
  review: '“<span class="mono">{{additionalDetails}}</span>” corresponds to the note you can optionally add along with each check on the OmniReport page.<br><br>Don’t delete the instructions for the <span class="mono">===REVIEW_META===</span> block at the end. The app uses it for each check’s one-line summary and the style check’s counts.' + SAVED_IN,
  code: 'The Code check runs Code - Reproducibility first, then Code - Triage, which removes nitpicks and false positives.<br><br>Don’t delete the section headings each prompt asks for. The app uses them to sort and count the findings.' + SAVED_IN,
  draft: '“<span class="mono">{{include: style-guide.md}}</span>” and similar lines are replaced with the file they name before the prompt is sent.<br><br>Don’t delete the instructions about the <span class="mono">===OUTLINE===</span> line. The app uses it to separate the draft from its outline.' + SAVED_IN,
  text: "The Presentation2Pub instructions and the Style check on the OmniReport page both use this style guide, so one edit changes both." + SAVED_IN,
  tool: '“<span class="mono">{{name}}</span>” placeholders correspond to the fields on the tool’s page. A field left blank becomes “Not provided” or similar.<br><br>“<span class="mono">{{pubContent}}</span>” becomes a note telling the model that your paper is attached.' + SAVED_IN,
  structure: '“<span class="mono">{transcript}</span>” corresponds to the transcript you paste on the Presentation2Pub page.<br><br>Don’t delete that line. Every draft follows the sections in this template.' + SAVED_IN,
};

async function showPrompts(name) {
  show("prompts");
  await loadPrompts();
  if (promptState.list.some((p) => p.name === name) && name !== promptState.name && (await leavePrompt())) openPrompt(name);
  else if (!promptState.name && promptState.list.length) openPrompt(promptState.list[0].name);
}

async function loadPrompts() {
  try {
    const data = await api("/api/prompts");
    promptState.list = data.prompts;
    promptState.folder = data.folder;
  } catch (err) {
    return toast(err.message);
  }
  renderPromptNav();
}

function renderPromptNav() {
  const groups = [...new Set(promptState.list.map((p) => p.group))];
  $("prompt-nav").innerHTML = groups.map((g) => `<div class="group"><span class="label">${esc(g)}</span><ul>
      ${promptState.list.filter((p) => p.group === g).map((p) => `<li><button data-prompt="${esc(p.name)}" aria-current="${p.name === promptState.name}">
        ${esc(p.label)}${p.edited ? `<span class="edited" title="Last edited ${esc(p.modified)}"></span>` : ""}</button></li>`).join("")}
    </ul></div>`).join("");
  $("prompt-nav").querySelectorAll("[data-prompt]").forEach((b) => (b.onclick = async () => {
    if (await leavePrompt()) openPrompt(b.dataset.prompt);
  }));
}

async function openPrompt(name) {
  const seq = ++promptState.loadSeq;
  promptState.name = name;
  promptState.loading = true;
  renderPromptNav();
  $("prompt-messages").innerHTML = "";
  $("prompt-text").readOnly = true;
  setPromptDirty(false);
  let c;
  try {
    c = await api(`/api/prompt?name=${encodeURIComponent(name)}`);
  } catch (err) {
    if (seq === promptState.loadSeq) $("prompt-messages").innerHTML = `<div class="problem">${esc(err.message)}</div>`;
    return;
  }
  if (seq !== promptState.loadSeq) return;
  promptState.current = c;
  promptState.loading = false;
  $("prompt-text").readOnly = false;
  $("prompt-group").textContent = c.group;
  $("prompt-title").textContent = c.label;
  $("prompt-meta").textContent = `${c.used_by.length > 1 ? `Used by ${c.used_by.join(", ")} · ` : ""}${c.name}`;
  $("prompt-text").value = c.text;
  $("prompt-help").innerHTML = PROMPT_HELP[c.kind.split(":")[0]].replace("{folder}", `<code>${esc(promptState.folder)}</code>`);
  setPromptDirty(false);
  setPromptView("edit");
  renderPromptState();
}

function renderPromptState() {
  const { edited, modified } = promptState.current;
  const st = $("prompt-state");
  st.hidden = false;
  st.className = `pill ${edited ? "warn" : "quiet"}`;
  st.textContent = edited ? `Last edited ${modified}` : "Default";
  $("prompt-restore").hidden = !edited;
}

function setPromptDirty(dirty) {
  promptState.dirty = dirty;
  $("prompt-save").disabled = !dirty;
  $("prompt-status").textContent = dirty ? "Unsaved changes" : "";
  $("prompt-status").classList.toggle("unsaved", dirty);
}

function setPromptView(view) {
  $("pview-edit").setAttribute("aria-pressed", String(view === "edit"));
  $("pview-diff").setAttribute("aria-pressed", String(view === "diff"));
  $("prompt-text").hidden = view !== "edit";
  $("prompt-diff").hidden = view !== "diff";
  if (view === "diff") renderDiff($("prompt-diff"), promptState.current.default, $("prompt-text").value, "No changes from the default prompt.");
}

async function leavePrompt() {
  if (!promptState.dirty) return true;
  if (!confirm("You have unsaved changes to this prompt. Discard them?")) return false;
  $("prompt-text").value = promptState.current.text;
  setPromptDirty(false);
  return true;
}

$("prompt-text").oninput = () => { if (!promptState.loading) setPromptDirty($("prompt-text").value !== promptState.current.text); };
$("pview-edit").onclick = () => setPromptView("edit");
$("pview-diff").onclick = () => { if (!promptState.loading) setPromptView("diff"); };
$("prompt-save").onclick = async () => {
  // Only refresh the editor if the saved prompt is still selected.
  const { name, current } = promptState;
  const text = $("prompt-text").value;
  const open = () => promptState.name === name && promptState.current === current && !promptState.loading;
  $("prompt-messages").innerHTML = "";
  $("prompt-save").disabled = true;
  try {
    const res = await post("/api/prompt", { name, text });
    current.text = text;
    current.edited = res.edited;
    current.modified = res.modified;
    const item = promptState.list.find((p) => p.name === name);
    if (item) Object.assign(item, { edited: res.edited, modified: res.modified });
    if (open()) {
      setPromptDirty($("prompt-text").value !== text);
      renderPromptState();
      $("prompt-messages").innerHTML = notices(res.warnings);
    }
    renderPromptNav();
    toast(res.edited ? "Saved. Future runs will use this prompt." : "Saved. This matches the default prompt.");
  } catch (err) {
    if (!open()) return toast(err.message);
    setPromptDirty(true);
    $("prompt-messages").innerHTML = `<div class="problem">${esc(err.message)}</div>`;
  }
};
$("prompt-restore").onclick = async () => {
  if (promptState.loading) return;
  const { name } = promptState;
  if (!confirm("Restore the default prompt? Your edited version will be deleted.")) return;
  try {
    await post("/api/prompt/restore", { name });
  } catch (err) {
    return toast(err.message);
  }
  const stillOpen = promptState.name === name;
  const item = promptState.list.find((p) => p.name === name);
  if (item) item.edited = false;
  if (stillOpen) await openPrompt(name);
  else renderPromptNav();
  toast("Restored the default prompt.");
};
