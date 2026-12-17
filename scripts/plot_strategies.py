"""Draw the article charts from a ``strategy_<date>.csv`` file.

To change how the charts look, edit the SETTINGS block below: all display
text (German), colours, sizes and output formats are there. Each chart is
one function further down that only reads those settings.

Charts (saved to ``analysis/figures/<date>/``):

1. ``strategien``: how many websites follow each policy strategy.
2. ``bots``: how often each AI bot is blocked, partly blocked or allowed.
3. ``coverage``: how many of the AI bots each website names.
4. ``cross table``: handling of training bots against search bots.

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
from matplotlib import font_manager
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from ai_agents import AI_AGENTS
from paths import PROJECT_ROOT, RESULTS_DIR

# ============================== SETTINGS ===================================
# Edit freely. Dictionary order is the plot order (top to bottom).

STRATEGY_LABELS = {
    "blocks_training_and_search": "Blockiert Training und Suche",
    "blocks_training": "Blockiert Training",
    "blocks_search_only": "Blockiert nur Suche",
    "other_ai_rules": "Andere Regeln",
    "no_ai_rules": "Keine Regeln für diese Bots",
    "not_analyzable": "Keine robots.txt",
}
# One colour family, same meaning in both charts.
BLOCKED_COLOR = "#1757ac"
PARTLY_BLOCKED_COLOR = "#84b9f3"
NOT_BLOCKED_COLOR = "#c8c8c8"
STRATEGY_COLORS = {
    "blocks_training_and_search": BLOCKED_COLOR,
    "blocks_training": BLOCKED_COLOR,
    "blocks_search_only": BLOCKED_COLOR,
    "other_ai_rules": NOT_BLOCKED_COLOR,
    "no_ai_rules": NOT_BLOCKED_COLOR,
    "not_analyzable": NOT_BLOCKED_COLOR,
}

ACCESS_LABELS = {
    "blocked_all": "Ganz blockiert",
    "partially_blocked": "Teilweise blockiert",
    "allowed": "Ausdrücklich erlaubt",
}
ACCESS_COLORS = {
    "blocked_all": BLOCKED_COLOR,
    "partially_blocked": PARTLY_BLOCKED_COLOR,
    "allowed": NOT_BLOCKED_COLOR,
}

PURPOSE_LABELS = {
    "training": "Training",
    "retrieval": "Suche",
    "user_triggered": "Nutzeranfrage",
    "dataset": "Datensatz",
}

TITLES = {
    "strategien": "Wie Schweizer Medien-Websites mit LLM-Crawlern umgehen",
    "bots": "Umgang mit Crawlern nach Anbieter und Zweck",
    "coverage": "Wie viele der {bots} Bots die Medien-Websites nennen",
    "cross table": "Trainings- und Suchbots im Vergleich",
}
# Coverage bins: label and the number of named bots it includes.
COVERAGE_BINS = {
    "0": range(1),
    "1–3": range(1, 4),
    "4–6": range(4, 7),
    "7–9": range(7, 10),
    "10": range(10, 11),
}
GROUP_LABELS = {
    "blocked": "Alle genannten\ngesperrt",
    "mixed": "Teilweise /\ngemischt",
    "none": "Keine Regel",
}
STRATEGY_LEGEND = {
    BLOCKED_COLOR: "Mindestens ein Trainings- oder Suchbot ganz gesperrt",
    NOT_BLOCKED_COLOR: "Kein Trainings- oder Suchbot ganz gesperrt",
}
SOURCE_NOTE = "Quelle: robots.txt von {n} Schweizer Medien-Websites, Stand {date}"

FIGSIZES = {
    "strategien": (8, 4.5),
    "bots": (10, 7.5),
    "coverage": (8, 4.5),
    "cross table": (8, 4.5),
}
# The first installed family wins.
FONT_FAMILY = ["Montserrat", "DejaVu Sans"]
FONT_SIZE = 10
TITLE_SIZE = 13
TEXT_COLOR = "#333333"
MUTED_COLOR = "#6b6b6b"
GRID_COLOR = "#e6e6e6"
BAR_HEIGHT = 0.6
PROVIDER_GAP = 0.5  # extra space before each provider group, in bar rows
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


def available_fonts(families: list[str]) -> list[str]:
    """Keep the font families installed on this computer.

    :param families: Font family names in order of preference.
    :return: The installed ones, in the same order.
    """
    installed = {font.name for font in font_manager.fontManager.ttflist}
    return [family for family in families if family in installed]


def new_figure(name: str, rows: list[dict], date: str) -> tuple[Figure, Axes]:
    """Create a figure with the title on top and source note below.

    :param name: Chart name, a key of ``TITLES``.
    :param rows: Rows shown in the chart (for the website count).
    :param date: Collection date for the source note.
    :return: The figure and its axes.
    """
    figure, ax = plt.subplots(figsize=FIGSIZES[name])
    height = figure.get_figheight()  # inches, so spacing fits every chart
    figure.text(
        0.01,
        1 - 0.1 / height,
        TITLES[name].format(bots=len(AI_AGENTS)),
        va="top",
        fontsize=TITLE_SIZE,
        fontweight="bold",
        color=TEXT_COLOR,
    )
    figure.text(
        0.01,
        0.08 / height,
        SOURCE_NOTE.format(n=len(rows), date=german_date(date)),
        fontsize=FONT_SIZE - 2,
        color=MUTED_COLOR,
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
    ax.set_xlim(0, max(values) * 1.2)
    ax.xaxis.set_visible(False)  # every bar is labelled
    ax.grid(visible=False)
    ax.spines["bottom"].set_visible(False)
    height = figure.get_figheight()
    figure.legend(
        handles=[
            Patch(color=color, label=label) for color, label in STRATEGY_LEGEND.items()
        ],
        loc="lower left",
        bbox_to_anchor=(0, 0.3 / height),
        frameon=False,
        labelcolor=TEXT_COLOR,
    )
    figure.tight_layout(rect=(0, 0.18, 1, 0.9))
    return figure


def bot_positions(agents: dict[str, dict]) -> tuple[dict, dict]:
    """Place the bots as bar rows, grouped under a header per provider.

    :param agents: Bots as in ``AI_AGENTS``, listed provider by provider.
    :return: Row position per provider header and per bot.
    """
    headers: dict[str, float] = {}
    positions: dict[str, float] = {}
    row = 0.0
    for agent, info in agents.items():
        if info["provider"] not in headers:
            row += PROVIDER_GAP if headers else 0
            headers[info["provider"]] = row
            row += 1
        positions[agent] = row
        row += 1
    return headers, positions


def plot_bots(rows: list[dict], date: str) -> Figure:
    """Chart 2: explicit access per bot, as stacked bars.

    :param rows: Rows from :func:`load_rows`.
    :param date: Collection date for the source note.
    :return: The figure.
    """
    counts = count_bot_access(rows)
    figure, ax = new_figure("bots", rows, date)
    headers, positions = bot_positions(AI_AGENTS)
    rows_y = [positions[agent] for agent in counts]

    left = [0] * len(counts)
    for access, label in ACCESS_LABELS.items():
        values = [counts[agent][access] for agent in counts]
        bars = ax.barh(
            rows_y,
            values,
            left=left,
            height=BAR_HEIGHT,
            color=ACCESS_COLORS[access],
            edgecolor="white",
            linewidth=1,
            label=label,
        )
        ax.bar_label(
            bars,
            labels=[str(v) if v else "" for v in values],
            label_type="center",
            color="white" if access == "blocked_all" else TEXT_COLOR,
            fontsize=FONT_SIZE - 2,
        )
        left = [a + b for a, b in zip(left, values, strict=True)]

    bot_labels = {
        positions[agent]: f"{agent} · "
        + ", ".join(PURPOSE_LABELS[p] for p in AI_AGENTS[agent]["purposes"])
        for agent in counts
    }
    ticks = sorted(
        [(y, provider) for provider, y in headers.items()] + list(bot_labels.items())
    )
    ax.set_yticks([y for y, _ in ticks], labels=[label for _, label in ticks])
    for tick_label in ax.get_yticklabels():
        if tick_label.get_text() in headers:
            tick_label.set_fontweight("bold")

    ax.invert_yaxis()
    ax.set_xlim(0, max(left) * 1.02)
    ax.xaxis.set_visible(False)  # segments are labelled
    ax.grid(visible=False)
    ax.spines["bottom"].set_visible(False)
    height = figure.get_figheight()
    figure.legend(
        loc="lower left",
        bbox_to_anchor=(0, 0.3 / height),
        ncol=3,
        frameon=False,
        labelcolor=TEXT_COLOR,
    )
    figure.subplots_adjust(
        left=0.27, right=0.98, top=1 - 0.5 / height, bottom=0.7 / height
    )
    return figure


def count_coverage(rows: list[dict]) -> dict[str, int]:
    """Count websites by how many AI bots their robots.txt names.

    Websites without a robots.txt count as naming none.

    :param rows: Rows from :func:`load_rows`.
    :return: Number of websites per bin of ``COVERAGE_BINS``.
    """
    named = [sum(bool(row[agent]) for agent in AI_AGENTS) for row in rows]
    return {
        label: sum(number in numbers for number in named)
        for label, numbers in COVERAGE_BINS.items()
    }


def group_status(row: dict, agents: list[str]) -> str:
    """Summarise how one website treats a group of bots.

    :param row: One row from :func:`load_rows`.
    :param agents: Bots in the group.
    :return: ``none`` if no bot of the group is named, ``blocked`` if every
        named one is ``blocked_all``, otherwise ``mixed``.
    """
    named = [row[agent] for agent in agents if row[agent]]
    if not named:
        return "none"
    return "blocked" if all(a == "blocked_all" for a in named) else "mixed"


def count_cross_table(rows: list[dict]) -> dict[str, dict[str, int]]:
    """Cross the handling of training bots with that of search bots.

    The groups follow the purposes in ``AI_AGENTS``: "search" is
    ``retrieval`` and ``user_triggered``. Unlike in the strategy labels, a
    training bot (``Google-Extended``) does not also count as a search bot,
    so blocking it alone does not look like blocking search.

    :param rows: Rows from :func:`load_rows`.
    :return: Count per training status and search status.
    """
    training = [a for a, i in AI_AGENTS.items() if "training" in i["purposes"]]
    search = [
        a
        for a, i in AI_AGENTS.items()
        if a not in training and {"retrieval", "user_triggered"} & set(i["purposes"])
    ]
    pairs = Counter(
        (group_status(row, training), group_status(row, search)) for row in rows
    )
    return {t: {s: pairs[t, s] for s in GROUP_LABELS} for t in GROUP_LABELS}


def plot_coverage(rows: list[dict], date: str) -> Figure:
    """Chart 3: number of websites per coverage bin.

    :param rows: Rows from :func:`load_rows`.
    :param date: Collection date for the source note.
    :return: The figure.
    """
    counts = count_coverage(rows)
    figure, ax = new_figure("coverage", rows, date)
    bars = ax.bar(
        list(counts),
        list(counts.values()),
        width=0.7,
        color=[NOT_BLOCKED_COLOR] + [BLOCKED_COLOR] * (len(counts) - 1),
    )
    ax.bar_label(
        bars,
        labels=[
            f"{v} ({v / len(rows):.0%})".replace("%", " %") for v in counts.values()
        ],
        padding=3,
        color=TEXT_COLOR,
    )
    ax.set_xlabel("Anzahl genannter Bots")
    ax.yaxis.set_visible(False)  # every bar is labelled
    ax.grid(visible=False)
    figure.tight_layout(rect=(0, 0.05, 1, 0.9))
    return figure


def plot_cross_table(rows: list[dict], date: str) -> Figure:
    """Chart 4: training bots against search bots, as a shaded table.

    :param rows: Rows from :func:`load_rows`.
    :param date: Collection date for the source note.
    :return: The figure.
    """
    table = count_cross_table(rows)
    values = [list(row.values()) for row in table.values()]
    figure, ax = new_figure("cross table", rows, date)
    highest = max(map(max, values)) or 1
    # The darkest cell stays light enough for dark text.
    ax.imshow(values, cmap="Blues", vmin=0, vmax=highest * 2, aspect="auto")
    for y, row in enumerate(values):
        for x, value in enumerate(row):
            ax.text(x, y, str(value), ha="center", va="center", fontsize=TITLE_SIZE)

    labels = list(GROUP_LABELS.values())
    ax.set_xticks(range(len(labels)), labels=labels)
    ax.set_yticks(range(len(labels)), labels=labels)
    ax.xaxis.tick_top()
    ax.xaxis.set_label_position("top")
    ax.set_xlabel("Suchbots", fontweight="bold", labelpad=10)
    ax.set_ylabel("Trainingsbots", fontweight="bold", color=TEXT_COLOR)
    ax.grid(visible=False)
    ax.spines["bottom"].set_visible(False)
    figure.tight_layout(rect=(0, 0.05, 1, 0.9))
    return figure


CHARTS = {
    "coverage": plot_coverage,
    "cross table": plot_cross_table,
    "strategien": plot_strategies,
    "bots": plot_bots,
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

    fonts = available_fonts(FONT_FAMILY)
    if FONT_FAMILY[0] not in fonts:
        print(f"Warning: {FONT_FAMILY[0]} is not installed, using a fallback font.")
    plt.rcParams.update(
        {
            "font.family": fonts,
            "font.size": FONT_SIZE,
            "text.color": TEXT_COLOR,
        }
    )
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
