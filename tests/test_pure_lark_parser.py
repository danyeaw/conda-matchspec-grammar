"""Unit and integration tests for the pure Lark MatchSpec front end."""

import pytest

from conda_matchspec_grammar.assembly import MatchSpec
from conda_matchspec_grammar.matchspec import InvalidMatchSpec
from conda_matchspec_grammar.pure_lark_parser import (
    _parser,
    parse_matchspec,
    parse_tree,
)


def test_parser_builds_in_lalr_mode() -> None:
    parser = _parser()
    assert parser.options.parser == "lalr"
    assert parser.options.strict is True


def test_parse_tree_is_a_matchspec_tree() -> None:
    assert parse_tree("foo 1.0").data == "matchspec"


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("foo", MatchSpec(None, None, "foo", None, None, {})),
        ("foo 1.0", MatchSpec(None, None, "foo", "1.0", None, {})),
        ("foo 1.0 py27_0", MatchSpec(None, None, "foo", "1.0", "py27_0", {})),
        ("foo=1.0", MatchSpec(None, None, "foo", "=1.0", None, {})),
        ("foo=1.0.*", MatchSpec(None, None, "foo", "1.0.*", None, {})),
        ("foo=1.0=py27_0", MatchSpec(None, None, "foo", "1.0", "py27_0", {})),
        (
            "conda-forge/linux-64::numpy>=1.20,<2",
            MatchSpec("conda-forge", "linux-64", "numpy", ">=1.20,<2", None, {}),
        ),
        ("::foo", MatchSpec(None, None, "foo", None, None, {})),
        (
            "'conda-forge'::foo",
            MatchSpec("conda-forge", None, "foo", None, None, {}),
        ),
        (
            "somepkg [version='>1.23' build=4]",
            MatchSpec(None, None, "somepkg", ">1.23", "4", {}),
        ),
        (
            "foo[build='a#b']",
            MatchSpec(None, None, "foo", None, "a#b", {}),
        ),
        (
            "somepkg 1.2.3 [build=*gpu*]",
            MatchSpec(None, None, "somepkg", "1.2.3", "*gpu*", {}),
        ),
    ],
)
def test_representative_parses(spec: str, expected: MatchSpec) -> None:
    assert parse_matchspec(spec) == expected


def test_spaced_operator_whitespace_is_significant() -> None:
    assert parse_matchspec("foo ==1.2").version == "==1.2"
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec("foo == 1.2")


@pytest.mark.parametrize(
    "spec", ["  foo 1.0", "foo 1.0  ", "  foo 1.0  ", "foo 1.0 # comment"]
)
def test_leading_trailing_whitespace_and_comments(spec: str) -> None:
    assert parse_matchspec(spec) == MatchSpec(None, None, "foo", "1.0", None, {})


@pytest.mark.parametrize(
    "spec", ["conda-forge ::foo", "conda-forge:: foo"], ids=["before", "after"]
)
def test_rejects_whitespace_in_channel_group(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec(spec)


@pytest.mark.parametrize(
    "spec",
    [
        "foo[a=b c=d]",
        "foo[a=b,c=d]",
        "foo[ a=b , c=d ]",
        "foo[,, a=b , , c=d ,,]",
        "foo [a=b c=d]",
    ],
)
def test_bracket_separators_accept_spaces_commas_and_runs(spec: str) -> None:
    assert parse_matchspec(spec).brackets == {"a": "b", "c": "d"}


@pytest.mark.parametrize(
    "spec",
    [
        "",
        "foo 1.0 py27_0 extra",
        "foo[version=1.0][build=x]",
        "foo[]",
        "foo[version=1.0,version=2.0]",
        "foo[version=]",
        "foo=",
        "foo=1.0=",
        "conda-forge ::foo",
        "conda-forge:: foo",
    ],
)
def test_invalid_specs_raise_invalid_matchspec(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec(spec)


def test_invalid_build_keeps_the_shared_message() -> None:
    with pytest.raises(InvalidMatchSpec) as raised:
        parse_matchspec("mypkg 1.2.3 py310,*gpu*")
    assert "invalid build" in str(raised.value)
