"""Generate lookalike variants of a brand handle.

Every variant carries the rule that produced it, so a report can say why a
handle was checked instead of just listing strings.

Variant families, in the order they are generated (order matters when
``max_variants`` truncates the list):

``confusable``  swap characters that look alike in common fonts
                (rn <-> m, l <-> 1, l <-> I, o <-> 0)
``affix``       add a common prefix or suffix (official, support, help, eg, 1,
                2026, the, real), with no joiner or -, _, .
``doubled``     repeat one character, or collapse an existing repeat
``separator``   insert -, _ or . between two characters
``deletion``    drop a single character
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

# Pairs that read the same in common web fonts and on phone keyboards.
# Each pair is used in both directions.
CONFUSABLE_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("rn", "m"),
    ("m", "rn"),
    ("l", "1"),
    ("1", "l"),
    ("l", "I"),
    ("I", "l"),
    ("o", "0"),
    ("0", "o"),
)

SEPARATORS: Tuple[str, ...] = ("-", "_", ".")

PREFIXES: Tuple[str, ...] = ("official", "the", "real")

SUFFIXES: Tuple[str, ...] = ("official", "support", "help", "eg", "1", "2026")

JOINERS: Tuple[str, ...] = ("", "-", "_", ".")

RULE_FAMILIES: Tuple[str, ...] = (
    "confusable",
    "affix",
    "doubled",
    "separator",
    "deletion",
)

MIN_HANDLE_LENGTH = 3


@dataclass(frozen=True)
class Variant:
    """One generated handle plus the rule that produced it."""

    handle: str
    rule: str


def normalize(raw: str) -> str:
    """Lowercase a brand name and drop characters a handle cannot contain."""
    text = (raw or "").strip().lstrip("@")
    cleaned = "".join(
        ch for ch in text.lower() if ch.isalnum() or ch in "-._"
    )
    return cleaned.strip("-._")


def _confusable(handle: str) -> Iterator[Tuple[str, str]]:
    for source, replacement in CONFUSABLE_PAIRS:
        start = 0
        while True:
            index = handle.find(source, start)
            if index < 0:
                break
            yield (
                handle[:index] + replacement + handle[index + len(source):],
                "confusable %s->%s" % (source, replacement),
            )
            start = index + 1


def _affix(handle: str) -> Iterator[Tuple[str, str]]:
    for affix in PREFIXES:
        for joiner in JOINERS:
            yield joiner.join((affix, handle)), "prefix %s%s" % (affix, joiner)
    for affix in SUFFIXES:
        for joiner in JOINERS:
            yield joiner.join((handle, affix)), "suffix %s%s" % (joiner, affix)


def _doubled(handle: str) -> Iterator[Tuple[str, str]]:
    for index, char in enumerate(handle):
        yield (
            handle[: index + 1] + char + handle[index + 1:],
            "doubled %s" % char,
        )
    for index in range(len(handle) - 1):
        if handle[index] == handle[index + 1]:
            yield (
                handle[:index] + handle[index + 1:],
                "collapsed %s%s" % (handle[index], handle[index + 1]),
            )


def _separator(handle: str) -> Iterator[Tuple[str, str]]:
    for separator in SEPARATORS:
        for index in range(1, len(handle)):
            yield (
                handle[:index] + separator + handle[index:],
                "separator %s" % separator,
            )


def _deletion(handle: str) -> Iterator[Tuple[str, str]]:
    if len(handle) < 4:
        return
    for index, char in enumerate(handle):
        yield handle[:index] + handle[index + 1:], "deleted %s" % char


_GENERATORS: Dict[str, object] = {
    "confusable": _confusable,
    "affix": _affix,
    "doubled": _doubled,
    "separator": _separator,
    "deletion": _deletion,
}


def parse_families(raw: Optional[str]) -> List[str]:
    """Turn a comma-separated family list into a validated list."""
    if not raw:
        return list(RULE_FAMILIES)
    wanted = [part.strip().lower() for part in raw.split(",") if part.strip()]
    unknown = [name for name in wanted if name not in RULE_FAMILIES]
    if unknown:
        raise ValueError(
            "unknown variant family: %s (known: %s)"
            % (", ".join(unknown), ", ".join(RULE_FAMILIES))
        )
    return [name for name in RULE_FAMILIES if name in wanted]


def generate_variants(
    raw_handle: str,
    families: Optional[Sequence[str]] = None,
    max_variants: Optional[int] = None,
    min_length: int = MIN_HANDLE_LENGTH,
) -> List[Variant]:
    """Return lookalike variants of ``raw_handle``, original excluded."""
    handle = normalize(raw_handle)
    if not handle:
        raise ValueError("brand handle is empty after normalization")

    chosen = list(families) if families else list(RULE_FAMILIES)
    for name in chosen:
        if name not in _GENERATORS:
            raise ValueError("unknown variant family: %s" % name)

    seen = {handle}
    variants: List[Variant] = []
    for family in chosen:
        generator = _GENERATORS[family]
        for candidate, rule in generator(handle):  # type: ignore[operator]
            if candidate in seen or len(candidate) < min_length:
                continue
            seen.add(candidate)
            variants.append(Variant(candidate, rule))
            if max_variants is not None and len(variants) >= max_variants:
                return variants
    return variants
