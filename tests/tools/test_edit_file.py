import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.support.project import Project
from toprope.core.actions import EditApproval


async def test_replaces_text_that_appears_once(project: Project) -> None:
    project.write("main.py", "a = 1\nb = 2\n")

    result = await project.run("edit_file", path="main.py", old_text="a = 1", new_text="a = 9")

    assert not result.is_error
    assert result.text == "Edited main.py."
    assert project.read("main.py") == "a = 9\nb = 2\n"


async def test_approval_shows_before_and_after_and_changes_nothing_yet(project: Project) -> None:
    project.write("main.py", "a = 1\nb = 2\n")

    prepared = project.prepare("edit_file", path="main.py", old_text="a = 1", new_text="a = 9")

    assert prepared.approval == EditApproval("main.py", "a = 1\nb = 2\n", "a = 9\nb = 2\n")
    assert project.read("main.py") == "a = 1\nb = 2\n"


async def test_approval_names_the_real_file_and_not_the_path_the_model_wrote(
    project: Project,
) -> None:
    project.write("settings.py", "a = 1\n")
    (project.root / "harmless.txt").symlink_to(project.root / "settings.py")

    prepared = project.prepare("edit_file", path="harmless.txt", old_text="1", new_text="2")

    assert isinstance(prepared.approval, EditApproval)
    assert prepared.approval.path == "settings.py"


async def test_text_that_appears_twice_is_refused(project: Project) -> None:
    project.write("main.py", "a = 1\na = 1\n")

    prepared = project.prepare("edit_file", path="main.py", old_text="a = 1", new_text="a = 2")
    result = await prepared.run()

    assert prepared.approval is None
    assert result.is_error
    assert result.text == (
        "old_text appears 2 times in main.py. Include more of the lines around it so that it "
        "matches only one place."
    )
    assert project.read("main.py") == "a = 1\na = 1\n"


async def test_overlapping_matches_count_as_more_than_one(project: Project) -> None:
    project.write("main.txt", "aaa")

    result = await project.run("edit_file", path="main.txt", old_text="aa", new_text="b")

    assert result.is_error
    assert project.read("main.txt") == "aaa"


async def test_text_that_is_not_there_is_refused(project: Project) -> None:
    project.write("main.py", "a = 1\n")

    result = await project.run("edit_file", path="main.py", old_text="z = 1", new_text="z = 2")

    assert result.is_error
    assert result.text == (
        "old_text was not found in main.py. Read the file again and copy the text exactly, "
        "including spaces."
    )


async def test_edit_that_changes_nothing_is_refused(project: Project) -> None:
    project.write("main.py", "a = 1\n")

    result = await project.run("edit_file", path="main.py", old_text="a = 1", new_text="a = 1")

    assert result.is_error
    assert result.text == "old_text and new_text are the same, so there is nothing to change."


async def test_empty_old_text_creates_a_file_and_its_folders(project: Project) -> None:
    prepared = project.prepare("edit_file", path="src/new.py", old_text="", new_text="x = 1\n")
    result = await prepared.run()

    assert prepared.approval == EditApproval("src/new.py", "", "x = 1\n", is_new=True)
    assert result.text == "Created src/new.py."
    assert project.read("src/new.py") == "x = 1\n"


async def test_empty_file_can_be_filled(project: Project) -> None:
    project.write("package/__init__.py", "")

    result = await project.run(
        "edit_file", path="package/__init__.py", old_text="", new_text="x = 1\n"
    )

    assert not result.is_error
    assert project.read("package/__init__.py") == "x = 1\n"


async def test_creating_over_an_existing_file_is_refused(project: Project) -> None:
    project.write("main.py", "important\n")

    result = await project.run("edit_file", path="main.py", old_text="", new_text="x")

    assert result.is_error
    assert result.text == "main.py already exists. To change it, give the old_text to replace."
    assert project.read("main.py") == "important\n"


async def test_windows_line_endings_survive_an_edit(project: Project) -> None:
    project.write("dos.py", "a = 1\r\nb = 2\r\nc = 3\r\n")

    result = await project.run(
        "edit_file", path="dos.py", old_text="a = 1\nb = 2", new_text="a = 1\nb = 5\nx = 0"
    )

    assert not result.is_error
    assert project.read("dos.py") == "a = 1\r\nb = 5\r\nx = 0\r\nc = 3\r\n"


async def test_mixed_line_endings_outside_the_edit_are_left_alone(project: Project) -> None:
    project.write("mixed.py", "a = 1\r\nb = 2\nc = 3\r\nd = 4\n")

    result = await project.run(
        "edit_file", path="mixed.py", old_text="b = 2\nc = 3", new_text="b = 9"
    )

    assert not result.is_error
    assert project.read("mixed.py") == "a = 1\r\nb = 9\r\nd = 4\n"


async def test_windows_line_endings_from_the_model_are_not_doubled(project: Project) -> None:
    project.write("dos.py", "a = 1\r\nb = 2\r\n")

    await project.run(
        "edit_file", path="dos.py", old_text="a = 1\r\n", new_text="a = 1\r\nx = 0\r\n"
    )

    assert project.read("dos.py") == "a = 1\r\nx = 0\r\nb = 2\r\n"


@given(
    before=st.text(alphabet="ab\n", max_size=12),
    after=st.text(alphabet="ab\n", max_size=12),
    old=st.text(alphabet="xy\n", max_size=6).map(lambda text: f"x{text}y"),
    new=st.text(alphabet="z\n", max_size=6),
    endings=st.lists(st.sampled_from(["\n", "\r\n"]), min_size=30, max_size=30),
)
async def test_an_edit_never_changes_anything_around_it(
    shared_project: Project, before: str, after: str, old: str, new: str, endings: list[str]
) -> None:
    def with_endings(text: str, endings: list[str]) -> str:
        return re.sub("\n", lambda _: endings.pop(), text)

    start, middle, end = (with_endings(text, endings) for text in (before, old, after))
    shared_project.write("file.txt", start + middle + end)

    result = await shared_project.run("edit_file", path="file.txt", old_text=old, new_text=new)

    changed = shared_project.read("file.txt")
    assert not result.is_error
    assert changed.startswith(start)
    assert changed.endswith(end)
    assert changed[len(start) : len(changed) - len(end)].replace("\r\n", "\n") == new


async def test_file_that_changed_after_approval_is_not_overwritten(project: Project) -> None:
    project.write("main.py", "a = 1\n")
    prepared = project.prepare("edit_file", path="main.py", old_text="a = 1", new_text="a = 2")

    project.write("main.py", "a = 1\nnew work = True\n")
    result = await prepared.run()

    assert result.is_error
    assert result.text == "main.py changed while waiting for approval. Read it again first."
    assert project.read("main.py") == "a = 1\nnew work = True\n"


async def test_new_file_that_appeared_after_approval_is_not_overwritten(project: Project) -> None:
    prepared = project.prepare("edit_file", path="new.py", old_text="", new_text="x = 1\n")

    project.write("new.py", "someone else's\n")
    result = await prepared.run()

    assert result.is_error
    assert project.read("new.py") == "someone else's\n"


@pytest.mark.parametrize(
    "path",
    [
        ".git/hooks/pre-commit",
        ".GIT/hooks/pre-commit",  # the same folder as .git on Windows and macOS
        "vendor/library/.git/config",
        ".toprope/sessions/x.jsonl",
    ],
)
async def test_protected_folders_can_not_be_edited(project: Project, path: str) -> None:
    result = await project.run("edit_file", path=path, old_text="", new_text="echo hi")

    assert result.is_error
    assert "can't be edited" in result.text
    assert not (project.root / path).exists()


async def test_path_that_is_far_too_long_is_an_error(project: Project) -> None:
    # Models sometimes put the contents of the file where the path should be.
    result = await project.run("edit_file", path="x" * 300, old_text="", new_text="x")

    assert result.is_error
    assert result.text == "The system refused: File name too long."


async def test_file_we_may_not_read_is_an_error(project: Project) -> None:
    project.write("private.txt", "a").chmod(0o000)

    result = await project.run("edit_file", path="private.txt", old_text="a", new_text="b")

    assert result.is_error
    assert result.text == "The system refused: Permission denied."


async def test_folder_that_can_not_be_created_is_an_error(project: Project) -> None:
    project.write("notes", "a file, not a folder")

    result = await project.run("edit_file", path="notes/new.txt", old_text="", new_text="x")

    assert result.is_error
