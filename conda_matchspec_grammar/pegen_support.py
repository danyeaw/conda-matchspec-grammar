"""Semantic helpers called by the actions in the generated Pegen parser.

``matchspec.pegen`` is compiled into ``matchspec_parser.py``. Its actions call
the functions here to unquote string atoms and to hand the raw pieces to
:func:`conda_matchspec_grammar.assembly.build_matchspec`, which keeps
validation, fuzzy ``=`` promotion, and bracket promotion shared with the other
front ends.
"""

import token
from tokenize import TokenInfo
from typing import NamedTuple

from .assembly import MatchSpec, build_matchspec


class ParsedMatchSpec(NamedTuple):
    """The raw pieces a Pegen parse produces before shared assembly."""

    channel: str | None
    name: str
    version: str | None
    build: str | None
    fuzzy_version: bool
    brackets: list[tuple[str, str]]


def unquote(raw: str) -> str:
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


def atom(current: TokenInfo) -> str:
    """Return the value of a grammar atom, unquoting ``STRING`` tokens."""
    if current.type == token.STRING:
        return unquote(current.string)
    return current.string


def assemble(
    channel: str | None,
    package: tuple[str, tuple[str | None, str | None, bool]],
    brackets: list[tuple[str, str]] | None,
) -> ParsedMatchSpec:
    """Turn the grammar's raw pieces into the input for shared assembly."""
    name, fields = package
    version, build, fuzzy_version = fields
    return ParsedMatchSpec(
        channel,
        name,
        version,
        build,
        fuzzy_version,
        brackets or [],
    )


def build(parsed: ParsedMatchSpec, source: str) -> MatchSpec:
    """Run the shared assembly step over a parsed MatchSpec."""
    return build_matchspec(
        parsed.channel,
        parsed.name,
        parsed.version,
        parsed.build,
        parsed.brackets,
        fuzzy_version=parsed.fuzzy_version,
        source=source,
    )
