"""Tests for the project paths in ``paths``."""

from pathlib import Path

import paths

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_data_folders_are_inside_the_project() -> None:
    assert paths.PROJECT_ROOT == REPO_ROOT
    assert paths.SNAPSHOT_DIR == REPO_ROOT / "data" / "snapshots"
    assert paths.RESULTS_DIR == REPO_ROOT / "data" / "results"


def test_project_relative_shortens_paths_inside_the_project() -> None:
    path = paths.RESULTS_DIR / "robots_2026-11-22.json"

    assert paths.project_relative(path) == "data/results/robots_2026-11-22.json"


def test_project_relative_keeps_paths_outside_the_project_absolute(
    tmp_path: Path,
) -> None:
    path = tmp_path / "robots.json"

    assert paths.project_relative(path) == path.resolve().as_posix()
