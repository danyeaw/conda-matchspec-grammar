"""Uncached parser callables used by the benchmarks.

Both the recursive-descent and regex front ends cache parse results, so the
benchmarks call their private ``_parse_uncached`` functions instead of the
public wrappers.
"""

from conda_matchspec_grammar import lark_parser, matchspec, regex_parser

PARSERS = {
    "recursive": matchspec._parse_uncached,
    "lalr": lark_parser.parse_matchspec,
    "regex": regex_parser._parse_uncached,
}
