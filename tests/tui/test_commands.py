from tests.support.scripted_model import Hang
from tests.tui.conftest import OpenApp
from toprope.core.messages import AssistantMessage, SystemMessage, UserMessage
from toprope.core.model import ModelError, ModelReply


async def test_help_lists_the_commands_and_keys(open_app: OpenApp) -> None:
    async with open_app() as user:
        await user.say("/help")

        await user.sees("/help", "/model", "/clear", "/compact", "Esc", "Ctrl+J", "Ctrl+Q")


async def test_model_lists_what_the_server_has(open_app: OpenApp) -> None:
    async with open_app() as user:
        await user.say("/model")

        await user.sees("scripted (in use)", "other")


async def test_model_switches_to_another_one(open_app: OpenApp) -> None:
    async with open_app() as user:
        await user.say("/model other")

        await user.sees("Now using other.")
        assert user.model.name == "other"


async def test_model_refuses_one_the_server_does_not_have(open_app: OpenApp) -> None:
    async with open_app() as user:
        await user.say("/model nope")

        await user.sees("The server has no model called nope.")
        assert user.model.name == "scripted"


async def test_model_explains_when_the_server_is_down(open_app: OpenApp) -> None:
    async def fail() -> list[str]:
        raise ModelError("Can't reach the model server.")

    async with open_app() as user:
        user.model.list_names = fail

        await user.say("/model")

        await user.sees("Can't reach the model server.", "Ready")


async def test_clear_starts_again(open_app: OpenApp) -> None:
    async with open_app("Nice to meet you.", "I don't know.") as user:
        await user.say("I am Sam")
        await user.sees("Nice to meet you.")

        await user.say("/clear")
        await user.does_not_see("Nice to meet you.")
        await user.say("Who am I?")

        await user.sees("I don't know.")
        assert user.model.requests[1] == [
            SystemMessage("Be a good agent."),
            UserMessage("Who am I?"),
        ]


async def test_clear_also_clears_how_full_the_context_is(open_app: OpenApp) -> None:
    async with open_app(ModelReply(AssistantMessage("Hi."), prompt_tokens=9_000)) as user:
        await user.say("hi")
        await user.sees("9,001 / 16,384 tokens")

        await user.say("/clear")

        await user.does_not_see("tokens")


async def test_compact_after_an_error_is_not_called_an_empty_answer(open_app: OpenApp) -> None:
    async with open_app(ModelError("No connection."), "You said hi.") as user:
        await user.say("hi")
        await user.sees("No connection.")

        await user.say("/compact")

        await user.sees("You said hi.", "Ready")
        await user.does_not_see("empty answer")


async def test_compact_shows_the_summary(open_app: OpenApp) -> None:
    async with open_app("Nice to meet you.", "The user is called Sam.") as user:
        await user.say("I am Sam")
        await user.sees("Nice to meet you.")

        await user.say("/compact")

        await user.sees("Summary of the conversation", "The user is called Sam.", "Ready")


async def test_compact_with_nothing_to_do_says_so(open_app: OpenApp) -> None:
    async with open_app() as user:
        await user.say("/compact")

        await user.sees("There is nothing to summarise yet.")


async def test_unknown_command_is_not_sent_to_the_model(open_app: OpenApp) -> None:
    async with open_app() as user:
        await user.say("/quack")

        await user.sees("There is no command called /quack.")
        assert user.model.requests == []


async def test_message_that_starts_with_a_path_is_not_a_command(open_app: OpenApp) -> None:
    async with open_app("A password file.") as user:
        await user.say("/etc/passwd is what?")

        await user.sees("A password file.")


async def test_commands_wait_until_the_agent_is_done(open_app: OpenApp) -> None:
    async with open_app(Hang("Once upon")) as user:
        await user.say("Tell me a story")
        await user.sees("Once upon")

        await user.say("/clear")

        await user.sees("Still working", "Once upon")
