import sys

sys.path.insert(0, "/app")
from textutil import slugify  # noqa: E402


def test_basic():
    assert slugify("Hello World") == "hello-world"


def test_punctuation():
    assert slugify("  Rock & Roll!!  ") == "rock-roll"
