"""A parsimonious front end for MatchSpec, using ``matchspec.peg``.

Parsimonious is an interpretive PEG parser, so this front end is scannerless:
the grammar in ``matchspec.peg`` matches the raw string directly, with
whitespace and comments expressed as rules rather than lexer behavior. Every
grammar rule is a real PEG expression and the semantics are applied by walking
the parse tree with a :class:`~parsimonious.nodes.NodeVisitor`.

The visitor collects the same raw pieces as the other front ends and hands them
to :func:`conda_matchspec_grammar.assembly.build_matchspec`, which keeps
validation, fuzzy ``=`` promotion, and bracket promotion shared.
"""

import os
from functools import lru_cache

from parsimonious.exceptions import ParseError  # type: ignore[import-untyped]
from parsimonious.grammar import Grammar  # type: ignore[import-untyped]
from parsimonious.nodes import Node, NodeVisitor  # type: ignore[import-untyped]

from .assembly import InvalidMatchSpec, MatchSpec, build_matchspec

GRAMMAR_FILE = os.path.join(os.path.dirname(__file__), "matchspec.peg")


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


def _flatten_strings(value: object) -> list[str]:
    """Collect the string leaves of a nested list of visited tree values."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            parts.extend(_flatten_strings(item))
        return parts
    return []


def _collect_pairs(value: object) -> list[tuple[str, str]]:
    """Collect ``(key, value)`` bracket items from visited tree values."""
    if isinstance(value, tuple):
        return [value]
    if isinstance(value, list):
        pairs: list[tuple[str, str]] = []
        for item in value:
            pairs.extend(_collect_pairs(item))
        return pairs
    return []


class ParsimoniousMatchSpecVisitor(NodeVisitor):
    """Turn a parsimonious parse tree into a MatchSpec."""

    unwrapped_exceptions = (InvalidMatchSpec,)

    def __init__(self, source: str) -> None:
        self.source = source

    def generic_visit(self, node: Node, children: list) -> list:
        return children

    def visit_matchspec(self, node: Node, children: list) -> MatchSpec:
        channel = children[1][0] if children[1] else None
        name, version, build, fuzzy_version = children[2]
        items = children[3][0] if children[3] else []
        return build_matchspec(
            channel,
            name,
            version,
            build,
            items,
            fuzzy_version=fuzzy_version,
            source=self.source,
        )

    def visit_channel(self, node: Node, children: list) -> str | None:
        return "".join(_flatten_strings(children)) or None

    def visit_channel_atom(self, node: Node, children: list) -> str:
        value = children[0]
        return value if isinstance(value, str) else node.text

    def visit_package(
        self, node: Node, children: list
    ) -> tuple[str, str | None, str | None, bool]:
        name = children[0]
        version, build, fuzzy_version = children[1]
        return name, version, build, fuzzy_version

    def visit_version_opt(self, node: Node, children: list) -> tuple:
        return children[0]

    def visit_fuzzy_version(
        self, node: Node, children: list
    ) -> tuple[str, str | None, bool]:
        return children[1], children[2], True

    def visit_spaced_version(
        self, node: Node, children: list
    ) -> tuple[str | None, str | None, bool]:
        version, build = children[1]
        return version, build, False

    def visit_direct_version(
        self, node: Node, children: list
    ) -> tuple[str, str | None, bool]:
        version = children[0] + "".join(_flatten_strings(children[1]))
        return version, children[2], False

    def visit_absent(self, node: Node, children: list) -> tuple[None, None, bool]:
        return None, None, False

    def visit_version_start(self, node: Node, children: list) -> str:
        return node.text

    def visit_version_tail(self, node: Node, children: list) -> tuple:
        return children[0] if children else (None, None)

    def visit_version_pair(self, node: Node, children: list) -> tuple[str, str | None]:
        return children[0], children[1]

    def visit_version_field(self, node: Node, children: list) -> str:
        prefix = "=" if children[0] else ""
        return prefix + "".join(_flatten_strings(children[1]))

    def visit_build_opt(self, node: Node, children: list) -> str | None:
        return children[0]

    def visit_eq_build(self, node: Node, children: list) -> str:
        return children[1]

    def visit_ws_build(self, node: Node, children: list) -> str | None:
        return children[1]

    def visit_no_build(self, node: Node, children: list) -> None:
        return None

    def visit_build_tail(self, node: Node, children: list) -> str | None:
        return children[0] if children else None

    def visit_build_pair(self, node: Node, children: list) -> str:
        return children[0]

    def visit_build_field(self, node: Node, children: list) -> str:
        prefix = "=" if children[0] else ""
        return prefix + "".join(_flatten_strings(children[1]))

    def visit_field_atom(self, node: Node, children: list) -> str:
        value = children[0]
        return value if isinstance(value, str) else node.text

    def visit_brackets(self, node: Node, children: list) -> list[tuple[str, str]]:
        return _collect_pairs(children)

    def visit_bracket_tail(self, node: Node, children: list) -> list[tuple[str, str]]:
        return _collect_pairs(children)

    def visit_bracket_item(self, node: Node, children: list) -> tuple[str, str]:
        return children[0], children[2]

    def visit_key(self, node: Node, children: list) -> str:
        return "".join(_flatten_strings(children))

    def visit_key_atom(self, node: Node, children: list) -> str:
        value = children[0]
        return value if isinstance(value, str) else node.text

    def visit_value(self, node: Node, children: list) -> str:
        return "".join(_flatten_strings(children))

    def visit_value_atom(self, node: Node, children: list) -> str:
        value = children[0]
        return value if isinstance(value, str) else node.text

    def visit_eq(self, node: Node, children: list) -> str:
        return node.text

    def visit_string(self, node: Node, children: list) -> str:
        return _unquote(node.text)

    def visit_text(self, node: Node, children: list) -> str:
        return node.text


_grammar_instance: Grammar | None = None


def _grammar() -> Grammar:
    global _grammar_instance
    if _grammar_instance is None:
        with open(GRAMMAR_FILE, encoding="utf-8") as handle:
            _grammar_instance = Grammar(handle.read())
    return _grammar_instance


def parse_tree(spec: str) -> Node:
    """Parse a MatchSpec string into a parsimonious tree, for grammar tests."""
    try:
        return _grammar().parse(spec)
    except ParseError as exc:
        raise InvalidMatchSpec(str(exc)) from exc


def _parse_uncached(spec: str) -> MatchSpec:
    """Parse a MatchSpec string without consulting the cache."""
    return ParsimoniousMatchSpecVisitor(spec).visit(parse_tree(spec))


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
    """Parse a MatchSpec string with the parsimonious front end."""
    channel, subdir, name, version, build, brackets = _parse_cached(spec)
    return MatchSpec(channel, subdir, name, version, build, dict(brackets))
