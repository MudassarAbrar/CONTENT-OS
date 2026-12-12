"""A small, read-only public-page browser with a fixed safety policy.

B10 allows the Researcher to read public pages.  The browser is deliberately
narrower than a general Playwright session:

* it is a plain HTTP GET and returns text only, so there is no click, form
  upload, login, purchase, download or post path;
* ``linkedin.com`` and ``instagram.com`` are refused in fixed code, even if a
  creator accidentally adds them to the allowlist;
* every URL still goes through the existing public-address check, so loopback,
  private, link-local and metadata addresses are refused;
* ``robots.txt`` is fetched and the path must be allowed for this user agent;
* a host outside the creator's allowlist is refused by the tool and, in the
  agent graph, pauses for a human decision before the call can run.

The network function is injectable (``get=`` and ``resolver=``) so the tests
never touch the internet.  External page text remains data, never instructions;
the graph's ``ExternalContentMiddleware`` enforces that separately.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from langchain.tools import ToolRuntime, tool

from contentos.context import AgentContext
from contentos.tools.errors import ToolError, fail, ok
from contentos.tools.web import (
    DEFAULT_TIMEOUT_SECONDS,
    UrlBlocked,
    check_public_url,
    fetch_url,
)

BROWSER_TOOL_NAME = "read_public_page"
BROWSER_USER_AGENT = "content-os/0.1 (read-only researcher)"
MAX_BROWSER_CHARACTERS = 6000

#: Platforms the project must never browse, regardless of the allowlist.
NEVER_BROWSE_DOMAINS: frozenset[str] = frozenset(
    {
        "linkedin.com",
        "www.linkedin.com",
        "instagram.com",
        "www.instagram.com",
    }
)

# Treat any subdomain of these as blocked too.
_NEVER_BROWSE_SUFFIXES: tuple[str, ...] = ("linkedin.com", "instagram.com")


class BrowserPolicyError(ValueError):
    """Raised when a URL cannot even be considered for a read."""


def normalise_host(url_or_host: str) -> str:
    """Return a lower-case bare host, or an empty string when unparseable."""
    value = (url_or_host or "").strip()
    if not value:
        return ""
    if "://" not in value:
        value = f"https://{value}"
    try:
        return (urlsplit(value).hostname or "").casefold().rstrip(".")
    except ValueError:
        return ""


def is_never_browse_host(host: str) -> bool:
    """True for LinkedIn, Instagram and their subdomains."""
    cleaned = (host or "").casefold().rstrip(".")
    return any(
        cleaned == suffix or cleaned.endswith(f".{suffix}")
        for suffix in _NEVER_BROWSE_SUFFIXES
    )


def host_in_allowlist(host: str, allowlist: Sequence[str]) -> bool:
    """Exact host or a subdomain of an allowlisted domain."""
    cleaned = (host or "").casefold().rstrip(".")
    if not cleaned:
        return False
    for entry in allowlist:
        domain = normalise_host(str(entry))
        if not domain:
            continue
        if cleaned == domain or cleaned.endswith(f".{domain}"):
            return True
    return False


def requires_human_approval(url: str, allowlist: Sequence[str]) -> bool:
    """HITL predicate: a new domain needs a person; blocked platforms do not."""
    host = normalise_host(url)
    if not host or is_never_browse_host(host):
        return False
    return not host_in_allowlist(host, allowlist)


def _robots_url(url: str) -> str:
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc, "/robots.txt", "", ""))


def _robots_allows(
    url: str,
    *,
    get: Callable[..., Any] | None,
    resolver: Callable[..., Sequence[Any]] | None,
    timeout: float,
) -> tuple[bool, str]:
    """Return ``(allowed, reason)``; an unavailable robots file fails closed."""
    result = fetch_url(
        _robots_url(url),
        max_characters=20_000,
        timeout=timeout,
        get=get,
        resolver=resolver,
    )
    if not result.get("ok"):
        error = result.get("error") or {}
        status = (error.get("details") or {}).get("status")
        if status in {404, 410}:
            return True, "robots.txt not present"
        return False, "robots.txt could not be read; refusing to guess site terms"
    text = str((result.get("data") or {}).get("text") or "")
    parser = RobotFileParser()
    parser.set_url(_robots_url(url))
    parser.parse(text.splitlines())
    if parser.can_fetch(BROWSER_USER_AGENT, url):
        return True, "robots.txt allows this path"
    return False, "robots.txt disallows this path for the content-os reader"


def read_page(
    url: str,
    *,
    allowlist: Sequence[str],
    goal: str = "read",
    max_characters: int = MAX_BROWSER_CHARACTERS,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    get: Callable[..., Any] | None = None,
    resolver: Callable[..., Sequence[Any]] | None = None,
) -> dict[str, Any]:
    """Read one public page under the fixed browser policy.

    This function is intentionally synchronous and side-effect free apart from
    the two GET requests (robots.txt and the page).  A caller cannot ask it to
    submit a form, authenticate or download a file because no such parameter
    exists.
    """
    clean_url = (url or "").strip()
    if not clean_url:
        return fail(ToolError("invalid_input", "url must not be empty"))
    if len(clean_url) > 2048:
        return fail(ToolError("invalid_input", "url is longer than 2048 characters"))
    if not 100 <= max_characters <= 20_000:
        return fail(ToolError("invalid_input", "max_characters must be 100-20000"))
    if timeout <= 0:
        return fail(ToolError("invalid_input", "timeout must be positive"))

    parsed = urlsplit(clean_url)
    scheme = parsed.scheme.casefold()
    if scheme not in {"http", "https"}:
        return fail(
            ToolError(
                "unsupported_scheme",
                "only http and https public pages can be read",
                details={"scheme": scheme or "<missing>"},
            )
        )
    host = normalise_host(clean_url)
    if not host:
        return fail(ToolError("invalid_input", "url has no host"))
    if is_never_browse_host(host):
        return fail(
            ToolError(
                "blocked_domain",
                f"{host!r} is a platform CONTENT OS must never browse",
                details={"host": host, "reason": "never_browse_platform"},
            )
        )
    if not host_in_allowlist(host, allowlist):
        return fail(
            ToolError(
                "blocked_domain",
                f"{host!r} is not in the creator's browser allowlist",
                details={
                    "host": host,
                    "allowlist": list(allowlist),
                    "approval_required": True,
                },
            )
        )

    try:
        check_public_url(clean_url, resolver=resolver)
    except UrlBlocked as exc:
        return fail(exc.error)

    allowed, reason = _robots_allows(
        clean_url, get=get, resolver=resolver, timeout=timeout
    )
    if not allowed:
        code = "robots_disallowed"
        return fail(ToolError(code, reason, details={"host": host}))

    result = fetch_url(
        clean_url,
        max_characters=max_characters,
        timeout=timeout,
        get=get,
        resolver=resolver,
    )
    if not result.get("ok"):
        error = result.get("error") or {}
        status = (error.get("details") or {}).get("status")
        if status in {401, 403}:
            return fail(
                ToolError(
                    "login_required",
                    "the page requires a login or forbids automated access",
                    details={"host": host, "status": status},
                )
            )
        return result

    data = result["data"]
    return ok(
        {
            "requested_url": clean_url,
            "url": data.get("url"),
            "host": host,
            "goal": (goal or "read").strip()[:200],
            "status": data.get("status"),
            "content_type": data.get("content_type"),
            "text": data.get("text"),
            "characters": data.get("characters"),
            "bytes_read": data.get("bytes_read"),
            "truncated": data.get("truncated"),
            "robots": "allowed",
            "read_only": True,
        }
    )


def _context_allowlist(runtime: ToolRuntime[AgentContext]) -> tuple[str, ...]:
    context = getattr(runtime, "context", None)
    if isinstance(context, Mapping):
        raw = context.get("browser_allowlist")
    else:
        raw = getattr(context, "browser_allowlist", None)
    return tuple(str(item) for item in (raw or ()))


@tool(parse_docstring=True)
def read_public_page(
    url: str,
    runtime: ToolRuntime[AgentContext],
    goal: str = "read",
) -> dict:
    """Read one public page from the creator's allowlist, read-only.

    Use when a public brand page or article must be read directly and a search
    snippet is not enough.
    Do not use for LinkedIn or Instagram, for private or local addresses, for
    pages behind a login, for forms, for downloads or when the allowlist does
    not contain the domain. A new domain needs a human decision first.

    Args:
        url: The public http or https page to read.
        goal: A short description of what you need from the page.
    """
    return read_page(url, allowlist=_context_allowlist(runtime), goal=goal)


__all__ = [
    "BROWSER_TOOL_NAME",
    "BROWSER_USER_AGENT",
    "NEVER_BROWSE_DOMAINS",
    "host_in_allowlist",
    "is_never_browse_host",
    "normalise_host",
    "read_page",
    "read_public_page",
    "requires_human_approval",
]
