"""Independent local UI and report language preferences; never credentials."""

def initialize(con):
    with con:
        con.execute('CREATE TABLE IF NOT EXISTS display_preferences (scope TEXT, name TEXT, value TEXT NOT NULL, PRIMARY KEY(scope,name))')


def get(con, scope, name, default='ru'):
    row = con.execute('SELECT value FROM display_preferences WHERE scope=? AND name=?', (scope, name)).fetchone()
    return row[0] if row else default


def set_language(con, scope, name, value):
    if name not in ('ui_language', 'report_language') or value not in ('ru', 'en'):
        raise ValueError('unsupported display preference')
    with con:
        con.execute('INSERT OR REPLACE INTO display_preferences VALUES (?,?,?)', (scope, name, value))


def set_format(con, value):
    if value not in ('auto','html'):
        raise ValueError('unsupported delivery format')
    with con:
        con.execute('INSERT OR REPLACE INTO display_preferences VALUES (?,?,?)', ('telegram','delivery_format',value))


def ui_language(app):
    return get(app.con, 'telegram', 'ui_language')


def report_language(app, radar):
    return get(app.con, radar, 'report_language')


def label(language, russian, english):
    return russian if language == 'ru' else english
