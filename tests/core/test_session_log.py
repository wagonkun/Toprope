from tests.core.conftest import StartAgent
from tests.support.project import Project
from tests.support.scripted_model import call, use
from toprope.core.agent import Limits
from toprope.core.events import AgentStopped, StopReason
from toprope.core.messages import AssistantMessage
from toprope.core.session_log import SessionLog


async def test_everything_said_is_recorded_in_order(start: StartAgent, project: Project) -> None:
    project.write("main.py", "x = 1\n")
    read = call("read_file", path="main.py")
    run = start(AssistantMessage("", (read,), thinking="Let me look."), "It sets x.")

    await run.say("What is in main.py?")

    messages = [record for record in run.records if record["kind"] == "message"]
    assert [message["role"] for message in messages] == [
        "system",
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    assert messages[1]["text"] == "What is in main.py?"
    assert messages[2]["thinking"] == "Let me look."
    assert messages[2]["tool_calls"] == [
        {"id": read.id, "name": "read_file", "arguments": '{"path": "main.py"}'}
    ]
    assert messages[3]["text"] == "x = 1\n"
    assert messages[0]["time"] == "2026-12-30T00:00:00+00:00"


async def test_decisions_and_endings_are_recorded(start: StartAgent) -> None:
    edit = call("edit_file", path="a.py", old_text="", new_text="x")
    run = start(AssistantMessage("", (edit,)), "OK.", approve=False)

    await run.say("Make a.py")

    others = [r for r in run.records if r["kind"] not in {"message", "model"}]
    assert [(r["kind"], r.get("approved"), r.get("reason")) for r in others] == [
        ("approval", False, None),
        ("stopped", None, "done"),
    ]
    assert others[0]["call_id"] == edit.id


async def test_results_cleared_from_the_context_stay_in_the_log(
    start: StartAgent, project: Project
) -> None:
    project.write("big.txt", "b" * 700)
    run = start(
        *[use("read_file", path="big.txt") for _ in range(6)],
        "Done.",
        limits=Limits(max_turns=25, context_window=1_300),
    )

    await run.say("Read it")

    results = [record["text"] for record in run.records if record.get("role") == "tool"]
    assert results == ["b" * 700] * 6
    assert "cleared" in [record["kind"] for record in run.records]


async def test_log_starts_with_the_model_in_use(start: StartAgent) -> None:
    run = start()

    assert run.records[0]["kind"] == "model"
    assert run.records[0]["name"] == "scripted"


async def test_messages_that_nobody_typed_are_marked(start: StartAgent) -> None:
    run = start(AssistantMessage(""), "Here I am.")

    await run.say("hi")

    typed = {r["text"]: r["automatic"] for r in run.records if r.get("role") == "user"}
    assert typed.pop("hi") is False
    assert list(typed.values()) == [True]


async def test_work_goes_on_when_the_log_folder_is_deleted(
    start: StartAgent, project: Project
) -> None:
    run = start(use("run_command", command="rm -rf .toprope"), "Cleaned up.")

    events = await run.say("Clean up")

    assert events[-1] == AgentStopped(StopReason.DONE)
    assert run.records[-1]["kind"] == "stopped"
    assert project.read(".toprope/.gitignore") == "*\n"


def test_logs_are_kept_in_the_project_but_out_of_git(project: Project) -> None:
    SessionLog.start(project.root).write("hello")
    SessionLog.start(project.root).write("hello")

    assert len(list((project.root / ".toprope/sessions").glob("*.jsonl"))) == 2
    assert project.read(".toprope/.gitignore") == "*\n"
