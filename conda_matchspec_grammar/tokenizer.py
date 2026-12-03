"""A shared MatchSpec tokenizer for the grammar-driven front ends.

The custom-lexer Lark, regex, and Pegen front ends scan MatchSpec strings with
these token kinds so quoting, escaping, comments, and the ``::`` channel group
behave the same way everywhere. The handwritten PEG parser in
:mod:`conda_matchspec_grammar.parsers.handwritten_peg` does not use this module;
it reads the character stream directly.
"""

import re
from typing import NamedTuple

from .assembly import ONE_CHAR_OPS, TWO_CHAR_OPS, InvalidMatchSpec

__all__ = [
    "CHANNEL_SEP",
    "COMMA",
    "LBRACKET",
    "LPAREN",
    "OP",
    "PIPE",
    "RBRACKET",
    "RPAREN",
    "SLASH",
    "STRING",
    "STRUCTURAL",
    "TEXT",
    "TEXT_STOP",
    "TEXT_STOP_RE",
    "TWO_CHAR_OPS_SET",
    "TWO_CHAR_START_CHARS",
    "VERSION_START_OPS",
    "WS",
    "RawToken",
    "RawTokenList",
    "Token",
    "TokenList",
    "tokenize",
]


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
    """Compact token list used by the tokenizer."""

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
