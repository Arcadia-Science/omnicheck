"""Run OpenAI and Anthropic requests against a shared cost estimate."""

import math
import re
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

import anthropic
import httpx2
import openai

from .delivery import Capture

CHARS_PER_TOKEN = 4
TOKENS_PER_IMAGE = 1600  # images are downscaled to at most 1568 px on the long edge
TOKENS_PER_PAGE = 3000  # a PDF page is sent as its text and an image of the page
SEARCH_RESULT_TOKENS = 10_000
ANTHROPIC_WEB_SEARCH = "web_search_20260209"
LONG_CONTEXT_MARGIN = 0.75  # allow for token-count uncertainty near the long-context threshold


def rates(price: dict, prompt_tokens: float) -> dict:
    """Select rates by prompt length."""
    long = price.get("long_context")
    if long and prompt_tokens > long["above_tokens"]:
        return {**price, **{k: v for k, v in long.items() if k != "above_tokens"}}
    return price


def _cost(price: dict, usage: "Usage") -> float:
    """Summing search rounds can push the estimate into long-context pricing."""
    p = rates(price, usage.input_tokens + usage.cache_write_tokens + usage.cache_read_tokens)
    return (
        usage.input_tokens * p["input"] / 1e6
        + usage.cache_write_tokens * p.get("cache_write", p["input"]) / 1e6
        + usage.cache_read_tokens * p.get("cached_input", p["input"]) / 1e6
        + usage.output_tokens * p["output"] / 1e6
        + usage.web_searches * p.get("web_search", 0)
    )


class BudgetExceeded(Exception):
    """A request blocked before submission."""


@dataclass
class Usage:
    input_tokens: int = 0  # uncached input
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0
    web_searches: int = 0
    requests: int = 0
    cost: float = 0.0

    def add(self, other: "Usage") -> None:
        for name, value in asdict(other).items():
            setattr(self, name, getattr(self, name) + value)


@dataclass
class ModelResult:
    text: str = ""
    model: str = ""  # actual model after fallback
    incomplete_reason: str | None = None
    error: str | None = None
    usage: Usage = field(default_factory=Usage)


def parse_limit(value, error: type[Exception] = ValueError) -> float:
    """Validate a stop threshold in USD."""
    try:
        limit = float(value)
    except (TypeError, ValueError):
        limit = math.nan
    if not math.isfinite(limit) or limit <= 0:
        raise error("Set a stop threshold above $0.")
    return limit


def output_and_searches(step: dict, typical: bool = False) -> tuple[int, int]:
    """Return output and search allowances, or typical output and half the searches."""
    output = step["max_output_tokens"]
    searches = step["max_web_searches"] if step.get("web_search") else 0
    if typical:
        return min(step.get("typical_output_tokens", output), output), math.ceil(searches / 2)
    return output, searches


def caches_input(step: dict) -> bool:
    """OpenAI caches automatically. Anthropic requires explicit prompt caching."""
    return step.get("provider") != "anthropic" or bool(step.get("prompt_caching"))


class Budget:
    """Estimated-cost budget shared by every request in a run. Thread-safe."""

    def __init__(self, limits: dict, prices: dict, cancelled: threading.Event | None = None):
        self.max_cost = float(limits["max_cost_usd"])
        if not math.isfinite(self.max_cost) or self.max_cost <= 0:  # nonfinite values bypass comparisons
            raise ValueError(f"max_cost_usd must be a number above 0, not {limits['max_cost_usd']!r}")
        self.max_requests = int(limits["max_model_calls"])
        self.prices = prices
        self.cancelled = cancelled or threading.Event()
        self.halted: str | None = None  # first error that blocks further work
        self.refused_keys: set[str] = set()  # skip providers that rejected a key
        self.spent = 0.0
        self.reserved = 0.0
        self.requests = 0
        self.ledger: list[dict] = []
        self._lock = threading.Lock()
        self.output_dir: Path | None = None
        self.on_event = None

    def price(self, model: str) -> dict:
        if model not in self.prices:
            raise BudgetExceeded(
                f"No price for model {model!r}. Add one under Settings → Model prices, "
                "so the app can estimate costs and check its stop threshold."
            )
        return self.prices[model]

    def estimate(self, model: str, input_chars: int, images: int, max_output: int, searches: int, pages: int = 0,
                 cached: bool = True) -> float:
        """Estimate input, output, and search costs with a margin for long prompts.
        Searches add fresh results and reread the original input, at cached rates
        when available."""
        price = self.price(model)
        input_tokens = input_chars / CHARS_PER_TOKEN + images * TOKENS_PER_IMAGE + pages * TOKENS_PER_PAGE
        results = searches * SEARCH_RESULT_TOKENS
        p = rates(price, (input_tokens + results) / LONG_CONTEXT_MARGIN)
        input_rate = max(p["input"], p.get("cache_write", 0))
        reread_rate = p.get("cached_input", p["input"]) if cached else input_rate
        return (
            (input_tokens + results) * input_rate / 1e6
            + searches * input_tokens * reread_rate / 1e6
            + max_output * p["output"] / 1e6
            + searches * p.get("web_search", 0)
        )

    def estimate_step(self, step: dict, system: str, parts: list[dict], extra_chars: int = 0,
                      typical: bool = False) -> tuple[float, int]:
        """Return the estimated cost and input character count for one step."""
        parts = sent_parts(step, parts)
        chars = len(system) + extra_chars + sum(len(p["text"]) for p in parts if p["type"] == "text")
        images = sum(p["type"] == "image" for p in parts)
        pages = sum(p["pages"] for p in parts if p["type"] == "document")
        return self.estimate(step["model"], chars, images, *output_and_searches(step, typical), pages, caches_input(step)), chars

    @property
    def stopped(self) -> bool:
        return self.cancelled.is_set() or self.halted is not None

    def halt(self, reason: str) -> None:
        """Block further requests and retain the first failure reason."""
        self.halted = self.halted or reason

    def reserve(self, label: str, amount: float, count: bool = True) -> None:
        """Reserve estimated cost before sending. Resumes and fallbacks have separate
        attempt limits, so they can reserve funds without using a request slot."""
        with self._lock:
            if self.cancelled.is_set():
                raise BudgetExceeded("the run was stopped")
            if self.halted:
                raise BudgetExceeded(self.halted)
            if count and self.requests >= self.max_requests:
                raise BudgetExceeded(f"the run reached its limit of {self.max_requests} model requests")
            if self.spent + self.reserved + amount > self.max_cost:
                raise BudgetExceeded(
                    f"{label}'s estimated cost of ${amount:.2f} would exceed the ${self.max_cost:.2f} stop threshold "
                    f"(${self.spent:.2f} in recorded estimates, ${self.reserved:.2f} reserved for requests in flight)"
                )
            self.requests += count
            self.reserved += amount

    def settle(self, label: str, model: str, amount: float, usage: Usage, refund_request: bool = False) -> None:
        """Replace the reservation with recorded cost. Refund the request slot
        if the provider rejected the request before processing."""
        with self._lock:
            self.reserved -= amount
            self.spent += usage.cost
            self.requests -= refund_request
            self.ledger.append({"step": label, "model": model, **asdict(usage)})


def ledger_total(rows) -> Usage:
    total = Usage()
    for row in rows:
        total.add(Usage(**{k: v for k, v in row.items() if k not in ("step", "model")}))
    return total


def sent_parts(step: dict, parts: list[dict]) -> list[dict]:
    """Filter out nontext parts when figures are disabled."""
    return parts if step.get("include_images", True) else [p for p in parts if p["type"] == "text"]


# Convert shared text, image, and PDF parts to provider-specific formats.


def _openai_parts(parts: list[dict]) -> list[dict]:
    out = []
    for p in parts:
        if p["type"] == "text":
            out.append({"type": "input_text", "text": p["text"]})
            continue
        url = f"data:{p['media_type']};base64,{p['data']}"
        if p["type"] == "document":
            out.append({"type": "input_file", "filename": p["filename"], "file_data": url, "detail": p.get("detail", "auto")})
        else:
            out.append({"type": "input_image", "image_url": url, "detail": p.get("detail", "auto")})
    return out


def _anthropic_parts(parts: list[dict]) -> list[dict]:
    out = []
    for p in parts:
        if p["type"] == "text":
            if p["text"].strip():
                out.append({"type": "text", "text": p["text"]})
        else:
            source = {"type": "base64", "media_type": p["media_type"], "data": p["data"]}
            out.append({"type": p["type"], "source": source})
    return out


# Requests


def _retryable(exc: Exception) -> bool:
    """Retry only rate-limit rejections. Timeouts and server errors may follow billable work."""
    if isinstance(exc, (openai.RateLimitError, anthropic.RateLimitError)):
        return exc.status_code == 429 and getattr(exc, "code", None) != "insufficient_quota"  # out of credit: waiting won't help
    return False


def _retry_delay(exc: Exception) -> float:
    response = getattr(exc, "response", None)
    header = response.headers.get("retry-after") if response is not None else None
    try:
        return min(float(header), 60.0)
    except (TypeError, ValueError):
        return 20.0


MAY_BE_CHARGED = "The provider may still charge for it; check your usage page."


PROVIDER_NAMES = {"openai": "OpenAI", "anthropic": "Anthropic"}

CUT_SHORT = {
    "max_output_tokens": "output limit of {limit:,} tokens reached",
    "content_filter": "stopped by the provider's content filter",
}


def _cut_reason(code: str | None, step: dict) -> str | None:
    return CUT_SHORT[code].format(limit=step["max_output_tokens"]) if code in CUT_SHORT else code


def _duration(seconds: float) -> str:
    return f"{seconds / 60:g} minutes" if seconds >= 120 and seconds % 60 == 0 else f"{seconds:g} seconds"


def _never_connected(exc: Exception) -> bool:
    """Check whether the connection failed before transmission."""
    return isinstance(exc, (openai.APIError, anthropic.APIError)) and isinstance(exc.__cause__, (httpx2.ConnectError, httpx2.ConnectTimeout))


def _error_text(exc: Exception, provider: str, timeout: float | None = None) -> str:
    name = PROVIDER_NAMES.get(provider, provider)
    status = getattr(exc, "status_code", None)
    message = (getattr(exc, "message", None) or str(exc)).strip().rstrip(".")
    if isinstance(exc, (openai.AuthenticationError, anthropic.AuthenticationError)):
        return f"{name} refused the API key. Check it under Settings → API keys"
    if _never_connected(exc):
        return f"couldn't connect to {name}. Check your internet connection, then try again. Nothing was sent, so there's no charge."
    if isinstance(exc, (openai.APITimeoutError, anthropic.APITimeoutError)):
        limit = f" ({_duration(timeout)})" if timeout else ""
        return (f"{name} sent nothing for longer than the request timeout{limit}. {MAY_BE_CHARGED} "
                "If this keeps happening, raise the request timeout under Customize models on the OmniReport form.")
    if isinstance(exc, (openai.APIConnectionError, anthropic.APIConnectionError)):
        return (f"the connection to {name} failed or dropped before the answer arrived. This usually means the "
                f"computer slept or lost internet. {MAY_BE_CHARGED}")
    if status and status < 400:
        return f"{message}. {MAY_BE_CHARGED}"
    if status and status >= 500:
        return f"{name} had a server error ({status}: {message}). Try again later. {MAY_BE_CHARGED}"
    if status == 429 and getattr(exc, "code", None) != "insufficient_quota":
        return f"API error 429: {message}. Wait a few minutes, then try again."
    return f"API error {status}: {message}." if status else f"{message}."


def _failed_attempt(exc: Exception, capture: Capture, estimate: float, provider: str, limits: dict) -> tuple[Usage, str, bool, bool]:
    """Return usage, error message, retry eligibility, and request refund eligibility."""
    api_error = isinstance(exc, (openai.APIError, anthropic.APIError))
    started = bool(capture.text or capture.record.get("response_id"))
    retryable = api_error and _retryable(exc) and not started
    status = getattr(exc, "status_code", None)
    rejected = not started and (retryable or bool(status and 400 <= status < 500) or _never_connected(exc))
    # A timeout after connecting may still incur charges.
    usage = Usage(requests=1, cost=0.0 if rejected else estimate)
    if api_error:
        error = _error_text(exc, provider, limits.get("request_timeout_s"))
    else:
        error = f"{type(exc).__name__}: {exc}. {MAY_BE_CHARGED}"
    return usage, error, retryable, rejected


def _joined(result: ModelResult, texts: list[str], step: dict) -> ModelResult:
    """Combine the text from all rounds of a paused turn."""
    result.text = "\n\n".join(t for t in texts if t.strip())
    if not result.text:
        result.error = "the model returned no text"
        if result.incomplete_reason == _cut_reason("max_output_tokens", step):  # reasoning counts toward the limit
            result.error = (f"the model used its whole output limit ({step['max_output_tokens']:,} tokens) before writing "
                            "an answer; raise this step's max output tokens")
        elif result.incomplete_reason:
            result.error += f" ({result.incomplete_reason})"
    return result


def _costs_no_more(prices: dict, fallback: str, model: str) -> bool:
    """Compare base token rates before allowing a fallback."""
    mine, theirs = prices.get(model), prices.get(fallback)
    return bool(mine and theirs) and all(theirs.get(k, 0) <= mine.get(k, 0) for k in ("input", "cache_write", "output"))


def call_model(
    step: dict,
    system: str,
    parts: list[dict],
    *,
    keys,
    budget: Budget,
    limits: dict,
    label: str,
    log=print,
    turns: list[tuple[str, str]] = (),
    cache_key: str | None = None,
    counted: bool = True,
) -> ModelResult:
    """Run a model step, reserving cost for every attempt.
    Rate-limit retries and paused turns have separate limits. OpenAI can retry
    a refusal once on a fallback model. Optional turns are (role, text) pairs."""
    provider, model = step["provider"], step["model"]
    parts = sent_parts(step, parts)
    turn_chars = sum(len(t) for _, t in turns)
    estimate, chars = budget.estimate_step(step, system, parts, turn_chars)
    if chars > limits["max_input_chars"]:
        return ModelResult(
            model=model,
            error=f"input is {chars:,} characters, over the {limits['max_input_chars']:,} limit; nothing was sent",
        )

    if provider in budget.refused_keys:
        return ModelResult(model=model, error=f"not sent: {PROVIDER_NAMES.get(provider, provider)} refused the API key earlier in this run. "
                                              "Check it under Settings → API keys")
    capture = Capture(None, label, model, estimate, on_save_error=budget.halt)
    if provider == "openai":
        if not keys.openai:
            return ModelResult(model=model, error="no OpenAI API key. Add it under Settings → API keys")
        send = _openai_sender(step, system, parts, turns, keys.openai, limits, cache_key, capture)
    elif provider == "anthropic":
        if not keys.anthropic:
            return ModelResult(model=model, error="no Anthropic API key. Add it under Settings → API keys")
        send = _anthropic_sender(step, system, parts, turns, keys.anthropic, limits, capture)
    else:
        return ModelResult(model=model, error=f"unknown provider {provider!r}")

    result = ModelResult(model=model)
    texts: list[str] = []
    retries_left = limits["retries"]
    continuations_left = limits["max_continuations"]
    paused_tokens = 0  # search results and generated text added by paused rounds

    def rescue(text: str) -> None:
        if text:
            if budget.on_event:
                budget.on_event({"type": "unsaved", "label": label, "text": text})
            else:
                log(f"  {label}: copy this response before closing the app:\n\n{text}")

    def end(error: str, paused: str) -> ModelResult:
        """Preserve partial text from a paused turn when possible."""
        if any(t.strip() for t in texts):
            result.incomplete_reason = paused
            return _joined(result, texts, step)
        result.error = error
        return result

    while True:
        try:
            capture.start(budget.output_dir)
        except OSError as exc:
            budget.halt(f"output could not be saved: {exc}")
            return end(f"output could not be saved; nothing was sent: {exc}",
                       f"output could not be saved; nothing more was sent: {exc}")
        try:
            budget.reserve(label, estimate, count=counted)
        except BudgetExceeded as exc:
            return end(f"not run: {exc}", f"paused; the continuation wasn't run: {exc}")
        try:
            capture.sent()
        except OSError as exc:
            budget.halt(f"output could not be saved: {exc}")
            budget.settle(label, model, estimate, Usage(), refund_request=counted)
            return end(f"{budget.halted}. Nothing was sent.", f"{budget.halted}. Nothing more was sent.")
        try:
            price = budget.price(model)
            reply = send(price)
        except Exception as exc:
            if isinstance(exc, OSError):
                budget.halt(f"output could not be saved: {exc}")
            usage, error, retryable, rejected = _failed_attempt(exc, capture, estimate, provider, limits)
            if isinstance(exc, (openai.AuthenticationError, anthropic.AuthenticationError)):
                budget.refused_keys.add(provider)
            budget.settle(label, model, estimate, usage, refund_request=rejected and counted)
            result.usage.add(usage)
            try:
                capture.finish(capture.text, error=error, cost=usage.cost)
            except OSError as save_error:
                budget.halt(f"output could not be saved: {save_error}")
                error += f" Output could not be saved: {save_error}"
                rescue(capture.text)
            if capture.text.strip():
                texts.append(capture.text)
                result.incomplete_reason = f"the response was interrupted: {error}"
                return _joined(result, texts, step)
            if retryable and retries_left > 0:
                retries_left -= 1
                delay = _retry_delay(exc)
                log(f"  {label}: rate limited by {PROVIDER_NAMES.get(provider, provider)}; retrying in {delay:.0f} s")
                budget.cancelled.wait(delay)  # cancellation wakes the wait and blocks the next reservation
                continue
            return end(error, f"paused; the continuation failed: {error}")

        if reply.get("attempts"):
            reply["usage"].cost = _cost(price, Usage(web_searches=reply["usage"].web_searches)) + sum(
                _cost(budget.prices.get(name, price), u) for name, u in reply["attempts"])
        budget.settle(label, model, estimate, reply["usage"])
        result.usage.add(reply["usage"])
        if capture.save_error:
            log(f"  {label}: {capture.save_error}. No new requests will start.")
        try:
            capture.finish(reply["text"], error=reply.get("error"), incomplete=reply.get("incomplete"), cost=reply["usage"].cost)
        except OSError as exc:
            budget.halt(f"output could not be saved: {exc}")  # stop further requests if saving fails
            reply["incomplete"] = f"output could not be saved: {exc}"
            log(f"  {label}: {reply['incomplete']}; keeping the response in memory")
            rescue(reply["text"] or capture.text)
        if reply.get("model") and not reply["model"].startswith(model):  # ignore dated snapshots of the requested model
            result.model = reply["model"]
        if reply.get("error"):
            fallback = step.get("refusal_fallback_model")
            if (provider == "openai" and reply.get("refused") and step.get("refusal_fallback") and fallback and fallback != model
                    and not texts and _costs_no_more(budget.prices, fallback, model)):
                log(f"  {label}: {model} declined the request; trying {fallback}")
                retry = call_model({**step, "model": fallback, "refusal_fallback_model": None}, system, parts,
                                   keys=keys, budget=budget, limits=limits, label=f"{label} ({fallback})",
                                   log=log, turns=turns, cache_key=cache_key, counted=False)
                retry.usage.add(result.usage)
                return retry
            if any(t.strip() for t in texts):
                if reply.get("text", "").strip():
                    texts.append(reply["text"])
                result.incomplete_reason = f"paused; the continuation failed: {reply['error']}"
                return _joined(result, texts, step)
            result.text = reply.get("text", "")  # retain rejected output alongside its error
            result.error = reply["error"]
            return result
        texts.append(reply["text"])
        if not reply.get("paused"):
            result.incomplete_reason = _cut_reason(reply.get("incomplete"), step)
            return _joined(result, texts, step)
        if continuations_left <= 0:
            result.incomplete_reason = "web searches paused more times than the app allows"
            return _joined(result, texts, step)
        continuations_left -= 1
        counted = False
        # Usage counts the prompt once per search round. Only add new tokens on resume.
        paused_tokens += reply["usage"].web_searches * SEARCH_RESULT_TOKENS + reply["usage"].output_tokens
        estimate = max(estimate, budget.estimate_step(step, system, parts, turn_chars + paused_tokens * CHARS_PER_TOKEN)[0])
        capture.estimate = estimate
        log(f"  {label}: long web-search turn paused; resuming")


def _openai_sender(step: dict, system: str, parts: list[dict], turns, api_key: str, limits: dict, cache_key: str | None,
                   capture: Capture | None = None):
    capture = capture or Capture(None, "OpenAI", step["model"], 0)
    client = openai.OpenAI(api_key=api_key, max_retries=0, timeout=limits["request_timeout_s"])
    body = {
        "model": step["model"],
        "instructions": system,
        "input": [{"role": "user", "content": _openai_parts(parts)}, *({"role": r, "content": t} for r, t in turns)],
        "reasoning": {"effort": step["effort"]},
        "max_output_tokens": step["max_output_tokens"],
        "store": False,
    }
    if step.get("web_search"):
        body["tools"] = [{"type": "web_search"}]
        body["max_tool_calls"] = step["max_web_searches"]
    if cache_key:
        body["prompt_cache_key"] = cache_key

    def send(price: dict) -> dict:
        # Streaming avoids timeouts during extended reasoning.
        with client.responses.stream(**body) as stream:
            response = None
            for event in stream:
                if event.type in ("response.output_text.delta", "response.refusal.delta"):
                    capture.delta(event.delta)
                elif event.type == "response.created":
                    capture.identify(event.response.id)
                elif event.type in ("response.completed", "response.incomplete", "response.failed"):
                    response = event.response
                elif event.type == "error":
                    raise RuntimeError(f"OpenAI stream error: {event.message}")
            if response is None:
                response = stream.get_final_response()
            capture.response(response)
        u = response.usage
        details = u.input_tokens_details if u else None
        cached = (details.cached_tokens or 0) if details else 0
        written = (getattr(details, "cache_write_tokens", 0) or 0) if details else 0
        searches = sum(1 for item in response.output if item.type == "web_search_call")
        usage = Usage(
            input_tokens=(u.input_tokens - cached - written) if u else 0,
            cache_write_tokens=written,
            cache_read_tokens=cached,
            output_tokens=u.output_tokens if u else 0,
            web_searches=searches,
            requests=1,
        )
        # Use the estimate if a failed response omits billable usage.
        usage.cost = _cost(price, usage) if u else capture.estimate
        text = "\n\n".join(
            c.text for item in response.output if item.type == "message"
            for c in item.content if c.type == "output_text"
        )
        # Strip OpenAI tracking parameters from citations.
        text = re.sub(r"[?&]utm_source=openai(?=[)\]\s#\"'>]|$)", "", text)
        text = re.sub(r"\?utm_source=openai&", "?", text)
        reply = {"text": text, "usage": usage}
        refused = any(c.type == "refusal" for item in response.output if item.type == "message" for c in item.content)
        if refused:
            reply["text"] = text or "\n\n".join(c.refusal for item in response.output if item.type == "message"
                                                   for c in item.content if c.type == "refusal")
            reply["error"] = "the model declined the request"
            reply["refused"] = True
        elif response.status == "failed":
            reply["error"] = response.error.message if response.error else "the model call failed"
        elif response.incomplete_details:
            reply["incomplete"] = response.incomplete_details.reason
        return reply

    return send


def _cited_text(content: str, citations) -> str:
    """Keep web citations beside the passage they support, including in Markdown exports."""
    links = []
    for citation in citations or ():
        if citation.type != "web_search_result_location":
            continue
        try:
            url = urlsplit(citation.url)
            host = url.hostname
        except ValueError:
            continue
        if url.scheme not in ("http", "https") or not host:
            continue
        label = host.removeprefix("www.") if re.fullmatch(r"[\w.-]+", host) else "source"
        target = quote(citation.url, safe=":/?#@!$&'+,;=%~-._")
        links.append(f"[{label}]({target})")
    if not links:
        return content
    text = content.rstrip()
    return text + " " + " ".join(dict.fromkeys(links)) + content[len(text):]


def _anthropic_sender(step: dict, system: str, parts: list[dict], turns, api_key: str, limits: dict, capture: Capture | None = None):
    capture = capture or Capture(None, "Anthropic", step["model"], 0)
    client = anthropic.Anthropic(api_key=api_key, max_retries=0, timeout=limits["request_timeout_s"])
    messages = [{"role": "user", "content": _anthropic_parts(parts)}, *({"role": r, "content": t} for r, t in turns)]
    kwargs = {
        "model": step["model"],
        "max_tokens": step["max_output_tokens"],
        "system": system,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": step["effort"]},
    }
    if step.get("web_search"):
        search = {"type": ANTHROPIC_WEB_SEARCH, "name": "web_search", "max_uses": step["max_web_searches"]}
        if step["model"].startswith("claude-haiku"):
            search["allowed_callers"] = ["direct"]
        kwargs["tools"] = [search]
    if step.get("prompt_caching"):
        kwargs["cache_control"] = {"type": "ephemeral"}
    search_errors = set()  # a paused turn can resume after a search error

    def send(price: dict) -> dict:
        # Streaming avoids the SDK timeout for long requests.
        with client.beta.messages.stream(messages=messages, **kwargs) as stream:
            stopped = False
            for event in stream:
                if event.type == "message_start":
                    capture.identify(event.message.id, stream.request_id)
                elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                    capture.delta(event.delta.text)
                elif event.type == "content_block_delta" and event.delta.type == "citations_delta":
                    # Preserve links even if the stream ends before the final message.
                    if link := _cited_text("", [event.delta.citation]):
                        capture.delta(link)
                elif event.type == "content_block_start" and event.content_block.type == "text":
                    if capture.text:
                        capture.delta("\n\n")
                    if event.content_block.text:
                        capture.delta(event.content_block.text)
                elif event.type == "message_stop":
                    stopped = True
            message = stream.get_final_message()
            capture.response(message)
            if not stopped:
                raise RuntimeError("Anthropic stream ended without message_stop")
        u = message.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            web_searches=(u.server_tool_use.web_search_requests or 0) if u.server_tool_use else 0,
            requests=1,
        )
        usage.cost = _cost(price, usage)
        text, gap = "", ""
        for b in message.content:  # citations split text blocks within a paragraph
            if b.type == "text":
                text += (gap if text else "") + _cited_text(b.text, getattr(b, "citations", None))
                gap = ""
            else:
                if b.type == "web_search_tool_result" and getattr(b.content, "type", None) == "web_search_tool_result_error":
                    search_errors.add(b.content.error_code)
                gap = "\n\n"
        reply = {"text": text, "usage": usage, "model": message.model}
        attempts = [i for i in (u.iterations or []) if i.type in ("message", "fallback_message")]
        if len(attempts) > 1:  # top-level usage covers only the final attempt
            reply["attempts"] = [(i.model or step["model"], Usage(
                input_tokens=i.input_tokens, cache_write_tokens=i.cache_creation_input_tokens,
                cache_read_tokens=i.cache_read_input_tokens, output_tokens=i.output_tokens)) for i in attempts]
            for name in ("input_tokens", "cache_write_tokens", "cache_read_tokens", "output_tokens"):
                setattr(usage, name, sum(getattr(a, name) for _, a in reply["attempts"]))
        if message.stop_reason == "refusal":
            details = message.stop_details
            category = getattr(details, "category", None) if details else None
            reply["error"] = "the model declined the request" + (f" ({category})" if category else "")
        elif message.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": message.content})
            if message.container:  # resume in the same search container
                kwargs["container"] = message.container.id
            reply["paused"] = True
        elif message.stop_reason == "max_tokens":
            reply["incomplete"] = "max_output_tokens"
        elif message.stop_reason == "model_context_window_exceeded":
            reply["incomplete"] = "the model's context window filled up"
        if search_errors:
            reason = f"Anthropic web search failed ({', '.join(sorted(search_errors))})"
            reply["incomplete"] = "; ".join(filter(None, (_cut_reason(reply.get("incomplete"), step), reason)))
        return reply

    return send
