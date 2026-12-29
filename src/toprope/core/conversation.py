"""The list of messages that acts as the agent's memory, and ways to make room in it."""

from collections.abc import Sequence
from dataclasses import replace

from toprope.core.messages import (
    AssistantMessage,
    Message,
    SystemMessage,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from toprope.core.session_log import SessionLog

# A rough average for English and code. The server's own count replaces it after every reply.
CHARS_PER_TOKEN = 3.5

UNFINISHED_TOOL = "[Stopped before this finished.]"
UNFINISHED_REPLY = "[Stopped before I could reply.]"


class Conversation:
    """Everything the model is sent on each turn, always in an order it accepts."""

    def __init__(self, system_prompt: str, log: SessionLog) -> None:
        self._system = SystemMessage(system_prompt)
        self._log = log
        self._messages: list[Message] = []
        self._measured_tokens = 0
        self._measured_chars = 0
        self.clear()

    @property
    def messages(self) -> Sequence[Message]:
        """The messages, starting with the system prompt."""
        return tuple(self._messages)

    @property
    def is_empty(self) -> bool:
        """Whether nothing has been said yet."""
        return len(self._messages) == 1

    @property
    def tokens(self) -> int:
        """About how much of the context is used.

        This is the server's last count, plus a guess for what was added or removed since.
        """
        change = _count_chars(self._messages) - self._measured_chars
        return max(0, self._measured_tokens + round(change / CHARS_PER_TOKEN))

    def tokens_besides(self, request: str) -> int:
        """About how much a summary could free, because it can't shorten this request."""
        total = _count_chars(self._messages)
        fixed = len(self._system.text) + len(request)
        return round(self.tokens * (total - fixed) / total)

    def record_token_count(self, tokens: int) -> None:
        """Take the server's count for the messages as they are now."""
        self._measured_tokens = tokens
        self._measured_chars = _count_chars(self._messages)

    def clear(self) -> None:
        """Forget everything except the system prompt."""
        self._start_again_with()
        self._log.message(self._system, automatic=True)

    def add(self, message: Message, *, automatic: bool = False) -> None:
        """Add a message to the end. `automatic` means that Toprope wrote it."""
        self._messages.append(message)
        self._log.message(message, automatic=automatic)

    def finish_open_turn(self) -> None:
        """Fill the gaps left when work was stopped half way.

        Many models refuse a conversation where a tool call has no result, or where the user
        speaks twice in a row.
        """
        unanswered: dict[str, ToolCall] = {}
        for message in self._messages:
            if isinstance(message, AssistantMessage):
                unanswered = {call.id: call for call in message.tool_calls}
            elif isinstance(message, ToolMessage):
                unanswered.pop(message.call_id, None)
        for call in unanswered.values():
            self.add(ToolMessage(call.id, call.name, UNFINISHED_TOOL), automatic=True)
        if isinstance(self._messages[-1], UserMessage | ToolMessage):
            self.add(AssistantMessage(UNFINISHED_REPLY), automatic=True)

    def clear_old_results(self, *, keep: int) -> int:
        """Replace all but the newest tool results with a short note. Returns how many.

        They go in one batch, because every change makes the server read everything after it
        again.
        """
        results = [
            (index, message)
            for index, message in enumerate(self._messages)
            if isinstance(message, ToolMessage)
        ]
        count = 0
        for index, message in results[: max(0, len(results) - keep)]:
            note = f"[Cleared to save space. Use {message.name} again if you still need it.]"
            if len(message.text) > len(note):
                self._messages[index] = replace(message, text=note)
                count += 1
        if count:
            self._log.write("cleared", results=count)
        return count

    def replace_with_summary(self, summary: str, unfinished_request: str | None) -> None:
        """Swap the whole conversation for a summary of it.

        If the agent is in the middle of a request, that request is kept word for word.
        """
        text = f"This is your summary of our conversation so far:\n\n{summary}"
        if unfinished_request is None:
            understood = AssistantMessage("Understood. I'll carry on from there.")
            self._start_again_with(UserMessage(text), understood)
        else:
            text += (
                f"\n\nMy latest request, which you are still working on:\n\n{unfinished_request}"
            )
            self._start_again_with(UserMessage(text))
        self._log.write("summarised", summary=summary)

    def _start_again_with(self, *messages: Message) -> None:
        self._messages = [self._system, *messages]
        self._measured_tokens = 0
        self._measured_chars = 0


def _count_chars(messages: Sequence[Message]) -> int:
    total = 0
    for message in messages:
        total += len(message.text)
        if isinstance(message, AssistantMessage):
            total += sum(len(call.name) + len(call.arguments) for call in message.tool_calls)
    return total
