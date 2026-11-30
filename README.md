## conda MatchSpec grammar

[CEP 29](https://conda.org/learn/ceps/cep-0029) defines conda's
MatchSpec syntax. This repository contains a Lark grammar and a standalone
recursive-descent parser:

- `conda_matchspec_grammar/matchspec.lark`: a [Lark](https://github.com/lark-parser/lark)
  grammar for MatchSpec strings and bracket fields.
- `conda_matchspec_grammar/matchspec.py`: a tokenizer and recursive-descent
  parser. It parses the channel/subdir group, positional
  `name [version [build]]`, and trailing `[key=value, ...]` group into a
  `MatchSpec` named tuple. It leaves version expressions as strings; handling
  them with `VersionSpec` is out of scope.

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

- Version expressions stay verbatim; the parser checks for balanced parentheses
  and incomplete trailing operators. `VersionSpec` interpretation is out of
  scope.
- `name=1.0` becomes fuzzy equality with version `=1.0`, while
  `name=1.0=build` stays exact.
- The parser promotes bracket `version`, `build`, `channel`, and `subdir` pairs
  to the named-tuple fields. Other pairs stay in `brackets`.
- A build containing whitespace, `=`, `,`, `|`, `[`, `]`, `(`, or `)` is
  rejected.
- The parser caches immutable fields by input string, then returns a new
  `MatchSpec` and `brackets` dict on each call.

### Usage

```python
from conda_matchspec_grammar.matchspec import parse_matchspec

parse_matchspec("conda-forge/linux-64::numpy>=1.20,<2")
# MatchSpec(channel='conda-forge', subdir='linux-64', name='numpy',
#           version='>=1.20,<2', build=None, brackets={})
```

### Tests

Run the suite with `pytest`. The `tests/data` directory contains four lists of
specs: those conda 25.7 accepts and rejects, plus cases the list's author thinks
conda gets wrong in each direction. `tests/test_grammar_data.py` runs the
handwritten parser against these lists. Known divergences are strict xfails, so
pytest fails if one starts passing.
