## conda MatchSpec grammar

[CEP 29](https://conda.org/learn/ceps/cep-0029) defines conda's
MatchSpec syntax. This repository contains three parsers that share one
normalization layer:

- `conda_matchspec_grammar/matchspec.py`: a tokenizer and recursive-descent
  parser. It is the reference implementation.
- `conda_matchspec_grammar/lark_parser.py`: a Lark front end that drives
  `conda_matchspec_grammar/matchspec.lark` in LALR mode through a custom lexer.
- `conda_matchspec_grammar/regex_parser.py`: a regex-driven front end that
  extracts the same fields with compiled regular expressions.
- `conda_matchspec_grammar/assembly.py`: the field validation, fuzzy `=`
  promotion, channel/subdir split, and bracket promotion all three parsers use.

All three return the same `MatchSpec` named tuple. Version expressions stay
uninterpreted strings, and `[key=value]` pairs other than `channel`, `subdir`,
`version`, and `build` stay in `brackets`.

Whitespace separates fields, and `#` starts a comment. Bracket values can use
single or double quotes.

### Grammar

```text
matchspec    -> [ channel_group '::' ] package [ brackets ]
channel_group -> channel [ '/' subdir ]
package      -> name [ version_part ]
version_part -> version_expr [ (' ' | '=') build ]
version_expr -> or_expr
or_expr      -> and_expr ('|' and_expr)*
and_expr     -> clause (',' clause)*
clause       -> [ version_op ] version_literal
              | '(' or_expr ')'
version_op   -> '==' | '!=' | '~=' | '<=' | '>=' | '<' | '>' | '='
name         -> name_char+
name_char    -> letter | digit | '_' | '.' | '-' | '*'
build        -> build_char+
build_char   -> ? any char except whitespace, '=', ',', '|', '[', ']', '(', ')' ?
brackets     -> '[' kv ( (',' | ' ')? kv )* ']'
kv           -> key '=' ( quoted | bare )
quoted       -> "'" ... "'" | '"' ... '"'
```

`channel` is a channel name, URL, or glob. `subdir` is a known subdir
identifier or `*`.

- Version expressions stay verbatim; the parsers check for balanced parentheses
  and incomplete trailing operators. `VersionSpec` interpretation is out of
  scope.
- `name=1.0` becomes fuzzy equality with version `=1.0`, while
  `name=1.0=build` stays exact.
- The parsers promote bracket `version`, `build`, `channel`, and `subdir` pairs
  to the named-tuple fields. Other pairs stay in `brackets`.
- A positional build containing whitespace, `=`, `,`, `|`, `[`, `]`, `(`, or
  `)` is rejected. Builds promoted from brackets are not re-validated.
- The handwritten and regex parsers cache immutable fields by input string, then
  return a new `MatchSpec` and `brackets` dict on each call.

### The LALR front end

`matchspec.lark` declares every terminal and is built with `parser="lalr"`. The
terminals come from `MatchSpecLexer`, which wraps the same `tokenize()` the
handwritten parser uses, so quoting, escapes, comments, and the `::` channel
group behave the same in both parsers.

The grammar keeps whitespace as a token because MatchSpec gives it meaning:
`foo ==1.2.*` is accepted while `foo == 1.2.*` is not. The lexer also normalizes
the token stream before parsing:

- leading and trailing whitespace is dropped;
- the token run before the first `::` becomes one `CHANNEL` token, with the same
  whitespace rejections as the handwritten parser;
- runs of commas and spaces between bracket items become a single `COMMA`, and
  whitespace immediately before `[` is dropped.

After parsing, `MatchSpecTransformer` joins the field atoms and passes the raw
pieces to `assembly.build_matchspec()`.

### The regex front end

`regex_parser.py` follows the structure of conda's own regex pipeline, adapted to
the CEP 29 language. It strips the comment, splits the first unquoted `::`
channel group, and splits the first unquoted `[...]` section. Compiled regular
expressions then tokenize the package text and the bracket body with the same
token kinds the handwritten tokenizer produces, so the whitespace-sensitive
separator rules (`foo ==1.2` is accepted while `foo == 1.2` is not) and the
quoted-value rules match the reference parser. Raw pieces go to the same
`assembly.build_matchspec()` call as the other front ends.

Quote-aware scanning is shared between comment stripping, channel detection, and
bracket detection, so a quoted `]`, `#`, or `::` never ends a section.

### Usage

```python
from conda_matchspec_grammar.matchspec import parse_matchspec

parse_matchspec("conda-forge/linux-64::numpy>=1.20,<2")
# MatchSpec(channel='conda-forge', subdir='linux-64', name='numpy',
#           version='>=1.20,<2', build=None, brackets={})
```

The other front ends expose the same function:

```python
from conda_matchspec_grammar.lark_parser import parse_matchspec
from conda_matchspec_grammar.regex_parser import parse_matchspec
```

All three raise `conda_matchspec_grammar.assembly.InvalidMatchSpec` for invalid
input.

### Tests

Run the suite with `pytest`. `pytest.ini` restricts the default run to `tests`,
so the benchmarks are not collected. The `tests/data` directory contains four
lists of specs: those conda 25.7 accepts and rejects, plus cases the list's
author thinks conda gets wrong in each direction. `tests/test_grammar_data.py`
runs the handwritten parser against these lists, with known divergences as
strict xfails. `tests/test_parity.py` runs all three parsers over the corpus and
all four data files and requires identical accept/reject decisions and fields.
`tests/test_lark_parser.py` covers the lexer, the LALR grammar, and error
wrapping. `tests/test_regex_parser.py` covers the section scanners and the regex
front end.

### Benchmarks

`benchmarks/` builds one deterministic, de-duplicated pool from the corpus, the
negative cases, all four data files, and 500 generated specs. Run the
correctness guard and the comparison table with:

```text
pytest benchmarks
```

To print only the timing table:

```text
pytest benchmarks -m benchmark --benchmark-only
```

`--benchmark-only` skips the correctness guard, so run `pytest benchmarks` when
you want the three-way comparison and the timings in one pass.

Add `--benchmark-json=.benchmark/results.json` (ignored by git) to keep the raw
results. The LALR entry includes a one-time grammar construction on first use. It
also does work the other front ends do not: the lexer rebuilds the token stream
through four normalization passes, converts every token into a `lark.Token` with
source positions, builds a parse tree, and then walks that tree again in
`MatchSpecTransformer`. The grammar itself is a small part of the cost.

