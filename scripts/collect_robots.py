"""Collect the robots.txt rules that Swiss media websites set for AI bots.

This script only records what the websites publish. It makes no judgement
about what the rules mean; that is the job of ``classify_robots.py``.

Pipeline (in the order :func:`run_collection` calls it):

1. :func:`snapshot_media` saves the media list from swiss-media-data as
   ``data/snapshots/media_<date>.json`` (or reuses today's snapshot).
2. :func:`collect_all` builds one row per website (scheme + host). Outlets
   sharing a host are counted once, with canton and language taken from the
   first outlet. :func:`fetch_robots` fetches each robots.txt and, for every
   bot in ``ai_agents.AI_AGENTS``, records which rules apply and whether they
   name the bot (``explicit``), come from ``User-agent: *`` (``wildcard``) or
   are missing (``none``).
3. The rows and run metadata are written to
   ``data/results/robots_<date>.json``.

Usage::

    python scripts/collect_robots.py [--overwrite] [--timeout 15] [--delay 0.2]
"""

import argparse
import json
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import requests

from ai_agents import AI_AGENTS
from paths import RESULTS_DIR, SNAPSHOT_DIR, project_relative
from robots_txt import parse_robots, rules_for_agent

MEDIA_URL = (
    "https://raw.githubusercontent.com/staehlmich/swiss-media-data/main/data/media.json"
)
USER_AGENT = "SwissMediaRobotsResearch/0.2"
REQUEST_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/plain,text/*;q=0.9,*/*;q=0.1",
}
MEDIA_FIELDS = ("canton", "language")


# --- Step 1: media list --------------------------------------------------


def validate_media(data: object, source: str) -> list[dict]:
    """Check that decoded media data is a list of records.

    :param data: Decoded JSON value.
    :param source: File path or URL the data came from, used in errors.
    :return: The media records.
    :raises ValueError: If the JSON root is not a list.
    """
    if not isinstance(data, list):
        # Malformed file content, not a programming error, so ValueError.
        raise ValueError(f"Expected {source} to contain a JSON list.")  # noqa: TRY004
    return data


def fetch_media(session: requests.Session, url: str, timeout: float) -> list[dict]:
    """Download media records from a URL.

    :param session: Reusable requests session.
    :param url: URL of the raw ``media.json`` file.
    :param timeout: Request timeout in seconds.
    :return: Media records.
    :raises requests.RequestException: If the download fails.
    :raises ValueError: If the response is not a JSON list.
    """
    response = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    response.raise_for_status()
    return validate_media(response.json(), source=url)


def snapshot_media(
    session: requests.Session,
    url: str,
    snapshot_path: Path,
    timeout: float,
) -> list[dict]:
    """Return the media list for a snapshot, downloading it if needed.

    An existing snapshot is reused and never modified, so repeated runs on the
    same day analyse the same media list.

    :param session: Reusable requests session.
    :param url: URL of the raw ``media.json`` file.
    :param snapshot_path: Where the snapshot is stored.
    :param timeout: Request timeout in seconds.
    :return: Media records.
    :raises requests.RequestException: If the download fails.
    :raises ValueError: If the media data is not a JSON list.
    """
    if snapshot_path.exists():
        with snapshot_path.open(encoding="utf-8") as handle:
            return validate_media(json.load(handle), source=str(snapshot_path))

    media = fetch_media(session, url, timeout=timeout)
    write_json(snapshot_path, media)
    return media


# --- Step 2: robots.txt rules --------------------------------------------


def normalize_origin(website: str) -> str:
    """Return the scheme and host of a website URL.

    :param website: Website URL from the media list, e.g.
        ``https://www.example.ch/news``. A missing scheme defaults to https.
    :return: Lower-cased origin, e.g. ``https://www.example.ch``.
    :raises ValueError: If the URL has no host.
    """
    website = website.strip()
    parsed = urlparse(website)
    if not parsed.scheme:
        parsed = urlparse("https://" + website)
    if not parsed.netloc:
        raise ValueError(f"Invalid website URL: {website!r}")
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


@dataclass(kw_only=True)
class RobotsResult:
    """What was found when fetching one website's robots.txt.

    Fields are keyword-only so call sites name what they set. The field order
    is the key order in the results JSON.

    :param robots_url: robots.txt URL, if one could be built.
    :param http_status: HTTP status code, if a response arrived.
    :param robots_status: ``found``, ``unavailable`` (non-200 response) or
        ``request_error``.
    :param error: Error message, if any.
    :param agents: For a found file, each bot's ``rule_source`` and ``rules``;
        empty otherwise.
    """

    robots_url: str | None = None
    http_status: int | None = None
    robots_status: str
    error: str | None = None
    agents: dict[str, dict] = field(default_factory=dict)


def fetch_robots(
    session: requests.Session, origin: str, timeout: float
) -> RobotsResult:
    """Fetch one robots.txt file and record the rules for each AI bot.

    Only a ``200`` response counts as ``found``; any other status is
    recorded as ``unavailable``.

    :param session: Reusable requests session.
    :param origin: Website origin from :func:`normalize_origin`.
    :param timeout: Request timeout in seconds.
    :return: Fetch result.
    """
    robots_url = f"{origin}/robots.txt"

    try:
        response = session.get(robots_url, headers=REQUEST_HEADERS, timeout=timeout)
    except requests.RequestException as error:
        return RobotsResult(
            robots_url=robots_url,
            robots_status="request_error",
            error=f"{type(error).__name__}: {error}",
        )

    if response.status_code != 200:
        return RobotsResult(
            robots_url=robots_url,
            http_status=response.status_code,
            robots_status="unavailable",
        )

    groups = parse_robots(response.text)
    agents = {}
    for agent in AI_AGENTS:
        rule_source, rules = rules_for_agent(groups, agent)
        agents[agent] = {
            "rule_source": rule_source,
            "rules": [{"directive": d, "path": p} for d, p in rules],
        }

    return RobotsResult(
        robots_url=robots_url,
        http_status=response.status_code,
        robots_status="found",
        agents=agents,
    )


def collect_all(
    media: list[dict],
    session: requests.Session,
    timeout: float,
    delay: float,
) -> list[dict]:
    """Collect robots.txt rules once for every website in the media list.

    The website (origin) is the unit of analysis. When several outlets share
    an origin, only the first one is used. Records without a usable website
    get no row and are reported on the console.

    :param media: Media records.
    :param session: Reusable requests session.
    :param timeout: Request timeout in seconds.
    :param delay: Pause after each request in seconds.
    :return: One row per origin, in order of first appearance: ``website``
        (the origin), the ``MEDIA_FIELDS`` of the first outlet and the
        :func:`fetch_robots` result.
    """
    seen: set[str] = set()
    rows = []

    for index, item in enumerate(media, start=1):
        website = item.get("website")
        if not website:
            print(f"Skipped {item.get('name')}: no website")
            continue
        try:
            origin = normalize_origin(website)
        except ValueError as error:
            print(f"Skipped {item.get('name')}: {error}")
            continue
        if origin in seen:
            continue
        seen.add(origin)

        print(f"[{index:>3}/{len(media)}] {origin}")
        robots = fetch_robots(session, origin, timeout)
        time.sleep(delay)

        media_fields = {key: item.get(key) for key in MEDIA_FIELDS}
        rows.append({"website": origin} | media_fields | asdict(robots))

    return rows


# --- Step 3: output ------------------------------------------------------


def write_json(path: Path, data: list | dict) -> None:
    """Write data as indented UTF-8 JSON, creating parent folders.

    :param path: Output path.
    :param data: JSON-serializable list or mapping.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def run_collection(
    run_date: date,
    *,
    media_url: str = MEDIA_URL,
    snapshot_dir: Path = SNAPSHOT_DIR,
    results_dir: Path = RESULTS_DIR,
    timeout: float = 15.0,
    delay: float = 0.2,
    overwrite: bool = False,
    session: requests.Session | None = None,
) -> Path:
    """Snapshot the media list, collect robots.txt rules and save them.

    :param run_date: Date used in the snapshot and results file names.
    :param media_url: URL of the raw ``media.json`` file.
    :param snapshot_dir: Folder for media snapshots.
    :param results_dir: Folder for collected results.
    :param timeout: Request timeout in seconds.
    :param delay: Pause after each robots.txt request in seconds.
    :param overwrite: Replace existing results for ``run_date``.
    :param session: Requests session to reuse; a new one is created if omitted.
    :return: Path of the written results file.
    :raises FileExistsError: If results for ``run_date`` exist and
        ``overwrite`` is false.
    :raises requests.RequestException: If the media list cannot be downloaded.
    :raises ValueError: If the media data is not a JSON list.
    """
    results_path = results_dir / f"robots_{run_date.isoformat()}.json"
    if results_path.exists() and not overwrite:
        raise FileExistsError(
            f"{results_path} already exists; use --overwrite to replace it."
        )

    session = session or requests.Session()
    snapshot_path = snapshot_dir / f"media_{run_date.isoformat()}.json"
    media = snapshot_media(session, media_url, snapshot_path, timeout=timeout)
    print(f"Loaded {len(media)} media entries from {snapshot_path}")

    rows = collect_all(media, session, timeout=timeout, delay=delay)

    write_json(
        results_path,
        {
            "metadata": {
                "run_date": run_date.isoformat(),
                "media_source": media_url,
                "snapshot": project_relative(snapshot_path),
                "script": f"scripts/{Path(__file__).name}",
                "user_agent": USER_AGENT,
                "ai_agents": list(AI_AGENTS),
                "media_records": len(media),
                "websites": len(rows),
            },
            "results": rows,
        },
    )

    print("\nrobots.txt status:")
    for status, count in Counter(row["robots_status"] for row in rows).most_common():
        print(f"  {status:<16} {count}")
    print(f"\nResults: {results_path}")
    return results_path


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments.

    :return: Parsed arguments.
    """
    parser = argparse.ArgumentParser(
        description="Collect AI-bot rules from robots.txt files of Swiss media."
    )
    parser.add_argument("--media-url", default=MEDIA_URL, help="raw media.json URL")
    parser.add_argument("--snapshot-dir", type=Path, default=SNAPSHOT_DIR)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument(
        "--overwrite", action="store_true", help="replace today's results"
    )
    parser.add_argument(
        "--timeout", type=float, default=15.0, help="HTTP timeout in seconds"
    )
    parser.add_argument(
        "--delay", type=float, default=0.2, help="pause between requests in seconds"
    )
    return parser.parse_args()


def main() -> None:
    """Run the collection from the command line.

    Expected errors are reported as a message with a non-zero exit code.
    """
    args = parse_args()
    try:
        run_collection(
            date.today(),
            media_url=args.media_url,
            snapshot_dir=args.snapshot_dir,
            results_dir=args.results_dir,
            timeout=args.timeout,
            delay=args.delay,
            overwrite=args.overwrite,
        )
    except (FileExistsError, ValueError, requests.RequestException) as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
