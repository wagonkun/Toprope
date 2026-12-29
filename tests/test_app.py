import pytest

from tests.support.project import Project
from tests.tui.conftest import User
from toprope import app
from toprope.settings import Settings


async def test_everything_is_connected(project: Project) -> None:
    # Nothing listens on port 9, so this goes all the way through to a real failed connection.
    settings = Settings(base_url="http://127.0.0.1:9/v1", model="some-model", context_window=9_000)
    toprope = app.build_app(project.root, settings)

    async with toprope.run_test(size=(90, 30)) as pilot:
        user = User(toprope, pilot)
        await user.sees("some-model")
        await user.say("hi")

        await user.sees("Can't reach the model server at http://127.0.0.1:9/v1. Is it running?")

    assert len(list((project.root / ".toprope/sessions").glob("*.jsonl"))) == 1


def test_wrong_setting_is_explained_instead_of_starting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOPROPE_CONTEXT_WINDOW", "lots")

    with pytest.raises(SystemExit) as stopped:
        app.main()

    assert "context_window" in str(stopped.value)
