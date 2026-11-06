"""Hidden tests. Copied to /tests only after the agent finishes, so the agent never sees them."""

import sys

sys.path.insert(0, "/app")
from wordfreq import top_words  # noqa: E402


def test_basic_counts():
    assert top_words("a b a c a b", 2) == [("a", 3), ("b", 2)]


def test_default_n_is_three():
    assert top_words("a a a b b c d") == [("a", 3), ("b", 2), ("c", 1)]


def test_case_insensitive():
    assert top_words("The the THE cat", 1) == [("the", 3)]


def test_punctuation_separates_words():
    assert top_words("hi, hi! hi? yo.", 2) == [("hi", 3), ("yo", 1)]


def test_hyphen_splits_words():
    assert top_words("well-known well", 3) == [("well", 2), ("known", 1)]


def test_apostrophes_kept_inside_words():
    assert top_words("don't don't can't", 2) == [("don't", 2), ("can't", 1)]


def test_edge_apostrophes_trimmed():
    assert top_words("'hello' hello", 1) == [("hello", 2)]


def test_ties_are_alphabetical():
    assert top_words("pear apple fig", 3) == [("apple", 1), ("fig", 1), ("pear", 1)]


def test_fewer_words_than_n():
    assert top_words("x y", 10) == [("x", 1), ("y", 1)]


def test_empty_text():
    assert top_words("") == []
    assert top_words("  ... !!! ") == []


def test_digits_count_as_word_characters():
    assert top_words("42 42 b2b", 2) == [("42", 2), ("b2b", 1)]
