"""Smoke tests for the py-rattler MatchSpec front end."""

import pytest

from conda_matchspec_grammar.assembly import InvalidMatchSpec, MatchSpec
from conda_matchspec_grammar.parsers.rattler import parse_matchspec


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("*", MatchSpec(None, None, "*", None, None, {})),
        ("foo=1.0", MatchSpec(None, None, "foo", "1.0.*", None, {})),
        ("Foo", MatchSpec(None, None, "foo", None, None, {})),
        (
            "conda-forge/linux-64::numpy>=1.20,<2",
            MatchSpec("conda-forge", "linux-64", "numpy", ">=1.20,<2", None, {}),
        ),
        ("foo[build=py312_0]", MatchSpec(None, None, "foo", None, "py312_0", {})),
    ],
)
def test_parse_matchspec_returns_rattler_fields(
    spec: str, expected: MatchSpec
) -> None:
    assert parse_matchspec(spec) == expected


def test_parse_matchspec_raises_for_invalid_bracket_key() -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec("foo[invalid=1]")
