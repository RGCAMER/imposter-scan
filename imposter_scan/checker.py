"""Run a scan: every variant against every platform, politely."""

from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .classify import Response, classify
from .variants import Variant, normalize

PROGRESS_NONE: Callable[[int, int], None] = lambda done, total: None


@dataclass
class ScanResult:
    """One platform/handle check."""

    platform: str
    handle: str
    rule: str
    url: str
    status: str
    reason: str
    http_status: int = 0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "platform": self.platform,
            "handle": self.handle,
            "status": self.status,
            "reason": self.reason,
            "url": self.url,
            "http_status": self.http_status,
            "variant_rule": self.rule,
        }


@dataclass
class Skipped:
    """A handle a platform could never own, so no request was made."""

    platform: str
    handle: str
    reason: str

    def as_dict(self) -> Dict[str, Any]:
        return {"platform": self.platform, "handle": self.handle, "reason": self.reason}


class RateLimiter:
    """Hand out request start times at least ``min_interval`` apart."""

    def __init__(self, min_interval: float) -> None:
        self.min_interval = max(0.0, float(min_interval))
        self._lock = threading.Lock()
        self._next_start = 0.0

    def wait(self) -> None:
        if self.min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_start)
            self._next_start = start + self.min_interval
            sleep_for = start - now
        if sleep_for > 0:
            time.sleep(sleep_for)


def handle_allowed(platform: Dict[str, Any], handle: str) -> Optional[str]:
    """Return None when the platform could own ``handle``, else the reason."""
    pattern = platform.get("handle_pattern")
    if pattern and re.match(pattern, handle) is None:
        return "not a valid handle for this platform"
    max_length = platform.get("max_length")
    if max_length and len(handle) > int(max_length):
        return "longer than this platform allows (%d)" % int(max_length)
    return None


def scan(
    brand: str,
    platforms: Sequence[Dict[str, Any]],
    variants: Sequence[Variant],
    fetcher: Callable[[str], Response],
    workers: int = 4,
    delay: float = 1.0,
    include_original: bool = False,
    progress: Callable[[int, int], None] = PROGRESS_NONE,
) -> Tuple[List[ScanResult], List[Skipped]]:
    """Check every variant on every platform and return results and skips."""
    handles: List[Variant] = []
    if include_original:
        handles.append(Variant(normalize(brand), "original"))
    handles.extend(variants)

    limiter = RateLimiter(delay)
    results: List[ScanResult] = []
    skipped: List[Skipped] = []
    jobs: List[Tuple[int, int, Dict[str, Any], Variant]] = []

    for platform_index, platform in enumerate(platforms):
        for variant_index, variant in enumerate(handles):
            reason = handle_allowed(platform, variant.handle)
            if reason:
                skipped.append(Skipped(platform["name"], variant.handle, reason))
                continue
            jobs.append((platform_index, variant_index, platform, variant))

    if not jobs:
        return results, skipped

    def run_one(platform: Dict[str, Any], variant: Variant) -> ScanResult:
        url = str(platform["url"]).replace("{handle}", variant.handle)
        limiter.wait()
        response = fetcher(url)
        verdict = classify(platform, response, variant.handle)
        return ScanResult(
            platform=platform["name"],
            handle=variant.handle,
            rule=variant.rule,
            url=response.url or url,
            status=verdict.status,
            reason=verdict.reason,
            http_status=response.status,
        )

    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
        futures = {}
        for platform_index, variant_index, platform, variant in jobs:
            futures[pool.submit(run_one, platform, variant)] = platform_index * 10_000 + variant_index

        done = 0
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            done += 1
            progress(done, len(futures))

    # Keep config order (platform, then handle) instead of completion order.
    platform_rank = {platform["name"]: index for index, platform in enumerate(platforms)}
    results.sort(key=lambda item: (platform_rank.get(item.platform, 0), item.handle))
    skipped.sort(key=lambda item: (platform_rank.get(item.platform, 0), item.handle))
    return results, skipped
