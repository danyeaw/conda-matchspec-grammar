"""A regex-driven MatchSpec parser, the third front end.

This module implements the CEP 29 MatchSpec syntax as a pipeline of compiled
regular expressions and small quote-aware scanners. It is modeled on conda's own
regex pipeline in ``conda/models/match_spec.py``, but keeps CEP 29 semantics: it
extracts the comment, the ``::`` channel group, the bracket section, and the
positional package fields, then hands the raw pieces to
:func:`conda_matchspec_grammar.assembly.build_matchspec`. Validation, fuzzy
``=`` promotion, and bracket promotion therefore stay shared with the
single-pass reference parser and the Lark front ends.

The parser caches immutable fields by input string, mirroring
:mod:`conda_matchspec_grammar.matchspec`, and returns a fresh ``MatchSpec`` and
``brackets`` dict on every call.
"""

import re
from functools import lru_cache

from .assembly import (
    NAME_RE,
    InvalidMatchSpec,
    MatchSpec,
    build_matchspec,
)
from .tokenizer import (
    COMMA,
    LBRACKET,
    OP,
    RBRACKET,
    STRING,
    TEXT,
    TEXT_STOP,
    VERSION_START_OPS,
    WS,
    Token,
)

QUOTED = r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\""

PUNCT = "PUNCT"

STRUCTURAL_KINDS = {
    "[": LBRACKET,
    "]": RBRACKET,
    ",": COMMA,
}

_TEXT_STOP_CLASS = "".join(re.escape(char) for char in sorted(TEXT_STOP))
_TEXT_ATOM = rf"(?:[^:{_TEXT_STOP_CLASS}]|:(?!:))+"

_TOKEN_RE = re.compile(
    rf"(?P<CHANNEL_SEP>::)"
    rf"|(?P<WS>\s+)"
    rf"|(?P<STRUCT>[/\[\](),|])"
    rf"|(?P<TWO>==|!=|~=|<=|>=)"
    rf"|(?P<ONE>[<>!~=])"
    rf"|(?P<STRING>{QUOTED})"
    rf"|(?P<TEXT>{_TEXT_ATOM})",
    re.DOTALL,
)


def _skip_quoted(text: str, index: int) -> int:
    """Return the index just past a quoted span that starts at ``index``."""
    quote = text[index]
    size = len(text)
    index += 1
    while index < size and text[index] != quote:
        if text[index] == "\\" and index + 1 < size:
            index += 2
        else:
            index += 1
    if index >= size:
        raise InvalidMatchSpec(f"unterminated quoted value in {text!r}")
    return index + 1


def _strip_comment(spec: str) -> str:
    """Drop a ``#`` comment, ignoring ``#`` inside quoted strings."""
    index = 0
    size = len(spec)
    while index < size:
        char = spec[index]
        if char == "#":
            return spec[:index]
        if char in "'\"":
            index = _skip_quoted(spec, index)
            continue
        index += 1
    return spec


def _find_unquoted(text: str, needle: str, start: int = 0) -> int | None:
    """Find the next ``needle`` that is not inside a quoted string."""
    index = start
    size = len(text)
    while index < size:
        char = text[index]
        if char in "'\"":
            index = _skip_quoted(text, index)
            continue
        if text.startswith(needle, index):
            return index
        index += 1
    return None


def _unquote(raw: str) -> str:
    """Drop the surrounding quotes and resolve ``\\X`` escapes."""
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


def _scan_tokens(text: str, source: str) -> list[Token]:
    """Split a section into tokens with the same kinds as ``tokenize()``."""
    tokens: list[Token] = []
    pos = 0
    size = len(text)
    while pos < size:
        match = _TOKEN_RE.match(text, pos)
        if match is None:
            raise InvalidMatchSpec(f"unexpected character {text[pos]!r} in {source!r}")
        group = match.lastgroup
        value = match.group()
        if group == "STRUCT":
            tokens.append(Token(STRUCTURAL_KINDS.get(value, PUNCT), value))
        elif group == "TWO" or group == "ONE":
            tokens.append(Token(OP, value))
        elif group == "STRING":
            tokens.append(Token(STRING, _unquote(value)))
        else:
            tokens.append(Token(str(group), value))
        pos = match.end()
    return tokens


def _split_channel(text: str, source: str) -> tuple[str | None, str]:
    """Split the first unquoted ``::`` channel group off the front."""
    index = _find_unquoted(text, "::")
    if index is None:
        return None, text
    prefix_tokens = _scan_tokens(text[:index], source)
    rest = text[index + 2 :]
    if any(token.kind == WS for token in prefix_tokens) or (rest and rest[0].isspace()):
        raise InvalidMatchSpec(f"whitespace in channel group in {source!r}")
    channel = "".join(token.value for token in prefix_tokens)
    return channel or None, rest


def _split_brackets(text: str, source: str) -> tuple[str, str | None]:
    """Split the package text from the first unquoted ``[...]`` section."""
    open_index = _find_unquoted(text, "[")
    if open_index is None:
        return text, None
    close_index = _find_unquoted(text, "]", open_index + 1)
    if close_index is None:
        raise InvalidMatchSpec(f"unclosed '[' in {source!r}")
    trailing = text[close_index + 1 :]
    if trailing.strip():
        if trailing.lstrip().startswith("["):
            raise InvalidMatchSpec(
                f"multiple bracket sections not allowed in {source!r}"
            )
        raise InvalidMatchSpec(f"unexpected token after package in {source!r}")
    return text[:open_index], text[open_index + 1 : close_index]


def _parse_package(
    tokens: list[Token], source: str
) -> tuple[str, str | None, str | None, bool]:
    """Collect the name, version, and build from the package tokens."""
    pos = 0
    size = len(tokens)

    def current() -> Token | None:
        return tokens[pos] if pos < size else None

    def skip_ws() -> None:
        nonlocal pos
        while pos < size and tokens[pos].kind == WS:
            pos += 1

    def read_field() -> tuple[str | None, str | None]:
        nonlocal pos
        parts: list[str] = []
        separator: str | None = None
        while True:
            token = current()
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
            pos += 1
        if not parts:
            return None, separator
        return "".join(parts), separator

    def consume_separator(separator: str | None) -> None:
        nonlocal pos
        if separator == "space":
            skip_ws()
        elif separator == "equals":
            token = current()
            if token is None or token.kind != OP or token.value != "=":
                raise InvalidMatchSpec(f"expected '=' separator in {source!r}")
            pos += 1

    skip_ws()
    token = current()
    if token is None:
        raise InvalidMatchSpec(f"no package name found in {source!r}")
    if token.kind != TEXT or not NAME_RE.match(token.value):
        raise InvalidMatchSpec(f"invalid package name {token.value!r} in {source!r}")
    name = token.value
    pos += 1

    version: str | None = None
    build: str | None = None
    fuzzy_version = False

    token = current()
    if token is None or token.kind != LBRACKET:
        has_version = False
        if token is not None and token.kind == WS:
            skip_ws()
            token = current()
            has_version = token is not None and token.kind != LBRACKET
        elif token is not None and token.kind == OP and token.value == "=":
            pos += 1
            has_version = True
            fuzzy_version = True
        elif (
            token is not None and token.kind == OP and token.value in VERSION_START_OPS
        ):
            has_version = True

        if has_version:
            version, separator = read_field()
            if version is None:
                raise InvalidMatchSpec(f"missing version after '=' in {source!r}")
            consume_separator(separator)
            token = current()
            if separator == "equals" and (
                token is None or token.kind in (LBRACKET, WS)
            ):
                raise InvalidMatchSpec(f"missing build after '=' in {source!r}")
            if token is not None and token.kind not in (LBRACKET, WS):
                build, separator = read_field()
                if build is not None:
                    consume_separator(separator)
                    token = current()
                    if token is not None and token.kind not in (LBRACKET, WS):
                        raise InvalidMatchSpec(
                            f"too many positional fields in {source!r}"
                        )
                    if separator == "equals" and (
                        token is None or token.kind == LBRACKET
                    ):
                        raise InvalidMatchSpec(f"missing build after '=' in {source!r}")

    skip_ws()
    token = current()
    if token is not None:
        raise InvalidMatchSpec(
            f"unexpected token {token.value!r} after package in {source!r}"
        )

    return name, version, build, fuzzy_version


def _parse_brackets(tokens: list[Token], source: str) -> list[tuple[str, str]]:
    """Collect ``[key=value, ...]`` pairs from the bracket body tokens."""
    pos = 0
    size = len(tokens)

    def current() -> Token | None:
        return tokens[pos] if pos < size else None

    def skip_ws() -> None:
        nonlocal pos
        while pos < size and tokens[pos].kind == WS:
            pos += 1

    brackets: dict[str, str] = {}
    while True:
        skip_ws()
        token = current()
        if token is None:
            raise InvalidMatchSpec(f"unclosed '[' in {source!r}")
        if token.kind == RBRACKET:
            pos += 1
            break
        if token.kind == COMMA:
            pos += 1
            continue

        key_parts: list[str] = []
        while True:
            token = current()
            if token is None:
                raise InvalidMatchSpec(f"unclosed '[' in {source!r}")
            if token.kind == OP and token.value == "=":
                break
            if token.kind in (WS, COMMA, RBRACKET):
                raise InvalidMatchSpec(f"key-value mismatch in brackets in {source!r}")
            key_parts.append(token.value)
            pos += 1
        if not key_parts:
            raise InvalidMatchSpec(f"missing key in brackets in {source!r}")
        key = "".join(key_parts)
        pos += 1

        value: str | None = None
        token = current()
        if token is None:
            raise InvalidMatchSpec(f"unclosed '[' in {source!r}")
        if token.kind == STRING:
            value = token.value
            pos += 1
        else:
            value_parts: list[str] = []
            while True:
                token = current()
                if token is None or token.kind in (COMMA, WS, RBRACKET):
                    break
                value_parts.append(token.value)
                pos += 1
            if value_parts:
                value = "".join(value_parts)
        if value is None or value == "":
            raise InvalidMatchSpec(f"missing value for {key!r} in {source!r}")
        if key in brackets:
            raise InvalidMatchSpec(f"duplicate key {key!r} in {source!r}")
        brackets[key] = value

        skip_ws()
        token = current()
        if token is not None and token.kind == COMMA:
            pos += 1

    skip_ws()
    token = current()
    if token is not None and token.kind == LBRACKET:
        raise InvalidMatchSpec(f"multiple bracket sections not allowed in {source!r}")
    if not brackets:
        raise InvalidMatchSpec(f"no key-value pairs found in brackets in {source!r}")
    return list(brackets.items())


def _parse_uncached(spec: str) -> MatchSpec:
    """Parse a MatchSpec string without consulting the cache."""
    text = _strip_comment(spec).lstrip()
    channel, text = _split_channel(text, spec)
    package_text, bracket_body = _split_brackets(text, spec)
    name, version, build, fuzzy_version = _parse_package(
        _scan_tokens(package_text, spec), spec
    )

    if bracket_body is None:
        bracket_items: list[tuple[str, str]] = []
    else:
        body_tokens = _scan_tokens(bracket_body, spec)
        body_tokens.append(Token(RBRACKET, "]"))
        bracket_items = _parse_brackets(body_tokens, spec)

    return build_matchspec(
        channel,
        name,
        version,
        build,
        bracket_items,
        fuzzy_version=fuzzy_version,
        source=spec,
    )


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
    """Parse a MatchSpec string with the regex front end."""
    channel, subdir, name, version, build, brackets = _parse_cached(spec)
    return MatchSpec(channel, subdir, name, version, build, dict(brackets))
