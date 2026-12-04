"""Benchmarks comparing the nine MatchSpec front ends.

Each benchmark times one pass over ``SPEC_POOL``. Divide the pool size by the
reported per-round time to get specs per second.
"""

import pytest

from benchmarks.parsers import PARSERS
from benchmarks.spec_pool import SPEC_POOL
from conda_matchspec_grammar.assembly import InvalidMatchSpec, MatchSpec

# py-rattler normalizes fields and rejects different inputs, so it is
# benchmarked but kept out of the agreement check.
PARITY_EXCLUDED = frozenset({"rattler"})


def _result(parse, spec: str) -> MatchSpec | None:
    try:
        return parse(spec)
    except InvalidMatchSpec:
        return None


def test_all_parsers_agree() -> None:
    for spec in SPEC_POOL:
        expected = _result(PARSERS["handwritten_peg"], spec)
        for name, parse in PARSERS.items():
            if name in PARITY_EXCLUDED:
                continue
            assert _result(parse, spec) == expected, f"{name}: {spec!r}"


@pytest.mark.benchmark
@pytest.mark.parametrize("name", list(PARSERS))
def test_parse_pool(benchmark, name: str) -> None:
    parse = PARSERS[name]

    def run() -> None:
        for spec in SPEC_POOL:
            _result(parse, spec)

    benchmark(run)
