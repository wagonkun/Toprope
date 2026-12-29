"""The things about your computer that change how the container is started."""

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

WINDOWS_FOLDERS = ("SYSTEMROOT", "PROGRAMFILES", "PROGRAMFILES(X86)")


@dataclass(frozen=True, slots=True)
class Computer:
    """What the launcher needs to know about the computer it runs on.

    `user` is only set on Linux. Docker Desktop, on Windows and macOS, makes new files belong
    to you by itself. `terminal` holds the variables that tell a program which colours it can
    use, because Docker doesn't pass them on.
    """

    home: Path
    system_folders: tuple[Path, ...] = ()
    ignores_case: bool = False
    user: str | None = None
    terminal: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def current(cls) -> Self:
        """Describe this computer."""
        return cls.describe(sys.platform, Path.home(), os.environ)

    @classmethod
    def describe(cls, platform: str, home: Path, environment: Mapping[str, str]) -> Self:
        """Describe a computer from its platform name and environment variables."""
        terminal = {"TERM": environment.get("TERM", "xterm-256color")}
        if "COLORTERM" in environment:
            terminal["COLORTERM"] = environment["COLORTERM"]
        elif "WT_SESSION" in environment:
            # Windows Terminal shows every colour, but doesn't say so in the usual way.
            terminal["COLORTERM"] = "truecolor"
        return cls(
            home=home,
            system_folders=tuple(
                Path(environment[name]) for name in WINDOWS_FOLDERS if name in environment
            ),
            ignores_case=platform == "win32",
            user=f"{os.getuid()}:{os.getgid()}" if platform == "linux" else None,
            terminal=terminal,
        )
