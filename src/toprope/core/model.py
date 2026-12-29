"""What the agent needs from a model, whichever API it speaks."""

from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from typing import Protocol

from toprope.core.actions import ToolSpec
from toprope.core.messages import AssistantMessage, Message


@dataclass(frozen=True, slots=True)
class ModelText:
    """The next piece of the answer."""

    text: str


@dataclass(frozen=True, slots=True)
class ModelThinking:
    """The next piece of what the model tells itself before answering."""

    text: str


@dataclass(frozen=True, slots=True)
class ModelReply:
    """The finished reply, sent once at the end.

    `cut_off` means it hit a length limit. `prompt_tokens` is how much of the context the
    request used, or None if the server didn't say.
    """

    message: AssistantMessage
    cut_off: bool = False
    prompt_tokens: int | None = None


type ModelOutput = ModelText | ModelThinking | ModelReply


class ModelError(Exception):
    """The model couldn't reply. The message is written for the user."""


class ContextTooLongError(ModelError):
    """The conversation doesn't fit. `window` is the real limit, if the server said."""

    def __init__(self, message: str, *, window: int | None) -> None:
        super().__init__(message)
        self.window = window


class Model(Protocol):
    """A model that can stream replies."""

    name: str

    def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> AsyncGenerator[ModelOutput]:
        """Reply to a conversation, piece by piece, ending with one `ModelReply`."""
        ...

    async def loaded_window(self) -> int | None:
        """Return how many tokens fit in the model as it is loaded now, if the server can say."""
        ...

    async def list_names(self) -> list[str]:
        """List the models that `name` can be set to."""
        ...
