"""Model presets, API keys, prices, and prompt overrides."""

import copy
import os
from datetime import datetime

from dotenv import dotenv_values, set_key, unset_key

from .. import draft as drafting
from .. import tools
from ..config import (
    INCLUDE_PATTERN,
    PRICE_FIELDS,
    PROVIDERS,
    Keys,
    apply_preset,
    custom_prices_path,
    custom_prompts_dir,
    default_prices,
    default_prompt_path,
    home,
    load_config,
    prompt_path,
    save_custom_prices,
    settings_rows,
    step_row,
)
from ..llm import PROVIDER_NAMES

LIMIT_FIELDS = {  # config key: (label, minimum)
    "max_cost_usd": ("Stop when estimated costs exceed", 0.5),
    "max_model_calls": ("Most requests per run", 1),
    "parallel": ("Checks at a time", 1),
    "request_timeout_s": ("Request timeout (seconds)", 60),
}
TIER_NAMES = {"lower": "Lower", "midrange": "Medium", "higher": "Higher"}
# Prompts outside the reviewer list.
CODE_PROMPTS = [("system.md", "Code - Reproducibility"), ("triage.md", "Code - Triage")]
DRAFT_PROMPTS = [
    ("draft-system-prompt.txt", "Instructions", "draft"),
    ("draft-structure-prompt.txt", "Basic paper template", "structure"),
]
PLACEHOLDERS = {"additionalDetails"}


class Settings:
    def __init__(self, config_path: str | None):
        self.config_path = config_path
        self.env = Keys.from_env()
        self.env_file = home() / ".env"

    def load(self) -> dict:
        return load_config(self.config_path)

    def presets(self, base: dict) -> list[dict]:
        """Build model table rows for each preset and form."""
        out = []
        for tier, by_provider in base["presets"].items():
            for provider, preset in by_provider.items():
                config = copy.deepcopy(base)
                apply_preset(config, provider, preset)
                out.append((f"{tier}-{provider}", tier, provider, config))
        return [{"id": id_, "tier": tier, "provider": provider, "review": settings_rows(c),
                 "drafting": step_row("drafting", c["drafting"]),
                 "tools": {t: step_row(t, c["tools"][t]) for t in tools.tool_ids(c)}}
                for id_, tier, provider, c in out]

    # API keys

    def key_state(self) -> dict:
        """Report credential availability without revealing stored values."""
        saved = dotenv_values(self.env_file) if self.env_file.is_file() else {}
        return {"env": {k: bool(getattr(self.env, k)) for k in Keys.ENV_NAMES},
                "saved": {k: bool(saved.get(name)) for k, name in Keys.ENV_NAMES.items()},
                "env_file": str(self.env_file)}

    def save_keys(self, keys: dict) -> dict:
        values = {k: str(v).strip() for k, v in keys.items() if k in Keys.ENV_NAMES and v and str(v).strip()}
        if not values:
            raise ValueError("Type a key first.")
        self.env_file.touch(mode=0o600, exist_ok=True)
        for k, value in values.items():
            set_key(str(self.env_file), Keys.ENV_NAMES[k], value)
            os.environ[Keys.ENV_NAMES[k]] = value
        self.env_file.chmod(0o600)  # readable only by this user account
        self.env = Keys.from_env()
        return self.key_state()

    def forget_keys(self) -> dict:
        saved = dotenv_values(self.env_file) if self.env_file.is_file() else {}
        for name in Keys.ENV_NAMES.values():
            if name in saved:
                unset_key(str(self.env_file), name)
                if os.environ.get(name) == saved[name]:  # only clear keys loaded from this file
                    del os.environ[name]
        self.env = Keys.from_env()
        return self.key_state()

    def price_state(self, prices: dict | None = None) -> dict:
        prices = prices if prices is not None else self.load()["prices"]
        return {"rows": [{"model": m, **p} for m, p in prices.items()], "builtin": list(default_prices()), "providers": list(PROVIDERS),
                "fields": list(PRICE_FIELDS), "edited": custom_prices_path().is_file(), "path": str(custom_prices_path()),
                "in_use": self.models_in_use()}

    def models_in_use(self) -> dict[str, list[str]]:
        """Map required models to the defaults that depend on them."""
        config = self.load()
        steps = [*((r["label"], r) for r in config["reviewers"] if r["input"] != "code"),
                 ("Code check", config["code_check"]), (config["consolidator"]["label"], config["consolidator"]),
                 ("Presentation2Pub", config["drafting"]), *((t["label"], t) for t in config["tools"].values())]
        used: dict[str, list[str]] = {}
        for label, step in steps:
            used.setdefault(step["model"], []).append(label)
            if step.get("refusal_fallback") and step.get("refusal_fallback_model") and step["provider"] == "openai":
                used.setdefault(step["refusal_fallback_model"], []).append(f"{label} (if a request is declined)")
        for tier, by_provider in config["presets"].items():
            for provider, preset in by_provider.items():
                used.setdefault(preset["model"], []).append(
                    f"the {TIER_NAMES.get(tier, tier)} preset ({PROVIDER_NAMES.get(provider, provider)})")
        return {m: list(dict.fromkeys(where)) for m, where in used.items()}

    def save_prices(self, rows: list[dict]) -> dict:
        prices: dict[str, dict] = {}
        for row in rows:
            model = str(row.get("model") or "").strip()
            if model in prices:
                raise ValueError(f"{model} is listed twice.")
            prices[model] = {k: row.get(k) for k in ("provider", *PRICE_FIELDS)}
        current = self.load()["prices"]
        for model, where in self.models_in_use().items():
            if model in current and model not in prices:
                raise ValueError(f"{model} can't be removed: it's the default for {', '.join(where)}.")
        save_custom_prices(prices)
        return self.price_state()

    def restore_prices(self) -> dict:
        custom_prices_path().unlink(missing_ok=True)
        return self.price_state()

    # Prompts

    def prompt_catalog(self) -> dict[str, dict]:
        """List editable prompts in display order."""
        base = self.load()
        catalog: dict[str, dict] = {}

        def add(name, label, group, kind):
            try:
                default_prompt_path(name)
            except FileNotFoundError:
                return  # custom config paths are edited directly
            entry = catalog.setdefault(name, {"name": name, "label": label, "group": group, "kind": kind, "used_by": []})
            entry["used_by"].append(label)

        # Insertion order determines the group order in the UI.
        manuscript_tools = [t for t in ("hierarcher", "straightshooter") if t in tools.tool_ids(base)]
        for t in manuscript_tools:
            add(base["tools"][t]["prompt"], base["tools"][t]["label"], "Manuscript", f"tool:{t}")
        for r in base["reviewers"]:
            if r["input"] == "pub" and r.get("prompt"):
                add(r["prompt"], r["label"], "Manuscript", "review")
        for r in base["reviewers"]:
            if r["input"] not in ("pub", "code") and r.get("prompt"):
                add(r["prompt"], r["label"], "Additional material", "review")
        for name, label in CODE_PROMPTS:
            add(name, label, "Additional material", "code")
        add(base["consolidator"]["prompt"], "Inconsistencies", "OmniReport", "review")
        for name, label, kind in DRAFT_PROMPTS:
            add(name, label, "Presentation2Pub", kind)
        for t in tools.tool_ids(base):
            if t not in manuscript_tools:
                add(base["tools"][t]["prompt"], base["tools"][t]["label"], "Other", f"tool:{t}")
        add("style-guide.md", "Arcadia style guide", "Other", "text")
        return catalog

    @staticmethod
    def _edit_state(name: str) -> dict:
        """Report whether and when a prompt was edited."""
        custom = custom_prompts_dir() / name
        if not custom.is_file():
            return {"edited": False, "modified": ""}
        return {"edited": True, "modified": datetime.fromtimestamp(custom.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}

    def prompts(self) -> dict:
        items = [{**e, **self._edit_state(e["name"])} for e in self.prompt_catalog().values()]
        return {"prompts": items, "folder": str(custom_prompts_dir())}

    def prompt(self, name: str) -> dict:
        entry = self.prompt_catalog()[name]
        return {**entry, "text": prompt_path(name).read_text(encoding="utf-8"),
                "default": default_prompt_path(name).read_text(encoding="utf-8"), **self._edit_state(name)}

    def save_prompt(self, name: str, text: str) -> dict:
        entry = self.prompt_catalog()[name]
        text = text.replace("\r\n", "\n")
        if not text.strip():
            raise ValueError("A prompt can't be empty.")
        warnings = []
        if entry["kind"] == "review":
            unknown = sorted(set(tools.PLACEHOLDER.findall(text)) - PLACEHOLDERS)
            if unknown:
                raise ValueError(f"Unknown placeholder {', '.join('{{' + u + '}}' for u in unknown)}. "
                                 "Only {{additionalDetails}} is filled in.")
            if "===REVIEW_META===" not in text:
                warnings.append("This prompt no longer asks for the ===REVIEW_META=== block, so this check's "
                                "one-line summary will fall back to a generic message.")
        elif entry["kind"] == "structure":
            drafting.check_structure(text)
        elif entry["kind"].startswith("tool:"):
            tools.fill(entry["kind"][5:], text, {})  # validate placeholders
        else:
            for inc in INCLUDE_PATTERN.findall(text):
                try:
                    prompt_path(inc)
                except FileNotFoundError:
                    raise ValueError(f"{{{{include: {inc}}}}} points to a file that doesn't exist.") from None
        custom = custom_prompts_dir() / name
        if text == default_prompt_path(name).read_text(encoding="utf-8"):
            custom.unlink(missing_ok=True)
        else:
            custom.parent.mkdir(parents=True, exist_ok=True)
            custom.write_text(text, encoding="utf-8")
        return {"warnings": warnings, **self._edit_state(name), "path": str(custom)}

    def restore_prompt(self, name: str) -> None:
        self.prompt_catalog()[name]
        (custom_prompts_dir() / name).unlink(missing_ok=True)
