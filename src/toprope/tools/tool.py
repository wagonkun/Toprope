"""What every tool has in common."""

from abc import ABC, abstractmethod
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from toprope.core.actions import PreparedCall, ToolSpec


class ToolArguments(BaseModel):
    """Base for tool arguments. Unknown ones are refused so the model learns of its mistake."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Tool[Arguments: ToolArguments](ABC):
    """One thing the agent can do."""

    name: ClassVar[str]
    description: ClassVar[str]
    arguments: type[Arguments]

    @property
    def spec(self) -> ToolSpec:
        """Describe this tool to the model."""
        return ToolSpec(self.name, self.description, self.arguments.model_json_schema())

    def prepare_json(self, arguments: str) -> PreparedCall:
        """Check the raw JSON a model sent, then prepare the call."""
        # Some models send nothing at all when every argument is optional.
        return self.prepare(self.arguments.model_validate_json(arguments or "{}"))

    @abstractmethod
    def prepare(self, arguments: Arguments) -> PreparedCall:
        """Check the call without changing anything, and say whether it needs approval."""
