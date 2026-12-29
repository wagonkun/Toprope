import asyncio
from itertools import pairwise

import pytest

from tests.core.conftest import AgentRun, StartAgent
from tests.support.project import Project
from tests.support.scripted_model import Hang, call, use
from toprope.core.actions import CommandApproval, EditApproval, ToolResult
from toprope.core.agent import Limits
from toprope.core.events import AgentStopped, StopReason, ToolFinished, ToolStarted
from toprope.core.messages import (
    AssistantMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from toprope.core.model import ModelError, ModelReply, ModelText, ModelThinking


async def test_answers_a_question(start: StartAgent) -> None:
    run = start(AssistantMessage("Hello!\nBye.", thinking="They greeted me."))

    events = await run.say("hi")

    assert events[:3] == [
        ModelThinking("They greeted me."),
        ModelText("Hello!\n"),
        ModelText("Bye."),
    ]
    assert events[-1] == AgentStopped(StopReason.DONE)
    assert run.last_request == [SystemMessage("Be a good agent."), UserMessage("hi")]


async def test_uses_a_tool_and_gives_the_result_to_the_model(
    start: StartAgent, project: Project
) -> None:
    project.write("main.py", "x = 1\n")
    read = call("read_file", path="main.py")
    run = start(AssistantMessage("", (read,)), "It sets x.")

    events = await run.say("What is in main.py?")

    assert ToolStarted("Read main.py") in events
    assert ToolFinished(ToolResult("x = 1\n", summary="1 line")) in events
    assert run.last_request[-2:] == [
        AssistantMessage("", (read,)),
        ToolMessage(read.id, "read_file", "x = 1\n"),
    ]
    assert events[-1] == AgentStopped(StopReason.DONE)


async def test_the_model_is_offered_every_tool(start: StartAgent) -> None:
    run = start("Hello!")

    await run.say("hi")

    assert run.model.tools_offered == [["read_file", "list_files", "edit_file", "run_command"]]


async def test_several_tools_in_one_reply_all_get_results(
    start: StartAgent, project: Project
) -> None:
    project.write("a.py", "a\n")
    project.write("b.py", "b\n")
    calls = (call("read_file", path="a.py"), call("read_file", path="b.py"))
    run = start(AssistantMessage("", calls), "Done.")

    await run.say("Read both")

    assert run.last_request[-2:] == [
        ToolMessage(calls[0].id, "read_file", "a\n"),
        ToolMessage(calls[1].id, "read_file", "b\n"),
    ]


async def test_reading_does_not_ask_for_approval(start: StartAgent) -> None:
    run = start(use("list_files"), "Empty.")

    await run.say("What is here?")

    assert run.asked == []


async def test_approved_edit_is_made(start: StartAgent, project: Project) -> None:
    project.write("main.py", "x = 1\n")
    run = start(use("edit_file", path="main.py", old_text="1", new_text="2"), "Done.")

    await run.say("Make x 2")

    assert run.asked == [EditApproval("main.py", "x = 1\n", "x = 2\n")]
    assert project.read("main.py") == "x = 2\n"


async def test_refused_edit_is_not_made_and_the_model_is_told(
    start: StartAgent, project: Project
) -> None:
    project.write("main.py", "x = 1\n")
    edit = use("edit_file", path="main.py", old_text="1", new_text="2")
    run = start(edit, "What would you like instead?", approve=False)

    events = await run.say("Make x 2")

    assert project.read("main.py") == "x = 1\n"
    answer = run.last_request[-1]
    assert isinstance(answer, ToolMessage)
    assert answer.text.startswith("The user said no")
    assert events[-1] == AgentStopped(StopReason.DONE)


async def test_refused_command_is_not_run(start: StartAgent, project: Project) -> None:
    run = start(use("run_command", command="touch made.txt"), "OK.", approve=False)

    await run.say("Make a file")

    assert run.asked == [CommandApproval("touch made.txt", timeout_seconds=120)]
    assert not (project.root / "made.txt").exists()


async def test_mistaken_call_goes_back_to_the_model_without_asking_the_user(
    start: StartAgent,
) -> None:
    run = start(use("edit_file", path="nope.py", old_text="a", new_text="b"), "Sorry.")

    events = await run.say("Edit it")

    assert run.asked == []
    answer = run.last_request[-1]
    assert isinstance(answer, ToolMessage)
    assert answer.text == "There is no file called nope.py."
    assert events[-1] == AgentStopped(StopReason.DONE)


async def test_stops_at_the_turn_limit(start: StartAgent) -> None:
    run = start(
        *[use("list_files") for _ in range(3)], limits=Limits(max_turns=3, context_window=16_384)
    )

    events = await run.say("Loop forever")

    assert events[-1] == AgentStopped(StopReason.TURN_LIMIT)
    assert len(run.model.requests) == 3


async def test_can_carry_on_after_the_turn_limit(start: StartAgent) -> None:
    run = start(use("list_files"), "Finished.", limits=Limits(max_turns=1, context_window=16_384))

    await run.say("Go")
    events = await run.say("Carry on")

    assert events[-1] == AgentStopped(StopReason.DONE)


async def test_reply_that_was_cut_off_is_reported_and_its_tools_are_not_run(
    start: StartAgent, project: Project
) -> None:
    reply = ModelReply(use("run_command", command="touch made.txt"), cut_off=True)
    run = start(reply)

    events = await run.say("Go")

    assert events[-1] == AgentStopped(StopReason.CUT_OFF)
    assert run.asked == []
    assert not (project.root / "made.txt").exists()


async def test_empty_reply_gets_one_nudge_to_finish(start: StartAgent) -> None:
    run = start(AssistantMessage("\n", thinking="All done."), "I fixed it.")

    events = await run.say("Fix it")

    assert ModelText("I fixed it.") in events
    assert events[-1] == AgentStopped(StopReason.DONE)
    nudge = run.last_request[-1]
    assert isinstance(nudge, UserMessage)
    assert nudge.text.startswith("Your last reply was empty.")
    assert_well_formed(run)


async def test_model_that_stays_silent_is_not_nudged_forever(start: StartAgent) -> None:
    run = start(AssistantMessage(""), AssistantMessage(""))

    events = await run.say("Fix it")

    assert events[-1] == AgentStopped(StopReason.NO_ANSWER)
    assert len(run.model.requests) == 2


async def test_tool_call_that_was_cut_off_is_not_sent_back_to_the_model(
    start: StartAgent,
) -> None:
    half = AssistantMessage("Let me", (ToolCall("1", "edit_file", '{"path": "a.py", "old'),))
    run = start(ModelReply(half, cut_off=True), "Done.")

    await run.say("Go")
    await run.say("Carry on")

    assert AssistantMessage("Let me") in run.last_request
    assert_well_formed(run)


async def test_switching_to_another_model(start: StartAgent) -> None:
    run = start()

    assert await run.agent.list_models() == ["scripted", "other"]
    await run.agent.use_model("other")

    assert run.agent.model_name == "other"
    assert run.records[-1]["kind"] == "model"
    assert run.records[-1]["name"] == "other"
    with pytest.raises(ModelError, match="no model called nope"):
        await run.agent.use_model("nope")
    assert run.agent.model_name == "other"


async def test_model_error_is_reported_and_the_next_request_works(start: StartAgent) -> None:
    run = start(ModelError("Can't reach the model server."), "Hello!")

    failed = await run.say("hi")
    events = await run.say("hi again")

    assert failed[-1] == AgentStopped(StopReason.MODEL_ERROR, "Can't reach the model server.")
    assert events[-1] == AgentStopped(StopReason.DONE)
    assert_well_formed(run)


async def test_remembers_the_conversation(start: StartAgent) -> None:
    run = start("Nice to meet you.", "Sam.")

    await run.say("I'm Sam")
    await run.say("Who am I?")

    assert run.last_request[1:] == [
        UserMessage("I'm Sam"),
        AssistantMessage("Nice to meet you."),
        UserMessage("Who am I?"),
    ]


async def test_clear_forgets_the_conversation(start: StartAgent) -> None:
    run = start("Nice to meet you.", "I don't know.")

    await run.say("I'm Sam")
    run.agent.clear()
    await run.say("Who am I?")

    assert run.last_request == [SystemMessage("Be a good agent."), UserMessage("Who am I?")]


async def test_stopping_during_a_tool_leaves_a_conversation_that_still_works(
    start: StartAgent, project: Project
) -> None:
    calls = (call("run_command", command="touch started; sleep 30"), call("list_files"))
    run = start(AssistantMessage("", calls), "Carrying on.")

    task = asyncio.create_task(run.say("Go"))
    async with asyncio.timeout(5):
        while not (project.root / "started").exists():
            await asyncio.sleep(0.01)
    await stop(task)
    await run.say("Never mind")

    assert_well_formed(run)
    assert [m.call_id for m in run.last_request if isinstance(m, ToolMessage)] == [
        calls[0].id,
        calls[1].id,
    ]


async def test_stopping_during_a_reply_leaves_a_conversation_that_still_works(
    start: StartAgent,
) -> None:
    run = start(Hang("Well, "), "Hello!")

    task = asyncio.create_task(run.say("hi"))
    await asyncio.sleep(0.05)
    await stop(task)
    await run.say("hi again")

    assert_well_formed(run)


async def stop(task: asyncio.Task[object]) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def assert_well_formed(run: AgentRun) -> None:
    """Check two rules many models insist on: every call is answered, and speakers take turns."""
    messages = run.last_request
    asked = [c.id for m in messages if isinstance(m, AssistantMessage) for c in m.tool_calls]
    answered = [m.call_id for m in messages if isinstance(m, ToolMessage)]
    assert asked == answered
    for before, after in pairwise(messages):
        assert not (isinstance(before, UserMessage) and isinstance(after, UserMessage))
        assert not (isinstance(before, ToolMessage) and isinstance(after, UserMessage))
