import pytest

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

    assert prepared.approval == EditApproval("src/new.py", "", "x = 1\n")
    assert result.text == "Created src/new.py."
    assert project.read("src/new.py") == "x = 1\n"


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


async def test_mixed_line_endings_are_left_alone(project: Project) -> None:
    project.write("mixed.py", "a = 1\r\nb = 2\nc = 3\n")

    await project.run("edit_file", path="mixed.py", old_text="c = 3", new_text="c = 4")

    assert project.read("mixed.py") == "a = 1\r\nb = 2\nc = 4\n"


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


async def test_folder_that_can_not_be_created_is_an_error(project: Project) -> None:
    project.write("notes", "a file, not a folder")

    result = await project.run("edit_file", path="notes/new.txt", old_text="", new_text="x")

    assert result.is_error
