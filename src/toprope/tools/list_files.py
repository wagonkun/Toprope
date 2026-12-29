"""The `list_files` tool."""

from collections import deque
from collections.abc import Iterator
from pathlib import Path
from typing import override

from pydantic import Field

from toprope.core.actions import ToolResult
from toprope.core.state import STATE_FOLDER
from toprope.tools.tool import Action, Tool, ToolArguments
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

    def __init__(self, workspace: Workspace, max_chars: int) -> None:
        self._workspace = workspace
        self._max_chars = max_chars

    @override
    def title(self, arguments: ListFilesArguments) -> str:
        return f"List {arguments.path}"

    @override
    def plan(self, arguments: ListFilesArguments) -> Action:
        async def run() -> ToolResult:
            return self._list(arguments.path)

        return Action(run)

    def _list(self, path: str) -> ToolResult:
        folder = self._workspace.resolve(path)
        if folder.is_file():
            raise ToolError(f"{path} is a file. Use read_file to see what is in it.")
        if not folder.is_dir():
            raise ToolError(f"There is no folder called {path}.")

        text, count = "", 0
        for entry in self._walk(folder):
            if count == MAX_ENTRIES or len(text) + len(entry) > self._max_chars:
                note = f"[Showed the first {count}. List a folder to see more of it.]"
                return ToolResult(text + note, summary=f"The first {count} entries")
            text += f"{entry}\n"
            count += 1
        if not count:
            return ToolResult("[The folder is empty.]", summary="Empty folder")
        return ToolResult(
            text.removesuffix("\n"), summary="1 entry" if count == 1 else f"{count} entries"
        )

    def _walk(self, start: Path) -> Iterator[str]:
        """Go level by level, so a cut list still shows the shape of the whole project."""
        folders = deque([start])
        while folders:
            folder = folders.popleft()
            try:
                entries = sorted(folder.iterdir())
            except PermissionError:
                yield f"{self._name(folder)}/ (can't be opened)"
                continue
            for entry in entries:
                if entry.name == STATE_FOLDER:
                    continue
                if entry.is_symlink() or not entry.is_dir():
                    yield self._name(entry)
                elif entry.name in NOISE:
                    yield f"{self._name(entry)}/ (not listed)"
                else:
                    yield f"{self._name(entry)}/"
                    folders.append(entry)

    def _name(self, entry: Path) -> str:
        return entry.relative_to(self._workspace.root).as_posix()
