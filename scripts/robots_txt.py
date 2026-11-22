"""Parse robots.txt files and find the rules that apply to one bot.

The parser handles only the subset this research needs: ``User-agent``,
``Allow`` and ``Disallow``. It does no I/O.

How a bot's rules are chosen (see :func:`rules_for_agent`):

1. If one or more groups name the bot, their rules apply (``explicit``).
2. Otherwise, the rules of ``User-agent: *`` groups apply (``wildcard``).
3. Otherwise, no rules apply (``none``).
"""

from collections.abc import Iterable
from dataclasses import dataclass

type Rule = tuple[str, str]
"""A ``(directive, path)`` pair, e.g. ``("disallow", "/")``."""


@dataclass
class RobotsGroup:
    """One robots.txt group: user-agent lines followed by their rules.

    :param agents: User-agent tokens declared in the group.
    :param rules: Rules belonging to the group.
    """

    agents: list[str]
    rules: list[Rule]


def strip_comment(line: str) -> str:
    """Remove a robots.txt comment from a line.

    :param line: Raw line from robots.txt.
    :return: Line without the comment and surrounding whitespace.
    """
    return line.split("#", 1)[0].strip()


def parse_robots(text: str) -> list[RobotsGroup]:
    """Split robots.txt content into user-agent groups.

    Consecutive ``User-agent`` lines share the rules that follow them. A new
    ``User-agent`` line after a rule starts a new group. Rules before the first
    ``User-agent`` line and other fields (e.g. ``Sitemap``) are ignored.

    :param text: Full robots.txt content.
    :return: Parsed groups in file order.
    """
    groups: list[RobotsGroup] = []
    current: RobotsGroup | None = None

    for raw_line in text.splitlines():
        line = strip_comment(raw_line)
        if ":" not in line:
            continue

        field, value = line.split(":", 1)
        field = field.strip().lower()
        value = value.strip()

        if field == "user-agent":
            if current is None or current.rules:
                current = RobotsGroup(agents=[], rules=[])
                groups.append(current)
            current.agents.append(value)
        elif field in {"allow", "disallow"} and current is not None:
            current.rules.append((field, value))

    return groups


def normalize_agent_token(token: str) -> str:
    """Normalize a user-agent token for comparison.

    Matching ignores case and version suffixes such as ``GPTBot/1.0``.

    :param token: User-agent token.
    :return: Lower-cased token without version.
    """
    return token.strip().lower().split("/", 1)[0]


def explicit_rules_for_agent(groups: Iterable[RobotsGroup], agent: str) -> list[Rule]:
    """Return the rules of all groups that name a bot.

    :param groups: Parsed robots.txt groups.
    :param agent: Bot name to look up.
    :return: Rules from the groups that name the bot.
    """
    target = normalize_agent_token(agent)
    return [
        rule
        for group in groups
        if any(normalize_agent_token(token) == target for token in group.agents)
        for rule in group.rules
    ]


def wildcard_rules(groups: Iterable[RobotsGroup]) -> list[Rule]:
    """Return the rules declared for ``User-agent: *``.

    :param groups: Parsed robots.txt groups.
    :return: Rules from wildcard groups.
    """
    return [
        rule
        for group in groups
        if any(token.strip() == "*" for token in group.agents)
        for rule in group.rules
    ]


def rules_for_agent(groups: list[RobotsGroup], agent: str) -> tuple[str, list[Rule]]:
    """Find the rules that apply to a bot and where they come from.

    :param groups: Parsed robots.txt groups.
    :param agent: Bot name.
    :return: ``(rule_source, rules)``, where ``rule_source`` is ``explicit``,
        ``wildcard`` or ``none``.
    """
    if explicit := explicit_rules_for_agent(groups, agent):
        return "explicit", explicit
    if wildcard := wildcard_rules(groups):
        return "wildcard", wildcard
    return "none", []
