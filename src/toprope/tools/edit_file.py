"""The `edit_file` tool."""

from dataclasses import dataclass
from pathlib import Path
from typing import override

from pydantic import Field

from toprope.core.actions import EditApproval, PreparedCall, ToolResult
from toprope.tools.tool import Tool, ToolArguments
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
    def prepare(self, arguments: EditFileArguments) -> PreparedCall:
        """Work out the change, so an edit that can't work never reaches the user."""
        edit = self._plan(arguments)

        async def run() -> ToolResult:
            return ToolResult(self._apply(edit))

        return PreparedCall(run, edit.approval)

    def _plan(self, arguments: EditFileArguments) -> _Edit:
        old, new = arguments.old_text, arguments.new_text
        file = self._workspace.resolve_for_writing(arguments.path)
        # The real name, because a link could make one file look like another.
        name = file.relative_to(self._workspace.root).as_posix()

        if not old:
            if file.exists():
                raise ToolError(
                    f"{name} already exists. To change it, give the old_text to replace."
                )
            return _Edit(file, name, None, new, EditApproval(name, "", new))

        if old == new:
            raise ToolError("old_text and new_text are the same, so there is nothing to change.")
        raw = self._workspace.read_text(name)
        uses_crlf = raw.count("\r\n") == raw.count("\n") > 0
        before = raw.replace("\r\n", "\n") if uses_crlf else raw
        after = _replace_once(before, old, new, name)
        raw_after = after.replace("\n", "\r\n") if uses_crlf else after
        return _Edit(file, name, raw, raw_after, EditApproval(name, before, after))

    def _apply(self, edit: _Edit) -> str:
        # The user approved a change to the file they were shown, not to whatever is there now.
        current = self._workspace.read_text(edit.name) if edit.file.exists() else None
        if current != edit.raw_before:
            raise ToolError(f"{edit.name} changed while waiting for approval. Read it again first.")
        edit.file.parent.mkdir(parents=True, exist_ok=True)
        edit.file.write_bytes(edit.raw_after.encode())
        return f"{'Created' if edit.raw_before is None else 'Edited'} {edit.name}."


def _replace_once(text: str, old: str, new: str, name: str) -> str:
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
    return text[:first] + new + text[first + len(old) :]
