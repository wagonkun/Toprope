"""Talks to any server that speaks OpenAI's Chat Completions format, such as LM Studio."""

import re
from collections.abc import AsyncGenerator, AsyncIterator, Generator, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4

import httpx
from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError

from toprope.core.actions import ToolSpec
from toprope.core.messages import (
    AssistantMessage,
    Message,
    SystemMessage,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from toprope.core.model import (
    ContextTooLongError,
    ModelError,
    ModelOutput,
    ModelReply,
    ModelText,
    ModelThinking,
)

# A local model may need minutes to load or to read a long conversation before it says anything.
TIMEOUT = httpx.Timeout(30, connect=5, read=300)

ARGUMENTS = TypeAdapter(dict[str, JsonValue])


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
        self._is_lm_studio = True  # until it turns out not to be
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

    async def loaded_window(self) -> int | None:
        """Ask LM Studio how much context the model was loaded with.

        This matters because LM Studio doesn't always give an error when a conversation is too
        long. It can silently drop messages from the middle instead.
        """
        if not self._is_lm_studio:
            return None
        url = httpx.URL(self._base_url).copy_with(path=f"/api/v0/models/{self.name}")
        try:
            response = await self._client.get(url)
            return _LoadedModel.model_validate_json(response.content).loaded_context_length
        except ValidationError:
            self._is_lm_studio = False
        except httpx.HTTPError:
            pass  # The next real request will explain what is wrong with the connection.
        return None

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


class _LoadedModel(BaseModel):
    """LM Studio's own description of a model. The length is missing until it is loaded."""

    state: str
    loaded_context_length: int | None = None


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
            raise _to_model_error(chunk.error)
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
    async for line in _lines(response):
        if line.startswith("data:"):
            data = line.removeprefix("data:").strip()
            if data == "[DONE]":
                return
            yield data


async def _lines(response: httpx.Response) -> AsyncIterator[str]:
    """Split at line breaks only. httpx also splits at rare characters that text may contain."""
    rest = ""
    async for text in response.aiter_text():
        *lines, rest = (rest + text).split("\n")
        for line in lines:
            yield line
    yield rest


async def _raise_for_status(response: httpx.Response) -> None:
    if response.is_success:
        return
    try:
        error = _ErrorBody.model_validate_json(await response.aread()).error
    except ValidationError:
        raise ModelError(f"The model server answered with error {response.status_code}.") from None
    raise _to_model_error(error)


def _to_model_error(error: _ErrorDetail | str) -> ModelError:
    message = error if isinstance(error, str) else error.message
    # LM Studio: "exceeds the available context size (16384 tokens)".
    # OpenAI: "maximum context length is 8192 tokens".
    if size := re.search(r"context (?:size|length)\D*(\d+) tokens", message):
        return ContextTooLongError(
            "The conversation is too long for the model.", window=int(size[1])
        )
    return ModelError(f"The model server said: {message}")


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
    function = {"name": call.name, "arguments": _valid_arguments(call.arguments)}
    return {"id": call.id, "type": "function", "function": function}


def _valid_arguments(arguments: str) -> str:
    """Leave out broken arguments. The error result after the call says what was wrong.

    LM Studio answers every request that contains broken ones with error 500.
    """
    try:
        ARGUMENTS.validate_json(arguments)
    except ValidationError:
        return "{}"
    return arguments


def _tool_to_json(tool: ToolSpec) -> dict[str, object]:
    function = {
        "name": tool.name,
        "description": tool.description,
        "parameters": dict(tool.parameters),
    }
    return {"type": "function", "function": function}
