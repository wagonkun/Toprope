from pathlib import Path

import pytest

from toprope.launcher.computer import Computer


def test_windows_folders_are_protected_wherever_windows_is_installed() -> None:
    computer = Computer.describe(
        "win32", Path("home"), {"SYSTEMROOT": "/E/Windows", "PROGRAMFILES": "/E/Program Files"}
    )

    assert computer.system_folders == (Path("/E/Windows"), Path("/E/Program Files"))
    assert computer.ignores_case
    assert computer.user is None


def test_linux_needs_your_user_id() -> None:
    computer = Computer.describe("linux", Path("home"), {})

    assert computer.user is not None
    assert computer.user.count(":") == 1
    assert not computer.ignores_case


def test_mac_does_not_need_your_user_id() -> None:
    assert Computer.describe("darwin", Path("home"), {}).user is None


@pytest.mark.parametrize(
    ("environment", "terminal"),
    [
        ({}, {"TERM": "xterm-256color"}),
        ({"WT_SESSION": "1"}, {"TERM": "xterm-256color", "COLORTERM": "truecolor"}),
        (
            {"TERM": "xterm-kitty", "COLORTERM": "24bit"},
            {"TERM": "xterm-kitty", "COLORTERM": "24bit"},
        ),
    ],
)
def test_terminal_abilities_are_noticed(
    environment: dict[str, str], terminal: dict[str, str]
) -> None:
    assert Computer.describe("win32", Path("home"), environment).terminal == terminal
