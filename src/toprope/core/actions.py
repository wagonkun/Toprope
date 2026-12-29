"""How the agent uses tools without knowing what any of them do."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from toprope.core.messages import ToolCall


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """How a tool is described to the model. `parameters` is a JSON Schema."""

    name: str
    description: str
    parameters: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class ToolResult:
    """What a tool produced: `text` for the model, and a shorter `summary` for people."""

    text: str
    summary: str
    is_error: bool = False


@dataclass(frozen=True, slots=True)
class EditApproval:
    """A file change waiting for the user's yes."""

    path: str
    before: str
    after: str
    is_new: bool = False


@dataclass(frozen=True, slots=True)
class CommandApproval:
    """A shell command waiting for the user's yes."""

    command: str
    timeout_seconds: int


type ApprovalRequest = EditApproval | CommandApproval

type Approver = Callable[[ApprovalRequest], Awaitable[bool]]


@dataclass(frozen=True, slots=True)
class PreparedCall:
    """A tool call that has been checked but not carried out yet.

    `title` says what it does, such as "Read main.py". If `approval` is set, the user must say
    yes before `run` is called.
    """

    title: str
    run: Callable[[], Awaitable[ToolResult]]
    approval: ApprovalRequest | None = None


class Toolbox(Protocol):
    """The set of tools an agent has."""

    @property
    def specs(self) -> Sequence[ToolSpec]:
        """Describe every tool to the model."""
        ...

    def prepare(self, call: ToolCall) -> PreparedCall:
        """Check a call without carrying it out. Bad calls become error results."""
        ...
