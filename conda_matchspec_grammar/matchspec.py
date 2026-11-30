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

__all__ = ["InvalidMatchSpec", "MatchSpec", "Token", "parse_matchspec", "tokenize"]


class InvalidMatchSpec(ValueError):
    """Raised when a MatchSpec string does not follow the CEP 29 grammar."""


class MatchSpec(NamedTuple):
    channel: str | None
    subdir: str | None
    name: str
    version: str | None
    build: str | None
    brackets: dict[str, str]


class Token(NamedTuple):
    kind: str
    value: str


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

TWO_CHAR_OPS = ("==", "!=", "~=", "<=", ">=")
ONE_CHAR_OPS = ("<", ">", "!", "~", "=")

VERSION_START_OPS = TWO_CHAR_OPS + ("<", ">")

NAME_RE = re.compile(r"^[A-Za-z0-9_.\-*]+$")
BUILD_RE = re.compile(r"^[^\s,|\[\]()=]+$")

KNOWN_SUBDIRS = {
    "linux-32",
    "linux-64",
    "linux-aarch64",
    "linux-armv6l",
    "linux-armv7l",
    "linux-ppc64",
    "linux-ppc64le",
    "linux-riscv64",
    "linux-s390x",
    "osx-64",
    "osx-arm64",
    "win-32",
    "win-64",
    "win-arm64",
    "noarch",
    "freebsd-64",
    "zos-z",
    "emscripten-wasm32",
    "wasi-wasm32",
    "*",
}

TEXT_STOP = set("#/[](),|<>!~='\" \t\r\n")


def tokenize(spec: str) -> list[Token]:
    """Split a MatchSpec string into tokens, dropping ``#`` comments."""
    tokens: list[Token] = []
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
            tokens.append(Token(WS, spec[start:i]))
            continue

        two = spec[i : i + 2]
        if two == "::":
            tokens.append(Token(CHANNEL_SEP, two))
            i += 2
            continue

        if char in STRUCTURAL:
            tokens.append(Token(STRUCTURAL[char], char))
            i += 1
            continue

        if two in TWO_CHAR_OPS:
            tokens.append(Token(OP, two))
            i += 2
            continue

        if char in ONE_CHAR_OPS:
            tokens.append(Token(OP, char))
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
            tokens.append(Token(STRING, "".join(value)))
            continue

        start = i
        while i < size:
            if spec.startswith("::", i):
                break
            if spec[i] in TEXT_STOP:
                break
            i += 1
        if i == start:
            raise InvalidMatchSpec(f"unexpected character {spec[i]!r} in {spec!r}")
        tokens.append(Token(TEXT, spec[start:i]))

    return tokens


class Parser:
    """Recursive-descent parser over a token list."""

    def __init__(self, tokens: list[Token], source: str) -> None:
        self.tokens = tokens
        self.source = source
        self.pos = 0

    def current(self) -> Token | None:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def skip_ws(self) -> None:
        while True:
            token = self.current()
            if token is None or token.kind != WS:
                break
            self.pos += 1

    def parse(self) -> MatchSpec:
        self.skip_ws()
        channel, subdir = self.parse_channel_group()
        name, version, build = self.parse_package()
        brackets = self.parse_brackets()

        self.skip_ws()
        token = self.current()
        if token is not None:
            raise InvalidMatchSpec(
                f"unexpected token {token.value!r} after package in {self.source!r}"
            )

        if "channel" in brackets:
            bracket_channel, bracket_subdir = split_channel(brackets.pop("channel"))
            if bracket_channel:
                channel = bracket_channel
            if bracket_subdir:
                subdir = bracket_subdir
        if "subdir" in brackets:
            subdir = brackets.pop("subdir")
        if "version" in brackets:
            version = brackets.pop("version")
        if "build" in brackets:
            build = brackets.pop("build")

        return MatchSpec(channel, subdir, name or "*", version, build, brackets)

    def parse_channel_group(self) -> tuple[str | None, str | None]:
        for index, token in enumerate(self.tokens):
            if token.kind == CHANNEL_SEP:
                channel_tokens = self.tokens[self.pos : index]
                self.tokens = self.tokens[index + 1 :]
                self.pos = 0
                next_token = self.current()
                if any(t.kind == WS for t in channel_tokens) or (
                    next_token is not None and next_token.kind == WS
                ):
                    raise InvalidMatchSpec(
                        f"whitespace in channel group in {self.source!r}"
                    )
                channel_text = "".join(t.value for t in channel_tokens)
                if not channel_text:
                    return None, None
                return split_channel(channel_text)
        return None, None

    def parse_package(self) -> tuple[str, str | None, str | None]:
        self.skip_ws()
        token = self.current()
        if token is None:
            raise InvalidMatchSpec(f"no package name found in {self.source!r}")
        if token.kind != TEXT or not NAME_RE.match(token.value):
            raise InvalidMatchSpec(
                f"invalid package name {token.value!r} in {self.source!r}"
            )
        name = token.value
        self.pos += 1

        token = self.current()
        if token is not None and token.kind == LBRACKET:
            return name, None, None

        version: str | None = None
        build: str | None = None

        token = self.current()
        has_version = False
        sep_was_equals = False
        if token is not None and token.kind == WS:
            self.skip_ws()
            token = self.current()
            has_version = token is not None and token.kind != LBRACKET
        elif token is not None and token.kind == OP and token.value == "=":
            self.pos += 1
            has_version = True
            sep_was_equals = True
        elif (
            token is not None and token.kind == OP and token.value in VERSION_START_OPS
        ):
            has_version = True

        if not has_version:
            return name, None, None

        version, separator = self.read_field()
        if version is None:
            raise InvalidMatchSpec(f"missing version after '=' in {self.source!r}")
        if version.endswith((",", "|", "(")) or version in ONE_CHAR_OPS + TWO_CHAR_OPS:
            raise InvalidMatchSpec(
                f"incomplete version expression {version!r} in {self.source!r}"
            )
        if not balanced_parens(version):
            raise InvalidMatchSpec(
                f"unbalanced parentheses in version {version!r} in {self.source!r}"
            )

        self.consume_separator(separator)
        token = self.current()
        if separator == "equals" and (token is None or token.kind in (LBRACKET, WS)):
            raise InvalidMatchSpec(f"missing build after '=' in {self.source!r}")
        if token is not None and token.kind not in (LBRACKET, WS):
            build, separator = self.read_field()
            if build is not None:
                if not BUILD_RE.match(build):
                    raise InvalidMatchSpec(
                        f"invalid build {build!r} in {self.source!r}"
                    )
                self.consume_separator(separator)
                token = self.current()
                if token is not None and token.kind not in (LBRACKET, WS):
                    raise InvalidMatchSpec(
                        f"too many positional fields in {self.source!r}"
                    )
                if separator == "equals" and (token is None or token.kind == LBRACKET):
                    raise InvalidMatchSpec(
                        f"missing build after '=' in {self.source!r}"
                    )

        if sep_was_equals and build is None and is_plain_literal(version):
            version = "=" + version

        return name, version, build

    def read_field(self) -> tuple[str | None, str | None]:
        parts: list[str] = []
        separator: str | None = None
        while True:
            token = self.current()
            if token is None:
                break
            if token.kind == WS:
                separator = "space"
                break
            if token.kind == LBRACKET:
                break
            if token.kind == OP and token.value == "=" and parts:
                separator = "equals"
                break
            parts.append(token.value)
            self.pos += 1
        if not parts:
            return None, separator
        return "".join(parts), separator

    def consume_separator(self, separator: str | None) -> None:
        if separator == "space":
            self.skip_ws()
        elif separator == "equals":
            token = self.current()
            if token is None or token.kind != OP or token.value != "=":
                raise InvalidMatchSpec(f"expected '=' separator in {self.source!r}")
            self.pos += 1

    def parse_brackets(self) -> dict[str, str]:
        self.skip_ws()
        token = self.current()
        if token is None or token.kind != LBRACKET:
            return {}

        self.pos += 1
        brackets: dict[str, str] = {}
        while True:
            self.skip_ws()
            token = self.current()
            if token is None:
                raise InvalidMatchSpec(f"unclosed '[' in {self.source!r}")
            if token.kind == RBRACKET:
                self.pos += 1
                break
            if token.kind == COMMA:
                self.pos += 1
                continue

            key_parts: list[str] = []
            while True:
                token = self.current()
                if token is None:
                    raise InvalidMatchSpec(f"unclosed '[' in {self.source!r}")
                if token.kind == OP and token.value == "=":
                    break
                if token.kind in (WS, COMMA, RBRACKET):
                    raise InvalidMatchSpec(
                        f"key-value mismatch in brackets in {self.source!r}"
                    )
                key_parts.append(token.value)
                self.pos += 1
            if not key_parts:
                raise InvalidMatchSpec(f"missing key in brackets in {self.source!r}")
            key = "".join(key_parts)
            self.pos += 1

            value: str | None = None
            token = self.current()
            if token is None:
                raise InvalidMatchSpec(f"unclosed '[' in {self.source!r}")
            if token.kind == STRING:
                value = token.value
                self.pos += 1
            else:
                value_parts: list[str] = []
                while True:
                    token = self.current()
                    if token is None or token.kind in (COMMA, WS, RBRACKET):
                        break
                    value_parts.append(token.value)
                    self.pos += 1
                if value_parts:
                    value = "".join(value_parts)
            if value is None or value == "":
                raise InvalidMatchSpec(f"missing value for {key!r} in {self.source!r}")
            if key in brackets:
                raise InvalidMatchSpec(f"duplicate key {key!r} in {self.source!r}")
            brackets[key] = value

            self.skip_ws()
            token = self.current()
            if token is not None and token.kind == COMMA:
                self.pos += 1

        self.skip_ws()
        token = self.current()
        if token is not None and token.kind == LBRACKET:
            raise InvalidMatchSpec(
                f"multiple bracket sections not allowed in {self.source!r}"
            )
        if not brackets:
            raise InvalidMatchSpec(
                f"no key-value pairs found in brackets in {self.source!r}"
            )
        return brackets


def split_channel(channel_text: str) -> tuple[str | None, str | None]:
    segments = channel_text.split("/")
    if len(segments) > 1 and segments[-1] in KNOWN_SUBDIRS:
        return "/".join(segments[:-1]), segments[-1]
    return channel_text, None


def is_plain_literal(version: str) -> bool:
    return not any(char in "=<>!~,|()*" for char in version)


def balanced_parens(version: str) -> bool:
    depth = 0
    for char in version:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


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
    parsed = Parser(tokenize(spec), spec).parse()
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
