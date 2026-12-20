# Last updated: 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · VendorHTTP.get for the free connect checks (D43) · earlier 2026-12-19 23:15 UTC · Claude (Sonnet 5.5, advisory) · NEW: small stdlib HTTPS client shared by the OpenAI and Google adapters (key goes to one host only; JSON or server-sent events)
"""One tiny HTTP client for the vendors that are called over plain REST (OpenAI Responses, Google Interactions).

Rules it enforces (the same as the judge's client):
  * the key is sent only to the vendor's own host over https, or to a loopback address over http (the fake servers of the tests);
  * the key lives in one private header dict, never in an exception text, a record or a raw file;
  * every failure is a ConnectionError or TimeoutError with a short, key-free message.
`timeout` is a socket timeout, i.e. the longest silence allowed, so a long server-sent stream is fine as long as it keeps talking.
"""
from __future__ import annotations

import http.client
import json
from typing import Any, Optional
from urllib.parse import urlsplit

LOOPBACK = ("127.0.0.1", "localhost", "::1")


class VendorError(Exception):
    pass


class VendorHTTP:
    def __init__(self, base_url: str, host: str, headers: dict[str, str]):
        parts = urlsplit(base_url)
        h = parts.hostname or ""
        if not ((parts.scheme == "https" and h == host) or (parts.scheme == "http" and h in LOOPBACK)):
            raise VendorError("The API key is only sent to https://%s (or a loopback address in tests)." % host)
        self.scheme, self.host, self.port = parts.scheme, h, parts.port or (443 if parts.scheme == "https" else 80)
        self.prefix = parts.path.rstrip("/")
        self._headers = dict(headers)

    def _conn(self, timeout: float) -> http.client.HTTPConnection:
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port, timeout=timeout)
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def get(self, path: str, timeout: float = 30.0) -> tuple[int, dict[str, str], str]:
        """-> (status, headers, text): one plain GET with the key headers, for the free connect check (D43)."""
        hdrs = {"Accept": "application/json", "User-Agent": "benchmark-runner/1"}
        hdrs.update(self._headers)
        conn = self._conn(timeout)
        try:
            try:
                conn.request("GET", self.prefix + path, headers=hdrs)
                resp = conn.getresponse()
                return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read().decode("utf-8", "replace")
            except (http.client.HTTPException, OSError) as exc:
                if isinstance(exc, TimeoutError):
                    raise TimeoutError("The vendor did not answer in time.") from None
                raise ConnectionError(type(exc).__name__) from None
        finally:
            conn.close()

    def post(self, path: str, body: dict[str, Any], timeout: float = 900.0, stream: bool = False
             ) -> tuple[int, dict[str, str], str, list[tuple[str, str]]]:
        """-> (status, headers, raw text, events). `events` is filled when the reply is a server-sent stream (read to its end);
        for a plain JSON reply it is empty and `raw text` holds the body."""
        hdrs = {"Content-Type": "application/json", "Accept": "text/event-stream" if stream else "application/json",
                "User-Agent": "benchmark-runner/1"}
        hdrs.update(self._headers)
        data = json.dumps(body).encode("utf-8")
        conn = self._conn(timeout)
        try:
            try:
                conn.request("POST", self.prefix + path, data, hdrs)
                resp = conn.getresponse()
                status = resp.status
                rheaders = {k.lower(): v for k, v in resp.getheaders()}
                if "text/event-stream" not in rheaders.get("content-type", ""):
                    return status, rheaders, resp.read().decode("utf-8", "replace"), []
                return (status, rheaders) + _read_events(resp)                         # type: ignore[return-value]
            except (http.client.HTTPException, OSError) as exc:
                if isinstance(exc, TimeoutError):
                    raise TimeoutError("The vendor did not answer in time.") from None
                raise ConnectionError(type(exc).__name__) from None
        finally:
            conn.close()


def _read_events(resp: Any) -> tuple[str, list[tuple[str, str]]]:
    events: list[tuple[str, str]] = []
    raw: list[str] = []
    name: Optional[str] = None
    data: list[str] = []
    while True:
        line = resp.readline()
        if not line:
            break
        text = line.decode("utf-8", "replace").rstrip("\r\n")
        raw.append(text)
        if text.startswith("event:"):
            name = text[6:].strip()
        elif text.startswith("data:"):
            data.append(text[5:].lstrip(" "))
        elif text == "" and (name or data):
            events.append((name or "message", "\n".join(data)))
            name, data = None, []
    if name or data:                                         # a last event without its blank line
        events.append((name or "message", "\n".join(data)))
    return "\n".join(raw), events


def error_text(text: str) -> str:
    """A short message from a vendor error body (OpenAI and Google both nest it under `error`)."""
    try:
        err = json.loads(text).get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg)[:200]
    except (ValueError, AttributeError):
        return text[:200].replace("\n", " ")
