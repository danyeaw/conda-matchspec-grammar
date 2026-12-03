"""A contextual-lexer Lark front end for MatchSpec, using ``grammar.lark``.

Every terminal is declared in the grammar, so Lark generates both the LALR
parser and its contextual lexer. There is no custom :class:`~lark.lexer.Lexer`
and no Python token-stream rewriting; whitespace, comments, and bracket
separators are handled entirely by terminals and rules. The parse tree is
assembled by the same :class:`~conda_matchspec_grammar.parsers.lark_actions.MatchSpecActions`
mixin as the custom-lexer front end.
"""

import os

from lark import Lark, Transformer, Tree
from lark import Token as LarkToken
from lark.exceptions import UnexpectedInput, VisitError

from ...assembly import InvalidMatchSpec, MatchSpec
from ..lark_actions import MatchSpecActions

GRAMMAR_FILE = os.path.join(os.path.dirname(__file__), "grammar.lark")


def _unquote(raw: str) -> str:
    """Drop the surrounding quotes and resolve one level of ``\\X`` escapes."""
    inner = raw[1:-1]
    result: list[str] = []
    index = 0
    size = len(inner)
    while index < size:
        char = inner[index]
        if char == "\\" and index + 1 < size:
            result.append(inner[index + 1])
            index += 2
        else:
            result.append(char)
            index += 1
    return "".join(result)


class PureMatchSpecTransformer(MatchSpecActions, Transformer):
    """Turn a contextual-lexer parse tree into a MatchSpec."""

    def __init__(self, source: str) -> None:
        self.source = source

    def _atom(self, child: object) -> str:
        if isinstance(child, LarkToken) and child.type == "STRING":
            return _unquote(str(child))
        return str(child)

    def channel_atom(self, children: list) -> str:
        return self._atom(children[0])

    def channel(self, children: list) -> str:
        return "".join(child for child in children if type(child) is str)

    def empty_channel(self, children: list) -> None:
        return None

    def bracket_tail(self, children: list) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for child in children:
            if isinstance(child, tuple):
                items.append(child)
            elif isinstance(child, list):
                items.extend(child)
        return items


_parser_instance: Lark | None = None


def _parser() -> Lark:
    global _parser_instance
    if _parser_instance is None:
        _parser_instance = Lark.open(
            GRAMMAR_FILE,
            start="matchspec",
            parser="lalr",
            lexer="contextual",
            maybe_placeholders=False,
            strict=True,
        )
    return _parser_instance


def parse_tree(spec: str) -> Tree:
    """Parse a MatchSpec string into a Lark tree, for grammar tests."""
    try:
        return _parser().parse(spec)
    except UnexpectedInput as exc:
        raise InvalidMatchSpec(str(exc)) from exc


def parse_matchspec(spec: str) -> MatchSpec:
    """Parse a MatchSpec string with the contextual-lexer Lark front end."""
    tree = parse_tree(spec)
    try:
        return PureMatchSpecTransformer(spec).transform(tree)
    except VisitError as exc:
        if isinstance(exc.orig_exc, InvalidMatchSpec):
            raise exc.orig_exc from exc
        raise InvalidMatchSpec(str(exc.orig_exc)) from exc
