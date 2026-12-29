"""Files here are 700 characters, about 200 tokens, in a context of 1,300 tokens."""

import pytest

from tests.core.conftest import AgentRun, StartAgent
from tests.support.project import Project
from tests.support.scripted_model import call, use
from toprope.core.agent import Limits
from toprope.core.events import (
    AgentStopped,
    ContextUsed,
    ConversationSummarised,
    OldResultsCleared,
    StopReason,
    SummaryStarted,
)
from toprope.core.messages import AssistantMessage, SystemMessage, ToolMessage, UserMessage
from toprope.core.model import ContextTooLongError, ModelError, ModelReply

SMALL = Limits(max_turns=25, context_window=1_300)
CLEARED = "[Cleared to save space. Use read_file again if you still need it.]"


@pytest.fixture(autouse=True)
def files(project: Project) -> None:
    for number in range(9):
        project.write(f"{number}.txt", f"{number}" * 700)


def reads(count: int) -> list[AssistantMessage]:
    return [use("read_file", path=f"{number}.txt") for number in range(count)]


def results(run: AgentRun, request: int) -> list[str]:
    return [m.text[:66] for m in run.model.requests[request] if isinstance(m, ToolMessage)]


async def test_old_results_are_cleared_in_one_batch_when_the_context_is_nearly_full(
    start: StartAgent,
) -> None:
    run = start(*reads(6), "Done.", limits=SMALL)

    events = await run.say("Read them")

    whole = [f"{number}" * 66 for number in range(6)]
    assert results(run, 4) == whole[:4]
    assert results(run, 5) == [CLEARED, CLEARED, *whole[2:5]]
    assert results(run, 6) == [CLEARED, CLEARED, *whole[2:6]]
    assert events.count(OldResultsCleared(2)) == 1
    assert SummaryStarted() not in events
    assert events[-1] == AgentStopped(StopReason.DONE)


async def test_conversation_is_summarised_when_clearing_is_not_enough(start: StartAgent) -> None:
    talk = "word " * 1_000
    run = start(talk, "I greeted you and talked a lot.", "Hello again.", limits=SMALL)

    await run.say("Talk a lot")
    events = await run.say("Now say hello")

    assert ConversationSummarised("I greeted you and talked a lot.") in events
    system, summary = run.last_request
    assert system == SystemMessage("Be a good agent.")
    assert isinstance(summary, UserMessage)
    assert "I greeted you and talked a lot." in summary.text
    assert "Now say hello" in summary.text
    assert events[-1] == AgentStopped(StopReason.DONE)


async def test_token_count_from_the_server_is_trusted_over_our_guess(start: StartAgent) -> None:
    nearly_full = ModelReply(use("list_files"), prompt_tokens=1_400)
    run = start(nearly_full, "A summary.", "Done.", limits=SMALL)

    events = await run.say("Hi")

    assert SummaryStarted() in events


async def test_huge_request_is_not_summarised_over_and_over(start: StartAgent) -> None:
    run = start("A long question!", limits=SMALL)

    events = await run.say("why " * 2_000)

    assert SummaryStarted() not in events
    assert len(run.model.requests) == 1


async def test_how_full_the_context_is_gets_reported(start: StartAgent) -> None:
    run = start(ModelReply(AssistantMessage("Hi."), prompt_tokens=300), limits=SMALL)

    events = await run.say("hi")

    used = [event for event in events if isinstance(event, ContextUsed)][-1]
    assert used.window == 1_300
    assert 300 < used.tokens < 310


async def test_failed_summary_stops_the_agent_and_keeps_the_conversation(
    start: StartAgent,
) -> None:
    run = start("word " * 800, ModelError("No room."), "A summary.", "Hi.", limits=SMALL)

    await run.say("Talk a lot")
    events = await run.say("More")
    await run.say("Try again")

    assert events[-1] == AgentStopped(StopReason.MODEL_ERROR, "No room.")
    assert UserMessage("Talk a lot") in run.model.requests[2]


async def test_compact_summarises_on_request(start: StartAgent) -> None:
    run = start("Nice to meet you, Sam.", "The user is called Sam.", "Sam.")
    await run.say("I'm Sam")

    events = [event async for event in run.agent.compact()]
    await run.say("Who am I?")

    assert events[0] == SummaryStarted()
    assert ConversationSummarised("The user is called Sam.") in events
    assert events[-1] == AgentStopped(StopReason.DONE)
    _, summary, answer, question = run.last_request
    assert isinstance(summary, UserMessage)
    assert "The user is called Sam." in summary.text
    assert isinstance(answer, AssistantMessage)
    assert question == UserMessage("Who am I?")


async def test_compact_has_nothing_to_do_in_a_new_conversation(start: StartAgent) -> None:
    run = start()

    events = [event async for event in run.agent.compact()]

    assert events == [AgentStopped(StopReason.DONE)]


async def test_compact_that_gives_no_summary_keeps_the_conversation(start: StartAgent) -> None:
    run = start("Hello.", use("list_files"), use("list_files"), "Still here.")
    await run.say("hi")

    events = [event async for event in run.agent.compact()]
    await run.say("Are you there?")

    assert events[-1] == AgentStopped(
        StopReason.MODEL_ERROR, "The model didn't write a summary. The conversation was kept."
    )
    assert UserMessage("hi") in run.last_request


async def test_summary_is_asked_for_without_tools_if_the_model_uses_one_instead(
    start: StartAgent,
) -> None:
    run = start("Hello.", use("list_files"), "We said hello.")
    await run.say("hi")

    events = [event async for event in run.agent.compact()]

    assert ConversationSummarised("We said hello.") in events
    assert run.model.tools_offered[-1] == []


async def test_summary_that_was_cut_off_does_not_replace_the_conversation(
    start: StartAgent,
) -> None:
    cut_off = ModelReply(AssistantMessage("The user asked me to"), cut_off=True)
    run = start("Hello.", cut_off, "Still here.")
    await run.say("hi")

    events = [event async for event in run.agent.compact()]
    await run.say("Are you there?")

    assert events[-1] == AgentStopped(
        StopReason.MODEL_ERROR,
        "There was no room to finish the summary. The conversation was kept.",
    )
    assert UserMessage("hi") in run.last_request


async def test_many_results_at_once_are_cleared_until_a_summary_fits(start: StartAgent) -> None:
    calls = tuple(call("read_file", path=f"{number}.txt") for number in range(8))
    limits = Limits(max_turns=25, context_window=1_000)
    run = start(AssistantMessage("", calls), "I read them all.", "Done.", limits=limits)

    events = await run.say("Read them")

    assert ConversationSummarised("I read them all.") in events
    summary_request = sum(len(message.text) for message in run.model.requests[1])
    assert summary_request / 3.5 < 700
    assert events[-1] == AgentStopped(StopReason.DONE)


async def test_long_request_leaves_the_model_able_to_see_results(start: StartAgent) -> None:
    # The request alone fills about 850 of 1,300 tokens, so a summary could free very little.
    run = start(*reads(1), "It is all zeroes.", limits=SMALL)

    events = await run.say("why " * 740)

    assert SummaryStarted() not in events
    assert results(run, 1) == ["0" * 66]


async def test_real_size_of_the_context_is_learned_from_the_server(start: StartAgent) -> None:
    # The settings say 16,384 tokens, but the model was loaded with only 1,300.
    too_long = ContextTooLongError("Too long.", window=1_300)
    run = start(*reads(6), too_long, "Done.")

    events = await run.say("Read them")

    assert OldResultsCleared(3) in events
    used = [event for event in events if isinstance(event, ContextUsed)][-1]
    assert used.window == 1_300
    assert events[-1] == AgentStopped(StopReason.DONE)


async def test_size_the_model_was_loaded_with_wins_over_a_bigger_setting(
    start: StartAgent,
) -> None:
    # LM Studio silently drops messages that don't fit, so there is no error to learn from.
    run = start(*reads(6), "Done.")
    run.model.window = 1_300

    events = await run.say("Read them")

    assert OldResultsCleared(2) in events
    assert {event.window for event in events if isinstance(event, ContextUsed)} == {1_300}


async def test_smaller_setting_wins_over_the_size_the_model_was_loaded_with(
    start: StartAgent,
) -> None:
    run = start("Hi.", limits=SMALL)
    run.model.window = 16_384

    events = await run.say("hi")

    assert {event.window for event in events if isinstance(event, ContextUsed)} == {1_300}


async def test_size_from_an_error_never_goes_above_the_setting(start: StartAgent) -> None:
    run = start(ContextTooLongError("Too long.", window=16_384), "Hi.", limits=SMALL)

    events = await run.say("hi")

    assert {event.window for event in events if isinstance(event, ContextUsed)} == {1_300}


async def test_compact_checks_the_size_the_model_was_loaded_with(start: StartAgent) -> None:
    run = start("Hello.", "We said hello.")
    await run.say("hi")
    run.model.window = 1_300

    events = [event async for event in run.agent.compact()]

    assert {event.window for event in events if isinstance(event, ContextUsed)} == {1_300}


async def test_conversation_that_stays_too_long_is_an_error_and_not_a_loop(
    start: StartAgent,
) -> None:
    too_long = ContextTooLongError("Too long.", window=None)
    run = start(too_long, too_long)

    events = await run.say("hi")

    assert events[-1] == AgentStopped(StopReason.MODEL_ERROR, "Too long.")


async def test_summary_that_was_too_long_to_ask_for_is_tried_again_with_less(
    start: StartAgent,
) -> None:
    calls = tuple(call("read_file", path=f"{number}.txt") for number in range(3))
    too_long = ContextTooLongError("Too long.", window=1_000)
    run = start(AssistantMessage("", calls), "Read.", too_long, "I read three files.")
    await run.say("Read them")

    events = [event async for event in run.agent.compact()]

    assert ConversationSummarised("I read three files.") in events
    before, after = (sum(len(m.text) for m in request) for request in run.model.requests[2:])
    assert after < before


async def test_switching_models_forgets_the_size_that_was_learned(start: StartAgent) -> None:
    run = start(ContextTooLongError("Too long.", window=1_300), "Hi.", "Hello.")
    await run.say("hi")

    await run.agent.use_model("other")
    events = await run.say("hi")

    used = [event for event in events if isinstance(event, ContextUsed)][-1]
    assert used.window == 16_384
