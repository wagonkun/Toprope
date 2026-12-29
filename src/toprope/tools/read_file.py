"""The `read_file` tool."""

from typing import override

from pydantic import Field

from toprope.core.actions import PreparedCall, ToolResult
from toprope.tools.tool import Tool, ToolArguments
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
    def prepare(self, arguments: ReadFileArguments) -> PreparedCall:
        """Prepare to read. That changes nothing, so it needs no approval."""

        async def run() -> ToolResult:
            return ToolResult(self._read(arguments.path, arguments.start_line))

        return PreparedCall(run)

    def _read(self, path: str, start_line: int) -> str:
        lines = self._workspace.read_text(path).replace("\r\n", "\n").splitlines(keepends=True)
        if not lines:
            return "[The file is empty.]"
        if start_line > len(lines):
            count = "1 line" if len(lines) == 1 else f"{len(lines)} lines"
            raise ToolError(f"{path} has only {count}.")

        shown = ""
        end = start_line - 1
        while end < len(lines) and len(shown) + len(lines[end]) <= self._max_chars:
            shown += lines[end]
            end += 1

        if not shown:
            start = lines[end][: self._max_chars]
            return f"{start}\n[Line {start_line} was too long and was cut.]"
        if end < len(lines):
            shown += (
                f"\n[Showed lines {start_line} to {end} of {len(lines)}. "
                f"Use start_line={end + 1} to read on.]"
            )
        return shown
