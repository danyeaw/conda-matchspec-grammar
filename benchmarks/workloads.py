"""Deterministic workloads for profiling the handwritten PEG parser.

The benchmark pool in :mod:`benchmarks.spec_pool` mixes accepted and rejected
specs and spans many syntax shapes.  This module slices that pool into the
groups the profiling harness needs: an accepted/rejected split, shape subsets,
synthetic scaling inputs, and the repeated-use workload that exercises the
public ``lru_cache`` path.  Everything is built once at import time and exposed
as immutable data; there are no file writes or other side effects.
"""

import re

from benchmarks.spec_pool import SPEC_POOL
from conda_matchspec_grammar.assembly import InvalidMatchSpec
from conda_matchspec_grammar.parsers.handwritten_peg.parser import _parse_uncached

__all__ = [
    "ACCEPTED_SPECS",
    "REJECTED_SPECS",
    "REPEATED_USE_SPECS",
    "SCALING_LENGTHS",
    "SCALING_SHAPES",
    "SCALING_SPECS",
    "SHAPE_SUBSETS",
]

SCALING_LENGTHS = (16, 64, 256, 1024, 4096)


def _split_pool() -> tuple[tuple[str, ...], tuple[str, ...]]:
    accepted: list[str] = []
    rejected: list[str] = []
    for spec in SPEC_POOL:
        try:
            _parse_uncached(spec)
        except InvalidMatchSpec:
            rejected.append(spec)
        else:
            accepted.append(spec)
    return tuple(accepted), tuple(rejected)


ACCEPTED_SPECS, REJECTED_SPECS = _split_pool()

_SHAPE_PATTERNS: dict[str, re.Pattern[str]] = {
    "name-only": re.compile(r"^[A-Za-z0-9_.\-*]+$"),
    "name+version": re.compile(r"^[A-Za-z0-9_.\-*]+ +[^\[\s]+$"),
    "equals-separated": re.compile(r"^[A-Za-z0-9_.\-*]+=[^\[\s]+$"),
    "channel": re.compile(r"^[^\s\[\]]+::"),
    "channel/subdir": re.compile(r"^[^\s\[\]]+/[^\s:]+::"),
    "bracket-only": re.compile(r"^[A-Za-z0-9_.\-*]+\[[^\]]*\]$"),
    "quoted-brackets": re.compile(r"^[A-Za-z0-9_.\-*]+\[[^\]]*['\"]"),
}


def _shape_subsets() -> dict[str, tuple[str, ...]]:
    return {
        name: tuple(spec for spec in SPEC_POOL if pattern.match(spec))
        for name, pattern in _SHAPE_PATTERNS.items()
    }


SHAPE_SUBSETS: dict[str, tuple[str, ...]] = _shape_subsets()


def _long_text_spec(length: int) -> str:
    """A long name and a long plain version separated by one space."""
    name_length = max(1, (length - 1) // 2)
    version_length = max(1, length - 1 - name_length)
    return "a" * name_length + " " + "1" * version_length


def _many_clauses_spec(length: int) -> str:
    """A version expression with many positional ``>=1,<2`` clauses."""
    prefix = "pkg "
    body_length = max(1, length - len(prefix))
    unit = ">=1,<2,"
    body = (unit * (body_length // len(unit) + 1))[:body_length]
    body = body.rstrip(",<>=!~|(")
    if not body:
        body = "1"
    if len(body) < body_length:
        body += "1" * (body_length - len(body))
    return prefix + body


def _many_brackets_spec(length: int) -> str:
    """A bracket section with many unique keys."""
    prefix = "pkg["
    suffix = "]"
    inner_length = max(1, length - len(prefix) - len(suffix))
    if inner_length < 4:
        return prefix + "k0=" + "v" * max(1, inner_length - 3) + suffix

    parts: list[str] = []
    used = 0
    index = 0
    while True:
        item = f"k{index}=v"
        addition = len(item) if not parts else len(item) + 1
        if used + addition > inner_length:
            break
        parts.append(item)
        used += addition
        index += 1

    if not parts:
        return prefix + "k0=" + "v" * (inner_length - 3) + suffix
    remainder = inner_length - used
    if remainder:
        parts[-1] += "v" * remainder
    return prefix + ",".join(parts) + suffix


def _scaling_specs() -> dict[str, dict[int, str]]:
    builders = {
        "long-text": _long_text_spec,
        "many-clauses": _many_clauses_spec,
        "many-brackets": _many_brackets_spec,
    }
    return {
        shape: {length: builder(length) for length in SCALING_LENGTHS}
        for shape, builder in builders.items()
    }


SCALING_SPECS: dict[str, dict[int, str]] = _scaling_specs()
SCALING_SHAPES: tuple[str, ...] = tuple(SCALING_SPECS)

REPEATED_USE_SPECS: tuple[str, ...] = tuple(SPEC_POOL)
