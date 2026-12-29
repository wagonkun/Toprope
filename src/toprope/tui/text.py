"""Makes text safe to show, and shows what an edit would change."""

import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import takewhile

CONTEXT_LINES = 3
NO_LINE_BREAK = " [no line break at the end]"

_JOINER = "\u200d"  # holds emoji such as families together, so it is allowed
_HIDDEN = {"Cc", "Cf", "Cs", "Co"}


def visible(text: str) -> str:
    """Spell out hidden characters.

    Some can send instructions to your terminal, and others can make a command look like a
    different one while you decide whether to approve it.
    """
    return "".join(
        character
        if character in "\n\t" or character == _JOINER or not _is_hidden(character)
        else character.encode("unicode_escape", "surrogatepass").decode()
        for character in text
    )


def _is_hidden(character: str) -> bool:
    return unicodedata.category(character) in _HIDDEN


@dataclass(frozen=True, slots=True)
class DiffLine:
    """One line of a before and after view. `sign` is "-", "+" or a space."""

    number: int
    sign: str
    text: str


def diff(before: str, after: str) -> list[DiffLine]:
    """Compare two versions, showing the changed part and a few lines around it."""
    old, new = _lines(before), _lines(after)
    # An edit changes one place, so skip what is the same at both ends. That keeps this fast
    # even for very long files.
    same_start = _count_equal(old, new)
    same_end = _count_equal(old[same_start:][::-1], new[same_start:][::-1])
    old_end, new_end = len(old) - same_end, len(new) - same_end

    start = max(0, same_start - CONTEXT_LINES)
    lines = [DiffLine(n + 1, " ", new[n]) for n in range(start, same_start)]
    lines += _changes(old[same_start:old_end], new[same_start:new_end], same_start + 1)
    end = min(len(new), new_end + CONTEXT_LINES)
    lines += [DiffLine(n + 1, " ", new[n]) for n in range(new_end, end)]
    return lines


def _lines(text: str) -> list[str]:
    """Split into lines, and spell out a missing last line break, since an edit can remove it."""
    lines = text.split("\n")
    if lines[-1]:
        lines[-1] += NO_LINE_BREAK
    else:
        lines.pop()
    return lines


def _count_equal(first: list[str], second: list[str]) -> int:
    pairs = zip(first, second, strict=False)
    return sum(1 for _ in takewhile(lambda pair: pair[0] == pair[1], pairs))


def _changes(old: list[str], new: list[str], first_line: int) -> Iterator[DiffLine]:
    matcher = SequenceMatcher(None, old, new, autojunk=False)
    for kind, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if kind == "equal":
            for n in range(new_start, new_end):
                yield DiffLine(first_line + n, " ", new[n])
            continue
        for n in range(old_start, old_end):
            yield DiffLine(first_line + n, "-", old[n])
        for n in range(new_start, new_end):
            yield DiffLine(first_line + n, "+", new[n])
