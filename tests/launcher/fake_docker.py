"""A Docker that only exists in memory.

Its answers and error messages were copied from Docker 29.9.
"""

import csv
from collections.abc import Mapping
from dataclasses import dataclass, field

from toprope.launcher.docker import CommandResult, DockerMissingError


@dataclass
class Container:
    """What Docker remembers about one container."""

    image_id: str
    options: tuple[str, ...]
    mount: dict[str, str]
    is_running: bool = True


@dataclass
class Session:
    """One interactive command that was run in a container."""

    container: str
    command: str
    arguments: tuple[str, ...]
    environment: dict[str, str]


@dataclass
class FakeDocker:
    """Keeps images and containers in dictionaries, and fails the way Docker does."""

    installed: bool = True
    running: bool = True
    images: dict[str, str] = field(default_factory=lambda: {"toprope": "sha256:new"})
    containers: dict[str, Container] = field(default_factory=dict)
    sessions: list[Session] = field(default_factory=list)
    exit_code: int = 0
    broken: str = ""

    def capture(self, *arguments: str) -> CommandResult:
        """Answer the few commands the launcher uses."""
        if not self.installed:
            raise DockerMissingError
        if not self.running:
            return failed("failed to connect to the docker API")
        if self.broken and arguments[0] == self.broken:
            return failed("Error response from daemon: something broke")
        if arguments == ("version", "--format", "{{.Server.Version}}"):
            return succeeded("29.9.2")
        return self._inspect(arguments) or self._change(arguments)

    def _inspect(self, arguments: tuple[str, ...]) -> CommandResult | None:
        match arguments:
            case ("image", "inspect", "--format", "{{.Id}}", name):
                if name not in self.images:
                    return failed(f"Error response from daemon: No such image: {name}:latest")
                return succeeded(self.images[name])
            case ("container", "inspect", "--format", "{{.State.Running}} {{.Image}}", name):
                if name not in self.containers:
                    return failed(f"Error response from daemon: No such container: {name}")
                container = self.containers[name]
                return succeeded(f"{str(container.is_running).lower()} {container.image_id}")
            case _:
                return None

    def _change(self, arguments: tuple[str, ...]) -> CommandResult:
        match arguments:
            case ("rm", "--force", name):
                self.containers.pop(name, None)  # Docker doesn't mind if it isn't there
                return succeeded(name)
            case ("start", name):
                self.containers[name].is_running = True
                return succeeded(name)
            case ("run", "--detach", "--name", name, *options, image):
                assert name not in self.containers, "Docker refuses to reuse a name"
                mount = options[options.index("--mount") + 1]
                self.containers[name] = Container(
                    self.images[image], tuple(options), dict(read_mount(mount))
                )
                return succeeded("f8a9c1cbf1e6")
            case _:
                raise AssertionError(f"The fake Docker doesn't know this command: {arguments}")

    def interact(self, *arguments: str, environment: Mapping[str, str]) -> int:
        """Remember what would have been run, with the variables the container would see."""
        match arguments:
            case ("exec", "--interactive", "--tty", *options, name, command):
                assert self.containers[name].is_running, "Docker refuses a stopped container"
                assert set(options[::2]) <= {"--env"}
                names = options[1::2]
                # Docker takes the value from its own environment when only a name is given.
                seen = {name: environment[name] for name in names if "=" not in name}
                self.sessions.append(Session(name, command, arguments, seen))
                return self.exit_code
            case _:
                raise AssertionError(f"The fake Docker doesn't know this command: {arguments}")


def succeeded(output: str) -> CommandResult:
    return CommandResult(ok=True, output=output, error="")


def failed(error: str) -> CommandResult:
    return CommandResult(ok=False, output="", error=error)


def read_mount(value: str) -> list[tuple[str, str]]:
    """Read a --mount value the way Docker does, as one line of CSV."""
    (fields,) = csv.reader([value], strict=True)
    return [(name, text) for name, _, text in (part.partition("=") for part in fields)]
