"use strict";

// Row order matches step_row() in config.py. Column indices refer to the full row.
const COLUMN_NAMES = { 1: "Provider", 2: "Model", 3: "Effort", 4: "Max output", 5: "Searches", 6: "Include figures" };
const COLUMN_HELP = { 6: "Send the paper's figures to the model as images, so it can check them. Costs more." };
const columnHead = (c) => `<th${COLUMN_HELP[c] ? ` title="${esc(COLUMN_HELP[c])}"` : ""}>${COLUMN_NAMES[c]}${COLUMN_HELP[c] ? ` <span class="info" aria-hidden="true">${icon("info")}</span>` : ""}</th>`;

// Keep unpriced models visible so users can fix the selection.
const modelsFor = (provider) => appState.cfg.prices.rows.filter((r) => r.provider === provider).map((r) => r.model);
function modelOptions(row) {
  const priced = modelsFor(row[1]);
  return (priced.includes(row[2]) || !row[2] ? priced : [row[2], ...priced])
    .map((m) => `<option value="${esc(m)}" ${m === row[2] ? "selected" : ""}>${esc(m)}${priced.includes(m) ? "" : " (no price)"}</option>`).join("");
}

function modelCells(row, cols) {
  const options = (list, value, names = {}) => list.map((v) => `<option value="${esc(v)}" ${String(v) === String(value) ? "selected" : ""}>${esc(names[v] || v)}</option>`).join("");
  const cell = {
    1: () => `<select data-col="1" aria-label="Provider">${options(appState.cfg.settings.providers, row[1], PROVIDER_NAMES)}</select>`,
    2: () => `<select data-col="2" aria-label="Model" style="min-width:150px">${modelOptions(row)}</select>`,
    3: () => `<select data-col="3" aria-label="Effort">${options(appState.cfg.settings.efforts, row[3])}</select>`,
    4: () => `<input type="number" data-col="4" value="${esc(row[4])}" min="1000" max="128000" step="1000" aria-label="Max output tokens">`,
    5: () => `<input type="number" data-col="5" value="${esc(row[5])}" min="0" max="50" aria-label="Web searches">`,
    6: () => `<input type="checkbox" data-col="6" ${row[6] ? "checked" : ""} aria-label="Include figures" title="${esc(COLUMN_HELP[6])}">`,
  };
  return cols.map((c) => `<td${c === 6 ? ' style="text-align:center"' : ""}>${cell[c]()}</td>`).join("");
}

function wireModelCells(table, rows, onChange) {
  table.querySelectorAll("[data-col]").forEach((el) => {
    el.addEventListener(el.type === "checkbox" || el.tagName === "SELECT" ? "change" : "input", () => {
      const row = rows[+el.closest("tr").dataset.row];
      row[+el.dataset.col] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value;
      if (el.dataset.col === "1") {
        row[2] = modelsFor(row[1])[0] || "";
        el.closest("tr").querySelector('[data-col="2"]').innerHTML = modelOptions(row);
      }
      onChange();
    });
  });
}

const moneyInput = (attrs) => `<span class="money-row"><span class="money-input"><span class="prefix" aria-hidden="true">$</span>
  <input type="number" ${attrs}></span><span class="unit">USD</span></span>`;

// Model presets
// Infer the preset from the model rows unless the user explicitly chose Custom.

const TIERS = [
  { id: "lower", name: "Lower" },
  { id: "midrange", name: "Medium" },
  { id: "higher", name: "Higher" },
];
const CUSTOM = "custom";  // explicit choice even if rows match a preset
const isCustom = (preset) => !preset || preset === CUSTOM;
const lastTier = {};  // last cost tier per form

function presetRows(preset, where) {
  return clone(where === "review" ? preset.review : where === "drafting" ? [preset.drafting] : [preset.tools[where]]);
}

// Search settings are independent of the model preset.
const withoutSearches = (rows) => JSON.stringify(rows.map((r) => (Array.isArray(r) ? r.map((v, i) => (i === 5 ? null : v)) : r)));
const searchesOff = (rows) => rows.every((r) => !Number(r[5]));
const noSearches = (rows) => rows.map((r) => Object.assign([...r], { 5: 0 }));

// Use the selected preset to break ties.
function matchingPreset(rows, where, chosen) {
  if (chosen === CUSTOM) return null;
  const same = (p) => withoutSearches(presetRows(p, where)) === withoutSearches(rows);
  const presets = appState.cfg.settings.presets;
  return presets.find((p) => p.id === chosen && same(p)) || presets.find(same) || null;
}

// Restore a compatible preset or custom rows. Return null to use defaults.
function restorePreset(saved, where, fits) {
  const preset = appState.cfg.settings.presets.find((p) => p.id === saved?.preset);
  const savedRows = Array.isArray(saved?.rows) && saved.rows.length && saved.rows.every(Array.isArray) ? saved.rows : null;
  if (preset) {
    const rows = presetRows(preset, where);
    // Preserve per-step search counts when the steps match.
    if (savedRows && withoutSearches(savedRows) === withoutSearches(rows)) {
      return { rows: rows.map((r, i) => Object.assign([...r], { 5: Number(savedRows[i][5]) || 0 })), preset: preset.id };
    }
    // Keep searches disabled across changes to the step list.
    return { rows: savedRows && searchesOff(savedRows) ? noSearches(rows) : rows, preset: preset.id };
  }
  if (!isCustom(saved?.preset)) return null;
  return saved && fits(saved.rows) ? { rows: saved.rows, preset: saved.preset || null } : null;
}

// Read {rows, preset, where} with get() and apply changes with set(rows, presetId).
function renderPresets(el, get, set) {
  const { rows, preset: chosen, where } = get();
  const current = matchingPreset(rows, where, chosen);
  const tier = current?.tier;
  if (tier) lastTier[where] = tier;
  // Switching providers or tiers preserves the web search toggle.
  const reference = current || appState.cfg.settings.presets.find((p) => p.tier === (lastTier[where] || "midrange")) || appState.cfg.settings.presets[0];
  const defaults = reference ? presetRows(reference, where) : rows;
  const searchable = defaults.some((r) => Number(r[5]) > 0) || !searchesOff(rows);
  const off = searchesOff(rows);
  const pick = (tierId, provider) => {
    const p = appState.cfg.settings.presets.find((x) => x.tier === tierId && x.provider === provider);
    if (p) set(off && searchable ? noSearches(presetRows(p, where)) : presetRows(p, where), p.id);
  };
  const keep = current ? current.id : chosen === CUSTOM ? CUSTOM : null;
  const customName = where === "review" ? "Custom mix" : "Custom";
  const providers = [...Object.keys(PROVIDER_NAMES).map((p) => [p, PROVIDER_NAMES[p], current?.provider === p]), [CUSTOM, customName, !current]];
  const missing = Object.keys(PROVIDER_NAMES).filter((p) => !hasKey(p) && rows.some((r) => String(r[1]).toLowerCase() === p));
  const names = missing.map((p) => PROVIDER_NAMES[p]).join(" or ");
  el.innerHTML = `<p class="preset-label" id="${el.id}-provider">Provider</p>
    <div class="tier-providers" role="radiogroup" aria-labelledby="${el.id}-provider">${providers.map(([id, name, on]) => `
      <button type="button" class="choice ${on ? "on" : ""}" role="radio" aria-checked="${on}" data-provider="${id}">${esc(name)}</button>`).join("")}</div>
    ${current ? `<p class="preset-label" id="${el.id}-cost">Cost</p>
    <div class="tiers" role="radiogroup" aria-labelledby="${el.id}-cost">${TIERS.map((t) => `
      <button type="button" class="tier ${t.id === tier ? "on" : ""}" role="radio" aria-checked="${t.id === tier}" data-tier="${t.id}">
        <span class="tier-name">${esc(t.name)}</span></button>`).join("")}</div>`
    : `<p class="field-help">${where === "review" ? "Choose each step's provider and model" : "Choose the provider and model"} under Customize below.</p>`}
    ${missing.length ? `<div class="notice">No ${esc(names)} API key yet. <button type="button" class="textlink" data-add-key="${missing[0]}">Add ${missing.length > 1 ? "them" : "it"} in Settings</button></div>` : ""}`;
  const box = el.nextElementSibling;
  el.querySelectorAll("[data-tier]").forEach((b) => (b.onclick = () => pick(b.dataset.tier, current.provider)));
  el.querySelectorAll("[data-provider]").forEach((b) => (b.onclick = () => {
    if (b.dataset.provider !== CUSTOM) return pick(tier || lastTier[where] || "midrange", b.dataset.provider);
    if (current) set(rows, CUSTOM);
    box.open = true;
    box.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }));
  el.querySelectorAll("[data-add-key]").forEach((b) => (b.onclick = () => goToKey(b.dataset.addKey)));
  const toggle = box.querySelector("[data-search-toggle]");
  toggle.closest("label").hidden = !searchable;
  toggle.checked = !off;
  toggle.onchange = () => set(toggle.checked
    ? rows.map((r, i) => Object.assign([...r], { 5: Number(defaults[i]?.[5]) || 0 }))
    : noSearches(rows), keep);
  return keep;
}
