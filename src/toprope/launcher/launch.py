"""Starts Toprope for one project, in a container that can only see that project."""

import csv
import re
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO
from pathlib import Path

from toprope.launcher.computer import Computer
from toprope.launcher.docker import Docker, DockerMissingError
from toprope.settings import HOST_FROM_CONTAINER, Settings

IMAGE = "toprope"
APP = "toprope-app"
MAX_NAME_CHARS = 30

NO_DOCKER = """\
Docker isn't installed. Toprope runs inside a Docker container to keep your files safe.
Get Docker Desktop from https://www.docker.com/products/docker-desktop and try again."""

NO_IMAGE = f"""\
The Toprope image hasn't been built yet. In the Toprope repository, run:
  docker build -t {IMAGE} ."""

OLD_CONTAINER = """\
This project's container was made by an older version of Toprope. To update it, run:
  toprope --fresh
That also removes anything that was installed inside the container."""


class LaunchError(Exception):
    """Toprope can't start. The message is written for the user."""


@dataclass(frozen=True, slots=True)
class Launcher:
    """Starts Toprope with everything it needs from the outside: Docker, your PC and a screen."""

    docker: Docker
    computer: Computer
    is_answering: Callable[[str, str | None], bool]
    tell: Callable[[str], None]

    def launch(self, project: Path, settings: Settings, *, fresh: bool) -> int:
        """Check that everything is ready, run the app and return its exit code."""
        project = project.resolve()
        self._refuse_to_share_too_much(project)
        self._check_docker()
        self._check_model_server(settings)
        image_id = self._find_image()

        name = _container_name(project, self.computer)
        if fresh:
            self._run("rm", "--force", name)
        container_image_id = self._start_container(name, project)
        exit_code = self._run_app(name, settings)
        if container_image_id not in {None, image_id}:
            # Said afterwards, because the app covers the whole screen while it runs.
            self.tell(OLD_CONTAINER)
        return exit_code

    def _refuse_to_share_too_much(self, project: Path) -> None:
        has_home_in_it = self.computer.home.resolve().is_relative_to(project)
        is_root = project == project.parent
        is_system = any(
            project.is_relative_to(folder.resolve()) for folder in self.computer.system_folders
        )
        if has_home_in_it or is_root or is_system:
            raise LaunchError(
                f"Toprope shares the folder you start it in with the agent, and {project} holds "
                "much more than one project. Go to your project folder and try again."
            )

    def _check_docker(self) -> None:
        try:
            version = self.docker.capture("version", "--format", "{{.Server.Version}}")
        except DockerMissingError as error:
            raise LaunchError(NO_DOCKER) from error
        if not version.ok:
            raise LaunchError(
                f"Docker isn't running. Start Docker Desktop and try again.\n\n{version.error}"
            )

    def _check_model_server(self, settings: Settings) -> None:
        api_key = settings.api_key.get_secret_value() if settings.api_key else None
        if not self.is_answering(f"{settings.base_url.rstrip('/')}/models", api_key):
            raise LaunchError(
                f"Nothing is answering at {settings.base_url}. If you use LM Studio, open its "
                "Developer tab and start the server. For another server, change base_url in your "
                "Toprope settings."
            )

    def _find_image(self) -> str:
        image = self.docker.capture("image", "inspect", "--format", "{{.Id}}", IMAGE)
        if not image.ok:
            raise LaunchError(NO_IMAGE)
        return image.output

    def _start_container(self, name: str, project: Path) -> str | None:
        """Make sure the container is running. Returns the image it came from, if it existed."""
        found = self.docker.capture(
            "container", "inspect", "--format", "{{.State.Running}} {{.Image}}", name
        )
        if not found.ok:
            self.tell(f"Making a container for {project.name}...")
            self._run(*_create_command(name, project, self.computer))
            return None
        is_running, image_id = found.output.split()
        if is_running == "false":
            self._run("start", name)
        return image_id

    def _run_app(self, name: str, settings: Settings) -> int:
        environment = {**self.computer.terminal, **settings.for_container().to_environment()}
        # Only the names go on the command line, which other programs can see. Docker reads the
        # values from its own environment, so your API key stays private.
        names = [part for variable in environment for part in ("--env", variable)]
        return self.docker.interact(
            "exec", "--interactive", "--tty", *names, name, APP, environment=environment
        )

    def _run(self, *arguments: str) -> None:
        result = self.docker.capture(*arguments)
        if not result.ok:
            raise LaunchError(f"`docker {arguments[0]}` didn't work.\n\n{result.error}")


def _container_name(project: Path, computer: Computer) -> str:
    """Make a name that people can read and that no other folder gets."""
    path = str(project).casefold() if computer.ignores_case else str(project)
    readable = re.sub(r"[^a-z0-9]+", "-", project.name.lower())[:MAX_NAME_CHARS].strip("-")
    return f"toprope-{readable or 'project'}-{sha256(path.encode()).hexdigest()[:8]}"


def _create_command(name: str, project: Path, computer: Computer) -> list[str]:
    return [
        "run",
        "--detach",
        "--name",
        name,
        "--init",  # cleans up after commands the agent leaves behind
        "--mount",
        _to_csv("type=bind", f"source={project}", "target=/workspace"),
        "--add-host",
        f"{HOST_FROM_CONTAINER}:host-gateway",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "512",
        *(["--user", computer.user] if computer.user else []),
        IMAGE,
    ]


def _to_csv(*fields: str) -> str:
    """Docker reads --mount as CSV, so a comma in a folder name needs quotes."""
    line = StringIO()
    csv.writer(line, lineterminator="").writerow(fields)
    return line.getvalue()
