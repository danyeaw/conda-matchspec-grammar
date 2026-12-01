"""Unit and integration tests for the fast scannerless PEG front end."""

import ast
from pathlib import Path

import pytest

from conda_matchspec_grammar.assembly import MatchSpec
from conda_matchspec_grammar.fast_peg_parser import parse_matchspec
from conda_matchspec_grammar.matchspec import InvalidMatchSpec
from tools.build_fast_peg_parser import generate_source

GENERATED_PATH = (
    Path(__file__).resolve().parent.parent
    / "conda_matchspec_grammar"
    / "matchspec_fast_peg_parser.py"
)
FORBIDDEN_LIBRARIES = {"pegen", "parsimonious", "lark", "tatsu"}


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
            "somepkg 1.2.3 [build=*gpu*]",
            MatchSpec(None, None, "somepkg", "1.2.3", "*gpu*", {}),
        ),
    ],
)
def test_representative_parses(spec: str, expected: MatchSpec) -> None:
    assert parse_matchspec(spec) == expected


def test_direct_and_spaced_operators_keep_the_operator() -> None:
    assert parse_matchspec("foo==1.2").version == "==1.2"
    assert parse_matchspec("foo ==1.2").version == "==1.2"
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec("foo == 1.2")


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("foo[build='a]b']", MatchSpec(None, None, "foo", None, "a]b", {})),
        ("foo[build='a#b']", MatchSpec(None, None, "foo", None, "a#b", {})),
        ("foo[build='a::b']", MatchSpec(None, None, "foo", None, "a::b", {})),
        ("'a::b'::foo", MatchSpec("a::b", None, "foo", None, None, {})),
    ],
)
def test_quoted_delimiters_are_data(spec: str, expected: MatchSpec) -> None:
    assert parse_matchspec(spec) == expected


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
        "foo[a=b#c]",
        "conda-forge ::foo",
        "conda-forge:: foo",
    ],
)
def test_invalid_specs_raise_invalid_matchspec(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec(spec)


def test_invalid_specs_report_a_position() -> None:
    with pytest.raises(InvalidMatchSpec) as raised:
        parse_matchspec("foo 1.0 py27_0 extra")
    assert "line 1, column" in str(raised.value)


def test_invalid_build_keeps_the_shared_message() -> None:
    with pytest.raises(InvalidMatchSpec) as raised:
        parse_matchspec("mypkg 1.2.3 py310,*gpu*")
    assert "invalid build" in str(raised.value)


def test_cache_returns_a_fresh_brackets_dict() -> None:
    parsed = parse_matchspec("foo[md5=abc]")
    parsed.brackets["md5"] = "changed"
    assert parse_matchspec("foo[md5=abc]").brackets == {"md5": "abc"}


def test_generated_module_imports_no_parser_library() -> None:
    tree = ast.parse(GENERATED_PATH.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".")[0])
    assert modules.isdisjoint(FORBIDDEN_LIBRARIES)


def test_generated_file_is_up_to_date() -> None:
    expected = generate_source()
    actual = GENERATED_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert actual == expected
