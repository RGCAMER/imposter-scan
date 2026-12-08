"""A small, polite HTTP client on top of urllib.

Only standard-library pieces are used. The client never raises for an HTTP
status: a 404, a 429 and a login redirect all come back as a ``Response`` so
the classifier can decide what they mean. Network failures come back as a
``Response`` with ``status=0`` and ``error`` set.
"""

from __future__ import annotations

import socket
import time
import urllib.error
import urllib.request
from typing import Optional

from .classify import Response

DEFAULT_USER_AGENT = (
    "imposter-scan/0.1 (brand protection; +https://github.com/RGCAMER/imposter-scan)"
)

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})

MAX_BODY_BYTES = 1_500_000

MAX_RETRY_AFTER_SECONDS = 30.0


class Fetcher:
    """Fetch one public page at a time with bounded retries."""

    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 10.0,
        retries: int = 2,
        backoff: float = 1.5,
        max_body: int = MAX_BODY_BYTES,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self.retries = max(0, int(retries))
        self.backoff = backoff
        self.max_body = max_body

    def __call__(self, url: str) -> Response:
        return self.fetch(url)

    def _retry_delay(self, attempt: int, retry_after: Optional[str]) -> float:
        if retry_after:
            try:
                seconds = float(retry_after)
            except (TypeError, ValueError):
                seconds = 0.0
            if seconds > 0:
                return min(seconds, MAX_RETRY_AFTER_SECONDS)
        return self.backoff ** (attempt + 1)

    def fetch(self, url: str) -> Response:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        last_error = ""
        for attempt in range(self.retries + 1):
            request = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as handle:
                    body = handle.read(self.max_body).decode("utf-8", "replace")
                    status = getattr(handle, "status", None) or handle.getcode()
                    return Response(status=int(status), url=handle.geturl(), body=body)
            except urllib.error.HTTPError as exc:
                body = ""
                try:
                    body = exc.read(self.max_body).decode("utf-8", "replace")
                except Exception:  # pragma: no cover - body may be unreadable
                    body = ""
                if exc.code in RETRY_STATUSES and attempt < self.retries:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    time.sleep(self._retry_delay(attempt, retry_after))
                    last_error = "HTTP %d" % exc.code
                    continue
                return Response(
                    status=int(exc.code),
                    url=exc.geturl() or url,
                    body=body,
                )
            except (urllib.error.URLError, socket.timeout, OSError) as exc:
                reason = getattr(exc, "reason", exc)
                last_error = str(reason)
                if attempt < self.retries:
                    time.sleep(self._retry_delay(attempt, None))
                    continue
                return Response(status=0, url=url, body="", error=last_error)
        return Response(status=0, url=url, body="", error=last_error or "request failed")
