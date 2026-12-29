"""The scrolling conversation: turns the agent's events into something to read."""

from textual.containers import VerticalScroll

from toprope.core.events import (
    AgentStopped,
    ConversationSummarised,
    Event,
    OldResultsCleared,
    StopReason,
    ToolFinished,
    ToolStarted,
)
from toprope.core.model import ModelText, ModelThinking
from toprope.tui.widgets import Answer, Note, Said, Thinking, ToolLine

TURN_LIMIT = 'Stopped at the turn limit. Say "carry on" to keep going.'
CUT_OFF = "The reply was cut off because it ran out of room. Try /compact, then ask again."
EMPTY = "The model gave an empty answer. Try asking in a different way."


class ConversationView(VerticalScroll, can_focus=False):
    """Everything said and done, newest at the bottom."""

    def __init__(self) -> None:
        super().__init__()
        self._writing: Answer | Thinking | None = None
        self._tool: ToolLine | None = None
        self._needs_answer = False

    def on_mount(self) -> None:
        """Keep the newest part in view, until you scroll up."""
        self.anchor()

    async def say(self, text: str) -> None:
        """Show what you typed."""
        self._needs_answer = True
        await self.mount(Said(text))

    async def note(self, text: str, *, is_error: bool = False) -> None:
        """Show a message from Toprope itself."""
        await self._finish_writing()
        await self.mount(Note(text, is_error=is_error))

    async def start_again(self) -> None:
        """Remove everything."""
        await self.remove_children()

    async def show(self, event: Event) -> None:
        """Show one thing the agent reported. Some events only matter to the status line."""
        match event:
            case ModelThinking(text):
                await self._think(text)
            case ModelText(text):
                await self._answer(text)
            case ToolStarted(call):
                await self._finish_writing()
                self._tool = ToolLine(call)
                await self.mount(self._tool)
            case ToolFinished(_, result) if self._tool:
                self._tool.finish(result)
            case OldResultsCleared(count):
                await self.note(f"Cleared {count} old tool results to make room.")
            case ConversationSummarised(summary):
                await self.note(f"Summary of the conversation, to carry on from:\n\n{summary}")
            case AgentStopped(reason, detail):
                await self._finish_writing()
                await self._explain_stop(reason, detail)
            case _:
                pass

    async def _think(self, text: str) -> None:
        if not isinstance(self._writing, Thinking):
            await self._finish_writing()
            self._writing = Thinking()
            await self.mount(self._writing)
        self._writing.add(text)

    async def _answer(self, text: str) -> None:
        if not isinstance(self._writing, Answer):
            # Models often send empty lines before asking for a tool.
            if not text.strip():
                return
            await self._finish_writing()
            self._writing = Answer()
            await self.mount(self._writing)
            self._needs_answer = False
        await self._writing.add(text)

    async def _finish_writing(self) -> None:
        if self._writing is not None:
            await self._writing.finish()
            self._writing = None

    async def _explain_stop(self, reason: StopReason, detail: str) -> None:
        match reason:
            case StopReason.MODEL_ERROR:
                await self.note(detail, is_error=True)
            case StopReason.TURN_LIMIT:
                await self.note(TURN_LIMIT)
            case StopReason.CUT_OFF:
                await self.note(CUT_OFF)
            case StopReason.DONE if self._needs_answer:
                await self.note(EMPTY)
            case StopReason.DONE:
                pass
