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


class InvalidMatchSpec(ValueError):
    """Raised when a MatchSpec string does not follow the CEP 29 grammar."""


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
            f"incomplete version expression {version!r} in {source!r}"
        )
    if not balanced_parens(version):
        raise InvalidMatchSpec(
            f"unbalanced parentheses in version {version!r} in {source!r}"
        )


def validate_build(build: str, source: str) -> None:
    if not BUILD_RE.match(build):
        raise InvalidMatchSpec(f"invalid build {build!r} in {source!r}")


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
        raise InvalidMatchSpec(f"invalid package name {name!r} in {source!r}")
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
            raise InvalidMatchSpec(f"duplicate key {key!r} in {source!r}")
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
