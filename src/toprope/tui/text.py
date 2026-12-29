"""Turns what the agent does into short, safe text for the screen."""

import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import takewhile

from pydantic import JsonValue, TypeAdapter, ValidationError

from toprope.core.actions import ToolResult
from toprope.core.agent import REFUSED
from toprope.core.messages import ToolCall

CONTEXT_LINES = 3
OUTPUT_LINES = 6

_ARGUMENTS = TypeAdapter(dict[str, JsonValue])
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


def describe_call(call: ToolCall) -> str:
    """Say what a tool call does, such as "Read main.py"."""
    try:
        arguments = _ARGUMENTS.validate_json(call.arguments or "{}")
    except ValidationError:
        return f"{call.name} {call.arguments}"
    match call.name:
        case "read_file":
            return f"Read {arguments.get('path')}"
        case "list_files":
            return f"List {arguments.get('path', '.')}"
        case "edit_file":
            return f"{'Edit' if arguments.get('old_text') else 'Create'} {arguments.get('path')}"
        case "run_command":
            return f"Run {arguments.get('command')}"
        case _:
            return f"{call.name} {call.arguments}"


def describe_result(call: ToolCall, result: ToolResult) -> str:
    """Shorten a result to what a person wants to see. The model still gets all of it."""
    if result.text == REFUSED:
        return "You said no."
    lines = result.text.splitlines()
    if call.name == "run_command":
        hidden = len(lines) - OUTPUT_LINES
        above = [f"... {hidden} more lines"] if hidden > 0 else []
        return "\n".join([*above, *lines[-OUTPUT_LINES:]])
    if result.is_error or call.name == "edit_file":
        return result.text
    noun = "entry" if call.name == "list_files" else "line"
    plural = "entries" if call.name == "list_files" else "lines"
    return f"{len(lines)} {noun if len(lines) == 1 else plural}"


@dataclass(frozen=True, slots=True)
class DiffLine:
    """One line of a before and after view. `sign` is "-", "+" or a space."""

    number: int
    sign: str
    text: str


def diff(before: str, after: str) -> list[DiffLine]:
    """Compare two versions, showing the changed part and a few lines around it."""
    old, new = before.splitlines(), after.splitlines()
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
