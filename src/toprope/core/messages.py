"""What a conversation is made of, in our own words and not any API's."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ToolCall:
    """The model asking for a tool. `arguments` is raw JSON text and may be invalid."""

    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class SystemMessage:
    """Standing instructions from us to the model."""

    text: str


@dataclass(frozen=True, slots=True)
class UserMessage:
    """Something the person typed."""

    text: str


@dataclass(frozen=True, slots=True)
class AssistantMessage:
    """What the model said, and any tools it asked for."""

    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    thinking: str = ""


@dataclass(frozen=True, slots=True)
class ToolMessage:
    """What came back from a tool. `call_id` says which request it answers."""

    call_id: str
    name: str
    text: str


type Message = SystemMessage | UserMessage | AssistantMessage | ToolMessage
