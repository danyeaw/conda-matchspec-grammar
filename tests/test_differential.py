"""Differential check against conda's own MatchSpec parser.

Run this module with a Python that can import conda, for example the Python
from a conda installation. It is skipped when conda is not importable.
"""

import pytest

from conda_matchspec_grammar.assembly import InvalidMatchSpec
from conda_matchspec_grammar.parsers.handwritten_peg import parse_matchspec

try:
    from conda.models.match_spec import _parse_spec_str_v3  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - depends on the interpreter
    _parse_spec_str_v3 = None

from tests.corpus import CORPUS, Case

FIELDS = ("channel", "subdir", "name", "version", "build")


def conda_fields(spec: str) -> dict[str, str | None] | None:
    assert _parse_spec_str_v3 is not None
    try:
        parsed = _parse_spec_str_v3(spec)
    except Exception:  # noqa: BLE001 - conda raises several parser error types
        return None
    return {field: parsed.get(field) for field in FIELDS}


def our_fields(spec: str) -> dict[str, str | None] | None:
    try:
        parsed = parse_matchspec(spec)
    except InvalidMatchSpec:
        return None
    return {field: getattr(parsed, field) for field in FIELDS}


@pytest.mark.skipif(_parse_spec_str_v3 is None, reason="conda is not importable")
@pytest.mark.parametrize("case", CORPUS, ids=[case.spec for case in CORPUS])
def test_recorded_dispositions(case: Case) -> None:
    conda = conda_fields(case.spec)
    ours = our_fields(case.spec)
    if case.disposition.startswith("match"):
        assert conda is not None
        assert ours is not None
        for field in FIELDS:
            if field == "channel" and conda.get(field) == "*":
                # conda drops a '*' channel when canonicalising.
                continue
            assert ours.get(field) == conda.get(field), field
    else:
        assert ours != conda
