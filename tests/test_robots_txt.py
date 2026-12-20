"""Tests for the robots.txt parser in ``robots_txt``."""

from robots_txt import (
    RobotsGroup,
    normalize_agent_token,
    parse_robots,
    rules_for_agent,
)

SAMPLE = """\
# Comment line
User-agent: GPTBot
User-agent: CCBot
Disallow: /  # block everything

User-agent: *
Disallow: /admin
Allow: /admin/public
Sitemap: https://example.ch/sitemap.xml
"""


def test_parse_robots_groups_consecutive_user_agents() -> None:
    assert parse_robots(SAMPLE) == [
        RobotsGroup(agents=["GPTBot", "CCBot"], rules=[("disallow", "/")]),
        RobotsGroup(
            agents=["*"],
            rules=[("disallow", "/admin"), ("allow", "/admin/public")],
        ),
    ]


def test_parse_robots_ignores_rules_before_any_user_agent() -> None:
    assert parse_robots("Disallow: /\nUser-agent: *\nAllow: /\n") == [
        RobotsGroup(agents=["*"], rules=[("allow", "/")]),
    ]


def test_normalize_agent_token_ignores_case_and_version() -> None:
    assert normalize_agent_token(" GPTBot/1.0 ") == "gptbot"


def test_explicitly_named_agent_gets_its_own_rules() -> None:
    groups = parse_robots(SAMPLE)

    assert rules_for_agent(groups, "CCBot") == ("explicit", [("disallow", "/")])


def test_wildcard_rule_does_not_count_as_explicit() -> None:
    groups = parse_robots(SAMPLE)

    assert rules_for_agent(groups, "ClaudeBot") == (
        "wildcard",
        [("disallow", "/admin"), ("allow", "/admin/public")],
    )


def test_agent_without_explicit_or_wildcard_group_has_no_rules() -> None:
    groups = parse_robots("User-agent: GPTBot\nDisallow: /\n")

    assert rules_for_agent(groups, "ClaudeBot") == ("none", [])


def test_rules_from_several_groups_naming_an_agent_are_combined() -> None:
    groups = parse_robots(
        "User-agent: GPTBot\nDisallow: /a\n\nUser-agent: gptbot\nDisallow: /b\n"
    )

    assert rules_for_agent(groups, "GPTBot") == (
        "explicit",
        [("disallow", "/a"), ("disallow", "/b")],
    )
