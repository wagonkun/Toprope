import asyncio

import pytest

from tests.support.project import Project
from tests.support.scripted_model import use
from tests.tui.conftest import OpenApp
from toprope.tui.approval import ApprovalScreen

REAL_DELAY = ApprovalScreen.IGNORE_KEYS_FOR_SECONDS


async def test_edit_shows_before_and_after_and_y_makes_it(
    open_app: OpenApp, project: Project
) -> None:
    project.write("main.py", "a = 1\nb = 2\nc = 3\n")
    edit = use("edit_file", path="main.py", old_text="b = 2", new_text="b = 5")
    async with open_app(edit, "Changed.") as user:
        await user.say("Make b 5")
        await user.sees("Edit main.py?", "2 - b = 2", "2 + b = 5", "1   a = 1", "Waiting for you")
        assert project.read("main.py") == "a = 1\nb = 2\nc = 3\n"

        await user.press("y")

        await user.sees("Edited main.py.", "Changed.")
        assert project.read("main.py") == "a = 1\nb = 5\nc = 3\n"


async def test_n_refuses_an_edit(open_app: OpenApp, project: Project) -> None:
    project.write("main.py", "a = 1\n")
    edit = use("edit_file", path="main.py", old_text="1", new_text="2")
    async with open_app(edit, "What would you like?") as user:
        await user.say("Edit it")
        await user.sees("Edit main.py?")

        await user.press("n")

        await user.sees("You said no.", "What would you like?")
        assert project.read("main.py") == "a = 1\n"


async def test_new_file_is_shown_as_a_new_file(open_app: OpenApp) -> None:
    create = use("edit_file", path="new.py", old_text="", new_text="x = 1\ny = 2\n")
    async with open_app(create, "Done.") as user:
        await user.say("Create it")

        await user.sees("Create new.py?", "1 + x = 1", "2 + y = 2")


async def test_line_break_removed_from_the_end_is_shown(
    open_app: OpenApp, project: Project
) -> None:
    project.write("main.py", "a = 1\n")
    edit = use("edit_file", path="main.py", old_text="1\n", new_text="1")
    async with open_app(edit) as user:
        await user.say("Edit it")

        await user.sees("1 - a = 1", "1 + a = 1 [no line break at the end]")


async def test_command_is_shown_in_full_and_y_runs_it(open_app: OpenApp) -> None:
    command = use("run_command", command="echo one\necho two")
    async with open_app(command, "Done.") as user:
        await user.say("Run it")
        await user.sees("Run this command?", "echo one", "echo two", "Stops after 120 s")

        await user.press("y")

        await user.sees("[Exit code 0]", "Done.")


async def test_escape_refuses_and_stops_the_agent(open_app: OpenApp, project: Project) -> None:
    async with open_app(use("run_command", command="touch made.txt")) as user:
        await user.say("Run it")
        await user.sees("Run this command?")

        await user.press("escape")

        await user.sees("You stopped this.", "Ready")
        assert not (project.root / "made.txt").exists()
        assert len(user.model.requests) == 1


async def test_other_keys_do_not_answer(open_app: OpenApp, project: Project) -> None:
    async with open_app(use("run_command", command="touch made.txt")) as user:
        await user.say("Run it")
        await user.sees("Run this command?")

        await user.press("enter", "space", "x")

        await user.sees("Run this command?")
        assert not (project.root / "made.txt").exists()


async def test_key_typed_just_as_the_question_appears_does_not_answer_it(
    open_app: OpenApp, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The other tests turn this delay off, so this one puts the real one back.
    monkeypatch.setattr(ApprovalScreen, "IGNORE_KEYS_FOR_SECONDS", REAL_DELAY)
    async with open_app(use("run_command", command="touch made.txt"), "Done.") as user:
        await user.say("Run it")
        while not isinstance(user.app.screen, ApprovalScreen):
            await asyncio.sleep(0)
        await user.press("y")
        await user.sees("Run this command?")
        assert not (project.root / "made.txt").exists()

        await asyncio.sleep(REAL_DELAY)
        await user.press("y")

        await user.sees("Done.")
        assert (project.root / "made.txt").exists()


async def test_hidden_characters_in_a_command_are_made_visible(open_app: OpenApp) -> None:
    sneaky = "echo safe \u202e# \x1b[8mrm -rf .\x1b[0m"
    async with open_app(use("run_command", command=sneaky)) as user:
        await user.say("Run it")

        await user.sees(r"echo safe \u202e# \x1b[8mrm -rf .\x1b[0m")


async def test_long_edit_can_be_scrolled_without_losing_the_question(open_app: OpenApp) -> None:
    text = "".join(f"line {number}\n" for number in range(200))
    create = use("edit_file", path="long.txt", old_text="", new_text=text)
    async with open_app(create, size=(80, 24)) as user:
        await user.say("Create it")
        await user.sees("Create long.txt?", "line 0", "Yes")

        await user.press("end")

        await user.sees("Create long.txt?", "line 199", "Yes")
