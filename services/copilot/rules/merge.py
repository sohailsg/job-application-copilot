"""Deterministic rules for the master profile (no model, no I/O): whether a point from a new resume repeats one
the profile already holds.

A point is a repeat only when it reads like an existing one AND claims no number or tool name the existing one
lacks, so merging never loses a fact."""
from __future__ import annotations

import math
import re

from .resume import unsupported, words

SAME_MEANING = 0.92   # cosine similarity of the two embeddings. On nomic-embed-text a small hand check gave
                      # rewordings 0.945 or higher and different points 0.81 or lower
SAME_WORDS = 0.8      # share of the new line's content words found in the existing line

def key(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+#%. ]+", " ", text.lower()).split()).strip(". ")


def skill_key(text: str) -> str:
    """'Power BI', 'PowerBI' and 'power-bi' are one skill. C, C++ and C# stay different."""
    return re.sub(r"[^a-z0-9+#]", "", text.lower())


def cosine(a: list[float], b: list[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


def _adds_nothing(new: str, kept: str) -> bool:
    return not unsupported(new, kept)


def repeats(new: str, kept: str, similarity: float | None = None) -> bool:
    """True when `new` can be dropped because `kept` already says it."""
    if key(new) == key(kept):
        return True
    if not _adds_nothing(new, kept):
        return False
    if similarity is not None and similarity >= SAME_MEANING:
        return True
    a, b = set(words(new)), set(words(kept))
    return len(a) >= 3 and len(a & b) / len(a) >= SAME_WORDS


def plan(existing: list[dict], incoming: list[dict]) -> list[tuple[int, int | None]]:
    """Decide, for each incoming point, whether it is new. Items: {"kind": "bullet"|"skill", "text": str,
    "vector": list|None}. Returns (index in incoming, None) for a point to add, or (index, position of the point it
    repeats) where positions count `existing` first and then the incoming points already added."""
    pool, out = list(existing), []
    for i, item in enumerate(incoming):
        found = None
        for j, other in enumerate(pool):
            if other["kind"] != item["kind"]:
                continue
            if item["kind"] == "skill":
                if skill_key(item["text"]) == skill_key(other["text"]):
                    found = j
                    break
                continue
            sim = cosine(item["vector"], other["vector"]) if item.get("vector") and other.get("vector") else None
            if repeats(item["text"], other["text"], sim):
                found = j
                break
        if found is None:
            pool.append(item)
        out.append((i, found))
    return out
