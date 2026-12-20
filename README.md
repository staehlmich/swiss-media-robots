# Swiss Media Robots

A research project analysing robots.txt files of Swiss media websites.

## Data source

The media list is maintained in
[swiss-media-data](https://github.com/staehlmich/swiss-media-data).

## Project structure

- `scripts/`: crawling and analysis scripts
- `data/snapshots/`: snapshots of the media list used for individual analyses
- `data/results/`: collected data and analysis results
- `analysis/`: notebooks and visualisations

## Method

Both scripts can be run from any folder: output always goes to the
project's `data/` folder, which is created when missing.

The analysis runs in two steps, which keep the data taken from the websites
separate from its interpretation:

1. **Collect** (sends requests to the media websites):

   ```
   python scripts/collect_robots.py
   ```

   Saves the media list to `data/snapshots/media_<date>.json` and, for each
   AI bot in `scripts/ai_agents.py`, the robots.txt rules that apply to it to
   `data/results/robots_<date>.json`. It records whether the rules name the
   bot (`explicit`), come from `User-agent: *` (`wildcard`) or are missing
   (`none`).

   The unit of analysis is the website (scheme + host), not the media
   outlet: outlets sharing a host (e.g. Blick and SonntagsBlick on
   `www.blick.ch`) are counted once, with canton and language from the first
   outlet in the media list.

2. **Classify** (offline):

   ```
   python scripts/classify_robots.py
   ```

   Without an argument it classifies the newest `robots_<date>.json`; pass a
   path to classify an older collection.

   Considers only bots that are named explicitly, rates each one's access
   (`blocked_all`, `partially_blocked`, `allowed`) and assigns a
   `policy_strategy` per website. Writes `data/results/strategy_<date>.csv`
   and `strategy_<date>.meta.json` (classification date, source file,
   snapshot, script).

3. **Charts** (offline, needs `uv sync --group analysis` for matplotlib):

   ```
   python scripts/plot_strategies.py
   ```

   Draws the article charts from the newest `strategy_<date>.csv` into
   `analysis/figures/<date>/` (PNG and SVG). Titles, labels, colours and
   sizes are set in the SETTINGS block at the top of the script.

## Published data

The article's numbers come from the collection of 17 December 2026
(96 websites, 100 media records):

- `data/results/strategy_2026-12-17.csv`: one row per website with canton,
  language, `policy_strategy` and the access of each of the ten bots
  (`blocked_all`, `partially_blocked`, `allowed`, empty if the bot is not
  named). Details of the classification run: `strategy_2026-12-17.meta.json`.
- `data/results/robots_2026-12-17.json`: the robots.txt rules collected for
  each website.
- `data/snapshots/media_2026-12-17.json`: the media list used.

`policy_strategy` takes one of six values: `blocks_training_and_search`,
`blocks_training`, `blocks_search_only`, `other_ai_rules`, `no_ai_rules`
(file exists but names none of the ten bots) and `not_analyzable` (no
robots.txt found).

## Reproducibility

Each analysis should document its execution date,
the media list snapshot used, and the relevant scripts.

## Status

This project is under development.