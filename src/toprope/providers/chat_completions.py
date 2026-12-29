"""Talks to any server that speaks OpenAI's Chat Completions format, such as LM Studio."""

from collections.abc import AsyncGenerator, AsyncIterator, Generator, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4

import httpx
from pydantic import BaseModel, ValidationError

from toprope.core.actions import ToolSpec
from toprope.core.messages import (
    AssistantMessage,
    Message,
    SystemMessage,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from toprope.core.model import ModelError, ModelOutput, ModelReply, ModelText, ModelThinking

# A local model may need minutes to load or to read a long conversation before it says anything.
TIMEOUT = httpx.Timeout(30, connect=5, read=300)


class ChatCompletions:
    """One model on one server."""

    def __init__(
        self,
        *,
        base_url: str,
        name: str,
        api_key: str | None = None,
        thinking: bool = True,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = name
        self._base_url = base_url
        self._thinking = thinking
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            timeout=TIMEOUT,
            transport=transport,
        )

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> AsyncGenerator[ModelOutput]:
        """Reply to a conversation, piece by piece, ending with one `ModelReply`."""
        reply = _ReplyBuilder()
        with self._explaining_errors():
            request = self._client.stream(
                "POST", "chat/completions", json=self._request_body(messages, tools)
            )
            async with request as response:
                await _raise_for_status(response)
                async for data in _events(response):
                    for output in reply.add(_Chunk.model_validate_json(data)):
                        yield output
        yield reply.finish()

    async def list_names(self) -> list[str]:
        """List the models the server has."""
        with self._explaining_errors():
            response = await self._client.get("models")
            await _raise_for_status(response)
            return [model.id for model in _ModelList.model_validate_json(response.content).data]

    def _request_body(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> dict[str, object]:
        body: dict[str, object] = {
            "model": self.name,
            "stream": True,
            "stream_options": {"include_usage": True},
            "messages": [_message_to_json(message) for message in messages],
        }
        if tools:
            body["tools"] = [_tool_to_json(tool) for tool in tools]
        if not self._thinking:
            body["reasoning_effort"] = "none"
        return body

    @contextmanager
    def _explaining_errors(self) -> Generator[None]:
        """Turn every way the connection can fail into words the user can act on."""
        try:
            yield
        except httpx.ConnectError as error:
            raise ModelError(
                f"Can't reach the model server at {self._base_url}. Is it running?"
            ) from error
        except httpx.TimeoutException as error:
            raise ModelError("The model server took too long to answer.") from error
        except httpx.HTTPError as error:
            raise ModelError("The connection to the model server broke. Try again.") from error
        except ValidationError as error:
            raise ModelError("The model server's reply couldn't be understood.") from error


class _FunctionPart(BaseModel):
    name: str | None = None
    arguments: str | None = None


class _ToolCallPart(BaseModel):
    index: int = 0
    id: str | None = None
    function: _FunctionPart = _FunctionPart()


class _Delta(BaseModel):
    content: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[_ToolCallPart] | None = None


class _Choice(BaseModel):
    delta: _Delta = _Delta()
    finish_reason: str | None = None


class _Usage(BaseModel):
    prompt_tokens: int


class _ErrorDetail(BaseModel):
    message: str


class _ErrorBody(BaseModel):
    error: _ErrorDetail | str


class _Chunk(BaseModel):
    choices: list[_Choice] = []
    usage: _Usage | None = None
    error: _ErrorDetail | str | None = None


class _ModelInfo(BaseModel):
    id: str


class _ModelList(BaseModel):
    data: list[_ModelInfo]


@dataclass(slots=True)
class _PartialCall:
    id: str = ""
    name: str = ""
    arguments: str = ""


class _ReplyBuilder:
    """Puts a reply back together from the small pieces it arrives in."""

    def __init__(self) -> None:
        self._text = ""
        self._thinking = ""
        self._calls: dict[int, _PartialCall] = {}
        self._finish_reason: str | None = None
        self._prompt_tokens: int | None = None

    def add(self, chunk: _Chunk) -> Iterator[ModelText | ModelThinking]:
        """Take in one piece, and pass on any text in it."""
        if chunk.error:
            raise ModelError(_explain(chunk.error))
        if chunk.usage:
            self._prompt_tokens = chunk.usage.prompt_tokens
        for choice in chunk.choices:
            self._finish_reason = choice.finish_reason or self._finish_reason
            for part in choice.delta.tool_calls or []:
                self._add_call_part(part)
            if thinking := choice.delta.reasoning_content:
                self._thinking += thinking
                yield ModelThinking(thinking)
            if text := choice.delta.content:
                self._text += text
                yield ModelText(text)

    def _add_call_part(self, part: _ToolCallPart) -> None:
        call = self._calls.setdefault(part.index, _PartialCall())
        call.id = part.id or call.id
        call.name = part.function.name or call.name
        call.arguments += part.function.arguments or ""

    def finish(self) -> ModelReply:
        """Return the whole reply, once the server has said it is complete."""
        if self._finish_reason is None:
            raise ModelError("The model server stopped before finishing its reply. Try again.")
        calls = tuple(
            # The id links a result to its call, so make one up if the server didn't.
            ToolCall(call.id or f"call-{uuid4().hex}", call.name, call.arguments)
            for _, call in sorted(self._calls.items())
        )
        return ModelReply(
            AssistantMessage(self._text, calls, self._thinking),
            cut_off=self._finish_reason == "length",
            prompt_tokens=self._prompt_tokens,
        )


async def _events(response: httpx.Response) -> AsyncIterator[str]:
    """Read server-sent events: lines that start with "data:", until "[DONE]"."""
    async for line in response.aiter_lines():
        if line.startswith("data:"):
            data = line.removeprefix("data:").strip()
            if data == "[DONE]":
                return
            yield data


async def _raise_for_status(response: httpx.Response) -> None:
    if response.is_success:
        return
    try:
        error = _ErrorBody.model_validate_json(await response.aread()).error
    except ValidationError:
        raise ModelError(f"The model server answered with error {response.status_code}.") from None
    raise ModelError(_explain(error))


def _explain(error: _ErrorDetail | str) -> str:
    message = error if isinstance(error, str) else error.message
    if "exceed_context_size" in message or "context_length_exceeded" in message:
        return "The conversation is too long for the context the model was loaded with."
    return f"The model server said: {message}"


def _message_to_json(message: Message) -> dict[str, object]:
    match message:
        case SystemMessage(text):
            return {"role": "system", "content": text}
        case UserMessage(text):
            return {"role": "user", "content": text}
        case ToolMessage(call_id, _, text):
            return {"role": "tool", "tool_call_id": call_id, "content": text}
        case AssistantMessage(text, calls):
            # Old thinking is left out: it fills the context, and models don't expect it back.
            body: dict[str, object] = {"role": "assistant", "content": text}
            if calls:
                body["tool_calls"] = [_call_to_json(call) for call in calls]
            return body


def _call_to_json(call: ToolCall) -> dict[str, object]:
    function = {"name": call.name, "arguments": call.arguments}
    return {"id": call.id, "type": "function", "function": function}


def _tool_to_json(tool: ToolSpec) -> dict[str, object]:
    function = {
        "name": tool.name,
        "description": tool.description,
        "parameters": dict(tool.parameters),
    }
    return {"type": "function", "function": function}
