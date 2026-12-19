"use strict";

// Scripts share a global scope. Load common.js first and app.js last.

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => `$${Number(n || 0).toFixed(2)}`;
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const fmt = (n) => Math.round(n).toLocaleString();
const clone = (x) => JSON.parse(JSON.stringify(x));
const ext = (name) => (name.split(".").pop() || "").toLowerCase();
const COST_NOTICE = "Costs are rough estimates. Actual charges can be higher, so check your provider's billing dashboard.";
const SEARCH_WARNING = "Web searches can include exact details from your materials, including unpublished results.";
const maxText = (n) => `High estimate ${money(n)}`;
const TWO_FIGURES = "The estimate is what a typical run costs. The high estimate assumes every request uses its whole output allowance and every planned web search. Extra attempts can cost more. The stop threshold checks estimates before sending each request.";
// Icons from Lucide (https://lucide.dev). ISC License, Copyright (c) Lucide Contributors 2022.
// Permission to use, copy, modify, and/or distribute this software for any purpose with or
// without fee is hereby granted, provided that the above copyright notice and this permission
// notice appear in all copies.
// The info icon derives from Feather (MIT), Copyright (c) 2013-present Cole Bemis.
// See LICENSE-LUCIDE for the full Lucide and Feather notices (https://lucide.dev/license).
const ICONS = {
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
  slides: '<path d="M2 3h20"/><path d="M21 3v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V3"/><path d="m7 21 5-5 5 5"/>',
  audio: '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><path d="M12 19v3"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  close: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  pencil: '<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>',
};
const icon = (name, cls = "icon") => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`;

const REQUIRED = '<span class="req" aria-hidden="true">*</span><span class="visually-hidden"> (required)</span>';

const COST_LABEL = `Cost estimate <span class="info" tabindex="0" data-tip="${esc(COST_NOTICE)}" aria-label="${esc(COST_NOTICE)}">${icon("info")}</span>`;
const PANEL_HEAD = '<h2>Inputs and cost</h2><p class="panel-intro">Check your inputs and see the estimated cost before starting.</p>';
const costLines = (typical, max, detail) => `<div class="cost-lines">
    <div class="total"><span class="label">${COST_LABEL}</span><span class="big${typical == null ? " tbd" : ""}">${typical == null ? "TBD" : money(typical)}</span></div>
    ${max == null ? "" : `<div class="total max"><span class="label">High estimate</span><span>${money(max)}</span></div>`}
    ${detail ? `<p class="small muted">${detail}</p>` : ""}</div>`;
const APP_NAME = "OmniCheck";

const appState = { cfg: null, keys: {}, view: "review" };  // keys holds unsaved overrides

let toastTimer;
function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), 6000);
}

function clock(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

function sizeText(bytes) {
  if (bytes > 1e6) return `${(bytes / 1e6).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1e3))} KB`;
}

// Storage is optional. Browsers may block reads and writes.
const stored = {
  get: (key) => { try { return JSON.parse(localStorage.getItem(key) || "null"); } catch { return null; } },
  set: (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage unavailable */ } },
};

const tabStore = {
  get: (key) => {
    try { const saved = JSON.parse(sessionStorage.getItem(key) || "null"); return saved?.token === TOKEN ? saved.value : null; } catch { return null; }
  },
  set: (key, value) => { try { sessionStorage.setItem(key, JSON.stringify({ token: TOKEN, value })); } catch { /* storage unavailable */ } },
};

// Plan panels (drafts and tools)

function busyPanel(panel, title, id, onStop) {
  panel.innerHTML = `<h2>${esc(title)}</h2>
    <div class="busy"><div class="spinner"></div><span class="text" id="${id}-busy-text"></span></div>
    <p class="fine">This usually takes a few minutes. You can leave this window open and come back. Keep your computer awake and its lid open until it finishes. If it sleeps, the request can fail and still be charged.</p>
    <button class="btn secondary wide" id="${id}-stop">Stop</button>
    <p class="fine">${STOP_HELP}</p>`;
  $(`${id}-stop`).onclick = onStop;
}

const STOP_HELP = "Stopping lets a running request finish and sends no more.";

const notices = (messages, cls = "notice") => messages.map((m) => `<div class="${cls}">${esc(m)}</div>`).join("");

// Each requirement is [ok, text, target]. Missing items link to their input.
const readyList = (items) => `<ul class="ready">${items.map(([ok, text, target]) => `<li class="${ok ? "done" : "todo"}"><span class="mark" aria-hidden="true">${ok ? "✓" : "○"}</span>
  ${ok || !target ? `<span>${text}</span>` : `<button class="textlink" data-jump="${esc(target)}">${text}</button>`}</li>`).join("")}</ul>`;

const FOCUSABLE = "input, select, textarea, button, [tabindex]";
function wireJumps(panel) {
  panel.querySelectorAll("[data-jump]").forEach((b) => (b.onclick = () => {
    const target = b.dataset.jump;
    if (target.startsWith("key:")) return goToKey(target.slice(4));
    const el = $(target);
    el.scrollIntoView({ block: "center" });
    (el.matches(FOCUSABLE) ? el : el.querySelector(FOCUSABLE) || el).focus({ preventScroll: true });
  }));
}
