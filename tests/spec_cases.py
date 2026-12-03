"""Shared loaders for the MatchSpec data files in ``tests/data``."""

import re
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

ACCEPT_FILES = ("matchspec-xpass.txt", "matchspec-xfail-should-pass.txt")
REJECT_FILES = ("matchspec-xfail.txt", "matchspec-xpass-should-fail.txt")


def load_specs(filename: str) -> list[str]:
    specs = []
    for line in (DATA_DIR / filename).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        specs.append(re.sub(r"\s+#.*$", "", stripped))
    return specs
