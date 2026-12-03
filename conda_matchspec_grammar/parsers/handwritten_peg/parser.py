"""The handwritten, single-pass PEG MatchSpec parser.

The parser implements the MatchSpec syntax from CEP 29:
https://github.com/conda/ceps/blob/main/cep-0029.md

It scans the input once with a character cursor and parses the optional
channel/subdir group, the positional ``name [version [build]]`` group, and the
trailing ``[key=value, ...]`` group into a :class:`MatchSpec` named tuple.
Version expressions are kept as uninterpreted strings so that ``VersionSpec``
handling stays out of scope.

The grammar is::

    matchspec     -> [ channel_group '::' ] package [ brackets ]
    channel_group -> channel [ '/' subdir ]
    package       -> name [ version_part ]
    version_part  -> version_expr [ (' ' | '=') build ]
    brackets      -> '[' [ kv ( (',' | ' ')? kv )* ] ']'

:mod:`conda_matchspec_grammar.tokenizer` supplies the token stream used by the
LALR, regex, and Pegen front ends. This parser does not tokenize; it reads raw
characters directly.
"""

import re
from functools import lru_cache
from typing import NoReturn

from ...assembly import (
    NAME_RE,
    GuidanceHint,
    InvalidMatchSpec,
    MatchSpec,
    Span,
    build_matchspec,
)

__all__ = ["InvalidMatchSpec", "MatchSpec", "parse_matchspec"]

_ATTACHED_VERSION_STARTS = ("!=", "~=", "<=", ">=", "<", ">")
_WS_RE = re.compile(r"\s*")
_WS_CHAR_RE = re.compile(r"\s")
_SPECIAL_RE = re.compile(r"[#\"':]")
_ATOM_STOP_RE = re.compile(r"[\s#/\[\](),\|\<>!~='\"]")
_VERSION_STOP_RE = re.compile(r"[\s\[='\"]")
_KEY_STOP_RE = re.compile(r"[\s,\]=]|['\"]")
_VALUE_STOP_RE = re.compile(r"[\s,\]]|['\"]")


class Parser:
    """Character-level parser over one MatchSpec string."""

    __slots__ = ("channel_sep", "end", "pos", "source", "text")

    source: str
    text: str
    pos: int
    end: int
    channel_sep: int | None

    def __init__(self, source: str) -> None:
        self.source = source
        self.pos = 0
        self.channel_sep = None

        if (
            "#" not in source
            and "::" not in source
            and "'" not in source
            and '"' not in source
        ):
            self.text = source
            self.end = len(source)
            return

        index = 0
        size = len(source)
        while True:
            match = _SPECIAL_RE.search(source, index)
            if match is None:
                index = size
                break
            index = match.start()
            char = source[index]
            if char == "#":
                break
            if char in "'\"":
                quote = char
                start = index
                index += 1
                while index < size and source[index] != quote:
                    if source[index] == "\\" and index + 1 < size:
                        index += 2
                    else:
                        index += 1
                if index >= size:
                    self.fail(
                        "unterminated quoted value",
                        start=start,
                        end=size,
                        cause="A quoted value must be closed with the same quote character.",
                        hints=(
                            GuidanceHint(
                                "add the matching quote before the end",
                                "close_quoted_value",
                            ),
                        ),
                    )
                index += 1
                continue
            if not source.startswith("::", index):
                index += 1
                continue
            if self.channel_sep is None:
                self.channel_sep = index
            index += 2

        self.text = source[:index]
        self.end = len(self.text)

    def peek(self, offset: int = 0) -> str | None:
        index = self.pos + offset
        if index < self.end:
            return self.text[index]
        return None

    def skip_ws(self) -> None:
        match = _WS_RE.match(self.text, self.pos)
        if match is not None:
            self.pos = match.end()

    def consume(self, char: str) -> bool:
        if self.pos < self.end and self.text[self.pos] == char:
            self.pos += 1
            return True
        return False

    def fail(
        self,
        message: str,
        *,
        start: int | None = None,
        end: int | None = None,
        cause: str | None = None,
        hints: tuple[GuidanceHint, ...] = (),
    ) -> NoReturn:
        if start is None:
            start = self.pos
        if end is None:
            end = start + 1
        raise InvalidMatchSpec(
            message,
            source=self.source,
            span=Span(start, end),
            cause=cause,
            hints=hints,
        )

    def parse(self) -> MatchSpec:
        self.skip_ws()
        channel = self.channel_group()
        name, version, build, fuzzy_version = self.package()
        brackets = self.brackets()

        self.skip_ws()
        if self.pos < self.end:
            self.fail(
                "unexpected text after the package",
                start=self.pos,
                end=self.end,
                cause="Only a package name, version, build, and bracket section may follow the channel.",
                hints=(
                    GuidanceHint(
                        "delete the extra text or move it into `[...]`",
                        "remove_trailing_text",
                    ),
                ),
            )

        return build_matchspec(
            channel,
            name,
            version,
            build,
            brackets,
            fuzzy_version=fuzzy_version,
            source=self.source,
            name_validated=True,
        )

    def channel_group(self) -> str | None:
        separator = self.channel_sep
        if separator is None:
            return None

        raw = self.text[self.pos : separator]
        if "'" in raw or '"' in raw:
            parts: list[str] = []
            index = self.pos
            while index < separator:
                char = self.text[index]
                if char in "'\"":
                    self.pos = index
                    parts.append(self.quoted())
                    index = self.pos
                    continue
                if char.isspace():
                    self.pos = index
                    self.fail(
                        "whitespace in the channel group",
                        cause="No whitespace is allowed around the '::' channel separator.",
                        hints=(
                            GuidanceHint(
                                "write `conda-forge::numpy` with no spaces around `::`",
                                "remove_channel_whitespace",
                            ),
                        ),
                    )
                parts.append(char)
                index += 1
            channel_text = "".join(parts)
        else:
            match = _WS_CHAR_RE.search(raw)
            if match is not None:
                self.pos += match.start()
                self.fail(
                    "whitespace in the channel group",
                    cause="No whitespace is allowed around the '::' channel separator.",
                    hints=(
                        GuidanceHint(
                            "write `conda-forge::numpy` with no spaces around `::`",
                            "remove_channel_whitespace",
                        ),
                    ),
                )
            channel_text = raw

        self.pos = separator + 2
        if self.pos < self.end and _WS_CHAR_RE.match(self.text, self.pos) is not None:
            self.fail(
                "whitespace in the channel group",
                cause="No whitespace is allowed around the '::' channel separator.",
                hints=(
                    GuidanceHint(
                        "write `conda-forge::numpy` with no spaces around `::`",
                        "remove_channel_whitespace",
                    ),
                ),
            )
        return channel_text or None

    def package(self) -> tuple[str, str | None, str | None, bool]:
        self.skip_ws()
        if self.pos >= self.end:
            self.fail(
                "missing package name",
                start=self.pos,
                end=self.pos,
                cause="Every MatchSpec needs a package name.",
                hints=(
                    GuidanceHint("write a name such as `numpy`", "add_package_name"),
                ),
            )

        start = self.pos
        name = self.read_atom()
        invalid_name_hints = (
            GuidanceHint(
                "use letters, digits, '.', '-', '_', or '*'",
                "use_valid_package_name",
            ),
        )
        invalid_name_cause = "Package names use only letters, digits, '.', '-', '_', and '*'."
        if not name:
            self.fail(
                f"invalid package name {self.text[start : start + 1]!r}",
                start=start,
                end=min(start + 1, self.end),
                cause=invalid_name_cause,
                hints=invalid_name_hints,
            )
        if not NAME_RE.match(name):
            self.fail(
                f"invalid package name {name!r}",
                start=start,
                end=self.pos,
                cause=invalid_name_cause,
                hints=invalid_name_hints,
            )

        if self.pos >= self.end or self.text[self.pos] == "[":
            return name, None, None, False

        fuzzy_version = False
        if self.text[self.pos].isspace():
            self.skip_ws()
            if self.pos >= self.end or self.text[self.pos] == "[":
                return name, None, None, False
        elif self.text[self.pos] == "=":
            if not self.text.startswith("==", self.pos):
                self.pos += 1
                fuzzy_version = True
        elif not self.text.startswith(_ATTACHED_VERSION_STARTS, self.pos):
            return name, None, None, False

        version, separator = self.version_part()
        if version is None:
            self.fail(
                "missing version after '='",
                start=self.pos - 1,
                end=self.pos,
                cause="The '=' separator must be followed by a version.",
                hints=(
                    GuidanceHint(
                        "add a version, e.g. `numpy=1.21`, or remove the `=`",
                        "add_version_after_equals",
                    ),
                ),
            )

        self.consume_separator(separator)
        if separator == "equals" and (
            self.pos >= self.end
            or self.text[self.pos] == "["
            or self.text[self.pos].isspace()
        ):
            self.fail(
                "missing build after '='",
                start=self.pos - 1,
                end=self.pos,
                cause="The '=' separator must be followed by a build.",
                hints=(
                    GuidanceHint(
                        "add a build or separate it with a space",
                        "add_build_after_equals",
                    ),
                ),
            )

        build: str | None = None
        if (
            self.pos < self.end
            and self.text[self.pos] != "["
            and not self.text[self.pos].isspace()
        ):
            build, separator = self.version_part()
            if build is not None:
                self.consume_separator(separator)
                if (
                    self.pos < self.end
                    and self.text[self.pos] != "["
                    and not self.text[self.pos].isspace()
                ):
                    stop = self.pos
                    while (
                        stop < self.end
                        and not self.text[stop].isspace()
                        and self.text[stop] != "["
                    ):
                        stop += 1
                    self.fail(
                        "too many positional fields",
                        start=self.pos,
                        end=stop,
                        cause="A package accepts only a version and a build after its name.",
                        hints=(
                            GuidanceHint(
                                "move the extra field into `[...]` or remove it",
                                "remove_extra_positional_field",
                            ),
                        ),
                    )
                if separator == "equals" and (
                    self.pos >= self.end or self.text[self.pos] == "["
                ):
                    self.fail(
                        "missing build after '='",
                        start=self.pos - 1,
                        end=self.pos,
                        cause="The '=' separator must be followed by a build.",
                        hints=(
                            GuidanceHint(
                                "add a build or separate it with a space",
                                "add_build_after_equals",
                            ),
                        ),
                    )

        return name, version, build, fuzzy_version

    def read_atom(self) -> str:
        start = self.pos
        match = _ATOM_STOP_RE.search(self.text, start)
        stop = match.start() if match is not None else self.end
        channel_sep = self.text.find("::", start)
        if channel_sep != -1 and channel_sep < stop:
            stop = channel_sep
        self.pos = stop
        return self.text[start:stop]

    def version_part(self) -> tuple[str | None, str | None]:
        parts: list[str] = []
        separator: str | None = None
        while self.pos < self.end:
            match = _VERSION_STOP_RE.search(self.text, self.pos)
            if match is None:
                parts.append(self.text[self.pos : self.end])
                self.pos = self.end
                break
            index = match.start()
            if index > self.pos:
                parts.append(self.text[self.pos : index])
                self.pos = index
            char = self.text[self.pos]
            if char.isspace():
                separator = "space"
                break
            if char == "[":
                break
            if char in "'\"":
                parts.append(self.quoted())
                continue
            previous = self.text[self.pos - 1] if self.pos else ""
            if previous in "!~<>":
                parts.append("=")
                self.pos += 1
                continue
            if self.text.startswith("==", self.pos):
                parts.append("==")
                self.pos += 2
                continue
            if not parts:
                parts.append("=")
                self.pos += 1
                continue
            separator = "equals"
            break
        if not parts:
            return None, separator
        return "".join(parts), separator

    def consume_separator(self, separator: str | None) -> None:
        if separator == "space":
            self.skip_ws()
        elif separator == "equals":
            self.pos += 1

    def brackets(self) -> list[tuple[str, str]]:
        self.skip_ws()
        if self.pos >= self.end or self.text[self.pos] != "[":
            return []

        open_bracket = self.pos
        close_bracket = open_bracket
        self.pos += 1
        brackets: list[tuple[str, str]] = []
        while True:
            self.skip_ws()
            if self.pos >= self.end:
                self.fail(
                    "missing closing ']'",
                    start=open_bracket,
                    end=open_bracket + 1,
                    cause="Every '[' must be closed with a matching ']'.",
                    hints=(
                        GuidanceHint(
                            "add `]` at the end of the bracket section",
                            "add_closing_bracket",
                        ),
                    ),
                )
            char = self.text[self.pos]
            if char == "]":
                close_bracket = self.pos
                self.pos += 1
                break
            if char == ",":
                self.pos += 1
                continue

            key_start = self.pos
            key_parts: list[str] = []
            while True:
                match = _KEY_STOP_RE.search(self.text, self.pos)
                if match is None:
                    key_parts.append(self.text[self.pos : self.end])
                    self.pos = self.end
                    self.fail(
                        "missing closing ']'",
                        start=open_bracket,
                        end=open_bracket + 1,
                        cause="Every '[' must be closed with a matching ']'.",
                        hints=(
                            GuidanceHint(
                                "add `]` at the end of the bracket section",
                                "add_closing_bracket",
                            ),
                        ),
                    )
                index = match.start()
                if index > self.pos:
                    key_parts.append(self.text[self.pos : index])
                    self.pos = index
                char = self.text[self.pos]
                if char in "'\"":
                    key_parts.append(self.quoted())
                    continue
                if char.isspace() or char in ",]":
                    partial_key = "".join(key_parts)
                    self.fail(
                        "expected '=' or ',' after the bracket key",
                        cause="A bracket key must be followed by '=' and a value.",
                        hints=(
                            GuidanceHint(
                                f"write `{partial_key or 'key'}=value` or insert a comma",
                                "write_key_equals_value",
                            ),
                        ),
                    )
                previous = self.text[self.pos - 1] if self.pos else ""
                if previous in "!~<>":
                    key_parts.append("=")
                    self.pos += 1
                    continue
                if self.text.startswith("==", self.pos):
                    key_parts.append("==")
                    self.pos += 2
                    continue
                break
            if not key_parts:
                self.fail(
                    "missing bracket key",
                    cause="Each bracket entry needs a key before '='.",
                    hints=(
                        GuidanceHint("add a key before `=`", "add_bracket_key"),
                    ),
                )
            key = "".join(key_parts)
            key_end = self.pos
            self.pos += 1

            if self.pos >= self.end:
                self.fail(
                    "missing closing ']'",
                    start=open_bracket,
                    end=open_bracket + 1,
                    cause="Every '[' must be closed with a matching ']'.",
                    hints=(
                        GuidanceHint(
                            "add `]` at the end of the bracket section",
                            "add_closing_bracket",
                        ),
                    ),
                )
            char = self.text[self.pos]
            if char in "'\"":
                quote_start = self.pos
                value = self.quoted()
                if value == "":
                    self.fail(
                        f"missing value for {key!r}",
                        start=quote_start,
                        end=self.pos,
                        cause="Each bracket key must have a value after '='.",
                        hints=(
                            GuidanceHint(
                                "add a value after `=`", "add_bracket_value"
                            ),
                        ),
                    )
            else:
                value_start = self.pos
                value_parts: list[str] = []
                while self.pos < self.end:
                    match = _VALUE_STOP_RE.search(self.text, self.pos)
                    if match is None:
                        value_parts.append(self.text[self.pos : self.end])
                        self.pos = self.end
                        break
                    index = match.start()
                    if index > self.pos:
                        value_parts.append(self.text[self.pos : index])
                        self.pos = index
                    if self.text[self.pos] in "'\"":
                        value_parts.append(self.quoted())
                        continue
                    break
                if not value_parts:
                    self.fail(
                        f"missing value for {key!r}",
                        start=key_start,
                        end=key_end,
                        cause="Each bracket key must have a value after '='.",
                        hints=(
                            GuidanceHint(
                                "add a value after `=`", "add_bracket_value"
                            ),
                        ),
                    )
                value = "".join(value_parts)
                if value == "":
                    self.fail(
                        f"missing value for {key!r}",
                        start=value_start,
                        end=self.pos,
                        cause="Each bracket key must have a value after '='.",
                        hints=(
                            GuidanceHint(
                                "add a value after `=`", "add_bracket_value"
                            ),
                        ),
                    )
            brackets.append((key, value))

            self.skip_ws()
            if self.pos < self.end and self.text[self.pos] == ",":
                self.pos += 1

        self.skip_ws()
        if self.pos < self.end and self.text[self.pos] == "[":
            self.fail(
                "multiple bracket sections",
                start=self.pos,
                end=self.pos + 1,
                cause="A MatchSpec may contain only one bracket section.",
                hints=(
                    GuidanceHint(
                        "move the entries into the first section",
                        "merge_bracket_sections",
                    ),
                ),
            )
        if not brackets:
            self.fail(
                "empty bracket section",
                start=close_bracket,
                end=close_bracket + 1,
                cause="A bracket section must contain at least one key=value pair.",
                hints=(
                    GuidanceHint(
                        "add an entry, e.g. 'foo[build=py312_0]', or remove '[]'",
                        "add_bracket_item",
                    ),
                ),
            )
        return brackets

    def quoted(self) -> str:
        start = self.pos
        quote = self.text[self.pos]
        self.pos += 1
        value: list[str] = []
        while self.pos < self.end and self.text[self.pos] != quote:
            char = self.text[self.pos]
            if char == "\\" and self.pos + 1 < self.end:
                value.append(self.text[self.pos + 1])
                self.pos += 2
            else:
                value.append(char)
                self.pos += 1
        if self.pos >= self.end:
            self.pos = start
            self.fail(
                "unterminated quoted value",
                start=start,
                end=len(self.source),
                cause="A quoted value must be closed with the same quote character.",
                hints=(
                    GuidanceHint(
                        "add the matching quote before the end",
                        "close_quoted_value",
                    ),
                ),
            )
        self.pos += 1
        return "".join(value)


def _parse_uncached(spec: str) -> MatchSpec:
    """Parse a MatchSpec string without consulting the cache."""
    return Parser(spec).parse()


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
    """Parse a MatchSpec string into a :class:`MatchSpec` named tuple."""
    channel, subdir, name, version, build, brackets = _parse_cached(spec)
    return MatchSpec(channel, subdir, name, version, build, dict(brackets))
