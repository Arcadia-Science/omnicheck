"use strict";

const VIEWS = ["about", "draft", "draft-result", "transcribe", "review", "run", "results", "outputs", "tool", "tool-result", "prompts", "settings"];
const VIEW_TAB = { "draft-result": "draft", transcribe: "draft", run: "review", results: "review" };

function setTitle(prefix) {
  document.title = !prefix ? APP_NAME : prefix.startsWith("(") ? `${prefix} ${APP_NAME}` : `${prefix} · ${APP_NAME}`;
}

// The favicon signals running work and unseen results.
const TAB_DOT = { icon: null, shown: "", running: false, unread: false };
function updateTabDot() {
  const running = workRunning();
  if (TAB_DOT.running && !running && document.hidden) TAB_DOT.unread = true;
  if (!document.hidden) TAB_DOT.unread = false;
  TAB_DOT.running = running;
  const color = running ? "#e0483a" : TAB_DOT.unread ? "#3a7be0" : "";
  if (color === TAB_DOT.shown) return;
  TAB_DOT.shown = color;
  const link = document.querySelector("link[rel=icon]");
  TAB_DOT.icon ??= link.href;
  link.href = color
    ? `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6" fill="${color}"/></svg>`)}`
    : TAB_DOT.icon;
}

// Use hash routes to support reloads and browser history.
const VIEW_ROUTE = { run: "review", "draft-result": "draft" };
const here = () => location.hash.slice(1) || "about";
const routeTo = (...parts) => parts.map(encodeURIComponent).join("/");

function show(view, tab = VIEW_TAB[view] || view, route = VIEW_ROUTE[view] || view) {
  VIEWS.forEach((v) => ($(`view-${v}`).hidden = v !== view));
  document.querySelector(".skip-link").href = `#view-${view}`;
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-current", String(t.dataset.tab === tab)));
  appState.view = view;
  appState.route = route;
  if (here() !== route) history.pushState(null, "", `#${route}`);
  window.scrollTo(0, 0);
}

async function leaveReviewViews(tab) {
  if (appState.view === "prompts" && tab !== "prompts" && !(await leavePrompt())) return false;
  if (appState.view === "results" && !(await leaveEditor())) return false;
  return true;
}

const unsavedWork = () => $("unsaved-responses").childElementCount > 0 || promptState.dirty
  || (resultState.mode === "edit" && resultState.dirty) || Boolean(reviewState.run && !reviewState.run.finished);

async function openRoute() {
  const [kind, a, b] = here().split("/").map(decodeURIComponent);
  if (!(await leaveReviewViews(kind))) return history.pushState(null, "", `#${appState.route}`);  // restore the route on canceled navigation
  if (kind === "results" && a) return openRun(a, reviewState.run?.finished && reviewState.run.runDir?.split(/[\\/]/).pop() === a);
  if (kind === "draft" && a) return openDraft(a);
  if (kind === "tool" && a && b) return openToolRun(a, b);
  if (kind === "tool" && a) return goTo(a);
  goTo(["draft", "transcribe", "review", "outputs", "prompts", "settings"].includes(kind) ? kind : "about");
}

// Ignore loads started before the latest navigation.
let outputSelection = 0;

async function openOutput(load, showResult) {
  const selection = ++outputSelection;
  const view = appState.view;
  try {
    const result = await load();
    if (selection === outputSelection && appState.view === view) showResult(result);
  } catch (err) {
    toast(err.message);
  }
}

async function goTo(tab, name) {
  outputSelection++;
  if (!(await leaveReviewViews(tab))) return;
  if (tab === "about") { setTitle(""); show("about"); }
  if (tab === "draft") show(draftState.result && draftState.fresh ? "draft-result" : "draft");
  if (tab === "transcribe") showTranscribe();
  if (tab === "review") showReview();
  if (tab === "outputs") showOutputs();
  if (tab === "prompts") showPrompts(name);
  if (tab === "settings") show("settings");
  if (appState.cfg.tools.some((t) => t.id === tab)) showTool(tab);
}

const RESUMED = { running: false };
const workRunning = () => Boolean(draftState.busy || toolState.running || transcriptionState.job.state === "running" || (reviewState.run && !reviewState.run.finished)
  || ["starting", "running"].includes(resultState.retry.state) || RESUMED.running);

function openQuitDialog() {
  const dialog = $("quit-dialog");
  if (appState.quit || dialog.open) return;
  $("quit-error").hidden = true;
  $("quit-unsaved").hidden = !(unsavedWork() || pricesDirty() || Object.values(appState.keys).some(Boolean));
  dialog.showModal();
}

function warnBeforeLeaving(event) {
  if (!(workRunning() || unsavedWork() || pricesDirty())) return;
  event.preventDefault();
  event.returnValue = true;
}

function setupShortcut() {
  const { supported, added } = appState.cfg.shortcut;
  $("shortcut-section").hidden = !supported;
  $("shortcut-tip").hidden = !supported || added;
  $("shortcut-status").textContent = added ? "Already on your desktop. Adding it again replaces it." : "";
  $("shortcut-tip-link").onclick = async () => {
    await goTo("settings");
    $("shortcut-section").scrollIntoView({ block: "start" });
  };
  $("shortcut-add").onclick = async () => {
    try {
      const { path } = await post("/api/shortcut", {});
      $("shortcut-status").textContent = `Added ${path}.`;
      $("shortcut-tip").hidden = true;
    } catch (err) {
      $("shortcut-status").textContent = err.message;
    }
  };
}

async function quitApp() {
  const button = $("quit-confirm");
  if (button.disabled) return;
  button.disabled = true;
  try {
    await post("/api/quit", {});
  } catch {
    $("quit-error").textContent = "Couldn’t confirm that OmniCheck is quitting. Check its terminal, or run omnicheck stop in another terminal.";
    $("quit-error").hidden = false;
    button.disabled = false;
    return;
  }
  appState.quit = true;
  window.removeEventListener("beforeunload", warnBeforeLeaving);
  $("quit-dialog").close();
  document.querySelector(".shell").outerHTML = `<main class="quit-page"><header class="masthead">
    <h1>OmniCheck is closing.</h1>
    <p>If a request was running, leave the terminal window open until it says OmniCheck has quit. It is waiting for the result to save.</p>
    <p>You can close this tab. To start it again, run <code>omnicheck</code> in a terminal, or double-click the OmniCheck shortcut if you added one.</p></header></main>`;
}

// Updates

const UPDATE = { state: null };

async function checkUpdate(tries = 0) {
  try {
    UPDATE.state = await api("/api/update");
  } catch {
    return;
  }
  if (UPDATE.state.state === "checking" && tries < 10) return setTimeout(() => checkUpdate(tries + 1), 1500);
  renderUpdate();
  if (appState.view === "transcribe") renderTranscribeMissing();
}

function renderUpdate() {
  const u = UPDATE.state || {};
  const banner = $("update-banner");
  banner.hidden = !u.available;
  if (banner.hidden) return;
  banner.innerHTML = `<p>OmniCheck ${esc(u.latest)} is available. You have ${esc(u.current)}.${u.message ? ` ${esc(u.message)}` : ""}</p>
    <p>Quit OmniCheck, then paste this into a terminal:</p><pre><code>${esc(u.command)}</code></pre>
    <button class="textlink" type="button" id="update-copy">Copy command</button>`;
  $("update-copy").onclick = () => copyText(u.command, "Command copied.");
}

// Start

function resumeTask(task) {
  RESUMED.running = true;
  $("resume-task").hidden = false;
  $("resume-status").textContent = "Reconnected to work already in progress.";
  $("resume-stop").onclick = async () => {
    await stopTask(task, $("resume-stop"));
    if ($("resume-stop").disabled) $("resume-status").textContent = "Waiting for requests already sent to finish.";
  };
  let error = "";
  let review = false;
  poll(task, (event) => {
    if (event.type === "run") {
      review = true;
      RESUMED.running = false;
      $("resume-task").hidden = true;
      followRun(task, event.plan, event.started);
      if (["about", "review"].includes(appState.view)) show("run");
      return;
    }
    if (review) return onRunEvent(event);
    if (event.type === "log") $("resume-status").textContent = event.text;
    if (event.type === "error") error = event.message;
  }, () => {
    if (review) return onRunDone();
    RESUMED.running = false;
    $("resume-stop").hidden = true;
    $("resume-status").textContent = error || "Work ended. Check saved outputs before starting another run.";
  });
}

async function init() {
  $("copyright-year").textContent = new Date().getFullYear();
  if (!TOKEN) {
    document.querySelector(".page").innerHTML = `<header class="masthead"><span class="label">${APP_NAME}</span>
      <h1>Open the app by running omnicheck again.</h1>
      <p>For security, the app only works through its own link. Run <code>omnicheck</code> in a terminal, or double-click the OmniCheck shortcut if you added one, and it opens the right one.</p></header>`;
    return;
  }
  try {
    appState.cfg = await api("/api/state");
    appState.cfg.unsaved.forEach(offerResponse);
    $("storage-note").innerHTML = `All outputs are stored on this computer at <code>${esc(appState.cfg.storage)}</code>.`;
  } catch (err) {
    document.querySelector("#view-about .masthead").insertAdjacentHTML("beforeend", `<div class="problem">${esc(err.message)}</div>`);
    return;
  }
  try {
    document.querySelectorAll(".tab[data-tab]").forEach((t) => (t.onclick = () => goTo(t.dataset.tab)));
    $("quit-app").onclick = openQuitDialog;
    // Move focus without changing the hash route.
    document.querySelector(".skip-link").onclick = (e) => { e.preventDefault(); $(`view-${appState.view}`).focus(); };
    window.addEventListener("popstate", openRoute);
    $("quit-stay").onclick = () => $("quit-dialog").close();
    $("quit-confirm").onclick = quitApp;
    window.addEventListener("beforeunload", warnBeforeLeaving);
    checkUpdate();
    setupShortcut();
    document.querySelectorAll("[data-goto]").forEach((b) => (b.onclick = () => goTo(b.dataset.goto)));
    buildKeys();
    buildPrices();
    buildPaperLibrary();
    loadPapers();
    setupDraft();
    setupTranscribe();
    setupReview();
    setupTools();
    setInterval(updateTabDot, 1000);
    document.addEventListener("visibilitychange", updateTabDot);
    openRoute();
    if (appState.cfg.active_task) resumeTask(appState.cfg.active_task);
  } catch (err) {
    document.querySelector("#view-about .masthead").insertAdjacentHTML("beforeend",
      `<div class="problem">The app didn't load properly (${esc(err.message)}). Restart it from the terminal and open the new link.</div>`);
    throw err;
  }
}

window.addEventListener("DOMContentLoaded", init);
