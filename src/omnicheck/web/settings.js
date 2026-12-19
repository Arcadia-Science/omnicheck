"use strict";

// API keys (Settings)

const KEY_ROWS = [
  { key: "openai", who: "OpenAI API key", placeholder: "sk-…", why: "For OpenAI models." },
  { key: "anthropic", who: "Anthropic API key", placeholder: "sk-ant-…", why: "For Claude models." },
  { key: "protocols_io", who: "protocols.io access token", placeholder: "Free at protocols.io/developers", why: "Reviewing protocols.io links needs one, even for public protocols. It's free. Copy the client access token",
    link: { href: "https://www.protocols.io/developers", text: "from protocols.io/developers" } },
  { key: "github", who: "GitHub token", placeholder: "Only for private repositories", why: "Only needed to review private GitHub repositories. Create a fine-grained token with read-only Contents access to those repositories (or a classic token with the repo scope)",
    link: { href: "https://github.com/settings/personal-access-tokens/new", text: "in your GitHub settings" } },
  { key: "zenodo", who: "Zenodo token", placeholder: "Only for unpublished drafts", why: "Only needed to review a Zenodo draft you haven't published. Create a personal access token with the deposit:write scope",
    link: { href: "https://zenodo.org/account/settings/applications/", text: "in your Zenodo account settings" } },
];
const PROVIDER_NAMES = { openai: "OpenAI", anthropic: "Anthropic" };
const hasKey = (key) => Boolean(appState.keys[key]) || Boolean(appState.cfg.env[key]);
const keyLabel = (key) => KEY_ROWS.find((r) => r.key === key)?.who || `${key} key`;
const keyListeners = [];

function buildKeys() {
  $("keys").innerHTML = KEY_ROWS.map((r) => `<div class="key" data-key="${r.key}">
      <div><div class="who">${esc(r.who)}</div><div class="why">${esc(r.why)}${r.link ? ` <a href="${esc(r.link.href)}" target="_blank" rel="noopener">${esc(r.link.text)}</a>.` : ""}</div></div>
      <span class="pill" data-role="status"></span>
      <div class="input-row">
        <input type="password" autocomplete="off" spellcheck="false" placeholder="${esc(r.placeholder)}" aria-label="${esc(r.who)}">
        <button class="choice reveal" type="button">Show</button>
      </div>
    </div>`).join("");
  $("keys").querySelectorAll(".key").forEach((row) => {
    const input = row.querySelector("input");
    const reveal = row.querySelector(".reveal");
    // A typed key overrides the saved key for this session.
    input.oninput = () => { appState.keys[row.dataset.key] = input.value.trim(); updateKeys(); };
    reveal.onclick = () => { const show = input.type === "password"; input.type = show ? "text" : "password"; reveal.textContent = show ? "Hide" : "Show"; };
  });
  $("keys-save").onclick = saveKeys;
  $("keys-forget").onclick = forgetKeys;
  fillKeys();
}

function fillKeys() {
  $("keys").querySelectorAll(".key").forEach((row) => (row.querySelector("input").value = appState.keys[row.dataset.key] || ""));
  updateKeys();
}

function updateKeys() {
  $("keys-save").disabled = !Object.values(appState.keys).some(Boolean);
  $("keys-forget").hidden = !Object.values(appState.cfg.saved).some(Boolean);
  $("env-file").textContent = appState.cfg.env_file;
  $("keys").querySelectorAll(".key").forEach((row) => {
    const key = row.dataset.key;
    const [cls, text] = appState.keys[key] ? ["unsaved", "Unsaved"] : appState.cfg.saved[key] ? ["ok", "Saved on this computer"]
      : appState.cfg.env[key] ? ["ok", "Found in your environment"] : ["quiet", "Not set"];
    const pill = row.querySelector("[data-role=status]");
    pill.className = `pill ${cls}`;
    pill.textContent = text;
  });
  keyListeners.forEach((f) => f());
}

function setKeyState(state) {
  Object.assign(appState.cfg, state);
  appState.keys = {};
  fillKeys();
}

async function saveKeys() {
  try {
    setKeyState(await post("/api/keys", { keys: appState.keys }));
  } catch (err) {
    return toast(err.message);
  }
  toast("Keys saved.");
}

async function forgetKeys() {
  if (!confirm("Remove the saved keys from this computer?")) return;
  try {
    setKeyState(await post("/api/keys/forget", {}));
  } catch (err) {
    return toast(err.message);
  }
  toast("Saved keys removed.");
}

async function goToKey(key) {
  await goTo("settings");
  if (appState.view !== "settings") return;
  const input = $("keys").querySelector(`[data-key="${key}"] input`);
  if (input) { input.scrollIntoView({ block: "center" }); input.focus({ preventScroll: true }); }
}

// Model prices (Settings)

const PRICE_LABELS = { input: "Input", cached_input: "Cached input", cache_write: "Cache write", output: "Output", web_search: "Web search" };
const PRICE_UNITS = { web_search: "US$ per search" };  // everything else is per million tokens
const PRICES = { rows: [] };
const priceListeners = [];

function loadPrices(state) {
  appState.cfg.prices = state;
  PRICES.rows = clone(state.rows);
  $("price-path").textContent = state.path;
  $("price-restore").hidden = !state.edited;
  renderPrices();
}

const pricesDirty = () => JSON.stringify(PRICES.rows) !== JSON.stringify(appState.cfg.prices.rows);

function renderPrices() {
  const { fields, builtin } = appState.cfg.prices;
  const head = `<thead><tr><th>Model</th><th>Provider</th>${fields.map((f) => `<th>${PRICE_LABELS[f] || esc(f)}
      <span class="unit">${PRICE_UNITS[f] || "US$ per 1M tokens"}</span></th>`).join("")}<th></th></tr></thead>`;
  const rows = PRICES.rows.map((r, i) => {
    const isBuiltin = builtin.includes(r.model) && appState.cfg.prices.rows.some((x) => x.model === r.model);
    const tier = r.long_context ? `<span class="unit" title="${esc(Object.entries(r.long_context).filter(([k]) => k !== "above_tokens")
      .map(([k, v]) => `${PRICE_LABELS[k] || k}: $${v}`).join(", "))}">Higher prices above ${fmt(r.long_context.above_tokens)} prompt tokens</span>` : "";
    const model = isBuiltin ? `${esc(r.model)}${tier}`
      : `<input type="text" data-row="${i}" data-field="model" value="${esc(r.model)}" placeholder="e.g. gpt-6-mini" aria-label="Model name" spellcheck="false">`;
    const cells = fields.map((f) => `<td><input type="number" min="0" step="0.01" data-row="${i}" data-field="${f}"
        value="${r[f] ?? ""}" aria-label="${esc(PRICE_LABELS[f] || f)} price for ${esc(r.model || "new model")}"></td>`).join("");
    const provider = isBuiltin ? esc(PROVIDER_NAMES[r.provider] || r.provider)
      : `<select data-row="${i}" data-field="provider" aria-label="Provider for ${esc(r.model || "new model")}">${appState.cfg.prices.providers
        .map((p) => `<option value="${p}" ${p === r.provider ? "selected" : ""}>${esc(PROVIDER_NAMES[p] || p)}</option>`).join("")}</select>`;
    const inUse = appState.cfg.prices.in_use[r.model];
    const remove = inUse && appState.cfg.prices.rows.some((x) => x.model === r.model)
      ? `<button class="icon-btn" type="button" disabled title="Can't remove: it's the default for ${esc(inUse.join(", "))}" aria-label="Can't remove ${esc(r.model)}: it's in use">−</button>`
      : `<button class="icon-btn" type="button" data-remove-price="${i}" title="Remove this model" aria-label="Remove ${esc(r.model || "new model")}">−</button>`;
    return `<tr><td>${model}</td><td>${provider}</td>${cells}<td>${remove}</td></tr>`;
  }).join("");
  $("prices").innerHTML = `${head}<tbody>${rows}</tbody>`;
  $("prices").querySelectorAll("[data-field]").forEach((el) => {
    el.oninput = () => {
      const row = PRICES.rows[+el.dataset.row];
      const f = el.dataset.field;
      row[f] = f === "model" || f === "provider" ? el.value.trim() : el.value === "" ? null : Number(el.value);
      updatePriceStatus();
    };
  });
  $("prices").querySelectorAll("[data-remove-price]").forEach((b) => (b.onclick = () => {
    PRICES.rows.splice(+b.dataset.removePrice, 1);
    renderPrices();
  }));
  updatePriceStatus();
}

function updatePriceStatus() {
  const dirty = pricesDirty();
  $("price-save").disabled = !dirty;
  $("price-status").textContent = dirty ? "Unsaved changes" : "";
  $("price-status").classList.toggle("unsaved", dirty);
}

async function savePrices() {
  $("price-messages").innerHTML = "";
  try {
    loadPrices(await post("/api/prices", { rows: PRICES.rows }));
  } catch (err) {
    $("price-messages").innerHTML = `<div class="problem">${esc(err.message)}</div>`;
    return;
  }
  priceListeners.forEach((f) => f());
  toast("Prices saved. Estimates use them from now on.");
}

async function restorePrices() {
  if (!confirm("Restore the built-in prices? Your edited and added prices will be deleted.")) return;
  try {
    loadPrices(await post("/api/prices/restore", {}));
  } catch (err) {
    return toast(err.message);
  }
  $("price-messages").innerHTML = "";
  priceListeners.forEach((f) => f());
  toast("Restored the built-in prices.");
}

function buildPrices() {
  $("price-add").onclick = () => {
    PRICES.rows.push({ model: "", provider: "openai", ...Object.fromEntries(appState.cfg.prices.fields.map((f) => [f, null])) });
    renderPrices();
    $("prices").querySelector(`[data-row="${PRICES.rows.length - 1}"][data-field="model"]`).focus();
  };
  $("price-save").onclick = savePrices;
  $("price-restore").onclick = restorePrices;
  loadPrices(appState.cfg.prices);
}
