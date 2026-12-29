"""Starts the app inside the container, by putting all the parts together."""

import os
from pathlib import Path

from toprope.core.actions import Approver
from toprope.core.agent import Agent, Limits
from toprope.core.prompt import SYSTEM_PROMPT
from toprope.core.session_log import SessionLog
from toprope.providers.chat_completions import ChatCompletions
from toprope.settings import DEFAULT_CONFIG_FILE, Settings, SettingsError, load_settings
from toprope.tools.toolbox import ProjectTools
from toprope.tui.app import TopropeApp


def main() -> None:
    """Open the app on the current folder."""
    try:
        settings = load_settings(DEFAULT_CONFIG_FILE, os.environ)
    except SettingsError as error:
        raise SystemExit(str(error)) from None
    build_app(Path.cwd(), settings).run()


def build_app(project: Path, settings: Settings) -> TopropeApp:
    """Connect the model, the tools and the screen for one project."""

    def build_agent(approve: Approver) -> Agent:
        return Agent(
            model=ChatCompletions(
                base_url=settings.base_url,
                name=settings.model,
                api_key=settings.api_key.get_secret_value() if settings.api_key else None,
                thinking=settings.thinking,
            ),
            toolbox=ProjectTools(
                project,
                max_result_chars=_max_result_chars(settings.context_window),
                command_timeout_seconds=settings.command_timeout_seconds,
            ),
            approve=approve,
            log=SessionLog.start(project),
            system_prompt=SYSTEM_PROMPT,
            limits=Limits(settings.max_turns, settings.context_window),
        )

    return TopropeApp(build_agent)


def _max_result_chars(context_window: int) -> int:
    """Let one tool result use about a seventh of the context, within reason."""
    return min(max(context_window // 2, 2_000), 30_000)
