"""Load settings, prompts, prices, and API keys."""

import copy
import json
import math
import os
import re
from dataclasses import dataclass, fields
from pathlib import Path

import yaml

PACKAGE_DIR = Path(__file__).parent
PROMPTS_DIR = PACKAGE_DIR / "prompts"
CODECHECK_PROMPTS_DIR = PACKAGE_DIR / "codecheck" / "prompts"
PROMPT_DIRS = (PROMPTS_DIR, CODECHECK_PROMPTS_DIR)
INCLUDE_PATTERN = re.compile(r"^[ \t]*\{\{include:\s*(?P<name>[\w.\-]+)\s*\}\}[ \t]*$", re.MULTILINE)


def home() -> Path:
    """Return the directory for user settings and saved work."""
    return Path(os.environ.get("OMNICHECK_HOME") or Path.home() / "omnicheck").expanduser()


def custom_prompts_dir() -> Path:
    return home() / "custom-prompts"


def custom_prices_path() -> Path:
    return home() / "custom-prices.yml"


def default_prompt_path(name: str) -> Path:
    for folder in PROMPT_DIRS:
        if (folder / name).is_file():
            return folder / name
    raise FileNotFoundError(f"No built-in prompt named {name!r}")


def prompt_path(name: str) -> Path:
    custom = custom_prompts_dir() / name
    return custom if custom.is_file() else default_prompt_path(name)


def load_with_includes(name: str, builtin: bool = False) -> str:
    """Expand one level of prompt includes, stripping YAML front matter.
    Set builtin to ignore user edits."""
    find = default_prompt_path if builtin else prompt_path

    def include(m: re.Match) -> str:
        text = find(m.group("name")).read_text(encoding="utf-8")
        if text.startswith("---\n"):
            text = text[text.find("\n---\n", 3) + 5:]
        return text.strip()

    text = find(name).read_text(encoding="utf-8") if builtin else load_prompt(name)
    return INCLUDE_PATTERN.sub(include, text).strip()


@dataclass
class Keys:
    openai: str | None = None
    anthropic: str | None = None
    github: str | None = None
    protocols_io: str | None = None
    zenodo: str | None = None

    ENV_NAMES = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
                 "github": "GITHUB_TOKEN", "protocols_io": "PROTOCOLS_IO_TOKEN",
                 "zenodo": "ZENODO_API_KEY"}

    @classmethod
    def from_env(cls) -> "Keys":
        return cls(**{field: os.environ.get(name) or None for field, name in cls.ENV_NAMES.items()})

    def merged(self, **overrides: str | None) -> "Keys":
        """Return a copy with nonempty overrides applied."""
        out = copy.copy(self)
        for f in fields(self):
            value = (overrides.get(f.name) or "").strip()
            if value:
                setattr(out, f.name, value)
        return out


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(path: str | Path | None = None) -> dict:
    """Merge overrides and resolve model defaults for each step.
    A custom reviewers list replaces the entire default list."""
    config = yaml.safe_load((PACKAGE_DIR / "defaults.yml").read_text(encoding="utf-8"))
    for model, price in load_custom_prices().items():  # retain long-context rates for edited models
        if price is None:  # null marks a deleted model
            config["prices"].pop(model, None)
        else:
            config["prices"][model] = {**config["prices"].get(model, {}), **price}
    if path:
        user = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        config = _deep_merge(config, user)

    base = config["model_defaults"]
    config["reviewers"] = [{**base, **r} for r in config["reviewers"]]
    config["consolidator"] = {**base, **config["consolidator"]}
    config["code_check"] = {**base, **config["code_check"]}
    config["drafting"] = {**base, **config["drafting"]}
    config["tools"] = {name: {**base, **tool} for name, tool in config["tools"].items()}
    return config


def model_steps(config: dict) -> list[dict]:
    return [*config["reviewers"], config["consolidator"], config["code_check"], config["drafting"], *config["tools"].values()]


def apply_preset(config: dict, provider: str, preset: dict) -> None:
    """Apply a model preset without lowering any step's output limit."""
    for step in model_steps(config):
        step["provider"] = provider
        step["model"] = preset["model"]
        step["max_output_tokens"] = max(step["max_output_tokens"], preset.get("max_output_tokens_at_least", 0))


EFFORTS = ("low", "medium", "high", "xhigh", "max")
MAX_OUTPUT_TOKENS = 128_000
MAX_WEB_SEARCHES = 50


def _steps(config: dict) -> list[tuple[str, dict]]:
    """List steps in table order. All code reviewers share code_check."""
    steps, seen_code = [], False
    for r in config["reviewers"]:
        if r["input"] == "code":
            if not seen_code:
                steps.append((r["tag"], config["code_check"]))
                seen_code = True
        else:
            steps.append((r["tag"], r))
    return [*steps, ("consolidator", config["consolidator"])]


def step_row(name: str, s: dict) -> list:
    return [name, s["provider"], s["model"], s["effort"], s["max_output_tokens"],
            s["max_web_searches"] if s.get("web_search") else 0, bool(s.get("include_images", True))]


def settings_rows(config: dict) -> list[list]:
    return [step_row(name, s) for name, s in _steps(config)]


def apply_settings(config: dict, rows: list[list]) -> None:
    """Validate and apply model rows. The planner checks prices separately."""
    steps = _steps(config)
    if len(rows) != len(steps):
        raise ValueError("the settings table must keep one row per step")
    for (name, step), row in zip(steps, rows, strict=True):
        apply_row(config, name, step, row)


def apply_row(config: dict, name: str, step: dict, row: list) -> None:
    _, provider, model, effort, max_output, searches, images = row
    provider, model, effort = str(provider).strip().lower(), str(model).strip(), str(effort).strip().lower()
    if provider not in PROVIDERS:
        raise ValueError(f"{name}: provider must be one of {', '.join(PROVIDERS)}")
    if not model:
        raise ValueError(f"{name}: model is empty")
    if effort not in EFFORTS:
        raise ValueError(f"{name}: effort must be one of {', '.join(EFFORTS)}")
    try:
        max_output, searches = int(float(max_output)), int(float(searches))
    except (TypeError, ValueError):
        raise ValueError(f"{name}: max output tokens and web searches must be whole numbers") from None
    if not 1000 <= max_output <= MAX_OUTPUT_TOKENS:
        raise ValueError(f"{name}: max output tokens must be between 1,000 and {MAX_OUTPUT_TOKENS:,}")
    if not 0 <= searches <= MAX_WEB_SEARCHES:
        raise ValueError(f"{name}: web searches must be between 0 and {MAX_WEB_SEARCHES}")
    priced = config["prices"].get(model)
    if priced and priced.get("provider", provider) != provider:
        raise ValueError(f"{name}: {model} is an {priced['provider']} model, not {provider}")
    step.update(provider=provider, model=model, effort=effort, max_output_tokens=max_output,
                web_search=searches > 0, max_web_searches=searches,
                include_images=str(images).lower() in ("true", "1", "yes", "✓"))


def load_prompt(name: str) -> str:
    """Read a named prompt or an explicit path."""
    path = Path(name)
    if path.is_absolute() or (len(path.parts) > 1 and path.exists()):
        return path.read_text(encoding="utf-8")
    try:
        return prompt_path(name).read_text(encoding="utf-8")
    except FileNotFoundError:
        if path.is_file():
            return path.read_text(encoding="utf-8")
        raise


PROVIDERS = ("openai", "anthropic")
PRICE_FIELDS = {  # Each field specifies a label, whether it is required, and its maximum price.
    "input": ("input", True, 1000),
    "cached_input": ("cached input", False, 1000),
    "cache_write": ("cache write", False, 1000),
    "output": ("output", True, 1000),
    "web_search": ("web search", True, 10),
}


def default_prices() -> dict:
    return yaml.safe_load((PACKAGE_DIR / "defaults.yml").read_text(encoding="utf-8"))["prices"]


def validate_prices(prices: dict) -> dict:
    """Validate model prices and identify the offending field on error."""
    out = {}
    for model, given in prices.items():
        model = str(model).strip()
        if not model or re.search(r"\s", model):
            raise ValueError(f"Model names can't be empty or contain spaces: {model!r}")
        if not isinstance(given, dict):
            raise ValueError(f"{model}: expected a list of prices")
        unknown = sorted(set(given) - set(PRICE_FIELDS) - {"provider", "long_context"})
        if unknown:
            raise ValueError(f"{model}: unknown price {', '.join(unknown)} (use {', '.join(PRICE_FIELDS)})")
        provider = str(given.get("provider") or "").strip().lower()
        if provider not in PROVIDERS:
            raise ValueError(f"{model}: provider must be one of {', '.join(PROVIDERS)}")
        entry = {"provider": provider}
        for key, (name, required, highest) in PRICE_FIELDS.items():
            value = given.get(key)
            if value is None or value == "":
                if required:
                    raise ValueError(f"{model}: the {name} price is required")
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{model}: the {name} price must be a number") from None
            if not (math.isfinite(value) and 0 <= value <= highest):
                raise ValueError(f"{model}: the {name} price must be between 0 and {highest}")
            if key in ("input", "output") and value == 0:  # a zero price would bypass cost checks
                raise ValueError(f"{model}: the {name} price must be above 0")
            entry[key] = value
        long = given.get("long_context")
        if long is not None:
            try:
                tier = {k: float(v) for k, v in long.items() if k in ("above_tokens", *PRICE_FIELDS)}
            except (AttributeError, TypeError, ValueError):
                tier = {}
            if not tier.get("above_tokens", 0) > 0 or not all(math.isfinite(v) and v >= 0 for v in tier.values()):
                raise ValueError(f"{model}: long_context needs above_tokens and prices, all numbers")
            entry["long_context"] = tier
        out[model] = entry
    return out


def load_custom_prices() -> dict:
    """Load user prices. A null entry disables a built-in model."""
    path = custom_prices_path()
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        data = {"": data}
    try:
        removed = {m: None for m, p in data.items() if p is None and m in default_prices()}
        return {**validate_prices({m: p for m, p in data.items() if p is not None}), **removed}
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from None


def save_custom_prices(prices: dict) -> None:
    """Save only overrides and deletions. Remove the file if prices match the defaults."""
    defaults = {m: {k: v for k, v in p.items() if k != "long_context"} for m, p in default_prices().items()}
    changed = {m: {k: v for k, v in p.items() if k != "long_context"}
               for m, p in validate_prices(prices).items()}
    changed = {m: p for m, p in changed.items() if defaults.get(m) != p}
    changed.update({m: None for m in defaults if m not in prices})
    path = custom_prices_path()
    if not changed:
        path.unlink(missing_ok=True)
        return
    header = ("# Model prices edited in the app, merged over the built-in ones (defaults.yml).\n"
              "# USD per million tokens (input, cached_input, cache_write, output) and per web search.\n"
              "# A built-in model set to null was removed in the app.\n")
    path.write_text(header + yaml.safe_dump(changed, sort_keys=False, default_flow_style=None, width=1000), encoding="utf-8")


def read_record(path: Path) -> dict:
    """Read a run record, returning an empty dict if unavailable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def model_fields(requested: str, served: str | None) -> dict:
    """Record the requested model separately when a fallback responds."""
    served = served or requested
    return {"model": served} if served == requested else {"model": served, "requested_model": requested}


def slug(s: str, n: int = 50) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:n] or "untitled"


def unique_path(path: Path, numbered: str = "{stem}-{n}{suffix}") -> Path:
    """Return the first available path, adding a numeric suffix if needed."""
    out, n = path, 2
    while out.exists():
        out = path.with_name(numbered.format(stem=path.stem, n=n, suffix=path.suffix))
        n += 1
    return out


def folder_date(name: str) -> str:
    """Format the timestamp in a run directory name for display."""
    stamp = name.split("_")
    return f"{stamp[0]} {stamp[1][:2]}:{stamp[1][2:4]}" if len(stamp) > 1 and len(stamp[1]) >= 4 else ""
