"""A standalone recursive-descent MatchSpec parser.

The parser implements the MatchSpec syntax from CEP 29:
https://github.com/conda/ceps/blob/main/cep-0029.md

It tokenizes the input, parses the channel/subdir group, the positional
``name [version [build]]`` group, and the trailing ``[key=value, ...]`` group
into a :class:`MatchSpec` named tuple. Version expressions are kept as
uninterpreted strings so that ``VersionSpec`` handling stays out of scope.
"""

import re
from functools import lru_cache
from typing import NamedTuple

from .assembly import (
    NAME_RE,
    ONE_CHAR_OPS,
    TWO_CHAR_OPS,
    InvalidMatchSpec,
    MatchSpec,
    build_matchspec,
)

__all__ = ["InvalidMatchSpec", "MatchSpec", "Token", "parse_matchspec", "tokenize"]


class Token(NamedTuple):
    kind: str
    value: str
    start: int = 0
    end: int = 0


RawToken = tuple[str, str, int, int]


class TokenList(list[Token]):
    """Token list that records the first channel separator, if any."""

    channel_sep: int | None = None


class RawTokenList(list[RawToken]):
    """Compact token list used by the parser."""

    channel_sep: int | None = None


CHANNEL_SEP = "CHANNEL_SEP"
SLASH = "SLASH"
LBRACKET = "LBRACKET"
RBRACKET = "RBRACKET"
LPAREN = "LPAREN"
RPAREN = "RPAREN"
COMMA = "COMMA"
PIPE = "PIPE"
OP = "OP"
STRING = "STRING"
TEXT = "TEXT"
WS = "WS"

STRUCTURAL = {
    "/": SLASH,
    "[": LBRACKET,
    "]": RBRACKET,
    "(": LPAREN,
    ")": RPAREN,
    ",": COMMA,
    "|": PIPE,
}

VERSION_START_OPS = TWO_CHAR_OPS + ("<", ">")

ONE_CHAR_OPS_SET = frozenset(ONE_CHAR_OPS)
TWO_CHAR_OPS_SET = frozenset(TWO_CHAR_OPS)
TWO_CHAR_START_CHARS = frozenset("=!~<>:")
TEXT_STOP = set("#/[](),|<>!~='\" \t\r\n")
TEXT_STOP_RE = re.compile(f"[{''.join(re.escape(char) for char in sorted(TEXT_STOP))}]")


def _tokenize_raw(spec: str) -> RawTokenList:
    tokens = RawTokenList()
    i = 0
    size = len(spec)
    while i < size:
        char = spec[i]

        if char == "#":
            break

        if char.isspace():
            start = i
            while i < size and spec[i].isspace():
                i += 1
            tokens.append((WS, spec[start:i], start, i))
            continue

        if char in TWO_CHAR_START_CHARS:
            two = spec[i : i + 2]
            if two == "::":
                if tokens.channel_sep is None:
                    tokens.channel_sep = len(tokens)
                tokens.append((CHANNEL_SEP, two, i, i + 2))
                i += 2
                continue
            if two in TWO_CHAR_OPS_SET:
                tokens.append((OP, two, i, i + 2))
                i += 2
                continue

        if char in STRUCTURAL:
            tokens.append((STRUCTURAL[char], char, i, i + 1))
            i += 1
            continue

        if char in ONE_CHAR_OPS_SET:
            tokens.append((OP, char, i, i + 1))
            i += 1
            continue

        if char in "'\"":
            quote = char
            start = i
            i += 1
            value: list[str] = []
            while i < size and spec[i] != quote:
                if spec[i] == "\\" and i + 1 < size:
                    value.append(spec[i + 1])
                    i += 2
                else:
                    value.append(spec[i])
                    i += 1
            if i >= size:
                raise InvalidMatchSpec(f"unterminated quoted value in {spec!r}")
            i += 1
            tokens.append((STRING, "".join(value), start, i))
            continue

        start = i
        stop = TEXT_STOP_RE.search(spec, i)
        end = stop.start() if stop is not None else size
        channel_sep = spec.find("::", i)
        if channel_sep != -1 and channel_sep < end:
            end = channel_sep
        if end == start:
            raise InvalidMatchSpec(f"unexpected character {spec[i]!r} in {spec!r}")
        i = end
        tokens.append((TEXT, spec[start:i], start, i))

    return tokens


def tokenize(spec: str) -> TokenList:
    """Split a MatchSpec string into tokens, dropping ``#`` comments."""
    raw = _tokenize_raw(spec)
    tokens = TokenList()
    tokens.channel_sep = raw.channel_sep
    append = tokens.append
    new_token = tuple.__new__
    for raw_token in raw:
        append(new_token(Token, raw_token))
    return tokens


class Parser:
    """Recursive-descent parser over a token list."""

    __slots__ = ("channel_sep", "pos", "size", "source", "tokens")

    def __init__(self, tokens: RawTokenList, source: str) -> None:
        self.tokens = tokens
        self.source = source
        self.pos = 0
        self.size = len(tokens)
        self.channel_sep = tokens.channel_sep

    def current(self) -> RawToken | None:
        if self.pos < self.size:
            return self.tokens[self.pos]
        return None

    def skip_ws(self) -> None:
        tokens = self.tokens
        pos = self.pos
        size = self.size
        while pos < size and tokens[pos][0] == WS:
            pos += 1
        self.pos = pos

    def parse(self) -> MatchSpec:
        self.skip_ws()
        channel = self.parse_channel_group()
        name, version, build, fuzzy_version = self.parse_package()
        brackets = self.parse_brackets()

        self.skip_ws()
        token = self.current()
        if token is not None:
            raise InvalidMatchSpec(
                f"unexpected token {token[1]!r} after package in {self.source!r}"
            )

        return build_matchspec(
            channel,
            name,
            version,
            build,
            brackets,
            fuzzy_version=fuzzy_version,
            source=self.source,
            name_validated=True,
        )

    def parse_channel_group(self) -> str | None:
        index = self.channel_sep
        if index is None:
            return None
        channel_tokens = self.tokens[self.pos : index]
        self.pos = index + 1
        next_token = self.current()
        if any(t[0] == WS for t in channel_tokens) or (
            next_token is not None and next_token[0] == WS
        ):
            raise InvalidMatchSpec(f"whitespace in channel group in {self.source!r}")
        channel_text = "".join(t[1] for t in channel_tokens)
        return channel_text or None

    def parse_package(self) -> tuple[str, str | None, str | None, bool]:
        self.skip_ws()
        token = self.current()
        if token is None:
            raise InvalidMatchSpec(f"no package name found in {self.source!r}")
        if token[0] != TEXT or not NAME_RE.match(token[1]):
            raise InvalidMatchSpec(
                f"invalid package name {token[1]!r} in {self.source!r}"
            )
        name = token[1]
        self.pos += 1

        token = self.current()
        if token is not None and token[0] == LBRACKET:
            return name, None, None, False

        version: str | None = None
        build: str | None = None

        token = self.current()
        has_version = False
        sep_was_equals = False
        if token is not None and token[0] == WS:
            self.skip_ws()
            token = self.current()
            has_version = token is not None and token[0] != LBRACKET
        elif token is not None and token[0] == OP and token[1] == "=":
            self.pos += 1
            has_version = True
            sep_was_equals = True
        elif token is not None and token[0] == OP and token[1] in VERSION_START_OPS:
            has_version = True

        if not has_version:
            return name, None, None, False

        version, separator = self.read_field()
        if version is None:
            raise InvalidMatchSpec(f"missing version after '=' in {self.source!r}")

        self.consume_separator(separator)
        token = self.current()
        if separator == "equals" and (token is None or token[0] in (LBRACKET, WS)):
            raise InvalidMatchSpec(f"missing build after '=' in {self.source!r}")
        if token is not None and token[0] not in (LBRACKET, WS):
            build, separator = self.read_field()
            if build is not None:
                self.consume_separator(separator)
                token = self.current()
                if token is not None and token[0] not in (LBRACKET, WS):
                    raise InvalidMatchSpec(
                        f"too many positional fields in {self.source!r}"
                    )
                if separator == "equals" and (token is None or token[0] == LBRACKET):
                    raise InvalidMatchSpec(
                        f"missing build after '=' in {self.source!r}"
                    )

        return name, version, build, sep_was_equals

    def read_field(self) -> tuple[str | None, str | None]:
        tokens = self.tokens
        pos = self.pos
        size = self.size
        parts: list[str] = []
        separator: str | None = None
        while pos < size:
            token = tokens[pos]
            if token[0] == WS:
                separator = "space"
                break
            if token[0] == LBRACKET:
                break
            if token[0] == OP and token[1] == "=" and parts:
                separator = "equals"
                break
            parts.append(token[1])
            pos += 1
        self.pos = pos
        if not parts:
            return None, separator
        return "".join(parts), separator

    def consume_separator(self, separator: str | None) -> None:
        if separator == "space":
            self.skip_ws()
        elif separator == "equals":
            token = self.current()
            if token is None or token[0] != OP or token[1] != "=":
                raise InvalidMatchSpec(f"expected '=' separator in {self.source!r}")
            self.pos += 1

    def parse_brackets(self) -> list[tuple[str, str]]:
        tokens = self.tokens
        size = self.size
        pos = self.pos
        while pos < size and tokens[pos][0] == WS:
            pos += 1
        if pos >= size or tokens[pos][0] != LBRACKET:
            self.pos = pos
            return []

        pos += 1
        brackets: list[tuple[str, str]] = []
        while True:
            while pos < size and tokens[pos][0] == WS:
                pos += 1
            if pos >= size:
                raise InvalidMatchSpec(f"unclosed '[' in {self.source!r}")
            token = tokens[pos]
            if token[0] == RBRACKET:
                pos += 1
                break
            if token[0] == COMMA:
                pos += 1
                continue

            key_parts: list[str] = []
            while True:
                if pos >= size:
                    raise InvalidMatchSpec(f"unclosed '[' in {self.source!r}")
                token = tokens[pos]
                if token[0] == OP and token[1] == "=":
                    break
                if token[0] in (WS, COMMA, RBRACKET):
                    raise InvalidMatchSpec(
                        f"key-value mismatch in brackets in {self.source!r}"
                    )
                key_parts.append(token[1])
                pos += 1
            if not key_parts:
                raise InvalidMatchSpec(f"missing key in brackets in {self.source!r}")
            key = "".join(key_parts)
            pos += 1

            value: str | None = None
            if pos >= size:
                raise InvalidMatchSpec(f"unclosed '[' in {self.source!r}")
            token = tokens[pos]
            if token[0] == STRING:
                value = token[1]
                pos += 1
            else:
                value_parts: list[str] = []
                while pos < size:
                    token = tokens[pos]
                    if token[0] in (COMMA, WS, RBRACKET):
                        break
                    value_parts.append(token[1])
                    pos += 1
                if value_parts:
                    value = "".join(value_parts)
            if value is None or value == "":
                raise InvalidMatchSpec(f"missing value for {key!r} in {self.source!r}")
            brackets.append((key, value))

            while pos < size and tokens[pos][0] == WS:
                pos += 1
            if pos < size and tokens[pos][0] == COMMA:
                pos += 1

        while pos < size and tokens[pos][0] == WS:
            pos += 1
        if pos < size and tokens[pos][0] == LBRACKET:
            raise InvalidMatchSpec(
                f"multiple bracket sections not allowed in {self.source!r}"
            )
        if not brackets:
            raise InvalidMatchSpec(
                f"no key-value pairs found in brackets in {self.source!r}"
            )
        self.pos = pos
        return brackets


def _parse_uncached(spec: str) -> MatchSpec:
    """Parse a MatchSpec string without consulting the cache."""
    return Parser(_tokenize_raw(spec), spec).parse()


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
    """Parse a MatchSpec string into a :class:`MatchSpec` named tuple."""
    channel, subdir, name, version, build, brackets = _parse_cached(spec)
    return MatchSpec(channel, subdir, name, version, build, dict(brackets))
