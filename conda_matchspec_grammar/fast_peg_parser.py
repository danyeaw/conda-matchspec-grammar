"""A fast scannerless PEG front end for MatchSpec.

The parser class lives in ``matchspec_fast_peg_parser.py``, which is generated
from ``matchspec.peg`` by ``python -m tools.build_fast_peg_parser``. The
generated module matches the raw string with direct control flow and calls the
semantic actions in ``fast_peg_actions.py``. It imports only ``re`` and the
package's own modules.

This wrapper matches the other front ends: the uncached entry point is
``_parse_uncached``, the public ``parse_matchspec`` uses an ``lru_cache`` of
immutable fields, and every call returns a fresh ``MatchSpec`` and ``brackets``
dict.
"""

from functools import lru_cache

from .assembly import MatchSpec
from .matchspec_fast_peg_parser import MatchSpecFastPegParser


def _parse_uncached(spec: str) -> MatchSpec:
    """Parse a MatchSpec string without consulting the cache."""
    return MatchSpecFastPegParser(spec).parse()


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
    """Parse a MatchSpec string with the fast PEG front end."""
    channel, subdir, name, version, build, brackets = _parse_cached(spec)
    return MatchSpec(channel, subdir, name, version, build, dict(brackets))
