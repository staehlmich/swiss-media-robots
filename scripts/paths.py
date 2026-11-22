"""Locations of the project's data folders.

The paths are built from this file's location, so they always point into
the project's ``data/`` folder, no matter which folder a script is run from.
"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
RESULTS_DIR = DATA_DIR / "results"


def project_relative(path: Path) -> str:
    """Format a path for the metadata of an output file.

    Paths inside the project are written relative to its root, so output
    files are portable and contain no local folder names.

    :param path: Path to format.
    :return: POSIX path relative to the project root if inside it, otherwise
        the absolute POSIX path.
    """
    resolved = path.resolve()
    if resolved.is_relative_to(PROJECT_ROOT):
        return resolved.relative_to(PROJECT_ROOT).as_posix()
    return resolved.as_posix()
