#!/bin/bash
# Reference solution used by the oracle agent. It must make every hidden test pass.
cat > /app/wordfreq.py <<'PY'
"""Word frequency helper."""

import re
from collections import Counter

_WORD = re.compile(r"[A-Za-z0-9']+")


def top_words(text: str, n: int = 3) -> list[tuple[str, int]]:
    words = (w.strip("'") for w in _WORD.findall(text.lower()))
    counts = Counter(w for w in words if w)
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
PY
