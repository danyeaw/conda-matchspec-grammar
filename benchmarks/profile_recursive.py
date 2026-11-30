"""Profile the recursive-descent MatchSpec parser.

The harness separates attribution from measurement.  Timing commands use
``time.perf_counter_ns`` with several rounds and report medians; profiler
commands use ``cProfile`` or manual checkpoints and must not be read as timings.
All uncached measurements call ``matchspec._parse_uncached`` directly so the
public ``lru_cache`` cannot mask costs.  Caches are cleared before each cold
phase.

Usage:

    python benchmarks/profile_recursive.py timing
    python benchmarks/profile_recursive.py scaling
    python benchmarks/profile_recursive.py counts
    python benchmarks/profile_recursive.py cprofile [--dump]
    python benchmarks/profile_recursive.py micro
    python benchmarks/profile_recursive.py allocation

Artifacts, when requested, go to ``.benchmark/`` which is ignored by git.
"""

import argparse
import cProfile
import gc
import platform
import pstats
import statistics
import struct
import sys
import time
import tracemalloc
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NamedTuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from benchmarks import workloads
from benchmarks.spec_pool import SPEC_POOL
from conda_matchspec_grammar import matchspec, regex_parser
from conda_matchspec_grammar.matchspec import InvalidMatchSpec

ROUNDS = 5
RUNS = 3
SCALING_TARGET_CHARS = 20_000
ARTIFACT_DIR = Path(".benchmark")


class _TokenSummary(NamedTuple):
    specs: int
    tokenized: int
    untokenizable: int
    tokens: int
    ws_tokens: int
    per_spec: list[int]


class _ChannelSummary(NamedTuple):
    calls: int
    specs_with_separator: int
    tokens_scanned: int
    slice_entries: int


class _Timer:
    def __init__(self) -> None:
        self.calls = 0
        self.ns = 0

    def wrap(self, function: Callable[..., Any]) -> Callable[..., Any]:
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter_ns()
            try:
                return function(*args, **kwargs)
            finally:
                self.ns += time.perf_counter_ns() - start
                self.calls += 1

        return wrapped


def _format_ns(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f} ms"
    if value >= 1_000:
        return f"{value / 1_000:.2f} us"
    return f"{value:.0f} ns"


def _share(part: float, total: float) -> float:
    return 100.0 * part / total if total else 0.0


def _print_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(str(cell)))
    print(
        "  ".join(header.ljust(widths[index]) for index, header in enumerate(headers))
    )
    print("  ".join("-" * width for width in widths))
    for row in rows:
        print(
            "  ".join(str(cell).ljust(widths[index]) for index, cell in enumerate(row))
        )


def _print_header() -> None:
    parameters = matchspec._parse_cached.cache_parameters()
    print(f"python: {platform.python_version()}")
    print(f"platform: {platform.platform()}")
    print(f"lru_cache maxsize: {parameters['maxsize']}")
    print(f"timing: {ROUNDS} rounds x {RUNS} runs, median, gc disabled")
    print(f"pool size: {len(SPEC_POOL)}")
    print()


def _cache_line(info: Any) -> str:
    return (
        f"hits={info.hits:,} misses={info.misses:,} "
        f"currsize={info.currsize:,} maxsize={info.maxsize}"
    )


def _clear_caches() -> None:
    matchspec._parse_cached.cache_clear()
    regex_parser._parse_cached.cache_clear()


def _attempt(parse: Callable[[str], object], spec: str) -> None:
    try:
        parse(spec)
    except InvalidMatchSpec:
        pass


def _time_pass(
    parse: Callable[[str], object],
    specs: Sequence[str],
    *,
    repeat: int = 1,
) -> int:
    samples: list[int] = []
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        for _ in range(ROUNDS):
            for _ in range(RUNS):
                start = time.perf_counter_ns()
                for _ in range(repeat):
                    for spec in specs:
                        _attempt(parse, spec)
                samples.append(time.perf_counter_ns() - start)
    finally:
        if was_enabled:
            gc.enable()
    samples.sort()
    return samples[len(samples) // 2]


def _least_squares_slope(points: Sequence[tuple[float, float]]) -> float:
    count = len(points)
    sum_x = sum(x for x, _ in points)
    sum_y = sum(y for _, y in points)
    sum_xx = sum(x * x for x, _ in points)
    sum_xy = sum(x * y for x, y in points)
    denominator = count * sum_xx - sum_x * sum_x
    if denominator == 0:
        return 0.0
    return (count * sum_xy - sum_x * sum_y) / denominator


def _median(values: Sequence[int]) -> float:
    return float(statistics.median(values)) if values else 0.0


def _collect_token_summary(specs: Sequence[str]) -> _TokenSummary:
    tokens = 0
    ws_tokens = 0
    per_spec: list[int] = []
    untokenizable = 0
    for spec in specs:
        try:
            spec_tokens = matchspec.tokenize(spec)
        except InvalidMatchSpec:
            untokenizable += 1
            continue
        tokens += len(spec_tokens)
        ws_tokens += sum(1 for token in spec_tokens if token.kind == matchspec.WS)
        per_spec.append(len(spec_tokens))
    return _TokenSummary(
        len(specs),
        len(per_spec),
        untokenizable,
        tokens,
        ws_tokens,
        per_spec,
    )


def _collect_channel_summary(specs: Sequence[str]) -> _ChannelSummary:
    calls = 0
    specs_with_separator = 0
    tokens_scanned = 0
    slice_entries = 0
    original = matchspec.Parser.parse_channel_group

    def wrapped(self: Any) -> str | None:
        nonlocal calls, specs_with_separator, tokens_scanned, slice_entries
        calls += 1
        index = self.channel_sep
        if index is not None:
            specs_with_separator += 1
            prefix = index - self.pos
            tokens_scanned += prefix + 1
            slice_entries += prefix
        return original(self)

    matchspec.Parser.parse_channel_group = wrapped  # type: ignore[method-assign]
    try:
        for spec in specs:
            _attempt(matchspec._parse_uncached, spec)
    finally:
        matchspec.Parser.parse_channel_group = original  # type: ignore[method-assign]
    return _ChannelSummary(calls, specs_with_separator, tokens_scanned, slice_entries)


def _collect_tokenize_calls(specs: Sequence[str]) -> int:
    calls = 0
    original = matchspec._tokenize_raw

    def counted(spec: str) -> matchspec.RawTokenList:
        nonlocal calls
        calls += 1
        return original(spec)

    matchspec._tokenize_raw = counted
    try:
        for spec in specs:
            _attempt(matchspec._parse_uncached, spec)
    finally:
        matchspec._tokenize_raw = original
    return calls


@contextmanager
def _instrumented_parser() -> Iterator[dict[str, _Timer]]:
    names = (
        "tokenize",
        "Parser.parse",
        "Parser.parse_channel_group",
        "Parser.parse_package",
        "Parser.read_field",
        "Parser.parse_brackets",
        "build_matchspec",
    )
    timers = {name: _Timer() for name in names}
    patches: list[tuple[Any, str, Any]] = []

    def patch(target: Any, name: str, timer: _Timer) -> None:
        original = getattr(target, name)
        setattr(target, name, timer.wrap(original))
        patches.append((target, name, original))

    patch(matchspec, "_tokenize_raw", timers["tokenize"])
    patch(matchspec.Parser, "parse", timers["Parser.parse"])
    patch(
        matchspec.Parser,
        "parse_channel_group",
        timers["Parser.parse_channel_group"],
    )
    patch(matchspec.Parser, "parse_package", timers["Parser.parse_package"])
    patch(matchspec.Parser, "read_field", timers["Parser.read_field"])
    patch(matchspec.Parser, "parse_brackets", timers["Parser.parse_brackets"])
    patch(matchspec, "build_matchspec", timers["build_matchspec"])
    try:
        yield timers
    finally:
        for target, name, original in reversed(patches):
            setattr(target, name, original)


def _ensure_artifact_dir() -> None:
    ARTIFACT_DIR.mkdir(exist_ok=True)


def command_timing() -> None:
    _clear_caches()
    _print_header()
    rows: list[tuple[Any, ...]] = []

    def add(
        label: str,
        parse: Callable[[str], object],
        specs: Sequence[str],
    ) -> None:
        total_ns = _time_pass(parse, specs)
        per_spec = total_ns / len(specs)
        per_second = len(specs) / (total_ns / 1_000_000_000)
        rows.append((label, len(specs), _format_ns(per_spec), f"{per_second:,.0f}"))

    add("recursive uncached pool", matchspec._parse_uncached, SPEC_POOL)
    add(
        "recursive uncached accepted",
        matchspec._parse_uncached,
        workloads.ACCEPTED_SPECS,
    )
    add(
        "recursive uncached rejected",
        matchspec._parse_uncached,
        workloads.REJECTED_SPECS,
    )
    add(
        "regex uncached pool (floor)",
        regex_parser._parse_uncached,
        SPEC_POOL,
    )

    _clear_caches()
    for spec in SPEC_POOL:
        _attempt(matchspec.parse_matchspec, spec)
    populated = matchspec._parse_cached.cache_info()
    add("recursive warm cache pool", matchspec.parse_matchspec, SPEC_POOL)
    after_pool = matchspec._parse_cached.cache_info()

    _clear_caches()
    for spec in workloads.ACCEPTED_SPECS:
        _attempt(matchspec.parse_matchspec, spec)
    add(
        "recursive warm cache accepted",
        matchspec.parse_matchspec,
        workloads.ACCEPTED_SPECS,
    )
    after_accepted = matchspec._parse_cached.cache_info()

    _print_table(("workload", "specs", "median/spec", "specs/sec"), rows)
    print()
    print("uncached shape subsets")
    shape_rows: list[tuple[Any, ...]] = []
    for shape, specs in workloads.SHAPE_SUBSETS.items():
        total_ns = _time_pass(matchspec._parse_uncached, specs)
        per_spec = total_ns / len(specs)
        per_second = len(specs) / (total_ns / 1_000_000_000)
        shape_rows.append(
            (shape, len(specs), _format_ns(per_spec), f"{per_second:,.0f}")
        )
    _print_table(("shape", "specs", "median/spec", "specs/sec"), shape_rows)
    print()
    print("cache after populating full pool:", _cache_line(populated))
    print("cache after timing full pool:  ", _cache_line(after_pool))
    print("cache after timing accepted:   ", _cache_line(after_accepted))
    print()
    print("notes:")
    print(
        "- rejected specs are not cached, so warm rows still pay their full parse cost"
    )
    maxsize = matchspec._parse_cached.cache_parameters()["maxsize"]
    if maxsize is not None and len(SPEC_POOL) > maxsize:
        print(
            f"- pool size {len(SPEC_POOL)} exceeds maxsize {maxsize}; "
            "cache eviction is expected"
        )
    else:
        print(
            f"- pool size {len(SPEC_POOL)} is at or below maxsize {maxsize}, "
            "so no eviction is expected"
        )


def command_scaling() -> None:
    _print_header()
    rows: list[tuple[Any, ...]] = []
    slopes: list[tuple[str, float]] = []
    for shape in workloads.SCALING_SHAPES:
        points: list[tuple[float, float]] = []
        for length in workloads.SCALING_LENGTHS:
            spec = workloads.SCALING_SPECS[shape][length]
            repeats = max(1, SCALING_TARGET_CHARS // length)
            total_ns = _time_pass(
                matchspec._parse_uncached,
                (spec,),
                repeat=repeats,
            )
            per_parse = total_ns / repeats
            points.append((float(length), per_parse))
            rows.append(
                (
                    shape,
                    length,
                    len(spec),
                    repeats,
                    _format_ns(per_parse),
                    f"{per_parse / length:.2f}",
                )
            )
        slopes.append((shape, _least_squares_slope(points)))

    _print_table(
        ("shape", "target len", "actual len", "repeats", "median/parse", "ns/char"),
        rows,
    )
    print()
    print("linear fit: ns = intercept + slope * characters")
    for shape, slope in slopes:
        print(f"  {shape}: {slope:.2f} ns/char")


def command_counts() -> None:
    _print_header()
    tokens = _collect_token_summary(SPEC_POOL)
    channels = _collect_channel_summary(SPEC_POOL)
    tokenize_calls = _collect_tokenize_calls(SPEC_POOL)

    print("tokenization")
    print(f"  specs: {tokens.specs:,}")
    print(f"  tokenized: {tokens.tokenized:,}")
    print(f"  untokenizable: {tokens.untokenizable:,}")
    print(f"  Token objects: {tokens.tokens:,}")
    print(
        f"  WS tokens: {tokens.ws_tokens:,} "
        f"({_share(tokens.ws_tokens, tokens.tokens):.1f}% of tokens)"
    )
    print(
        f"  tokens/spec: mean {tokens.tokens / tokens.tokenized:.1f}, "
        f"median {_median(tokens.per_spec):.1f}, "
        f"max {max(tokens.per_spec)}"
    )
    print()
    print("channel group")
    print(f"  parse_channel_group calls: {channels.calls:,}")
    print(f"  specs with '::': {channels.specs_with_separator:,}")
    print(f"  tokens inspected in channel prefixes: {channels.tokens_scanned:,}")
    pointer = struct.calcsize("P")
    print(
        "  token-list entries copied for channel prefixes: "
        f"{channels.slice_entries:,} "
        f"(~{channels.slice_entries * pointer:,} bytes of pointers)"
    )
    print()
    print("cache")
    print(
        f"  tokenize calls during one uncached pool pass: {tokenize_calls:,} "
        f"(specs: {len(SPEC_POOL):,})"
    )
    _clear_caches()
    for spec in workloads.REPEATED_USE_SPECS:
        _attempt(matchspec.parse_matchspec, spec)
    first = matchspec._parse_cached.cache_info()
    for spec in workloads.REPEATED_USE_SPECS:
        _attempt(matchspec.parse_matchspec, spec)
    second = matchspec._parse_cached.cache_info()
    print(
        f"  repeated-use workload ({len(workloads.REPEATED_USE_SPECS):,} specs, "
        "two passes)"
    )
    print(f"  after first pass:  {_cache_line(first)}")
    print(f"  after second pass: {_cache_line(second)}")
    print(
        f"  expected second-pass hits: {len(workloads.ACCEPTED_SPECS):,} "
        "(accepted specs)"
    )
    print(
        f"  expected second-pass misses: {len(workloads.REJECTED_SPECS):,} "
        "(rejected specs are not cached)"
    )
    if (
        second.maxsize is not None
        and len(workloads.REPEATED_USE_SPECS) > second.maxsize
    ):
        print(f"  pool exceeds maxsize {second.maxsize}: eviction expected")
    else:
        print(f"  pool fits maxsize {second.maxsize}: no eviction expected")


def command_cprofile(dump: bool) -> None:
    _print_header()
    profiler = cProfile.Profile()
    profiler.enable()
    for spec in SPEC_POOL:
        _attempt(matchspec._parse_uncached, spec)
    profiler.disable()

    if dump:
        _ensure_artifact_dir()
        path = ARTIFACT_DIR / "recursive.prof"
        profiler.dump_stats(str(path))
        print(f"wrote {path}")

    stats = pstats.Stats(profiler)
    stats.strip_dirs()
    for sort_key in ("tottime", "cumtime"):
        print(f"\ntop 30 by {sort_key}")
        stats.sort_stats(sort_key).print_stats(30)


def command_micro() -> None:
    _print_header()
    with _instrumented_parser() as timers:
        start = time.perf_counter_ns()
        for spec in SPEC_POOL:
            _attempt(matchspec._parse_uncached, spec)
        total = time.perf_counter_ns() - start

    rows: list[tuple[Any, ...]] = []
    for name, timer in timers.items():
        per_call = _format_ns(timer.ns / timer.calls) if timer.calls else "-"
        rows.append(
            (
                name,
                f"{timer.calls:,}",
                _format_ns(timer.ns),
                f"{_share(timer.ns, total):.1f}%",
                per_call,
            )
        )
    _print_table(("function", "calls", "inclusive", "share", "per call"), rows)
    print()
    print(f"total wall time: {_format_ns(total)}")
    print("inclusive times nest: Parser.parse contains parse_package and")
    print("build_matchspec; read_field is called inside parse_package.")


def command_allocation() -> None:
    _print_header()
    tokens = _collect_token_summary(SPEC_POOL)
    channels = _collect_channel_summary(SPEC_POOL)
    pointer = struct.calcsize("P")
    print("allocation counts")
    print(f"  Token objects: {tokens.tokens:,}")
    print(
        f"  WS tokens: {tokens.ws_tokens:,} "
        f"({_share(tokens.ws_tokens, tokens.tokens):.1f}%)"
    )
    print(
        "  channel prefix entries copied: "
        f"{channels.slice_entries:,} "
        f"(~{channels.slice_entries * pointer:,} bytes of pointers)"
    )
    print()

    gc.collect()
    tracemalloc.start()
    for spec in SPEC_POOL:
        _attempt(matchspec._parse_uncached, spec)
    current, peak = tracemalloc.get_traced_memory()
    snapshot = tracemalloc.take_snapshot()
    tracemalloc.stop()

    print("tracemalloc (one uncached pool pass)")
    print(f"  current: {current:,} bytes")
    print(f"  peak:    {peak:,} bytes")
    print()
    print("top allocation sites by size")
    for stat in snapshot.statistics("lineno")[:15]:
        print(f"  {stat.size:>10,} B  {stat.count:>8,} blocks  {stat.traceback}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "timing",
        help="accepted/rejected and cached/uncached timings",
    )
    subparsers.add_parser("scaling", help="synthetic length/shape scaling")
    subparsers.add_parser("counts", help="token, scan, and cache counts")
    cprofile_parser = subparsers.add_parser(
        "cprofile",
        help="cProfile attribution",
    )
    cprofile_parser.add_argument(
        "--dump",
        action="store_true",
        help="write .benchmark/recursive.prof",
    )
    subparsers.add_parser(
        "micro",
        help="manual checkpoint timing of parser functions",
    )
    subparsers.add_parser(
        "allocation",
        help="tracemalloc and allocation counts",
    )
    args = parser.parse_args(argv)

    if args.command == "timing":
        command_timing()
    elif args.command == "scaling":
        command_scaling()
    elif args.command == "counts":
        command_counts()
    elif args.command == "cprofile":
        command_cprofile(bool(getattr(args, "dump", False)))
    elif args.command == "micro":
        command_micro()
    elif args.command == "allocation":
        command_allocation()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
