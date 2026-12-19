"""Prepare, run, and save Hierarcher, StraightShooter, PeerFinder, and SocialWriter results."""

import copy
import json
import re
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import apply_row, folder_date, load_prompt, model_fields, read_record, slug, unique_path
from .delivery import responses, unfinished, write_json
from .llm import Budget, BudgetExceeded, call_model, parse_limit
from .paper import Document

MAX_FIELD_CHARS = 5_000
PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
PAPER_IN_MESSAGE = "The full text of the manuscript is in my user message."  # refer to the manuscript without duplicating it
URL_PLACEHOLDER = "[PUB URL]"  # SocialWriter, when no URL is given
QUESTIONS_START = "I need a little more information"  # expected opening for Hierarcher questions
ANSWERED = "I've answered your questions, so give your full recommendation now without asking more."
SKIPPED = ("I'd rather not answer these questions. Give your full recommendation now with what you have, without asking more. "
           "Where you had to assume something, such as the main story or the audience, say so in a sentence.")

# Fields in display order are (key, label, help, kind, default). None means required.
# Send pubUrl with the paper. Other fields fill prompt placeholders.
FIELDS = {
    "hierarcher": [
        ("motivation", "Motivation", "Why you did this work and why you're sharing it", "text", "Not provided"),
        ("keyTakeaways", "Key takeaways", "What readers should come away knowing", "text", "Not provided"),
        ("targetAudience", "Target audience", "Who most needs to read this", "text", "Not provided"),
        ("nonAudience", "Not the audience", "Readers you *aren't* writing for", "text", "Not provided"),
        ("additionalNotes", "Additional notes", "Content you plan to add, or anything else Hierarcher should know", "text", "None"),
    ],
    "straightshooter": [
        ("targetAudience", "Target audience", "Who most needs to read this", "text", None),
        ("nonAudience", "Not the audience", "Readers you *aren't* writing for", "text", "Not provided"),
        ("keyTakeaways", "Key takeaways", "What readers should come away knowing", "text", None),
        ("desiredOutcome", "Desired outcome", "What you want readers to do or think after reading", "text", None),
    ],
    "peerfinder": [
        ("additionalDetails", "Additional details", "Anything that narrows who to suggest, such as the expertise you want "
         "feedback from, a field to reach, or people to leave out", "text", ""),
    ],
    "social_thread": [
        ("pubUrl", "Paper URL", "A link or DOI. Without one, SocialWriter puts [PUB URL] where the link goes, for you to replace.",
         "url", ""),
    ],
}


class ToolError(ValueError):
    """A tool error suitable for display."""


def tool_ids(config: dict) -> list[str]:
    return [t for t in config["tools"] if t in FIELDS]


def placeholders(tool: str) -> set[str]:
    return {key for key, *_ in FIELDS[tool] if key != "pubUrl"} | {"pubContent"}


def fill(tool: str, template: str, values: dict) -> str:
    """Fill the prompt, rejecting unknown placeholders."""
    blanks = {key: blank for key, *_, blank in FIELDS[tool]}
    unknown = sorted(set(PLACEHOLDER.findall(template)) - placeholders(tool))
    if unknown:
        raise ToolError(f"The prompt has placeholders the app can't fill: {', '.join('{{' + u + '}}' for u in unknown)}. "
                        "Remove them, or restore the default prompt.")

    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key == "additionalDetails" and values.get(key):  # label standalone context in PeerFinder
            return f"<Additional details>\n{values[key]}\n</Additional details>"
        return PAPER_IN_MESSAGE if key == "pubContent" else values.get(key) or blanks[key] or ""

    return PLACEHOLDER.sub(sub, template.lstrip("\ufeff").replace("\r\n", "\n"))


# StraightShooter returns ratings. Compute the score locally from total severity.

DIMENSIONS = {"audience": "Audience", "takeaways": "Key takeaways", "outcome": "Desired outcome"}
SEVERITY = {"met": 0, "minor": 0, "significant": 1, "missing": 2}
SCORES = [5, 3, 2, 1, 1, 1, 0]  # indexed by total severity
NO_DRIFT_POINT = "The reply rated this below “met” but didn't say why. Run StraightShooter again to see."
DRIFT_HEADING = "Where it drifts from your goals"
SCALE = ("5 means the pub fully serves your audience, key takeaways, and desired outcome. Each goal is rated met, minor gap, "
         "significant gap, or missing. Significant gaps and missing goals lower the score the most.")
STRAIGHT_QUOTES = str.maketrans("“”", '""')


def parse_ratings(text: str) -> dict[str, tuple[str, str]] | None:
    """Parse StraightShooter ratings or return None for invalid output.
    Treat "met" with a reported drift point as "minor"."""
    for raw in (text, text.translate(STRAIGHT_QUOTES)):  # curly quotes, e.g. from an edited prompt
        for start in (m.start() for m in re.finditer(r"\{", raw)):  # the object, wherever it sits in the reply
            try:
                data, out = json.JSONDecoder().raw_decode(raw, start)[0], {}
                for d in DIMENSIONS:
                    rating, point = str(data[d]["rating"]).strip().lower(), str(data[d].get("driftPoint") or "").strip()
                    point = "" if point.strip(" .-—").lower() in ("", "none", "n/a", "na", "null") else point
                    out[d] = ("minor" if rating == "met" and point else rating, point)
                if all(rating in SEVERITY for rating, _ in out.values()):
                    return out
            except (ValueError, KeyError, TypeError, AttributeError):
                pass
    return None


def ratings_complete(ratings: dict | None) -> bool:
    """Require a drift point for each unmet goal."""
    return bool(ratings) and all(point for rating, point in ratings.values() if rating != "met")


def score_markdown(ratings: dict[str, tuple[str, str]]) -> str:
    """Render the score, goals met, and drift points in dimension order."""
    points = [f"- **{DIMENSIONS[d]} ({rating}):** {point or NO_DRIFT_POINT}" for d, (rating, point) in ratings.items() if rating != "met"]
    met = [DIMENSIONS[d] for d, (rating, _) in ratings.items() if rating == "met"]
    severity = sum(SEVERITY[rating] for rating, _ in ratings.values())
    score = 4 if points and not severity else SCORES[severity]
    met_line = f"\n\n**Met:** {', '.join(met)}." if met and points else ""
    return (f"**Score: {score}/5**\n\n*{SCALE}*{met_line}\n\n## {DRIFT_HEADING}\n\n"
            + ("\n".join(points) if points else "None. The pub meets all three goals."))


def pub_url(text: str) -> str:
    """Normalize a DOI, domain, or URL to a web address."""
    url = text.strip().strip("<>()[]\"'“”‘’").strip()
    url = re.sub(r"^doi:\s*", "", url, flags=re.I)
    if re.match(r"10\.\d{4,9}/\S+$", url):
        url = f"https://doi.org/{url}"
    elif not re.match(r"https?://", url, re.I) and re.match(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(/\S*)?$", url):
        url = f"https://{url}"
    if not re.match(r"https?://[^\s/]+\.[^\s/]+\S*$", url, re.I):
        raise ToolError("The paper URL should be a web address, such as https://doi.org/10.… or the pub's link. "
                        "A DOI on its own works too.")
    return url


@dataclass
class Job:
    tool: str
    step: dict
    system: str
    parts: list[dict]
    budget: Budget
    folder: Path
    title: str
    values: dict
    paper: str = ""
    answers_for: str = ""  # Hierarcher run that asked the questions
    clarifications: str = ""  # keep Q&A separate from author notes


def prepare(tool: str, form: dict, config: dict, paper: Document, out_dir: Path, paper_name: str = "") -> tuple[Job, dict]:
    """Validate the form and estimate costs without calling the model."""
    if tool not in tool_ids(config):
        raise ToolError(f"Unknown tool {tool!r}.")
    step = copy.deepcopy(config["tools"][tool])
    if form.get("model"):
        apply_row(config, step["label"], step, form["model"])
    if tool == "peerfinder" and not (step.get("web_search") and step.get("max_web_searches")):
        raise ToolError("PeerFinder needs web search to verify candidates. Enable searches under Customize models.")
    answers = str(form.get("answers") or "").strip() if tool == "hierarcher" else ""
    skipped = tool == "hierarcher" and bool(form.get("skip")) and not answers
    answering = bool(answers) or skipped
    values = {}
    for key, label, *_ in FIELDS[tool]:
        value = str((form.get("fields") or {}).get(key) or "").strip()
        # Saved notes can include multiple rounds of Hierarcher questions.
        if len(value) > MAX_FIELD_CHARS and not (answering and key == "additionalNotes"):
            raise ToolError(f"{label} is {len(value):,} characters; the limit is {MAX_FIELD_CHARS:,}.")
        values[key] = value
    missing = [label for key, label, *_, blank in FIELDS[tool] if blank is None and not values[key]]
    if missing:
        raise ToolError(f"Add these first: {', '.join(missing)}.")
    if values.get("pubUrl"):
        values["pubUrl"] = pub_url(values["pubUrl"])
    clarifications = ""
    if answering:
        if len(answers) > MAX_FIELD_CHARS:
            raise ToolError(f"Your answers are {len(answers):,} characters; the limit is {MAX_FIELD_CHARS:,}.")
        reply = f"My answers:\n{answers}" if answers else "I didn't answer these."
        clarifications = "\n\n".join(filter(None, [
            str(form.get("clarifications") or "").strip(),
            f"Your clarifying questions:\n{str(form.get('questions') or '').strip()}", reply]))

    system = fill(tool, load_prompt(step["prompt"]), values)
    parts = list((paper if step.get("include_images", True) else paper.without_images()).parts)
    if clarifications:
        parts.append({"type": "text", "text": f"\n\n<ClarifyingQuestionsAndAnswers>\n{clarifications}\n</ClarifyingQuestionsAndAnswers>"
                                              f"\n\n{ANSWERED if answers else SKIPPED}"})
    if values.get("pubUrl"):
        parts.append({"type": "text", "text": f"\n\nPublication URL: {values['pubUrl']}"})
    elif "pubUrl" in values:  # use a placeholder for unpublished papers
        parts.append({"type": "text", "text": f"\n\nPublication URL: {URL_PLACEHOLDER} (the manuscript isn't published yet, "
                                              f"so write {URL_PLACEHOLDER} exactly where the link goes)"})
    limit = parse_limit(form.get("limit"), ToolError)
    budget = Budget({"max_cost_usd": limit, "max_model_calls": step["max_model_calls"]}, config["prices"])
    images = sum(p["type"] == "image" for p in parts) if step.get("include_images", True) else 0
    searches = step["max_web_searches"] if step.get("web_search") else 0
    requests = 2 if tool == "straightshooter" else 1  # allow one retry for missing ratings
    try:
        estimate, chars = budget.estimate_step(step, system, parts)
        estimate *= requests
        typical = budget.estimate_step(step, system, parts, typical=True)[0]
    except BudgetExceeded as e:
        raise ToolError(str(e)) from None
    if chars > config["limits"]["max_input_chars"]:
        raise ToolError(f"The pub and prompt are {chars:,} characters, over the app's limit of {config['limits']['max_input_chars']:,}. "
                        "Use a shorter version of the pub.")

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder = unique_path(out_dir / tool / f"{stamp}_{slug(paper.title)}")
    asked = str(form.get("questions_run") or "") if answering else ""
    asked = asked if asked and (out_dir / tool / asked).resolve().parent == (out_dir / tool).resolve() else ""
    job = Job(tool, step, system, parts, budget, folder, paper.title, values, paper_name, asked, clarifications)
    plan = {"estimate": estimate, "typical": typical, "limit": limit, "requests": requests,
            "model": step["model"], "provider": step["provider"], "figures": images, "searches": searches,
            "title": paper.title, "notes": paper.notes}
    return job, plan


def run(job: Job, plan: dict, keys, limits: dict, log=print, cancelled: threading.Event | None = None) -> dict:
    """Run the tool and save its response and metadata."""
    if plan["estimate"] > job.budget.max_cost:
        raise ToolError(f"The estimated cost of ${plan['estimate']:.2f} is over the ${job.budget.max_cost:.2f} stop threshold. "
                        "Raise the threshold or choose a cheaper model.")
    job.budget.cancelled = cancelled or threading.Event()
    job.budget.output_dir = job.folder
    label = job.step["label"]
    log(f"{label} is reading the pub…")

    def call():
        return call_model(job.step, job.system, job.parts, keys=keys, budget=job.budget, limits=limits, label=label, log=log)

    result = call()
    error, ratings = result.error, None
    if job.tool == "peerfinder" and not error and not result.usage.web_searches and not result.incomplete_reason:
        result.incomplete_reason = "the model didn't search the web to verify candidates"
    if job.tool == "straightshooter" and not error:
        ratings, again = parse_ratings(result.text), None
        # Retry missing ratings once. Repeating a truncated request risks the same cutoff.
        if not ratings_complete(ratings) and not result.incomplete_reason:
            log(f"{label}'s ratings came back incomplete. Asking once more…")
            again = call()
            retried = None if again.error else parse_ratings(again.text)
            if retried and (ratings_complete(retried) or not ratings):
                result, ratings = again, retried
        if not ratings:
            error = "the reply wasn't the ratings its prompt asks for"
            if result.incomplete_reason:
                error += f" (cut short: {result.incomplete_reason})"
            elif again and again.error:
                error += f", and asking again failed ({again.error})"
    if error:
        if job.budget.spent:  # retain estimated charges for failed runs
            job.folder.mkdir(parents=True, exist_ok=True)
            saved = {}
            if result.text:
                (job.folder / "response.md").write_text(result.text, encoding="utf-8")
                saved = {"file": "response.md"}
            write_json(job.folder / "run.json", {
                "tool": job.tool, "title": job.title, "paper": job.paper, **model_fields(job.step["model"], result.model),
                "error": error, **saved, **({"reply": result.text} if result.text else {}),
                "estimated_cost": round(job.budget.spent, 6), "usage": job.budget.ledger})
        raise ToolError(f"{label}: {error}" + (f". API responses are saved in {job.folder}" if responses(job.folder) else ""))
    text = score_markdown(ratings) if ratings else result.text.strip()
    questions = job.tool == "hierarcher" and asks_questions(text)

    job.folder.mkdir(parents=True, exist_ok=True)
    name = f"{job.tool.replace('_', '-')}{'-questions' if questions else ''}.md"
    (job.folder / name).write_text(text + "\n", encoding="utf-8")
    record = {"tool": job.tool, "title": job.title, "paper": job.paper, "file": name,
              **({"answers_for": job.answers_for} if job.answers_for else {}),
              **({"clarifications": job.clarifications} if job.clarifications else {}),
              **model_fields(job.step["model"], result.model),
              "inputs": job.values, "questions": questions, "incomplete": result.incomplete_reason,
              **({"ratings": {d: rating for d, (rating, _) in ratings.items()}} if ratings else {}),
              "estimated_cost": round(job.budget.spent, 6), "usage": job.budget.ledger}
    write_json(job.folder / "run.json", record)
    if job.answers_for:
        asked = job.folder.parent / job.answers_for
        if (earlier := _record(asked)).get("questions"):
            write_json(asked / "run.json", {**earlier, "answered_by": job.folder.name})
    return _shown(job.tool, job.folder, record)


def asks_questions(text: str) -> bool:
    """Identify clarification requests even when Hierarcher varies the opening phrase."""
    if text.lstrip('"“*# ').startswith(QUESTIONS_START):
        return True
    if re.search(r"^#{1,3}\s*(?:Tailoring to your audience|Suggested hierarchy)", text, re.M | re.I):
        return False
    opening = text[:600].lower()
    return "?" in text and (QUESTIONS_START.lower()[2:] in opening or len(text) < 3000)


def _record(folder: Path) -> dict:
    return read_record(folder / "run.json")


def _shown(tool: str, folder: Path, record: dict) -> dict:
    path = folder / record["file"]
    warnings = [f"The response may be incomplete ({record['incomplete']})."] if record.get("incomplete") else []
    if record.get("error"):
        warnings.append(f"This run failed: {record['error']}. The original API response is shown below.")
    return {"tool": tool, "name": folder.name, "text": path.read_text(encoding="utf-8").strip(), "questions": record.get("questions", False),
            "warnings": warnings, "title": record.get("title", ""), "spent": record.get("estimated_cost") or 0,
            "model": record.get("model", ""), "file": str(path), "paper": record.get("paper", ""), "inputs": record.get("inputs", {}),
            "answered_by": record.get("answered_by", ""), "answers_for": record.get("answers_for", ""),
            "clarifications": record.get("clarifications", "")}


def saved_runs(out_dir: Path, tool: str) -> list[dict]:
    """A tool's saved runs, newest first."""
    root = out_dir / tool
    out = []
    if tool not in FIELDS or not root.is_dir():
        return []
    for d in sorted(root.iterdir(), reverse=True):
        record = _record(d)
        if not record.get("file"):
            left = unfinished(d, record.get("error"))
            if not left:
                continue
            record = {"model": left["model"], "estimated_cost": left["spent"], **record}
            record["title"] = "Unfinished · " + (record.get("title") or d.name)
        out.append({"name": d.name, "title": record.get("title") or d.name, "paper": record.get("paper", ""),
                    "model": record.get("model", ""), "spent": record.get("estimated_cost"), "questions": record.get("questions", False),
                    "answered": bool(record.get("answered_by")),
                    "date": folder_date(d.name)})
    return out


def saved_run(out_dir: Path, tool: str, name: str) -> dict:
    root = (out_dir / tool).resolve()
    folder = (root / name).resolve()
    if tool not in FIELDS or folder.parent != root:
        raise FileNotFoundError(name)
    record = _record(folder)
    if not record.get("file"):
        left = unfinished(folder, record.get("error"))
        if not left:
            raise FileNotFoundError(name)
        return {"tool": tool, "name": name, "text": left["text"], "questions": False, "warnings": left["warnings"],
                "title": record.get("title") or "Recovered API response", "spent": record.get("estimated_cost", left["spent"]),
                "model": record.get("model") or left["model"], "file": str(folder / "responses"),
                "paper": "", "inputs": {}}
    path = folder / str(record["file"])
    if path.parent != folder or not path.is_file():
        raise FileNotFoundError(name)
    return _shown(tool, folder, record)
