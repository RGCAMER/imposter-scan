"""Turn one HTTP response into a verdict: taken, free or unknown.

The rule engine is deliberately data-driven: a platform is a JSON object with
an ordered list of rules, and the first rule whose condition matches decides.
Anything that does not match falls through to ``unknown``. A checker that
guesses "taken" from a login wall is worse than useless, so nothing here ever
upgrades an ambiguous response.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

VALID_STATUSES = ("taken", "free", "unknown")

TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)

# Keys a rule condition may use. Anything else is a config error.
CONDITION_KEYS = (
    "status",
    "body_contains",
    "body_contains_any",
    "body_lacks",
    "title_contains",
    "url_contains",
    "body_regex",
)


@dataclass
class Response:
    """What the fetcher saw. ``status`` 0 means the request never completed."""

    status: int
    url: str = ""
    body: str = ""
    error: str = ""

    @property
    def title(self) -> str:
        match = TITLE_RE.search(self.body or "")
        if not match:
            return ""
        return re.sub(r"\s+", " ", match.group(1)).strip()


@dataclass
class Verdict:
    status: str
    reason: str
    rule: str = ""


def _fill(template: str, handle: str, response: Response) -> str:
    text = template or ""
    return (
        text.replace("{handle}", handle)
        .replace("{status}", str(response.status))
        .replace("{url}", response.url or "")
    )


def _needles(values: Any, handle: str, response: Response) -> List[str]:
    if isinstance(values, str):
        values = [values]
    return [_fill(str(value), handle, response) for value in values]


def matches(condition: Dict[str, Any], response: Response, handle: str) -> bool:
    """True when every key in ``condition`` holds for ``response``."""
    unknown_keys = [key for key in condition if key not in CONDITION_KEYS]
    if unknown_keys:
        raise ValueError(
            "unknown condition key(s): %s (known: %s)"
            % (", ".join(unknown_keys), ", ".join(CONDITION_KEYS))
        )

    if "status" in condition:
        statuses = condition["status"]
        if isinstance(statuses, int):
            statuses = [statuses]
        if response.status not in statuses:
            return False

    body = response.body or ""

    if "body_contains" in condition:
        for needle in _needles(condition["body_contains"], handle, response):
            if needle not in body:
                return False

    if "body_contains_any" in condition:
        needles = _needles(condition["body_contains_any"], handle, response)
        if not any(needle in body for needle in needles):
            return False

    if "body_lacks" in condition:
        for needle in _needles(condition["body_lacks"], handle, response):
            if needle in body:
                return False

    if "title_contains" in condition:
        title = response.title
        needles = _needles(condition["title_contains"], handle, response)
        if not any(needle in title for needle in needles):
            return False

    if "url_contains" in condition:
        url = response.url or ""
        needles = _needles(condition["url_contains"], handle, response)
        if not any(needle in url for needle in needles):
            return False

    if "body_regex" in condition:
        pattern = _fill(str(condition["body_regex"]), handle, response)
        if re.search(pattern, body, re.IGNORECASE | re.DOTALL) is None:
            return False

    return True


def classify(platform: Dict[str, Any], response: Response, handle: str) -> Verdict:
    """Apply a platform's rules to one response."""
    if response.error:
        return Verdict("unknown", "request failed: %s" % response.error, "error")

    for rule in platform.get("rules", []):
        if not matches(rule.get("when", {}), response, handle):
            continue
        status = rule.get("status")
        if status not in VALID_STATUSES:
            raise ValueError(
                "platform %r has a rule with status %r (expected one of %s)"
                % (platform.get("name"), status, ", ".join(VALID_STATUSES))
            )
        return Verdict(
            status,
            _fill(rule.get("reason", ""), handle, response),
            rule.get("name", ""),
        )

    fallback = platform.get("fallback") or {}
    reason = fallback.get("reason") or "no rule matched (HTTP {status})"
    return Verdict("unknown", _fill(reason, handle, response), "fallback")
