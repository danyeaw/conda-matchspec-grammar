"""MatchSpec parsers for CEP 29.

Two front ends share the assembly rules in :mod:`conda_matchspec_grammar.assembly`:
:mod:`conda_matchspec_grammar.matchspec` is a handwritten tokenizer and
recursive-descent parser, and :mod:`conda_matchspec_grammar.lark_parser` drives
the LALR grammar in ``matchspec.lark``. Importing this package does not build a
parser.
"""
