from tests.support.project import Project


async def test_lists_files_and_folders_from_the_top_down(project: Project) -> None:
    project.write("src/app/main.py", "")
    project.write("src/util.py", "")
    project.write("README.md", "")

    result = await project.run("list_files")

    assert result.text.splitlines() == [
        "README.md",
        "src/",
        "src/app/",
        "src/util.py",
        "src/app/main.py",
    ]


async def test_lists_one_folder(project: Project) -> None:
    project.write("src/util.py", "")
    project.write("README.md", "")

    result = await project.run("list_files", path="src")

    assert result.text == "src/util.py"


async def test_folders_that_are_only_noise_are_named_but_not_opened(project: Project) -> None:
    for folder in (".git", ".venv", "node_modules", "__pycache__"):
        project.write(f"{folder}/inside.txt", "")
    project.write("main.py", "")

    result = await project.run("list_files")

    assert "inside.txt" not in result.text
    assert "main.py" in result.text
    assert "node_modules/ (not listed)" in result.text


async def test_our_own_folder_is_not_mentioned(project: Project) -> None:
    project.write(".toprope/sessions/log.jsonl", "")

    result = await project.run("list_files")

    assert result.text == "[The folder is empty.]"


async def test_big_projects_are_cut_and_say_so(project: Project) -> None:
    for number in range(350):
        project.write(f"file{number:03}.txt", "")

    result = await project.run("list_files")

    assert len(result.text.splitlines()) < 310
    assert result.text.endswith("[Showed the first 300. List a folder to see more of it.]")


async def test_long_names_are_cut_to_fit_as_well(project: Project) -> None:
    for number in range(200):
        project.write(f"{'long' * 20}{number:03}.txt", "")

    result = await project.run("list_files")

    assert len(result.text) < 8_100
    assert result.text.endswith("List a folder to see more of it.]")


async def test_folder_we_may_not_open_does_not_hide_the_rest(project: Project) -> None:
    locked = project.root / "locked"
    locked.mkdir(mode=0o000)
    project.write("main.py", "")

    result = await project.run("list_files")

    assert result.text.splitlines() == ["locked/", "main.py", "locked/ (can't be opened)"]


async def test_links_to_folders_are_not_followed(project: Project) -> None:
    outside = project.root.parent / "outside"
    outside.mkdir()
    (outside / "secret.txt").touch()
    (project.root / "link").symlink_to(outside)

    result = await project.run("list_files")

    assert "secret.txt" not in result.text


async def test_empty_folder_is_described(project: Project) -> None:
    result = await project.run("list_files")

    assert result.text == "[The folder is empty.]"


async def test_missing_folder_is_an_error(project: Project) -> None:
    result = await project.run("list_files", path="nope")

    assert result.is_error
    assert result.text == "There is no folder called nope."


async def test_file_instead_of_folder_is_an_error(project: Project) -> None:
    project.write("main.py", "")

    result = await project.run("list_files", path="main.py")

    assert result.is_error
    assert result.text == "main.py is a file. Use read_file to see what is in it."


async def test_listing_needs_no_approval(project: Project) -> None:
    assert project.prepare("list_files").approval is None
    assert project.prepare("read_file", path="main.py").approval is None
