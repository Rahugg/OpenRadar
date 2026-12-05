"""Versioned editorial scope; adds no fetch targets or source permissions."""
import re

VERSION = 'personal-tech-methods-3'
TOPICS = (
    'artificial intelligence', 'AI safety', 'AI security', 'AI research',
    'AI tools', 'AI model', 'LLM', 'machine learning', 'language model',
    'foundation model', 'prompt injection', 'jailbreak', 'alignment',
    'post-quantum', 'cryptograph', 'PQC', 'model evaluation', 'inference',
    'retrieval augmented', 'fine-tuning', 'finetuning', 'multimodal',
    'ИИ', 'нейросет', 'безопасность ИИ', 'криптограф',
    'prompting', 'prompt engineering', 'agentic', 'harness', 'context engineering', 'loop engineering', 'coding agent',
    'agent workflow', 'model comparison', 'model prompting',
)
CATEGORIES = {
    'security': ('Безопасность ИИ', 'AI security and safety'),
    'tools': ('Инструменты и важные обновления', 'Tools and important updates'),
    'research': ('Исследования и новые возможности', 'Research and new capabilities'),
    'practice': ('Методы ИИ и инженерная практика', 'AI methods and engineering practice'),
    'experts': ('Что обсуждают эксперты', 'Expert discussions'),
    'industry': ('Новости отрасли', 'Industry news'),
}
_PATTERNS = {
    'security': r'\b(?:security|safety|vulnerabil\w*|attack\w*|jailbreak\w*|alignment|cryptograph\w*|pqc|post.quantum|prompt injection)\b|безопасн|уязвим|криптограф|атак',
    'research': r'\b(?:research|benchmark\w*|architecture|training|reasoning|multimodal|foundation model)\b|исследован|бенчмарк|обучени',
    'tools': r'\b(?:tool\w*|sdk|cli|agent\w*|editor|coding|inference)\b|инструмент|агент',
    'practice': r'\b(?:harness\w*|loop engineering|feedback loop\w*|context engineering|prompting|compar(?:e|ing|ison)\w*|workflow\w*|method\w*|experiment\w*|eval\w*|technique\w*|retrieval|fine.tuning)\b|эксперимент|метод|практик',
}


def relevance_terms(radar, config):
    terms = config['keywords'] + config['topics']
    return list(dict.fromkeys(terms + list(TOPICS))) if radar == 'ai-engineering' else terms


_ENGINEERING = re.compile(
    r'\b(?:timeout\w*|retr(?:y|ies)|backoff|jitter|failover|outage\w*|'
    r'database\w*|migration\w*|distributed|caching|cache invalidation|'
    r'observability|tracing|latency|throughput|load balancing|'
    r'api design|api versioning|storage|networking|dns|compiler\w*|'
    r'data pipeline\w*|payment\w*|idempotenc\w*|concurrency)\b|'
    r'таймаут|отказоустойчив|миграци|распредел[её]н|кеширован|наблюдаемост', re.I)


def relevant_publication(radar, config, item):
    """Shared collection/selection scope; new method names need no brand allowlist."""
    text = item.title + ' ' + item.description
    if any(term.lower() in text.lower() for term in config['exclude']):
        return False
    terms = relevance_terms(radar, config)
    if not terms or any(term.lower() in text.lower() for term in terms):
        return True
    return (radar == 'ai-engineering' and len(item.description.split()) >= 8
            and bool(_ENGINEERING.search(text)))


def substantive_tool_update(item):
    """An announcement needs a concrete AI/developer capability in its own text."""
    text = item.title + ' ' + item.description
    context = re.search(r'\b(?:AI|LLM|agent\w*|model\w*|harness\w*|MCP|SDK|CLI|'
                        r'terminal|developer tool\w*)\b|нейросет|инструмент|агент', text, re.I)
    # A marketing verb is insufficient: require an actual mechanism or resource
    # in the body. This also accepts capabilities expressed without adds/supports.
    mechanism = re.search(
        r'\b(?:context|checkpoint\w*|session\w*|memory|sandbox\w*|permission\w*|'
        r'credential\w*|authenticat\w*|password\w*|stream\w*|tool.call\w*|'
        r'log(?:s|ging)?|trace\w*|token\w*|latency|throughput|inference|'
        r'parallel\w*|remote|offline|local model\w*|encrypt\w*|eval\w*|'
        r'benchmark\w*|protocol\w*|api|schema\w*|retrieval)\b|'
        r'контекст|контрольн.*точк|сесси|памят|изоляц|полномочи|'
        r'аутентификац|поток|токен|задержк|параллель|протокол', item.description, re.I)
    return bool(context and mechanism and len(item.description.split()) >= 16)



def category_priority(topic):
    return {'practice': 0, 'tools': 1, 'security': 2, 'industry': 3,
            'experts': 4, 'research': 5}.get(topic, 6)


def category(items):
    text = ' '.join(i.title + ' ' + i.description for i in items).lower()
    if re.search(_PATTERNS['practice'], text, re.I):
        return 'security' if re.search(_PATTERNS['security'], text, re.I) else 'practice'
    if _ENGINEERING.search(text):
        return 'security' if re.search(_PATTERNS['security'], text, re.I) else 'practice'
    for name, pattern in _PATTERNS.items():
        if re.search(pattern, text, re.I):
            return name
    return 'industry'
