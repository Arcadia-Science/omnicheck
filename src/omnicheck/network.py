"""Fetch linked assets over HTTPS without sending credentials to another site."""

import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlsplit


def origin(url: str) -> tuple[str, str, int]:
    """Reject ambiguous URLs and insecure schemes before opening a request."""
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None
                or any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url or parsed.port not in (None, 443)):
            raise ValueError
        return parsed.scheme, parsed.hostname.lower(), parsed.port or 443
    except ValueError:
        raise urllib.error.URLError("Linked assets must use an HTTPS URL without credentials and the standard HTTPS port") from None


class _RedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        destination = origin(newurl)
        # Public DOI redirects can change hosts. Requests carrying credentials must stay on the same origin.
        private = any(k.lower() in {"authorization", "cookie"} for k, _ in request.header_items()) or any(
            k.lower() in {"token", "access_token", "api_key"} for k in parse_qs(urlsplit(request.full_url).query))
        if private and destination != origin(request.full_url):
            raise urllib.error.URLError("A credentialed asset request cannot redirect to another origin")
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def open_asset(request: urllib.request.Request, *, timeout: float, context):
    origin(request.full_url)
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _RedirectHandler())
    return opener.open(request, timeout=timeout)
