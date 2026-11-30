"""MatchSpec parsers for CEP 29.

Four front ends share the assembly rules in
:mod:`conda_matchspec_grammar.assembly`: :mod:`conda_matchspec_grammar.matchspec`
is a handwritten tokenizer and recursive-descent parser,
:mod:`conda_matchspec_grammar.lark_parser` drives the LALR grammar in
``matchspec.lark`` through a custom lexer,
:mod:`conda_matchspec_grammar.pure_lark_parser` drives the LALR grammar in
``matchspec_pure.lark`` with Lark's generated contextual lexer, and
:mod:`conda_matchspec_grammar.regex_parser` extracts the same pieces with
compiled regular expressions. Importing this package does not build a parser.
"""
