"""Classify the collected robots.txt rules into AI policy strategies.

This script runs offline. It reads a results file written by
``collect_robots.py`` and adds the interpretation used in the analysis.

Pipeline (in the order :func:`run_classification` calls it):

1. :func:`load_results` reads ``data/results/robots_<date>.json`` (by
   default the newest one, found by :func:`latest_results`).
2. :func:`classify_row` handles each website:

   a. Only bots the robots.txt names **explicitly** are considered;
      ``User-agent: *`` rules are not counted as an AI policy.
   b. :func:`classify_access` turns each named bot's rules into
      ``blocked_all``, ``partially_blocked`` or ``allowed``.
   c. :func:`classify_strategy` turns those values into one label,
      using the bot purposes in ``ai_agents.AI_AGENTS``.

3. The labels go to ``data/results/strategy_<date>.csv``, and how they were
   made goes to ``strategy_<date>.meta.json``.

Usage::

    python scripts/classify_robots.py [data/results/robots_<date>.json] [--overwrite]
"""

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from ai_agents import AI_AGENTS
from paths import RESULTS_DIR, project_relative

WEBSITE_FIELDS = ("website", "canton", "language")
CSV_FIELDS = [*WEBSITE_FIELDS, "policy_strategy", *AI_AGENTS]


def latest_results(results_dir: Path) -> Path:
    """Find the newest results file written by ``collect_robots.py``.

    The ISO date in ``robots_<date>.json`` makes name order equal to date
    order.

    :param results_dir: Folder with collected results.
    :return: Path of the newest ``robots_<date>.json``.
    :raises FileNotFoundError: If the folder holds no results file.
    """
    candidates = sorted(results_dir.glob("robots_*.json"))
    if not candidates:
        raise FileNotFoundError(
            f"No robots_<date>.json in {results_dir}; run collect_robots.py first."
        )
    return candidates[-1]


def load_results(path: Path) -> dict:
    """Read a results file written by ``collect_robots.py``.

    :param path: Path to ``robots_<date>.json``.
    :return: Decoded file with ``metadata`` and ``results``.
    :raises ValueError: If the file is not valid JSON or lacks
        ``metadata``/``results``.
    """
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)

    if not isinstance(payload, dict) or not {"metadata", "results"} <= payload.keys():
        raise ValueError(f"{path} is not a collect_robots results file.")
    return payload


def classify_access(rules: list[dict]) -> str:
    """Classify the access a bot gets from its rules.

    This is a summary, not a full RFC 9309 matcher:

    - ``blocked_all``: ``Disallow: /``. ``Allow`` exceptions for a few
      pages (e.g. ``Allow: /$`` for the homepage) do not change this.
    - ``partially_blocked``: any other non-empty ``Disallow``.
    - ``allowed``: no non-empty ``Disallow`` (an empty one allows all).

    ``Allow: /`` cancels ``Disallow: /``, because on equal paths the
    ``Allow`` rule wins.

    :param rules: Rules as ``{"directive", "path"}`` mappings.
    :return: Access category.
    """
    allow_paths = [r["path"] for r in rules if r["directive"] == "allow" and r["path"]]
    disallow_paths = [
        r["path"] for r in rules if r["directive"] == "disallow" and r["path"]
    ]
    if "/" in allow_paths:
        disallow_paths = [path for path in disallow_paths if path != "/"]

    if "/" in disallow_paths:
        return "blocked_all"
    if disallow_paths:
        return "partially_blocked"
    return "allowed"


def classify_strategy(explicit_access: dict[str, str]) -> str:
    """Assign one policy strategy from the bots a website names.

    A purpose counts as blocked when at least one named bot with that purpose
    is ``blocked_all``. A bot can have several purposes (``Google-Extended``
    has both ``training`` and ``retrieval``). "Search" means ``retrieval``
    and ``user_triggered`` together. ``dataset`` (CCBot) is not counted.

    The first matching label wins:

    - ``no_ai_rules``: no configured bot is named.
    - ``blocks_training_and_search``: ``training``, ``retrieval`` and
      ``user_triggered`` are all blocked.
    - ``blocks_training``: ``training`` is blocked, search not fully.
    - ``blocks_search_only``: ``retrieval`` or ``user_triggered`` is
      blocked, ``training`` is not.
    - ``other_ai_rules``: bots are named, but none of the above applies
      (e.g. only partial blocks, explicit allows, or only CCBot blocked).

    :param explicit_access: Access category per explicitly named bot.
    :return: Strategy label.
    """
    if not explicit_access:
        return "no_ai_rules"

    blocked = {
        purpose
        for agent, access in explicit_access.items()
        if access == "blocked_all"
        for purpose in AI_AGENTS[agent]["purposes"]
    }
    search = {"retrieval", "user_triggered"}

    if {"training"} | search <= blocked:
        return "blocks_training_and_search"
    if "training" in blocked:
        return "blocks_training"
    if search & blocked:
        return "blocks_search_only"
    return "other_ai_rules"


def classify_row(row: dict) -> dict:
    """Build the CSV row for one website.

    :param row: Collected row from the results file.
    :return: Row with ``website``, ``canton``, ``language``,
        ``policy_strategy`` and one column per bot holding its explicit
        access (empty if the bot is not named).
    :raises ValueError: If a found robots.txt lacks a configured bot, which
        means the file was collected with a different bot list.
    """
    output = {field: row.get(field) for field in WEBSITE_FIELDS}
    output |= dict.fromkeys(AI_AGENTS, "")

    if row["robots_status"] != "found":
        output["policy_strategy"] = "not_analyzable"
        return output

    explicit_access = {}
    for agent in AI_AGENTS:
        if agent not in row["agents"]:
            raise ValueError(f"{row.get('website')}: no collected data for {agent}.")
        collected = row["agents"][agent]
        if collected["rule_source"] == "explicit":
            explicit_access[agent] = classify_access(collected["rules"])

    output |= explicit_access
    output["policy_strategy"] = classify_strategy(explicit_access)
    return output


def write_csv(path: Path, rows: list[dict]) -> None:
    """Write the classified rows as UTF-8 CSV.

    :param path: Output path.
    :param rows: Rows from :func:`classify_row`.
    """
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def print_summary(rows: list[dict]) -> None:
    """Print the strategy counts and how often each bot is named or blocked.

    :param rows: Rows from :func:`classify_row`.
    """
    print("Policy strategies:")
    for strategy, count in Counter(r["policy_strategy"] for r in rows).most_common():
        print(f"  {strategy:<48} {count}")

    print("\nExplicitly named bots:")
    for agent, info in AI_AGENTS.items():
        named = sum(1 for r in rows if r[agent])
        blocked = sum(1 for r in rows if r[agent] == "blocked_all")
        purposes = ",".join(info["purposes"])
        print(f"  {agent:<18} named={named:>3}  blocked_all={blocked:>3}  {purposes}")


def run_classification(
    results_path: Path,
    classified_on: date,
    *,
    overwrite: bool = False,
) -> Path:
    """Classify a results file and write the strategy CSV and its metadata.

    The output files sit next to ``results_path`` and use the collection date
    from its metadata.

    :param results_path: Results file from ``collect_robots.py``.
    :param classified_on: Date recorded as the classification date.
    :param overwrite: Replace existing output files.
    :return: Path of the written CSV.
    :raises FileExistsError: If an output file exists and ``overwrite`` is
        false.
    :raises ValueError: If the results file is malformed.
    """
    payload = load_results(results_path)
    metadata = payload["metadata"]
    collection_date = metadata["run_date"]
    csv_path = results_path.parent / f"strategy_{collection_date}.csv"
    meta_path = results_path.parent / f"strategy_{collection_date}.meta.json"

    if not overwrite:
        for path in (csv_path, meta_path):
            if path.exists():
                raise FileExistsError(
                    f"{path} already exists; use --overwrite to replace it."
                )

    rows = [classify_row(row) for row in payload["results"]]
    write_csv(csv_path, rows)
    with meta_path.open("w", encoding="utf-8") as handle:
        json.dump(
            {
                "classified_on": classified_on.isoformat(),
                "collection_date": collection_date,
                "source_results": project_relative(results_path),
                "snapshot": metadata.get("snapshot"),
                "media_records": metadata.get("media_records"),
                "websites": metadata.get("websites"),
                "script": f"scripts/{Path(__file__).name}",
            },
            handle,
            ensure_ascii=False,
            indent=2,
        )

    print_summary(rows)
    print(f"\nCSV:      {csv_path}\nMetadata: {meta_path}")
    return csv_path


def main() -> None:
    """Run the classification from the command line.

    Expected errors are reported as a message with a non-zero exit code.
    """
    parser = argparse.ArgumentParser(
        description="Classify collected robots.txt rules into AI policy strategies."
    )
    parser.add_argument(
        "results",
        type=Path,
        nargs="?",
        help="robots_<date>.json to classify (default: newest in data/results)",
    )
    parser.add_argument(
        "--overwrite", action="store_true", help="replace existing output"
    )
    args = parser.parse_args()

    try:
        results_path = args.results or latest_results(RESULTS_DIR)
        print(f"Classifying {results_path}\n")
        run_classification(results_path, date.today(), overwrite=args.overwrite)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
