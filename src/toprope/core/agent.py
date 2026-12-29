"""The agent loop: ask the model, carry out what it asks for, and repeat until it is done."""

from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace

from toprope.core.actions import Approver, PreparedCall, Toolbox, ToolResult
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
from toprope.core.model import ContextTooLongError, Model, ModelError, ModelOutput, ModelReply
from toprope.core.session_log import SessionLog

# Make room when the context is this full.
FULL = 0.75
# Clearing old results comes first. If the context is still fuller than this, summarise as well.
ROOMY = 0.6
# A summary takes a while, so it has to be able to free at least this much.
WORTH_SUMMARISING = 0.25
# The newest results are the ones the model is working with.
RESULTS_TO_KEEP = 3
SMALLEST_WINDOW = 2_000

REFUSED = "The user said no to this. Don't try it again. Ask what they would like instead."

# Small models sometimes think of an answer and then forget to say it.
EMPTY_REPLY = "Your last reply was empty. Carry on if there is more to do, or give your answer."

SUMMARY_REQUEST = """\
Summarise our conversation so far, because everything except your summary is about to be removed.
Include what I asked for, what was decided, which files matter and why, what you changed, which \
commands you ran and what they showed, and what is left to do.
Reply with only the summary, and don't use any tools."""
NO_ROOM_FOR_SUMMARY = "There was no room to finish the summary. The conversation was kept."
NO_SUMMARY = "The model didn't write a summary. The conversation was kept."


@dataclass(frozen=True, slots=True)
class Limits:
    """How far the agent may go before it has to stop or make room."""

    max_turns: int
    context_window: int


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
        self._model = model
        self._toolbox = toolbox
        self._approve = approve
        self._log = log
        self._limits = limits
        self._window = limits.context_window
        self._knows_window = False
        self._log.write("model", name=model.name)
        self._conversation = Conversation(system_prompt, log)

    @property
    def model_name(self) -> str:
        """The model in use."""
        return self._model.name

    async def list_models(self) -> list[str]:
        """List the models that can be used."""
        return await self._model.list_names()

    async def use_model(self, name: str) -> None:
        """Switch to another model, and keep the conversation."""
        if name not in await self.list_models():
            raise ModelError(f"The server has no model called {name}.")
        self._model.name = name
        self._window = self._limits.context_window
        self._knows_window = False
        self._log.write("model", name=name)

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
            reply = None
            async with aclosing(self._next_reply(request)) as outputs:
                async for output in outputs:
                    if isinstance(output, ModelReply):
                        reply = output
                    else:
                        yield output
            if reply is None:
                raise ModelError("The model stopped without finishing its reply.")
            self._remember(reply)
            yield self._context_used()

            if reason := _reason_to_stop(reply, was_nudged=was_nudged):
                yield self._stopped(reason)
                return
            if not reply.message.tool_calls:
                was_nudged = True
                self._conversation.add(UserMessage(EMPTY_REPLY), automatic=True)
            async for event in self._use_tools(reply.message.tool_calls):
                yield event
        yield self._stopped(StopReason.TURN_LIMIT)

    async def _next_reply(self, request: str) -> AsyncGenerator[Event | ModelReply]:
        """Make room and ask the model. If it was still too long, make more room and ask again."""
        await self._check_window()
        async for event in self._make_room(request):
            yield event
        try:
            async with aclosing(self._ask()) as outputs:
                async for output in outputs:
                    yield output
        except ContextTooLongError as error:
            self._learn_window(error)
            async for event in self._make_room(request):
                yield event
            async with aclosing(self._ask()) as outputs:
                async for output in outputs:
                    yield output

    def _ask(self) -> AsyncGenerator[ModelOutput]:
        return self._model.stream(self._conversation.messages, self._toolbox.specs)

    def _remember(self, reply: ModelReply) -> None:
        if reply.prompt_tokens is not None:
            self._conversation.record_token_count(reply.prompt_tokens)
        # A tool call that was cut off is never run, and servers can choke on half of one.
        message = replace(reply.message, tool_calls=()) if reply.cut_off else reply.message
        self._conversation.add(message)

    async def _use_tools(self, calls: Sequence[ToolCall]) -> AsyncGenerator[Event]:
        for call in calls:
            prepared = self._toolbox.prepare(call)
            yield ToolStarted(prepared.title)
            result = await self._carry_out(call, prepared)
            self._conversation.add(ToolMessage(call.id, call.name, result.text))
            yield ToolFinished(result)

    async def _carry_out(self, call: ToolCall, prepared: PreparedCall) -> ToolResult:
        if prepared.approval is not None:
            approved = await self._approve(prepared.approval)
            self._log.write("approval", call_id=call.id, approved=approved)
            if not approved:
                return ToolResult(REFUSED, summary="You said no.", is_error=True)
        return await prepared.run()

    async def _make_room(self, request: str) -> AsyncGenerator[Event]:
        """Keep the next request from being too long for the model."""
        if self._conversation.tokens < self._window * FULL:
            return
        if count := self._conversation.clear_old_results(keep=RESULTS_TO_KEEP):
            yield OldResultsCleared(count)
        is_still_full = self._conversation.tokens > self._window * ROOMY
        can_free = self._conversation.tokens_besides(request)
        if is_still_full and can_free > self._window * WORTH_SUMMARISING:
            async for event in self._summarise(request):
                yield event
        yield self._context_used()

    async def _check_window(self) -> None:
        """Use the size the model was really loaded with, if that is less than the setting.

        A model may only be loaded by the first request, so this can take more than one try.
        """
        if not self._knows_window and (loaded := await self._model.loaded_window()):
            self._window = min(self._limits.context_window, loaded)
            self._knows_window = True

    def _learn_window(self, error: ContextTooLongError) -> None:
        """Trust the server over the settings about how much fits."""
        guess = max(SMALLEST_WINDOW, min(self._window, self._conversation.tokens))
        self._window = min(self._limits.context_window, error.window or guess)

    async def _compact(self) -> AsyncGenerator[Event]:
        if not self._conversation.is_empty:
            await self._check_window()
            async for event in self._summarise(None):
                yield event
            yield self._context_used()
        yield self._stopped(StopReason.DONE)

    async def _summarise(self, unfinished_request: str | None) -> AsyncGenerator[Event]:
        yield SummaryStarted()
        try:
            summary = await self._ask_for_summary()
        except ContextTooLongError as error:
            self._learn_window(error)
            summary = await self._ask_for_summary()
        self._conversation.replace_with_summary(summary, unfinished_request)
        yield ConversationSummarised(summary)

    async def _ask_for_summary(self) -> str:
        # The summary needs room as well, so give up results until there is some.
        for keep in (RESULTS_TO_KEEP, 1, 0):
            if self._conversation.tokens > self._window * ROOMY:
                self._conversation.clear_old_results(keep=keep)

        messages = [*self._conversation.messages, UserMessage(SUMMARY_REQUEST)]
        # First with the same tools as always, so the server can reuse what it already read.
        # If the model uses one instead of answering, ask again without them.
        for tools in (self._toolbox.specs, ()):
            async with aclosing(self._model.stream(messages, tools)) as outputs:
                async for output in outputs:
                    if not isinstance(output, ModelReply):
                        continue
                    if output.cut_off:
                        raise ModelError(NO_ROOM_FOR_SUMMARY)
                    if summary := output.message.text.strip():
                        return summary
        raise ModelError(NO_SUMMARY)

    def _context_used(self) -> ContextUsed:
        return ContextUsed(self._conversation.tokens, self._window)

    def _stopped(self, reason: StopReason, detail: str = "") -> AgentStopped:
        self._log.write("stopped", reason=reason.name.lower(), detail=detail)
        return AgentStopped(reason, detail)


def _reason_to_stop(reply: ModelReply, *, was_nudged: bool) -> StopReason | None:
    if reply.cut_off:
        return StopReason.CUT_OFF
    if reply.message.tool_calls:
        return None
    if reply.message.text.strip():
        return StopReason.DONE
    return StopReason.NO_ANSWER if was_nudged else None
