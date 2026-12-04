"""Uncached parser callables used by the benchmarks.

The handwritten PEG, regex, parsimonious, TatSu, Pegen, and PEG codegen front
ends cache parse results, so the benchmarks call their private
``_parse_uncached`` functions instead of the public wrappers. The py-rattler
front end does not cache, so its public wrapper is used directly.
"""

from conda_matchspec_grammar.parsers.handwritten_peg.parser import (
    _parse_uncached as parse_handwritten_peg,
)
from conda_matchspec_grammar.parsers.lark_contextual_lexer import (
    parse_matchspec as parse_lark_contextual_lexer,
)
from conda_matchspec_grammar.parsers.lark_custom_lexer import (
    parse_matchspec as parse_lark_custom_lexer,
)
from conda_matchspec_grammar.parsers.parsimonious.parser import (
    _parse_uncached as parse_parsimonious,
)
from conda_matchspec_grammar.parsers.peg_codegen.parser import (
    _parse_uncached as parse_peg_codegen,
)
from conda_matchspec_grammar.parsers.pegen.parser import (
    _parse_uncached as parse_pegen,
)
from conda_matchspec_grammar.parsers.rattler import parse_matchspec as parse_rattler
from conda_matchspec_grammar.parsers.regex.parser import _parse_uncached as parse_regex
from conda_matchspec_grammar.parsers.tatsu.parser import _parse_uncached as parse_tatsu

PARSERS = {
    "handwritten_peg": parse_handwritten_peg,
    "peg_codegen": parse_peg_codegen,
    "regex": parse_regex,
    "lark_custom_lexer": parse_lark_custom_lexer,
    "lark_contextual_lexer": parse_lark_contextual_lexer,
    "parsimonious": parse_parsimonious,
    "pegen": parse_pegen,
    "rattler": parse_rattler,
    "tatsu": parse_tatsu,
}
