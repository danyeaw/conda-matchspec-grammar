"""Uncached parser callables used by the benchmarks.

The single-pass reference parser, regex, parsimonious, TatSu, Pegen, and fast PEG
front ends cache parse results, so the benchmarks call their private
``_parse_uncached`` functions instead of the public wrappers.
"""

from conda_matchspec_grammar import (
    fast_peg_parser,
    lark_parser,
    matchspec,
    parsimonious_parser,
    pegen_parser,
    pure_lark_parser,
    regex_parser,
    tatsu_parser,
)

PARSERS = {
    "recursive": matchspec._parse_uncached,
    "fast_peg": fast_peg_parser._parse_uncached,
    "regex": regex_parser._parse_uncached,
    "lalr": lark_parser.parse_matchspec,
    "pure": pure_lark_parser.parse_matchspec,
    "parsimonious": parsimonious_parser._parse_uncached,
    "pegen": pegen_parser._parse_uncached,
    "tatsu": tatsu_parser._parse_uncached,
}
