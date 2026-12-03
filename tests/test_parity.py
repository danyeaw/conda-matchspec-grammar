"""All MatchSpec front ends must agree on accept/reject decisions and fields.

The handwritten PEG parser in ``parsers/handwritten_peg`` is the baseline. This
module runs it, the two Lark front ends, the regex front end, and the
parsimonious, TatSu, Pegen, and PEG codegen front ends over the corpus and all
four data files and compares the results field by field, including the brackets
dict.
"""

from collections.abc import Callable

import pytest

from conda_matchspec_grammar.assembly import InvalidMatchSpec, MatchSpec
from conda_matchspec_grammar.parsers.handwritten_peg import (
    parse_matchspec as parse_with_handwritten_peg,
)
from conda_matchspec_grammar.parsers.lark_contextual_lexer import (
    parse_matchspec as parse_with_lark_contextual_lexer,
)
from conda_matchspec_grammar.parsers.lark_custom_lexer import (
    parse_matchspec as parse_with_lark_custom_lexer,
)
from conda_matchspec_grammar.parsers.parsimonious import (
    parse_matchspec as parse_with_parsimonious,
)
from conda_matchspec_grammar.parsers.peg_codegen import (
    parse_matchspec as parse_with_peg_codegen,
)
from conda_matchspec_grammar.parsers.pegen import parse_matchspec as parse_with_pegen
from conda_matchspec_grammar.parsers.regex import parse_matchspec as parse_with_regex
from conda_matchspec_grammar.parsers.tatsu import parse_matchspec as parse_with_tatsu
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
def test_lark_custom_lexer_agrees_with_handwritten_peg(spec: str) -> None:
    assert _result(parse_with_lark_custom_lexer, spec) == _result(
        parse_with_handwritten_peg, spec
    )


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_regex_agrees_with_handwritten_peg(spec: str) -> None:
    assert _result(parse_with_regex, spec) == _result(
        parse_with_handwritten_peg, spec
    )


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_lark_contextual_lexer_agrees_with_handwritten_peg(spec: str) -> None:
    assert _result(parse_with_lark_contextual_lexer, spec) == _result(
        parse_with_handwritten_peg, spec
    )


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_parsimonious_agrees_with_handwritten_peg(spec: str) -> None:
    assert _result(parse_with_parsimonious, spec) == _result(
        parse_with_handwritten_peg, spec
    )


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_tatsu_agrees_with_handwritten_peg(spec: str) -> None:
    assert _result(parse_with_tatsu, spec) == _result(
        parse_with_handwritten_peg, spec
    )


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_pegen_agrees_with_handwritten_peg(spec: str) -> None:
    assert _result(parse_with_pegen, spec) == _result(
        parse_with_handwritten_peg, spec
    )


@pytest.mark.parametrize("spec", ALL_SPECS, ids=ALL_SPECS)
def test_peg_codegen_agrees_with_handwritten_peg(spec: str) -> None:
    assert _result(parse_with_peg_codegen, spec) == _result(
        parse_with_handwritten_peg, spec
    )


@pytest.mark.parametrize("case", CORPUS, ids=[case.spec for case in CORPUS])
@pytest.mark.parametrize(
    "parse",
    [
        parse_with_lark_custom_lexer,
        parse_with_regex,
        parse_with_lark_contextual_lexer,
        parse_with_parsimonious,
        parse_with_tatsu,
        parse_with_pegen,
        parse_with_peg_codegen,
    ],
    ids=[
        "lark_custom_lexer",
        "regex",
        "lark_contextual_lexer",
        "parsimonious",
        "tatsu",
        "pegen",
        "peg_codegen",
    ],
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
