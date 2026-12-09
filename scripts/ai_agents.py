"""AI-related crawlers covered by the analysis.

Each entry maps a robots.txt user-agent token to its provider and the purposes
it is used for. ``collect_robots`` records the rules for exactly these bots;
``classify_robots`` uses the purposes to assign a policy strategy.

Purposes:

- ``training``: collects data to train models.
- ``retrieval``: fetches pages to answer questions or for AI search.
- ``user_triggered``: fetches a page because a user asked for it.
- ``dataset``: builds a public web crawl dataset.

In the policy labels, "search" means ``retrieval`` and ``user_triggered``
together. ``dataset`` counts as neither training nor search.
"""

AI_AGENTS: dict[str, dict] = {
    "GPTBot": {"provider": "OpenAI", "purposes": ["training"]},
    "OAI-SearchBot": {"provider": "OpenAI", "purposes": ["retrieval"]},
    "ChatGPT-User": {"provider": "OpenAI", "purposes": ["user_triggered"]},
    "ClaudeBot": {"provider": "Anthropic", "purposes": ["training"]},
    "Claude-SearchBot": {"provider": "Anthropic", "purposes": ["retrieval"]},
    "Claude-User": {"provider": "Anthropic", "purposes": ["user_triggered"]},
    "Google-Extended": {"provider": "Google", "purposes": ["training", "retrieval"]},
    "PerplexityBot": {"provider": "Perplexity", "purposes": ["retrieval"]},
    "Perplexity-User": {"provider": "Perplexity", "purposes": ["user_triggered"]},
    "CCBot": {"provider": "Common Crawl", "purposes": ["dataset"]},
}
