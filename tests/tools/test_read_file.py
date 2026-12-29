from tests.support.project import Project


async def test_reads_a_file(project: Project) -> None:
    project.write("src/main.py", "print('hi')\n")

    result = await project.run("read_file", path="src/main.py")

    assert result.text == "print('hi')\n"
    assert not result.is_error


async def test_long_file_is_shown_in_parts_that_join_up(project: Project) -> None:
    project.write("long.txt", "".join(f"line {n}\n" for n in range(1, 2001)))

    first = await project.run("read_file", path="long.txt")
    shown, note = first.text.rsplit("\n[", 1)
    last_shown = int(shown.splitlines()[-1].removeprefix("line "))
    second = await project.run("read_file", path="long.txt", start_line=last_shown + 1)

    assert len(first.text) < 8_500
    assert note == (
        f"Showed lines 1 to {last_shown} of 2000. Use start_line={last_shown + 1} to read on.]"
    )
    assert second.text.startswith(f"line {last_shown + 1}\n")


async def test_one_enormous_line_is_cut(project: Project) -> None:
    project.write("bundle.min.js", "x" * 100_000)

    result = await project.run("read_file", path="bundle.min.js")

    assert len(result.text) < 8_500
    assert "Line 1 was too long and was cut" in result.text


async def test_windows_line_endings_are_shown_as_plain_ones(project: Project) -> None:
    project.write("dos.txt", "one\r\ntwo\r\n")

    result = await project.run("read_file", path="dos.txt")

    assert result.text == "one\ntwo\n"


async def test_empty_file_is_described(project: Project) -> None:
    project.write("empty.txt", "")

    result = await project.run("read_file", path="empty.txt")

    assert result.text == "[The file is empty.]"


async def test_start_line_past_the_end_is_an_error(project: Project) -> None:
    project.write("short.txt", "one\n")

    result = await project.run("read_file", path="short.txt", start_line=5)

    assert result.is_error
    assert result.text == "short.txt has only 1 line."


async def test_missing_file_is_an_error(project: Project) -> None:
    result = await project.run("read_file", path="nope.py")

    assert result.is_error
    assert result.text == "There is no file called nope.py."


async def test_folder_is_an_error(project: Project) -> None:
    project.write("src/main.py", "")

    result = await project.run("read_file", path="src")

    assert result.is_error
    assert result.text == "src is a folder. Use list_files to see what is in it."


async def test_binary_file_is_an_error(project: Project) -> None:
    (project.root / "logo.png").write_bytes(b"\x89PNG\x00\xff")

    result = await project.run("read_file", path="logo.png")

    assert result.is_error
    assert result.text == "logo.png is not a text file."


async def test_huge_file_is_an_error(project: Project) -> None:
    with (project.root / "data.csv").open("wb") as file:
        file.truncate(11 * 1024 * 1024)

    result = await project.run("read_file", path="data.csv")

    assert result.is_error
    assert result.text == "data.csv is bigger than 10 MB, which is too big to read."
