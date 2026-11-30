"""MatchSpec parsers for CEP 29.

Three front ends share the assembly rules in
:mod:`conda_matchspec_grammar.assembly`: :mod:`conda_matchspec_grammar.matchspec`
is a handwritten tokenizer and recursive-descent parser,
:mod:`conda_matchspec_grammar.lark_parser` drives the LALR grammar in
``matchspec.lark``, and :mod:`conda_matchspec_grammar.regex_parser` extracts the
same pieces with compiled regular expressions. Importing this package does not
build a parser.
"""
