"""The `run_command` tool."""

import asyncio
import os
import re
import signal
from asyncio.subprocess import DEVNULL, PIPE, STDOUT, Process
from contextlib import suppress
from typing import override
from uuid import uuid4

from pydantic import Field

from toprope.core.actions import CommandApproval, ToolResult
from toprope.core.state import state_folder
from toprope.tools.tool import Action, Tool, ToolArguments
from toprope.tools.workspace import ToolError, Workspace

MAX_TIMEOUT_SECONDS = 1_800
MAX_SAVED_BYTES = 5 * 1024 * 1024
CHUNK_BYTES = 16 * 1024
SUMMARY_LINES = 5

# Small models take silence to mean that the tests passed, but every test runner prints something.
PRINTED_NOTHING = "[The command printed nothing. If it was meant to run tests, none ran.]\n"

# Colours, window titles and other instructions to a terminal, then any leftover control character.
_TERMINAL_CODES = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|[\x00-\x08\x0b-\x1f\x7f-\x9f]"
)


class RunCommandArguments(ToolArguments):
    """Arguments for `run_command`."""

    command: str = Field(description="Command to run with bash in the project folder")
    timeout_seconds: int | None = Field(
        default=None,
        ge=1,
        le=MAX_TIMEOUT_SECONDS,
        description="Stop the command after this long. Only needed for slow commands.",
    )


class RunCommand(Tool[RunCommandArguments]):
    """Runs a shell command, with limits on its time and output."""

    name = "run_command"
    description = "Run a bash command in the project folder, for example to run the tests."
    arguments = RunCommandArguments

    def __init__(self, workspace: Workspace, max_chars: int, timeout_seconds: int) -> None:
        self._root = workspace.root
        self._max_chars = max_chars
        self._timeout_seconds = timeout_seconds

    @override
    def title(self, arguments: RunCommandArguments) -> str:
        return f"Run {arguments.command}"

    @override
    def plan(self, arguments: RunCommandArguments) -> Action:
        """Ask first, always: a command can do anything the container allows."""
        if not arguments.command.strip():
            raise ToolError("The command is empty.")
        timeout_seconds = arguments.timeout_seconds or self._timeout_seconds

        async def run() -> ToolResult:
            return await self._run(arguments.command, timeout_seconds)

        return Action(run, CommandApproval(arguments.command, timeout_seconds))

    async def _run(self, command: str, timeout_seconds: int) -> ToolResult:
        process = await asyncio.create_subprocess_exec(
            "bash",
            "-c",
            command,
            cwd=self._root,
            env=_environment(),
            stdin=DEVNULL,
            stdout=PIPE,
            stderr=STDOUT,
            start_new_session=True,  # its own process group, so we can stop its children too
        )
        output = _Output()
        reading = asyncio.create_task(output.collect(process))
        try:
            async with asyncio.timeout(timeout_seconds):
                exit_code = await process.wait()
            ending = f"[Exit code {exit_code}]"
        except TimeoutError:
            exit_code = None
            unit = "second" if timeout_seconds == 1 else "seconds"
            ending = f"[Stopped after {timeout_seconds} {unit} because it was still running.]"
        finally:
            # Also runs when the user presses Esc, and catches anything left in the background.
            _stop_group(process)
            await asyncio.wait({reading}, timeout=1)
            reading.cancel()
        printed = output.text()
        return ToolResult(
            (self._shorten(printed, output) or PRINTED_NOTHING) + ending,
            summary=_last_lines(printed) + ending,
            is_error=exit_code != 0,
        )

    def _shorten(self, printed: str, output: "_Output") -> str:
        if len(printed) <= self._max_chars:
            return printed
        file = state_folder(self._root, "output") / f"{uuid4().hex[:8]}.txt"
        file.write_text(printed, encoding="utf-8", newline="\n")
        half = self._max_chars // 2
        return (
            f"{printed[:half]}\n[The middle was left out. "
            f"The full output is in {file.relative_to(self._root).as_posix()}. "
            f"Use read_file to see it.]\n{output.ending(half)}"
        )


def _last_lines(printed: str) -> str:
    lines = printed.splitlines()
    hidden = len(lines) - SUMMARY_LINES
    if hidden <= 0:
        return printed
    return "\n".join([f"... {hidden} more lines", *lines[-SUMMARY_LINES:], ""])


class _Output:
    """Collects what a command prints, up to a limit, and always keeps the very end."""

    def __init__(self) -> None:
        self._kept = bytearray()
        self._latest = b""

    async def collect(self, process: Process) -> None:
        """Read until every process that could still write has gone."""
        while process.stdout and (chunk := await process.stdout.read(CHUNK_BYTES)):
            self._kept += chunk[: MAX_SAVED_BYTES - len(self._kept)]
            self._latest = (self._latest + chunk)[-CHUNK_BYTES:]

    def text(self) -> str:
        """Return everything that was kept, ending with a line break."""
        text = _clean(self._kept)
        return text if not text or text.endswith("\n") else f"{text}\n"

    def ending(self, chars: int) -> str:
        """Return the last part, even if there was too much to keep it all."""
        text = _clean(self._latest)[-chars:]
        return text if text.endswith("\n") else f"{text}\n"


def _clean(output: bytes | bytearray) -> str:
    return _TERMINAL_CODES.sub("", output.decode(errors="replace"))


def _environment() -> dict[str, str]:
    """Hide our own settings from commands, because one of them is your API key."""
    return {name: value for name, value in os.environ.items() if not name.startswith("TOPROPE_")}


def _stop_group(process: Process) -> None:
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
