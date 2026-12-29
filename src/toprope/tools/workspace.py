"""The one place that decides which files the agent may touch."""

from pathlib import Path

from toprope.core.state import STATE_FOLDER

MAX_FILE_BYTES = 10 * 1024 * 1024

# Git runs the hooks in .git on your PC, outside the container, so an edit there could escape
# the sandbox. .toprope holds the session logs.
PROTECTED_FOLDERS = frozenset({".git", STATE_FOLDER})


class ToolError(Exception):
    """Something went wrong that the model should be told about."""


class Workspace:
    """A project folder that paths can't lead out of."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def resolve(self, path: str) -> Path:
        """Turn a path from the model into a real one inside the project, or refuse it."""
        try:
            # resolve() follows links and "..", so what we check is where the path really leads.
            real = (self.root / path).resolve()
        except (OSError, ValueError) as error:
            raise ToolError(f"{path!r} is not a valid path.") from error
        if not real.is_relative_to(self.root):
            raise ToolError(f"{path} is outside the project folder, so it can't be used.")
        return real

    def resolve_for_writing(self, path: str) -> Path:
        """Do the same as `resolve`, and also refuse folders that must not be edited."""
        real = self.resolve(path)
        for part in real.relative_to(self.root).parts:
            # On a shared Windows or macOS folder, .GIT opens .git, so capitals can't matter.
            if part.casefold() in PROTECTED_FOLDERS:
                raise ToolError(f"Files in {part} can't be edited.")
        return real

    def read_text(self, path: str) -> str:
        """Read a text file, keeping its line endings exactly as they are."""
        file = self.resolve(path)
        if file.is_dir():
            raise ToolError(f"{path} is a folder. Use list_files to see what is in it.")
        if not file.is_file():
            raise ToolError(f"There is no file called {path}.")
        if file.stat().st_size > MAX_FILE_BYTES:
            raise ToolError(f"{path} is bigger than 10 MB, which is too big to read.")
        try:
            return file.read_bytes().decode()
        except UnicodeDecodeError as error:
            raise ToolError(f"{path} is not a text file.") from error
