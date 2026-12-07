"""Versioned editorial scope; adds no fetch targets or source permissions."""
import re
from datetime import datetime, timezone

VERSION = 'personal-tech-methods-3'

# Stable editorial metadata contract. Increment when signal meanings, weights,
# category labels, or tie-breaking rules change; cache callers can include this
# identity without conflating it with source collection permissions.
EDITORIAL_PROFILE_VERSION = 'evidence-ranking-2'
SOURCE_ROLES = (
    'original_research', 'official_statement', 'government_advisory',
    'independent_evaluation', 'practitioner_analysis', 'secondary_reporting',
    'community_discussion', 'other',
)
CLAIM_STATUSES = (
    'observed', 'source_claim', 'experimental_result', 'prediction',
    'interpretation', 'unconfirmed', 'unknown',
)
RANKING_SIGNALS = ('evidence_strength', 'practical_impact', 'relevance', 'novelty')
RANKING_WEIGHTS = {
    'relevance': 0.35,
    'practical_impact': 0.30,
    'evidence_strength': 0.25,
    'novelty': 0.10,
}
RANKING_SIGNAL_VERSION = 'ordinal-0-3-v1'
UNCERTAIN_CLAIM_STATUSES = frozenset({'source_claim', 'prediction', 'interpretation', 'unconfirmed', 'unknown'})
PRIMARY_CATEGORIES = (
    'ai_tools', 'ai_security', 'ai_research', 'ai_engineering',
    'expert_opinion', 'other_development',
)
CATEGORY_LABEL_VERSION = 'ai-editorial-ru-en-v1'
EDITORIAL_OVERRIDE_REASONS = ('urgency', 'user_priority', 'coverage_balance', 'chronology')
CATEGORY_LABELS = {
    'ai_tools': ('Инструменты ИИ', 'AI tools'),
    'ai_security': ('Безопасность ИИ', 'AI security'),
    'ai_research': ('Исследования ИИ', 'AI research'),
    'ai_engineering': ('Инженерия ИИ', 'AI engineering'),
    'expert_opinion': ('Мнение эксперта', 'Expert opinion'),
    'other_development': ('Другие события', 'Other developments'),
}
SOURCE_ROLE_BY_KIND = {
    'original_research': 'original_research',
    'official_statement': 'official_statement',
    'government_advisory': 'government_advisory',
    'independent_evaluation': 'independent_evaluation',
    'community_discussion': 'community_discussion',
    'author_opinion': 'practitioner_analysis',
    'unconfirmed': 'other',
    'statement_unclassified': 'other',
    'attributed_publication': 'secondary_reporting',
}
LEGACY_CATEGORY_MAP = {
    'security': 'ai_security', 'tools': 'ai_tools', 'research': 'ai_research',
    'practice': 'ai_engineering', 'experts': 'expert_opinion',
    'industry': 'other_development',
}


def source_role_for_kind(kind):
    """Map frozen source metadata to the versioned editorial vocabulary."""
    if not isinstance(kind, str):
        return 'other'
    return SOURCE_ROLE_BY_KIND.get(kind, 'other')


def claim_status_for_kind(kind, text='', source_text=''):
    """Classify the already validated claim without upgrading its certainty."""
    if kind == 'unverified':
        return 'unconfirmed'
    if kind == 'opinion':
        return 'interpretation'
    if kind == 'claim':
        return 'source_claim'
    if kind == 'sourced_fact':
        experimental = re.search(
            r'\b(?:experiment\w*|benchmark\w*|measur\w*|test(?:ed|ing)?|trial\w*|'
            r'эксперимент\w*|бенчмарк\w*|измер\w*|тест\w*|испытан\w*)\b',
            source_text + ' ' + text, re.I)
        return 'experimental_result' if experimental else 'observed'
    return 'unknown'


def supported_categories(text, roles=()):
    """Return categories supported by explicit frozen text and source metadata."""
    text = text or ''
    supported = set()
    for legacy, pattern in _PATTERNS.items():
        if re.search(pattern, text, re.I):
            supported.add(LEGACY_CATEGORY_MAP[legacy])
    expert_language = re.search(
        r'\b(?:in my view|in my opinion|I (?:think|believe|argue|recommend)|'
        r'по моему мнению|на мой взгляд|считает|полагает|рекомендует)\b', text, re.I)
    if expert_language and 'practitioner_analysis' in set(roles):
        supported.add('expert_opinion')
    if not supported:
        supported.add('other_development')
    return frozenset(supported)


def primary_category(legacy_category, supported):
    """Choose one evidence-supported primary while preserving old categories."""
    candidate = LEGACY_CATEGORY_MAP.get(legacy_category)
    if candidate in supported:
        return candidate
    return next((category for category in PRIMARY_CATEGORIES if category in supported), 'other_development')


def fallback_ranking_signals(text, source_roles, source_count, *, common_origin=False):
    """Bounded deterministic fallback when a model omits ordinal signals."""
    text = text or ''
    relevance_terms = re.findall(
        r'\b(?:ai|llm|model|agent|inference|training|research|security|ии|модель|агент|исследован\w*)\b',
        text, re.I)
    relevance = min(3, max(1, len(set(term.casefold() for term in relevance_terms))))
    impact = 1 + int(bool(re.search(r'\b(?:deploy|reduce|improve|support|introduc\w*|'
                                     r'модел\w*|запуст\w*|снизил\w*|улучш\w*|поддерж\w*)\b', text, re.I)))
    impact += int(bool(re.search(r'\d+(?:\.\d+)?\s*(?:%|ms|seconds?|x|times?|раз|процент\w*)', text, re.I)))
    impact = min(3, impact)
    authoritative = bool(set(source_roles) & {'original_research', 'government_advisory',
                                                'official_statement', 'independent_evaluation'})
    evidence = 2 if authoritative else 1
    if source_count > 1 and not common_origin:
        evidence = 3
    novelty = 2 if re.search(r'\b(?:new|first|launch|introduc\w*|нов\w*|запуск\w*|впервые)\b', text, re.I) else 1
    return {'relevance': relevance, 'practical_impact': impact,
            'evidence_strength': evidence, 'novelty': novelty}


def validate_story_metadata(source_role, claim_status, source_ids, evidence_ids,
                            *, allowed_source_ids, allowed_evidence_ids):
    """Validate bounded role/status labels and references to frozen evidence."""
    if source_role not in SOURCE_ROLES or claim_status not in CLAIM_STATUSES:
        raise ValueError('invalid editorial role or claim status')
    if (not isinstance(source_ids, (list, tuple)) or not source_ids or
            any(not isinstance(value, str) or not value for value in source_ids) or
            len(source_ids) != len(set(source_ids)) or
            not set(source_ids) <= set(allowed_source_ids)):
        raise ValueError('invalid editorial source references')
    if (not isinstance(evidence_ids, (list, tuple)) or not evidence_ids or
            any(not isinstance(value, str) or not value for value in evidence_ids) or
            len(evidence_ids) != len(set(evidence_ids)) or
            not set(evidence_ids) <= set(allowed_evidence_ids)):
        raise ValueError('invalid editorial evidence references')
    return {'source_role': source_role, 'claim_status': claim_status,
            'source_ids': tuple(source_ids), 'evidence_ids': tuple(evidence_ids)}


def rank_score(signals, *, claim_statuses=()):
    """Return exact weighted score in hundredths; uncertainty caps evidence at 1."""
    if not isinstance(signals, dict) or set(signals) != set(RANKING_SIGNALS):
        raise ValueError('invalid editorial score signals')
    if any(type(signals[key]) is not int or not 0 <= signals[key] <= 3 for key in RANKING_SIGNALS):
        raise ValueError('editorial score signals must be ordinal values from 0 to 3')
    claim_statuses = tuple(claim_statuses)
    if any(status not in CLAIM_STATUSES for status in claim_statuses):
        raise ValueError('invalid editorial claim status')
    evidence_strength = signals['evidence_strength']
    if UNCERTAIN_CLAIM_STATUSES.intersection(claim_statuses):
        evidence_strength = min(evidence_strength, 1)
    return (35 * signals['relevance'] + 30 * signals['practical_impact'] +
            25 * evidence_strength + 10 * signals['novelty'])


def ranking_key(signals, *, claim_statuses=(), publication_time=None, story_identity):
    """Ascending sort key for descending significance and deterministic ties."""
    claim_statuses = tuple(claim_statuses)
    if not isinstance(story_identity, str) or not story_identity or len(story_identity) > 256:
        raise ValueError('invalid stable story identity')
    if publication_time is None:
        # Missing publication dates sort after known dates and remain JSON-safe.
        timestamp = 253402300799.0
    else:
        if not isinstance(publication_time, str):
            raise ValueError('invalid publication time')
        try:
            parsed = datetime.fromisoformat(publication_time.replace('Z', '+00:00'))
        except ValueError as exc:
            raise ValueError('invalid publication time') from exc
        if parsed.tzinfo is None:
            raise ValueError('publication time needs timezone')
        timestamp = parsed.astimezone(timezone.utc).timestamp()
    score = rank_score(signals, claim_statuses=claim_statuses)
    evidence = min(signals['evidence_strength'], 1) if UNCERTAIN_CLAIM_STATUSES.intersection(claim_statuses) else signals['evidence_strength']
    return (-score, -evidence, timestamp, story_identity)


def validate_editorial_override(reason, explanation):
    if reason not in EDITORIAL_OVERRIDE_REASONS:
        raise ValueError('invalid editorial override reason')
    if not isinstance(explanation, str) or not 1 <= len(explanation.strip()) <= 240:
        raise ValueError('invalid editorial override explanation')
    return {'reason': reason, 'explanation': explanation.strip()}


def validate_category_assignment(primary, secondary, supported):
    """Require one evidence-supported primary and unique, supported tags."""
    if (primary not in PRIMARY_CATEGORIES or not isinstance(supported, (set, frozenset, list, tuple)) or
            primary not in supported):
        raise ValueError('unsupported primary editorial category')
    if (not isinstance(secondary, (list, tuple)) or len(secondary) != len(set(secondary)) or
            any(value not in PRIMARY_CATEGORIES or value == primary or value not in supported
                for value in secondary)):
        raise ValueError('unsupported secondary editorial category')
    return {'primary': primary, 'secondary': tuple(secondary)}


def category_label(category_id, language='ru'):
    if category_id not in CATEGORY_LABELS or language not in ('ru', 'en'):
        raise ValueError('unknown editorial category or language')
    return CATEGORY_LABELS[category_id][0 if language == 'ru' else 1]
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
