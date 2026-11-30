"""A Lark front end for MatchSpec, using the grammar in ``matchspec.lark``.

The grammar is built with ``parser="lalr"``. Every terminal is supplied by
:class:`MatchSpecLexer`, which wraps :func:`conda_matchspec_grammar.matchspec.tokenize`
so quoting, escaping, comments, and the channel group behave like the handwritten
parser. The lexer normalizes the token stream so the grammar has no channel or
subdir productions and no ambiguous whitespace rules.
"""

import os
from collections.abc import Iterator

from lark import Lark, Transformer, Tree
from lark import Token as LarkToken
from lark.exceptions import UnexpectedInput, VisitError
from lark.lexer import Lexer

from .assembly import InvalidMatchSpec, MatchSpec, build_matchspec
from .matchspec import (
    CHANNEL_SEP,
    COMMA,
    LBRACKET,
    OP,
    RBRACKET,
    WS,
    Token,
    tokenize,
)

GRAMMAR_FILE = os.path.join(os.path.dirname(__file__), "matchspec.lark")

CHANNEL = "CHANNEL"

OP_TERMINALS = {
    "=": "OP_EQ",
    "==": "OP_EQ_STRICT",
    "~=": "OP_COMPAT",
    "!=": "OP_NE",
    "<=": "OP_LE",
    ">=": "OP_GE",
    "<": "OP_LT",
    ">": "OP_GT",
    "!": "OP_NOT",
    "~": "OP_TILDE",
}


def _trim_whitespace(tokens: list[Token]) -> list[Token]:
    start = 0
    end = len(tokens)
    while start < end and tokens[start].kind == WS:
        start += 1
    while end > start and tokens[end - 1].kind == WS:
        end -= 1
    return tokens[start:end]


def _merge_channel(tokens: list[Token], source: str) -> list[Token]:
    for index, token in enumerate(tokens):
        if token.kind != CHANNEL_SEP:
            continue
        before = tokens[:index]
        after = tokens[index + 1 :]
        if any(part.kind == WS for part in before) or (after and after[0].kind == WS):
            raise InvalidMatchSpec(f"whitespace in channel group in {source!r}")
        channel_text = "".join(part.value for part in before)
        if not channel_text:
            return after
        channel = Token(CHANNEL, channel_text, before[0].start, before[-1].end)
        return [channel] + after
    return tokens


def _drop_space_before_brackets(tokens: list[Token]) -> list[Token]:
    open_index = next(
        (index for index, token in enumerate(tokens) if token.kind == LBRACKET),
        None,
    )
    if open_index is None:
        return tokens
    start = open_index
    while start > 0 and tokens[start - 1].kind == WS:
        start -= 1
    return tokens[:start] + tokens[open_index:]


def _join_bracket_separators(tokens: list[Token]) -> list[Token]:
    open_index = next(
        (index for index, token in enumerate(tokens) if token.kind == LBRACKET),
        None,
    )
    if open_index is None:
        return tokens
    close_index = next(
        (
            index
            for index in range(open_index + 1, len(tokens))
            if tokens[index].kind == RBRACKET
        ),
        None,
    )
    if close_index is None:
        return tokens

    rebuilt: list[Token] = []
    started = False
    separator: Token | None = None
    for token in tokens[open_index + 1 : close_index]:
        if token.kind in (WS, COMMA):
            if started and separator is None:
                separator = Token(COMMA, ",", token.start, token.end)
            continue
        if started and separator is not None:
            rebuilt.append(separator)
            separator = None
        rebuilt.append(token)
        started = True
    return tokens[: open_index + 1] + rebuilt + tokens[close_index:]


def _position(source: str, offset: int) -> tuple[int, int]:
    line = source.count("\n", 0, offset) + 1
    column = offset - source.rfind("\n", 0, offset)
    return line, column


def _to_lark_token(token: Token, source: str) -> LarkToken:
    name = OP_TERMINALS[token.value] if token.kind == OP else token.kind
    line, column = _position(source, token.start)
    end_line, end_column = _position(source, token.end)
    return LarkToken(
        name,
        token.value,
        start_pos=token.start,
        end_pos=token.end,
        line=line,
        column=column,
        end_line=end_line,
        end_column=end_column,
    )


class MatchSpecLexer(Lexer):
    """Lark lexer over the matchspec tokenizer, using Lark's interface 0."""

    __future_interface__ = 0

    def __init__(self, lexer_conf: object) -> None:
        pass

    def lex(self, data: str) -> Iterator[LarkToken]:  # type: ignore[override]
        tokens = _trim_whitespace(tokenize(data))
        tokens = _merge_channel(tokens, data)
        tokens = _drop_space_before_brackets(tokens)
        tokens = _join_bracket_separators(tokens)
        for token in tokens:
            yield _to_lark_token(token, data)


class MatchSpecTransformer(Transformer):
    """Turn a parse tree into a MatchSpec by way of the shared assembly."""

    def __init__(self, source: str) -> None:
        self.source = source

    def matchspec(self, children: list) -> MatchSpec:
        channel: str | None = None
        package: tuple[str, str | None, str | None, bool] | None = None
        bracket_items: list[tuple[str, str]] = []
        for child in children:
            if isinstance(child, LarkToken) and child.type == CHANNEL:
                channel = str(child)
            elif isinstance(child, tuple):
                package = child
            elif isinstance(child, list):
                bracket_items = child
        assert package is not None
        name, version, build, fuzzy_version = package
        return build_matchspec(
            channel,
            name,
            version,
            build,
            bracket_items,
            fuzzy_version=fuzzy_version,
            source=self.source,
        )

    def package(self, children: list) -> tuple[str, str | None, str | None, bool]:
        name = str(children[0])
        version, build, fuzzy_version = children[1]
        return name, version, build, fuzzy_version

    def fuzzy_version(self, children: list) -> tuple[str, str | None, bool]:
        return str(children[1]), children[2], True

    def spaced_version(self, children: list) -> tuple[str | None, str | None, bool]:
        version, build = children[1]
        return version, build, False

    def operator_version(self, children: list) -> tuple[str, str | None, bool]:
        version = str(children[0]) + "".join(str(child) for child in children[1:-1])
        return version, children[-1], False

    def direct_version(self, children: list) -> tuple[str, str | None, bool]:
        return children[0]

    def absent_version(self, children: list) -> tuple[None, None, bool]:
        return None, None, False

    def version_tail(self, children: list) -> tuple[str | None, str | None]:
        if not children:
            return None, None
        return str(children[0]), children[1]

    def version_field(self, children: list) -> str:
        return "".join(str(child) for child in children)

    def version_start(self, children: list) -> str:
        return str(children[0])

    def eq_build(self, children: list) -> str:
        return str(children[1])

    def ws_build(self, children: list) -> str | None:
        return children[1]

    def no_build(self, children: list) -> None:
        return None

    def build_tail(self, children: list) -> str | None:
        if not children:
            return None
        return str(children[0])

    def build_field(self, children: list) -> str:
        return "".join(str(child) for child in children)

    def field_atom(self, children: list) -> str:
        return str(children[0])

    def brackets(self, children: list) -> list[tuple[str, str]]:
        return [child for child in children if isinstance(child, tuple)]

    def bracket_item(self, children: list) -> tuple[str, str]:
        return str(children[0]), str(children[2])

    def key(self, children: list) -> str:
        return "".join(str(child) for child in children)

    def key_atom(self, children: list) -> str:
        return str(children[0])

    def value(self, children: list) -> str:
        return "".join(str(child) for child in children)

    def value_atom(self, children: list) -> str:
        return str(children[0])


_parser_instance: Lark | None = None


def _parser() -> Lark:
    global _parser_instance
    if _parser_instance is None:
        _parser_instance = Lark.open(
            GRAMMAR_FILE,
            start="matchspec",
            parser="lalr",
            lexer=MatchSpecLexer,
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
    """Parse a MatchSpec string with the LALR front end."""
    tree = parse_tree(spec)
    try:
        return MatchSpecTransformer(spec).transform(tree)
    except VisitError as exc:
        if isinstance(exc.orig_exc, InvalidMatchSpec):
            raise exc.orig_exc from exc
        raise InvalidMatchSpec(str(exc.orig_exc)) from exc
