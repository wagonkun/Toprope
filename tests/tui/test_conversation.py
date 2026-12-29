from tests.support.project import Project
from tests.support.scripted_model import Hang, use
from tests.tui.conftest import OpenApp
from toprope.core.agent import Limits
from toprope.core.messages import AssistantMessage, UserMessage
from toprope.core.model import ModelError, ModelReply


async def test_shows_the_question_and_the_answer(open_app: OpenApp) -> None:
    async with open_app("It is a **greeting**.") as user:
        await user.say("What is hello?")

        await user.sees("What is hello?", "It is a greeting.", "Ready")


async def test_answer_appears_while_it_is_being_written(open_app: OpenApp) -> None:
    async with open_app(Hang("Once upon a time")) as user:
        await user.say("Tell me a story")

        await user.sees("Once upon a time", "Esc to stop")


async def test_thinking_is_folded_away_when_the_answer_starts(open_app: OpenApp) -> None:
    async with open_app(AssistantMessage("Four.", thinking="Two and two...")) as user:
        await user.say("2 + 2?")

        await user.sees("Four.", "Thought for")
        await user.does_not_see("Two and two...")


async def test_tools_are_shown_with_a_short_result(open_app: OpenApp, project: Project) -> None:
    project.write("main.py", "x = 1\ny = 2\n")
    async with open_app(
        use("read_file", path="main.py"), use("list_files"), use("read_file", path="no.py"), "OK."
    ) as user:
        await user.say("Look around")

        await user.sees("Read main.py", "2 lines", "List .", "Read no.py")
        await user.sees("There is no file called no.py.", "OK.")


async def test_status_line_shows_the_model_and_how_full_the_context_is(open_app: OpenApp) -> None:
    reply = ModelReply(AssistantMessage("Hi."), prompt_tokens=4_096)
    async with open_app(reply) as user:
        await user.sees("scripted", "Ready")

        await user.say("hi")

        await user.sees("4,097 / 16,384 tokens (25%)")


async def test_model_error_is_shown_and_you_can_try_again(open_app: OpenApp) -> None:
    async with open_app(ModelError("Can't reach the model server."), "Hello!") as user:
        await user.say("hi")
        await user.sees("Can't reach the model server.", "Ready")

        await user.say("hi")
        await user.sees("Hello!")


async def test_turn_limit_is_explained(open_app: OpenApp) -> None:
    async with open_app(
        use("list_files"), limits=Limits(max_turns=1, context_window=16_384)
    ) as user:
        await user.say("Go")

        await user.sees("Stopped at the turn limit")


async def test_cut_off_reply_is_explained(open_app: OpenApp) -> None:
    async with open_app(ModelReply(AssistantMessage("One, two"), cut_off=True)) as user:
        await user.say("Count")

        await user.sees("One, two", "The reply was cut off")


async def test_empty_answer_is_pointed_out(open_app: OpenApp) -> None:
    async with open_app(AssistantMessage("\n\n"), AssistantMessage("")) as user:
        await user.say("hi")

        await user.sees("The model gave an empty answer")


async def test_silence_after_using_a_tool_is_pointed_out(open_app: OpenApp) -> None:
    look = AssistantMessage("Let me look.", use("list_files").tool_calls)
    async with open_app(look, AssistantMessage(""), AssistantMessage("")) as user:
        await user.say("hi")

        await user.sees("Let me look.", "The model gave an empty answer")


async def test_escape_stops_the_agent(open_app: OpenApp) -> None:
    async with open_app(Hang("Once upon"), "Hello!") as user:
        await user.say("Tell me a story")
        await user.sees("Once upon")

        await user.press("escape")
        await user.sees("You stopped this.", "Ready")

        await user.say("hi")
        await user.sees("Hello!")


async def test_escape_does_nothing_when_nothing_is_running(open_app: OpenApp) -> None:
    async with open_app() as user:
        await user.press("escape")

        await user.does_not_see("You stopped this.")


async def test_message_sent_while_busy_is_kept_in_the_input(open_app: OpenApp) -> None:
    async with open_app(Hang("Once upon")) as user:
        await user.say("Tell me a story")
        await user.sees("Once upon")

        await user.say("Hurry up")

        await user.sees("Still working", "Hurry up")
        assert len(user.model.requests) == 1


async def test_message_can_have_several_lines(open_app: OpenApp) -> None:
    async with open_app("OK.") as user:
        await user.press(*"one", "ctrl+j", *"two", "enter")

        await user.sees("OK.")
        assert UserMessage("one\ntwo") in user.model.requests[0]


async def test_empty_message_is_not_sent(open_app: OpenApp) -> None:
    async with open_app() as user:
        await user.say("   ")

        assert user.model.requests == []


async def test_square_brackets_are_shown_and_not_treated_as_styling(open_app: OpenApp) -> None:
    async with open_app(ModelError("Bad [red]value[/red] in [0]")) as user:
        await user.say("Why [bold]this[/bold]?")

        await user.sees("Why [bold]this[/bold]?", "Bad [red]value[/red] in [0]")


async def test_control_characters_never_reach_the_terminal(open_app: OpenApp) -> None:
    async with open_app("Copied\x1b]52;c;ZXZpbA==\x07 it") as user:
        await user.say("hi")

        await user.sees(r"\x1b]52;c;")
