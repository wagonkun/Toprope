"""The Toprope app: one conversation, an input box and a status line."""

import asyncio
import re
from collections.abc import AsyncGenerator, Callable, Coroutine
from contextlib import aclosing
from typing import ClassVar, override

from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.worker import Worker

from toprope.core.actions import ApprovalRequest, Approver
from toprope.core.agent import Agent
from toprope.core.events import Event
from toprope.core.model import ModelError
from toprope.tui.approval import ApprovalScreen, Decision
from toprope.tui.conversation import ConversationView
from toprope.tui.widgets import PromptInput, StatusLine

WELCOME = """\
Toprope can read this project by itself. It asks before it edits a file or runs a command.
Type /help to see what else you can do."""

HELP = """\
/model      list the models, or switch with /model name
/compact    summarise the conversation to make room
/clear      start a new conversation
/help       show this

Enter       send
Ctrl+J      start a new line
Esc         stop the agent
Ctrl+Q      quit"""

COMMAND = re.compile(r"/([a-z]+)(?:\s+(\S+))?")


class TopropeApp(App[None]):
    """Shows what the agent does and passes on what you type."""

    TITLE = "Toprope"
    CSS_PATH = "app.tcss"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "stop")]

    def __init__(self, build_agent: Callable[[Approver], Agent]) -> None:
        super().__init__()
        self._agent = build_agent(self._ask_approval)
        self._work: Worker[None] | None = None
        self._conversation = ConversationView()
        self._input = PromptInput(
            placeholder="What should we work on?", highlight_cursor_line=False
        )
        self._status = StatusLine()

    @override
    def compose(self) -> ComposeResult:
        yield self._conversation
        yield self._input
        yield self._status

    async def on_mount(self) -> None:
        """Get ready for the first message."""
        self._status.set_model(self._agent.model.name)
        self._status.set_ready()
        self._input.focus()
        await self._conversation.note(WELCOME)

    @on(PromptInput.Submitted)
    async def _submit(self, event: PromptInput.Submitted) -> None:
        if self._is_busy:
            self.notify("Still working. Press Esc to stop it first.", severity="warning")
            return
        self._input.clear()
        if command := COMMAND.fullmatch(event.text):
            await self._run_command(command[1], command[2])
        else:
            await self._conversation.say(event.text)
            self._start(self._follow(self._agent.run(event.text)))

    async def _run_command(self, name: str, argument: str | None) -> None:
        match name:
            case "help":
                await self._conversation.note(HELP)
            case "model":
                self._start(self._switch_model(argument) if argument else self._list_models())
            case "clear":
                self._agent.clear()
                await self._conversation.start_again()
                await self._conversation.note("Started a new conversation.")
            case "compact" if self._agent.is_new:
                await self._conversation.note("There is nothing to summarise yet.")
            case "compact":
                self._start(self._follow(self._agent.compact()))
            case _:
                await self._conversation.note(
                    f"There is no command called /{name}. Type /help to see them.", is_error=True
                )

    @property
    def _is_busy(self) -> bool:
        return self._work is not None and not self._work.is_finished

    def _start(self, work: Coroutine[None, None, None]) -> None:
        """Work in the background, so the screen keeps responding and Esc can stop it."""
        self._status.set_busy("Waiting for the model")
        self._work = self.run_worker(self._until_done(work))

    async def _until_done(self, work: Coroutine[None, None, None]) -> None:
        try:
            await work
        except ModelError as error:
            await self._conversation.note(str(error), is_error=True)
        finally:
            self._status.set_ready()

    async def _follow(self, events: AsyncGenerator[Event]) -> None:
        async with aclosing(events):
            async for event in events:
                self._status.show(event)
                await self._conversation.show(event)

    async def _ask_approval(self, request: ApprovalRequest) -> bool:
        self._status.set_busy("Waiting for you")
        decision = await self.push_screen_wait(ApprovalScreen(request))
        self._status.set_busy("Working")
        if decision is Decision.STOP:
            await self.action_stop()
            await asyncio.sleep(0)  # The work being stopped is this one, and it ends here.
        return decision is Decision.YES

    async def action_stop(self) -> None:
        """Stop whatever the agent is doing."""
        if self._work is not None and self._is_busy:
            await self._conversation.note("You stopped this.")
            self._work.cancel()

    async def _list_models(self) -> None:
        names = await self._agent.model.list_names()
        in_use = self._agent.model.name
        lines = [f"  {name} (in use)" if name == in_use else f"  {name}" for name in names]
        await self._conversation.note("\n".join(["Models on the server:", *lines]))

    async def _switch_model(self, name: str) -> None:
        if name not in await self._agent.model.list_names():
            await self._conversation.note(
                f"The server has no model called {name}. Type /model to list them.", is_error=True
            )
            return
        self._agent.model.name = name
        self._status.set_model(name)
        await self._conversation.note(f"Now using {name}.")
