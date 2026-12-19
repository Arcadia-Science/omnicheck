"""Classify links and load protocols, Zenodo records, and uploaded datasets."""

import contextlib
import functools
import gzip
import hashlib
import json
import re
import ssl
import time
import urllib.error
import zipfile
import zlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit

import truststore

from .codecheck.assemble import has_secret, hide_url_passwords, sensitive_path
from .codecheck.repo import GITHUB_URL
from .paper import (Document, ImageBudget, decode_text, encode_image, format_advice, hide_token, load_paper, validate_archive,
                    zip_entry_problem)
from .protocols import IMAGE_MARKER, html_to_markdown, parse_protocol_uri, render_protocol
from .network import open_asset, origin

USER_AGENT = "omnicheck/0.1"
MAX_RESPONSE_BYTES = 50_000_000
MAX_DOWNLOAD_SECONDS = 300  # total deadline across reads
# Use the system certificate store.
TLS = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

PROTOCOL_LINK = re.compile(
    r"(?:https?://(?:www\.)?protocols\.io/(?:view|edit|private|run)/|(?:https?://(?:dx\.)?doi\.org/)?10\.17504/protocols\.io\.)"
    r"[^\s,;<>()\[\]\"']+", re.I
)
ZENODO_LINK = re.compile(
    r"(?:https?://(?:(?:sandbox\.)?zenodo\.org/(?:records?|uploads|deposit)/\d+"
    r"|(?:dx\.)?doi\.org/10\.5281/zenodo\.\d+|zenodo\.org/doi/10\.5281/zenodo\.\d+)"
    r"|\b10\.5281/zenodo\.\d+)[^\s,;<>()\[\]\"']*", re.I
)
# Recognize accessions from unsupported archives to suggest an upload.
ACCESSION = re.compile(
    r"(?:GSE|GSM|GPL|GDS|SRP|SRR|SRX|SRS|SRA|ERP|ERR|ERX|ERS|ERA|DRP|DRR|DRX|DRS|DRA|PRJNA|PRJEB|PRJDB|SAMN|SAMEA|SAMD|PXD|MTBLS"
    r"|EMPIAR-|EMD-)\d{3,}|E-[A-Z]{4}-\d+", re.I)
ARCHIVE_SITE = re.compile(r"(?:https?://)?(?:www\.)?(?:ncbi\.nlm\.nih\.gov/(?:geo|sra|bioproject|biosample|Traces)"
                          r"|ebi\.ac\.uk/(?:ena|biostudies|arrayexpress|pride|metabolights|empiar|emdb)"
                          r"|ddbj\.nig\.ac\.jp|proteomecentral\.proteomexchange\.org)", re.I)
PATH_START = re.compile(r"[/~]|\.\.?[/\\]|[A-Za-z]:[/\\]|\\\\")  # /…, ~…, ./…, C:\…, \\server
LINKISH = re.compile(r"://|^www\.|[/\\]|^~|\.(?:org|com|io|net|edu|gov)\b|^doi:", re.I)
WRAPPERS = "()[]<>{}\"'“”‘’«»`"


@dataclass
class Link:
    kind: str  # protocol, zenodo, or code
    target: str  # URL, directory, or uploaded file
    upload: bool = False


def _folder(text: str) -> Path | None:
    """Require an explicit path prefix so ordinary words cannot match local directories."""
    if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    if not PATH_START.match(text):
        return None
    try:
        path = Path(text).expanduser()
    except RuntimeError:  # unknown user in ~name
        return None
    try:
        return path if path.is_dir() else None
    except OSError:
        return None


def _unwrap(item: str) -> str:
    """Strip surrounding punctuation from a pasted link."""
    item = item.strip().strip(WRAPPERS)
    item = re.sub(r"[.,;:!?]+$", "", item)
    return item.strip(WRAPPERS)


def _as_link(clean: str, kind: str | None) -> Link | None:
    """Classify a single target. Data folders require a ZIP upload."""
    clean = re.sub(r"^doi:\s*", "", clean, flags=re.I)
    clean = re.sub(r"^git@github\.com:", "https://github.com/", clean)  # a repository's SSH clone address
    if re.match(r"(?:www\.|dx\.|sandbox\.)?(?:github\.com|protocols\.io|zenodo\.org|doi\.org)/", clean, re.I):
        clean = f"https://{clean}"
    if PROTOCOL_LINK.fullmatch(clean):
        return Link("protocol", f"https://doi.org/{clean}" if clean.startswith("10.") else clean)
    if ZENODO_LINK.fullmatch(clean):
        return Link("zenodo", f"https://doi.org/{clean}" if clean.startswith("10.") else clean)
    if re.match(r"https?://(?:www\.)?github\.com/", clean, re.I) and GITHUB_URL.search(clean):
        return Link("code", clean.removesuffix(".git").rstrip("/"))
    if kind != "zenodo" and (folder := _folder(clean)):
        return Link("code", str(folder.resolve()))
    return None


def classify_links(items: list[str], kind: str | None = None) -> tuple[list[Link], list[str]]:
    """Extract unique links and unrecognized inputs from pasted text.
    Preserve spaces in paths and report unrecognized prose once per line."""
    links, unknown, seen = [], [], set()
    for raw in items:
        words, other = [], False
        for line in (line.strip() for line in raw.splitlines()):
            if not line:
                continue
            folder = _folder(line) is not None
            if not folder and PATH_START.match(_unwrap(line)) and not re.search(r"https?://|www\.", line, re.I):
                unknown.append(_unwrap(line))  # keep the entire missing path
                other = True
                continue
            for item in [line] if folder else re.split(r"[\s,;]+", line):
                clean = _unwrap(item)
                if not clean:
                    continue
                link = _as_link(clean, kind)
                if link is None:
                    if LINKISH.search(clean) or ACCESSION.fullmatch(clean):
                        unknown.append(clean)
                        other = True
                    elif clean.lower() != "doi":  # "doi: 10.…" leaves a bare "doi"
                        words.append(item)
                    continue
                other = True
                key = (link.kind, link.target)  # branch names and local paths can be case-sensitive
                if key not in seen:
                    seen.add(key)
                    links.append(link)
        if words and not other:
            text = " ".join(raw.split())
            unknown.append(text if len(text) <= 80 else text[:77] + "…")
    return links, unknown


CHECK_INPUTS = {"protocol": "a protocols.io link", "zenodo": "a Zenodo link",
                "code": "a GitHub repository or a folder on this computer"}
ELSEWHERE = {
    "protocol": "For a protocol on another site, such as Benchling or Google Docs, download it as a PDF or Word file and "
                "upload it.",
    "zenodo": "For data on another site, such as figshare, Dryad, or Google Drive, download the files and upload them. "
              "To review several files as one dataset, upload them as a ZIP.",
    "code": "For code on another site, such as GitLab or Bitbucket, add its folder on this computer or upload a ZIP.",
}


def link_label(target: str) -> str:
    """Label private protocols by a short suffix of the share code."""
    m = re.search(r"protocols\.io/private/([^/?#\s]+)", target, re.I)
    if m:
        return f"Private protocol …{m.group(1)[-6:]}"
    return hide_token(target)


def unknown_message(item: str, kind: str | None = None) -> str:
    """Explain how to supply an unrecognized input for the selected check."""
    shown = link_label(item)
    if kind == "zenodo" and _folder(item):
        return (f"To review the folder {shown}, upload a ZIP of it. On a Mac, right-click the folder and choose Compress; "
                "on Windows, right-click it and choose Send to → Compressed (zipped) folder.")
    if ACCESSION.fullmatch(item) or ARCHIVE_SITE.match(item):
        return (f"{shown} is in a public archive (such as GEO, SRA, ENA, or ArrayExpress), which the app can't fetch. "
                "Upload a README or sample files to start the Data check. You can add the accession to the note for context.")
    if re.search(r"protocols\.io/", item, re.I):
        return (f"{shown} is a protocols.io page, not a protocol. Open the protocol and copy its link (with /view/ in it) "
                "or its DOI.")
    if re.search(r"github\.com/", item, re.I):
        if re.search(r"github\.com/[^/]+/[^/]+/blob/", item, re.I):
            return f"{shown} is a single file. Link to its repository, or upload the file."
        return (f"{shown} isn't a link to a repository. Use the repository's address (github.com/owner/repository), "
                "or a branch, tag, commit, or release in it.")
    if PATH_START.match(item):
        upload = "To add a protocol file, use Upload files." if kind == "protocol" else "To add a file, use Upload files."
        return f"There's no folder at {shown} on this computer. Check the path. {upload}"
    what = CHECK_INPUTS.get(kind, "a protocols.io, Zenodo, or GitHub link, or a folder on this computer")
    if not LINKISH.search(item):
        more = (" If the data aren't online, upload the files." if kind == "zenodo"
                else " Upload the protocol as a file instead." if kind == "protocol" else "")
        return f"“{shown}” isn't a link. Add {what}, or put this in the check's note.{more}"
    return f"{shown} isn't {what}. {ELSEWHERE.get(kind, '')}".strip()


def http_get(url: str, headers: dict | None = None, timeout: float = 60) -> tuple[int, bytes]:
    """Return status and body, including HTTP error responses."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    deadline = time.monotonic() + MAX_DOWNLOAD_SECONDS
    try:
        with open_asset(req, timeout=timeout, context=TLS) as resp:
            chunks, size = [], 0
            while chunk := resp.read(1 << 20):
                size += len(chunk)
                if size > MAX_RESPONSE_BYTES:
                    raise OSError("The linked asset exceeds the download size limit")
                if time.monotonic() > deadline:
                    raise OSError("The linked asset took too long to download")
                chunks.append(chunk)
            return resp.status, b"".join(chunks)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(100_000)


class FetchError(RuntimeError):
    """A user-facing fetch failure with an optional HTTP status."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


STATUS_WORDS = {401: "the access token was refused", 403: "access was denied", 404: "it wasn't found",
                410: "it has been deleted", 429: "the site is busy. Try again in a few minutes"}


def connection_problem(exc: OSError) -> str:
    """Describe a connection failure for display."""
    if isinstance(exc, TimeoutError) or "timed out" in str(exc):
        return "the site took too long to answer. Try again in a few minutes"
    if isinstance(exc, urllib.error.URLError):
        return (exc.reason if isinstance(exc.reason, str)  # one of the app's own checks (network.origin)
                else "couldn't connect. Check your internet connection, then try again")
    return str(exc)  # http_get's size and time limits


def http_json(url: str, what: str, headers: dict | None = None, hint: str | dict = ""):
    """Fetch JSON, retrying server errors once. Client error hints can be a string
    or a mapping from HTTP status to text, with 0 as the default."""
    try:
        status, body = http_get(url, headers)
        if status >= 500:
            time.sleep(3)
            status, body = http_get(url, headers)
    except OSError as exc:
        raise FetchError(f"{what}: {connection_problem(exc)}.") from None
    if status >= 500:
        raise FetchError(f"{what}: the site isn't working properly right now (HTTP {status}). Try again in a few minutes.",
                         status)
    if status >= 400:
        extra = hint.get(status, hint.get(0, "")) if isinstance(hint, dict) else hint
        raise FetchError(f"{what}: {STATUS_WORDS.get(status, 'the site refused the request')} (HTTP {status}).{extra}", status)
    try:
        return json.loads(body)
    except ValueError:
        raise FetchError(f"{what}: the site sent an unexpected answer. Try again in a few minutes.") from None


def _payload(data):
    return data.get("payload") if isinstance(data, dict) else None


# Protocols.io


def _resolve(url: str) -> str:
    """Resolve a DOI to its destination URL."""
    try:
        with open_asset(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=60, context=TLS) as resp:
            return resp.geturl()
    except urllib.error.HTTPError as exc:  # the final URL is available even if access is denied
        return exc.geturl()
    except OSError as exc:
        raise FetchError(f"Couldn't look up the DOI {url}: {connection_problem(exc)}.") from None


PROTOCOLS_IO_TOKEN_MISSING = ("protocols.io needs an access token, even for public protocols. Get a free one at "
                              "https://www.protocols.io/developers and add it under Settings → API keys")


def fetch_protocol(url: str, token: str | None, limits: dict, log=print, images: bool = True) -> Document:
    """Fetch a protocol and optionally its images."""
    if not token:
        raise ValueError(PROTOCOLS_IO_TOKEN_MISSING)
    url = "https://" + url[7:] if url.startswith("http://") else url
    resolved = _resolve(url) if "doi.org/" in url else url
    if origin(resolved)[1] not in {"protocols.io", "www.protocols.io"}:
        raise ValueError(f"The DOI {url} doesn't lead to a protocol on protocols.io. Check the DOI, or add the protocol's "
                         "protocols.io link instead.")
    uri = parse_protocol_uri(resolved)
    private = "/private/" in resolved
    if not re.fullmatch(r"[A-Za-z0-9_-]+(?:/v\d+)?", uri):
        raise ValueError(f"Couldn't find a protocol in the link {link_label(url)}. Copy the link from the protocol's "
                         "page on protocols.io.")
    headers = {"Authorization": f"Bearer {token}"}
    hint = {
        401: " Check the protocols.io token under Settings → API keys. Copy it again from https://www.protocols.io/developers.",
        0: (" Check that the share link still opens the protocol, and that the token is from an account that can see it."
            if private else " Check that the link opens the protocol on protocols.io. If the protocol is private or not "
            "yet published, the token must be from an account that can see it."),
    }
    api = f"https://www.protocols.io/api/v4/protocols/{quote(uri, safe='/')}"
    label = link_label(resolved) if private else f"protocols.io protocol {uri}"
    protocol = _payload(http_json(f"{api}?content_format=json", label, headers, hint))
    steps = _payload(http_json(f"{api}/steps?content_format=json", f"{label} steps", headers, hint))
    if not isinstance(protocol, dict) or not isinstance(steps, list):
        raise FetchError(f"protocols.io sent no protocol for {label}.{hint[0]}")

    if "/private/" in resolved:
        # The service may return another URL containing the same share identifier.
        protocol = {**protocol, "url": ""}
    return _protocol_document(protocol, steps, limits, log, label, images=images)


def _protocol_document(protocol: dict, steps: list, limits: dict, log, name: str, *, images: bool = True,
                       uploaded: bool = False) -> Document:
    """Convert a protocols.io response to model input. Never fetch image URLs from uploads."""
    r = render_protocol(protocol, steps)
    for field in ("title", "markdown", "plain_text"):
        r[field] = hide_token(r[field])
    r["warnings"] = [hide_token(warning) for warning in r["warnings"]]
    budget = ImageBudget(limits["max_images"], limits["max_image_bytes_total"])
    # Give authors a summary and reviewers the detailed conversion notes.
    technical = [w for w in r["warnings"] if re.match(r"Unhandled|Unknown unit|Table has merged", w)]
    notes = (["Some of the protocol's formatting, units, or elements couldn't be converted exactly, so the reviewer may "
              "see them a little differently than protocols.io shows them."] if technical else [])
    notes += [w for w in r["warnings"] if w not in technical]
    downloaded, not_fetched = {}, 0
    for img in r["images"]:
        if img["is_video"] or not img["url"].startswith("http"):
            continue  # keep the video marker in the text
        if uploaded or not images:
            not_fetched += 1
            continue
        if budget.count >= budget.max_images:
            notes.append(f"Image {img['n']}: skipped, over the {budget.max_images}-image limit")
            continue
        try:
            status, data = http_get(img["url"])
            if status >= 400:
                raise OSError(f"HTTP {status}")
        except OSError:
            notes.append(f"Image {img['n']}: download failed")
            continue
        try:
            media_type, b64 = encode_image(data, Path(img["url"].split("?")[0]).suffix or ".png")
        except Exception as exc:
            notes.append(f"Image {img['n']}: unreadable ({type(exc).__name__})")
            continue
        skipped = budget.admit(len(b64))
        if skipped:
            notes.append(f"Image {img['n']}: skipped, {skipped}")
            continue
        downloaded[img["n"]] = {"type": "image", "media_type": media_type, "data": b64}
    if uploaded and not_fetched:
        notes.append(f"{not_fetched} image(s) not downloaded: in an uploaded file, the app doesn't contact the servers "
                     "they're on. The reviewer sees their captions. To include them, add the protocol's protocols.io link instead.")

    # The prompt instructs reviewers to skip missing images.
    parts = [{"type": "text", "text": "--- PROTOCOL START ---\n\n"}]
    for k, seg in enumerate(IMAGE_MARKER.split(r["markdown"])):
        if k % 2 == 0:
            if seg.strip():
                parts.append({"type": "text", "text": seg})
        elif int(seg) in downloaded:
            parts.append(downloaded[int(seg)])
    parts.append({"type": "text", "text": "\n\n--- PROTOCOL END ---"})
    if r["warnings"]:  # distinguish conversion gaps from missing source material
        parts.append({"type": "text", "text": "\n\n--- CONVERSION NOTES ---\n" + "\n".join(f"- {w}" for w in r["warnings"])})
    if notes:
        log(f"  Protocol {name}: " + "; ".join(notes))
    # Deduplicate aliases by ID, version, and content. Ignore volatile fields such as view counts.
    identity = ("protocols.io", str(protocol.get("id") or protocol.get("uri") or name),
                str(protocol.get("version") or ""), hashlib.sha256(r["plain_text"].encode()).hexdigest())
    return Document(title=r["title"] or name, parts=parts, plain_text=r["plain_text"], notes=notes, identity=identity)


# Shared by Zenodo deposits and uploaded data

README = re.compile(r"^(read[\s_-]?me)(\.(md|markdown|txt|rst))?$", re.I)
MAX_README_BYTES = 500_000
MAX_README_CHARS = 30_000


def _natural_key(name: str) -> list:
    """file2 before file10."""
    return [int(t) if t.isdecimal() else t.lower() for t in re.split(r"(\d+)", name)]


def _type_summary(names: list[str]) -> str:
    """Count files by extension, most common first."""
    counts: dict[str, int] = {}
    for name in names:
        ext = re.search(r"\.([^./]+)$", name)
        key = ext.group(1).lower() if ext else "(no extension)"
        counts[key] = counts.get(key, 0) + 1
    return ", ".join(f"{k}: {n}" for k, n in sorted(counts.items(), key=lambda kv: -kv[1]))


def _readme_block(name: str, data: bytes, notes: list[str]) -> str:
    text = decode_text(data, name, notes)
    if len(text) > MAX_README_CHARS:
        text = text[:MAX_README_CHARS] + f"\n\n[Truncated: the first {MAX_README_CHARS:,} characters are shown.]"
    return f"## File contents: {name}\n\n{text.strip()}"


# Zenodo

def _txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):
        return v.get("en") or v.get("title") or v.get("name") or v.get("id") or next(
            (x for x in v.values() if isinstance(x, str)), "")
    return str(v)


def _metadata_value(v) -> str:
    return str(v or "").strip() or "not set"


def _size(n) -> str:
    try:
        b = float(n)
    except (TypeError, ValueError):
        return "size unknown"
    if b == 0:
        return "0 B (empty file)"
    units, i = ["B", "KB", "MB", "GB", "TB"], 0
    while b >= 1000 and i < len(units) - 1:
        b /= 1000
        i += 1
    if i == 0:
        return f"{int(b)} B"
    precision = 2 if b < 10 else 1
    return f"{b:.{precision}f} {units[i]}"


def _zenodo_metadata(rec: dict, md: dict, title: str) -> list[str]:
    """Mark missing metadata explicitly for the reviewer."""
    creators = []
    for c in md.get("creators") or []:
        if c.get("person_or_org"):
            p = c["person_or_org"]
            name = p.get("name") or " ".join(x for x in (p.get("given_name"), p.get("family_name")) if x)
            orcid = next((i.get("identifier") for i in p.get("identifiers") or [] if i.get("scheme") == "orcid"), "")
            affs = "; ".join(a.get("name") for a in c.get("affiliations") or [] if a.get("name"))
            creators.append((name, affs, orcid, _txt(c.get("role")) if c.get("role") else ""))
        else:
            creators.append((c.get("name"), c.get("affiliation") or "", c.get("orcid") or "", c.get("type") or ""))
    contributors = [c.get("person_or_org", {}).get("name") if c.get("person_or_org") else c.get("name")
                    for c in md.get("contributors") or []]
    contributors = [c for c in contributors if c]

    lic = md.get("license")
    if lic:
        license_ = lic if isinstance(lic, str) else (lic.get("id") or _txt(lic.get("title")))
    else:
        license_ = ", ".join(r.get("id") or _txt(r.get("title")) for r in md.get("rights") or [])
    access = md.get("access_right") or ""
    if not access and rec.get("access"):
        access = f"record {rec['access'].get('record', '?')}, files {rec['access'].get('files', '?')}"
    if md.get("embargo_date"):
        access += f" (embargoed until {md['embargo_date']})"
    rt = md.get("resource_type")
    resource_type = (_txt(rt.get("title")) or rt.get("type") or rt.get("id") or "") if rt else md.get("upload_type", "")
    keywords = md.get("keywords") or [s.get("subject") or _txt(s) for s in md.get("subjects") or []]
    keywords = [k for k in keywords if k]

    def related(r) -> str:
        rel = r.get("relation") or (r.get("relation_type") or {}).get("id") or _txt((r.get("relation_type") or {}).get("title")) or "related"
        scheme = f" ({r['scheme']})" if r.get("scheme") else ""
        rtype = r.get("resource_type")
        rtype = f", {_txt(rtype.get('title')) or rtype.get('id') or rtype}" if isinstance(rtype, dict) else (f", {rtype}" if rtype else "")
        return f"{rel}: {r.get('identifier')}{scheme}{rtype}"

    relateds = [related(r) for r in md.get("related_identifiers") or []]
    funding = [g.get("title") or g.get("code") or g.get("id") for g in md.get("grants") or []]
    for f in md.get("funding") or []:
        funding.append(": ".join(x for x in (_txt((f.get("funder") or {}).get("name")),
                                             _txt((f.get("award") or {}).get("title")) or (f.get("award") or {}).get("number")) if x))
    funding = [f for f in funding if f]
    communities = [c.get("identifier") or c.get("id") for c in md.get("communities") or [] if c.get("identifier") or c.get("id")]
    meta_lines = [f"- Title: {title}", f"- Resource type: {_metadata_value(resource_type)}",
                  "- Creators:" if creators else "- Creators: not set"]
    for name, affs, orcid, role in creators:
        meta_lines.append(
            f"  - {name or '(no name)'}{f' — {affs}' if affs else ' — affiliation not set'}"
            f"{f'; ORCID {orcid}' if orcid else ''}{f' ({role})' if role else ''}")
    if contributors:
        meta_lines.append(f"- Contributors: {'; '.join(contributors)}")
    meta_lines += [
        f"- Publication date: {_metadata_value(md.get('publication_date'))}",
        f"- Version: {_metadata_value(md.get('version'))}",
        f"- License: {_metadata_value(license_)}",
        f"- Access: {_metadata_value(access)}",
        f"- Keywords: {'; '.join(keywords) if keywords else 'not set'}",
        "- Related identifiers:" if relateds else "- Related identifiers: not set",
        *[f"  - {r}" for r in relateds],
        f"- Funding: {'; '.join(funding) if funding else 'not set'}",
    ]
    if communities:
        meta_lines.append(f"- Communities: {', '.join(communities)}")
    if md.get("language"):
        meta_lines.append(f"- Language: {md['language']}")
    return meta_lines


def fetch_zenodo(url: str, log=print, api_token: str | None = None) -> Document:
    """Load a public record or an authorized draft and its file list."""
    m = re.search(r"zenodo\.org/(?:records?|uploads|deposit)/(\d+)", url) or re.search(r"10\.5281/zenodo\.(\d+)", url)
    if not m:
        raise ValueError(f"Couldn't find a Zenodo record number in {hide_token(url)}. Copy the link from the record's page.")
    record_id = m.group(1)
    tm = re.search(r"[?&]token=([^&#\s]+)", url)
    token = tm.group(1) if tm else None
    host = "https://sandbox.zenodo.org" if urlsplit(url).hostname == "sandbox.zenodo.org" else "https://zenodo.org"
    is_draft = bool(re.search(r"[?&]preview=1", url) or re.search(r"/(uploads|deposit)/", url))
    q = f"?token={quote(token, safe='')}" if token else ""
    # Restrict the account token to the production Zenodo host.
    headers = {"Authorization": f"Bearer {api_token}"} if is_draft and not token and api_token else {}
    if is_draft and not token and host != "https://zenodo.org":
        raise ValueError("This is an unpublished Zenodo Sandbox draft. In Zenodo, choose Share → Get a link "
                         "and use that link instead.")
    if is_draft and not token and not headers:
        raise ValueError("This is an unpublished Zenodo draft, which only its owner can see. Add a Zenodo token "
                         "under Settings → API keys, or in Zenodo choose Share → Get a link "
                         "and use that link instead.")
    api = f"{host}/api/records/{record_id}{'/draft' if is_draft else ''}"
    owner_hint = (" Check that the Zenodo token under Settings → API keys is from the account that owns this draft, "
                  "and that it has the deposit:write scope.")
    hint = (owner_hint if headers else " The share link may have expired or been revoked, or the record may have been "
            "published or deleted since the link was made." if token else " Check the link.")
    try:
        rec = http_json(f"{api}{q}", f"Zenodo record {record_id}", headers, hint)
    except FetchError as exc:
        # Reserved DOIs can return 404 until publication. Try the draft with owner credentials.
        if is_draft or token or exc.status not in (403, 404) or host != "https://zenodo.org":
            raise
        if not api_token:
            raise FetchError(f"Zenodo record {record_id} wasn't found (HTTP {exc.status}). If it's a DOI you reserved for a "
                             "draft you haven't published yet, add a Zenodo token under Settings → API keys, or in Zenodo "
                             "choose Share → Get a link and add that link instead.", exc.status) from None
        log(f"  Zenodo record {record_id} isn't published. Trying it as your unpublished draft.")
        is_draft, headers, hint = True, {"Authorization": f"Bearer {api_token}"}, owner_hint
        api = f"{host}/api/records/{record_id}/draft"
        rec = http_json(api, f"Zenodo record {record_id}", headers,
                        {404: " It isn't published, and it isn't a draft of the account whose Zenodo token is under "
                              "Settings → API keys. Check the DOI.", 0: owner_hint})
    if not isinstance(rec, dict):
        raise FetchError(f"Zenodo record {record_id}: the site sent an unexpected answer. Try again in a few minutes.")
    if str(rec.get("id") or record_id) != record_id:  # a concept DOI resolves to the latest version
        record_id = str(rec["id"])
        api = f"{host}/api/records/{record_id}{'/draft' if is_draft else ''}"
    files_body = http_json(f"{api}/files{q}", f"Zenodo file list for {record_id}", headers, hint)

    md = rec.get("metadata") or {}
    title = _txt(md.get("title")) or "(no title)"
    doi = rec.get("doi") or md.get("doi") or ((rec.get("pids") or {}).get("doi") or {}).get("identifier") or ""
    concept_doi = rec.get("conceptdoi") or ((((rec.get("parent") or {}).get("pids") or {}).get("doi") or {}).get("identifier")) or ""
    version = ((md.get("relations") or {}).get("version") or [{}])[0]

    notes_text = html_to_markdown(md["notes"]) if md.get("notes") else "\n\n".join(
        html_to_markdown(d.get("description")) for d in md.get("additional_descriptions") or [] if isinstance(d, dict))
    references = [r if isinstance(r, str) else r.get("reference") for r in md.get("references") or []]
    references = [r for r in references if r]

    meta_lines = _zenodo_metadata(rec, md, title)

    if isinstance(files_body, dict) and isinstance(files_body.get("entries"), list):
        entries = files_body["entries"]
    elif isinstance(files_body, list):
        entries = files_body
    else:
        entries = rec.get("files") if isinstance(rec.get("files"), list) else []
    files_enabled = not (isinstance(files_body, dict) and files_body.get("enabled") is False)
    files = []
    for e in entries:
        meta = e.get("metadata") or {}
        links = e.get("links") or {}
        files.append({
            "key": e.get("key") or e.get("filename") or "(unnamed)",
            "size": e.get("size", e.get("filesize")),
            "mimetype": e.get("mimetype") or e.get("mime_type") or "",
            "dims": f"{meta['width']} × {meta['height']} px" if meta.get("width") and meta.get("height") else "",
            "status": e.get("status") or "",
            "url": links.get("content") or links.get("download") or links.get("self") or "",
        })
    files.sort(key=lambda f: _natural_key(f["key"]))
    total = sum(float(f["size"] or 0) for f in files)
    file_lines = []
    for f in files:
        bits = [_size(f["size"]), f["mimetype"], f["dims"],
                f"upload {f['status']}" if f["status"] and f["status"] != "completed" else ""]
        file_lines.append(f"- {f['key']} — {', '.join(b for b in bits if b)}")
    warnings = ["Some files are not fully uploaded."] if any(f["status"] and f["status"] != "completed" for f in files) else []

    if not files_enabled:
        files_line = "Files: none (this is a metadata-only record)."
    elif files:
        files_line = f"{len(files)} file{'' if len(files) == 1 else 's'}, {_size(total)} total ({_type_summary([f['key'] for f in files])})."
    else:
        files_line = "No files uploaded."

    page = f"{host}/records/{record_id}"
    parts_md = [
        f"# Dataset: {title}", "",
        f"Record: {page} ({'unpublished draft' if is_draft else 'published record'})",
        f"DOI: {doi}{' (reserved; becomes active when the record is published)' if is_draft else ''}" if doi else "DOI: not set",
        *([f"Concept DOI (all versions; resolves to the latest): {concept_doi}"] if concept_doi else []),
        *([f"Zenodo version: {version['index'] + 1}" + (" (unpublished draft)" if is_draft else " (the latest)"
                                                         if version.get("is_last") else " (a newer version exists)")]
          if isinstance(version.get("index"), int) else []),
        "", "## Metadata", "", *meta_lines, "", "## Description", "", html_to_markdown(md.get("description")) or "not set",
    ]
    if notes_text:
        parts_md.append("\n## Additional notes\n\n" + notes_text)
    if references:
        parts_md.append("\n## References\n\n" + "\n".join(f"- {r}" for r in references))
    parts_md += ["", "## Files", "", files_line, "", *file_lines]
    markdown = re.sub(r"\n{3,}", "\n\n", "\n".join(parts_md))

    # Include up to three small text READMEs.
    readme_blocks = []
    readmes = [f for f in files if README.match(f["key"].split("/")[-1]) and 0 < float(f["size"] or 0) <= MAX_README_BYTES
               and f["url"]][:3]
    for f in readmes:
        try:
            # Validate file URLs from metadata before attaching credentials.
            if origin(f["url"]) != origin(host):
                raise OSError("The README link points outside the Zenodo origin")
            readme_url = f["url"]
            if token:
                separator = "&" if "?" in readme_url else "?"
                readme_url += f"{separator}token={quote(token, safe='')}"
            status, body = http_get(readme_url, headers)
            if status >= 400:
                raise OSError(f"HTTP {status}")
        except OSError:
            warnings.append(f"{f['key']}: couldn't be downloaded")
            readme_blocks.append(f"## File contents: {f['key']}\n\n(The file exists but couldn't be downloaded for this review.)")
            continue
        readme_blocks.append(_readme_block(f["key"], body, warnings))

    plain = "\n\n".join([markdown, *readme_blocks]) + "\n"
    if warnings:
        log(f"  Zenodo {record_id}: " + "; ".join(warnings))
    parts = [
        {"type": "text", "text": "--- DATASET START ---\n\n"},
        {"type": "text", "text": plain},
        {"type": "text", "text": "\n--- DATASET END ---"},
    ]
    identity = ("zenodo", host, record_id, "draft" if is_draft else "published")
    return Document(title=title, parts=parts, plain_text=plain, notes=warnings, identity=identity)


# Uploaded files

PROTOCOL_FILES = {".pdf", ".docx", ".md", ".markdown", ".txt", ".json"}
# Preview selected text formats only. Even short read or variant excerpts can identify individuals.
TEXT_FILES = {".csv", ".tsv", ".tab", ".txt", ".json", ".md", ".yaml", ".yml", ".xml",
              ".fasta", ".fa", ".fna", ".faa", ".ffn", ".bed", ".gff", ".gff3", ".gtf"}
MAX_PREVIEWS = 10
PREVIEW_CHARS = 2000
MAX_LISTED_FILES = 2000  # the summary counts all files
NOTHING_READABLE = ("Nothing in this dataset can be previewed, so the reviewer sees only its file names and sizes. "
                    "Add a README (README.md or README.txt) that describes the files, or a small CSV or TSV sample.")


def _upload_identity(path: Path) -> tuple[str, ...]:
    """Deduplicate uploads by file content."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return ("upload", digest.hexdigest())


def load_upload(kind: str, path: Path, limits: dict, log=print) -> Document:
    return load_protocol_file(path, limits, log) if kind == "protocol" else load_data_file(path, log)


def load_protocol_file(path: Path, limits: dict, log=print) -> Document:
    """Load a protocols.io JSON export or a protocol document."""
    suffix = path.suffix.lower()
    if suffix not in PROTOCOL_FILES:
        raise ValueError(f"{path.name}: " + format_advice(path.name, "a PDF, Word (.docx), Markdown, text, or protocols.io JSON file"))
    if suffix == ".json":
        if path.stat().st_size > 16 * 1024**2:
            raise ValueError("Protocol JSON exceeds the 16 MB limit.")
        try:
            data = json.loads(path.read_bytes())
        except ValueError:
            raise ValueError(f"{path.name} isn't valid JSON.") from None
        body = (data.get("payload") or data.get("protocol") or data) if isinstance(data, dict) else None
        steps = body.get("steps") if isinstance(body, dict) else None
        if not isinstance(steps, list) or not steps:
            raise ValueError(f"{path.name} isn't a protocols.io protocol with steps. "
                             "Upload the protocol as a PDF, Word, or text file instead.")
        return _protocol_document(body, steps, limits, log, path.name, uploaded=True)
    doc = load_paper(path, [], limits, alone=True)
    note = (f"- The author uploaded this protocol as a file ({path.name}). It wasn't exported from protocols.io, "
            "so its headings, step numbers, and formatting are the author's own.")
    parts = [{"type": "text", "text": "--- PROTOCOL START ---\n\n"}, *doc.parts,
             {"type": "text", "text": "\n\n--- PROTOCOL END ---"}, {"type": "text", "text": f"\n\n--- UPLOAD NOTES ---\n{note}"}]
    return Document(title=doc.title, parts=parts, plain_text=doc.plain_text, notes=doc.notes, identity=_upload_identity(path))


def _dataset_entries(path: Path, stack: contextlib.ExitStack) -> list[tuple[str, int, object]]:
    """Return (name, size, opener) for each uploaded file or ZIP entry."""
    if path.suffix.lower() != ".zip":
        return [(path.name, path.stat().st_size, functools.partial(open, path, "rb"))]
    try:
        validate_archive(path)
        archive = stack.enter_context(zipfile.ZipFile(path))
    except zipfile.BadZipFile:
        raise ValueError(f"Couldn't read {path.name}. Is it a valid ZIP file?") from None
    return [(i.filename, i.file_size, functools.partial(archive.open, i))
            for i in archive.infolist() if not i.is_dir() and "__MACOSX" not in i.filename]


def _previewable(name: str) -> tuple[bool, bool]:
    """Return whether a file supports text previews and whether it is gzipped."""
    base = name.lower()
    gz = base.endswith(".gz")
    return Path(base.removesuffix(".gz")).suffix in TEXT_FILES, gz


def load_data_file(path: Path, log=print) -> Document:
    """Build a dataset review from the file list, READMEs, and bounded text previews."""
    notes: list[str] = []
    with contextlib.ExitStack() as stack:
        files = _dataset_entries(path, stack)
        files.sort(key=lambda f: _natural_key(f[0]))
        total = sum(size for _, size, _ in files)
        summary = f"{len(files)} file{'' if len(files) == 1 else 's'}, {_size(total)} total ({_type_summary([f[0] for f in files])})."
        listed = [f"- {name} — {_size(size)}" for name, size, _ in files[:MAX_LISTED_FILES]]
        if len(files) > MAX_LISTED_FILES:
            listed.append(f"- … and {len(files) - MAX_LISTED_FILES:,} more files")
        lines = [f"# Dataset: {path.stem}", "", f"Uploaded file: {path.name}", "", "## Files", "",
                 summary if files else "No files.", "", *listed]
        blocks, previews, readable = [], 0, False
        for name, size, opener in files:
            base = name.split("/")[-1]
            readme = README.match(base) and 0 < size <= MAX_README_BYTES
            text_file, gz = _previewable(base)
            preview = not readme and text_file and size and previews < MAX_PREVIEWS
            if not (readme or preview):
                continue
            if sensitive_path(PurePosixPath(name)):
                blocks.append(f"## File preview: {name}\n\n[Withheld: looks like a credential file]")
                continue
            limit = MAX_README_BYTES if readme else PREVIEW_CHARS * 4
            try:
                with opener() as f:
                    data = gzip.GzipFile(fileobj=f).read(limit) if gz else f.read(limit)  # limit decompressed bytes
            except (EOFError, zlib.error, gzip.BadGzipFile) as exc:
                notes.append(f"Couldn't read {name}: it isn't a readable gzip file ({type(exc).__name__}).")
                continue
            except (NotImplementedError, RuntimeError, zipfile.BadZipFile, OSError) as exc:
                notes.append(f"Couldn't read {name} in {path.name}: {zip_entry_problem(exc)}.")
                continue
            if has_secret(data.decode("utf-8", "replace")):
                blocks.append(f"## File preview: {name}\n\n[Withheld: contains what looks like a key or token]")
                continue
            data = hide_url_passwords(data.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")
            readable = True
            if readme:
                blocks.append(_readme_block(name, data, notes))
                continue
            previews += 1
            cut = len(data) >= limit or (not gz and size > len(data))
            text = decode_text(data, name, notes, partial=cut)[:PREVIEW_CHARS]
            more = f"\n\n[The first {PREVIEW_CHARS:,} characters are shown.]" if cut or len(text) == PREVIEW_CHARS else ""
            blocks.append(f"## File preview: {name}\n\n{text.strip()}{more}")
    if files and not readable:
        notes.append(NOTHING_READABLE)
    plain = "\n\n".join([re.sub(r"\n{3,}", "\n\n", "\n".join(lines)), *blocks]) + "\n"
    note = ("- The author uploaded these files for review. They weren't fetched from Zenodo, so there's no record, DOI, "
            "description, or metadata yet, and the heading shows the upload's file name, not a title. Mark every point under "
            "Description and metadata ⬜ (including the title), and review the files and their documentation.\n"
            "- A \"File preview\" section shows only the start of a text file. You can't see the rest of it, or inside any other file.")
    parts = [{"type": "text", "text": "--- DATASET START ---\n\n"}, {"type": "text", "text": plain},
             {"type": "text", "text": "\n--- DATASET END ---"}, {"type": "text", "text": f"\n\n--- UPLOAD NOTES ---\n{note}"}]
    return Document(title=path.stem, parts=parts, plain_text=plain, notes=notes, identity=_upload_identity(path))
