"""What people see for each tool call. The model gets the full text instead."""

import pytest

from tests.support.project import Project
from toprope.core.messages import ToolCall


@pytest.mark.parametrize(
    ("tool", "arguments", "title"),
    [
        ("read_file", {"path": "a.py"}, "Read a.py"),
        ("read_file", {"path": "a.py", "start_line": 40}, "Read a.py from line 40"),
        ("list_files", {}, "List ."),
        ("edit_file", {"path": "a.py", "old_text": "x", "new_text": "y"}, "Edit a.py"),
        ("edit_file", {"path": "new.py", "old_text": "", "new_text": "y"}, "Create new.py"),
        ("run_command", {"command": "ls"}, "Run ls"),
        ("fly", {"to": "moon"}, 'fly {"to": "moon"}'),
        ("read_file", {"file": "a.py"}, 'read_file {"file": "a.py"}'),
    ],
)
def test_title_says_what_a_call_does(
    project: Project, tool: str, arguments: dict[str, object], title: str
) -> None:
    assert project.prepare(tool, **arguments).title == title


def test_call_with_broken_json_still_has_a_title(project: Project) -> None:
    assert project.tools.prepare(ToolCall("1", "read_file", '{"pa')).title == 'read_file {"pa'


async def test_reading_is_summed_up_in_lines(project: Project) -> None:
    project.write("one.txt", "a\n")
    project.write("long.txt", "12345678\n" * 2_000)
    project.write("empty.txt", "")

    assert (await project.run("read_file", path="one.txt")).summary == "1 line"
    assert (await project.run("read_file", path="long.txt")).summary == "Lines 1 to 888 of 2000"
    assert (await project.run("read_file", path="empty.txt")).summary == "Empty file"


async def test_listing_is_summed_up_in_entries(project: Project) -> None:
    assert (await project.run("list_files")).summary == "Empty folder"
    project.write("a.txt", "")
    assert (await project.run("list_files")).summary == "1 entry"
    for number in range(400):
        project.write(f"{number}.txt", "")
    assert (await project.run("list_files")).summary == "The first 300 entries"


async def test_command_is_summed_up_by_its_last_lines(project: Project) -> None:
    result = await project.run("run_command", command="seq 1 20")

    assert result.summary == "... 15 more lines\n16\n17\n18\n19\n20\n[Exit code 0]"


async def test_errors_are_shown_as_they_are(project: Project) -> None:
    result = await project.run("read_file", path="no.py")

    assert result.summary == result.text == "There is no file called no.py."
