"""Small reproducible synthetic quality comparison; no LLM or network."""

import json
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from radar.app import Application, project_root
from radar.core import Item


def evaluate(topic, keywords):
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    # Constructed reference labels; not an independent human news benchmark.
    rows = [
        ('fresh', f'{keywords[0]} correction', 2, True),
        ('release-one', f'{keywords[0]} release v1', 3, True),
        ('release-two', f'{keywords[0]} release v2', 1, True),
        ('practical', f'{keywords[0]} verification', 4, True),
        ('advert', f'{keywords[0]} course advertisement', 0.1, False),
        ('old', f'{keywords[0]} old release', 80, False),
        ('future', f'{keywords[0]} future date', -24, False),
        ('undated', f'{keywords[0]} no date', None, False),
        ('irrelevant', 'Weather update', 0.2, False),
        ('unrelated', 'Tourism briefing', 0.3, False),
    ]
    items = [Item('synthetic-corpus', f'https://example.org/{topic}/{ident}', title, (now - timedelta(hours=age)).isoformat() if age is not None else None, author='Synthetic author') for ident, title, age, _ in rows]
    expected = {item.url for item, row in zip(items, rows) if row[3]}
    with tempfile.TemporaryDirectory() as tmp:
        with Application(Path(tmp), project_root(), now=lambda: now.timestamp()) as app:
            app.create(topic, topic, keywords)
            with patch.object(app, 'collect', return_value=(items, {'source': 'synthetic-corpus', 'state': 'offline'})):
                result = app.run(topic, ['github-codex'])
            selected = set(re.findall(r'\]\(<([^>]+)>\)', result['report']))
    chronological = sorted(items, key=lambda i: i.published_at or '', reverse=True)[:7]
    keyword_only = sorted([i for i in items if any(k in i.title.lower() for k in keywords)], key=lambda i: i.published_at or '', reverse=True)[:7]
    def metrics(urls):
        urls = set(urls)
        return {'selected': len(urls), 'relevant': len(urls & expected), 'precision': len(urls & expected) / len(urls) if urls else None, 'constructed_reference_coverage': len(urls & expected) / len(expected)}
    return {'topic': topic, 'corpus_records': len(items), 'reference_relevant': len(expected), 'pipeline': metrics(selected), 'chronological': metrics(i.url for i in chronological), 'keyword_only': metrics(i.url for i in keyword_only), 'generative_inference': 'not_used', 'limitations': 'Synthetic author-constructed labels; no model, real-news recall or human editorial score measured.'}


if __name__ == '__main__':
    print(json.dumps([evaluate('ai-evaluation', ['agent']), evaluate('databases', ['consensus'])], indent=2))
