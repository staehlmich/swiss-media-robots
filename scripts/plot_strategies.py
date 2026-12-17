"""Draw the article charts from a ``strategy_<date>.csv`` file.

To change how the charts look, edit the SETTINGS block below: all display
text (German), colours, sizes and output formats are there. Each chart is
one function further down that only reads those settings.

Charts (saved to ``analysis/figures/<date>/``):

1. ``strategien``: how many websites follow each policy strategy.
2. ``bots``: how often each AI bot is blocked, partly blocked or allowed.
3. ``sprachregionen``: strategy shares per language region.

Usage::

    python scripts/plot_strategies.py [data/results/strategy_<date>.csv] [--show]
"""

import argparse
import csv
import sys
from collections import Counter
from datetime import date as Date
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from ai_agents import AI_AGENTS
from paths import PROJECT_ROOT, RESULTS_DIR

# ============================== SETTINGS ===================================
# Edit freely. Dictionary order is the plot order (top to bottom).

STRATEGY_LABELS = {
    "blocks_training_and_search": "Blockiert Training und Suche",
    "blocks_training": "Blockiert Training",
    "blocks_search_only": "Blockiert nur Suche",
    "other_ai_rules": "Andere KI-Regeln",
    "no_ai_rules": "Keine KI-Regeln",
    "not_analyzable": "Keine robots.txt",
}
# Checked for colour-blind safety; greys mark "no policy".
STRATEGY_COLORS = {
    "blocks_training_and_search": "#257de0",
    "blocks_training": "#00b894",
    "blocks_search_only": "#f47230",
    "other_ai_rules": "#6a4ce2",
    "no_ai_rules": "#b3b3b3",
    "not_analyzable": "#e0e0e0",
}

ACCESS_LABELS = {
    "blocked_all": "Ganz blockiert",
    "partially_blocked": "Teilweise blockiert",
    "allowed": "Ausdrücklich erlaubt",
}
ACCESS_COLORS = {
    "blocked_all": "#1757ac",
    "partially_blocked": "#84b9f3",
    "allowed": "#c8c8c8",
}

PURPOSE_LABELS = {
    "training": "Training",
    "retrieval": "Suche",
    "user_triggered": "Nutzeranfrage",
    "dataset": "Datensatz",
}

LANGUAGE_LABELS = {
    "de": "Deutsch",
    "fr": "Französisch",
    "it": "Italienisch",
    "multi": "Mehrsprachig",
}

TITLES = {
    "strategien": "Wie Schweizer Medien-Websites mit KI-Crawlern umgehen",
    "bots": "Welche KI-Crawler ausgesperrt werden",
    "sprachregionen": "KI-Strategien nach Sprachregion",
}
AXIS_LABELS = {
    "strategien": "Anzahl Websites",
    "bots": "Anzahl Websites, die den Crawler nennen (von {found} mit robots.txt)",
    "sprachregionen": "Anteil Websites (%)",
}
SOURCE_NOTE = "Quelle: robots.txt von {n} Schweizer Medien-Websites, Stand {date}"

FIGSIZE = (8, 4.5)
FONT_SIZE = 10
TEXT_COLOR = "#333333"
GRID_COLOR = "#e6e6e6"
BAR_HEIGHT = 0.6
MIN_LABEL_SHARE = 8  # hide segment labels below this share (%) to avoid clutter
FORMATS = ("png", "svg")
DPI = 200
OUTPUT_DIR = PROJECT_ROOT / "analysis" / "figures"

# ===========================================================================


def load_rows(path: Path) -> list[dict]:
    """Read a ``strategy_<date>.csv`` file.

    :param path: CSV written by ``classify_robots.py``.
    :return: One dict per website.
    """
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def latest_strategy_csv(results_dir: Path) -> Path:
    """Find the newest ``strategy_<date>.csv``.

    :param results_dir: Folder with classification results.
    :return: Path of the newest strategy CSV.
    :raises FileNotFoundError: If there is none.
    """
    candidates = sorted(results_dir.glob("strategy_*.csv"))
    if not candidates:
        raise FileNotFoundError(
            f"No strategy_<date>.csv in {results_dir}; run classify_robots.py first."
        )
    return candidates[-1]


def count_strategies(rows: list[dict]) -> dict[str, int]:
    """Count websites per strategy, in the order of ``STRATEGY_LABELS``.

    :param rows: Rows from :func:`load_rows`.
    :return: Count per strategy, including strategies with zero websites.
    :raises ValueError: If a row has a strategy missing from
        ``STRATEGY_LABELS``.
    """
    counts = Counter(row["policy_strategy"] for row in rows)
    if unknown := set(counts) - set(STRATEGY_LABELS):
        raise ValueError(f"Add these strategies to STRATEGY_LABELS: {unknown}")
    return {strategy: counts[strategy] for strategy in STRATEGY_LABELS}


def count_bot_access(rows: list[dict]) -> dict[str, dict[str, int]]:
    """Count the explicit access each bot gets, per access category.

    :param rows: Rows from :func:`load_rows`.
    :return: For each bot in ``AI_AGENTS``, the number of websites per
        ``ACCESS_LABELS`` category. Websites not naming the bot are not
        counted.
    """
    return {
        agent: {
            access: sum(row[agent] == access for row in rows)
            for access in ACCESS_LABELS
        }
        for agent in AI_AGENTS
    }


def german_date(iso_date: str) -> str:
    """Format an ISO date the German way, e.g. ``9.12.2026``.

    :param iso_date: Date such as ``2026-12-09``.
    :return: Day, month and year without leading zeros.
    :raises ValueError: If ``iso_date`` is not an ISO date.
    """
    day = Date.fromisoformat(iso_date)
    return f"{day.day}.{day.month}.{day.year}"


def language_group(language: str) -> str:
    """Map a ``language`` value to a key of ``LANGUAGE_LABELS``.

    :param language: Value such as ``de`` or ``de/fr``.
    :return: ``multi`` for several languages, ``unknown`` for an empty
        value, otherwise the language code.
    """
    if not language:
        return "unknown"
    return "multi" if "/" in language else language


def style_axes(ax: Axes) -> None:
    """Apply the shared minimal style: light vertical grid, no box.

    :param ax: Axes to style.
    """
    ax.set_axisbelow(True)
    ax.grid(axis="x", color=GRID_COLOR, linewidth=0.8)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID_COLOR)
    ax.tick_params(colors=TEXT_COLOR, length=0)
    ax.xaxis.label.set_color(TEXT_COLOR)


def new_figure(name: str, rows: list[dict], date: str) -> tuple[Figure, Axes]:
    """Create a figure with title and source note.

    :param name: Chart name, a key of ``TITLES``.
    :param rows: Rows shown in the chart (for the website count).
    :param date: Collection date for the source note.
    :return: The figure and its axes.
    """
    figure, ax = plt.subplots(figsize=FIGSIZE)
    figure.suptitle(
        TITLES[name], x=0.01, ha="left", fontweight="bold", color=TEXT_COLOR
    )
    figure.text(
        0.01,
        0.01,
        SOURCE_NOTE.format(n=len(rows), date=german_date(date)),
        fontsize=FONT_SIZE - 2,
        color="#777777",
    )
    style_axes(ax)
    return figure, ax


def plot_strategies(rows: list[dict], date: str) -> Figure:
    """Chart 1: number of websites per strategy.

    :param rows: Rows from :func:`load_rows`.
    :param date: Collection date for the source note.
    :return: The figure.
    """
    counts = count_strategies(rows)
    figure, ax = new_figure("strategien", rows, date)
    labels = [STRATEGY_LABELS[s] for s in counts]
    values = list(counts.values())

    bars = ax.barh(
        labels,
        values,
        height=BAR_HEIGHT,
        color=[STRATEGY_COLORS[s] for s in counts],
    )
    total = sum(values)
    ax.bar_label(
        bars,
        labels=[f"{v} ({v / total:.0%})".replace("%", " %") for v in values],
        padding=4,
        color=TEXT_COLOR,
    )
    ax.invert_yaxis()
    ax.set_xlabel(AXIS_LABELS["strategien"])
    ax.set_xlim(0, max(values) * 1.2)
    figure.tight_layout(rect=(0, 0.04, 1, 1))
    return figure


def plot_bots(rows: list[dict], date: str) -> Figure:
    """Chart 2: explicit access per bot, as stacked bars.

    :param rows: Rows from :func:`load_rows`.
    :param date: Collection date for the source note.
    :return: The figure.
    """
    counts = count_bot_access(rows)
    found = sum(row["policy_strategy"] != "not_analyzable" for row in rows)
    figure, ax = new_figure("bots", rows, date)
    labels = [
        f"{agent} · "
        + ", ".join(PURPOSE_LABELS[p] for p in AI_AGENTS[agent]["purposes"])
        for agent in counts
    ]

    left = [0] * len(counts)
    for access, label in ACCESS_LABELS.items():
        values = [counts[agent][access] for agent in counts]
        bars = ax.barh(
            labels,
            values,
            left=left,
            height=BAR_HEIGHT,
            color=ACCESS_COLORS[access],
            edgecolor="white",
            linewidth=1,
            label=label,
        )
        text_color = "white" if access == "blocked_all" else TEXT_COLOR
        ax.bar_label(
            bars,
            labels=[str(v) if v >= 3 else "" for v in values],
            label_type="center",
            color=text_color,
            fontsize=FONT_SIZE - 1,
        )
        left = [a + b for a, b in zip(left, values, strict=True)]

    ax.invert_yaxis()
    # Axis ends just past the longest bar; the axis label names the total.
    ax.set_xlim(0, max(left) * 1.1)
    ax.set_xlabel(AXIS_LABELS["bots"].format(found=found))
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.16),
        ncol=3,
        frameon=False,
        labelcolor=TEXT_COLOR,
    )
    figure.tight_layout(rect=(0, 0.04, 1, 1))
    return figure


def plot_language_regions(rows: list[dict], date: str) -> Figure:
    """Chart 3: strategy shares per language region, as 100 % stacked bars.

    :param rows: Rows from :func:`load_rows`.
    :param date: Collection date for the source note.
    :return: The figure.
    """
    groups = [
        g
        for g in LANGUAGE_LABELS
        if any(language_group(r["language"]) == g for r in rows)
    ]
    counts = {
        g: count_strategies([r for r in rows if language_group(r["language"]) == g])
        for g in groups
    }
    figure, ax = new_figure("sprachregionen", rows, date)
    labels = [f"{LANGUAGE_LABELS[g]}\n(n = {sum(counts[g].values())})" for g in groups]

    left = [0.0] * len(groups)
    for strategy, label in STRATEGY_LABELS.items():
        shares = [100 * counts[g][strategy] / sum(counts[g].values()) for g in groups]
        bars = ax.barh(
            labels,
            shares,
            left=left,
            height=BAR_HEIGHT,
            color=STRATEGY_COLORS[strategy],
            edgecolor="white",
            linewidth=1,
            label=label,
        )
        ax.bar_label(
            bars,
            labels=[
                str(counts[g][strategy]) if share >= MIN_LABEL_SHARE else ""
                for g, share in zip(groups, shares, strict=True)
            ],
            label_type="center",
            color="white"
            if strategy in {"blocks_training_and_search", "other_ai_rules"}
            else TEXT_COLOR,
            fontsize=FONT_SIZE - 1,
        )
        left = [a + b for a, b in zip(left, shares, strict=True)]

    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel(AXIS_LABELS["sprachregionen"])
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.18),
        ncol=3,
        frameon=False,
        labelcolor=TEXT_COLOR,
    )
    figure.tight_layout(rect=(0, 0.04, 1, 1))
    return figure


CHARTS = {
    "strategien": plot_strategies,
    "bots": plot_bots,
    "sprachregionen": plot_language_regions,
}


def save(figure: Figure, name: str, out_dir: Path) -> None:
    """Save a figure in every format of ``FORMATS``.

    :param figure: Figure to save.
    :param name: File name without extension.
    :param out_dir: Output folder; created if missing.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    for extension in FORMATS:
        path = out_dir / f"{name}.{extension}"
        figure.savefig(path, dpi=DPI, bbox_inches="tight")
        print(f"Saved {path}")


def main() -> None:
    """Draw all charts from the command line.

    Expected errors are reported as a message with a non-zero exit code.
    """
    parser = argparse.ArgumentParser(description="Draw the article charts.")
    parser.add_argument(
        "csv",
        type=Path,
        nargs="?",
        help="strategy_<date>.csv (default: newest in data/results)",
    )
    parser.add_argument("--show", action="store_true", help="also open the charts")
    args = parser.parse_args()

    plt.rcParams.update({"font.size": FONT_SIZE, "text.color": TEXT_COLOR})
    try:
        csv_path = args.csv or latest_strategy_csv(RESULTS_DIR)
        rows = load_rows(csv_path)
        date = csv_path.stem.removeprefix("strategy_")
        print(f"Drawing charts from {csv_path}")
        for name, chart in CHARTS.items():
            save(chart(rows, date), name, OUTPUT_DIR / date)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Error: {error}")

    if args.show:
        plt.show()


if __name__ == "__main__":
    main()
