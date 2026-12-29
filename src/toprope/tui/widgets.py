"""The pieces the conversation is made of."""

import time
from typing import ClassVar

from textual.binding import Binding, BindingType
from textual.content import Content
from textual.message import Message
from textual.widgets import Markdown, Static, TextArea
from textual.widgets.markdown import MarkdownStream

from toprope.core.actions import ToolResult
from toprope.core.events import ContextUsed, Event, SummaryStarted, ToolFinished, ToolStarted
from toprope.core.model import ModelText, ModelThinking
from toprope.tui.text import visible

MAX_THOUGHT_CHARS = 240


class PromptInput(TextArea):
    """Where you type. Enter sends, and Ctrl+J starts a new line."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "submit", priority=True),
        Binding("ctrl+j,shift+enter", "new_line", priority=True),
    ]

    class Submitted(Message):
        """You pressed Enter. The text stays until someone calls `clear`."""

        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    def action_submit(self) -> None:
        """Send what has been typed."""
        if text := self.text.strip():
            self.post_message(self.Submitted(text))

    def action_new_line(self) -> None:
        """Add a line without sending."""
        self.insert("\n")


class Said(Static):
    """Something you typed."""

    def __init__(self, text: str) -> None:
        super().__init__(Content(visible(text)))


class Note(Static):
    """Something Toprope itself wants to tell you."""

    def __init__(self, text: str, *, is_error: bool = False) -> None:
        super().__init__(Content(visible(text)), classes="error" if is_error else "")


class Thinking(Static):
    """What the model is thinking, folded away once it is done."""

    def __init__(self) -> None:
        super().__init__()
        self._text = ""
        self._started = time.monotonic()

    def add(self, text: str) -> None:
        """Show the newest thoughts."""
        self._text += text
        self.update(Content(visible(self._text[-MAX_THOUGHT_CHARS:].strip())))

    async def finish(self) -> None:
        """Replace the thoughts with how long they took."""
        seconds = round(time.monotonic() - self._started)
        self.update(f"Thought for {seconds} s")


class Answer(Markdown):
    """The model's answer, formatted while it arrives."""

    def __init__(self) -> None:
        super().__init__(open_links=False)
        self._stream: MarkdownStream | None = None

    async def add(self, text: str) -> None:
        """Show the next piece."""
        if self._stream is None:
            self._stream = Markdown.get_stream(self)
        await self._stream.write(visible(text))

    async def finish(self) -> None:
        """Wait until everything has been drawn."""
        if self._stream is not None:
            await self._stream.stop()


class ToolLine(Static):
    """One thing the agent did, and briefly what came of it."""

    def __init__(self, title: str) -> None:
        self._title = visible(title)
        super().__init__(Content.assemble(("● ", "$text-warning"), self._title))

    def finish(self, result: ToolResult) -> None:
        """Add the result underneath."""
        colour = "$text-error" if result.is_error else "$text-success"
        summary = visible(result.summary.rstrip()).replace("\n", "\n    ")
        self.update(
            Content.assemble(("● ", colour), self._title, (f"\n  └ {summary}", "$text-muted"))
        )


class StatusLine(Static):
    """The model, how full the context is and what is happening now."""

    def __init__(self) -> None:
        super().__init__()
        self._model = ""
        self._usage = ""
        self._state = ""
        self._since: float | None = None

    def on_mount(self) -> None:
        """Keep the seconds counting while something is happening."""
        self.set_interval(1, self._draw)

    def set_model(self, name: str) -> None:
        """Show which model is in use."""
        self._model = visible(name)
        self._draw()

    def forget_context(self) -> None:
        """Stop showing how full the context is, because it's empty."""
        self._usage = ""
        self._draw()

    def show(self, event: Event) -> None:
        """Update to match what the agent reported."""
        match event:
            case ContextUsed(tokens, window):
                self._usage = f"{tokens:,} / {window:,} tokens ({tokens / window:.0%})"
            case ModelThinking():
                self.set_busy("Thinking")
            case ModelText():
                self.set_busy("Writing")
            case ToolStarted():
                self.set_busy("Working")
            case ToolFinished():
                self.set_busy("Waiting for the model")
            case SummaryStarted():
                self.set_busy("Summarising")
            case _:
                pass
        self._draw()

    def set_busy(self, state: str) -> None:
        """Show what is happening, and count the seconds since work began."""
        self._state = state
        self._since = self._since or time.monotonic()
        self._draw()

    def set_ready(self) -> None:
        """Show that it is your turn."""
        self._state = "Ready"
        self._since = None
        self._draw()

    def _draw(self) -> None:
        state = self._state
        if self._since is not None:
            state += f"  {round(time.monotonic() - self._since)} s  Esc to stop"
        parts = [part for part in (self._model, self._usage, state) if part]
        self.update(Content("  ·  ".join(parts)))
