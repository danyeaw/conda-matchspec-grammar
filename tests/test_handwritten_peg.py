import pytest

from conda_matchspec_grammar import tokenizer
from conda_matchspec_grammar.assembly import InvalidMatchSpec
from conda_matchspec_grammar.parsers.handwritten_peg import parse_matchspec
from tests.corpus import CORPUS, NEGATIVE_CASES, Case


@pytest.mark.parametrize("case", CORPUS, ids=[case.spec for case in CORPUS])
def test_cep29_and_issue_cases(case: Case) -> None:
    if case.expected is None:
        with pytest.raises(InvalidMatchSpec) as raised:
            parse_matchspec(case.spec)
        assert case.error is not None
        assert case.error in str(raised.value)
    else:
        assert parse_matchspec(case.spec) == case.expected


@pytest.mark.parametrize("spec", NEGATIVE_CASES)
def test_negative_cases(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec(spec)


def test_comment_is_dropped() -> None:
    assert parse_matchspec("foo 1.0 # a comment") == parse_matchspec("foo 1.0")


def test_hash_inside_quoted_value_is_kept() -> None:
    parsed = parse_matchspec("foo[build='a#b']")
    assert parsed.build == "a#b"


def test_quoted_value_keeps_commas_and_equals() -> None:
    parsed = parse_matchspec("foo[version='>=1.0,<2',build=py27_0]")
    assert parsed.version == ">=1.0,<2"
    assert parsed.build == "py27_0"


def test_extra_brackets_are_preserved() -> None:
    parsed = parse_matchspec("foo[md5=abc,license=BSD]")
    assert parsed.brackets == {"md5": "abc", "license": "BSD"}


def test_equals_separator_marks_a_bare_literal_as_fuzzy() -> None:
    assert parse_matchspec("foo=1.0").version == "=1.0"
    assert parse_matchspec("foo=1.0.*").version == "1.0.*"
    assert parse_matchspec("foo=1.0=py27_0").version == "1.0"


def test_leading_whitespace_before_channel_is_allowed() -> None:
    assert parse_matchspec(" conda-forge::foo").channel == "conda-forge"


def test_two_character_operators_stay_in_the_version() -> None:
    assert parse_matchspec("foo 1.0==py27").version == "1.0==py27"
    assert parse_matchspec("foo 1.0<=2").version == "1.0<=2"


def test_comments_and_quoted_colons() -> None:
    assert parse_matchspec("foo 1.0 # comment") == parse_matchspec("foo 1.0")
    assert parse_matchspec("foo[build='a#b']").build == "a#b"
    assert parse_matchspec("foo[build='a::b']").build == "a::b"
    assert parse_matchspec("'conda forge'::foo").channel == "conda forge"


def test_bracket_separators_and_quoted_commas() -> None:
    assert parse_matchspec("foo[a=1 b=2]").brackets == {"a": "1", "b": "2"}
    assert parse_matchspec("foo[a=1,,b=2]").brackets == {"a": "1", "b": "2"}
    assert parse_matchspec("foo[version='>=1.0,<2']").version == ">=1.0,<2"
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec("foo[]")


def test_channel_whitespace_is_rejected_on_both_sides() -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec("conda-forge ::foo")
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec("conda-forge:: foo")


def test_parser_errors_carry_a_position() -> None:
    with pytest.raises(InvalidMatchSpec, match="at position"):
        parse_matchspec("foo[]")


def test_handwritten_parser_does_not_use_the_shared_tokenizer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("the handwritten PEG parser must not tokenize")

    monkeypatch.setattr(tokenizer, "tokenize", fail)
    monkeypatch.setattr(tokenizer, "_tokenize_raw", fail)
    assert parse_matchspec("isolation-check 1.0").version == "1.0"
