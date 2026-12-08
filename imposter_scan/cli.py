"""Command line entry point for imposter-scan."""

from __future__ import annotations

import argparse
import datetime
import os
import sys
from typing import List, Optional, Sequence

from . import __version__
from .checker import scan
from .classify import Response
from .config import ConfigError, default_config_path, load_config, select_platforms
from .fetch import DEFAULT_USER_AGENT, Fetcher
from .report import build_report, format_table, to_csv, to_json
from .variants import RULE_FAMILIES, generate_variants, normalize, parse_families

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_FOUND = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="imposter-scan",
        description=(
            "Generate lookalike handles for a brand and check which of them "
            "already exist on public profile pages."
        ),
        epilog=(
            "exit codes: 0 no impersonation found, 2 at least one taken handle "
            "found, 1 error. Only public pages are requested; no login is used."
        ),
    )
    parser.add_argument("brand", nargs="?", help="brand name or handle to check, e.g. teamtox")
    parser.add_argument(
        "-p", "--platforms",
        help="comma-separated platform subset (default: every platform in the config)",
    )
    parser.add_argument("--config", help="path to a platforms JSON file")
    parser.add_argument(
        "--rules",
        default=",".join(RULE_FAMILIES),
        help="variant families to use: %s" % ", ".join(RULE_FAMILIES),
    )
    parser.add_argument(
        "--max-variants", type=int, default=40,
        help="cap the number of generated handles (default: 40, 0 for no cap)",
    )
    parser.add_argument("--workers", type=int, default=4, help="parallel requests (default: 4)")
    parser.add_argument(
        "--delay", type=float, default=1.0,
        help="minimum seconds between request starts (default: 1.0)",
    )
    parser.add_argument("--timeout", type=float, default=10.0, help="per-request timeout in seconds")
    parser.add_argument("--retries", type=int, default=2, help="retries on 429/5xx/network errors")
    parser.add_argument(
        "--include-original", action="store_true",
        help="also check the brand handle itself, not only its variants",
    )
    parser.add_argument(
        "--show", choices=("known", "taken", "all"), default="known",
        help="rows to print: known verdicts (default), only taken, or everything",
    )
    parser.add_argument(
        "--json", nargs="?", const="-", metavar="PATH",
        help="write a JSON report to PATH (use - for stdout)",
    )
    parser.add_argument(
        "--csv", nargs="?", const="-", metavar="PATH",
        help="write a CSV report to PATH (use - for stdout)",
    )
    parser.add_argument("--print-variants", action="store_true", help="print generated handles and exit")
    parser.add_argument("--list-platforms", action="store_true", help="print the platform config and exit")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colours")
    parser.add_argument("--quiet", action="store_true", help="no progress output on stderr")
    parser.add_argument("--version", action="version", version="imposter-scan %s" % __version__)
    return parser


def _progress(done: int, total: int, quiet: bool) -> None:
    if quiet or not sys.stderr.isatty():
        return
    sys.stderr.write("\rchecked %d/%d" % (done, total))
    sys.stderr.flush()
    if done == total:
        sys.stderr.write("\n")


def _write(target: str, text: str) -> None:
    if target == "-":
        sys.stdout.write(text)
        if not text.endswith("\n"):
            sys.stdout.write("\n")
        return
    directory = os.path.dirname(os.path.abspath(target))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(text)


def main(argv: Optional[Sequence[str]] = None, fetcher=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        data = load_config(args.config)
    except ConfigError as exc:
        parser.error(str(exc))
        return EXIT_ERROR

    if args.list_platforms:
        for platform in data["platforms"]:
            print(
                "%-12s %-9s %s"
                % (
                    platform["name"],
                    platform.get("reliability", "unknown"),
                    platform.get("label", platform["name"]),
                )
            )
        return EXIT_OK

    if not args.brand:
        parser.error("a brand name is required (or use --list-platforms)")

    try:
        brand = normalize(args.brand)
        families = parse_families(args.rules)
        platforms = select_platforms(data, args.platforms)
    except (ValueError, ConfigError) as exc:
        parser.error(str(exc))
        return EXIT_ERROR

    max_variants = None if args.max_variants in (0, None) else args.max_variants
    try:
        variants = generate_variants(brand, families=families, max_variants=max_variants)
    except ValueError as exc:
        parser.error(str(exc))
        return EXIT_ERROR

    if args.print_variants:
        for variant in variants:
            print("%-28s %s" % (variant.handle, variant.rule))
        print("")
        print("%d handles for %r" % (len(variants), brand))
        return EXIT_OK

    if not variants:
        print("no variants generated for %r" % brand, file=sys.stderr)
        return EXIT_ERROR

    if fetcher is None:
        fetcher = Fetcher(
            user_agent=DEFAULT_USER_AGENT,
            timeout=args.timeout,
            retries=args.retries,
        )

    if not args.quiet:
        print(
            "scanning %d handles x %d platforms on public pages only..."
            % (len(variants), len(platforms)),
            file=sys.stderr,
        )

    results, skipped = scan(
        brand=brand,
        platforms=platforms,
        variants=variants,
        fetcher=fetcher,
        workers=args.workers,
        delay=args.delay,
        include_original=args.include_original,
        progress=lambda done, total: _progress(done, total, args.quiet),
    )

    generated_at = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    report = build_report(
        brand=brand,
        variants=variants,
        results=results,
        skipped=skipped,
        platforms=[platform["name"] for platform in platforms],
        config_path=os.path.abspath(args.config or default_config_path()),
        generated_at=generated_at,
    )

    json_to_stdout = args.json == "-"
    csv_to_stdout = args.csv == "-"
    if args.json:
        _write(args.json, to_json(report))
    if args.csv:
        _write(args.csv, to_csv(results))

    if not json_to_stdout and not csv_to_stdout:
        color = not args.no_color and sys.stdout.isatty()
        print(
            format_table(
                results,
                brand=brand,
                skipped=skipped,
                show=args.show,
                color=color,
            )
        )

    taken = sum(1 for result in results if result.status == "taken")
    return EXIT_FOUND if taken else EXIT_OK


def run() -> None:  # pragma: no cover - console_script shim
    raise SystemExit(main())


if __name__ == "__main__":  # pragma: no cover
    run()
