"""Tests for the data helpers and charts in ``plot_strategies``."""

from pathlib import Path

import matplotlib
import pytest

matplotlib.use("Agg")  # no windows during tests

from matplotlib.figure import Figure  # noqa: E402
from matplotlib.text import Text  # noqa: E402

import plot_strategies  # noqa: E402
from ai_agents import AI_AGENTS  # noqa: E402


def make_row(strategy: str, language: str = "de", **access: str) -> dict:
    """Build one row as found in ``strategy_<date>.csv``.

    :param strategy: ``policy_strategy`` value.
    :param language: ``language`` value.
    :param access: Explicit access per bot; other bots stay empty.
    :return: CSV row as read by :class:`csv.DictReader`.
    """
    row = {"website": "https://x.ch", "canton": "ZH", "language": language}
    row["policy_strategy"] = strategy
    row |= {agent: access.get(agent.replace("-", "_"), "") for agent in AI_AGENTS}
    return row


ROWS = [
    make_row("blocks_training", GPTBot="blocked_all", CCBot="partially_blocked"),
    make_row("blocks_training", "fr", GPTBot="blocked_all"),
    make_row("no_ai_rules", "de/fr"),
    make_row("other_ai_rules", "it", GPTBot="allowed"),
    make_row("not_analyzable"),
]


def test_count_strategies_keeps_plot_order_and_empty_categories() -> None:
    counts = plot_strategies.count_strategies(ROWS)

    assert list(counts) == list(plot_strategies.STRATEGY_LABELS)
    assert counts["blocks_training"] == 2
    assert counts["blocks_training_and_search"] == 0


def test_count_strategies_rejects_unknown_label() -> None:
    with pytest.raises(ValueError, match="unknown_label"):
        plot_strategies.count_strategies([make_row("unknown_label")])


def test_count_bot_access_counts_explicit_values_per_bot() -> None:
    counts = plot_strategies.count_bot_access(ROWS)

    assert list(counts) == list(AI_AGENTS)
    assert counts["GPTBot"] == {
        "blocked_all": 2,
        "partially_blocked": 0,
        "allowed": 1,
    }
    assert counts["CCBot"]["partially_blocked"] == 1


def test_latest_strategy_csv_picks_newest(tmp_path: Path) -> None:
    for name in ("strategy_2026-11-13.csv", "strategy_2026-12-09.csv"):
        (tmp_path / name).write_text("", encoding="utf-8")
    (tmp_path / "strategy_2026-12-30.meta.json").write_text("{}", encoding="utf-8")

    assert plot_strategies.latest_strategy_csv(tmp_path) == (
        tmp_path / "strategy_2026-12-09.csv"
    )


def test_latest_strategy_csv_raises_when_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        plot_strategies.latest_strategy_csv(tmp_path)


@pytest.mark.parametrize(
    "chart",
    [plot_strategies.plot_strategies, plot_strategies.plot_bots],
)
def test_chart_functions_return_a_figure(chart: object) -> None:
    figure = chart(ROWS, "2026-12-09")

    assert isinstance(figure, Figure)


def test_german_date() -> None:
    assert plot_strategies.german_date("2026-12-09") == "9.12.2026"


def test_bot_positions_separate_providers_with_a_header() -> None:
    headers, positions = plot_strategies.bot_positions(AI_AGENTS)

    assert list(headers) == [
        "OpenAI",
        "Anthropic",
        "Google",
        "Perplexity",
        "Common Crawl",
    ]
    assert list(positions) == list(AI_AGENTS)
    assert headers["OpenAI"] < positions["GPTBot"]
    assert positions["ChatGPT-User"] < headers["Anthropic"] < positions["ClaudeBot"]
    gap = positions["ClaudeBot"] - positions["ChatGPT-User"]
    assert gap > positions["OAI-SearchBot"] - positions["GPTBot"]


def test_bot_chart_labels_providers_and_bots() -> None:
    figure = plot_strategies.plot_bots(ROWS, "2026-12-09")

    labels = [tick.get_text() for tick in figure.axes[0].get_yticklabels()]
    assert labels[:2] == ["OpenAI", "GPTBot · Training"]


def test_bot_chart_labels_every_segment() -> None:
    figure = plot_strategies.plot_bots(ROWS, "2026-12-09")

    ax = figure.axes[0]
    _, positions = plot_strategies.bot_positions(AI_AGENTS)
    figure.canvas.draw()  # places the labels

    def row_of(text: Text) -> float:
        """Find the bar row a label is drawn in.

        :param text: Label inside the drawn chart.
        :return: Position on the y axis.
        """
        box = text.get_window_extent()
        return ax.transData.inverted().transform((box.x0, (box.y0 + box.y1) / 2))[1]

    in_row = [
        text.get_text()
        for text in ax.texts
        if text.get_text() and abs(row_of(text) - positions["GPTBot"]) < 0.4
    ]
    assert in_row == ["2", "1"]  # blocked, allowed; no label for zero


def test_strategy_chart_explains_both_colours_in_a_legend() -> None:
    figure = plot_strategies.plot_strategies(ROWS, "2026-12-09")

    labels = [text.get_text() for text in figure.legends[0].get_texts()]
    assert labels == list(plot_strategies.STRATEGY_LEGEND.values())


def test_count_coverage_bins_websites_by_number_of_named_bots() -> None:
    counts = plot_strategies.count_coverage(ROWS)

    assert list(counts) == ["0", "1–3", "4–6", "7–9", "10"]
    assert counts == {"0": 2, "1–3": 3, "4–6": 0, "7–9": 0, "10": 0}


def test_group_status_distinguishes_blocked_mixed_and_unnamed() -> None:
    both = ["GPTBot", "ClaudeBot"]
    blocked = make_row("blocks_training", GPTBot="blocked_all")
    mixed = make_row(
        "blocks_training", GPTBot="blocked_all", ClaudeBot="partially_blocked"
    )
    unnamed = make_row("no_ai_rules")

    assert plot_strategies.group_status(blocked, both) == "blocked"
    assert plot_strategies.group_status(mixed, both) == "mixed"
    assert plot_strategies.group_status(unnamed, both) == "none"


def test_cross_table_counts_training_against_search() -> None:
    table = plot_strategies.count_cross_table(ROWS)

    assert table["blocked"]["none"] == 2  # only GPTBot named, blocked
    assert table["mixed"]["none"] == 1  # GPTBot explicitly allowed
    assert table["none"]["none"] == 2
    assert sum(sum(row.values()) for row in table.values()) == len(ROWS)


@pytest.mark.parametrize(
    "chart",
    [plot_strategies.plot_coverage, plot_strategies.plot_cross_table],
)
def test_new_chart_functions_return_a_figure(chart: object) -> None:
    assert isinstance(chart(ROWS, "2026-12-09"), Figure)


def test_cross_table_counts_google_extended_as_training_and_search() -> None:
    rows = [make_row("blocks_training", Google_Extended="blocked_all")]

    assert plot_strategies.count_cross_table(rows)["blocked"]["blocked"] == 1
