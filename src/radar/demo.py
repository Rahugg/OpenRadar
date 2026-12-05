"""Synthetic normalized examples only; parser fixtures are exercised separately in tests."""
from radar.core import Item


def fixture_items():
    return [
        Item('fixture-rss', 'https://example.org/agent', 'Synthetic agent verification experiment', published_at='2026-12-01T00:00:00Z'),
        Item('fixture-atom', 'https://example.org/context', 'Synthetic context engineering notes', published_at='2026-12-01T01:00:00Z'),
        Item('fixture-github', 'https://example.org/releases/v0.1.0', 'Synthetic release v0.1.0', published_at='2026-12-01T02:00:00Z', version='v0.1.0'),
        Item('fixture-hn', 'https://example.org/discussion', 'Synthetic agent discussion', submitted_at='2026-12-01T00:00:00Z', author='synthetic'),
    ]
