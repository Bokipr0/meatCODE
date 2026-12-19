# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5, advisory) · new: fake Anthropic client and response builders (tests and --dry-run; no network, no cost)
"""A stand-in for `anthropic.Anthropic` that replays canned responses in the shape of
`Message.model_dump(mode="json")`. All text is synthetic (example.org); nothing here is a real answer."""
from __future__ import annotations

import copy
from typing import Any, Callable, Optional


def text_block(text: str, citations: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    return {"type": "text", "text": text, "citations": citations}


def citation(url: str, title: str = "", cited_text: str = "") -> dict[str, Any]:
    return {"type": "web_search_result_location", "url": url, "title": title, "cited_text": cited_text,
            "encrypted_index": "enc"}


def search_call(tool_id: str, query: str, caller: str = "direct") -> dict[str, Any]:
    return {"type": "server_tool_use", "id": tool_id, "name": "web_search", "input": {"query": query},
            "caller": {"type": caller}}


def search_result(tool_id: str, urls: Optional[list[str]] = None, error: Optional[str] = None) -> dict[str, Any]:
    if error:
        content: Any = {"type": "web_search_tool_result_error", "error_code": error}
    else:
        content = [{"type": "web_search_result", "url": u, "title": f"Title of {u}", "page_age": "May 1, 2026",
                    "encrypted_content": "enc"} for u in (urls or [])]
    return {"type": "web_search_tool_result", "tool_use_id": tool_id, "content": content,
            "caller": {"type": "direct"}}


def message(content: list[dict[str, Any]], *, stop_reason: str = "end_turn", model: str = "claude-sonnet-5-5",
            input_tokens: int = 20000, output_tokens: int = 1500, web_searches: Optional[int] = None) -> dict[str, Any]:
    usage: dict[str, Any] = {"input_tokens": input_tokens, "output_tokens": output_tokens,
                             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    if web_searches is not None:
        usage["server_tool_use"] = {"web_search_requests": web_searches}
    return {"id": "msg_fake", "type": "message", "role": "assistant", "model": model, "content": content,
            "stop_reason": stop_reason, "stop_sequence": None, "usage": usage}


def sample_message(model: str = "claude-sonnet-5-5") -> dict[str, Any]:
    """Two searches, a narration block before them, an answer with two citations after them."""
    return message([
        text_block("I will search for this."),
        search_call("srvtoolu_01", "sample query one"),
        search_result("srvtoolu_01", ["https://example.org/a", "https://example.org/b"]),
        search_call("srvtoolu_02", "sample query two"),
        search_result("srvtoolu_02", ["https://example.org/c"]),
        text_block("Sample answer, first part. ", [citation("https://example.org/a", "Title of a", "cited words")]),
        text_block("Second part.", [citation("https://example.org/c", "Title of c", "more words")]),
    ], model=model, web_searches=2)


class _Msg:
    def __init__(self, d: dict[str, Any]):
        self._d = d
        self.content = copy.deepcopy(d["content"])
        self.stop_reason = d.get("stop_reason")

    def model_dump(self, mode: str = "json", **_: Any) -> dict[str, Any]:
        return copy.deepcopy(self._d)


class _Stream:
    def __init__(self, d: dict[str, Any]):
        self._d = d

    def __enter__(self) -> "_Stream":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def get_final_message(self) -> _Msg:
        return _Msg(self._d)


class FakeMessages:
    """`responses` is consumed in order; an Exception in the list is raised instead of returned.
    With `factory`, every call returns factory() (used by --dry-run)."""

    def __init__(self, responses: Optional[list[Any]] = None, factory: Optional[Callable[[], dict[str, Any]]] = None):
        self.responses = list(responses or [])
        self.factory = factory
        self.requests: list[dict[str, Any]] = []

    def stream(self, **req: Any) -> _Stream:
        self.requests.append(copy.deepcopy(req))
        item = self.factory() if self.factory is not None else self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return _Stream(item)


class FakeAnthropicClient:
    def __init__(self, responses: Optional[list[Any]] = None, factory: Optional[Callable[[], dict[str, Any]]] = None):
        self.messages = FakeMessages(responses, factory)


class FakeAPIError(Exception):
    def __init__(self, status_code: int, message: str = "fake error"):
        super().__init__(message)
        self.status_code = status_code
