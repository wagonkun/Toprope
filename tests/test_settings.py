from pathlib import Path

import pytest

from toprope.settings import Settings, SettingsError, load_settings


@pytest.fixture
def config(tmp_path: Path) -> Path:
    return tmp_path / "config.toml"


def test_defaults_suit_a_local_lm_studio(config: Path) -> None:
    settings = load_settings(config, {})

    assert settings.base_url == "http://localhost:1234/v1"
    assert settings.model == "qwen3.5-4b"
    assert settings.thinking is True
    assert settings.context_window == 16_384
    assert settings.api_key is None


def test_config_file_changes_the_defaults(config: Path) -> None:
    config.write_text('model = "qwen3.5-9b"\nthinking = false\ncontext_window = 8192\n')

    settings = load_settings(config, {})

    assert settings.model == "qwen3.5-9b"
    assert settings.thinking is False
    assert settings.context_window == 8_192


def test_environment_variables_win_over_the_file(config: Path) -> None:
    config.write_text('model = "from-file"\n')

    settings = load_settings(
        config, {"TOPROPE_MODEL": "from-env", "TOPROPE_THINKING": "false", "PATH": "/bin"}
    )

    assert settings.model == "from-env"
    assert settings.thinking is False


def test_api_key_comes_from_the_environment_and_never_shows_up_in_print(config: Path) -> None:
    settings = load_settings(config, {"TOPROPE_API_KEY": "sk-secret"})

    assert settings.api_key is not None
    assert settings.api_key.get_secret_value() == "sk-secret"
    assert "sk-secret" not in f"{settings} {settings!r}"


def test_api_key_in_the_file_is_refused_without_repeating_it(config: Path) -> None:
    config.write_text('api_key = "sk-secret"\n')

    with pytest.raises(SettingsError, match="TOPROPE_API_KEY") as caught:
        load_settings(config, {})

    assert "sk-secret" not in str(caught.value)


def test_unknown_setting_is_an_error_that_names_it(config: Path) -> None:
    config.write_text('modle = "typo"\n')

    with pytest.raises(SettingsError, match="modle"):
        load_settings(config, {})


@pytest.mark.parametrize(
    ("line", "problem"),
    [
        ('thinking = "sometimes"', "thinking"),
        ("context_window = 100", "context_window"),
        ('base_url = "localhost:1234"', "base_url"),
        ('model = ""', "model"),
    ],
)
def test_bad_value_is_an_error_that_names_the_setting(
    config: Path, line: str, problem: str
) -> None:
    config.write_text(line)

    with pytest.raises(SettingsError, match=problem):
        load_settings(config, {})


def test_broken_file_is_an_error_that_names_the_file(config: Path) -> None:
    config.write_text("model = ")

    with pytest.raises(SettingsError, match=r"config\.toml"):
        load_settings(config, {})


def test_settings_survive_the_trip_into_the_container(config: Path) -> None:
    config.write_text('model = "qwen3.5-9b"\nthinking = false\n')
    before = load_settings(config, {"TOPROPE_API_KEY": "sk-secret"})

    after = load_settings(Path("missing.toml"), before.to_environment())

    assert after == before


@pytest.mark.parametrize(
    ("url", "inside"),
    [
        ("http://localhost:1234/v1", "http://host.docker.internal:1234/v1"),
        ("http://127.0.0.1:8080/v1", "http://host.docker.internal:8080/v1"),
        ("https://api.example.com/v1", "https://api.example.com/v1"),
        ("https://localhost.example.com/v1", "https://localhost.example.com/v1"),
    ],
)
def test_address_of_this_pc_is_changed_for_the_container(url: str, inside: str) -> None:
    assert Settings(base_url=url).for_container().base_url == inside
