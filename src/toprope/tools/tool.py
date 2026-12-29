"""What every tool has in common."""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError

from toprope.core.actions import ApprovalRequest, PreparedCall, ToolResult, ToolSpec
from toprope.tools.workspace import ToolError


class ToolArguments(BaseModel):
    """Base for tool arguments. Unknown ones are refused so the model learns of its mistake."""

    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True, slots=True)
class Action:
    """What a tool wants to do, and the approval it needs first, if any."""

    run: Callable[[], Awaitable[ToolResult]]
    approval: ApprovalRequest | None = None


class Tool[Arguments: ToolArguments](ABC):
    """One thing the agent can do."""

    name: ClassVar[str]
    description: ClassVar[str]
    arguments: type[Arguments]

    @property
    def spec(self) -> ToolSpec:
        """Describe this tool to the model."""
        return ToolSpec(self.name, self.description, self.arguments.model_json_schema())

    @abstractmethod
    def title(self, arguments: Arguments) -> str:
        """Say what a call does, for people to read."""

    @abstractmethod
    def plan(self, arguments: Arguments) -> Action:
        """Check a call without changing anything, and say whether it needs approval."""

    def prepare(self, raw_arguments: str) -> PreparedCall:
        """Check the raw JSON a model sent. Whatever is wrong with it becomes an error result."""
        try:
            # Some models send nothing at all when every argument is optional.
            arguments = self.arguments.model_validate_json(raw_arguments or "{}")
        except ValidationError as error:
            return failed_call(f"{self.name} {raw_arguments}", _explain(self.name, error))
        title = self.title(arguments)
        try:
            action = self.plan(arguments)
        except (ToolError, OSError) as error:
            return failed_call(title, _describe_error(error))
        return PreparedCall(title, _reporting_errors(action), action.approval)


def failed_call(title: str, message: str) -> PreparedCall:
    """Make a call that does nothing except tell the model what was wrong."""

    async def run() -> ToolResult:
        return _error(message)

    return PreparedCall(title, run)


def _reporting_errors(action: Action) -> Callable[[], Awaitable[ToolResult]]:
    async def run() -> ToolResult:
        try:
            return await action.run()
        except (ToolError, OSError) as error:
            return _error(_describe_error(error))

    return run


def _error(message: str) -> ToolResult:
    return ToolResult(message, summary=message, is_error=True)


def _describe_error(error: ToolError | OSError) -> str:
    return f"The system refused: {error.strerror}." if isinstance(error, OSError) else str(error)


def _explain(tool: str, error: ValidationError) -> str:
    problems = "; ".join(
        f"{'.'.join(map(str, detail['loc'])) or 'arguments'}: {detail['msg']}"
        for detail in error.errors()
    )
    return f"Those arguments don't work for {tool}. {problems}."
