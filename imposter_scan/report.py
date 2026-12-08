"""Render scan results as a table, JSON or CSV."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict, Iterable, List, Sequence

from .checker import ScanResult, Skipped

STATUS_ORDER = ("taken", "free", "unknown")

COLORS = {
    "taken": "\033[31m",
    "free": "\033[32m",
    "unknown": "\033[33m",
}
RESET = "\033[0m"
DIM = "\033[90m"

CSV_COLUMNS = (
    "platform",
    "handle",
    "status",
    "reason",
    "url",
    "http_status",
    "variant_rule",
)


def summarize(results: Sequence[ScanResult], skipped: Sequence[Skipped]) -> Dict[str, int]:
    counts = {status: 0 for status in STATUS_ORDER}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    counts["skipped"] = len(skipped)
    counts["checked"] = len(results)
    return counts


def _visible(results: Sequence[ScanResult], show: str) -> List[ScanResult]:
    if show == "all":
        return list(results)
    if show == "taken":
        return [item for item in results if item.status == "taken"]
    return [item for item in results if item.status in ("taken", "free")]


def _shorten(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    return text[: max(0, width - 1)] + "…"


def format_table(
    results: Sequence[ScanResult],
    brand: str,
    skipped: Sequence[Skipped] = (),
    show: str = "known",
    color: bool = True,
) -> str:
    rows = _visible(results, show)
    counts = summarize(results, skipped)
    lines: List[str] = []

    header = ("PLATFORM", "HANDLE", "STATUS", "HTTP", "REASON")
    widths = [max(len(header[0]), 12), max(len(header[1]), 20), len(header[2]), len(header[3]), 0]
    for row in rows:
        widths[0] = max(widths[0], len(row.platform))
        widths[1] = max(widths[1], len(row.handle))
        widths[4] = max(widths[4], min(len(row.reason), 60))
    widths[4] = max(widths[4], 20)

    lines.append(
        "%-*s  %-*s  %-*s  %-*s  %s"
        % (widths[0], header[0], widths[1], header[1], widths[2], header[2], widths[3], header[3], header[4])
    )
    lines.append(
        "%s  %s  %s  %s  %s"
        % ("-" * widths[0], "-" * widths[1], "-" * widths[2], "-" * widths[3], "-" * widths[4])
    )

    if not rows:
        lines.append("(nothing to show for --show %s)" % show)
    for row in rows:
        status = row.status.upper()
        if color:
            status = "%s%-*s%s" % (COLORS.get(row.status, ""), widths[2], status, RESET)
        else:
            status = "%-*s" % (widths[2], status)
        lines.append(
            "%-*s  %-*s  %s  %-*s  %s"
            % (
                widths[0],
                row.platform,
                widths[1],
                row.handle,
                status,
                widths[3],
                str(row.http_status) if row.http_status else "-",
                _shorten(row.reason, widths[4]),
            )
        )

    lines.append("")
    lines.append(
        "brand %r: %d taken, %d free, %d unknown, %d skipped (invalid handle), %d checks"
        % (
            brand,
            counts.get("taken", 0),
            counts.get("free", 0),
            counts.get("unknown", 0),
            counts.get("skipped", 0),
            counts.get("checked", 0),
        )
    )
    if show != "all" and (counts.get("unknown", 0) or counts.get("skipped", 0)):
        lines.append("hidden: %d unknown, %d skipped (use --show all to list them)" % (
            counts.get("unknown", 0), counts.get("skipped", 0)))
    return "\n".join(lines)


def build_report(
    brand: str,
    variants: Sequence[Any],
    results: Sequence[ScanResult],
    skipped: Sequence[Skipped],
    platforms: Sequence[str],
    config_path: str,
    generated_at: str,
) -> Dict[str, Any]:
    return {
        "tool": "imposter-scan",
        "brand": brand,
        "generated_at": generated_at,
        "config": config_path,
        "platforms": list(platforms),
        "summary": summarize(results, skipped),
        "variants_checked": [variant.handle for variant in variants],
        "results": [result.as_dict() for result in results],
        "skipped": [item.as_dict() for item in skipped],
    }


def to_json(report: Dict[str, Any], indent: int = 2) -> str:
    return json.dumps(report, indent=indent, ensure_ascii=False)


def to_csv(results: Iterable[ScanResult]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for result in results:
        row = result.as_dict()
        writer.writerow([row[column] for column in CSV_COLUMNS])
    return buffer.getvalue()
