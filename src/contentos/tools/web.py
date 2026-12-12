"""Web tools: Tavily search and a hardened source fetcher.

Two rules drive this module:

1. **A missing key or a timeout is a typed result, not an exception.** The agent
   loop must be able to say "search failed, ask for review" instead of dying.
2. **A URL is untrusted input.** ``fetch_source`` refuses loopback, private,
   link-local and reserved addresses, and it repeats that check after every
   redirect.  It also streams at most ``MAX_FETCH_BYTES`` so a huge response
   cannot exhaust memory.

The network calls are injectable (``post=`` and ``get=``) so tests never touch
the internet.  The public ``@tool`` wrappers always use the real functions.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from typing import Any, Callable, Iterable, Mapping, Sequence
from urllib.parse import urljoin, urlsplit

import requests
from langchain_core.tools import tool

from contentos.settings import env_str
from contentos.tools.errors import ToolError, fail, ok

TAVILY_ENDPOINT = "https://api.tavily.com/search"
DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_FETCH_BYTES = 512_000
MAX_REDIRECTS = 5
MAX_CHARACTERS = 20_000
MIN_CHARACTERS = 100

_TEXT_CONTENT_TYPES = (
    "application/json",
    "application/ld+json",
    "application/xml",
    "application/xhtml+xml",
    "application/rss+xml",
    "application/atom+xml",
)

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "metadata.google.internal",
}
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal")


class UrlBlocked(ValueError):
    """Internal signal that a URL failed the public-address policy."""

    def __init__(self, error: ToolError) -> None:
        super().__init__(error.message)
        self.error = error


# ---------------------------------------------------------------------------
# URL policy
# ---------------------------------------------------------------------------


def _parse_port(parsed: Any) -> int:
    try:
        return parsed.port or (443 if parsed.scheme.casefold() == "https" else 80)
    except ValueError as exc:
        raise UrlBlocked(
            ToolError("invalid_input", "URL has an invalid port", details={"url": parsed.geturl()})
        ) from exc


def _blocked_address(host: str, address: str) -> UrlBlocked:
    return UrlBlocked(
        ToolError(
            "blocked_address",
            f"{host!r} resolves to a non-public address; refusing to fetch it",
            details={"host": host, "address": address},
        )
    )


def resolve_public_addresses(
    host: str,
    port: int,
    *,
    resolver: Callable[..., Sequence[Any]] | None = None,
) -> list[str]:
    """Resolve ``host`` and refuse unless every answer is globally routable.

    ``is_global`` is the important predicate: it is false for loopback,
    RFC1918 private, link-local (including ``169.254.169.254``), shared,
    reserved, multicast and unspecified addresses.  IPv4-mapped IPv6 addresses
    are unwrapped first so ``::ffff:127.0.0.1`` cannot slip through.
    """
    resolve = resolver or socket.getaddrinfo
    bare_host = host.strip("[]")
    try:
        literal = ipaddress.ip_address(bare_host)
    except ValueError:
        literal = None

    if literal is not None:
        addresses = [str(literal)]
    else:
        try:
            answers = resolve(bare_host, port, type=socket.SOCK_STREAM)
        except (socket.gaierror, OSError, UnicodeError) as exc:
            raise UrlBlocked(
                ToolError(
                    "network_error",
                    f"could not resolve {host!r}",
                    retryable=True,
                    details={"host": host},
                )
            ) from exc
        addresses = []
        for answer in answers:
            sockaddr = answer[4]
            if sockaddr:
                addresses.append(str(sockaddr[0]))

    if not addresses:
        raise UrlBlocked(
            ToolError("network_error", f"could not resolve {host!r}", retryable=True)
        )

    public: list[str] = []
    for raw in addresses:
        try:
            address = ipaddress.ip_address(raw)
        except ValueError as exc:
            raise UrlBlocked(
                ToolError("invalid_input", f"resolver returned an invalid address for {host!r}")
            ) from exc
        if address.version == 6 and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        if not address.is_global:
            raise _blocked_address(host, str(address))
        public.append(str(address))
    return public


def check_public_url(
    url: str,
    *,
    resolver: Callable[..., Sequence[Any]] | None = None,
) -> str:
    """Validate one URL and return it unchanged when it is safe to request."""
    if not url or not url.strip():
        raise UrlBlocked(ToolError("invalid_input", "url must not be empty"))
    if len(url) > 2048:
        raise UrlBlocked(ToolError("invalid_input", "url is longer than 2048 characters"))

    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.casefold()
    if scheme not in {"http", "https"}:
        raise UrlBlocked(
            ToolError(
                "unsupported_scheme",
                "only http and https URLs are allowed",
                details={"scheme": scheme or "<missing>"},
            )
        )
    if parsed.username or parsed.password:
        raise UrlBlocked(
            ToolError("invalid_input", "URLs with credentials are not allowed")
        )

    host = parsed.hostname or ""
    if not host:
        raise UrlBlocked(ToolError("invalid_input", "url has no host"))
    lowered = host.casefold().rstrip(".")
    if lowered in _BLOCKED_HOSTNAMES or lowered.endswith(_BLOCKED_SUFFIXES):
        raise _blocked_address(host, "blocked hostname")

    port = _parse_port(parsed)
    if port not in {80, 443}:
        raise UrlBlocked(
            ToolError(
                "blocked_address",
                "only ports 80 and 443 are allowed",
                details={"host": host, "port": port},
            )
        )
    # A public source normally has a dotted name or is an IP literal.  A
    # bare intranet name is refused before DNS can turn it into something
    # private.
    if "." not in lowered and ":" not in lowered:
        try:
            ipaddress.ip_address(lowered)
        except ValueError as exc:
            raise UrlBlocked(
                ToolError("blocked_address", f"hostname {host!r} is not a public domain")
            ) from exc

    resolve_public_addresses(host, port, resolver=resolver)
    return url.strip()


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


class _TextExtractor(HTMLParser):
    """Small dependency-free HTML-to-text converter with a size cap."""

    _SKIP = {"script", "style", "noscript", "svg", "template"}
    _BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self, limit: int) -> None:
        super().__init__(convert_charrefs=True)
        self.limit = limit
        self.parts: list[str] = []
        self.size = 0
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth or self.size >= self.limit:
            return
        chunk = data[: self.limit - self.size]
        self.parts.append(chunk)
        self.size += len(chunk)


def extract_text(body: str, content_type: str, *, max_characters: int) -> str:
    """Return readable text, truncated to ``max_characters``."""
    lowered = content_type.casefold()
    if "html" in lowered or "<html" in body[:500].casefold():
        parser = _TextExtractor(max_characters)
        try:
            parser.feed(body)
            parser.close()
            text = "".join(parser.parts)
        except Exception:  # malformed HTML falls back to a tag strip
            text = re.sub(r"<[^>]+>", " ", body)
    else:
        text = body
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()
    return text[:max_characters]


def _decode(body: bytes, response: Any, content_type: str) -> str:
    encoding = getattr(response, "encoding", None)
    if not encoding:
        match = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
        encoding = match.group(1) if match else "utf-8"
    try:
        return body.decode(encoding, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _is_text_content_type(content_type: str) -> bool:
    lowered = content_type.casefold().split(";")[0].strip()
    if not lowered:
        return True
    return lowered.startswith("text/") or lowered in _TEXT_CONTENT_TYPES


def _http_error(status: int, *, what: str) -> ToolError:
    retryable = status in {408, 425, 429, 500, 502, 503, 504}
    return ToolError(
        "http_error",
        f"{what} returned HTTP {status}",
        retryable=retryable,
        details={"status": status},
    )


# ---------------------------------------------------------------------------
# Tavily search
# ---------------------------------------------------------------------------


def search_web(
    query: str,
    *,
    max_results: int = 5,
    api_key: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    post: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Search the web through Tavily, returning a typed result envelope."""
    clean_query = (query or "").strip()
    if not 3 <= len(clean_query) <= 500:
        return fail(ToolError("invalid_input", "query must be 3-500 characters"))
    if not 1 <= max_results <= 10:
        return fail(ToolError("invalid_input", "max_results must be between 1 and 10"))
    if timeout <= 0:
        return fail(ToolError("invalid_input", "timeout must be positive"))

    key = (api_key or env_str("TAVILY_API_KEY") or "").strip()
    if not key:
        return fail(
            ToolError(
                "missing_key",
                "TAVILY_API_KEY is not set; add it to .env to enable web search",
            )
        )

    request = post or requests.post
    body = {
        "query": clean_query,
        "max_results": max_results,
        "search_depth": "basic",
        "include_answer": True,
        "include_raw_content": False,
    }
    try:
        response = request(
            TAVILY_ENDPOINT,
            json=body,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            timeout=timeout,
        )
    except requests.Timeout:
        return fail(
            ToolError("timeout", "Tavily search timed out", retryable=True)
        )
    except requests.RequestException as exc:
        return fail(
            ToolError(
                "network_error",
                f"Tavily search failed: {type(exc).__name__}",
                retryable=True,
            )
        )

    status = int(getattr(response, "status_code", 0))
    if status != 200:
        return fail(_http_error(status, what="Tavily search"))

    try:
        payload = response.json()
    except (ValueError, TypeError):
        return fail(ToolError("invalid_output", "Tavily returned non-JSON content"))
    if not isinstance(payload, Mapping):
        return fail(ToolError("invalid_output", "Tavily returned an unexpected payload"))

    raw_results = payload.get("results")
    if not isinstance(raw_results, list):
        return fail(ToolError("invalid_output", "Tavily response has no results list"))

    results: list[dict[str, Any]] = []
    for item in raw_results[:max_results]:
        if not isinstance(item, Mapping):
            continue
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        if not url or not title:
            continue
        score = item.get("score")
        results.append(
            {
                "title": title,
                "url": url,
                "content": str(item.get("content") or "").strip(),
                "score": float(score) if isinstance(score, (int, float)) else None,
            }
        )

    if not results:
        return fail(ToolError("empty_content", "Tavily returned no usable results"))
    answer = payload.get("answer")
    return ok(
        {
            "query": clean_query,
            "results": results,
            "answer": str(answer).strip() if answer else None,
        }
    )


# ---------------------------------------------------------------------------
# Source fetch
# ---------------------------------------------------------------------------


def fetch_url(
    url: str,
    *,
    max_characters: int = 6000,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    get: Callable[..., Any] | None = None,
    resolver: Callable[..., Sequence[Any]] | None = None,
) -> dict[str, Any]:
    """Fetch one public page, following redirects only after re-checking them."""
    if not MIN_CHARACTERS <= max_characters <= MAX_CHARACTERS:
        return fail(
            ToolError(
                "invalid_input",
                f"max_characters must be between {MIN_CHARACTERS} and {MAX_CHARACTERS}",
            )
        )
    if timeout <= 0:
        return fail(ToolError("invalid_input", "timeout must be positive"))

    request = get or requests.get
    current = url
    truncated = False
    redirects = 0

    while True:
        try:
            check_public_url(current, resolver=resolver)
        except UrlBlocked as exc:
            return fail(exc.error)

        try:
            response = request(
                current,
                allow_redirects=False,
                stream=True,
                timeout=timeout,
                headers={"User-Agent": "content-os/0.1 (source fetcher)"},
            )
        except requests.Timeout:
            return fail(ToolError("timeout", "source fetch timed out", retryable=True))
        except requests.RequestException as exc:
            return fail(
                ToolError(
                    "network_error",
                    f"source fetch failed: {type(exc).__name__}",
                    retryable=True,
                )
            )

        try:
            status = int(getattr(response, "status_code", 0))
            headers = getattr(response, "headers", {}) or {}
            location = headers.get("Location") or headers.get("location")

            if status in {301, 302, 303, 307, 308}:
                redirects += 1
                if redirects > MAX_REDIRECTS:
                    return fail(
                        ToolError(
                            "too_many_redirects",
                            f"source redirected more than {MAX_REDIRECTS} times",
                        )
                    )
                if not location:
                    return fail(
                        ToolError("http_error", "redirect response has no Location header")
                    )
                current = urljoin(current, str(location))
                continue

            if status >= 400 or status < 200:
                return fail(_http_error(status, what="source fetch"))

            content_type = str(headers.get("Content-Type") or "")
            if not _is_text_content_type(content_type):
                return fail(
                    ToolError(
                        "unsupported_content_type",
                        "source is not text; only text pages are fetched",
                        details={"content_type": content_type.split(";")[0].strip()},
                    )
                )

            declared = headers.get("Content-Length")
            try:
                declared_length = int(declared) if declared is not None else None
            except (TypeError, ValueError):
                declared_length = None
            if declared_length is not None and declared_length > MAX_FETCH_BYTES:
                truncated = True

            body = bytearray()
            for chunk in _iter_chunks(response):
                if not chunk:
                    continue
                room = MAX_FETCH_BYTES - len(body)
                if len(chunk) > room:
                    body.extend(chunk[:room])
                    truncated = True
                    break
                body.extend(chunk)
                if len(body) >= MAX_FETCH_BYTES:
                    truncated = True
                    break

            if not body:
                return fail(ToolError("empty_content", "source returned an empty body"))

            text = extract_text(
                _decode(bytes(body), response, content_type),
                content_type,
                max_characters=max_characters,
            )
            if not text:
                return fail(ToolError("empty_content", "source contained no readable text"))
            if len(text) >= max_characters:
                truncated = True

            return ok(
                {
                    "requested_url": url,
                    "url": current,
                    "status": status,
                    "content_type": content_type.split(";")[0].strip(),
                    "text": text,
                    "characters": len(text),
                    "bytes_read": len(body),
                    "max_bytes": MAX_FETCH_BYTES,
                    "truncated": truncated,
                    "redirects": redirects,
                }
            )
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()


def _iter_chunks(response: Any) -> Iterable[bytes]:
    iterator = getattr(response, "iter_content", None)
    if callable(iterator):
        yield from iterator(chunk_size=8192)
        return
    content = getattr(response, "content", b"")
    if isinstance(content, bytes):
        yield content


# ---------------------------------------------------------------------------
# The two model-facing tools
# ---------------------------------------------------------------------------


@tool(parse_docstring=True)
def search_topic(query: str, max_results: int = 5) -> dict:
    """Search the public web for current evidence with Tavily.

    Use when you need recent, citable sources for a research question and the
    frozen fixtures do not already answer it.
    Do not use for private data, for a question the brief already answers, or
    as a substitute for reading a source with fetch_source.

    Args:
        query: The search question, 3-500 characters.
        max_results: How many results to ask for, 1-10.
    """
    return search_web(query, max_results=max_results)


@tool(parse_docstring=True)
def fetch_source(url: str, max_characters: int = 6000) -> dict:
    """Fetch and extract the readable text of one public web page.

    Use when a search result needs to be read before its claim can be cited.
    Do not use for private, local or metadata addresses, for binary files, or
    when the search snippet is already enough to quote.

    Args:
        url: The public http or https address to read.
        max_characters: Maximum characters returned, 100-20000.
    """
    return fetch_url(url, max_characters=max_characters)
