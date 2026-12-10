import argparse
import json
import os
import sqlite3
import sys
import uuid
from pathlib import Path

from radar.app import Application, project_root, write_private
from radar.config import validate_bundle
from radar.coverage import audit_coverage
from radar.credentials import CredentialStore, PROVIDERS, keyring_available
from radar.delivery import run_telegram_bot, TelegramError
from radar.bot_setup import interactive_pair, load_pairing
from radar.inference import OwnedOllamaServer
from contextlib import contextmanager, ExitStack
from radar.governor import Deferred, RunLock
from radar.inference import AI_MODES, CLOUD_ENDPOINTS, CLOUD_PROVIDERS
from radar.startup import approve_launch_sources, prepare_startup, read_telegram_env, StartupError, TOKEN_PATTERN


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes unknown/invalid input, which might contain
        # accidentally supplied credentials. Never repeat those values.
        self.exit(2, 'Invalid arguments. Use --help; never pass credentials as command-line arguments.\n')


def default_data_dir():
    env_dir = os.environ.get('RADAR_DATA_DIR', '').strip()
    if env_dir:
        return Path(env_dir)
    return Path.home() / ('Library/Application Support/radar' if sys.platform == 'darwin' else '.local/share/radar')


def _cloud_privacy_notice(provider):
    endpoint = CLOUD_ENDPOINTS[provider]
    return (
        f'Privacy and cost notice: {provider} at {endpoint} receives selected source '
        'titles, excerpts, URLs, publication/author metadata, and configured report instructions. '
        'Requests may incur provider API charges; OpenRadar request and estimated-spend limits '
        'are local estimates and do not guarantee the provider bill.'
    )


def menu():
    print('Radar — local intelligence reader. Source approval is explicit; no paid fallback.')
    print('1. Run AI Engineering\n2. Guided setup\n3. Review sources\n4. List radars\n5. Doctor\n6. Start Telegram bot\n0. Exit')
    choice = input('Choose: ').strip()
    return {'1': ['run', 'ai-engineering'], '2': ['setup'], '3': ['source', 'list'], '4': ['list'], '5': ['doctor'], '6': ['start']}.get(choice, [])


def _guided_setup(app, store, *, non_interactive=False):
    current = app.ai_settings('ai-engineering')
    if non_interactive or not sys.stdin.isatty():
        return {
            'status': 'ready',
            'mode': current['mode'],
            'activated': current['activated'],
            'note': 'Default no-AI mode active. Re-run in a TTY or use `radar provider` / `radar source` to configure.',
        }
    print('=== Radar First-Run / Resumable Setup ===')
    print(f"Current AI mode for ai-engineering: {current['mode']} (activated={current['activated']})")
    print('1. No-AI deterministic mode (recommended default, zero keys)')
    print('2. Local Ollama (loopback OLLAMA_NO_CLOUD=1)')
    print('3. Keep current configuration')
    choice = input('Select AI mode [1/2/3]: ').strip() or '3'
    if choice == '1':
        app.configure_ai('ai-engineering', mode='none', model=None, activate=False, privacy_notice_accepted=False)
    elif choice == '2':
        model = input('Local Ollama model name (e.g. qwen3.5:4b, blank to cancel): ').strip()
        if model:
            app.configure_ai('ai-engineering', mode='local', model=model, activate=True)
    return {'status': 'ready', 'ai_settings': app.ai_settings('ai-engineering')}


@contextmanager
def inference_options(app, ident, *, api_key=None, models_dir=None, fixtures=False, startup_timeout=15.0):
    cfg = app.ai_settings(ident)
    if fixtures or cfg['mode'] != 'local' or not cfg['activated']:
        yield {'api_key': None if fixtures else api_key}
        return
    from contextlib import ExitStack
    with ExitStack() as stack:
        try:
            directory = models_dir or (Path.home()/'.ollama/models')
            if not directory.is_dir():
                raise ValueError('local model directory not found')
            server = stack.enter_context(OwnedOllamaServer(directory,startup_timeout=startup_timeout))
        except (ValueError, OSError):
            # Application's existing fail-closed extractive fallback.
            yield {}
            return
        yield {'ollama_endpoint':server.endpoint, 'owned_no_cloud':True}


def main(argv=None):
    parser = SafeParser(description='Local intelligence reader. Reviewed sources require explicit approval; no AI is required.')
    common = SafeParser(add_help=False)
    common.add_argument('--data-dir', type=Path)
    sub = parser.add_subparsers(dest='command')

    run = sub.add_parser('run', parents=[common], help='generate a source-grounded report or synthetic fixture demonstration')
    run.add_argument('radar_id', nargs='?')
    run.add_argument('--all', action='store_true')
    run.add_argument('--fixtures', action='store_true')
    run.add_argument('--source', action='append')
    run.add_argument('--max-requests', type=int, default=100)
    run.add_argument('--window', choices=['primary', 'catch-up', 'weekly'], default='primary')
    run.add_argument('--format', choices=['markdown', 'json'], default='markdown')
    run.add_argument('--output', type=Path, help='write private report to a new file; never overwrite')
    run.add_argument('--from-env', action='store_true', help='explicitly allow reading configured provider env var')
    run.add_argument('--secret-file', type=Path, help='explicitly read provider secret from a 0600 file')

    digest = sub.add_parser('digest', parents=[common], help='prepare a private article from saved approved-source observations; no source requests')
    digest.add_argument('radar_id', nargs='?', default='ai-engineering')
    digest.add_argument('--period', choices=['day','week'], default='day')
    digest.add_argument('--language', choices=['ru','en'], default='ru')
    digest.add_argument('--fixtures', action='store_true', help='explicit fictional presentation demonstration')
    digest.add_argument('--analysis-job-id', help='resume an explicit saved local-analysis job')
    digest.add_argument('--format', choices=['markdown','html','json'], default='markdown')
    digest.add_argument('--output', type=Path, help='write a new private file; never overwrite')

    coverage = sub.add_parser('coverage', help='audit complete seed retention; does not activate sources')
    coverage.add_argument('--root', type=Path, default=project_root())

    doc = sub.add_parser('doctor', parents=[common])
    doc.add_argument('--from-env', action='store_true')

    setup = sub.add_parser('setup', parents=[common], help='resumable first-run setup')
    setup.add_argument('--non-interactive', action='store_true')

    sub.add_parser('list', parents=[common])
    create = sub.add_parser('create', parents=[common])
    create.add_argument('radar_id'); create.add_argument('--name', required=True); create.add_argument('--keyword', action='append', required=True)

    edit = sub.add_parser('edit', parents=[common])
    edit.add_argument('radar_id')
    edit.add_argument('--name')
    edit.add_argument('--keyword', action='append')
    edit.add_argument('--exclude', action='append')

    dup = sub.add_parser('duplicate', parents=[common])
    dup.add_argument('source_id'); dup.add_argument('destination_id'); dup.add_argument('--name')

    source = sub.add_parser('source').add_subparsers(dest='source_command', required=True)
    source.add_parser('list', parents=[common]).add_argument('--radar', default='ai-engineering')
    for action in ('people', 'review-people', 'approve-people', 'review-free', 'approve-free',
                   'review-preset', 'preset-coverage', 'approve-preset', 'discovery-proposals'):
        p = source.add_parser(action, parents=[common])
        p.add_argument('--radar', default='ai-engineering')
        if action in ('approve-people','approve-free'):
            p.add_argument('--review', required=True, help='exact fingerprint from source review-people')
            p.add_argument('--yes', action='store_true', help='explicitly confirm the reviewed author channel set')
        if action == 'approve-preset':
            p.add_argument('--review', required=True, help='exact fingerprint from source review-preset')
            p.add_argument('--yes', action='store_true', help='explicitly confirm the reviewed preset scope')
    for action in ('approve', 'disable'):
        p = source.add_parser(action, parents=[common]); p.add_argument('source_id')
        p.add_argument('--radar', default='ai-engineering')
        if action == 'approve': p.add_argument('--yes', action='store_true', help='explicitly approve the displayed reviewed endpoint; never changes budgets')

    history = sub.add_parser('history', parents=[common]); history.add_argument('--show', type=int)
    backup = sub.add_parser('backup', parents=[common]); backup.add_argument('destination', type=Path)
    restore = sub.add_parser('restore')
    restore.add_argument('backup_file', type=Path); restore.add_argument('new_data_dir', type=Path)

    preset = sub.add_parser('preset').add_subparsers(dest='preset_command', required=True)
    validate = preset.add_parser('validate'); validate.add_argument('directory', type=Path)
    imp = preset.add_parser('import', parents=[common]); imp.add_argument('directory', type=Path); imp.add_argument('--replace', action='store_true'); imp.add_argument('--preview', action='store_true')
    exp = preset.add_parser('export', parents=[common]); exp.add_argument('radar_id'); exp.add_argument('directory', type=Path)

    cred = sub.add_parser('credential').add_subparsers(dest='cred_command', required=True)
    cred_conn = cred.add_parser('connect', parents=[common])
    cred_conn.add_argument('provider', choices=PROVIDERS)
    cred_conn.add_argument('--source', choices=['auto', 'keychain', 'session', 'env', 'file'], default='auto')
    cred_conn.add_argument('--secret-file', type=Path)
    cred_conn.add_argument('--from-env', action='store_true')
    cred_disc = cred.add_parser('disconnect', parents=[common])
    cred_disc.add_argument('provider', choices=PROVIDERS)
    cred_stat = cred.add_parser('status', parents=[common])
    cred_stat.add_argument('--from-env', action='store_true')

    prov = sub.add_parser('provider').add_subparsers(dest='prov_command', required=True)
    prov_act = prov.add_parser('activate', parents=[common])
    prov_act.add_argument('mode', choices=AI_MODES)
    prov_act.add_argument('--radar', default='ai-engineering')
    prov_act.add_argument('--model')
    prov_act.add_argument('--accept-privacy-cost', action='store_true')
    prov_deact = prov.add_parser('deactivate', parents=[common])
    prov_deact.add_argument('--radar', default='ai-engineering')
    prov_stat = prov.add_parser('status', parents=[common])
    prov_stat.add_argument('--radar', default='ai-engineering')

    deliv = sub.add_parser('deliver', parents=[common])
    deliv.add_argument('report_id', type=int)
    deliv.add_argument('--telegram', action='store_true', required=True)
    deliv.add_argument('--chat-id', required=True)
    deliv.add_argument('--yes', action='store_true')
    deliv.add_argument('--from-env', action='store_true')
    deliv.add_argument('--secret-file', type=Path)

    bot = sub.add_parser('bot', aliases=['start'], parents=[common], help='start: configure local AI and host private Telegram bot; bot: legacy polling')
    ai_choice = bot.add_mutually_exclusive_group()
    ai_choice.add_argument('--model', help='select local model for AI Engineering (start only)')
    ai_choice.add_argument('--no-ai', action='store_true', help='select extractive mode for AI Engineering (start only)')
    bot.add_argument('--download-model', action='store_true', help='explicitly approve missing default Qwen model download (start only)')
    bot.add_argument('--env-file', type=Path, help='explicit owner-only dotenv file containing TELEGRAM_BOT_TOKEN (start or bot)')
    bot.add_argument('--chat-id', help='explicit private chat ID; defaults to saved pairing')
    bot.add_argument('--user-id', help='allowlisted Telegram user ID (defaults to --chat-id for private chats)')
    bot.add_argument('--from-env', action='store_true')
    bot.add_argument('--secret-file', type=Path)
    bot.add_argument('--max-polls', type=int)
    bot.add_argument('--poll-timeout', type=int, default=20)
    bot.add_argument('--allow-cloud', action='store_true', help='allow already activated cloud providers for startup/midnight background collection; charges may apply')
    bot.add_argument('--ai-secret-file', type=Path, help='explicit secret file for the named cloud AI provider (not Telegram)')
    bot.add_argument('--ai-secret-provider', choices=sorted(CLOUD_PROVIDERS), help='bind --ai-secret-file to exactly one AI provider')
    bot.add_argument('--ollama-models-dir', type=Path, help='existing local model directory for isolated no-cloud Ollama')
    run.add_argument('--ollama-models-dir', type=Path, help='existing local model directory for isolated no-cloud Ollama')
    sub.add_parser('bot-setup', parents=[common], help='pair your private Telegram chat using a one-time code')
    reset = sub.add_parser('bot-reset', parents=[common], help='remove locally saved Telegram pairing and token')
    reset.add_argument('--yes', action='store_true')

    args = parser.parse_args(argv)
    store = CredentialStore()
    try:
        if args.command is None:
            if sys.stdin.isatty():
                selected = menu()
                return main(selected) if selected else 0
            parser.print_help(); return 0
        if args.command == 'coverage':
            print(json.dumps(audit_coverage(args.root), indent=2)); return 0
        if args.command == 'restore':
            restored = Application.restore(args.backup_file, args.new_data_dir)
            print(json.dumps({'status': 'restored', 'database': str(restored)}, indent=2)); return 0
        if args.command == 'preset' and args.preset_command == 'validate':
            bundle, migrations = validate_bundle(args.directory, project_root(), include_seed_migrations=True)
            print(json.dumps({'id': bundle['radar']['id'], 'status': 'valid JSON-compatible preset',
                              'activation': 'none; importing never approves endpoints',
                              'counts': {k: len(bundle[k]['entries']) for k in ('people', 'sources', 'projects', 'discovery')},
                              'seed_migrations': migrations}, indent=2)); return 0

        data = args.data_dir if getattr(args, 'data_dir', None) is not None else default_data_dir()
        if args.command == 'doctor':
            import platform, pyexpat, shutil
            with Application(data) as app:
                fts5 = app.fts5_available()
                ai_cfg = app.ai_settings('ai-engineering')
            print(json.dumps({
                'mode': ai_cfg['mode'],
                'ai_activated': ai_cfg['activated'],
                'collection': 'reviewed catalog only, explicit source approval, no generic crawling',
                'inference': 'none/local/experimental BYOK with strict evidence grounding and extractive fallback',
                'delivery': 'terminal/SQLite Markdown/JSON, Telegram one-shot and private long-polling bot',
                'platform': platform.platform(),
                'Python': platform.python_version(),
                'Expat': pyexpat.EXPAT_VERSION,
                'sqlite_fts5': fts5,
                'keyring_macos_available': keyring_available(),
                'uv_available': shutil.which('uv') is not None,
                'Ollama_executable_available': OwnedOllamaServer.executable() is not None,
                'data_dir': str(data),
                'credential_status': store.status(allow_env=args.from_env),
                'release_ready': False,
            }, indent=2)); return 0

        if args.command in ('start', 'bot', 'bot-setup', 'bot-reset'):
            # Hold a bot-only lock, not the collection lock, for the polling lifetime.
            # Individual actions take run.lock, so CLI maintenance works while polling.
            with Application(data) as app, RunLock(data / 'bot.lock'), ExitStack() as lifetime:
                if args.command == 'bot-reset':
                    if not args.yes and (not sys.stdin.isatty() or input('Remove local Telegram pairing and token? [y/N] ').strip().lower() != 'y'):
                        return 2
                    for filename in ('telegram-pairing.json', 'telegram.token'):
                        (data / filename).unlink(missing_ok=True)
                    print('Local pairing removed. Revoke the token in BotFather if needed.')
                    return 0
                if args.command == 'bot-setup':
                    interactive_pair(data)
                    print('Start with: uv run --locked radar bot (or docker compose up -d bot)')
                    return 0
                if bool(args.ai_secret_file) != bool(args.ai_secret_provider):
                    raise ValueError('AI secret file and provider must be specified together')
                if args.command == 'bot' and (args.model or args.no_ai or args.download_model):
                    raise StartupError('Use radar start for startup AI configuration.')
                if args.env_file and (args.secret_file or args.from_env):
                    raise StartupError('Choose one Telegram credential source: --env-file, --secret-file or --from-env.')
                explicit_token = read_telegram_env(args.env_file) if args.env_file else None
                if explicit_token is None and args.from_env:
                    explicit_token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip() or None
                if explicit_token is None and args.secret_file:
                    from radar.credentials import read_secret_file
                    explicit_token = read_secret_file(args.secret_file)
                if explicit_token is not None and not TOKEN_PATTERN.fullmatch(explicit_token):
                    raise StartupError('Invalid Telegram token format. Check your private credential source.')
                paired = load_pairing(data)
                chat_id = str(args.chat_id or (os.environ.get('TELEGRAM_CHAT_ID') if args.from_env else '') or '').strip()
                user_id = str(args.user_id or (os.environ.get('TELEGRAM_ALLOWED_USER_ID') if args.from_env else '') or '').strip()
                if not chat_id and not paired and sys.stdin.isatty():
                    paired = interactive_pair(data, token=explicit_token)
                if not chat_id and paired:
                    chat_id, user_id = str(paired['chat_id']).strip(), str(paired['user_id']).strip()
                user_id = user_id or chat_id
                if not chat_id or not user_id:
                    print('No Telegram pairing. Run radar bot-setup in an interactive terminal, or configure explicit IDs.', file=sys.stderr)
                    return 2
                if explicit_token is not None:
                    token = explicit_token
                elif (data/'telegram.token').exists() and paired:
                    from radar.credentials import read_secret_file
                    token = read_secret_file(data/'telegram.token')
                else:
                    token, _ = store.resolve('telegram', allow_env=args.from_env)
                if not token:
                    print('Telegram token missing. Run radar bot-setup or use --from-env/--secret-file.', file=sys.stderr)
                    return 2
                if paired and token.split(':',1)[0] != paired['bot_id']:
                    raise StartupError('Token belongs to a different bot. Stop polling and use radar bot-reset before pairing a new bot.')
                if not TOKEN_PATTERN.fullmatch(token):
                    raise StartupError('Invalid Telegram token format. Check pairing or credential configuration.')
                if args.command == 'start':
                    if chat_id != user_id or not str(chat_id).isdigit():
                        raise StartupError('One-command start requires a private Telegram chat and matching user ID.')
                    print('OpenRadar — preparing your local services.', flush=True)
                    import pyexpat
                    if tuple(int(x) for x in pyexpat.EXPAT_VERSION.removeprefix('expat_').split('.')) < (2, 7, 2):
                        print('Warning: XML feeds are disabled by the existing Expat security gate. Use a patched Python with Expat >= 2.7.2.')
                    managed_server = lifetime.enter_context(prepare_startup(app, args))
                    approve_launch_sources(app)
                else:
                    managed_server = None
                print('OpenRadar Telegram bot starting. Send /start in your paired private chat. Press Ctrl+C to stop.', flush=True)
                @contextmanager
                def bot_ai(app, ident):
                    cfg = app.ai_settings(ident)
                    key = None
                    if cfg['mode'] in CLOUD_PROVIDERS and cfg['activated'] and args.allow_cloud:
                        key, _ = store.resolve(cfg['mode'], allow_env=args.from_env,
                                               secret_file=args.ai_secret_file if cfg['mode'] == args.ai_secret_provider else None)
                    if managed_server is not None and cfg['mode'] == 'local' and cfg['activated']:
                        # Never trust an endpoint after the process we own has exited.
                        if managed_server.proc is not None and managed_server.proc.poll() is None:
                            yield {'ollama_endpoint':managed_server.endpoint, 'owned_no_cloud':True}
                        else:
                            yield {}
                    else:
                        with inference_options(app, ident, api_key=key, models_dir=args.ollama_models_dir) as options:
                            yield options
                last_status = [None]
                def status(message):
                    if last_status[0] != message:
                        print('Telegram: '+message, flush=True); last_status[0] = message
                from radar.background import BackgroundCollection
                collection = BackgroundCollection(app, ai_context=bot_ai,delivery_chat=chat_id)
                lifetime.callback(collection.close)
                try:
                    run_telegram_bot(app, token=token, allowed_chat_id=chat_id, allowed_user_id=user_id,
                                     max_polls=args.max_polls, poll_timeout=args.poll_timeout,
                                     action_lock=lambda: RunLock(data/'run.lock'), ai_context=bot_ai, on_status=status,
                                     collection=collection)
                except TelegramError as exc:
                    print(f'Telegram startup/polling stopped (status {exc.status or "network"}). Check token, connection, webhook and other running bot instances.', file=sys.stderr)
                    return 2
                return 0

        with Application(data, run_limit=args.max_requests if args.command == 'run' else 100) as app, RunLock(data / 'run.lock'):
            if args.command == 'setup':
                print(json.dumps(_guided_setup(app, store, non_interactive=args.non_interactive), indent=2))
            elif args.command == 'list':
                print(json.dumps([{'id': c['id'], 'name': c['name']} for c in app.list_radars()], indent=2))
            elif args.command == 'create':
                app.create(args.radar_id, args.name, args.keyword); print('Radar created. Sources remain disabled until approved.')
            elif args.command == 'edit':
                cfg = app.edit(args.radar_id, name=args.name, keywords=args.keyword, exclude=args.exclude)
                print(json.dumps({'id': cfg['id'], 'name': cfg['name'], 'keywords': cfg['keywords'], 'exclude': cfg['exclude']}, indent=2))
            elif args.command == 'duplicate':
                cfg = app.duplicate(args.source_id, args.destination_id, name=args.name)
                print(json.dumps({'id': cfg['id'], 'name': cfg['name']}, indent=2))
            elif args.command == 'credential':
                if args.cred_command == 'connect':
                    src = 'env' if args.from_env else ('file' if args.secret_file else args.source)
                    print(json.dumps(store.connect(args.provider, source=src, secret_file=args.secret_file), indent=2))
                elif args.cred_command == 'disconnect':
                    print(json.dumps(store.disconnect(args.provider), indent=2))
                else:
                    print(json.dumps(store.status(allow_env=args.from_env), indent=2))
            elif args.command == 'provider':
                if args.prov_command == 'activate':
                    accept = args.accept_privacy_cost
                    if args.mode in CLOUD_PROVIDERS:
                        print(_cloud_privacy_notice(args.mode), file=sys.stderr)
                    if args.mode in CLOUD_PROVIDERS and not accept:
                        if sys.stdin.isatty():
                            accept = input('Accept privacy and cost notice? [y/N] ').strip().lower() == 'y'
                    res = app.configure_ai(args.radar, mode=args.mode, model=args.model, activate=(args.mode != 'none'), privacy_notice_accepted=accept)
                    print(json.dumps(res, indent=2))
                elif args.prov_command == 'deactivate':
                    res = app.configure_ai(args.radar, mode='none', model=None, activate=False, privacy_notice_accepted=False)
                    print(json.dumps(res, indent=2))
                else:
                    print(json.dumps(app.ai_settings(args.radar), indent=2))
            elif args.command == 'deliver':
                token, _ = store.resolve('telegram', allow_env=args.from_env, secret_file=args.secret_file)
                consent = args.yes
                if not consent and sys.stdin.isatty():
                    consent = input(f'Send report {args.report_id} to Telegram chat {args.chat_id}? [y/N] ').strip().lower() == 'y'
                res = app.deliver(args.report_id, args.chat_id, consent=consent, token=token)
                print(json.dumps(res, indent=2))
            elif args.command == 'source':
                app.select_channels(args.radar)
                if args.source_command == 'people':
                    print(json.dumps(app.people_coverage(args.radar), ensure_ascii=False, indent=2))
                elif args.source_command == 'preset-coverage':
                    print(json.dumps(app.preset_coverage(args.radar), ensure_ascii=False, indent=2))
                elif args.source_command == 'review-preset':
                    print(json.dumps(app.preset_review(args.radar), ensure_ascii=False, indent=2))
                elif args.source_command == 'review-people':
                    print(json.dumps(app.people_review(args.radar), ensure_ascii=False, indent=2))
                elif args.source_command == 'discovery-proposals':
                    app.select_channels(args.radar)
                    from radar.discovery import proposals
                    proposals(app,[])
                    rows=app.con.execute('SELECT parent,url,channel,state FROM publication_proposals WHERE radar=? ORDER BY parent,url LIMIT 100',(args.radar,)).fetchall()
                    print(json.dumps([dict(zip(('parent','url','channel','state'),row)) for row in rows],ensure_ascii=False,indent=2))
                elif args.source_command == 'review-free':
                    print(json.dumps(app.free_source_review(args.radar), ensure_ascii=False, indent=2))
                elif args.source_command == 'approve-free':
                    if not args.yes:
                        print('Sources remain disabled. Review exact free endpoints, then confirm with --yes.'); return 2
                    count=app.approve_free_sources(args.radar,args.review)
                    print(f'Approved {count} new free channels. Limits, health and cooldowns unchanged.')
                elif args.source_command == 'approve-people':
                    if not args.yes:
                        print('Author channels remain disabled. Review exact endpoints, then confirm with --yes.'); return 2
                    count = app.approve_people(args.radar, args.review)
                    print(f'Approved {count} new author channels. Limits and cooldowns unchanged.')
                elif args.source_command == 'approve-preset':
                    if not args.yes:
                        print('Preset channels remain disabled. Review with `source review-preset`, then confirm with --yes.'); return 2
                    count = app.approve_preset(args.radar, args.review)
                    print(f'Saved preset approval; newly approved channels: {count}. Unsupported, excluded, credential-required and policy-unknown channels remain inactive.')
                elif args.source_command == 'list':
                    print(json.dumps([{**plan, 'id': ident, 'approved': ident in app.approved()} for ident, plan in app.plans.items()], indent=2))
                elif args.source_command == 'approve':
                    plan = app.plans[args.source_id]
                    print('Review public endpoint:', plan['endpoint'])
                    print('No credentials or payment. HN: one list + at most two details. Feed: robots check first. No article crawling. Limits/TTLs always apply.')
                    if not args.yes and (not sys.stdin.isatty() or input('Approve this source for this installation? [y/N] ').strip().lower() != 'y'):
                        print('Source remains disabled.'); return 2
                    app.approve(args.source_id); print('Source approved; seed files unchanged.')
                else:
                    app.disable(args.source_id)
                    print('Source disabled.')
            elif args.command == 'digest':
                period='weekly' if args.period=='week' else 'primary'
                if args.fixtures:
                    from radar.digest_demo import save
                    result=save(app,args.radar_id,period,args.language)
                else:
                    from radar import editions
                    from radar.articles import begin_analysis
                    from radar.newspaper import AnalysisPending, EditorialFailure
                    job_id=args.analysis_job_id or str(uuid.uuid4())
                    with ExitStack() as stack:
                        frozen=begin_analysis(app,job_id,args.radar_id,period,language=args.language)
                        finish_reason=None
                        options={}
                        if frozen:
                            remaining=frozen['deadline']-app.now()-editions.FINALIZATION_SECONDS
                            if frozen['finished_at'] is not None:
                                finish_reason='finished'
                            elif remaining<=0:
                                finish_reason='deadline'
                            elif frozen['items']:
                                options=stack.enter_context(inference_options(app,args.radar_id,startup_timeout=min(15,remaining)))
                        else:
                            options=stack.enter_context(inference_options(app,args.radar_id))
                        try:
                            result=app.digest(args.radar_id,period,language=args.language,
                                              analysis_job_id=job_id if frozen or args.analysis_job_id else None,
                                              analysis_finish_reason=finish_reason,
                                              analysis_on_preflight=lambda estimate: print(
                                                  editions.format_preflight(estimate,args.language),file=sys.stderr),**options)
                        except AnalysisPending as exc:
                            print(f'Analysis paused. Resume with --analysis-job-id {exc.job_id}.',file=sys.stderr)
                            return 2
                        except EditorialFailure as exc:
                            empty={'model_no_eligible_materials':('Нет подходящих материалов за период.','No eligible material in this period.'),
                                   'model_no_validated_stories':('Ни один раздел не прошёл проверку.','No story passed validation.')}
                            if exc.code not in empty:
                                raise
                            print(empty[exc.code][0 if args.language=='ru' else 1],file=sys.stderr)
                            return 2
                if args.format=='html':
                    from radar.articles import render_html
                    body=render_html(result['article'])
                elif args.format=='json':body=json.dumps(result,ensure_ascii=False,indent=2)
                else:body=result['article']['markdown']
                if args.output:write_private(args.output,body.encode())
                else:print(body)
            elif args.command == 'run':
                sources = args.source
                identifiers = [c['id'] for c in app.list_radars()] if args.all else [args.radar_id or 'ai-engineering']
                if args.output and args.output.exists(): raise ValueError('output exists; refusing overwrite')
                partial = False
                outputs = []
                for ident in identifiers:
                    ai_cfg = app.ai_settings(ident)
                    api_key = None
                    if not args.fixtures and ai_cfg['mode'] in CLOUD_PROVIDERS and ai_cfg['activated']:
                        if args.all and args.secret_file:
                            raise ValueError('use provider-specific environment or Keychain credentials for --all')
                        api_key, _ = store.resolve(ai_cfg['mode'], allow_env=args.from_env, secret_file=args.secret_file)
                    with inference_options(app, ident, api_key=api_key, models_dir=args.ollama_models_dir, fixtures=args.fixtures) as options:
                        result = app.run(ident, sources, fixtures=args.fixtures, window=args.window, **options)
                    outputs.append({'radar': ident, 'items': result['items'], 'coverage': result['context'], 'ai_summary': result['ai_summary'], 'new': result['new'], 'duplicates': result['duplicates'], 'markdown': result['report']})
                    if args.format == 'markdown':
                        print(result['report'])
                        print(f'Coverage: synthetic={4 if args.fixtures else 0}; new={result["new"]} duplicates={result["duplicates"]}; outbound_attempts={result["attempts"]}; cache_hits={result["cache_hits"]}; AI mode={result["context"]["AI_mode"]}')
                    partial = partial or any(c['state'] not in ('fetched', 'cached', 'unchanged', 'offline') for c in result['coverage'])
                content = json.dumps(outputs, indent=2) + '\n' if args.format == 'json' else '\n'.join(o['markdown'] for o in outputs)
                if args.format == 'json': print(content)
                if args.output: write_private(args.output, content.encode())
                if not args.fixtures and not any(o['coverage']['endpoint_counts']['scheduled'] for o in outputs):
                    print('No eligible sources approved. Review radar source list.', file=sys.stderr)
                    return 2
                if partial: return 3
            elif args.command == 'history':
                if args.show is None:
                    print(json.dumps(app.history(), indent=2))
                else:
                    row = app.con.execute('SELECT markdown FROM reports WHERE id=?', (args.show,)).fetchone()
                    if row is None: raise ValueError('unknown report')
                    print(row[0])
            elif args.command == 'backup':
                app.backup(args.destination); print('Private SQLite backup created.')
            elif args.command == 'preset':
                if args.preset_command == 'import':
                    print(json.dumps(app.preview_import(args.directory), indent=2))
                    if args.preview: return 0
                    app.import_preset(args.directory, replace=args.replace); print('Preset imported; user keyword/exclusion/report overrides preserved. No source activated.')
                else:
                    app.export(args.radar_id, args.directory); print('Declarative preset exported without credentials, reports or source approvals.')
        return 0
    except StartupError as exc:
        print(str(exc), file=sys.stderr); return 2
    except (KeyboardInterrupt, EOFError):
        print('Cancelled; reserved attempts remain counted.', file=sys.stderr); return 130
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error, Deferred):
        print('Operation failed. Check input/schema, private directory permissions, source approval and active-run lock. No limits were bypassed.', file=sys.stderr); return 2
