"""The set of tools the agent gets for one project."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from toprope.core.actions import PreparedCall, ToolSpec
from toprope.core.messages import ToolCall
from toprope.tools.edit_file import EditFile
from toprope.tools.list_files import ListFiles
from toprope.tools.read_file import ReadFile
from toprope.tools.run_command import RunCommand
from toprope.tools.tool import Tool, failed_call
from toprope.tools.workspace import Workspace


class ProjectTools:
    """Every tool, limited to one project folder."""

    def __init__(self, root: Path, *, max_result_chars: int, command_timeout_seconds: int) -> None:
        workspace = Workspace(root)
        tools: list[Tool[Any]] = [
            ReadFile(workspace, max_result_chars),
            ListFiles(workspace, max_result_chars),
            EditFile(workspace),
            RunCommand(workspace, max_result_chars, command_timeout_seconds),
        ]
        self._tools = {tool.name: tool for tool in tools}

    @property
    def specs(self) -> Sequence[ToolSpec]:
        """Describe every tool to the model."""
        return [tool.spec for tool in self._tools.values()]

    def prepare(self, call: ToolCall) -> PreparedCall:
        """Check a call without carrying it out. Bad calls become error results."""
        tool = self._tools.get(call.name)
        if tool is None:
            names = ", ".join(self._tools)
            return failed_call(
                f"{call.name} {call.arguments}",
                f"There is no tool called {call.name}. The tools are: {names}.",
            )
        return tool.prepare(call.arguments)
