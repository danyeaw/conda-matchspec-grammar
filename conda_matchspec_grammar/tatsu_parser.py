"""A TatSu front end for MatchSpec, using ``matchspec.tatsu``.

TatSu compiles the EBNF-style PEG grammar into a packrat parser. Like the
parsimonious front end, this one is scannerless: whitespace, comments, and
bracket separators are explicit grammar rules rather than lexer behavior. A
semantics class walks the resulting AST and hands the same raw pieces to
:func:`conda_matchspec_grammar.assembly.build_matchspec` as the other front
ends.
"""

import os
from functools import lru_cache

import tatsu  # type: ignore[import-untyped]
from tatsu.exceptions import ParseError  # type: ignore[import-untyped]

from .assembly import InvalidMatchSpec, MatchSpec, build_matchspec

GRAMMAR_FILE = os.path.join(os.path.dirname(__file__), "matchspec.tatsu")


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


class TatSuMatchSpecSemantics:
    """Turn a TatSu AST into a MatchSpec."""

    def __init__(self, source: str) -> None:
        self.source = source

    def matchspec(self, ast) -> MatchSpec:
        name, version, build, fuzzy_version = ast.package
        return build_matchspec(
            ast.ch,
            name,
            version,
            build,
            ast.br or [],
            fuzzy_version=fuzzy_version,
            source=self.source,
        )

    def channel(self, ast) -> str | None:
        if isinstance(ast, str):
            return None
        return "".join(ast.atoms) or None

    def channel_atom(self, ast) -> str:
        return ast

    def package(self, ast) -> tuple[str, str | None, str | None, bool]:
        version, build, fuzzy_version = ast.pkgversion or (None, None, False)
        return ast.pkgname, version, build, fuzzy_version

    def version_opt(self, ast) -> tuple:
        return ast

    def fuzzy_version(self, ast) -> tuple[str, str | None, bool]:
        return ast.version, ast.build, True

    def spaced_version(self, ast) -> tuple[str | None, str | None, bool]:
        version, build = ast.tail
        return version, build, False

    def direct_version(self, ast) -> tuple[str, str | None, bool]:
        version = ast.start + "".join(ast.atoms)
        return version, ast.build, False

    def version_start(self, ast) -> str:
        return ast

    def version_tail(self, ast) -> tuple:
        return ast.pair if ast.pair is not None else (None, None)

    def version_pair(self, ast) -> tuple[str, str | None]:
        return ast.version, ast.build

    def version_field(self, ast) -> str:
        prefix = "=" if ast.prefix else ""
        return prefix + "".join(ast.atoms)

    def build_opt(self, ast) -> str | None:
        return ast

    def eq_build(self, ast) -> str:
        return ast.field

    def ws_build(self, ast) -> str | None:
        return ast.tail

    def build_tail(self, ast) -> str | None:
        return ast.field

    def build_field(self, ast) -> str:
        prefix = "=" if ast.prefix else ""
        return prefix + "".join(ast.atoms)

    def field_atom(self, ast) -> str:
        return ast

    def brackets(self, ast) -> list[tuple[str, str]]:
        return [ast.item] + (ast.tail or [])

    def bracket_tail(self, ast) -> list[tuple[str, str]]:
        if isinstance(ast, str):
            return []
        return [ast.item] + (ast.tail or [])

    def bracket_item(self, ast) -> tuple[str, str]:
        return ast.key, ast.value

    def key(self, ast) -> str:
        return "".join(ast)

    def key_atom(self, ast) -> str:
        return ast

    def value(self, ast) -> str:
        return "".join(ast)

    def value_atom(self, ast) -> str:
        return ast

    def eq(self, ast) -> str:
        return "="

    def two_char_op(self, ast) -> str:
        return ast

    def one_char_op(self, ast) -> str:
        return ast

    def string(self, ast) -> str:
        return _unquote(ast)

    def text(self, ast) -> str:
        return ast


def _describe(exc: BaseException) -> str:
    """Render a TatSu error, tolerating its line lookup on empty input."""
    try:
        return str(exc)
    except IndexError:
        return type(exc).__name__


_parser_instance = None


def _parser():
    global _parser_instance
    if _parser_instance is None:
        with open(GRAMMAR_FILE, encoding="utf-8") as handle:
            _parser_instance = tatsu.compile(handle.read())
    return _parser_instance


def parse_tree(spec: str):
    """Parse a MatchSpec string into a TatSu AST, for grammar tests."""
    try:
        return _parser().parse(spec)
    except ParseError as exc:
        raise InvalidMatchSpec(_describe(exc)) from exc


def _parse_uncached(spec: str) -> MatchSpec:
    """Parse a MatchSpec string without consulting the cache."""
    try:
        return _parser().parse(spec, semantics=TatSuMatchSpecSemantics(spec))
    except ParseError as exc:
        raise InvalidMatchSpec(_describe(exc)) from exc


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
    """Parse a MatchSpec string with the TatSu front end."""
    channel, subdir, name, version, build, brackets = _parse_cached(spec)
    return MatchSpec(channel, subdir, name, version, build, dict(brackets))
