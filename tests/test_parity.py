"""All MatchSpec front ends must agree on accept/reject decisions and fields.

The single-pass reference parser in ``matchspec.py`` is the reference. This
module runs it, the LALR front end, the regex front end, the pure-grammar LALR
front end, and the parsimonious, TatSu, Pegen, and fast PEG front ends over the
corpus and all four data files and compares the results field by field, including
the brackets dict.
"""

from collections.abc import Callable

import pytest

from conda_matchspec_grammar.assembly import MatchSpec
from conda_matchspec_grammar.fast_peg_parser import (
    parse_matchspec as parse_with_fast_peg,
)
from conda_matchspec_grammar.lark_parser import parse_matchspec as parse_with_lark
from conda_matchspec_grammar.matchspec import InvalidMatchSpec
from conda_matchspec_grammar.matchspec import parse_matchspec as parse_with_parser
from conda_matchspec_grammar.parsimonious_parser import (
    parse_matchspec as parse_with_parsimonious,
)
from conda_matchspec_grammar.pegen_parser import parse_matchspec as parse_with_pegen
from conda_matchspec_grammar.pure_lark_parser import parse_matchspec as parse_with_pure
from conda_matchspec_grammar.regex_parser import parse_matchspec as parse_with_regex
from conda_matchspec_grammar.tatsu_parser import parse_matchspec as parse_with_tatsu
from tests.corpus import CORPUS, NEGATIVE_CASES, Case
from tests.spec_cases import ACCEPT_FILES, REJECT_FILES, load_specs


def _all_specs() -> list[str]:
    specs = [case.spec for case in CORPUS]
    specs += list(NEGATIVE_CASES)
    for filename in ACCEPT_FILES + REJECT_FILES:
        specs += load_specs(filename)
    return list(dict.fromkeys(specs))


ALL_SPECS = _all_specs()


def _result(parse: Callable[[str], MatchSpec], spec: str) -> MatchSpec | None:
    try:
        return parse(spec)
    except InvalidMatchSpec:
        return None


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_lark_agrees_with_reference(spec: str) -> None:
    assert _result(parse_with_lark, spec) == _result(parse_with_parser, spec)


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_regex_agrees_with_reference(spec: str) -> None:
    assert _result(parse_with_regex, spec) == _result(parse_with_parser, spec)


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_pure_agrees_with_reference(spec: str) -> None:
    assert _result(parse_with_pure, spec) == _result(parse_with_parser, spec)


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_parsimonious_agrees_with_reference(spec: str) -> None:
    assert _result(parse_with_parsimonious, spec) == _result(parse_with_parser, spec)


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_tatsu_agrees_with_reference(spec: str) -> None:
    assert _result(parse_with_tatsu, spec) == _result(parse_with_parser, spec)


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_pegen_agrees_with_reference(spec: str) -> None:
    assert _result(parse_with_pegen, spec) == _result(parse_with_parser, spec)


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_fast_peg_agrees_with_reference(spec: str) -> None:
    assert _result(parse_with_fast_peg, spec) == _result(parse_with_parser, spec)


@pytest.mark.parametrize("case", CORPUS, ids=[case.spec for case in CORPUS])
@pytest.mark.parametrize(
    "parse",
    [
        parse_with_lark,
        parse_with_regex,
        parse_with_pure,
        parse_with_parsimonious,
        parse_with_tatsu,
        parse_with_pegen,
        parse_with_fast_peg,
    ],
    ids=["lalr", "regex", "pure", "parsimonious", "tatsu", "pegen", "fast_peg"],
)
def test_front_ends_keep_corpus_expectations(
    parse: Callable[[str], MatchSpec], case: Case
) -> None:
    if case.expected is None:
        with pytest.raises(InvalidMatchSpec) as raised:
            parse(case.spec)
        assert case.error is not None
        assert case.error in str(raised.value)
    else:
        assert parse(case.spec) == case.expected
