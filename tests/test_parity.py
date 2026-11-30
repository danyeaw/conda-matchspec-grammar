"""Both MatchSpec front ends must accept, reject, and produce the same fields.

The handwritten parser in ``matchspec.py`` is the reference. This module runs it
and the LALR front end over the corpus and all four data files and compares the
results field by field, including the brackets dict.
"""

from collections.abc import Callable

import pytest

from conda_matchspec_grammar.assembly import MatchSpec
from conda_matchspec_grammar.lark_parser import parse_matchspec as parse_with_lark
from conda_matchspec_grammar.matchspec import InvalidMatchSpec
from conda_matchspec_grammar.matchspec import parse_matchspec as parse_with_parser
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
def test_front_ends_agree(spec: str) -> None:
    assert _result(parse_with_lark, spec) == _result(parse_with_parser, spec)


@pytest.mark.parametrize("case", CORPUS, ids=[case.spec for case in CORPUS])
def test_lark_keeps_corpus_expectations(case: Case) -> None:
    if case.expected is None:
        with pytest.raises(InvalidMatchSpec) as raised:
            parse_with_lark(case.spec)
        assert case.error is not None
        assert case.error in str(raised.value)
    else:
        assert parse_with_lark(case.spec) == case.expected
