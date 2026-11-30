"""MatchSpec parse corpus with CEP 29 expectations and conda oracle output.

Each case records the spec, the expected parse per CEP 29, conda 26.10.0's
canonical output, and the disposition of any divergence. The oracle values
were produced with ``conda.models.match_spec._parse_spec_str_v3`` and
``str(MatchSpec(spec))`` from conda 26.10.0.
"""

from typing import NamedTuple

from conda_matchspec_grammar.matchspec import MatchSpec


class Case(NamedTuple):
    spec: str
    group: str
    expected: MatchSpec | None
    error: str | None
    oracle: str
    disposition: str


CORPUS: tuple[Case, ...] = (
    Case(
        spec="foo 1.0 py27_0",
        group="cep29",
        expected=MatchSpec(None, None, "foo", "1.0", "py27_0", {}),
        error=None,
        oracle="foo==1.0=py27_0",
        disposition="match: same name, version, and build.",
    ),
    Case(
        spec="foo=1.0=py27_0",
        group="cep29",
        expected=MatchSpec(None, None, "foo", "1.0", "py27_0", {}),
        error=None,
        oracle="foo==1.0=py27_0",
        disposition="match: same name, version, and build.",
    ),
    Case(
        spec="conda-forge::foo[version=1.0.*]",
        group="cep29",
        expected=MatchSpec("conda-forge", None, "foo", "1.0.*", None, {}),
        error=None,
        oracle="conda-forge::foo=1.0",
        disposition="match: same channel and version; CEP 29 keeps the raw 1.0.*.",
    ),
    Case(
        spec="conda-forge/linux-64::foo>=1.0",
        group="cep29",
        expected=MatchSpec("conda-forge", "linux-64", "foo", ">=1.0", None, {}),
        error=None,
        oracle="conda-forge/linux-64::foo[version='>=1.0']",
        disposition="match: same channel, subdir, and version.",
    ),
    Case(
        spec="*/linux-64::foo>=1.0",
        group="cep29",
        expected=MatchSpec("*", "linux-64", "foo", ">=1.0", None, {}),
        error=None,
        oracle="foo[subdir=linux-64,version='>=1.0']",
        disposition="match: same subdir and version; conda drops the '*' channel.",
    ),
    Case(
        spec="* >=3,(<4|<5)",
        group="issue-15654",
        expected=MatchSpec(None, None, "*", ">=3,(<4|<5)", None, {}),
        error=None,
        oracle="InvalidMatchSpec: version '>=3,' cannot be joined",
        disposition=(
            "intentional divergence: conda truncates the version at the space; "
            "CEP 29 keeps the full balanced expression (#15654)."
        ),
    ),
    Case(
        spec="numpy >=1.8,(<2|>=1.7.1)",
        group="issue-15654",
        expected=MatchSpec(None, None, "numpy", ">=1.8,(<2|>=1.7.1)", None, {}),
        error=None,
        oracle="InvalidMatchSpec: version '>=1.8,' cannot be joined",
        disposition=("intentional divergence: conda truncates at the space (#15654)."),
    ),
    Case(
        spec="python (>=3.8,<3.10)|(>=3.11,<3.13)",
        group="issue-15654",
        expected=MatchSpec(
            None, None, "python", "(>=3.8,<3.10)|(>=3.11,<3.13)", None, {}
        ),
        error=None,
        oracle="InvalidMatchSpec: version '(>=3.8,<3.10)|' cannot be joined",
        disposition=("intentional divergence: conda truncates at the space (#15654)."),
    ),
    Case(
        spec="mypkg 1.2.3 py310,*gpu*",
        group="issue-15385",
        expected=None,
        error="invalid build",
        oracle="mypkg[version='1.2.3py310,*gpu*']",
        disposition=(
            "intentional divergence: conda folds a comma-containing build into "
            "the version; CEP 29 rejects the invalid build (#15385)."
        ),
    ),
    Case(
        spec="mypkg 1.2.3 py310|*gpu*",
        group="issue-15385",
        expected=None,
        error="invalid build",
        oracle="mypkg[version='1.2.3py310|*gpu*']",
        disposition=(
            "intentional divergence: conda folds a pipe-containing build into "
            "the version; CEP 29 rejects the invalid build (#15385)."
        ),
    ),
    Case(
        spec="numpy==^((?!rc).)*$",
        group="issue-6965",
        expected=MatchSpec(None, None, "numpy", "==^((?!rc).)*$", None, {}),
        error=None,
        oracle="PatternError from version '^(*$'",
        disposition=(
            "intentional divergence: conda mangles the regex around its "
            "parentheses; CEP 29 keeps the balanced version expression (#6965)."
        ),
    ),
    Case(
        spec="mypkg 1.2.3 PY310",
        group="issue-15988",
        expected=MatchSpec(None, None, "mypkg", "1.2.3", "PY310", {}),
        error=None,
        oracle="mypkg==1.2.3=PY310",
        disposition=(
            "match at the parse layer: the build is preserved verbatim. "
            "Case-insensitive matching is out of scope (#15988)."
        ),
    ),
)

NEGATIVE_CASES: tuple[str, ...] = (
    "foo 1.0 (>=2",
    "foo 1.0 )",
    "foo 1.0 >=3,(<4|<5",
    "foo 1.0, <2",
    "foo 1.0 py27_0 extra",
    "foo[version=1.0",
    "foo[]",
    "foo[version]",
    "foo[version=]",
    "foo[version=1.0][build=x]",
    "foo[version=1.0,version=2.0]",
    "foo[version='1.0]",
    "foo 1.0 py27_0=",
    "foo=",
    "foo=1.0=",
    "conda-forge ::foo",
    "conda-forge:: foo",
    "",
)
