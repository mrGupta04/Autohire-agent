from __future__ import annotations

import math
import re
from collections import Counter
from typing import Iterable


WORD_RE = re.compile(r"[A-Za-z0-9_#\+\-\.]+", re.UNICODE)


def safe_lower(text: str | None) -> str:
    return (text or "").strip().lower()


def normalize_text(text: str | None) -> str:
    text = safe_lower(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokenize(text: str | None) -> list[str]:
    return WORD_RE.findall(normalize_text(text))


def token_counts(text: str | None) -> Counter[str]:
    return Counter(tokenize(text))


def cosine_similarity_from_counts(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    shared = set(a) & set(b)
    dot = sum(a[t] * b[t] for t in shared)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def jaccard_similarity(a: Iterable[str], b: Iterable[str]) -> float:
    sa = set(a)
    sb = set(b)
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)
