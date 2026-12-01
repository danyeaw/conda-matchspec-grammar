"""Semantic actions for the generated fast PEG parser.

The generated parser in ``matchspec_fast_peg_parser.py`` calls these functions
with the values of the children each rule needs. They reproduce the
parsimonious visitor semantics and call ``assembly.build_matchspec`` for the
validation and promotion every front end shares.
"""

from .assembly import MatchSpec, build_matchspec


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


def matchspec_values(
    channel: str | None,
    package: tuple,
    brackets: list[tuple[str, str]] | None,
    source: str,
) -> MatchSpec:
    name, version, build, fuzzy = package
    return build_matchspec(
        channel,
        name,
        version,
        build,
        brackets or [],
        fuzzy_version=fuzzy,
        source=source,
    )


def channel(value: object) -> str | None:
    if isinstance(value, list):
        return "".join(value[0]) or None
    return None


def package(value: list) -> tuple:
    return value[0], value[1][0], value[1][1], value[1][2]


def fuzzy_version(value: list) -> tuple:
    return value[1], value[2], True


def spaced_version(value: list) -> tuple:
    version_tail = value[1]
    return version_tail[0], version_tail[1], False


def direct_version(value: list) -> tuple:
    return value[0] + "".join(value[1]), value[2], False


def absent(value: object) -> tuple:
    return None, None, False


def version_tail(value: tuple | None) -> tuple:
    return value if value is not None else (None, None)


def version_pair(value: list) -> tuple:
    return value[0], value[1]


def field(value: list) -> str:
    prefix = "=" if value[0] else ""
    return prefix + "".join(value[1])


def eq_build(value: list) -> str:
    return value[1]


def ws_build(value: list) -> str | None:
    return value[1]


def build_pair(value: list) -> str:
    return value[0]


def brackets(value: list) -> list[tuple[str, str]]:
    return [value[2]] + (value[3] or [])


def bracket_tail(value: object) -> list[tuple[str, str]]:
    if isinstance(value, list):
        return [value[1]] + (value[2] or [])
    return []


def bracket_item(value: list) -> tuple[str, str]:
    return value[0], value[2]


def join(value: list) -> str:
    return "".join(value)


def matched_text(value: object, text: str) -> str:
    return text


def string(value: object, text: str) -> str:
    return _unquote(text)
