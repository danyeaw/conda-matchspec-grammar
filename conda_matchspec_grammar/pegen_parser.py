"""A Pegen front end for MatchSpec, using ``matchspec.pegen``.

The grammar is compiled ahead of time into the ``GeneratedParser`` class in
``matchspec_parser.py``. Every terminal is supplied by
:class:`MatchSpecTokenizer`, which presents the tokens from
:func:`conda_matchspec_grammar.matchspec.tokenize` to Pegen's parser: text
becomes ``NAME``, whitespace becomes ``NEWLINE``, quoted strings become
``STRING``, and operators and punctuation become ``OP`` tokens whose string is
the literal punctuation. Whitespace is never skipped, so the grammar keeps
MatchSpec's meaning for spaces.

The grammar's actions call the helpers in
:mod:`conda_matchspec_grammar.pegen_support`, which collect the same raw pieces
as the other front ends and hand them to
:func:`conda_matchspec_grammar.assembly.build_matchspec`.
"""

import token
from functools import lru_cache
from tokenize import TokenInfo

from .assembly import InvalidMatchSpec, MatchSpec
from .matchspec import STRING, TEXT, WS, Token, tokenize
from .matchspec_parser import GeneratedParser
from .pegen_support import ParsedMatchSpec, build as build_matchspec


def _position(source: str, offset: int) -> tuple[int, int]:
    line = source.count("\n", 0, offset) + 1
    column = offset - (source.rfind("\n", 0, offset) + 1)
    return line, column


def _to_token_info(source: str, lines: list[str], raw: Token) -> TokenInfo:
    if raw.kind == WS:
        type_ = token.NEWLINE
        string = raw.value
    elif raw.kind == TEXT:
        type_ = token.NAME
        string = raw.value
    elif raw.kind == STRING:
        type_ = token.STRING
        string = source[raw.start : raw.end]
    else:
        type_ = token.OP
        string = raw.value
    start = _position(source, raw.start)
    end = _position(source, raw.end)
    line = lines[start[0] - 1] if start[0] <= len(lines) else ""
    return TokenInfo(type_, string, start, end, line)


class MatchSpecTokenizer:
    """A Pegen-compatible tokenizer over the shared MatchSpec tokenizer."""

    def __init__(self, source: str) -> None:
        self.source = source
        lines = source.splitlines() or [""]
        items = list(tokenize(source))
        start = 0
        end = len(items)
        while start < end and items[start].kind == WS:
            start += 1
        while end > start and items[end - 1].kind == WS:
            end -= 1
        self._tokens = [
            _to_token_info(source, lines, raw) for raw in items[start:end]
        ]
        position = _position(source, len(source))
        line = lines[position[0] - 1] if position[0] <= len(lines) else ""
        self._tokens.append(
            TokenInfo(token.ENDMARKER, "", position, position, line)
        )
        self._index = 0

    def mark(self) -> int:
        return self._index

    def reset(self, mark: int) -> None:
        if mark == self._index:
            return
        assert 0 <= mark <= len(self._tokens), (mark, len(self._tokens))
        self._index = mark

    def peek(self) -> TokenInfo:
        return self._tokens[self._index]

    def getnext(self) -> TokenInfo:
        current = self.peek()
        self._index += 1
        return current

    def diagnose(self) -> TokenInfo:
        return self._tokens[min(self._index, len(self._tokens) - 1)]


def parse_tree(spec: str) -> ParsedMatchSpec:
    """Parse a MatchSpec string into raw pieces, for grammar tests."""
    parser = GeneratedParser(MatchSpecTokenizer(spec))  # type: ignore[arg-type]
    parsed = parser.start()
    if parsed is None:
        current = parser._tokenizer.diagnose()
        raise InvalidMatchSpec(
            f"unexpected {current.string!r} at line {current.start[0]}, "
            f"column {current.start[1] + 1} in {spec!r}"
        )
    return parsed


def _parse_uncached(spec: str) -> MatchSpec:
    """Parse a MatchSpec string without consulting the cache."""
    return build_matchspec(parse_tree(spec), spec)


@lru_cache(maxsize=2048)
def _parse_cached(
    spec: str,
) -> tuple[
    str | None,
    str | None,
    str,
    str | None,
    str | None,
    tuple[tuple[str, str], ...],
]:
    parsed = _parse_uncached(spec)
    return (
        parsed.channel,
        parsed.subdir,
        parsed.name,
        parsed.version,
        parsed.build,
        tuple(parsed.brackets.items()),
    )


def parse_matchspec(spec: str) -> MatchSpec:
    """Parse a MatchSpec string with the Pegen front end."""
    channel, subdir, name, version, build, brackets = _parse_cached(spec)
    return MatchSpec(channel, subdir, name, version, build, dict(brackets))
