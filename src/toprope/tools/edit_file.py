"""The `edit_file` tool."""

from dataclasses import dataclass
from pathlib import Path
from typing import override

from pydantic import Field

from toprope.core.actions import EditApproval, ToolResult
from toprope.tools.tool import Action, Tool, ToolArguments
from toprope.tools.workspace import ToolError, Workspace


class EditFileArguments(ToolArguments):
    """Arguments for `edit_file`."""

    path: str = Field(description="Path of the file, relative to the project folder")
    old_text: str = Field(
        description="Exact text to replace. It must appear only once. Leave empty to create a file."
    )
    new_text: str = Field(description="Text to put in its place")


@dataclass(frozen=True, slots=True)
class _Edit:
    """A change worked out in full before anyone is asked to approve it."""

    file: Path
    name: str
    raw_before: str | None  # None when the file doesn't exist yet
    raw_after: str
    approval: EditApproval


class EditFile(Tool[EditFileArguments]):
    """Replaces one exact piece of text, or creates a file."""

    name = "edit_file"
    description = (
        "Replace one exact piece of text in a file. "
        "To create a new file, leave old_text empty and put the whole file in new_text."
    )
    arguments = EditFileArguments

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace

    @override
    def title(self, arguments: EditFileArguments) -> str:
        return f"{'Edit' if arguments.old_text else 'Create'} {arguments.path}"

    @override
    def plan(self, arguments: EditFileArguments) -> Action:
        """Work out the whole change now, so an edit that can't work never reaches the user."""
        edit = self._work_out(arguments)

        async def run() -> ToolResult:
            done = self._apply(edit)
            return ToolResult(done, summary=done)

        return Action(run, edit.approval)

    def _work_out(self, arguments: EditFileArguments) -> _Edit:
        old, new = _plain(arguments.old_text), _plain(arguments.new_text)
        file = self._workspace.resolve_for_writing(arguments.path)
        # The real name, because a link could make one file look like another.
        name = file.relative_to(self._workspace.root).as_posix()

        if not old:
            is_new = not file.exists()
            if not is_new and self._workspace.read_text(name):
                raise ToolError(
                    f"{name} already exists. To change it, give the old_text to replace."
                )
            approval = EditApproval(name, before="", after=new, is_new=is_new)
            return _Edit(file, name, None if is_new else "", new, approval)

        if old == new:
            raise ToolError("old_text and new_text are the same, so there is nothing to change.")
        raw = self._workspace.read_text(name)
        before = _plain(raw)
        start = _find_only(before, old, name)
        end = start + len(old)
        approval = EditApproval(name, before, before[:start] + new + before[end:])

        # Only the edited part is rewritten. Everything around it keeps its own line endings.
        ending = "\r\n" if raw.count("\r\n") * 2 > raw.count("\n") else "\n"
        raw_start, raw_end = _raw_position(raw, start), _raw_position(raw, end)
        raw_after = raw[:raw_start] + new.replace("\n", ending) + raw[raw_end:]
        return _Edit(file, name, raw, raw_after, approval)

    def _apply(self, edit: _Edit) -> str:
        # The user approved a change to the file they were shown, not to whatever is there now.
        current = self._workspace.read_text(edit.name) if edit.file.exists() else None
        if current != edit.raw_before:
            raise ToolError(f"{edit.name} changed while waiting for approval. Read it again first.")
        edit.file.parent.mkdir(parents=True, exist_ok=True)
        edit.file.write_bytes(edit.raw_after.encode())
        return f"{'Created' if edit.approval.is_new else 'Edited'} {edit.name}."


def _plain(text: str) -> str:
    """Use the line endings that models and people see."""
    return text.replace("\r\n", "\n")


def _raw_position(raw: str, position: int) -> int:
    """Turn a position in the plain text into the same place in the raw text."""
    raw_position = position
    ending = raw.find("\r\n")
    while -1 < ending < raw_position:
        raw_position += 1  # "\r\n" is one character longer than "\n"
        ending = raw.find("\r\n", ending + 2)
    return raw_position


def _find_only(text: str, old: str, name: str) -> int:
    # str.count skips overlapping matches, such as "aa" in "aaa", so compare both ends instead.
    first, last = text.find(old), text.rfind(old)
    if first == -1:
        raise ToolError(
            f"old_text was not found in {name}. Read the file again and copy the text exactly, "
            "including spaces."
        )
    if first != last:
        raise ToolError(
            f"old_text appears {max(text.count(old), 2)} times in {name}. Include more of the "
            "lines around it so that it matches only one place."
        )
    return first
