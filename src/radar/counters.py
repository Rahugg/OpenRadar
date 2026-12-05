"""Canonical user-facing units for collection and editorial counters."""

COUNTERS = {
    'catalog_records': {
        'ru': ('записи справочника', 'карточки пресета; не публикации и не статьи'),
        'en': ('catalogue records', 'preset entries; not publications or articles'),
    },
    'working_channels': {
        'ru': ('рабочие каналы', 'проверенные планы сбора; не гарантия свежих данных'),
        'en': ('working channels', 'reviewed collection plans; not a guarantee of fresh data'),
    },
    'approved_channels': {
        'ru': ('одобренные каналы', 'разрешение на сбор; одобрение не означает проверку'),
        'en': ('approved channels', 'collection permission; approval does not mean checked'),
    },
    'checked_channels': {
        'ru': ('проверенные каналы', 'получены по сети или использован допустимый свежий кеш'),
        'en': ('checked channels', 'fetched over network or served by eligible fresh cache'),
    },
    'materials': {
        'ru': ('материалов', 'релевантные публикации за период, выбранные в выпуск'),
        'en': ('materials', 'relevant publications selected for the reporting window'),
    },
    'story_units': {
        'ru': ('единиц анализа', 'сохранённые ограниченные задачи анализа; не статьи'),
        'en': ('analysis units', 'persisted bounded analysis work units; not articles'),
    },
    'source_fragments': {
        'ru': ('фрагментов источников', 'текстовые части, переданные в редакционный анализ'),
        'en': ('source fragments', 'text chunks supplied to editorial analysis'),
    },
    'model_attempts': {
        'ru': ('попыток модели', 'списанные попытки для этой задачи, сохраняются при паузе и перезапуске'),
        'en': ('model attempts', 'charged attempts for this job; persist across pauses and restarts'),
    },
    'network_requests': {
        'ru': ('сетевые запросы', 'попытки получения данных из источников в этом проходе'),
        'en': ('network requests', 'source-data fetch attempts in this pass'),
    },
    'cache_reuse': {
        'ru': ('кеш', 'ответы источников, повторно использованные без нового запроса'),
        'en': ('cache', 'source responses reused without a new request'),
    },
}


def count_label(name, language='en'):
    return COUNTERS[name]['ru' if language == 'ru' else 'en'][0]


def count_definition(name, language='en'):
    return COUNTERS[name]['ru' if language == 'ru' else 'en'][1]


def glossary(language='en'):
    language = 'ru' if language == 'ru' else 'en'
    return '\n'.join(
        f"{COUNTERS[name][language][0]} — {COUNTERS[name][language][1]}"
        for name in ('catalog_records','working_channels','approved_channels',
                     'checked_channels','materials','story_units','source_fragments',
                     'model_attempts','network_requests','cache_reuse')
    )
