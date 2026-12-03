from conda_matchspec_grammar.tokenizer import (
    CHANNEL_SEP,
    LBRACKET,
    OP,
    RBRACKET,
    SLASH,
    STRING,
    TEXT,
    WS,
    Token,
    tokenize,
)


def test_tokenize_channel_and_subdir_positions() -> None:
    assert tokenize("conda-forge/linux-64::numpy") == [
        Token(TEXT, "conda-forge", 0, 11),
        Token(SLASH, "/", 11, 12),
        Token(TEXT, "linux-64", 12, 20),
        Token(CHANNEL_SEP, "::", 20, 22),
        Token(TEXT, "numpy", 22, 27),
    ]


def test_tokenize_single_colon_stays_in_text() -> None:
    assert tokenize("foo 1.0:2") == [
        Token(TEXT, "foo", 0, 3),
        Token(WS, " ", 3, 4),
        Token(TEXT, "1.0:2", 4, 9),
    ]


def test_tokenize_quoted_double_colon_is_a_string() -> None:
    assert tokenize("foo[build='a::b']") == [
        Token(TEXT, "foo", 0, 3),
        Token(LBRACKET, "[", 3, 4),
        Token(TEXT, "build", 4, 9),
        Token(OP, "=", 9, 10),
        Token(STRING, "a::b", 10, 16),
        Token(RBRACKET, "]", 16, 17),
    ]


def test_tokenize_comment_after_text() -> None:
    assert tokenize("foo 1.0 # :: comment") == [
        Token(TEXT, "foo", 0, 3),
        Token(WS, " ", 3, 4),
        Token(TEXT, "1.0", 4, 7),
        Token(WS, " ", 7, 8),
    ]


def test_tokenize_records_first_channel_separator() -> None:
    assert tokenize("conda-forge::foo::bar").channel_sep == 1
    assert tokenize("foo").channel_sep is None


def test_tokenize_text_stops_at_operator() -> None:
    assert tokenize("foo>=1.0") == [
        Token(TEXT, "foo", 0, 3),
        Token(OP, ">=", 3, 5),
        Token(TEXT, "1.0", 5, 8),
    ]
