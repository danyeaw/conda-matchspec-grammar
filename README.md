## conda MatchSpec grammar

[CEP 29](https://conda.org/learn/ceps/cep-0029) defines conda's
MatchSpec syntax. This repository contains nine parsers under
`conda_matchspec_grammar/parsers/`. They return the same `MatchSpec`, and eight
share one normalization layer:

| Parser | Front end | Grammar / source | Notes |
| --- | --- | --- | --- |
| `handwritten_peg` | Handwritten, single-pass, character-level PEG | `parser.py` | Baseline the other front ends are compared against |
| `lark_custom_lexer` | Lark LALR with a custom lexer | `grammar.lark` | Uses the shared `tokenize()` |
| `lark_contextual_lexer` | Lark LALR with Lark's generated contextual lexer | `grammar.lark` | Grammar-only, with no Python token rewriting |
| `regex` | Compiled regular expressions | `parser.py` | Follows conda's own regex pipeline |
| `parsimonious` | Scannerless PEG, interpretive | `grammar.peg` | Parses raw text with no separate lexer |
| `tatsu` | Scannerless PEG, packrat | `grammar.tatsu` | Compiled by TatSu |
| `pegen` | Token-level PEG | `grammar.pegen` (compiled to `generated.py`) | Generated ahead of time with `python -m pegen` |
| `peg_codegen` | Scannerless PEG, generated | `generated.py` (from `parsimonious/grammar.peg`) | No parser-library dependency |
| `rattler` | py-rattler wrapper | `parser.py` | Returns rattler's normalized fields |

Two shared modules sit beside the parser directories. `tokenizer.py` is the
lexer used by the custom-lexer Lark, regex, and Pegen front ends.
`assembly.py` holds the field validation, fuzzy `=` promotion, channel/subdir
split, and bracket promotion that the other eight parsers use.

All nine return the same `MatchSpec` named tuple. Version expressions stay
uninterpreted strings, and `[key=value]` pairs other than `channel`, `subdir`,
`version`, and `build` stay in `brackets`.

Whitespace separates fields, and `#` starts a comment. Bracket values can use
single or double quotes.

### Grammar

```text
matchspec   = ws? channel? package brackets? ws? comment? end  # whole spec
channel     = channel_atom+ "::" / "::"                        # conda-forge/linux-64::
channel_atom = text / string / "/"                             # conda-forge / linux-64

package     = name version?                                    # numpy>=1.21,<2=py312*
name        = ~r"[A-Za-z0-9_.\-*]+"                            # numpy
version     = fuzzy / spaced / direct                          # >=1.21,<2
fuzzy       = eq version_field build?                          # numpy=1.21
spaced      = ws version_field? build?                         # numpy >=1.21,<2
direct      = operator field_atom* build?                      # >=1.21,<2=py312*
version_field = eq? field_atom+                                # >=1.21,<2
build       = (eq / ws) build_field                            # =py312*
build_field = eq? field_atom+                                  # py312*
operator    = "==" / "~=" / "!=" / "<=" / ">=" / "<" / ">"     # >=
eq          = "=" !"="                                         # bare =

brackets    = "[" separator? bracket_item (separator bracket_item)* separator? "]"
bracket_item = key eq value                                    # build=py312
key         = key_atom+                                        # build
value       = value_atom+                                      # py312

field_atom  = text / string / "/" / "(" / ")" / "," / "|" / "]"
            / operator / one_char_op
key_atom    = text / string / "/" / "(" / ")" / "|" / operator / one_char_op
value_atom  = text / string / "/" / "(" / ")" / "|" / "[" / "="
            / operator / one_char_op
one_char_op = "<" / ">" / "!" / "~"

text        = ~r"(?:[^#/\[\](),|<>!~='\"\s:]|:(?!:))+"         # numpy, py312*
string      = ~r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\""       # "quoted value"
ws          = ~r"[ \t\r\n]+"                                   # separating whitespace
separator   = ~r"[ \t\r\n,]+"                                  # spaces and/or commas
comment     = ~r"#[\s\S]*"                                     # trailing # comment
end         = !~r"[\s\S]"                                      # end of input
```

`channel` is a channel name, URL, or glob. `subdir` is a known subdir
identifier or `*`; the shared assembly step splits a trailing
`/subdir` off the channel after parsing.

- Version expressions stay verbatim; the parsers check for balanced parentheses
  and incomplete trailing operators. `VersionSpec` interpretation is out of
  scope.
- `name=1.0` becomes fuzzy equality with version `=1.0`, while
  `name=1.0=build` stays exact.
- The parsers promote bracket `version`, `build`, `channel`, and `subdir` pairs
  to the named-tuple fields. Other pairs stay in `brackets`.
- A positional build containing whitespace, `=`, `,`, `|`, `[`, `]`, `(`, or
  `)` is rejected. Builds promoted from brackets are not re-validated.
- The handwritten PEG parser and the regex parser cache immutable fields
  by input string, then return a new `MatchSpec` and `brackets` dict on each
  call.

### The custom-lexer Lark front end

`parsers/lark_custom_lexer/grammar.lark` declares every terminal and is built
with `parser="lalr"`. The terminals come from `MatchSpecLexer`, which wraps the
shared `tokenize()` in `tokenizer.py`, so quoting, escapes, comments, and the
`::` channel group behave the same as in the handwritten PEG parser.

The grammar keeps whitespace as a token because MatchSpec gives it meaning:
`foo ==1.2.*` is accepted while `foo == 1.2.*` is not. The lexer also normalizes
the token stream before parsing:

- leading and trailing whitespace is dropped;
- the token run before the first `::` becomes one `CHANNEL` token, with the same
  whitespace rejections as the handwritten PEG parser;
- runs of commas and spaces between bracket items become a single `COMMA`, and
  whitespace immediately before `[` is dropped.

After parsing, `MatchSpecTransformer` joins the field atoms and passes the raw
pieces to `assembly.build_matchspec()`. The shared actions live in
`parsers/lark_actions.py`, which the contextual-lexer front end also uses.

### The contextual-lexer Lark front end

The contextual-lexer front end uses
`parsers/lark_contextual_lexer/grammar.lark`, which declares every terminal.
Lark builds both the LALR parser and its contextual lexer from that file, and no
Python code rewrites the token stream. Three terminals do the work the custom
lexer does in Python:

- `COMMENT` absorbs the whitespace and text of a trailing `# ...` comment;
- `TRAILING_WS` is anchored with `\Z`, so trailing whitespace is a distinct
  token from the whitespace that introduces a version or a build;
- `SEPARATOR` matches one whole run of spaces and/or commas inside brackets,
  so the bracket rules stay LR(1) and avoid unbounded lookahead.

The version and build rules consume whitespace before a bracket section, so
there is no separate pass. After parsing, `PureMatchSpecTransformer` (unquoting
quoted atoms) hands the raw pieces to the same `assembly.build_matchspec()` call
as the other front ends.

Channel atoms are limited to text, slashes, and quoted strings. The contextual
grammar rejects channels that contain operators or brackets, such as
`a=1::pkg`, even though the handwritten PEG parser accepts them. No such channel
appears in the test pool.

### The regex front end

`parsers/regex/parser.py` follows the structure of conda's own regex pipeline,
adapted to the CEP 29 language. It strips the comment, splits the first unquoted
`::` channel group, and splits the first unquoted `[...]` section. Compiled
regular expressions then tokenize the package text and the bracket body with the
same token kinds `tokenizer.py` produces, so the whitespace-sensitive separator
rules (`foo ==1.2` is accepted while `foo == 1.2` is not) and the quoted-value
rules match the handwritten PEG parser. Raw pieces go to the same
`assembly.build_matchspec()` call as the other front ends.

Quote-aware scanning is shared between comment stripping, channel detection, and
bracket detection, so a quoted `]`, `#`, or `::` never ends a section.

### The parsimonious front end

`parsers/parsimonious/grammar.peg` is a scannerless PEG grammar ported from
`parsers/lark_contextual_lexer/grammar.lark`. Whitespace, comments, and bracket
separator runs are grammar rules, so `parsimonious` parses the raw string
directly with no separate lexer. Ordered choice requires explicit care: `eq` is
`"=" !"="`, so a directly attached `==` starts a version instead of being read
as a fuzzy `=` separator.

A `NodeVisitor` unquotes string atoms, flattens the repetitive bracket items,
and passes the same raw pieces to `assembly.build_matchspec()` as the other
front ends. The grammar is compiled once and cached, and the public wrapper
caches immutable fields by input string, returning a fresh `MatchSpec` and
`brackets` dict on every call.

### The TatSu front end

`parsers/tatsu/grammar.tatsu` expresses the same language in TatSu's EBNF-style
PEG syntax with `@@whitespace :: None`, so TatSu never skips significant
whitespace. TatSu compiles the grammar into a packrat parser, builds an AST, and
applies `TatSuMatchSpecSemantics`, which unquotes strings and passes the raw
pieces to the shared assembly step. The compiled parser is reused across calls
and the public wrapper uses the same `lru_cache` API as the other front ends.

### The Pegen front end

`parsers/pegen/grammar.pegen` is a token-level PEG port of the rules in
`parsers/parsimonious/grammar.peg` and
`parsers/lark_contextual_lexer/grammar.lark`. It is compiled ahead of time with
`python -m pegen`, and the generated `GeneratedParser` class lives in
`parsers/pegen/generated.py`. `MatchSpecTokenizer` feeds that parser from the
shared tokenizer in `tokenizer.py`: text becomes `NAME`, whitespace becomes
`NEWLINE`, quoted strings become `STRING`, and operators and punctuation become
`OP` tokens whose string is the literal punctuation. Whitespace is never
skipped, so the grammar preserves the distinction between `foo ==1.2.*` and
`foo == 1.2.*`.

The grammar's semantic actions unquote string atoms, join the field pieces, and
call `assembly.build_matchspec()`, so validation and normalization stay shared.
Regenerate the parser after editing the grammar with:

```text
python -m pegen -q -o conda_matchspec_grammar/parsers/pegen/generated.py conda_matchspec_grammar/parsers/pegen/grammar.pegen
```

### The PEG codegen front end

`tools/build_peg_codegen_parser.py` generates
`parsers/peg_codegen/generated.py` from the scannerless
`parsers/parsimonious/grammar.peg` grammar. It reads the rule and expression tree
through `parsimonious` at build time; the generated module uses only the
standard library and the package's own modules. Each grammar rule becomes a
method of `PegCodegenParser` with direct control flow, so terminals are
`str.startswith` checks or precompiled regular expressions, ordered choices
save and restore `pos`, and repetitions are `while` loops with a progress
guard.

The generator also specializes the hot paths. Atom rules dispatch on the first
character, textual terminals use a stop-character scan, and whitespace and
separators use short loops. The semantic actions live in
`parsers/peg_codegen/actions.py`; they port the parsimonious visitor and call the
shared `assembly.build_matchspec()`.

Regenerate the parser after editing the grammar with:

```text
python -m tools.build_peg_codegen_parser
```

The generated file is checked in. `tests/test_peg_codegen_parser.py` regenerates
it in memory, compares the result, and checks that its imports contain no parser
library.

### Usage

```python
from conda_matchspec_grammar.parsers.handwritten_peg import parse_matchspec

parse_matchspec("conda-forge/linux-64::numpy>=1.20,<2")
# MatchSpec(channel='conda-forge', subdir='linux-64', name='numpy',
#           version='>=1.20,<2', build=None, brackets={})
```

The other front ends expose the same function:

```python
from conda_matchspec_grammar.parsers.lark_contextual_lexer import parse_matchspec
from conda_matchspec_grammar.parsers.lark_custom_lexer import parse_matchspec
from conda_matchspec_grammar.parsers.parsimonious import parse_matchspec
from conda_matchspec_grammar.parsers.peg_codegen import parse_matchspec
from conda_matchspec_grammar.parsers.pegen import parse_matchspec
from conda_matchspec_grammar.parsers.rattler import parse_matchspec
from conda_matchspec_grammar.parsers.regex import parse_matchspec
from conda_matchspec_grammar.parsers.tatsu import parse_matchspec
```

All nine raise `conda_matchspec_grammar.assembly.InvalidMatchSpec` for invalid
input. The handwritten PEG parser shows the Python-style location and caret line
first, then the headline, a cause sentence, and `(hint_code)` next steps. It adds
parser-level guidance; the other eight do not. Validation guidance from
`assembly.py` applies to the other eight parsers.

### Tests

Run the suite with `pytest`. `pytest.ini` restricts the default run to `tests`,
so the benchmarks are not collected. The `tests/data` directory contains four
lists of specs: those conda 25.7 accepts and rejects, plus cases the list's
author thinks conda gets wrong in each direction. `tests/test_grammar_data.py`
runs the handwritten PEG parser against these lists, with known
divergences as strict xfails. `tests/test_parity.py` runs all eight parsers over
the corpus and all four data files and requires identical accept/reject decisions
and fields.
`tests/test_lark_custom_lexer.py` covers the custom lexer, the LALR grammar, and
error wrapping. `tests/test_lark_contextual_lexer.py` covers the contextual
grammar's parser construction, whitespace significance, channels, and bracket
separators. `tests/test_regex_parser.py` covers the section scanners and the
regex front end. `tests/test_parsimonious_parser.py`,
`tests/test_tatsu_parser.py`, `tests/test_pegen_parser.py`, and
`tests/test_peg_codegen_parser.py` cover the PEG grammars, including the fuzzy
`=` versus `==` distinction, quoted delimiters, bracket separator runs, cache
freshness, and generated-file freshness.

### Benchmarks

`benchmarks/` builds one deterministic, de-duplicated pool from the corpus, the
negative cases, all four data files, and 500 generated specs. The correctness
guard compares the eight assembly-based parsers; the timings cover all nine. Run
both with:

```text
pytest benchmarks
```

To print only the timing table:

```text
pytest benchmarks -m benchmark --benchmark-only
```

`--benchmark-only` skips the correctness guard, so run `pytest benchmarks` when
you want the nine-way comparison and the timings in one pass.

Add `--benchmark-json=.benchmark/results.json` (ignored by git) to keep the raw
results. The custom-lexer Lark front end includes a one-time grammar
construction on first use. It also does work the other front ends do not: the
lexer rebuilds the token stream through four normalization passes, converts every
token into a `lark.Token` with source positions, builds a parse tree, and then
walks that tree again in `MatchSpecTransformer`. The grammar itself is a small
part of the cost.

The contextual-lexer front end uses Lark's generated contextual lexer and a
larger parse table than the custom-lexer grammar. It also builds a parse tree and
walks it through `PureMatchSpecTransformer`.

Parsimonious and TatSu compile their grammar on first use and then build a parse
tree (parsimonious) or an AST (TatSu) and walk it with a visitor or semantics
class. Parsimonious is interpretive, but in this scannerless configuration TatSu
is the slowest parser: its packrat parser and per-rule AST machinery cost more
than parsimonious's single tree walk. The result is specific to these grammars
and may not hold for other grammars. The Pegen parser is generated ahead of
time, so it has no compile step; benchmark warm-up absorbs the one-time compile
for the other two.

The PEG codegen parser is generated ahead of time and runs each rule as direct
Python control flow, without a parse tree, visitor, or parser runtime. Its
benchmark cost is the scannerless matcher plus the shared assembly step.

### Error messages

The handwritten PEG parser reports failures with a location, caret, cause, and
next steps:

```text
>>> parse_matchspec("foo[]")
  File "<matchspec>", line 1, column 5
    foo[]
        ^
InvalidMatchSpec: empty bracket section

Cause: A bracket section must contain at least one key=value pair.
Next steps:
  - (add_bracket_item) add an entry, e.g. 'foo[build=py312_0]', or remove '[]'

>>> parse_matchspec("conda-forge ::foo")
  File "<matchspec>", line 1, column 12
    conda-forge ::foo
               ^
InvalidMatchSpec: whitespace in the channel group

Cause: No whitespace is allowed around the '::' channel separator.
Next steps:
  - (remove_channel_whitespace) write `conda-forge::numpy` with no spaces around `::`
```
