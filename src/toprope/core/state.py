"""Where Toprope keeps its own files inside your project."""

from pathlib import Path

STATE_FOLDER = ".toprope"


def state_folder(project: Path, name: str) -> Path:
    """Create a folder for our files that git ignores without changing your .gitignore."""
    home = project / STATE_FOLDER
    folder = home / name
    folder.mkdir(parents=True, exist_ok=True)
    ignore = home / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8", newline="\n")
    return folder
