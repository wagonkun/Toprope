"""Fixtures for using the app in a simulated terminal."""

import html
import re
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import pytest
from textual import events
from textual.pilot import Pilot

from tests.support.project import Project
from tests.support.scripted_model import ScriptedModel, Step
from toprope.core.actions import Approver
from toprope.core.agent import Agent, Limits
from toprope.core.session_log import SessionLog
from toprope.tui.app import TopropeApp
from toprope.tui.approval import ApprovalScreen

SVG_TEXT = re.compile(r'<text [^>]*x="([\d.]+)" y="([\d.]+)"[^>]*>(.*?)</text>')
SVG_CHARACTER_WIDTH = 12.2


class User:
    """Someone sitting at the terminal."""

    def __init__(
        self, app: TopropeApp, pilot: Pilot[None], model: ScriptedModel | None = None
    ) -> None:
        self.app = app
        self.model = model or ScriptedModel()
        self._pilot = pilot

    @property
    def screen(self) -> str:
        """What is on the screen right now, as plain text."""
        rows: dict[float, str] = {}
        for x, y, text in SVG_TEXT.findall(self.app.export_screenshot()):
            column = round(float(x) / SVG_CHARACTER_WIDTH)
            rows[float(y)] = rows.get(float(y), "").ljust(column) + html.unescape(text)
        return "\n".join(rows[y].replace("\xa0", " ").rstrip() for y in sorted(rows))

    async def press(self, *keys: str) -> None:
        await self._pilot.press(*keys)
        await self._pilot.pause()

    async def say(self, text: str) -> None:
        """Paste a message and send it, which is much faster than typing it."""
        self.app.post_message(events.Paste(text))
        await self._pilot.pause()
        await self.press("enter")

    async def sees(self, *texts: str) -> None:
        """Wait until all of this is on the screen."""
        for _ in range(100):
            if all(text in self.screen for text in texts):
                return
            await self._pilot.pause(0.03)
        missing = [text for text in texts if text not in self.screen]
        pytest.fail(f"Never saw {missing}. The screen was:\n{self.screen}")

    async def does_not_see(self, text: str) -> None:
        await self._pilot.pause(0.05)
        assert text not in self.screen, self.screen


type OpenApp = Callable[..., AbstractAsyncContextManager[User]]


@pytest.fixture
def open_app(project: Project, monkeypatch: pytest.MonkeyPatch) -> OpenApp:
    """Open the app with a model that will give these replies."""
    monkeypatch.setattr(ApprovalScreen, "IGNORE_KEYS_FOR_SECONDS", 0)

    @asynccontextmanager
    async def open_with(
        *steps: Step, limits: Limits | None = None, size: tuple[int, int] = (90, 40)
    ) -> AsyncGenerator[User]:
        model = ScriptedModel(*steps)

        def build_agent(approve: Approver) -> Agent:
            return Agent(
                model=model,
                toolbox=project.tools,
                approve=approve,
                log=SessionLog.start(project.root),
                system_prompt="Be a good agent.",
                limits=limits or Limits(max_turns=25, context_window=16_384),
            )

        app = TopropeApp(build_agent)
        async with app.run_test(size=size, notifications=True) as pilot:
            yield User(app, pilot, model)

    return open_with
