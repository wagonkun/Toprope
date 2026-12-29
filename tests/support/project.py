"""A real temporary project folder to run tools in."""

import json
from pathlib import Path

from toprope.core.actions import PreparedCall, ToolResult
from toprope.core.messages import ToolCall
from toprope.tools.toolbox import ProjectTools


class Project:
    """A project folder and the tools that work on it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.tools = ProjectTools(root, max_result_chars=8_000, command_timeout_seconds=120)

    def write(self, path: str, text: str) -> Path:
        """Create a file, keeping its line endings exactly as given."""
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode())
        return file

    def read(self, path: str) -> str:
        """Read a file, keeping its line endings exactly as they are."""
        return (self.root / path).read_bytes().decode()

    def prepare(self, tool: str, **arguments: object) -> PreparedCall:
        """Ask for a tool the way a model does, with JSON text."""
        return self.tools.prepare(ToolCall("call-1", tool, json.dumps(arguments)))

    async def run(self, tool: str, **arguments: object) -> ToolResult:
        """Run a tool as if the user had already approved it."""
        return await self.prepare(tool, **arguments).run()
