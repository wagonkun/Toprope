from tests.core.conftest import StartAgent
from tests.support.project import Project
from tests.support.scripted_model import call, use
from toprope.core.agent import Limits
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

    others = [record for record in run.records if record["kind"] != "message"]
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
        limits=Limits(context_window=1_300),
    )

    await run.say("Read it")

    results = [record["text"] for record in run.records if record.get("role") == "tool"]
    assert results == ["b" * 700] * 6
    assert "cleared" in [record["kind"] for record in run.records]


def test_logs_are_kept_in_the_project_but_out_of_git(project: Project) -> None:
    SessionLog.start(project.root).write("hello")
    SessionLog.start(project.root).write("hello")

    assert len(list((project.root / ".toprope/sessions").glob("*.jsonl"))) == 2
    assert project.read(".toprope/.gitignore") == "*\n"
