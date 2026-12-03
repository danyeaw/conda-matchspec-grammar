"""Shared MatchSpec assembly used by every parser front end.

The handwritten PEG parser in
:mod:`conda_matchspec_grammar.parsers.handwritten_peg`, the Lark front ends, the
regex front end, and the parsimonious and TatSu PEG front ends all collect the
same raw pieces: an optional channel, a package name, an optional positional
version and build, and a list of ``[key=value]`` pairs.
This module validates those pieces, applies the fuzzy ``=`` promotion, and
moves bracket ``channel``, ``subdir``, ``version``, and ``build`` pairs into the
named-tuple fields. Every front end calls this module, so their validation and
normalization stay in sync.
"""

import re
from typing import NamedTuple


class Span(NamedTuple):
    """A half-open character range into the original MatchSpec source."""

    start: int
    end: int


class GuidanceHint(NamedTuple):
    """One next step for a failure, with a stable machine-readable code."""

    text: str
    hint_code: str


class InvalidMatchSpec(ValueError):
    """Raised when a MatchSpec string does not follow the CEP 29 grammar."""

    message: str
    source: str | None
    span: Span | None
    cause: str | None
    hints: tuple[GuidanceHint, ...]

    def __init__(
        self,
        message: str,
        *,
        source: str | None = None,
        span: Span | None = None,
        cause: str | None = None,
        hints: tuple[GuidanceHint, ...] = (),
    ) -> None:
        super().__init__(message)
        self.message = message
        self.source = source
        self.span = span
        self.cause = cause
        self.hints = hints

    def __str__(self) -> str:
        lines: list[str] = []
        if self.source is not None and self.span is not None:
            lines.extend(self._format_location())
        lines.append(f"InvalidMatchSpec: {self.message}".replace("\n", "\n  "))
        if self.cause:
            lines.append("")
            lines.append(f"Cause: {self.cause}")
        if self.hints:
            if not self.cause:
                lines.append("")
            lines.append("Next steps:")
            for hint in self.hints:
                lines.append(f"  - ({hint.hint_code}) {hint.text}")
        return "\n".join(lines)

    def _format_location(self) -> list[str]:
        assert self.source is not None and self.span is not None
        source = self.source
        start = max(0, min(self.span.start, len(source)))
        line = source.count("\n", 0, start) + 1
        line_start = source.rfind("\n", 0, start) + 1
        line_end = source.find("\n", start)
        if line_end < 0:
            line_end = len(source)
        column = start - line_start + 1
        prefix = source[line_start:start].expandtabs(4)
        span_start = min(start, line_end)
        span_end = max(span_start, min(self.span.end, line_end))
        carets = "^" * max(1, span_end - span_start)
        return [
            f'  File "<matchspec>", line {line}, column {column}',
            "    " + source[line_start:line_end].expandtabs(4),
            "    " + " " * len(prefix) + carets,
        ]


def _locate(source: str, value: str, start: int = 0) -> Span | None:
    """Best-effort span for a validated value, or ``None`` when it cannot be found."""
    if not value:
        return None
    index = source.find(value, start)
    if index < 0:
        return None
    return Span(index, index + len(value))


class MatchSpec(NamedTuple):
    channel: str | None
    subdir: str | None
    name: str
    version: str | None
    build: str | None
    brackets: dict[str, str]


TWO_CHAR_OPS = ("==", "!=", "~=", "<=", ">=")
ONE_CHAR_OPS = ("<", ">", "!", "~", "=")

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


def split_channel(channel_text: str) -> tuple[str | None, str | None]:
    if "/" not in channel_text:
        return channel_text, None
    segments = channel_text.split("/")
    if len(segments) > 1 and segments[-1] in KNOWN_SUBDIRS:
        return "/".join(segments[:-1]), segments[-1]
    return channel_text, None


def is_plain_literal(version: str) -> bool:
    return not any(char in "=<>!~,|()*" for char in version)


def balanced_parens(version: str) -> bool:
    if "(" not in version and ")" not in version:
        return True
    depth = 0
    for char in version:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def validate_version(version: str, source: str) -> None:
    if version.endswith((",", "|", "(")) or version in ONE_CHAR_OPS + TWO_CHAR_OPS:
        raise InvalidMatchSpec(
            f"incomplete version expression {version!r}",
            source=source,
            span=_locate(source, version),
            cause="A version expression must name a version, not stop at an operator.",
            hints=(
                GuidanceHint(
                    "add the missing version after the operator",
                    "complete_version_expression",
                ),
            ),
        )
    if not balanced_parens(version):
        raise InvalidMatchSpec(
            f"unbalanced parentheses in version {version!r}",
            source=source,
            span=_locate(source, version),
            cause="Every '(' in a version expression needs a matching ')'.",
            hints=(
                GuidanceHint(
                    "add or remove a parenthesis to balance the expression",
                    "balance_version_parentheses",
                ),
            ),
        )


def validate_build(build: str, source: str) -> None:
    if not BUILD_RE.match(build):
        raise InvalidMatchSpec(
            f"invalid build {build!r}",
            source=source,
            span=_locate(source, build),
            cause="A build cannot contain whitespace, ',', '|', brackets, parentheses, or '='.",
            hints=(
                GuidanceHint(
                    "use valid build characters",
                    "use_valid_build_characters",
                ),
            ),
        )


def build_matchspec(
    channel: str | None,
    name: str,
    version: str | None,
    build: str | None,
    bracket_items: list[tuple[str, str]],
    *,
    fuzzy_version: bool,
    source: str,
    name_validated: bool = False,
) -> MatchSpec:
    if not name or (not name_validated and not NAME_RE.match(name)):
        raise InvalidMatchSpec(
            f"invalid package name {name!r}",
            source=source,
            span=_locate(source, name),
            cause="Package names use only letters, digits, '.', '-', '_', and '*'.",
            hints=(
                GuidanceHint(
                    "use letters, digits, '.', '-', '_', or '*'",
                    "use_valid_package_name",
                ),
            ),
        )
    if version is not None:
        validate_version(version, source)
    if build is not None:
        validate_build(build, source)

    if (
        fuzzy_version
        and build is None
        and version is not None
        and is_plain_literal(version)
    ):
        version = "=" + version

    brackets: dict[str, str] = {}
    for key, value in bracket_items:
        if key in brackets:
            first = source.find(key)
            raise InvalidMatchSpec(
                f"duplicate key {key!r}",
                source=source,
                span=_locate(source, key, first + 1 if first >= 0 else 0),
                cause="Each bracket key may appear only once.",
                hints=(
                    GuidanceHint("remove the duplicate key", "remove_duplicate_key"),
                ),
            )
        brackets[key] = value

    subdir: str | None = None
    if channel:
        channel, subdir = split_channel(channel)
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
