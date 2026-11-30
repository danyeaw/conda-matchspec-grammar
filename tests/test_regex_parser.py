"""Unit and integration tests for the regex MatchSpec front end."""

import pytest

from conda_matchspec_grammar.assembly import MatchSpec
from conda_matchspec_grammar.matchspec import InvalidMatchSpec
from conda_matchspec_grammar.regex_parser import (
    _find_unquoted,
    _split_brackets,
    _split_channel,
    _strip_comment,
    _unquote,
    parse_matchspec,
)


def test_strip_comment_drops_plain_comment() -> None:
    assert _strip_comment("foo 1.0 # a comment") == "foo 1.0 "


@pytest.mark.parametrize("spec", ["foo[build='a#b']", 'foo[build="a#b"]'])
def test_strip_comment_keeps_hash_inside_quotes(spec: str) -> None:
    assert _strip_comment(spec) == spec


def test_strip_comment_rejects_unterminated_quote() -> None:
    with pytest.raises(InvalidMatchSpec):
        _strip_comment("foo[build='oops")


def test_find_unquoted_skips_quoted_needles() -> None:
    assert _find_unquoted("a::b", "::") == 1
    assert _find_unquoted("'a::b'::c", "::") == 6
    assert _find_unquoted("a[b]c", "[") == 1
    assert _find_unquoted("abc", "[") is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("'a#b'", "a#b"),
        ('"a=b"', "a=b"),
        (r"'it\'s'", "it's"),
        (r"'a\\b'", "a\\b"),
    ],
)
def test_unquote_resolves_escapes(raw: str, expected: str) -> None:
    assert _unquote(raw) == expected


def test_split_channel_with_subdir() -> None:
    assert _split_channel("conda-forge/linux-64::numpy", "src") == (
        "conda-forge/linux-64",
        "numpy",
    )


def test_split_channel_empty_prefix_is_none() -> None:
    assert _split_channel("::foo", "src") == (None, "foo")


def test_split_channel_without_separator() -> None:
    assert _split_channel("foo 1.0", "src") == (None, "foo 1.0")


def test_split_channel_ignores_quoted_separator() -> None:
    assert _split_channel("'a::b'::foo", "src") == ("a::b", "foo")


@pytest.mark.parametrize(
    "spec", ["conda-forge ::foo", "conda-forge:: foo"], ids=["before", "after"]
)
def test_split_channel_rejects_whitespace(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        _split_channel(spec, spec)


def test_split_brackets_keeps_quoted_bracket_in_body() -> None:
    assert _split_brackets("foo[build='a]b']", "src") == ("foo", "build='a]b'")


def test_split_brackets_keeps_whitespace_before_open() -> None:
    assert _split_brackets("foo [a=b]", "src") == ("foo ", "a=b")


def test_split_brackets_without_section() -> None:
    assert _split_brackets("foo 1.0", "src") == ("foo 1.0", None)


def test_split_brackets_rejects_unclosed() -> None:
    with pytest.raises(InvalidMatchSpec):
        _split_brackets("foo[version=1.0", "src")


@pytest.mark.parametrize(
    "spec",
    ["foo[version=1.0]extra", "foo[a=b][c=d]"],
    ids=["trailing", "multiple"],
)
def test_split_brackets_rejects_trailing_text(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        _split_brackets(spec, spec)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("foo[a=b c=d]", {"a": "b", "c": "d"}),
        ("foo[a=b,c=d]", {"a": "b", "c": "d"}),
        ("foo[a='x=y,z#w']", {"a": "x=y,z#w"}),
        (r"foo[a='it\'s']", {"a": "it's"}),
    ],
)
def test_bracket_items(spec: str, expected: dict[str, str]) -> None:
    assert parse_matchspec(spec).brackets == expected


@pytest.mark.parametrize(
    "spec",
    ["foo[a = b]", "foo[a=b,a=c]", "foo[]", "foo[version=1.0,version=2.0]"],
    ids=["spaced", "duplicate", "empty", "duplicate-known"],
)
def test_invalid_bracket_items(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec(spec)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("foo", MatchSpec(None, None, "foo", None, None, {})),
        ("foo 1.0", MatchSpec(None, None, "foo", "1.0", None, {})),
        ("foo==1.0", MatchSpec(None, None, "foo", "==1.0", None, {})),
        ("foo=1.0", MatchSpec(None, None, "foo", "=1.0", None, {})),
        (
            "foo=1.0=py27_0",
            MatchSpec(None, None, "foo", "1.0", "py27_0", {}),
        ),
    ],
    ids=["name", "spaced", "attached", "fuzzy", "with-build"],
)
def test_package_fields_parse(spec: str, expected: MatchSpec) -> None:
    assert parse_matchspec(spec) == expected


@pytest.mark.parametrize(
    "spec",
    ["foo 1.0 py27_0 extra", "foo=", "foo=1.0=", "foo 1.0 py27_0="],
    ids=["extra-field", "empty-version", "empty-build", "trailing-equals"],
)
def test_invalid_package_fields(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec(spec)


def test_comment_is_dropped() -> None:
    assert parse_matchspec("foo 1.0 # a comment") == parse_matchspec("foo 1.0")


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


def test_cache_returns_a_fresh_brackets_dict() -> None:
    parsed = parse_matchspec("foo[md5=abc]")
    parsed.brackets["md5"] = "changed"
    assert parse_matchspec("foo[md5=abc]").brackets == {"md5": "abc"}
