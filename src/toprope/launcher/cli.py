"""The `toprope` command."""

import argparse
import os
import sys
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from toprope.launcher.computer import Computer
from toprope.launcher.docker import DockerCommand
from toprope.launcher.launch import LaunchError, launch
from toprope.launcher.model_server import is_answering
from toprope.settings import DEFAULT_CONFIG_FILE, SettingsError, load_settings


def main(arguments: Sequence[str] | None = None) -> int:
    """Start Toprope in the current folder and return the exit code."""
    options = _parser().parse_args(arguments)
    try:
        return launch(
            Path.cwd(),
            load_settings(DEFAULT_CONFIG_FILE, os.environ),
            fresh=options.fresh,
            docker=DockerCommand(),
            computer=Computer.current(),
            is_answering=is_answering,
            tell=print,
        )
    except (LaunchError, SettingsError) as error:
        print(error, file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="toprope",
        description="A coding agent that works in the current folder and asks before it acts.",
    )
    parser.add_argument(
        "--fresh", action="store_true", help="start with a new container for this project"
    )
    parser.add_argument("--version", action="version", version=f"toprope {version('toprope')}")
    return parser
