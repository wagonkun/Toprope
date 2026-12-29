"""The `list_files` tool."""

from collections import deque
from collections.abc import Iterator
from itertools import islice
from pathlib import Path
from typing import override

from pydantic import Field

from toprope.core.actions import PreparedCall, ToolResult
from toprope.core.state import STATE_FOLDER
from toprope.tools.tool import Tool, ToolArguments
from toprope.tools.workspace import ToolError, Workspace

MAX_ENTRIES = 300

# Downloaded or generated files, which would drown out the project's own.
NOISE = frozenset(
    {
        ".git",
        ".hypothesis",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "node_modules",
        "venv",
    }
)


class ListFilesArguments(ToolArguments):
    """Arguments for `list_files`."""

    path: str = Field(default=".", description="Folder to list, relative to the project folder")


class ListFiles(Tool[ListFilesArguments]):
    """Shows what is in the project, nearest files first."""

    name = "list_files"
    description = "List the files in the project, or in one folder of it."
    arguments = ListFilesArguments

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace

    @override
    def prepare(self, arguments: ListFilesArguments) -> PreparedCall:
        """Prepare to list. That changes nothing, so it needs no approval."""

        async def run() -> ToolResult:
            return ToolResult(self._list(arguments.path))

        return PreparedCall(run)

    def _list(self, path: str) -> str:
        folder = self._workspace.resolve(path)
        if folder.is_file():
            raise ToolError(f"{path} is a file. Use read_file to see what is in it.")
        if not folder.is_dir():
            raise ToolError(f"There is no folder called {path}.")

        entries = list(islice(self._walk(folder), MAX_ENTRIES + 1))
        if not entries:
            return "[The folder is empty.]"
        text = "\n".join(entries[:MAX_ENTRIES])
        if len(entries) > MAX_ENTRIES:
            text += f"\n[Showed the first {MAX_ENTRIES}. List a folder to see more of it.]"
        return text

    def _walk(self, start: Path) -> Iterator[str]:
        """Go level by level, so a cut list still shows the shape of the whole project."""
        folders = deque([start])
        while folders:
            for entry in sorted(folders.popleft().iterdir()):
                if entry.name == STATE_FOLDER:
                    continue
                name = entry.relative_to(self._workspace.root).as_posix()
                if entry.is_symlink() or not entry.is_dir():
                    yield name
                elif entry.name in NOISE:
                    yield f"{name}/ (not listed)"
                else:
                    yield f"{name}/"
                    folders.append(entry)
