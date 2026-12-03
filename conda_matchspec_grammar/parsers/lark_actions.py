"""Grammar-independent transformer actions shared by the Lark front ends.

The custom-lexer front end in :mod:`conda_matchspec_grammar.parsers.lark_custom_lexer`
and the contextual-lexer front end in
:mod:`conda_matchspec_grammar.parsers.lark_contextual_lexer` produce trees with
the same pieces: an optional channel, a ``package`` tuple, bracket item tuples,
and the whitespace and separator tokens that carry MatchSpec's whitespace rules.
This mixin turns those pieces into a :class:`MatchSpec` through
:func:`conda_matchspec_grammar.assembly.build_matchspec`. Each front end keeps
only the actions for its own extra rules.
"""

from lark import Token as LarkToken

from ..assembly import MatchSpec, build_matchspec

CHANNEL = "CHANNEL"


class MatchSpecActions:
    """Transformer mixin shared by the custom-lexer and contextual-lexer grammars."""

    source: str

    def _atom(self, child: object) -> str:
        return str(child)

    def matchspec(self, children: list) -> MatchSpec:
        channel: str | None = None
        package: tuple[str, str | None, str | None, bool] | None = None
        bracket_items: list[tuple[str, str]] = []
        for child in children:
            if isinstance(child, LarkToken) and child.type == CHANNEL:
                channel = str(child)
            elif type(child) is str:
                channel = child
            elif isinstance(child, tuple):
                package = child
            elif isinstance(child, list):
                bracket_items = child
        assert package is not None
        name, version, build, fuzzy_version = package
        return build_matchspec(
            channel,
            name,
            version,
            build,
            bracket_items,
            fuzzy_version=fuzzy_version,
            source=self.source,
        )

    def package(self, children: list) -> tuple[str, str | None, str | None, bool]:
        name = self._atom(children[0])
        version, build, fuzzy_version = children[1]
        return name, version, build, fuzzy_version

    def fuzzy_version(self, children: list) -> tuple[str, str | None, bool]:
        return str(children[1]), children[2], True

    def spaced_version(self, children: list) -> tuple[str | None, str | None, bool]:
        version, build = children[1]
        return version, build, False

    def operator_version(self, children: list) -> tuple[str, str | None, bool]:
        version = str(children[0]) + "".join(str(child) for child in children[1:-1])
        return version, children[-1], False

    def direct_version(self, children: list) -> tuple[str, str | None, bool]:
        return children[0]

    def absent_version(self, children: list) -> tuple[None, None, bool]:
        return None, None, False

    def version_tail(self, children: list) -> tuple[str | None, str | None]:
        if not children:
            return None, None
        return str(children[0]), children[1]

    def version_field(self, children: list) -> str:
        return "".join(str(child) for child in children)

    def version_start(self, children: list) -> str:
        return str(children[0])

    def eq_build(self, children: list) -> str:
        return str(children[1])

    def ws_build(self, children: list) -> str | None:
        return children[1]

    def no_build(self, children: list) -> None:
        return None

    def build_tail(self, children: list) -> str | None:
        if not children:
            return None
        return str(children[0])

    def build_field(self, children: list) -> str:
        return "".join(str(child) for child in children)

    def field_atom(self, children: list) -> str:
        return self._atom(children[0])

    def brackets(self, children: list) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for child in children:
            if isinstance(child, tuple):
                items.append(child)
            elif isinstance(child, list):
                items.extend(child)
        return items

    def bracket_item(self, children: list) -> tuple[str, str]:
        return str(children[0]), str(children[2])

    def key(self, children: list) -> str:
        return "".join(str(child) for child in children)

    def key_atom(self, children: list) -> str:
        return self._atom(children[0])

    def value(self, children: list) -> str:
        return "".join(str(child) for child in children)

    def value_atom(self, children: list) -> str:
        return self._atom(children[0])
