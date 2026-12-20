"""Tests for the data collection in ``collect_robots``."""

import json
from datetime import date
from pathlib import Path

import pytest
import requests

import collect_robots
from ai_agents import AI_AGENTS

MEDIA_URL = "https://example.org/media.json"
RUN_DATE = date(2026, 11, 13)
MEDIA = [
    {
        "name": "Blocker News",
        "website": "https://blocker.ch",
        "company": "X AG",
        "canton": "ZH",
        "language": "de",
    },
    {"name": "Blocker Sport", "website": "https://BLOCKER.ch/sport", "canton": "BE"},
    {"name": "No Website", "website": None},
    {"name": "Bad URL", "website": "https://"},
    {"name": "Gone", "website": "https://gone.ch", "canton": "GE", "language": "fr"},
]
BLOCKING_ROBOTS = "User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nDisallow: /x\n"


class FakeResponse:
    """Minimal stand-in for :class:`requests.Response`.

    :param url: URL the response belongs to.
    :param status_code: HTTP status code.
    :param text: Response body.
    """

    def __init__(self, url: str, status_code: int, text: str) -> None:
        self.url = url
        self.status_code = status_code
        self.text = text

    def json(self) -> object:
        """Decode the body as JSON.

        :return: Decoded JSON value.
        """
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        """Raise for error status codes like ``requests`` does.

        :raises requests.HTTPError: If the status code is 400 or higher.
        """
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} for {self.url}")


class FakeSession:
    """Serve canned responses by URL instead of using the network.

    :param pages: Mapping from URL to ``(status_code, body)``.
    :param failing: URLs that raise a connection error.
    """

    def __init__(
        self,
        pages: dict[str, tuple[int, str]],
        failing: frozenset[str] = frozenset(),
    ) -> None:
        self.pages = pages
        self.failing = failing
        self.requested: list[str] = []

    def get(self, url: str, **kwargs: object) -> FakeResponse:
        """Return the canned response for ``url``, or 404 if unknown.

        :param url: Requested URL.
        :param kwargs: Ignored request options.
        :return: Fake response.
        :raises requests.ConnectionError: If ``url`` is in ``failing``.
        """
        self.requested.append(url)
        if url in self.failing:
            raise requests.ConnectionError("connection refused")
        status_code, text = self.pages.get(url, (404, "Not found"))
        return FakeResponse(url, status_code, text)


def make_session() -> FakeSession:
    """Build a session serving the media list and one robots.txt file.

    :return: Fake session.
    """
    return FakeSession(
        {
            MEDIA_URL: (200, json.dumps(MEDIA)),
            "https://blocker.ch/robots.txt": (200, BLOCKING_ROBOTS),
        }
    )


def test_normalize_origin_keeps_only_scheme_and_host() -> None:
    assert collect_robots.normalize_origin(" HTTPS://Example.CH/news ") == (
        "https://example.ch"
    )
    assert collect_robots.normalize_origin("example.ch") == "https://example.ch"


def test_normalize_origin_rejects_url_without_host() -> None:
    with pytest.raises(ValueError):
        collect_robots.normalize_origin("https://")


def test_fetch_media_returns_records() -> None:
    assert collect_robots.fetch_media(make_session(), MEDIA_URL, timeout=1) == MEDIA


def test_fetch_media_rejects_non_list_json() -> None:
    session = FakeSession({MEDIA_URL: (200, '{"media": []}')})

    with pytest.raises(ValueError):
        collect_robots.fetch_media(session, MEDIA_URL, timeout=1)


def test_fetch_media_raises_on_http_error() -> None:
    session = FakeSession({MEDIA_URL: (500, "Server error")})

    with pytest.raises(requests.HTTPError):
        collect_robots.fetch_media(session, MEDIA_URL, timeout=1)


def test_snapshot_media_downloads_and_saves_snapshot(tmp_path: Path) -> None:
    snapshot_path = tmp_path / "media_2026-11-13.json"

    media = collect_robots.snapshot_media(
        make_session(), MEDIA_URL, snapshot_path, timeout=1
    )

    assert media == MEDIA
    assert json.loads(snapshot_path.read_text(encoding="utf-8")) == MEDIA


def test_snapshot_media_reuses_existing_snapshot(tmp_path: Path) -> None:
    snapshot_path = tmp_path / "media_2026-11-13.json"
    existing = [{"name": "Existing", "website": "https://existing.ch"}]
    snapshot_path.write_text(json.dumps(existing), encoding="utf-8")
    session = make_session()

    media = collect_robots.snapshot_media(session, MEDIA_URL, snapshot_path, timeout=1)

    assert media == existing
    assert session.requested == []


def test_fetch_robots_records_rules_per_agent() -> None:
    result = collect_robots.fetch_robots(make_session(), "https://blocker.ch", 1)

    assert result.robots_status == "found"
    assert result.http_status == 200
    assert list(result.agents) == list(AI_AGENTS)
    assert result.agents["GPTBot"] == {
        "rule_source": "explicit",
        "rules": [{"directive": "disallow", "path": "/"}],
    }
    assert result.agents["ClaudeBot"]["rule_source"] == "wildcard"


def test_fetch_robots_reports_request_errors() -> None:
    session = FakeSession({}, failing=frozenset({"https://down.ch/robots.txt"}))

    result = collect_robots.fetch_robots(session, "https://down.ch", 1)

    assert result.robots_status == "request_error"
    assert "ConnectionError" in result.error
    assert result.agents == {}


def test_collect_all_gives_one_row_per_origin() -> None:
    session = make_session()

    rows = collect_robots.collect_all(MEDIA, session, timeout=1, delay=0)

    assert session.requested == [
        "https://blocker.ch/robots.txt",
        "https://gone.ch/robots.txt",
    ]
    assert [row["website"] for row in rows] == [
        "https://blocker.ch",
        "https://gone.ch",
    ]
    assert [row["robots_status"] for row in rows] == ["found", "unavailable"]


def test_collect_all_takes_canton_and_language_from_first_record() -> None:
    rows = collect_robots.collect_all(MEDIA, make_session(), timeout=1, delay=0)

    assert rows[0]["canton"] == "ZH"
    assert rows[0]["language"] == "de"
    assert "name" not in rows[0]
    assert "company" not in rows[0]


def test_collect_all_reports_records_without_usable_website(
    capsys: pytest.CaptureFixture[str],
) -> None:
    collect_robots.collect_all(MEDIA, make_session(), timeout=1, delay=0)

    output = capsys.readouterr().out
    assert "Skipped No Website: no website" in output
    assert "Skipped Bad URL: Invalid website URL" in output


def test_collected_rows_hold_no_classification() -> None:
    rows = collect_robots.collect_all(MEDIA, make_session(), timeout=1, delay=0)

    assert "policy_strategy" not in rows[0]
    assert set(rows[0]["agents"]["GPTBot"]) == {"rule_source", "rules"}


def test_run_collection_writes_snapshot_and_results(tmp_path: Path) -> None:
    snapshot_dir = tmp_path / "snapshots"
    results_dir = tmp_path / "results"

    results_path = collect_robots.run_collection(
        RUN_DATE,
        media_url=MEDIA_URL,
        snapshot_dir=snapshot_dir,
        results_dir=results_dir,
        delay=0,
        session=make_session(),
    )

    assert results_path == results_dir / "robots_2026-11-13.json"
    assert (snapshot_dir / "media_2026-11-13.json").exists()
    assert not (results_dir / "robots_2026-11-13.csv").exists()

    payload = json.loads(results_path.read_text(encoding="utf-8"))
    assert payload["metadata"]["run_date"] == "2026-11-13"
    assert payload["metadata"]["media_source"] == MEDIA_URL
    assert payload["metadata"]["media_records"] == 5
    assert payload["metadata"]["websites"] == 2
    assert (
        payload["metadata"]["snapshot"]
        == (snapshot_dir / "media_2026-11-13.json").as_posix()
    )
    assert payload["metadata"]["script"] == "scripts/collect_robots.py"
    assert payload["results"][0]["robots_status"] == "found"


def test_run_collection_refuses_to_overwrite_results(tmp_path: Path) -> None:
    results_dir = tmp_path / "results"
    results_dir.mkdir()
    existing = results_dir / "robots_2026-11-13.json"
    existing.write_text("keep me", encoding="utf-8")
    session = make_session()

    with pytest.raises(FileExistsError):
        collect_robots.run_collection(
            RUN_DATE,
            media_url=MEDIA_URL,
            snapshot_dir=tmp_path / "snapshots",
            results_dir=results_dir,
            delay=0,
            session=session,
        )

    assert existing.read_text(encoding="utf-8") == "keep me"
    assert session.requested == []


def test_run_collection_can_overwrite_results_when_asked(tmp_path: Path) -> None:
    results_dir = tmp_path / "results"
    results_dir.mkdir()
    (results_dir / "robots_2026-11-13.json").write_text("old", encoding="utf-8")

    results_path = collect_robots.run_collection(
        RUN_DATE,
        media_url=MEDIA_URL,
        snapshot_dir=tmp_path / "snapshots",
        results_dir=results_dir,
        delay=0,
        overwrite=True,
        session=make_session(),
    )

    assert "metadata" in json.loads(results_path.read_text(encoding="utf-8"))
