"""The question you are asked before the agent changes a file or runs a command."""

import time
from enum import Enum, auto
from typing import ClassVar, override

from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical, VerticalScroll
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Static

from toprope.core.actions import ApprovalRequest, CommandApproval, EditApproval
from toprope.tui.text import diff, visible

STYLES = {"-": "$text-error on $error 15%", "+": "$text-success on $success 15%", " ": "dim"}


class Decision(Enum):
    """Your answer."""

    YES = auto()
    NO = auto()
    STOP = auto()


class ApprovalScreen(ModalScreen[Decision]):
    """Shows exactly what would happen, and returns your answer."""

    # You may be typing your next message when this appears, and a stray "y" must not count.
    IGNORE_KEYS_FOR_SECONDS: ClassVar[float] = 0.5

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("y", "answer('YES')"),
        Binding("n", "answer('NO')"),
        Binding("escape", "answer('STOP')"),
        Binding("up", "scroll('up')"),
        Binding("down", "scroll('down')"),
        Binding("pageup", "scroll('page_up')"),
        Binding("pagedown", "scroll('page_down')"),
        Binding("home", "scroll('home')"),
        Binding("end", "scroll('end')"),
    ]

    def __init__(self, request: ApprovalRequest) -> None:
        super().__init__()
        self._request = request
        self._shown_at = time.monotonic()

    @override
    def compose(self) -> ComposeResult:
        question, details = _describe(self._request)
        with Vertical(id="approval"):
            yield Static(question, id="question")
            with VerticalScroll(id="details", can_focus=False):
                yield Static(details)
            yield Static(
                Content.from_markup("[b]Y[/b] Yes   [b]N[/b] No   [b]Esc[/b] No, and stop")
            )

    def action_answer(self, name: str) -> None:
        """Close with your answer, unless you can't have read the question yet."""
        if time.monotonic() - self._shown_at >= self.IGNORE_KEYS_FOR_SECONDS:
            self.dismiss(Decision[name])

    def action_scroll(self, where: str) -> None:
        """Move through a long change."""
        details = self.query_one("#details", VerticalScroll)
        moves = {
            "up": details.scroll_up,
            "down": details.scroll_down,
            "page_up": details.scroll_page_up,
            "page_down": details.scroll_page_down,
            "home": details.scroll_home,
            "end": details.scroll_end,
        }
        moves[where](animate=False)


def _describe(request: ApprovalRequest) -> tuple[Content, Content]:
    match request:
        case CommandApproval(command, timeout_seconds):
            limit = f"\n\nStops after {timeout_seconds} s if it is still running."
            return (
                Content.styled("Run this command?", "bold"),
                Content.assemble(visible(command), (limit, "dim")),
            )
        case EditApproval(path, before, after, is_new):
            verb = "Create" if is_new else "Edit"
            question = Content.styled(f"{verb} {visible(path)}?", "bold")
            lines = diff(before, after)
            width = len(str(max((line.number for line in lines), default=0)))
            return question, Content("\n").join(
                Content.styled(
                    f"{line.number:>{width}} {line.sign} {visible(line.text)}", STYLES[line.sign]
                )
                for line in lines
            )
