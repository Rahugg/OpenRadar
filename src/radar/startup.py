"""One-command startup. Explicit downloads, private pairing, reviewed publication approval."""
import os
import re
import shutil
import stat
import sys
from contextlib import contextmanager, ExitStack
from pathlib import Path

from radar.governor import RunLock
from radar.inference import OwnedOllamaServer, verify_local_ollama_model, is_cloud_model_alias

RADAR = 'ai-engineering'
TOKEN_PATTERN = re.compile(r'[0-9]{5,}:[A-Za-z0-9_-]{10,}')
MODEL_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,90}(?::[A-Za-z0-9][A-Za-z0-9_.-]{0,90})?')
MODEL_SIZES = {'qwen3.5:4b': 4, 'qwen3.5:9b': 8}


class StartupError(ValueError):
    """Fixed, safe user-facing messages only; never include external exception text."""


def read_telegram_env(path):
    """Read only Telegram token from an explicitly selected owner-only dotenv file.

    No shell evaluation, interpolation, exports, sourcing, or environment mutation.
    Other ordinary assignments are ignored; private IDs always require pairing.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            info = os.fstat(f.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > 16384):
                raise ValueError()
            raw = f.read(16385)
        if len(raw) > 16384:
            raise ValueError()
        token = None
        for line in raw.decode('utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            name, sep, value = line.partition('=')
            if not sep or not re.fullmatch(r'[A-Z_][A-Z0-9_]*', name.strip()):
                raise ValueError()
            if name.strip() == 'TELEGRAM_BOT_TOKEN':
                if token is not None:
                    raise ValueError()
                token = value.strip()
                if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
                    token = token[1:-1]
        if not TOKEN_PATTERN.fullmatch(token or ''):
            raise ValueError()
        return token
    except (OSError, ValueError, UnicodeError):
        raise StartupError('Invalid Telegram env file. Use an owner-only regular 0600 file with one TELEGRAM_BOT_TOKEN assignment; no shell syntax.') from None


def approve_launch_sources(app, *, output=print):
    """Approve exact qualified preset publications and report each admission state."""
    with RunLock(app.data/'run.lock'):
        review = app.free_source_review(RADAR)
        from radar.channels import editorial_channel, policy_state, publication_channel
        before = set(app.approved())
        manual_exclusions = {row[0] for row in app.con.execute(
            'SELECT source FROM channel_exclusions WHERE radar=?', (RADAR,))}
        scope_exclusions = {
            ident for ident, plan in app.plans.items()
            if not editorial_channel(RADAR, plan) or plan.get('article_paths')
        }
        # Count only ordinary publication plans. GitHub/release adapters and
        # individually reviewed linked-article scopes stay outside this path.
        publication_plans = {
            ident: plan for ident, plan in app.plans.items()
            if editorial_channel(RADAR, plan) and not plan.get('article_paths')
        }
        eligible_ids = {
            ident for ident, plan in publication_plans.items()
            if policy_state(plan) is None
        }
        qualified_ids = {plan['id'] for plan in review['channels']}
        health_blocked = {
            ident for ident, plan in publication_plans.items()
            if (row := app.con.execute('SELECT state FROM source_health WHERE url=?',
                                       (plan['endpoint'],)).fetchone())
            and row[0] in ('restricted', 'stale')
        }
        policy_blocked = {
            ident for ident, plan in publication_plans.items()
            if policy_state(plan) is not None
        }
        # Preserve manual exclusions/cache/budgets; withdraw only unqualified
        # newspaper grants left by older launch/preset approval behavior.
        with app.con:
            for ident, plan in app.plans.items():
                if not publication_channel(RADAR, plan):
                    app.con.execute('DELETE FROM channel_approvals WHERE radar=? AND source=?', (RADAR, ident))
                    app.con.execute('DELETE FROM preset_channel_grants WHERE radar=? AND source=?', (RADAR, ident))
        newly_approved = (
            app.approve_free_sources(RADAR, review['fingerprint'], skip_ids=health_blocked)
            if review['channels'] else 0
        )
        after = set(app.approved())
        retained = (qualified_ids & before) - manual_exclusions
        unapproved = qualified_ids - after
        summary = {
            'examined': len(app.plans),
            'eligible_candidates': len(eligible_ids),
            'qualified_exact_plans': len(qualified_ids),
            'newly_approved': newly_approved,
            'retained_approvals': len(retained),
            'manual_exclusions': len(manual_exclusions & set(publication_plans)),
            'excluded_plans': len(scope_exclusions | (manual_exclusions & set(publication_plans))),
            'policy_blocks': len(policy_blocked),
            'health_blocks': len(health_blocked),
            'unqualified_plans': len(eligible_ids - qualified_ids),
            'unapproved_plans': len(unapproved),
        }
        total = sum(publication_channel(RADAR, app.plans[i]) for i in after if i in app.plans)
        eligible = len(qualified_ids)
    output(
        f'Collection-verified publication sources approved: {total}/{eligible} total '
        f'({newly_approved} new). Examined {summary["examined"]}; eligible '
        f'{summary["eligible_candidates"]}; qualified exact plans '
        f'{summary["qualified_exact_plans"]}; retained approvals '
        f'{summary["retained_approvals"]}; manual exclusions '
        f'{summary["manual_exclusions"]}; excluded plans {summary["excluded_plans"]}; '
        f'policy blocks {summary["policy_blocks"]}; '
        f'health blocks {summary["health_blocks"]}; unqualified '
        f'{summary["unqualified_plans"]}; unapproved {summary["unapproved_plans"]}. '
        'GitHub, release and linked-article plans excluded; approval is not a reachability claim.'
    )
    return summary


def recommended_model():
    return 'qwen3.5:4b'


def valid_model(model):
    # No arbitrary URLs, registry endpoints, paths, or cloud aliases.
    if not MODEL_PATTERN.fullmatch(model or '') or is_cloud_model_alias(model):
        raise StartupError('Select a local model tag, such as qwen3.5:4b; URLs and cloud aliases are not allowed.')
    return model if ':' in model else model + ':latest'


@contextmanager
def prepare_startup(app, args, *, output=print, ask=None, interactive=None):
    """Configure primary radar once, hold owned Ollama throughout bot lifetime.

    No real news, API keys, or cloud inference are accessed here. The normal
    collector and provider controls remain in force on later button actions.
    """
    ask = input if ask is None else ask
    interactive = sys.stdin.isatty() if interactive is None else interactive
    cfg = app.ai_settings(RADAR)
    existing = app.con.execute('SELECT 1 FROM radar_ai_settings WHERE radar=?', (RADAR,)).fetchone()
    selection = None
    if args.no_ai:
        selection = 'none'
    elif args.model:
        selection = 'local'
    elif not existing:
        if not interactive:
            raise StartupError('First launch requires a terminal, or select --no-ai / --model explicitly.')
        output('Choose AI: [1] Local Ollama (recommended), [2] No AI')
        choice = ask('AI mode [1/2, default 1]: ').strip() or '1'
        if choice not in ('1', '2'):
            raise StartupError('Choose 1 or 2; no settings changed.')
        selection = 'local' if choice == '1' else 'none'
    mode = selection or cfg['mode']
    if mode != 'local' or (selection is None and not cfg['activated']):
        if selection == 'none':
            with RunLock(app.data/'run.lock'):
                app.configure_ai(RADAR, mode='none', activate=False)
        output('AI: no local model required.' if mode == 'none' else 'AI: existing provider configuration retained; cloud remains explicit opt-in.')
        yield None
        return

    model = valid_model(args.model or (cfg['model'] if selection is None else recommended_model()))
    directory = (args.ollama_models_dir or Path.home()/'.ollama/models').expanduser().resolve()
    if not OwnedOllamaServer.executable():
        output('Ollama is not installed. Install the official app from https://ollama.com/download (no Homebrew required).')
        if not interactive or ask('After installing Ollama, press Enter to continue (or type n to cancel): ').strip().lower() == 'n' or not OwnedOllamaServer.executable():
            raise StartupError('Ollama not found. Re-run ./run after installing it, or use ./run --no-ai.')
    output('Starting private local Ollama (cloud disabled)…')
    with ExitStack() as stack:
        try:
            server = stack.enter_context(OwnedOllamaServer(directory))
            installed = server.installed_models()
            if model not in installed:
                # Automatic downloads are limited to the reviewed default models.
                if model not in MODEL_SIZES:
                    raise StartupError('Custom model is not installed. Download it separately, then rerun, or choose Qwen3.5 4B/9B.')
                size = MODEL_SIZES[model]
                if shutil.disk_usage(directory).free < (size+2)*1024**3:
                    raise StartupError('Not enough free disk space for the selected model plus working space.')
                output(f'{model} is missing. Model download may use approximately {size} GB and take several minutes.')
                if not args.download_model and (not interactive or ask('Download now? [y/N] ').strip().lower() not in ('y','yes')):
                    raise StartupError('Model download not approved. Re-run ./run to approve, or ./run --no-ai.')
                server.pull_model(model)
            verify_local_ollama_model(server.endpoint, model, owned_no_cloud=True)
            if cfg['mode'] != 'local' or not cfg['activated'] or cfg['model'] != model:
                with RunLock(app.data/'run.lock'):
                    app.configure_ai(RADAR, mode='local', model=model, activate=True,
                                     max_requests_per_day=cfg['max_requests_per_day'],
                                     max_estimated_usd_per_day=cfg['max_estimated_usd_per_day'],
                                     estimated_usd_per_request=cfg['estimated_usd_per_request'])
            output(f'Local AI ready: {model} (model metadata verified; inference runs on demand).')
        except StartupError:
            raise
        except (ValueError, OSError):
            raise StartupError('Local Ollama setup failed. Check port 11435, model files, available disk space and Ollama version. No cloud fallback was enabled. You can retry or use ./run --no-ai.') from None
        yield server
