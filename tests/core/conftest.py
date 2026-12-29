"""Fixtures for running an agent in a real project folder."""

from collections.abc import Callable, Sequence
from contextlib import aclosing
from datetime import UTC, datetime

import pytest
from pydantic import JsonValue, TypeAdapter

from tests.support.project import Project
from tests.support.scripted_model import ScriptedModel, Step
from toprope.core.actions import ApprovalRequest
from toprope.core.agent import Agent, Limits
from toprope.core.events import Event
from toprope.core.messages import Message
from toprope.core.session_log import SessionLog

RECORD = TypeAdapter(dict[str, JsonValue])


class AgentRun:
    """An agent with a planned model, and everything a test may want to look at."""

    def __init__(
        self, project: Project, steps: Sequence[Step], *, approve: bool, limits: Limits
    ) -> None:
        self.project = project
        self.model = ScriptedModel(*steps)
        self.asked: list[ApprovalRequest] = []
        self._answer = approve
        self._log = SessionLog(
            project.root, "test.jsonl", now=lambda: datetime(2026, 12, 30, tzinfo=UTC)
        )
        self.agent = Agent(
            model=self.model,
            toolbox=project.tools,
            approve=self._approve,
            log=self._log,
            system_prompt="Be a good agent.",
            limits=limits,
        )

    async def _approve(self, request: ApprovalRequest) -> bool:
        self.asked.append(request)
        return self._answer

    async def say(self, text: str) -> list[Event]:
        """Send a request and collect every event until the agent stops."""
        async with aclosing(self.agent.run(text)) as events:
            return [event async for event in events]

    @property
    def last_request(self) -> list[Message]:
        """What the model was sent most recently."""
        return self.model.requests[-1]

    @property
    def records(self) -> list[dict[str, JsonValue]]:
        """Everything in the session log."""
        lines = self.project.read(".toprope/sessions/test.jsonl").splitlines()
        return [RECORD.validate_json(line) for line in lines]


type StartAgent = Callable[..., AgentRun]


@pytest.fixture
def start(project: Project) -> StartAgent:
    """Start an agent whose model will give these replies."""

    def start_agent(*steps: Step, approve: bool = True, limits: Limits | None = None) -> AgentRun:
        return AgentRun(
            project,
            steps,
            approve=approve,
            limits=limits or Limits(max_turns=25, context_window=16_384),
        )

    return start_agent
