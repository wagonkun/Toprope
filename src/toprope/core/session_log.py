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
    """Adds to one file and never changes what is already there."""

    def __init__(self, file: Path, now: Callable[[], datetime] = _utc_now) -> None:
        self._file = file
        self._now = now

    @classmethod
    def start(cls, project: Path) -> Self:
        """Begin a new log inside the project's `.toprope` folder."""
        name = f"{_utc_now():%Y-%m-%d_%H-%M-%S}_{uuid4().hex[:4]}.jsonl"
        return cls(state_folder(project, "sessions") / name)

    def message(self, message: Message) -> None:
        """Record a message in full, even if it is cleared from the context later."""
        self.write("message", role=_role(message), **asdict(message))

    def write(self, kind: str, **details: object) -> None:
        """Record anything else that happened."""
        record = {"time": self._now().isoformat(), "kind": kind, **details}
        with self._file.open("a", encoding="utf-8", newline="\n") as file:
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
