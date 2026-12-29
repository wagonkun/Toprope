"""Fixtures shared by every test."""

from pathlib import Path

import pytest
from hypothesis import settings

from tests.support.project import Project

# Time limits per example make tests fail at random on a busy computer.
settings.register_profile("toprope", deadline=None)
settings.load_profile("toprope")


@pytest.fixture(scope="session")
def shared_project(tmp_path_factory: pytest.TempPathFactory) -> Project:
    """Give every example of a generated test the same project, because folders are slow."""
    root = tmp_path_factory.mktemp("shared") / "project"
    root.mkdir()
    return Project(root)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    """Give a test an empty project folder, with room beside it for "outside" files."""
    root = tmp_path / "project"
    root.mkdir()
    return Project(root)
