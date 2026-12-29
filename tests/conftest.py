"""Fixtures shared by every test."""

from pathlib import Path

import pytest

from tests.support.project import Project


@pytest.fixture
def project(tmp_path: Path) -> Project:
    """Give a test an empty project folder, with room beside it for "outside" files."""
    root = tmp_path / "project"
    root.mkdir()
    return Project(root)
