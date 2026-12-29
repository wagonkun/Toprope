"""Runs the `docker` command."""

import os
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


class DockerMissingError(Exception):
    """There is no `docker` command on this computer."""


@dataclass(frozen=True, slots=True)
class CommandResult:
    """How a Docker command went, and what it printed."""

    ok: bool
    output: str
    error: str


class Docker(Protocol):
    """The two ways the launcher uses Docker."""

    def capture(self, *arguments: str) -> CommandResult:
        """Run a command and return what it printed."""
        ...

    def interact(self, *arguments: str, environment: Mapping[str, str]) -> int:
        """Run a command that takes over the terminal, and return its exit code.

        `environment` is added to the environment of the `docker` command itself.
        """
        ...


class DockerCommand:
    """The real Docker."""

    def capture(self, *arguments: str) -> CommandResult:
        """Run a command and return what it printed."""
        try:
            done = subprocess.run(  # noqa: S603
                ["docker", *arguments],  # noqa: S607
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except FileNotFoundError as error:
            raise DockerMissingError from error
        return CommandResult(done.returncode == 0, done.stdout.strip(), done.stderr.strip())

    def interact(self, *arguments: str, environment: Mapping[str, str]) -> int:
        """Run a command that takes over the terminal, and return its exit code."""
        return subprocess.run(  # noqa: S603
            ["docker", *arguments],  # noqa: S607
            env={**os.environ, **environment},
            check=False,
        ).returncode
