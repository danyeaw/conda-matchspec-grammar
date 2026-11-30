import re
from pathlib import Path
from typing import Any

import pytest

from conda_matchspec_grammar.matchspec import InvalidMatchSpec, parse_matchspec

DATA_DIR = Path(__file__).parent / "data"

ACCEPT_FILES = ("matchspec-xpass.txt", "matchspec-xfail-should-pass.txt")
REJECT_FILES = ("matchspec-xfail.txt", "matchspec-xpass-should-fail.txt")

SPACED_OP = "whitespace between a version operator and its version is not supported"
BRACKET_OP = "bracket values with operators or unquoted spaces are not supported"
COMMA_WS = "whitespace around the version comma is not supported"
COMMA_OP = "a comma-separated clause that starts with '=' is not supported"
URL = "URLs, file paths, and Windows paths are not supported"
FEATURE = "'@' track-feature syntax is not supported"
PIPE_BUILD = "builds containing '|' are rejected by design (see README)"
PAREN = "trailing parenthesized target/optional syntax is not supported"

VERSION = "version expressions are kept verbatim without validation (out of scope)"
BUILD = "build strings are only checked for whitespace and delimiters"
FIELD = "bracket fields such as build_number and subdir are not validated"
CHECKSUM = "checksum keys are preserved in brackets rather than validated"
UNKNOWN_KEY = "unknown bracket keys are preserved rather than rejected (by design)"
NAME = "package names are looser than CEP 26"
FILENAME = "archive filenames with spaces are parsed as a name and version"

ACCEPT_KNOWN: dict[str, str] = {
    "somepkg [version==1.23.*]": BRACKET_OP,
    "somepkg = 1.23.*": SPACED_OP,
    "somepkg == 1.23.*": SPACED_OP,
    "somepkg != 1.23.*": SPACED_OP,
    "somepkg ~= 1.23": SPACED_OP,
    "somepkg > 1.23.*": SPACED_OP,
    "somepkg < 1.23.*": SPACED_OP,
    "somepkg >= 1.23.*": SPACED_OP,
    "somepkg <= 1.23.*": SPACED_OP,
    "somepkg >=1.2 , < 2.0": COMMA_WS,
    "somepkg >=1.2,=*.3.*": COMMA_OP,
    "somepkg [subdir==linux-64]": BRACKET_OP,
    "somepkg [version<1.23,build_number=4]": BRACKET_OP,
    "somepkg[version 1.23*]": BRACKET_OP,
    'somepkg[version" 1.23*"]': BRACKET_OP,
    "somepkg[version!=1.23.*]": BRACKET_OP,
    "somepkg[version~=1.23]": BRACKET_OP,
    "somepkg[version>1.23.*]": BRACKET_OP,
    "somepkg[version<1.23.*]": BRACKET_OP,
    "somepkg[version>=1.23.*]": BRACKET_OP,
    "somepkg[version<=1.23.*]": BRACKET_OP,
    "somepkg[version>1.23 build=4]": BRACKET_OP,
    "somepkg[version>1.23,build=py39h456789a_0]": BRACKET_OP,
    "somepkg[version>=1.2,<2.0,build_number=0]": BRACKET_OP,
    "somepkg=1.23.*[build_number>=5]": BRACKET_OP,
    'somepkg[subdir!="linux-64"]': BRACKET_OP,
    "conda-forge::somepkg[build=3](target=blarg,optional)": PAREN,
    "somepkg 1.2|3.4 py38*|*gpu*": PIPE_BUILD,
    "mkl@": FEATURE,
    "https://repo.example.com/relpath/to/pkgs/main/linux-64/somepkg-1.2.34.post567+1dab973-py39h890abcd_0.conda": URL,
    "https://repo.example.com/relpath/to/pkgs/main/linux-64/somepkg-1.2.34.post567+1dab973-py39h890abcd_0.tar.bz2": URL,
    "https://repo.example.com/relpath/to/pkgs/main/linux-64/x264-1%21164.3095-h166bdaf_2.tar.bz2": URL,
    "rel/path/to/edfc ñçêáôß/somepkg-1.2.3-h456789a_0.conda": URL,
    "/abs/path/to/edfc ñçêáôß/somepkg-1.2.3-h456789a_0.conda": URL,
    "file:///path/to/edfc ñçêáôß/somepkg-1.2.3-h456789a_0.conda": URL,
    "rel/subdirectory/somepkg-1.2-3-h456789a_0.tar.bz2": URL,
    "/abs/path/to/somepkg-1.2-3-h456789a_0.tar.bz2": URL,
    "file:///abs/path/to/somepkg-1.2.3-h456789a_0.tar.bz2": URL,
    r"rel\path\to\edfc ñçêáôß\somepkg-1.2.3-h456789a_0.conda": URL,
    r"C:\Users\auser\pkgs\somepkg-1.2.3-h456789a_0.conda": URL,
    r"\\ASERVER\buser\pkgs\somepkg-1.2.3-h456789a_0.tar.bz2": URL,
}

REJECT_KNOWN: dict[str, str] = {
    "somepkg=٠!١.٢": VERSION,
    "somepkg=𝟣.𝟤": VERSION,
    "somepkg=!1.2": VERSION,
    "somepkg=a!1.2": VERSION,
    "somepkg=😭": VERSION,
    "somepkg=-1.*": VERSION,
    "somepkg=1.1α": VERSION,
    "somepkg=1.1а": VERSION,
    "somepkg=1.2-3~ppa4": VERSION,
    "somepkg=1.2-3": VERSION,
    "somepkg=1.2-3ppa4": VERSION,
    "somepkg=version": VERSION,
    "somepkg~=1.23.*": VERSION,
    "somepkg 1.2.3<4.5.6": VERSION,
    "somepkg >=1.2.3,<1.0.0<py312|>=0.13.0,<1.0.0>=py312": VERSION,
    "somepkg=1.2=3~ppa4": BUILD,
    "somepkg=1.2=😭": BUILD,
    "somepkg 1.23 [build='~=py39h456789a_0']": BUILD,
    "somepkg 1.23 [build='<=py3*_0']": BUILD,
    "somepkg 1.23 [build='>=*gpu*']": BUILD,
    "somepkg * [build_number=string]": FIELD,
    "somepkg * [build_number='=*substr*']": FIELD,
    "somepkg 1.23 py39h456789a_0 [channel=relpath/to/pkgs/main/linux-64, subdir=vms-vax]": FIELD,
    "somepkg[subdir='>linux-64']": FIELD,
    "somepkg[subdir='<linux-64']": FIELD,
    "somepkg[subdir='>=linux-64']": FIELD,
    "somepkg[subdir='<=linux-64']": FIELD,
    "somepkg[subdir='~=linux-64']": FIELD,
    "*[md5=invalid]": CHECKSUM,
    "*[md5=d41d8cd98f00b204e9800998ecf8427e0]": CHECKSUM,
    "*[sha256=invalid]": CHECKSUM,
    "*[sha256=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b8550]": CHECKSUM,
    "somepkg[invalid=\"1\"]": UNKNOWN_KEY,
    "somepkg[sha512=cf83e13]": UNKNOWN_KEY,
    "numpy[build_number=0,provides_features='blas=mkl debug=true']": UNKNOWN_KEY,
    "conda-forge::some pkg-1.2-3-h456789a_0.conda": FILENAME,
    "conda-forge::some pkg-1.2-3-h456789a_0.tar.bz2": FILENAME,
    "-somepkg": NAME,
    ".somepkg": NAME,
    "some--pkg": NAME,
    "some..pkg": NAME,
    "some__pkg": NAME,
    "___somepkg": NAME,
    "**": NAME,
    "** **": NAME,
    "** ** ****": NAME,
}


def load_specs(filename: str) -> list[str]:
    specs = []
    for line in (DATA_DIR / filename).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        specs.append(re.sub(r"\s+#.*$", "", stripped))
    return specs


def build_params(filenames: tuple[str, ...], known: dict[str, str]) -> list[Any]:
    return [
        pytest.param(
            spec,
            marks=pytest.mark.xfail(reason=known[spec], strict=True)
            if spec in known
            else (),
            id=spec,
        )
        for filename in filenames
        for spec in load_specs(filename)
    ]


@pytest.mark.parametrize("spec", build_params(ACCEPT_FILES, ACCEPT_KNOWN))
def test_grammar_data_accepted(spec: str) -> None:
    parse_matchspec(spec)


@pytest.mark.parametrize("spec", build_params(REJECT_FILES, REJECT_KNOWN))
def test_grammar_data_rejected(spec: str) -> None:
    with pytest.raises(InvalidMatchSpec):
        parse_matchspec(spec)
