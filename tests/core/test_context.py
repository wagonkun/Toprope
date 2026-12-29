"""Files here are 700 characters, about 200 tokens, in a context of 1,300 tokens."""

import pytest

from tests.core.conftest import AgentRun, StartAgent
from tests.support.project import Project
from tests.support.scripted_model import use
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
from toprope.core.model import ModelError, ModelReply

SMALL = Limits(context_window=1_300)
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
    run = start("word " * 1_000, ModelError("No room."), limits=SMALL)

    await run.say("Talk a lot")
    events = await run.say("More")

    assert events[-1] == AgentStopped(StopReason.MODEL_ERROR, "No room.")
    assert UserMessage("Talk a lot") in run.last_request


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
    run = start("Hello.", use("list_files"), "Still here.")
    await run.say("hi")

    events = [event async for event in run.agent.compact()]
    await run.say("Are you there?")

    assert events[-1] == AgentStopped(
        StopReason.MODEL_ERROR, "The model didn't write a summary. Nothing was changed."
    )
    assert UserMessage("hi") in run.last_request
