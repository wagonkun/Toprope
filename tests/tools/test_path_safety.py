from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.support.project import Project

OUTSIDE = "is outside the project folder"


@pytest.mark.parametrize(
    "path",
    ["../secret.txt", "src/../../secret.txt", "/etc/passwd", "~/../../etc/passwd", ".."],
)
@pytest.mark.parametrize("tool", ["read_file", "list_files", "edit_file"])
async def test_paths_outside_the_project_are_refused(
    project: Project, tool: str, path: str
) -> None:
    (project.root.parent / "secret.txt").write_text("secret")
    text = {"old_text": "secret", "new_text": "gone"} if tool == "edit_file" else {}

    result = await project.run(tool, path=path, **text)

    assert result.is_error
    assert OUTSIDE in result.text
    assert (project.root.parent / "secret.txt").read_text() == "secret"


async def test_link_that_leads_outside_is_refused(project: Project) -> None:
    secret = project.root.parent / "secret.txt"
    secret.write_text("secret")
    (project.root / "link.txt").symlink_to(secret)

    result = await project.run("read_file", path="link.txt")

    assert result.is_error
    assert OUTSIDE in result.text


async def test_absolute_path_inside_the_project_works(project: Project) -> None:
    file = project.write("main.py", "x = 1\n")

    result = await project.run("read_file", path=str(file))

    assert result.text == "x = 1\n"


async def test_path_with_a_null_character_is_refused(project: Project) -> None:
    result = await project.run("read_file", path="main.py\0.txt")

    assert result.is_error


@pytest.fixture(scope="module")
def shared_project(tmp_path_factory: pytest.TempPathFactory) -> Project:
    root = tmp_path_factory.mktemp("outside") / "project"
    root.mkdir()
    return Project(root)


@settings(suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(
    parts=st.lists(
        st.sampled_from(["..", ".", "/", "a", "~", "secret.txt", "project", "\\", " ", "..\\"]),
        max_size=8,
    )
)
async def test_no_mix_of_path_parts_reads_a_file_outside(
    shared_project: Project, parts: list[str]
) -> None:
    outside: Path = shared_project.root.parent / "secret.txt"
    outside.write_text("top secret")

    result = await shared_project.run("read_file", path="/".join(parts))

    assert "top secret" not in result.text
