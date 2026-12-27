"""Puts the names you often say back where a speech model wrote something that only sounds like them."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence

# Spellings of one sound, applied in this order. "I" is the vowel of "see", which must stay apart from that of "sit".
_SOUNDS = [("ph", "f"), ("tch", "ch"), ("sh", "s"), (r"(?<!c)\Bh", ""), ("qu", "kw"), ("ck|c(?![heiy])|q", "k"),
           ("c(?!h)|z", "s"), ("ch", "c"), ("x", "ks"), (r"(ee|ea|ie\B)y?|iy", "I"), ("ie|y", "i"),
           ("oo|ou|ew(?![aeiou])", "u"), (r"(.)\1", r"\1")]
_VOWELS = "aeiouI"
_ALIKE = ["td", "pb", "kg", "fv", "vw", "mn", _VOWELS]  # sounds that are often taken for each other
# A run of words with one of these in it is a sentence, not a name: "every note" is not Evernote.
_LITTLE = set("""a an the this that these those my your his her our their its i im me you he she it we they us them and
or but if so as at by for from in into of off on onto out over to up with is are was were be been am do does did has
have had can will would not no all any every some what whats who how when where why then than""".split())


def distance(a: Sequence[str], b: Sequence[str], swap: Callable[[str, str], float] = lambda x, y: x != y,
             drop: Callable[[str], float] = lambda _x: 1, inside: bool = False) -> float:
    """What it costs to change, add or drop until one is the other, or until `a` is a part of `b` with `inside`."""
    row = [0.0]
    for y in b:
        row.append(0.0 if inside else row[-1] + drop(y))
    for x in a:
        before, row[0] = row[0], row[0] + drop(x)
        for j, y in enumerate(b, 1):
            before, row[j] = row[j], min(row[j] + drop(x), row[j - 1] + drop(y), before + swap(x, y))
    return min(row) if inside else row[-1]


def _letters(text: str) -> list[str]:
    """Its words, in plain small letters."""
    plain = re.sub(r"[^a-z0-9 ]", "", unicodedata.normalize("NFKD", text.lower()).replace("-", " "))
    return plain.split()


def _sound(letters: str) -> str:
    for spelling, sound in _SOUNDS:
        letters = re.sub(spelling, sound, letters)
    return letters


def _swap(x: str, y: str) -> float:
    if x == y:
        return 0
    if any(x in alike and y in alike for alike in _ALIKE):
        return 0.5
    return 2 if (x in _VOWELS) != (y in _VOWELS) else 1


def _drop(x: str) -> float:
    return 0.5 if x in _VOWELS or x == "r" else 1  # an "r" comes and goes with the accent


def _cost(said: list[str], name: list[str]) -> float | None:
    """How far what was written is from the name, or None when it is too far or should stay as it is."""
    a, b, several = "".join(said), "".join(name), len(said) > 1
    if min(len(a), len(b)) < 5 or (b in a and (a != b or len(said) <= len(name))):
        return None  # too short to tell from ordinary words, or right already
    if several and any(w in _LITTLE and w not in name for w in said):
        return None
    x, y = _sound(a), _sound(b)
    # Short names are close to ordinary words, such as Notion to "motion" and Discord to "discard". And a single word is
    # more often meant as it is than several that together happen to sound like a name.
    limit = (1 if several else 0.5) if min(len(a), len(b)) >= 8 else 0
    cost = distance(x, y, _swap, _drop)
    return cost if cost <= limit and _swap(x[0], y[0]) < 1 else None


def corrected(text: str, names: list[str]) -> str:
    """Writes "doom's tray" as "Doomsday" when that is one of the names."""
    words, close = text.split(), []
    for name in names:
        parts = _letters(name)
        for n in range(1, len(parts) + 3):
            for i in range(len(words) - n + 1):
                for end in (r"\W*", r"['’]s\W*"):
                    m = re.fullmatch(rf"(\W*)(\w.*?)({end})", " ".join(words[i:i + n]))
                    if m is None or re.search(r"[,.!?;:] ", m[2]):
                        continue
                    cost = _cost(_letters(m[2]), parts)
                    if cost is not None:
                        close.append((cost, n, i, m[1] + name + m[3]))
    taken: dict[int, str | None] = {}  # the closest first, and nothing twice
    for _, n, i, new in sorted(close):
        if not any(k in taken for k in range(i, i + n)):
            taken |= {k: None for k in range(i, i + n)} | {i: new}
    return " ".join(w for i, word in enumerate(words) if (w := taken.get(i, word)) is not None) if taken else text
