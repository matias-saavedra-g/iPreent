"""Finds templates by what you mean, not only by their name: "wedding" finds the monograms, "gatito" the cat stamp.

Two things are combined for every word you type:
- letters: the same word, its beginning (so results appear while you type), a longer form of it, or a typo;
- meaning: how close its vector is to the vectors of the template's words. The vectors are a small table
  (search/words.bin, about 2.8 MB: everyday English and Spanish words) made from a multilingual embedding model by
  tools/build_search_words.py. No AI library, no internet, a few milliseconds on a slow computer or phone.

A template's words are its name, id, categories and `ip:tags` (words people may look for, in any language).
Without words.bin the letters still work.

Port: android/.../Search.kt, same rules and same numbers (tests/search_cases.json checks both).
"""
import math
import re
import struct
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from operator import mul
from pathlib import Path

FILE = Path(__file__).parent / "search" / "words.bin"

# Little words that say nothing about a template.
STOP = frozenset("a al an and con cuando de del el en for i in la las los mi mis my of para por que the to un una when with y".split())
NAME, TAG, CATEGORY = 1.0, 0.9, 0.7      # how much a match counts, by where the word is
EXACT, PREFIX, LONGER, TYPO = 1.0, 0.9, 0.8, 0.7
CLOSE = 0.45                             # vectors less alike than this (cosine) have nothing to do with each other
ENOUGH = 0.3                             # a template needs this score (0-1) to be shown
GOOD = 0.5                               # ... and this one when others have the very words you typed
MAX_SIMILAR = 24
UNKNOWN_WEIGHT = 120                     # for words not in the table: as much as an ordinary noun


def fold(s):
    """Lower case without accents: Corazón -> corazon, ñ -> n."""
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def words(s):
    return re.findall(r"[a-z0-9]+", fold(s))


class Vectors:
    """words.bin: word -> weight and vector."""

    def __init__(self, data):
        magic, n, self.dim, length = struct.unpack_from("<4sIII", data)
        if magic != b"IPW1" or len(data) != 16 + length + n * (1 + self.dim):
            raise ValueError("not a word vector file")
        self.index = {w: i for i, w in enumerate(data[16:16 + length].decode("ascii").split("\n")[:n])}
        self._weights = data[16 + length:16 + length + n]
        self._vectors = memoryview(data)[16 + length + n:].cast("b")

    def weight(self, word):
        i = self.index.get(word)
        return UNKNOWN_WEIGHT if i is None else self._weights[i]

    def vector(self, word):
        """(numbers, sum of their squares), or None if the word isn't in the table."""
        i = self.index.get(word)
        if i is None:
            return None
        v = self._vectors[i * self.dim:(i + 1) * self.dim].tolist()
        return v, sum(map(mul, v, v))


@lru_cache(maxsize=1)
def vectors():
    try:
        return Vectors(FILE.read_bytes())
    except (OSError, ValueError, struct.error):
        return None


def alike(a, b):
    """Cosine of two vectors: 1 = same meaning, about 0 = unrelated."""
    size = a[1] * b[1]
    return sum(map(mul, a[0], b[0])) / math.sqrt(size) if size else 0.0


def typo(a, b, most):
    """True if at most `most` letters were changed, added, missed or swapped with their neighbour."""
    if abs(len(a) - len(b)) > most:
        return False
    before, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i]
        for j in range(1, len(b) + 1):
            d = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
            if before and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d = min(d, before[j - 2] + 1)
            cur.append(d)
        before, prev = prev, cur
    return prev[-1] <= most


def letters(q, w):
    """How well a typed word matches a template's word by its letters (0 = not at all)."""
    if q == w:
        return EXACT
    if len(q) >= 2 and w.startswith(q):
        return PREFIX
    if len(w) >= 4 and q.startswith(w):
        return LONGER
    if len(q) >= 5 and q[0] == w[0] and typo(q, w, 2 if len(q) >= 8 else 1):
        return TYPO
    return 0.0


@dataclass(frozen=True)
class Hit:
    template: object
    score: float
    similar: bool         # found by meaning: at least one typed word isn't in the template


class Index:
    """The words of some templates, ready to search. category_name(key) gives a category's name for people."""

    def __init__(self, items, category_name=str):
        self.items = list(items)
        self._words = []
        for t in self.items:
            found = {}
            cats = " ".join(f"{k} {category_name(k)}" for k in t.categories)
            for text, value in ((cats, CATEGORY), (t.tags, TAG), (f"{t.name} {t.id}", NAME)):
                for w in words(text):
                    if len(w) > 1 and w not in STOP:
                        found[w] = value
            self._words.append(found)
        self._all = sorted({w for found in self._words for w in found})
        self._vectors = None

    def search(self, query):
        """Hits for what was typed, best first: those with your words, then similar ones. Nothing typed → []."""
        typed = words(query)
        typed = [w for w in typed if w not in STOP] or typed
        if not typed:
            return []
        table = vectors()
        if table and self._vectors is None:
            self._vectors = {w: table.vector(w) for w in self._all}
        # For each typed word: how well it matches every known word, by letters and by either way.
        matches = []
        for q in typed:
            mine = table.vector(q) if table else None
            by_letters, best = {}, {}
            for w in self._all:
                a = letters(q, w)
                b = 0.0
                other = self._vectors[w] if mine else None
                if other:
                    c = alike(mine, other)
                    if c >= CLOSE:
                        b = 0.34 + 0.51 * (c - CLOSE) / (1 - CLOSE)
                if a:
                    by_letters[w] = a
                if a or b:
                    best[w] = max(a, b)
            matches.append((table.weight(q) if table else UNKNOWN_WEIGHT, by_letters, best))
        total = sum(m[0] for m in matches)
        hits = []
        for t, found in zip(self.items, self._words):
            score, similar = 0.0, False
            for weight, by_letters, best in matches:
                score += weight * max((value * best.get(w, 0.0) for w, value in found.items()), default=0.0)
                similar = similar or not any(w in by_letters for w in found)
            score /= total
            if score >= ENOUGH:
                hits.append(Hit(t, score, similar))
        hits.sort(key=lambda h: (h.similar, -h.score))       # stable: equal scores keep the gallery's order
        exact = [h for h in hits if not h.similar]
        return exact + [h for h in hits if h.similar and (h.score >= GOOD or not exact)][:MAX_SIMILAR]
