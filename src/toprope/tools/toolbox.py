"""The set of tools the agent gets for one project."""

from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from toprope.core.actions import PreparedCall, ToolResult, ToolSpec
from toprope.core.messages import ToolCall
from toprope.tools.edit_file import EditFile
from toprope.tools.list_files import ListFiles
from toprope.tools.read_file import ReadFile
from toprope.tools.run_command import RunCommand
from toprope.tools.tool import Tool
from toprope.tools.workspace import ToolError, Workspace

DEFAULT_MAX_RESULT_CHARS = 8_000
DEFAULT_TIMEOUT_SECONDS = 120


class ProjectTools:
    """Every tool, limited to one project folder."""

    def __init__(
        self,
        root: Path,
        *,
        max_result_chars: int = DEFAULT_MAX_RESULT_CHARS,
        command_timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        workspace = Workspace(root)
        tools: list[Tool[Any]] = [
            ReadFile(workspace, max_result_chars),
            ListFiles(workspace),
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
            return _failed(f"There is no tool called {call.name}. The tools are: {names}.")
        try:
            prepared = tool.prepare_json(call.arguments)
        except ValidationError as error:
            return _failed(_explain(call.name, error))
        except ToolError as error:
            return _failed(str(error))
        return PreparedCall(_reporting_errors(prepared), prepared.approval)


def _failed(message: str) -> PreparedCall:
    async def run() -> ToolResult:
        return ToolResult(message, is_error=True)

    return PreparedCall(run)


def _reporting_errors(prepared: PreparedCall) -> Callable[[], Awaitable[ToolResult]]:
    async def run() -> ToolResult:
        try:
            return await prepared.run()
        except ToolError as error:
            return ToolResult(str(error), is_error=True)
        except OSError as error:
            return ToolResult(f"The system refused: {error.strerror}.", is_error=True)

    return run


def _explain(tool: str, error: ValidationError) -> str:
    problems = "; ".join(
        f"{'.'.join(map(str, detail['loc'])) or 'arguments'}: {detail['msg']}"
        for detail in error.errors()
    )
    return f"Those arguments don't work for {tool}. {problems}."
