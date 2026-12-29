"""Keeps a complete record of each session, one JSON object per line."""

import json
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Self
from uuid import uuid4

from toprope.core.messages import (
    AssistantMessage,
    Message,
    SystemMessage,
    ToolMessage,
    UserMessage,
)
from toprope.core.state import state_folder


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SessionLog:
    """Adds to one file in `.toprope/sessions` and never changes what is already there."""

    def __init__(self, project: Path, name: str, now: Callable[[], datetime] = _utc_now) -> None:
        self._project = project
        self._name = name
        self._now = now

    @classmethod
    def start(cls, project: Path) -> Self:
        """Begin a new log, named after the time."""
        return cls(project, f"{_utc_now():%Y-%m-%d_%H-%M-%S}_{uuid4().hex[:4]}.jsonl")

    def message(self, message: Message, *, automatic: bool) -> None:
        """Record a message in full, even if it is cleared from the context later.

        `automatic` marks the ones that Toprope wrote, not the user or the model.
        """
        self.write("message", role=_role(message), automatic=automatic, **asdict(message))

    def write(self, kind: str, **details: object) -> None:
        """Record anything else that happened."""
        record = {"time": self._now().isoformat(), "kind": kind, **details}
        # Looked up every time, because a command such as `git clean` can delete the folder.
        path = state_folder(self._project, "sessions") / self._name
        with path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(record) + "\n")


def _role(message: Message) -> str:
    match message:
        case SystemMessage():
            return "system"
        case UserMessage():
            return "user"
        case AssistantMessage():
            return "assistant"
        case ToolMessage():
            return "tool"
