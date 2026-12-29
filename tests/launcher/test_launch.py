from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import SecretStr

from tests.launcher.fake_docker import FakeDocker
from toprope.launcher.computer import Computer
from toprope.launcher.launch import LaunchError, launch
from toprope.settings import Settings


class Desk:
    """A PC with a fake Docker and a model server, and someone starting Toprope on it."""

    def __init__(self, folder: Path) -> None:
        self.home = folder / "home" / "sam"
        self.project = self.home / "code" / "My App"
        self.project.mkdir(parents=True)
        self.docker = FakeDocker()
        self.settings = Settings()
        self.server_is_up = True
        self.servers_checked: list[tuple[str, str | None]] = []
        self.messages: list[str] = []
        self.computer = Computer(home=self.home)

    def start(self, project: Path | None = None, *, fresh: bool = False) -> int:
        return launch(
            project or self.project,
            self.settings,
            fresh=fresh,
            docker=self.docker,
            computer=self.computer,
            is_answering=self._is_answering,
            tell=self.messages.append,
        )

    def _is_answering(self, url: str, api_key: str | None) -> bool:
        self.servers_checked.append((url, api_key))
        return self.server_is_up

    @property
    def container(self) -> str:
        (name,) = self.docker.containers
        return name


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(tmp_path.resolve())


def test_first_start_makes_a_container_and_runs_the_app_in_it(desk: Desk) -> None:
    exit_code = desk.start()

    assert exit_code == 0
    (session,) = desk.docker.sessions
    assert session.container == desk.container
    assert session.command == "toprope-app"


def test_only_the_project_folder_is_shared(desk: Desk) -> None:
    desk.start()

    container = desk.docker.containers[desk.container]
    assert container.mount == {
        "type": "bind",
        "source": str(desk.project),
        "target": "/workspace",
    }
    assert container.options.count("--mount") == 1
    assert "--volume" not in container.options


def test_folder_with_a_comma_and_quotes_in_its_name_can_be_shared(desk: Desk) -> None:
    odd = desk.home / 'a, "b"'
    odd.mkdir()

    desk.start(odd)

    assert desk.docker.containers[desk.container].mount["source"] == str(odd)


def test_container_gets_as_few_rights_as_possible(desk: Desk) -> None:
    desk.start()

    options = " ".join(desk.docker.containers[desk.container].options)
    assert "--cap-drop ALL" in options
    assert "--security-opt no-new-privileges" in options
    assert "--pids-limit 512" in options


def test_container_can_reach_this_pc_on_every_system(desk: Desk) -> None:
    desk.start()

    options = " ".join(desk.docker.containers[desk.container].options)
    assert "--add-host host.docker.internal:host-gateway" in options


def test_files_made_on_linux_belong_to_you(desk: Desk) -> None:
    desk.computer = replace(desk.computer, user="1001:1001")

    desk.start()

    options = " ".join(desk.docker.containers[desk.container].options)
    assert "--user 1001:1001" in options


def test_docker_desktop_handles_file_owners_itself(desk: Desk) -> None:
    desk.start()

    assert "--user" not in desk.docker.containers[desk.container].options


def test_second_start_uses_the_same_container(desk: Desk) -> None:
    desk.start()
    first = desk.docker.containers[desk.container]

    desk.start()

    assert desk.docker.containers[desk.container] is first
    assert len(desk.docker.sessions) == 2


def test_container_that_was_stopped_is_started_again(desk: Desk) -> None:
    desk.start()
    desk.docker.containers[desk.container].is_running = False

    desk.start()

    assert len(desk.docker.sessions) == 2


def test_container_keeps_running_afterwards(desk: Desk) -> None:
    desk.start()

    assert desk.docker.containers[desk.container].is_running


def test_fresh_replaces_the_container(desk: Desk) -> None:
    desk.start()
    first = desk.docker.containers[desk.container]

    desk.start(fresh=True)

    assert desk.docker.containers[desk.container] is not first


def test_fresh_works_when_there_is_no_container_yet(desk: Desk) -> None:
    assert desk.start(fresh=True) == 0


def test_each_project_has_its_own_container(desk: Desk) -> None:
    twin = desk.home / "other" / "My App"
    twin.mkdir(parents=True)

    desk.start()
    desk.start(twin)

    assert len(desk.docker.containers) == 2


def test_container_name_tells_you_the_project(desk: Desk) -> None:
    desk.start()

    prefix, _, number = desk.container.rpartition("-")
    assert prefix == "toprope-my-app"
    assert len(number) == 8


def test_project_name_that_docker_would_refuse_still_works(desk: Desk) -> None:
    folder = desk.home / "проект"
    folder.mkdir()

    desk.start(folder)

    assert desk.container.startswith("toprope-project-")


def test_capitals_do_not_matter_on_windows(desk: Desk) -> None:
    desk.computer = replace(desk.computer, ignores_case=True)
    shouting = desk.project.with_name("MY APP")
    shouting.mkdir(exist_ok=True)

    desk.start()
    desk.start(shouting)

    assert len(desk.docker.containers) == 1


def test_container_from_an_older_image_is_kept_but_you_are_told(desk: Desk) -> None:
    desk.start()
    assert "--fresh" not in " ".join(desk.messages)
    desk.docker.images["toprope"] = "sha256:newer"

    desk.start()

    assert len(desk.docker.sessions) == 2
    assert "toprope --fresh" in desk.messages[-1]


def test_settings_reach_the_app_with_the_address_seen_from_the_container(desk: Desk) -> None:
    desk.settings = Settings(model="other", thinking=False)

    desk.start()

    environment = desk.docker.sessions[0].environment
    assert environment["TOPROPE_BASE_URL"] == "http://host.docker.internal:1234/v1"
    assert environment["TOPROPE_MODEL"] == "other"
    assert environment["TOPROPE_THINKING"] == "False"


def test_new_settings_work_without_a_new_container(desk: Desk) -> None:
    desk.start()
    desk.settings = Settings(model="other")

    desk.start()

    assert desk.docker.sessions[1].environment["TOPROPE_MODEL"] == "other"


def test_api_key_reaches_the_app_but_is_never_on_a_command_line(desk: Desk) -> None:
    desk.settings = Settings(api_key=SecretStr("sk-secret"))

    desk.start()

    session = desk.docker.sessions[0]
    assert session.environment["TOPROPE_API_KEY"] == "sk-secret"
    assert "sk-secret" not in " ".join(session.arguments)
    assert "sk-secret" not in " ".join(desk.docker.containers[desk.container].options)


def test_app_knows_which_colours_your_terminal_has(desk: Desk) -> None:
    desk.computer = replace(desk.computer, terminal={"COLORTERM": "truecolor"})

    desk.start()

    assert desk.docker.sessions[0].environment["COLORTERM"] == "truecolor"


def test_exit_code_of_the_app_is_passed_on(desk: Desk) -> None:
    desk.docker.exit_code = 3

    assert desk.start() == 3


def test_missing_docker_is_explained(desk: Desk) -> None:
    desk.docker.installed = False

    with pytest.raises(LaunchError, match="Docker isn't installed"):
        desk.start()


def test_docker_that_is_not_running_is_explained(desk: Desk) -> None:
    desk.docker.running = False

    with pytest.raises(LaunchError, match="Docker isn't running") as caught:
        desk.start()

    assert "failed to connect to the docker API" in str(caught.value)


def test_missing_image_is_explained(desk: Desk) -> None:
    desk.docker.images.clear()

    with pytest.raises(LaunchError, match=r"docker build -t toprope \."):
        desk.start()


def test_model_server_is_checked_as_seen_from_this_pc(desk: Desk) -> None:
    desk.settings = Settings(api_key=SecretStr("sk-secret"))

    desk.start()

    assert desk.servers_checked == [("http://localhost:1234/v1/models", "sk-secret")]


def test_model_server_that_is_down_is_explained_before_anything_is_created(desk: Desk) -> None:
    desk.server_is_up = False

    with pytest.raises(LaunchError, match="http://localhost:1234/v1") as caught:
        desk.start()

    assert "LM Studio" in str(caught.value)
    assert desk.docker.containers == {}


@pytest.mark.parametrize("step", ["run", "start", "rm"])
def test_other_docker_errors_are_passed_on(desk: Desk, step: str) -> None:
    if step == "start":
        desk.start()
        desk.docker.containers[desk.container].is_running = False
    desk.docker.broken = step

    with pytest.raises(LaunchError, match="something broke"):
        desk.start(fresh=step == "rm")


def in_home(desk: Desk) -> Path:
    return desk.home


def above_home(desk: Desk) -> Path:
    return desk.home.parent


def in_root(desk: Desk) -> Path:
    return Path(desk.home.anchor)


def in_system_folder(desk: Desk) -> Path:
    return desk.computer.system_folders[0]


def deep_in_system_folder(desk: Desk) -> Path:
    return desk.computer.system_folders[0] / "System32"


@pytest.mark.parametrize(
    "folder", [in_home, above_home, in_root, in_system_folder, deep_in_system_folder]
)
def test_folder_that_would_share_too_much_is_refused(
    desk: Desk, tmp_path: Path, folder: Callable[[Desk], Path]
) -> None:
    windows = tmp_path.resolve() / "Windows"
    (windows / "System32").mkdir(parents=True)
    desk.computer = replace(desk.computer, system_folders=(windows,))

    with pytest.raises(LaunchError, match="project folder"):
        desk.start(folder(desk))

    assert desk.docker.containers == {}


def test_link_to_the_home_folder_is_refused_too(desk: Desk, tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(desk.home)

    with pytest.raises(LaunchError, match="project folder"):
        desk.start(link)
