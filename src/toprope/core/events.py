"""What the agent reports while it works. Each front end decides how to show it."""

from dataclasses import dataclass
from enum import Enum, auto

from toprope.core.actions import ToolResult
from toprope.core.messages import ToolCall
from toprope.core.model import ModelText, ModelThinking


@dataclass(frozen=True, slots=True)
class ToolStarted:
    """The agent is about to use a tool. It may ask for approval first."""

    call: ToolCall


@dataclass(frozen=True, slots=True)
class ToolFinished:
    """A tool gave its result."""

    call: ToolCall
    result: ToolResult


@dataclass(frozen=True, slots=True)
class ContextUsed:
    """About how full the context is now."""

    tokens: int
    window: int


@dataclass(frozen=True, slots=True)
class OldResultsCleared:
    """Old tool results were removed to make room."""

    count: int


@dataclass(frozen=True, slots=True)
class SummaryStarted:
    """The model is summarising the conversation, which can take a while."""


@dataclass(frozen=True, slots=True)
class ConversationSummarised:
    """A summary replaced the conversation so far."""

    summary: str


class StopReason(Enum):
    """Why the agent stopped working."""

    DONE = auto()
    TURN_LIMIT = auto()
    CUT_OFF = auto()
    MODEL_ERROR = auto()


@dataclass(frozen=True, slots=True)
class AgentStopped:
    """The agent is waiting for you again. `detail` explains an error."""

    reason: StopReason
    detail: str = ""


type Event = (
    ModelText
    | ModelThinking
    | ToolStarted
    | ToolFinished
    | ContextUsed
    | OldResultsCleared
    | SummaryStarted
    | ConversationSummarised
    | AgentStopped
)
