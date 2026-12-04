"""A py-rattler MatchSpec front end.

This module wraps :class:`rattler.MatchSpec` and maps its getters onto the
shared ``MatchSpec`` named tuple. Rattler parses and normalizes the string
itself, so the returned fields are rattler's values rather than the source
text. For example, ``foo=1.0`` yields the version ``1.0.*`` and a channel URL
is reduced to its last path segment. ``brackets`` is always empty because
rattler promotes every known key to a field.
"""

from rattler import MatchSpec as RattlerMatchSpec
from rattler.exceptions import InvalidMatchSpecError

from ...assembly import InvalidMatchSpec, MatchSpec


def parse_matchspec(spec: str) -> MatchSpec:
    """Parse a MatchSpec string with py-rattler."""
    try:
        parsed = RattlerMatchSpec(
            spec,
            strict=True,
            exact_names_only=False,
            extras=False,
            conditionals=False,
            flags=False,
        )
    except InvalidMatchSpecError as err:
        raise InvalidMatchSpec(
            str(err),
            source=spec,
            cause="py-rattler rejected the MatchSpec string.",
        ) from err
    return MatchSpec(
        channel=parsed.channel.name if parsed.channel is not None else None,
        subdir=parsed.subdir,
        name=parsed.name.normalized,
        version=parsed.version,
        build=parsed.build,
        brackets={},
    )
