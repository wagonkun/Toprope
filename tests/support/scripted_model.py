"""A fake model that gives planned replies, so tests are fast and always the same."""

import asyncio
import json
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from itertools import count

from toprope.core.actions import ToolSpec
from toprope.core.messages import AssistantMessage, Message, ToolCall
from toprope.core.model import ModelError, ModelOutput, ModelReply, ModelText, ModelThinking


@dataclass(frozen=True)
class Hang:
    """Say something, then never finish."""

    text: str


type Step = str | AssistantMessage | ModelReply | ModelError | Hang

_ids = count(1)


def use(tool: str, **arguments: object) -> AssistantMessage:
    """Reply by asking for one tool."""
    return AssistantMessage("", (call(tool, **arguments),))


def call(tool: str, **arguments: object) -> ToolCall:
    """Build a tool call with its own id."""
    return ToolCall(f"call-{next(_ids)}", tool, json.dumps(arguments))


class ScriptedModel:
    """Gives the next planned reply each time, and remembers what it was sent."""

    def __init__(self, *steps: Step) -> None:
        self.name = "scripted"
        self.window: int | None = None
        self.requests: list[list[Message]] = []
        self.tools_offered: list[list[str]] = []
        self._steps = list(steps)

    async def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> AsyncGenerator[ModelOutput]:
        """Send the reply in pieces and then whole, like a real provider."""
        self.requests.append(list(messages))
        self.tools_offered.append([tool.name for tool in tools])
        assert self._steps, "The agent asked the model more often than the test planned"
        step = self._steps.pop(0)
        if isinstance(step, ModelError):
            raise step
        if isinstance(step, Hang):
            yield ModelText(step.text)
            await asyncio.Event().wait()
            return
        if isinstance(step, str):
            step = AssistantMessage(step)
        reply = step if isinstance(step, ModelReply) else ModelReply(step)
        if reply.message.thinking:
            yield ModelThinking(reply.message.thinking)
        for piece in reply.message.text.splitlines(keepends=True):
            yield ModelText(piece)
        yield reply

    async def loaded_window(self) -> int | None:
        """Say how much context the model was loaded with, if the test decided that."""
        return self.window

    async def list_names(self) -> list[str]:
        """Pretend the server has two models."""
        return ["scripted", "other"]
