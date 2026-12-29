"""Your settings, from a file, environment variables and defaults."""

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any, Self
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

DEFAULT_CONFIG_FILE = Path.home() / ".config" / "toprope" / "config.toml"

PREFIX = "TOPROPE_"
API_KEY_VARIABLE = f"{PREFIX}API_KEY"

# "localhost" inside a container means the container itself, so Docker gives your PC this name.
HOST_FROM_CONTAINER = "host.docker.internal"


class SettingsError(Exception):
    """A setting is wrong. The message is written for the user."""


class Settings(BaseModel):
    """Everything you can change without changing code."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: Annotated[str, Field(pattern=r"^https?://[^/\s]+")] = "http://localhost:1234/v1"
    model: Annotated[str, Field(min_length=1)] = "qwen3.5-4b"
    api_key: SecretStr | None = None
    thinking: bool = True
    context_window: Annotated[int, Field(ge=2_000)] = 16_384
    max_turns: Annotated[int, Field(ge=1)] = 25
    command_timeout_seconds: Annotated[int, Field(ge=1, le=1_800)] = 120

    def for_container(self) -> Self:
        """Point an address on this PC to the same place as seen from inside a container."""
        url = urlsplit(self.base_url)
        if url.hostname not in {"localhost", "127.0.0.1", "::1"}:
            return self
        port = f":{url.port}" if url.port else ""
        inside = urlunsplit(url._replace(netloc=HOST_FROM_CONTAINER + port))
        return self.model_copy(update={"base_url": inside})

    def to_environment(self) -> dict[str, str]:
        """Turn these settings into environment variables that `load_settings` can read."""
        values = self.model_dump(exclude_none=True, exclude={"api_key"})
        environment = {PREFIX + name.upper(): str(value) for name, value in values.items()}
        if self.api_key:
            environment[API_KEY_VARIABLE] = self.api_key.get_secret_value()
        return environment


def load_settings(file: Path, environment: Mapping[str, str]) -> Settings:
    """Read the settings. Environment variables win over the file, which wins over defaults."""
    values = _read_file(file)
    if "api_key" in values:
        raise SettingsError(
            f"Take api_key out of {file} and set the {API_KEY_VARIABLE} environment variable "
            "instead. Files get shared and backed up by accident."
        )
    for name in Settings.model_fields:
        if value := environment.get(PREFIX + name.upper()):
            values[name] = value
    try:
        return Settings.model_validate(values)
    except ValidationError as error:
        problems = "\n".join(
            f"  {'.'.join(map(str, detail['loc']))}: {detail['msg']}" for detail in error.errors()
        )
        raise SettingsError(f"Some settings don't work:\n{problems}") from None


def _read_file(file: Path) -> dict[str, Any]:
    try:
        with file.open("rb") as opened:
            return tomllib.load(opened)
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise SettingsError(f"Can't read {file}: {error}") from error
