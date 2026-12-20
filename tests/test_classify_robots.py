"""Tests for the offline classification in ``classify_robots``."""

import csv
import json
from datetime import date
from pathlib import Path

import pytest

import classify_robots
from ai_agents import AI_AGENTS

BLOCK_ALL = [{"directive": "disallow", "path": "/"}]
CLASSIFIED_ON = date(2026, 11, 20)


def agents_with(explicit: dict[str, list[dict]]) -> dict[str, dict]:
    """Build the ``agents`` field of a collected row.

    :param explicit: Rules for bots that are named explicitly.
    :return: Mapping from every configured bot to its collected rules; bots
        not in ``explicit`` fall back to a wildcard ``Disallow: /``.
    """
    return {
        agent: (
            {"rule_source": "explicit", "rules": explicit[agent]}
            if agent in explicit
            else {"rule_source": "wildcard", "rules": BLOCK_ALL}
        )
        for agent in AI_AGENTS
    }


def found_row(explicit: dict[str, list[dict]]) -> dict:
    """Build a collected row for a site whose robots.txt was found.

    :param explicit: Rules for bots that are named explicitly.
    :return: Collected row.
    """
    return {
        "website": "https://example.ch",
        "canton": "ZH",
        "language": "de",
        "robots_status": "found",
        "agents": agents_with(explicit),
    }


@pytest.mark.parametrize(
    ("rules", "expected"),
    [
        (BLOCK_ALL, "blocked_all"),
        # Disallow: / still counts as a block when a few pages are allowed,
        # e.g. only the homepage (/$) or sponsored content.
        (
            [
                {"directive": "disallow", "path": "/"},
                {"directive": "allow", "path": "/$"},
            ],
            "blocked_all",
        ),
        (
            [
                {"directive": "allow", "path": "/sponsored-content"},
                {"directive": "disallow", "path": "/"},
            ],
            "blocked_all",
        ),
        # Allow: / reopens the whole site.
        (
            [
                {"directive": "disallow", "path": "/"},
                {"directive": "allow", "path": "/"},
            ],
            "allowed",
        ),
        ([{"directive": "disallow", "path": "/admin"}], "partially_blocked"),
        ([{"directive": "disallow", "path": ""}], "allowed"),
        ([{"directive": "allow", "path": "/"}], "allowed"),
        ([], "allowed"),
    ],
)
def test_classify_access(rules: list[dict], expected: str) -> None:
    assert classify_robots.classify_access(rules) == expected


@pytest.mark.parametrize(
    ("explicit_access", "expected"),
    [
        ({}, "no_ai_rules"),
        # Every purpose (training, retrieval, user_triggered) is blocked.
        (
            {
                "GPTBot": "blocked_all",
                "OAI-SearchBot": "blocked_all",
                "ChatGPT-User": "blocked_all",
            },
            "blocks_training_and_search",
        ),
        # Google-Extended counts for training and retrieval.
        (
            {"Google-Extended": "blocked_all", "ChatGPT-User": "blocked_all"},
            "blocks_training_and_search",
        ),
        # User-triggered fetching is still allowed, so search is not fully blocked.
        (
            {"GPTBot": "blocked_all", "Google-Extended": "blocked_all"},
            "blocks_training",
        ),
        (
            {"GPTBot": "blocked_all", "PerplexityBot": "blocked_all"},
            "blocks_training",
        ),
        ({"GPTBot": "blocked_all", "OAI-SearchBot": "allowed"}, "blocks_training"),
        ({"OAI-SearchBot": "blocked_all"}, "blocks_search_only"),
        ({"ChatGPT-User": "blocked_all"}, "blocks_search_only"),
        # CCBot builds a dataset; it does not count as a training bot.
        ({"CCBot": "blocked_all", "GPTBot": "allowed"}, "other_ai_rules"),
        ({"GPTBot": "partially_blocked"}, "other_ai_rules"),
    ],
)
def test_classify_strategy(explicit_access: dict[str, str], expected: str) -> None:
    assert classify_robots.classify_strategy(explicit_access) == expected


def test_classify_row_reports_only_explicit_bot_access() -> None:
    row = classify_robots.classify_row(found_row({"GPTBot": BLOCK_ALL}))

    assert row["policy_strategy"] == "blocks_training"
    assert row["GPTBot"] == "blocked_all"
    # ClaudeBot is only blocked by the wildcard group, so it stays empty.
    assert row["ClaudeBot"] == ""


def test_bote_pattern_blocks_training_and_search() -> None:
    row = classify_robots.classify_row(
        found_row(
            {
                "GPTBot": BLOCK_ALL,
                "ChatGPT-User": BLOCK_ALL,
                "Google-Extended": BLOCK_ALL,
                "CCBot": BLOCK_ALL,
            }
        )
    )

    assert row["policy_strategy"] == "blocks_training_and_search"


def test_classify_row_marks_missing_robots_as_not_analyzable() -> None:
    row = classify_robots.classify_row(
        {
            "website": "https://gone.ch",
            "canton": "BE",
            "language": "fr",
            "robots_status": "unavailable",
            "agents": {},
        }
    )

    assert row["policy_strategy"] == "not_analyzable"
    assert all(row[agent] == "" for agent in AI_AGENTS)


def test_classify_row_rejects_row_without_configured_agent() -> None:
    row = found_row({})
    del row["agents"]["GPTBot"]

    with pytest.raises(ValueError, match="GPTBot"):
        classify_robots.classify_row(row)


def write_results(path: Path, rows: list[dict]) -> None:
    """Write a collected results file like ``collect_robots`` does.

    :param path: Output path.
    :param rows: Collected rows.
    """
    payload = {
        "metadata": {
            "run_date": "2026-11-13",
            "snapshot": "data/snapshots/media_2026-11-13.json",
            "media_records": 90,
            "websites": 86,
        },
        "results": rows,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_run_classification_writes_csv_and_metadata(tmp_path: Path) -> None:
    results_path = tmp_path / "robots_2026-11-13.json"
    write_results(results_path, [found_row({"GPTBot": BLOCK_ALL})])

    csv_path = classify_robots.run_classification(results_path, CLASSIFIED_ON)

    assert csv_path == tmp_path / "strategy_2026-11-13.csv"
    with csv_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert list(rows[0]) == [
        "website",
        "canton",
        "language",
        "policy_strategy",
        *AI_AGENTS,
    ]
    assert rows[0]["GPTBot"] == "blocked_all"

    metadata = json.loads(
        (tmp_path / "strategy_2026-11-13.meta.json").read_text(encoding="utf-8")
    )
    assert metadata["classified_on"] == "2026-11-20"
    assert metadata["collection_date"] == "2026-11-13"
    assert metadata["source_results"] == results_path.as_posix()
    assert metadata["snapshot"] == "data/snapshots/media_2026-11-13.json"
    assert metadata["script"] == "scripts/classify_robots.py"
    assert metadata["media_records"] == 90
    assert metadata["websites"] == 86


def test_run_classification_refuses_to_overwrite(tmp_path: Path) -> None:
    results_path = tmp_path / "robots_2026-11-13.json"
    write_results(results_path, [])
    existing = tmp_path / "strategy_2026-11-13.csv"
    existing.write_text("keep me", encoding="utf-8")

    with pytest.raises(FileExistsError):
        classify_robots.run_classification(results_path, CLASSIFIED_ON)

    assert existing.read_text(encoding="utf-8") == "keep me"

    classify_robots.run_classification(results_path, CLASSIFIED_ON, overwrite=True)
    assert existing.read_text(encoding="utf-8").startswith("website,")


def test_load_results_rejects_file_without_results(tmp_path: Path) -> None:
    path = tmp_path / "robots.json"
    path.write_text('{"metadata": {}}', encoding="utf-8")

    with pytest.raises(ValueError):
        classify_robots.load_results(path)


def test_latest_results_picks_newest_collection(tmp_path: Path) -> None:
    for name in (
        "robots_2026-11-13.json",
        "robots_2026-11-22.json",
        "strategy_2026-11-30.meta.json",
    ):
        (tmp_path / name).write_text("{}", encoding="utf-8")

    assert classify_robots.latest_results(tmp_path) == (
        tmp_path / "robots_2026-11-22.json"
    )


def test_latest_results_raises_when_nothing_was_collected(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        classify_robots.latest_results(tmp_path)
