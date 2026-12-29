from tests.support.project import Project
from toprope.core.messages import ToolCall


async def test_unknown_tool_is_an_error_that_lists_the_real_ones(project: Project) -> None:
    result = await project.run("delete_everything")

    assert result.is_error
    assert result.text.startswith("There is no tool called delete_everything. The tools are: ")
    assert "read_file" in result.text


async def test_arguments_that_are_not_json_are_an_error(project: Project) -> None:
    result = await project.tools.prepare(ToolCall("1", "read_file", '{"path": "ma')).run()

    assert result.is_error
    assert "Invalid JSON" in result.text


async def test_missing_argument_is_named(project: Project) -> None:
    result = await project.run("read_file")

    assert result.is_error
    assert result.text == "Those arguments don't work for read_file. path: Field required."


async def test_unknown_argument_is_named(project: Project) -> None:
    result = await project.run("read_file", path="a.py", colour="red")

    assert result.is_error
    assert "colour" in result.text


async def test_every_tool_is_described_to_the_model(project: Project) -> None:
    described = {spec.name: spec for spec in project.tools.specs}

    assert described["read_file"].description == "Read a text file from the project."
    assert described["read_file"].parameters["required"] == ["path"]
