"""Unit and integration tests for the Lark MatchSpec front end."""

import pytest

from conda_matchspec_grammar.assembly import MatchSpec
from conda_matchspec_grammar.lark_parser import (
    MatchSpecLexer,
    _parser,
    parse_matchspec,
    parse_tree,
)
from conda_matchspec_grammar.matchspec import InvalidMatchSpec


def lex(spec: str) -> list:
    return list(MatchSpecLexer(None).lex(spec))


def test_lexer_joins_channel_and_splits_operators() -> None:
    kinds = [token.type for token in lex("conda-forge/linux-64::numpy>=1.20,<2")]
    assert kinds == [
        "CHANNEL",
        "TEXT",
        "OP_GE",
        "TEXT",
        "COMMA",
        "OP_LT",
        "TEXT",
    ]


def test_lexer_normalizes_bracket_separators() -> None:
    kinds = [token.type for token in lex("foo[a=b c=d]")]
    assert kinds == [
        "TEXT",
        "LBRACKET",
        "TEXT",
        "OP_EQ",
        "TEXT",
        "COMMA",
        "TEXT",
        "OP_EQ",
        "TEXT",
        "RBRACKET",
    ]


def test_lexer_drops_comments_and_trailing_whitespace() -> None:
    tokens = lex("foo 1.0 # a comment")
    assert [token.type for token in tokens] == ["TEXT", "WS", "TEXT"]
    assert tokens[2].value == "1.0"


def test_lexer_keeps_hash_inside_quotes() -> None:
    tokens = lex("foo[build='a#b']")
    strings = [token for token in tokens if token.type == "STRING"]
    assert [token.value for token in strings] == ["a#b"]


def test_lexer_drops_leading_whitespace() -> None:
    assert [token.type for token in lex("   foo")] == ["TEXT"]


def test_lexer_empty_channel() -> None:
    assert [token.type for token in lex("::foo")] == ["TEXT"]


@pytest.mark.parametrize(
    "spec", ["conda-forge ::foo", "conda-forge:: foo"], ids=["before", "after"]
)
def test_lexer_rejects_whitespace_in_channel_group(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        lex(spec)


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
        ("foo=1.0", MatchSpec(None, None, "foo", "=1.0", None, {})),
        ("foo=1.0.*", MatchSpec(None, None, "foo", "1.0.*", None, {})),
        (
            "conda-forge/linux-64::numpy>=1.20,<2",
            MatchSpec("conda-forge", "linux-64", "numpy", ">=1.20,<2", None, {}),
        ),
        (
            "foo[version='>=1.0,<2',build=py27_0]",
            MatchSpec(None, None, "foo", ">=1.0,<2", "py27_0", {}),
        ),
        (
            "foo[build='a#b']",
            MatchSpec(None, None, "foo", None, "a#b", {}),
        ),
        (
            "somepkg 1.23 py39h456789a_0 [channel=conda-forge]",
            MatchSpec("conda-forge", None, "somepkg", "1.23", "py39h456789a_0", {}),
        ),
    ],
)
def test_representative_parses(spec: str, expected: MatchSpec) -> None:
    assert parse_matchspec(spec) == expected


@pytest.mark.parametrize(
    "spec",
    [
        "",
        "foo 1.0 py27_0 extra",
        "foo[version=1.0][build=x]",
        "foo[]",
        "foo[version=1.0,version=2.0]",
        "foo[version=]",
    ],
)
def test_invalid_specs_raise_invalid_matchspec(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec(spec)


def test_invalid_build_keeps_the_shared_message() -> None:
    with pytest.raises(InvalidMatchSpec) as raised:
        parse_matchspec("mypkg 1.2.3 py310,*gpu*")
    assert "invalid build" in str(raised.value)
