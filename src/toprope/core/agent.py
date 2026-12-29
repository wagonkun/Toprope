"""The agent loop: ask the model, carry out what it asks for, and repeat until it is done."""

from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from dataclasses import dataclass

from toprope.core.actions import Approver, Toolbox, ToolResult
from toprope.core.conversation import Conversation
from toprope.core.events import (
    AgentStopped,
    ContextUsed,
    ConversationSummarised,
    Event,
    OldResultsCleared,
    StopReason,
    SummaryStarted,
    ToolFinished,
    ToolStarted,
)
from toprope.core.messages import ToolCall, ToolMessage, UserMessage
from toprope.core.model import Model, ModelError, ModelReply
from toprope.core.session_log import SessionLog

# Clear old results when the context is this full. If that doesn't bring it below the second
# number, there is little left to clear, so summarise as well.
FULL = 0.75
ROOMY = 0.6

REFUSED = "The user said no to this. Don't try it again. Ask what they would like instead."

# Small models sometimes think of an answer and then forget to say it.
EMPTY_REPLY = "Your last reply was empty. Carry on if there is more to do, or give your answer."

SUMMARY_REQUEST = """\
Summarise our conversation so far, because everything except your summary is about to be removed.
Include what I asked for, what was decided, which files matter and why, what you changed, which \
commands you ran and what they showed, and what is left to do.
Reply with only the summary, and don't use any tools."""


@dataclass(frozen=True, slots=True)
class Limits:
    """How far the agent may go before it has to stop or make room."""

    max_turns: int = 25
    context_window: int = 16_384


class Agent:
    """A model, its tools and the conversation between them.

    It knows nothing about screens. It reports what happens as events, and asks `approve`
    before anything that changes your files or runs a command.
    """

    def __init__(
        self,
        *,
        model: Model,
        toolbox: Toolbox,
        approve: Approver,
        log: SessionLog,
        system_prompt: str,
        limits: Limits,
    ) -> None:
        self.model = model
        self._toolbox = toolbox
        self._approve = approve
        self._log = log
        self._limits = limits
        self._conversation = Conversation(system_prompt, log)

    @property
    def is_new(self) -> bool:
        """Whether nothing has been said yet."""
        return self._conversation.is_empty

    def clear(self) -> None:
        """Start a new conversation."""
        self._conversation.clear()

    async def run(self, request: str) -> AsyncGenerator[Event]:
        """Work on a request until it is done, reporting each step.

        To stop early, cancel the task that reads the events.
        """
        self._conversation.finish_open_turn()
        self._conversation.add(UserMessage(request))
        async with aclosing(self._reporting_errors(self._work(request))) as events:
            async for event in events:
                yield event

    async def compact(self) -> AsyncGenerator[Event]:
        """Summarise the conversation now, to make room."""
        self._conversation.finish_open_turn()
        async with aclosing(self._reporting_errors(self._compact())) as events:
            async for event in events:
                yield event

    async def _reporting_errors(self, work: AsyncGenerator[Event]) -> AsyncGenerator[Event]:
        try:
            async with aclosing(work) as events:
                async for event in events:
                    yield event
        except ModelError as error:
            yield self._stopped(StopReason.MODEL_ERROR, str(error))

    async def _work(self, request: str) -> AsyncGenerator[Event]:
        was_nudged = False
        for _ in range(self._limits.max_turns):
            async for event in self._make_room(request):
                yield event

            reply = None
            stream = self.model.stream(self._conversation.messages, self._toolbox.specs)
            async with aclosing(stream) as outputs:
                async for output in outputs:
                    if isinstance(output, ModelReply):
                        reply = output
                    else:
                        yield output
            if reply is None:
                raise ModelError("The model stopped without finishing its reply.")
            if reply.prompt_tokens is not None:
                self._conversation.record_token_count(reply.prompt_tokens)
            self._conversation.add(reply.message)
            yield self._context_used()

            if reason := _reason_to_stop(reply, was_nudged=was_nudged):
                yield self._stopped(reason)
                return
            if not reply.message.tool_calls:
                was_nudged = True
                self._conversation.add(UserMessage(EMPTY_REPLY))
            async for event in self._use_tools(reply.message.tool_calls):
                yield event
        yield self._stopped(StopReason.TURN_LIMIT)

    async def _use_tools(self, calls: Sequence[ToolCall]) -> AsyncGenerator[Event]:
        for call in calls:
            yield ToolStarted(call)
            result = await self._carry_out(call)
            self._conversation.add(ToolMessage(call.id, call.name, result.text))
            yield ToolFinished(call, result)

    async def _carry_out(self, call: ToolCall) -> ToolResult:
        prepared = self._toolbox.prepare(call)
        if prepared.approval is not None:
            approved = await self._approve(prepared.approval)
            self._log.write("approval", call_id=call.id, approved=approved)
            if not approved:
                return ToolResult(REFUSED, is_error=True)
        return await prepared.run()

    async def _make_room(self, request: str) -> AsyncGenerator[Event]:
        """Keep the next request from being too long for the model."""
        window = self._limits.context_window
        # A single long request can't be made shorter, so there is no point in trying.
        only_the_request = len(self._conversation.messages) <= 2  # noqa: PLR2004
        if self._conversation.tokens < window * FULL or only_the_request:
            return
        if count := self._conversation.clear_old_results():
            yield OldResultsCleared(count)
        if self._conversation.tokens > window * ROOMY:
            async for event in self._summarise(request):
                yield event
        yield self._context_used()

    async def _compact(self) -> AsyncGenerator[Event]:
        if not self._conversation.is_empty:
            async for event in self._summarise(None):
                yield event
            yield self._context_used()
        yield self._stopped(StopReason.DONE)

    async def _summarise(self, unfinished_request: str | None) -> AsyncGenerator[Event]:
        yield SummaryStarted()
        summary = ""
        # The same messages and tools as always, so the server can reuse what it already read.
        messages = [*self._conversation.messages, UserMessage(SUMMARY_REQUEST)]
        async with aclosing(self.model.stream(messages, self._toolbox.specs)) as outputs:
            async for output in outputs:
                if isinstance(output, ModelReply):
                    summary = output.message.text.strip()
        if not summary:
            raise ModelError("The model didn't write a summary. Nothing was changed.")
        self._conversation.replace_with_summary(summary, unfinished_request)
        yield ConversationSummarised(summary)

    def _context_used(self) -> ContextUsed:
        return ContextUsed(self._conversation.tokens, self._limits.context_window)

    def _stopped(self, reason: StopReason, detail: str = "") -> AgentStopped:
        self._log.write("stopped", reason=reason.name.lower(), detail=detail)
        return AgentStopped(reason, detail)


def _reason_to_stop(reply: ModelReply, *, was_nudged: bool) -> StopReason | None:
    if reply.cut_off:
        # Any tool call in it may be missing its end, so none of them are run.
        return StopReason.CUT_OFF
    if reply.message.tool_calls:
        return None
    if reply.message.text.strip() or was_nudged:
        return StopReason.DONE
    return None
