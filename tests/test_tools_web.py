"""Network tools: success, typed failure, SSRF and output checks."""

from __future__ import annotations

import json
from typing import Any

import pytest
import requests

from contentos.tools.output_checks import check_tool_output
from contentos.tools.web import (
    MAX_FETCH_BYTES,
    fetch_source,
    fetch_url,
    search_topic,
    search_web,
)


class FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        payload: Any = None,
        headers: dict[str, str] | None = None,
        chunks: tuple[bytes, ...] = (),
        encoding: str = "utf-8",
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.chunks = chunks
        self.encoding = encoding
        self.closed = False

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def iter_content(self, chunk_size: int = 8192):
        del chunk_size
        yield from self.chunks

    def close(self) -> None:
        self.closed = True


def public_resolver(host: str, port: int, **kwargs: Any):
    del host, port, kwargs
    return [(2, 1, 6, "", ("93.184.216.34", 443))]


def test_search_without_a_key_returns_a_typed_error(monkeypatch) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    calls: list[Any] = []

    def post(*args: Any, **kwargs: Any):
        calls.append((args, kwargs))
        raise AssertionError("network must not be called without a key")

    result = search_web("content workflow", post=post)
    assert result["ok"] is False
    assert result["error"]["code"] == "missing_key"
    assert calls == []


def test_search_success_maps_results_and_sends_the_key(monkeypatch) -> None:
    response = FakeResponse(
        payload={
            "results": [
                {"title": "A", "url": "https://a.example.com/1", "content": "one", "score": 0.9},
                {"title": "B", "url": "https://b.example.org/2", "content": "two", "score": 0.8},
                {"title": "C", "url": "https://c.example.net/3", "content": "three", "score": 0.7},
            ],
            "answer": "short answer",
        }
    )
    seen: dict[str, Any] = {}

    def post(url: str, **kwargs: Any):
        seen["url"] = url
        seen.update(kwargs)
        return response

    result = search_web("content workflow", max_results=2, api_key="test-key", post=post)
    assert result["ok"] is True
    assert [item["title"] for item in result["data"]["results"]] == ["A", "B"]
    assert seen["url"] == "https://api.tavily.com/search"
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    assert seen["json"]["max_results"] == 2
    assert seen["timeout"] == 10.0


def test_search_timeout_is_retryable() -> None:
    def post(*args: Any, **kwargs: Any):
        raise requests.Timeout("slow")

    result = search_web("content workflow", api_key="test-key", post=post)
    assert result["error"] == {
        "code": "timeout",
        "message": "Tavily search timed out",
        "retryable": True,
        "details": {},
    }


def test_search_http_and_json_failures_are_typed() -> None:
    def bad_status(*args: Any, **kwargs: Any):
        return FakeResponse(status_code=503)

    result = search_web("content workflow", api_key="test-key", post=bad_status)
    assert result["error"]["code"] == "http_error"
    assert result["error"]["retryable"] is True

    def bad_json(*args: Any, **kwargs: Any):
        return FakeResponse(payload=ValueError("not json"))

    result = search_web("content workflow", api_key="test-key", post=bad_json)
    assert result["error"]["code"] == "invalid_output"


def test_search_input_validation_runs_before_the_key() -> None:
    result = search_web("x", api_key=None)
    assert result["error"]["code"] == "invalid_input"
    assert search_web("content workflow", max_results=99)["error"]["code"] == "invalid_input"


def test_duplicate_search_urls_are_caught_as_a_silent_wrong_answer() -> None:
    response = FakeResponse(
        payload={
            "results": [
                {"title": "A", "url": "https://example.com/1", "content": "one", "score": 0.9},
                {"title": "B", "url": "https://example.com/1", "content": "two", "score": 0.8},
            ]
        }
    )

    def post(*args: Any, **kwargs: Any):
        return response

    result = search_web("content workflow", max_results=2, api_key="test-key", post=post)
    checks = check_tool_output(
        "search_topic", {"query": "content workflow", "max_results": 2}, result
    )
    failed = {check.name for check in checks if not check.passed}
    assert "search.unique" in failed


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://127.0.0.1:80/",
        "http://[::1]/",
        "http://localhost/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://0.0.0.0/",
    ],
)
def test_fetch_blocks_private_and_loopback_addresses(url: str) -> None:
    calls: list[str] = []

    def get(target: str, **kwargs: Any):
        calls.append(target)
        raise AssertionError("a blocked URL must never be requested")

    result = fetch_url(url, get=get, resolver=public_resolver)
    assert result["ok"] is False
    assert result["error"]["code"] == "blocked_address"
    assert calls == []


def test_fetch_blocks_non_http_schemes_and_bare_intranet_names() -> None:
    result = fetch_url("file:///C:/Windows/win.ini")
    assert result["error"]["code"] == "unsupported_scheme"

    result = fetch_url("http://intranet/secret")
    assert result["error"]["code"] == "blocked_address"


def test_fetch_blocks_a_redirect_to_loopback_before_the_second_request() -> None:
    calls: list[str] = []

    def get(target: str, **kwargs: Any):
        calls.append(target)
        return FakeResponse(
            status_code=302,
            headers={"Location": "http://127.0.0.1/secret"},
        )

    result = fetch_url("https://example.com/start", get=get, resolver=public_resolver)
    assert result["error"]["code"] == "blocked_address"
    assert calls == ["https://example.com/start"]


def test_fetch_success_extracts_text_and_drops_scripts() -> None:
    body = b"<html><script>do_not_read()</script><p>Hello   world</p><p>Second line</p></html>"

    def get(target: str, **kwargs: Any):
        assert kwargs["allow_redirects"] is False
        return FakeResponse(headers={"Content-Type": "text/html"}, chunks=(body,))

    result = fetch_url("https://example.com/page", get=get, resolver=public_resolver)
    assert result["ok"] is True
    data = result["data"]
    assert "Hello world" in data["text"]
    assert "do_not_read" not in data["text"]
    assert data["bytes_read"] == len(body)
    assert data["truncated"] is False
    assert data["requested_url"] == "https://example.com/page"


def test_fetch_caps_download_size_and_marks_truncation() -> None:
    chunks = tuple(b"x" * 100_000 for _ in range(10))

    def get(target: str, **kwargs: Any):
        return FakeResponse(headers={"Content-Type": "text/plain"}, chunks=chunks)

    result = fetch_url(
        "https://example.com/big",
        get=get,
        resolver=public_resolver,
        max_characters=20_000,
    )
    assert result["ok"] is True
    assert result["data"]["bytes_read"] == MAX_FETCH_BYTES
    assert result["data"]["truncated"] is True

    checks = check_tool_output(
        "fetch_source",
        {"url": "https://example.com/big", "max_characters": 20_000},
        result,
    )
    assert all(check.passed for check in checks)


def test_fetch_honours_the_character_limit() -> None:
    def get(target: str, **kwargs: Any):
        return FakeResponse(
            headers={"Content-Type": "text/plain"},
            chunks=(b"a" * 5_000,),
        )

    result = fetch_url("https://example.com/long", get=get, resolver=public_resolver, max_characters=100)
    assert result["data"]["characters"] == 100
    assert result["data"]["truncated"] is True


def test_fetch_timeout_and_binary_content_are_typed() -> None:
    def timeout(*args: Any, **kwargs: Any):
        raise requests.Timeout("slow")

    result = fetch_url("https://example.com/slow", get=timeout, resolver=public_resolver)
    assert result["error"]["code"] == "timeout"
    assert result["error"]["retryable"] is True

    def binary(*args: Any, **kwargs: Any):
        return FakeResponse(headers={"Content-Type": "application/pdf"}, chunks=(b"%PDF",))

    result = fetch_url("https://example.com/file.pdf", get=binary, resolver=public_resolver)
    assert result["error"]["code"] == "unsupported_content_type"


def test_fetch_output_check_catches_a_wrong_requested_url() -> None:
    payload = {
        "ok": True,
        "data": {
            "requested_url": "https://wrong.example.com/",
            "url": "https://example.com/",
            "status": 200,
            "content_type": "text/html",
            "text": "hello",
            "characters": 5,
            "bytes_read": 5,
            "max_bytes": MAX_FETCH_BYTES,
            "truncated": False,
            "redirects": 0,
        },
    }
    checks = check_tool_output(
        "fetch_source", {"url": "https://example.com/", "max_characters": 6000}, payload
    )
    assert any(check.name == "fetch.requested_url" and not check.passed for check in checks)


def test_tool_schemas_expose_plain_names_and_usage_guidance() -> None:
    schema = search_topic.tool_call_schema.model_json_schema()
    assert schema["required"] == ["query"]
    assert schema["properties"]["query"]["type"] == "string"
    assert "Use when" in search_topic.description
    assert "Do not use" in search_topic.description

    fetch_schema = fetch_source.tool_call_schema.model_json_schema()
    assert set(fetch_schema["properties"]) == {"url", "max_characters"}
    assert "Use when" in fetch_source.description


def test_tool_invocation_returns_json_safe_content() -> None:
    result = fetch_source.invoke({"url": "http://127.0.0.1/"})
    assert result["ok"] is False
    assert result["error"]["code"] == "blocked_address"
    # ToolMessage content is JSON, not a Python repr.
    assert json.loads(json.dumps(result))["ok"] is False
