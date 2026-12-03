"""A deterministic pool of MatchSpec strings for the parser benchmarks."""

from itertools import product

from tests.corpus import CORPUS, NEGATIVE_CASES
from tests.spec_cases import ACCEPT_FILES, REJECT_FILES, load_specs

CHANNELS = (
    None,
    "conda-forge::",
    "conda-forge/linux-64::",
    "*/linux-64::",
    "defaults::",
)

NAMES = ("numpy", "somepkg", "*", "python")

VERSIONS = (
    None,
    "1.2",
    "1.2.*",
    ">=1.2,<2",
    "=1.2",
    "==1.2",
    "!=1.2",
    "~=1.2",
    "*",
)

BUILDS = (None, "py39_0", "*gpu*", "*")

BRACKETS = (
    None,
    "[build=py39_0]",
    "[version='>=1.2',build=py39_0]",
    "[channel=conda-forge,subdir=linux-64]",
)

BUILD_SEPARATORS = (" ", "=")
BRACKET_SEPARATORS = ("", " ")
GENERATED_LIMIT = 500


def _format_package(
    name: str,
    version: str | None,
    build: str | None,
    build_separator: str,
    brackets: str | None,
    bracket_separator: str,
) -> str:
    if version is None:
        package = name
    elif version[0] in "<>=!~":
        package = name + version
    else:
        package = name + " " + version
    if build is not None:
        package += build_separator + build
    if brackets is not None:
        package += bracket_separator + brackets
    return package


def _generated_specs(limit: int = GENERATED_LIMIT) -> list[str]:
    specs = [
        (channel or "")
        + _format_package(name, version, build, build_sep, brackets, bracket_sep)
        for channel, name, version, build, brackets, build_sep, bracket_sep in product(
            CHANNELS,
            NAMES,
            VERSIONS,
            BUILDS,
            BRACKETS,
            BUILD_SEPARATORS,
            BRACKET_SEPARATORS,
        )
    ]
    specs = list(dict.fromkeys(specs))
    if len(specs) <= limit:
        return specs
    step = max(1, len(specs) // limit)
    return specs[::step][:limit]


def _build_pool() -> list[str]:
    specs = [case.spec for case in CORPUS]
    specs += list(NEGATIVE_CASES)
    for filename in ACCEPT_FILES + REJECT_FILES:
        specs += load_specs(filename)
    specs += _generated_specs()
    return list(dict.fromkeys(specs))


SPEC_POOL = _build_pool()
