"""These run the real command line, with a small script standing in for `docker`."""

from pathlib import Path

import pytest

from toprope.launcher import cli

DOCKER_SCRIPT = """\
#!/bin/sh
case "$1" in
    version) echo 29.9.2 ;;
    image) echo sha256:new ;;
    container) echo "Error response from daemon: No such container" >&2; exit 1 ;;
    run) echo f8a9c1cbf1e6 ;;
    exec) echo "model in the container: $TOPROPE_MODEL"; exit 7 ;;
esac
"""


@pytest.fixture(autouse=True)
def pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Give each test its own empty config, project folder and programs."""
    project = tmp_path / "project"
    project.mkdir()
    programs = tmp_path / "bin"
    programs.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setenv("PATH", f"{programs}:/bin:/usr/bin")
    monkeypatch.setattr(cli, "DEFAULT_CONFIG_FILE", tmp_path / "config.toml")
    monkeypatch.setattr(cli, "is_answering", lambda *_: True)
    return tmp_path


def install_docker(pc: Path) -> None:
    script = pc / "bin" / "docker"
    script.write_text(DOCKER_SCRIPT)
    script.chmod(0o755)


def test_starts_the_app_with_your_settings(pc: Path, capfd: pytest.CaptureFixture[str]) -> None:
    install_docker(pc)
    (pc / "config.toml").write_text('model = "from-config"\n')

    exit_code = cli.main([])

    assert exit_code == 7
    assert "model in the container: from-config" in capfd.readouterr().out


def test_version_is_printed(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["--version"])

    assert stopped.value.code == 0
    assert capsys.readouterr().out.startswith("toprope 0.")


def test_missing_docker_is_an_error_message_and_not_a_crash(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main([]) == 1
    assert "Docker isn't installed" in capsys.readouterr().err


def test_bad_settings_are_an_error_message_and_not_a_crash(
    pc: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (pc / "config.toml").write_text('modle = "typo"\n')

    assert cli.main([]) == 1
    assert "modle" in capsys.readouterr().err
