import asyncio
import re
import time

import pytest

from tests.support.project import Project
from toprope.core.actions import CommandApproval


async def test_returns_what_the_command_printed(project: Project) -> None:
    result = await project.run("run_command", command="echo out; echo err >&2")

    assert result.text == "out\nerr\n[Exit code 0]"
    assert not result.is_error


async def test_silent_command_says_that_it_printed_nothing(project: Project) -> None:
    result = await project.run("run_command", command="true")

    assert (
        result.text
        == "[The command printed nothing. If it was meant to run tests, none ran.]\n[Exit code 0]"
    )


async def test_failing_command_is_an_error_with_its_exit_code(project: Project) -> None:
    result = await project.run("run_command", command="echo broken; exit 3")

    assert result.text == "broken\n[Exit code 3]"
    assert result.is_error


async def test_runs_in_the_project_folder(project: Project) -> None:
    project.write("main.py", "")

    result = await project.run("run_command", command="ls")

    assert result.text.startswith("main.py\n")


async def test_asks_for_approval_and_runs_nothing_before_it(project: Project) -> None:
    prepared = project.prepare("run_command", command="touch made.txt")

    assert prepared.approval == CommandApproval("touch made.txt", timeout_seconds=120)
    assert not (project.root / "made.txt").exists()


async def test_approval_shows_a_time_limit_the_model_chose(project: Project) -> None:
    prepared = project.prepare("run_command", command="make", timeout_seconds=1_800)

    assert prepared.approval == CommandApproval("make", timeout_seconds=1_800)


async def test_empty_command_is_refused(project: Project) -> None:
    prepared = project.prepare("run_command", command="  ")

    assert prepared.approval is None
    assert (await prepared.run()).is_error


async def test_command_that_hangs_is_stopped(project: Project) -> None:
    started = time.monotonic()

    result = await project.run("run_command", command="echo before; sleep 60", timeout_seconds=1)

    assert time.monotonic() - started < 5
    assert result.is_error
    assert result.text == "before\n[Stopped after 1 second because it was still running.]"


async def test_child_processes_are_stopped_too(project: Project) -> None:
    await project.run(
        "run_command", command="(sleep 2; touch survived.txt) & sleep 60", timeout_seconds=1
    )
    await asyncio.sleep(1.5)

    assert not (project.root / "survived.txt").exists()


async def test_background_process_does_not_hold_up_the_result(project: Project) -> None:
    started = time.monotonic()

    result = await project.run("run_command", command="sleep 60 & echo done")

    assert time.monotonic() - started < 5
    assert result.text == "done\n[Exit code 0]"


async def test_process_that_leaves_our_group_does_not_hold_up_the_result(
    project: Project,
) -> None:
    started = time.monotonic()

    result = await project.run("run_command", command="setsid sleep 4 & echo done")

    assert time.monotonic() - started < 3
    assert result.text == "done\n[Exit code 0]"


async def test_cancelling_stops_the_command(project: Project) -> None:
    prepared = project.prepare("run_command", command="touch started; sleep 1; touch survived")
    task = asyncio.ensure_future(prepared.run())
    while not (project.root / "started").exists():
        await asyncio.sleep(0.01)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(1.2)

    assert not (project.root / "survived").exists()


async def test_command_waiting_for_input_gets_none(project: Project) -> None:
    result = await project.run("run_command", command="cat; echo finished", timeout_seconds=5)

    assert result.text == "finished\n[Exit code 0]"


async def test_long_output_keeps_both_ends_and_saves_the_rest(project: Project) -> None:
    result = await project.run("run_command", command="seq 1 20000")

    assert len(result.text) < 8_500
    assert result.text.startswith("1\n2\n")
    assert "\n20000\n" in result.text
    saved = re.search(r"The full output is in (\S+)\. ", result.text)
    assert saved
    assert project.read(saved[1]) == "".join(f"{n}\n" for n in range(1, 20_001))


async def test_saved_output_can_be_read_in_parts(project: Project) -> None:
    result = await project.run("run_command", command="seq 1 20000")
    saved = re.search(r"The full output is in (\S+)\. ", result.text)
    assert saved

    part = await project.run("read_file", path=saved[1], start_line=10_000)

    assert part.text.startswith("10000\n10001\n")


async def test_endless_output_does_not_fill_memory_or_disk(project: Project) -> None:
    result = await project.run("run_command", command="yes", timeout_seconds=1)

    saved = list((project.root / ".toprope").rglob("*.txt"))
    assert len(result.text) < 8_500
    assert sum(file.stat().st_size for file in saved) <= 5 * 1024 * 1024


async def test_saved_output_stays_out_of_git(project: Project) -> None:
    await project.run("run_command", command="seq 1 20000")

    assert project.read(".toprope/.gitignore") == "*\n"


async def test_colour_codes_and_control_characters_are_removed(project: Project) -> None:
    result = await project.run(
        "run_command", command=r"printf '\033[31mred\033[0m \033]0;title\007ok\r\n\001'"
    )

    assert result.text == "red ok\n[Exit code 0]"


async def test_output_that_is_not_text_does_not_crash(project: Project) -> None:
    result = await project.run("run_command", command=r"printf '\377\376ok\n'")

    assert "ok" in result.text


async def test_command_can_not_see_our_settings_or_api_key(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TOPROPE_API_KEY", "sk-secret")
    monkeypatch.setenv("OTHER_SETTING", "visible")

    result = await project.run("run_command", command="env")

    assert "sk-secret" not in result.text
    assert "OTHER_SETTING=visible" in result.text


async def test_timeout_has_an_upper_limit(project: Project) -> None:
    result = await project.run("run_command", command="echo hi", timeout_seconds=100_000)

    assert result.is_error
    assert "timeout_seconds" in result.text
