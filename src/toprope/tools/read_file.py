"""The `read_file` tool."""

from typing import override

from pydantic import Field

from toprope.core.actions import ToolResult
from toprope.tools.tool import Action, Tool, ToolArguments
from toprope.tools.workspace import ToolError, Workspace


class ReadFileArguments(ToolArguments):
    """Arguments for `read_file`."""

    path: str = Field(description="Path of the file, relative to the project folder")
    start_line: int = Field(default=1, ge=1, description="First line to show, for long files")


class ReadFile(Tool[ReadFileArguments]):
    """Shows a text file, in parts if it is long."""

    name = "read_file"
    description = "Read a text file from the project."
    arguments = ReadFileArguments

    def __init__(self, workspace: Workspace, max_chars: int) -> None:
        self._workspace = workspace
        self._max_chars = max_chars

    @override
    def title(self, arguments: ReadFileArguments) -> str:
        start = f" from line {arguments.start_line}" if arguments.start_line > 1 else ""
        return f"Read {arguments.path}{start}"

    @override
    def plan(self, arguments: ReadFileArguments) -> Action:
        async def run() -> ToolResult:
            return self._read(arguments.path, arguments.start_line)

        return Action(run)

    def _read(self, path: str, start_line: int) -> ToolResult:
        text = self._workspace.read_text(path).replace("\r\n", "\n")
        if not text:
            return ToolResult("[The file is empty.]", summary="Empty file")
        lines = text.splitlines(keepends=True)
        count = "1 line" if len(lines) == 1 else f"{len(lines)} lines"
        if start_line > len(lines):
            raise ToolError(f"{path} has only {count}.")

        shown = ""
        end = start_line - 1
        while end < len(lines) and len(shown) + len(lines[end]) <= self._max_chars:
            shown += lines[end]
            end += 1

        if not shown:
            start = lines[end][: self._max_chars]
            note = f"Line {start_line} was too long and was cut."
            return ToolResult(f"{start}\n[{note}]", summary=note)
        if end < len(lines):
            shown += (
                f"\n[Showed lines {start_line} to {end} of {len(lines)}. "
                f"Use start_line={end + 1} to read on.]"
            )
        is_whole = start_line == 1 and end == len(lines)
        return ToolResult(
            shown, summary=count if is_whole else f"Lines {start_line} to {end} of {len(lines)}"
        )
