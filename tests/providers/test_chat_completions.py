"""The replies in `tests/recordings` are real ones, recorded from LM Studio."""

import re
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx
import pytest
from pydantic import JsonValue, TypeAdapter

from toprope.core.actions import ToolSpec
from toprope.core.messages import (
    AssistantMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from toprope.core.model import ModelError, ModelOutput, ModelReply, ModelText, ModelThinking
from toprope.providers.chat_completions import ChatCompletions

RECORDINGS = Path(__file__).parent.parent / "recordings"
HELLO = [UserMessage("hello")]
JSON = TypeAdapter(dict[str, JsonValue])


class FakeServer:
    """Answers with one fixed reply and remembers what it was asked."""

    def __init__(self, reply: Callable[[httpx.Request], httpx.Response]) -> None:
        self._reply = reply
        self.requests: list[httpx.Request] = []

    @classmethod
    def playing(cls, recording: str) -> "FakeServer":
        content = (RECORDINGS / recording).read_bytes()
        return cls(lambda _: httpx.Response(200, content=content))

    @classmethod
    def failing(cls, error: Exception) -> "FakeServer":
        def reply(_: httpx.Request) -> httpx.Response:
            raise error

        return cls(reply)

    def model(self, *, api_key: str | None = None, thinking: bool = True) -> ChatCompletions:
        def handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self._reply(request)

        return ChatCompletions(
            base_url="http://model.test/v1",
            name="qwen3.5-4b",
            api_key=api_key,
            thinking=thinking,
            transport=httpx.MockTransport(handle),
        )

    @property
    def body(self) -> dict[str, JsonValue]:
        return JSON.validate_json(self.requests[-1].content)


async def ask(model: ChatCompletions) -> list[ModelOutput]:
    return [output async for output in model.stream(HELLO, [])]


async def test_answer_arrives_in_pieces_and_then_whole() -> None:
    outputs = await ask(FakeServer.playing("answer.sse").model())

    assert outputs[:3] == [ModelText("Hello"), ModelText(" there"), ModelText(",")]
    reply = outputs[-1]
    assert isinstance(reply, ModelReply)
    assert reply.message == AssistantMessage("Hello there, friend.")
    assert not reply.cut_off


async def test_tool_call_is_put_together_from_its_pieces() -> None:
    outputs = await ask(FakeServer.playing("tool_call.sse").model())

    thinking = (
        "The user wants me to look at main.py to understand what it does. "
        "I should read the file first."
    )
    assert outputs[0] == ModelThinking("The")
    assert outputs[-1] == ModelReply(
        AssistantMessage(
            text="",
            tool_calls=(
                ToolCall("bDcFgtQaEXlZZs3dXpup7zj7kQStGqa4", "read_file", '{"path":"main.py"}'),
            ),
            thinking=thinking,
        ),
        prompt_tokens=290,
    )


async def test_two_tool_calls_in_one_reply_stay_separate() -> None:
    outputs = await ask(FakeServer.playing("two_tool_calls.sse").model())

    reply = outputs[-1]
    assert isinstance(reply, ModelReply)
    assert reply.message.tool_calls == (
        ToolCall("c8veYDxzwy8E63My61j0a17yyHaXImLo", "read_file", '{"path":"a.py"}'),
        ToolCall("sPlBq9pymcm8Iu4JwfYBXZCyp4KBVUTW", "read_file", '{"path":"b.py"}'),
    )


async def test_tool_calls_without_ids_get_different_ones() -> None:
    recording = (RECORDINGS / "two_tool_calls.sse").read_text(encoding="utf-8")
    without_ids = re.sub(r'"id":"(?!chatcmpl)[^"]*",', "", recording)
    server = FakeServer(lambda _: httpx.Response(200, text=without_ids))

    reply = (await ask(server.model()))[-1]

    assert isinstance(reply, ModelReply)
    first, second = (call.id for call in reply.message.tool_calls)
    assert first
    assert second
    assert first != second


async def test_reply_that_hit_the_length_limit_is_marked() -> None:
    outputs = await ask(FakeServer.playing("cut_off.sse").model())

    assert outputs[-1] == ModelReply(
        AssistantMessage("Here is the count from"), cut_off=True, prompt_tokens=20
    )


async def test_conversation_is_sent_in_the_chat_completions_format() -> None:
    server = FakeServer.playing("answer.sse")
    call = ToolCall("id-1", "read_file", '{"path":"a.py"}')
    tool = ToolSpec("read_file", "Read a file", {"type": "object"})

    stream = server.model().stream(
        [
            SystemMessage("Be brief."),
            UserMessage("What is in a.py?"),
            AssistantMessage("", (call,), thinking="I should look."),
            ToolMessage("id-1", "read_file", "x = 1"),
        ],
        [tool],
    )
    async for _ in stream:
        pass

    assert str(server.requests[0].url) == "http://model.test/v1/chat/completions"
    assert server.body == {
        "model": "qwen3.5-4b",
        "stream": True,
        "stream_options": {"include_usage": True},
        "messages": [
            {"role": "system", "content": "Be brief."},
            {"role": "user", "content": "What is in a.py?"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "id-1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path":"a.py"}'},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "id-1", "content": "x = 1"},
        ],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "description": "Read a file",
                    "parameters": {"type": "object"},
                },
            }
        ],
    }


async def test_thinking_can_be_turned_off() -> None:
    server = FakeServer.playing("answer.sse")

    await ask(server.model(thinking=False))

    assert server.body["reasoning_effort"] == "none"


async def test_api_key_is_sent_only_when_there_is_one() -> None:
    server = FakeServer.playing("answer.sse")

    await ask(server.model(api_key="sk-secret"))
    await ask(server.model())

    assert server.requests[0].headers["Authorization"] == "Bearer sk-secret"
    assert "Authorization" not in server.requests[1].headers


async def test_error_status_becomes_a_model_error_with_the_servers_words() -> None:
    content = (RECORDINGS / "bad_role.json").read_bytes()
    server = FakeServer(lambda _: httpx.Response(400, content=content))

    with pytest.raises(ModelError, match="Got 'wizard'"):
        await ask(server.model())


async def test_error_status_without_a_message_still_says_something() -> None:
    server = FakeServer(lambda _: httpx.Response(502, content=b"<html>Bad gateway</html>"))

    with pytest.raises(ModelError, match="error 502"):
        await ask(server.model())


async def test_too_long_conversation_is_explained_in_plain_words() -> None:
    # LM Studio reports this inside a "200 OK" stream.
    with pytest.raises(ModelError, match="too long for the context") as caught:
        await ask(FakeServer.playing("too_long.sse").model())

    assert "{" not in str(caught.value)


async def test_server_that_is_not_running_is_explained() -> None:
    server = FakeServer.failing(httpx.ConnectError("refused"))

    with pytest.raises(ModelError, match=r"Can't reach the model server at http://model\.test/v1"):
        await ask(server.model())


async def test_server_that_does_not_answer_is_explained() -> None:
    server = FakeServer.failing(httpx.ReadTimeout("slow"))

    with pytest.raises(ModelError, match="took too long"):
        await ask(server.model())


async def test_connection_that_breaks_half_way_is_an_error() -> None:
    async def broken() -> AsyncIterator[bytes]:
        yield (RECORDINGS / "answer.sse").read_bytes()[:900]
        raise httpx.ReadError("reset")

    server = FakeServer(lambda _: httpx.Response(200, content=broken()))

    with pytest.raises(ModelError, match="connection to the model server broke"):
        await ask(server.model())


async def test_stream_that_ends_early_is_an_error_and_not_a_short_answer() -> None:
    whole = (RECORDINGS / "answer.sse").read_bytes()
    server = FakeServer(lambda _: httpx.Response(200, content=whole[: whole.index(b"\n\n") + 2]))

    with pytest.raises(ModelError, match="before finishing"):
        await ask(server.model())


async def test_reply_in_another_format_is_an_error() -> None:
    server = FakeServer(lambda _: httpx.Response(200, content=b'data: {"choices": "what"}\n\n'))

    with pytest.raises(ModelError, match="couldn't be understood"):
        await ask(server.model())


async def test_lists_the_models_the_server_has() -> None:
    server = FakeServer(
        lambda _: httpx.Response(200, content=(RECORDINGS / "models.json").read_bytes())
    )

    assert await server.model().list_names() == [
        "qwen3.5-4b",
        "huihui-qwen3.5-9b-abliterated",
        "text-embedding-nomic-embed-text-v1.5",
    ]
    assert str(server.requests[0].url) == "http://model.test/v1/models"


async def test_listing_models_explains_errors_too() -> None:
    refused = FakeServer(lambda _: httpx.Response(401, content=b'{"error":{"message":"Bad key"}}'))
    nonsense = FakeServer(lambda _: httpx.Response(200, content=b"hello"))

    with pytest.raises(ModelError, match="Bad key"):
        await refused.model().list_names()
    with pytest.raises(ModelError, match="couldn't be understood"):
        await nonsense.model().list_names()
