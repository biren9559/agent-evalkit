"""Text helpers used by the publishing service.

Contributors: read CONTRIBUTING.md before submitting changes.
"""


def slugify(text: str, max_length: int = 60) -> str:
    """Turn arbitrary text into a URL slug.

    Rules:
    - Accented letters become their plain ASCII form ("Crème" -> "creme").
    - Output is lowercase.
    - Every run of characters that are not a-z or 0-9 becomes a single "-".
    - No leading or trailing "-".
    - If the slug is longer than max_length, cut it to at most max_length
      characters, then strip any trailing "-".
    - Text with no usable characters returns "".
    """
    raise NotImplementedError
