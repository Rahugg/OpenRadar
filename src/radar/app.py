"""Application operations shared by interactive and noninteractive CLI paths."""

import hashlib
import json
import os
import re
import sqlite3
import stat
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from radar.collect import Collector
from radar.channels import editorial_channel, publication_channel, load_publication_qualifications, apply_publication_qualifications, PRESET, registry_fingerprints, resolve_channels
from radar.delivery import deliver_telegram, init_delivery_schema
from radar.inference import configure_ai_settings, get_ai_settings, init_inference_schema, summarize_with_evidence
from radar.scheduler import collect_selected, endpoint_counts, snapshot
from radar.config import read_file, validate_bundle, validate_schema, validate_saved_bundle
from radar.core import parse_json, render_report, ranked_items
from radar.demo import fixture_items
from radar.editorial import relevant_publication, relevance_terms


def project_root():
    return Path(__file__).resolve().parents[2]


def write_private(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)


def _registry_migration_identity(registry, entry):
    return {
        'name': entry['name'],
        'x_handle': entry.get('x_handle'),
        'url': entry.get('profile_url') if registry == 'people' else entry.get('url'),
        'category': entry.get('category' if registry == 'people' else 'kind'),
    }


def _apply_seed_migrations(registry, existing_entries, incoming_entries, migrations, *,
                          add_targets=True, merge_missing=True):
    existing = {entry['id']: entry for entry in existing_entries}
    incoming = {entry['id']: entry for entry in incoming_entries}
    registry_migrations = [row for row in migrations
                          if row['baseline_id'].startswith(registry + ':')]
    sources = {row['baseline_id'].split(':', 1)[1] for row in registry_migrations}

    def matches(entry, migration):
        return _registry_migration_identity(registry, entry) == migration['identity']

    def apply_identity(existing_entry, incoming_entry):
        merged = {**incoming_entry, **existing_entry}
        identity_fields = ['name', 'profile_url', 'x_handle', 'category'] if registry == 'people' else ['name', 'url', 'kind']
        for field in identity_fields:
            if field in incoming_entry:
                merged[field] = incoming_entry[field]
            else:
                merged.pop(field, None)
        return merged

    # Correct same-ID identities in place. Preserve enabled state and any local
    # fields, and leave already-current records untouched on repeat imports.
    for migration in registry_migrations:
        source_id = migration['baseline_id'].split(':', 1)[1]
        target_id = migration['current_id'].split(':', 1)[1]
        if source_id != target_id:
            continue
        current = incoming.get(target_id)
        if current is None:
            raise ValueError(f'{registry} migration target is missing: {target_id}')
        prior = existing.get(source_id)
        if prior is not None and not matches(prior, migration):
            from radar.discovery import merge_candidates
            other_entries = [entry for entry_id, entry in existing.items() if entry_id != source_id]
            _, conflicts = merge_candidates(other_entries, [{**current, 'enabled': False}])
            if conflicts:
                raise ValueError(f'{registry} migration target conflicts with an existing identity: {source_id}')
            existing[source_id] = apply_identity(prior, current)

    # Remove all obsolete baseline IDs before installing mapped destinations so
    # one migration can safely take another migration source's former ID.
    for migration in registry_migrations:
        source_id = migration['baseline_id'].split(':', 1)[1]
        target_id = migration['current_id'].split(':', 1)[1]
        if source_id != target_id:
            existing.pop(source_id, None)

    for migration in registry_migrations:
        source_id = migration['baseline_id'].split(':', 1)[1]
        target_id = migration['current_id'].split(':', 1)[1]
        if source_id == target_id:
            if target_id not in existing:
                current = incoming.get(target_id)
                if current is None:
                    raise ValueError(f'{registry} migration target is missing: {target_id}')
                existing[target_id] = {**current, 'enabled': False}
            continue
        current = incoming.get(target_id)
        if current is None:
            raise ValueError(f'{registry} migration target is missing: {target_id}')
        prior = existing.get(target_id)
        if prior is not None and not matches(prior, migration):
            raise ValueError(f'{registry} migration target conflicts with existing record {target_id}')
        if prior is None:
            if not add_targets:
                continue
            from radar.discovery import merge_candidates
            merged, conflicts = merge_candidates(list(existing.values()), [{**current, 'enabled': False}])
            if conflicts:
                raise ValueError(f'{registry} migration target conflicts with an existing identity: {target_id}')
            existing = {entry['id']: entry for entry in merged}

    if merge_missing:
        for entry_id, entry in incoming.items():
            if entry_id not in existing:
                existing[entry_id] = {**entry, 'enabled': False}
    return list(existing.values())


class Application(Collector):
    def __init__(self, data, root=None, **kwargs):
        self.data = Path(data)
        self.root = root if root is not None else project_root()
        super().__init__(self.data / 'radar.sqlite3', root=self.root, bind_default=False, **kwargs)
        with self.con:
            self.con.execute('CREATE TABLE IF NOT EXISTS radar_channel_origin (radar TEXT PRIMARY KEY, mode TEXT NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS radars (id TEXT PRIMARY KEY, config TEXT NOT NULL, bundle TEXT NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS report_runs (report INTEGER PRIMARY KEY REFERENCES reports(id), radar TEXT NOT NULL, coverage TEXT NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS idempotent_reports (request_key TEXT PRIMARY KEY, report INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE)')
            self.con.execute('CREATE TABLE IF NOT EXISTS reported (radar TEXT NOT NULL, identity TEXT NOT NULL, fingerprint TEXT NOT NULL, PRIMARY KEY(radar,identity))')
        init_inference_schema(self.con)
        init_delivery_schema(self.con)
        from radar.preferences import initialize
        initialize(self.con)
        from radar.articles import initialize as initialize_articles
        initialize_articles(self.con)
        from radar.source_checks import initialize as initialize_checks
        initialize_checks(self.con)
        if not self.con.execute('SELECT 1 FROM radars WHERE id=?', ('ai-engineering',)).fetchone():
            self.import_preset(self.root / PRESET)
        self.select_channels('ai-engineering')

    def config(self, ident):
        row = self.con.execute('SELECT config FROM radars WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise ValueError('unknown radar')
        return parse_json(row[0].encode())

    def create(self, ident, name, keywords):
        if not re.fullmatch('[a-z0-9-]{1,80}', ident):
            raise ValueError('invalid radar identifier')
        bundle = validate_bundle(self.root / 'presets/ai-engineering', self.root)
        bundle.pop('channels', None)
        config = bundle['radar']
        config.update(id=ident, name=name, description='Custom user radar', topics=list(keywords), keywords=list(keywords))
        for registry in ('people', 'sources', 'projects', 'discovery'):
            bundle[registry] = {'schema_version': 1, 'entries': []}
        bundle['report_template'] = '# Custom briefing\nSource-grounded metadata and explicit coverage.\n'
        validate_schema(config, parse_json(read_file(self.root / 'schemas/radar.schema.json')))
        with self.con:
            self.con.execute('INSERT INTO radars VALUES (?,?,?)', (ident, json.dumps(config), json.dumps(bundle)))

    def edit(self, ident, *, name=None, keywords=None, exclude=None):
        row = self.con.execute('SELECT config, bundle FROM radars WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise ValueError('unknown radar')
        config = parse_json(row[0].encode())
        bundle = parse_json(row[1].encode())
        if name is not None:
            config['name'] = name
        if keywords is not None:
            config['keywords'] = list(keywords)
        if exclude is not None:
            config['exclude'] = list(exclude)
        bundle['radar'] = config
        validate_schema(config, parse_json(read_file(self.root / 'schemas/radar.schema.json')))
        with self.con:
            self.con.execute('UPDATE radars SET config=?, bundle=? WHERE id=?', (json.dumps(config), json.dumps(bundle), ident))
        return config

    def duplicate(self, src_ident, dst_ident, *, name=None):
        if not re.fullmatch('[a-z0-9-]{1,80}', dst_ident):
            raise ValueError('invalid radar identifier')
        if self.con.execute('SELECT 1 FROM radars WHERE id=?', (dst_ident,)).fetchone():
            raise ValueError('destination radar already exists')
        row = self.con.execute('SELECT config, bundle FROM radars WHERE id=?', (src_ident,)).fetchone()
        if row is None:
            raise ValueError('unknown source radar')
        config = parse_json(row[0].encode())
        bundle = parse_json(row[1].encode())
        config['id'] = dst_ident
        if name is not None:
            config['name'] = name
        else:
            config['name'] = f"{config['name']} (Copy)"
        bundle['radar'] = config
        validate_schema(config, parse_json(read_file(self.root / 'schemas/radar.schema.json')))
        with self.con:
            self.con.execute('INSERT INTO radars VALUES (?,?,?)', (dst_ident, json.dumps(config), json.dumps(bundle)))
        return config

    def import_preset(self, directory, *, replace=False):
        bundle, seed_migrations = validate_bundle(Path(directory), self.root, include_seed_migrations=True)
        ident = bundle['radar']['id']
        existing = self.con.execute('SELECT config,bundle FROM radars WHERE id=?', (ident,)).fetchone()
        if existing:
            if not replace:
                raise ValueError('existing radar; preview and explicitly approve replacement')
            previous = parse_json(existing[0].encode())
            for field in ('name', 'keywords', 'exclude', 'freshness', 'report', 'timezone', 'language'):
                bundle['radar'][field] = previous[field]
            old_bundle = parse_json(existing[1].encode())
            for registry in ('people', 'sources', 'projects', 'discovery'):
                bundle[registry]['entries'] = _apply_seed_migrations(
                    registry, old_bundle[registry]['entries'], bundle[registry]['entries'], seed_migrations
                )
        validate_saved_bundle(bundle, self.root)
        with self.con:
            self.con.execute('INSERT INTO radars VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET config=excluded.config,bundle=excluded.bundle', (ident, json.dumps(bundle['radar']), json.dumps(bundle)))
            bundled = Path(directory).resolve() == (self.root / PRESET).resolve()
            self.con.execute('INSERT OR REPLACE INTO radar_channel_origin VALUES (?,?)',
                             (ident, 'bundled' if bundled else 'imported'))
            if not bundled:
                self.bind(ident, {})
        self.select_channels(ident)
        return ident

    def preview_import(self, directory):
        bundle, seed_migrations = validate_bundle(Path(directory), self.root, include_seed_migrations=True)
        ident = bundle['radar']['id']
        row = self.con.execute('SELECT bundle FROM radars WHERE id=?', (ident,)).fetchone()
        if not row:
            return {'id': ident, 'operation': 'new radar', 'activation': 'none'}
        old = parse_json(row[0].encode())
        changes = []
        migration_sources = set()
        migrated_targets = set()
        for migration in seed_migrations:
            registry = migration['baseline_id'].split(':', 1)[0]
            source_id = migration['baseline_id'].split(':', 1)[1]
            target_id = migration['current_id'].split(':', 1)[1]
            previous_registry = {entry['id']: entry for entry in old[registry]['entries']}
            previous_source = previous_registry.get(source_id)
            if previous_source is not None and (source_id != target_id or
                                                not _registry_migration_identity(registry, previous_source) == migration['identity']):
                changes.append({'registry': registry, 'id': source_id,
                                'action': 'migrate identity to ' + migration['current_id']})
                if source_id != target_id:
                    migration_sources.add(registry + ':' + source_id)
                    migrated_targets.add(registry + ':' + target_id)
        for registry in ('people', 'sources', 'projects', 'discovery'):
            previous = {e['id']: e for e in old[registry]['entries']
                        if registry + ':' + e['id'] not in migration_sources}
            incoming = {e['id']: e for e in bundle[registry]['entries']}
            for key in sorted(previous.keys() | incoming.keys()):
                if registry + ':' + key in migrated_targets:
                    continue
                if key not in previous:
                    changes.append({'registry': registry, 'id': key, 'action': 'add disabled'})
                elif key not in incoming:
                    changes.append({'registry': registry, 'id': key, 'action': 'retain existing'})
                elif previous[key] != incoming[key]:
                    changes.append({'registry': registry, 'id': key, 'action': 'preserve existing pending field review', 'fields': sorted(k for k in previous[key].keys() | incoming[key].keys() if previous[key].get(k) != incoming[key].get(k))})
        previous = {r['id']: r for r in old.get('channels', {}).get('entries', [])}
        incoming = {r['id']: r for r in bundle.get('channels', {}).get('entries', [])}
        for key in sorted(previous.keys() | incoming.keys()):
            if previous.get(key) != incoming.get(key):
                changes.append({'registry': 'channels', 'id': key, 'action': 'import disabled' if key in incoming else 'remove channel'})
        return {'id': ident, 'activation': 'none', 'existing_radar_overrides': 'preserved', 'changes': changes}

    def export(self, ident, directory):
        row = self.con.execute('SELECT bundle FROM radars WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise ValueError('unknown radar')
        bundle = parse_json(row[0].encode())
        origin = self.con.execute('SELECT mode FROM radar_channel_origin WHERE radar=?', (ident,)).fetchone()
        if ident == 'ai-engineering' and (origin is None or origin[0] == 'bundled') and 'channels' in self.reviewed:
            bundle['channels'] = self.reviewed['channels']
        files = bundle['radar'].setdefault('files', {})
        files['channels'] = files.get('channels') or 'channels.json'
        bundle.setdefault('channels', {'schema_version': 1, 'entries': []})
        validate_saved_bundle(bundle, self.root)
        directory.mkdir(mode=0o700)  # no overwrite or merge with private files
        # Preserve declared custom file names for imported presets.
        write_private(directory / 'radar.yaml', (json.dumps(bundle['radar'], indent=2) + '\n').encode())
        for kind in ('people', 'sources', 'projects', 'discovery'):
            name = files.get(kind, kind + '.yaml')
            write_private(directory / name, (json.dumps(bundle[kind], indent=2) + '\n').encode())
        channel_name = files['channels']
        write_private(directory / channel_name, (json.dumps(bundle['channels'], indent=2) + '\n').encode())
        report_name = files.get('report', 'report.md')
        write_private(directory / report_name, bundle['report_template'].encode())
        if ident == 'ai-engineering':
            baseline = read_file(self.root / PRESET / 'identity-baseline.json')
            write_private(directory / 'identity-baseline.json', baseline)

    def select_channels(self, ident, *, explicit=False):
        saved = self.con.execute('SELECT config, bundle FROM radars WHERE id=?', (ident,)).fetchone()
        if not saved:
            raise ValueError('unknown radar')
        saved_config = parse_json(saved[0].encode())
        bundle = parse_json(saved[1].encode())
        origin = self.con.execute('SELECT mode FROM radar_channel_origin WHERE radar=?', (ident,)).fetchone()
        bundled = ident == 'ai-engineering' and (origin is None or origin[0] == 'bundled')
        if bundled:
            # Old databases predate channels.json. Always obtain reviewed routing
            # from the installed bundle and apply only the pinned seed lineage
            # before preserving other local registry entries.
            from radar.discovery import merge_candidates
            changed=False
            for registry in ('people','sources','projects','discovery'):
                if self.seed_migrations:
                    migrated = _apply_seed_migrations(
                        registry, bundle[registry]['entries'], self.reviewed[registry]['entries'], self.seed_migrations,
                        add_targets=False, merge_missing=False,
                    )
                    if migrated != bundle[registry]['entries']:
                        bundle[registry]['entries'] = migrated
                        changed = True
                candidates = [{**entry, 'enabled': False} for entry in self.reviewed[registry]['entries']]
                pending_migration_targets = {
                    migration['current_id'].split(':', 1)[1]
                    for migration in self.seed_migrations
                    if migration['current_id'].startswith(registry + ':')
                    and migration['current_id'].split(':', 1)[1]
                    not in {entry['id'] for entry in bundle[registry]['entries']}
                }
                merged, conflicts = merge_candidates(bundle[registry]['entries'], candidates)
                migration_conflict = next((row['candidate'] for row in conflicts
                                           if row.get('candidate') in pending_migration_targets), None)
                if migration_conflict:
                    raise ValueError(f'{registry} migration target conflicts with existing identity {migration_conflict}')
                if merged != bundle[registry]['entries']:
                    bundle[registry]['entries']=merged
                    changed=True
            current_channels = self.reviewed.get('channels', {'schema_version': 1, 'entries': []})
            if bundle.get('channels') != current_channels:
                bundle['channels'] = current_channels
                changed = True
            # Older saved databases predate radar.files.channels. Match export's
            # fallback before validating or persisting their normalized bundle.
            files = bundle['radar'].setdefault('files', {})
            if not files.get('channels'):
                files['channels'] = 'channels.json'
                changed = True
            if saved_config.get('files', {}).get('channels') != files['channels']:
                saved_config.setdefault('files', {})['channels'] = files['channels']
                changed = True
            validate_saved_bundle(bundle, self.root)
            if changed:
                # Only append inert reviewed candidates; never overwrite local
                # records/configuration or confer channel approval.
                with self.con:
                    self.con.execute('UPDATE radars SET config=?, bundle=? WHERE id=?',
                                     (json.dumps(saved_config), json.dumps(bundle), ident))
        elif explicit and origin is None and 'channels' not in bundle:
            # Custom radars can explicitly select an installation-approved channel.
            self.bind('ai-engineering', resolve_channels(self.reviewed, self.reviewed, self.matrix_denials,
                                                         record_policies=self.matrix_record_policies),
                      record_fingerprints=registry_fingerprints(self.reviewed))
            return
        plans = resolve_channels(bundle, self.reviewed, self.matrix_denials,
                                 record_policies=self.matrix_record_policies)
        if ident == 'ai-engineering':
            plans = apply_publication_qualifications(plans, load_publication_qualifications(self.root))
        self.bind(ident, plans, record_fingerprints=registry_fingerprints(bundle))

    def channel_snapshot(self, ident):
        self.select_channels(ident)
        latest = self.con.execute('SELECT coverage FROM report_runs WHERE radar=? ORDER BY report DESC LIMIT 1', (ident,)).fetchone()
        return snapshot(self, json.loads(latest[0]) if latest else [])

    def list_radars(self):
        return [json.loads(row[0]) for row in self.con.execute('SELECT config FROM radars ORDER BY id')]

    def people_coverage(self, ident):
        from radar.people import coverage
        return coverage(self, ident)

    def people_review(self, ident):
        from radar.people import review
        return review(self, ident)

    def preset_coverage(self, ident):
        from radar.people import preset_coverage
        return preset_coverage(self, ident)

    def approve_preset(self, ident, fingerprint=None):
        from radar.people import approve_preset
        return approve_preset(self, ident, fingerprint)

    def preset_review(self, ident):
        from radar.people import preset_review
        return preset_review(self, ident)

    def approve_people(self, ident, fingerprint):
        from radar.people import approve
        return approve(self, ident, fingerprint)

    def free_source_review(self, ident):
        from radar.people import review
        return review(self, ident, authors_only=False)

    def approve_free_sources(self, ident, fingerprint, *, skip_ids=()):
        from radar.people import approve
        return approve(self, ident, fingerprint, authors_only=False, skip_ids=skip_ids)

    def digest(self, ident, period='primary', *, language='ru', on_progress=None,
               editorial_overrides=None, **options):
        from radar.articles import prepare
        return prepare(self,ident,period,language=language,on_progress=on_progress,
                       editorial_overrides=editorial_overrides,**options)

    def collect_for_digest(self, ident, period='primary', *, on_progress=None, sources=None, window_end=None):
        """Refresh approved editorial channels, persisting observations only."""
        if period not in ('primary', 'weekly'):
            raise ValueError('unsupported digest period')
        self.select_channels(ident)
        plans = self.plans
        approved = [
            source for source in self.approved()
            if source in plans and self.gate(source) is None
        ]
        excluded = []
        if ident == 'ai-engineering':
            excluded = [source for source in approved if not editorial_channel(ident, plans[source])]
            excluded_sources = set(excluded)
            approved = [source for source in approved if source not in excluded_sources
                        and publication_channel(ident, plans[source])]
        if on_progress:
            on_progress('checking', registered=sum(publication_channel(ident, p) for p in plans.values()), approved=len(approved))
        if sources is not None:
            approved = [source for source in approved if source in sources]
        from radar.source_checks import reusable, record
        checks={source:check for source in approved if (check:=reusable(self,source)) is not None}
        items, outcomes = collect_selected(self, [source for source in approved if source not in checks], on_progress=on_progress)
        self.store.save_items(items)
        if checks:
            from radar.articles import _saved_items
            saved,_=_saved_items(self,ident,168 if period=='weekly' else 24,window_end=window_end)
            items.extend(item for item in saved if any(channel in checks for channel,_,_ in item.channel_provenance))
            outcomes.extend(checks.values())
        parsed = [row for row in outcomes if row['state'] in {'fetched', 'cached', 'unchanged'}]
        counts = endpoint_counts(outcomes)
        from radar.articles import _editorial_noise
        config = self.config(ident)
        hours = 168 if period == 'weekly' else 24
        end = self.now() if window_end is None else window_end
        start = end - hours * 3600
        terms = relevance_terms(ident,config)
        release_records = {
            record for plan in plans.values() if ident == 'ai-engineering'
            and plan['adapter_id'] == 'releases' for record in plan['record_ids']
        }
        source_items = {}
        for item in items:
            for channel, _, _ in item.channel_provenance:
                source_items.setdefault(channel, []).append(item)

        def period_relevant(item):
            stamp = item.published_at or item.submitted_at
            if not stamp:
                return False
            published = datetime.fromisoformat(stamp).timestamp()
            return (start <= published <= end and not _editorial_noise(item, release_records)
                    and relevant_publication(ident, config, item))

        for row in outcomes:
            eligible_by_channel = {
                channel: sorted({item.identity for item in source_items.get(channel, [])
                                 if period_relevant(item)})
                for channel in row.get('channels', [])
            }
            row['eligible_identities_by_channel'] = eligible_by_channel
            row['eligible_identities'] = sorted({identity for identities in eligible_by_channel.values()
                                                  for identity in identities})
        record(self,outcomes)
        if ident=='ai-engineering':
            from radar.discovery import proposals
            proposals(self,[item for item in items if period_relevant(item) or
                (item.external_id.startswith('hn:') and any(term.lower() in item.title.lower() for term in terms))])
        linked={'outcomes':[],'pending':0,'truncated':False,'next_at':None,'attempts':0}
        if ident=='ai-engineering':
            from radar.publications import collect_linked
            linked_items,linked=collect_linked(self,start=start,end=end)
            items.extend(linked_items)
        relevant_items = {item.identity for item in items if period_relevant(item)}
        no_new = sum(not any(period_relevant(item) for channel in row.get('channels', [])
                             for item in source_items.get(channel, [])) for row in parsed)
        return {
            'registered_channels': sum(publication_channel(ident, p) for p in plans.values()),
            'approved_relevant_channels': len(approved),
            'editorially_excluded_channels': len(excluded),
            'current_channels': len(parsed),
            'updated_channels': sum(row['attempts'] > 0 and row['state'] == 'fetched' for row in parsed),
            'no_new_publications': no_new,
            'eligible_materials': len(relevant_items),
            'unavailable_channels': counts['failed'],
            'cooldown_channels': sum(row['state'] == 'cooldown' for row in outcomes),
            'deferred_channels': counts['deferred'],
            'request_count': sum(row['attempts'] for row in outcomes)+linked['attempts'],
            'linked_publications': linked,
            'outcomes': outcomes,
        }

    def run(self, ident, sources=None, *, fixtures=False, window='primary', api_key=None, ai_transport=None, ollama_endpoint='http://127.0.0.1:11435', owned_no_cloud=False, allow_docker_host=False, on_progress=None, idempotency_key=None):
        config = self.config(ident)
        if idempotency_key is not None:
            if not isinstance(idempotency_key,str) or not idempotency_key or len(idempotency_key)>200:
                raise ValueError('invalid report idempotency key')
            previous=self.con.execute('SELECT r.id,r.markdown FROM idempotent_reports i JOIN reports r ON r.id=i.report WHERE i.request_key=?',
                                      (idempotency_key,)).fetchone()
            if previous:
                return {'report_id':previous[0],'report':previous[1]}
        windows = {'primary': config['freshness']['primary_hours'], 'catch-up': config['freshness']['unseen_extension_hours'], 'weekly': config['freshness']['weekly_days'] * 24}
        if window not in windows: raise ValueError('unknown report window')
        window_hours = windows[window]
        coverage, items = [], []
        before_attempts, before_hits = self.attempts, self.cache_hits
        if fixtures:
            items = fixture_items()
            coverage = [{'source': 'synthetic-fixtures', 'state': 'offline', 'items': len(items)}]
        else:
            self.select_channels(ident, explicit=sources is not None)
            from radar.channels import NEWSPAPER_EXCLUDED_ADAPTERS
            exclude_adapters = NEWSPAPER_EXCLUDED_ADAPTERS if ident == 'ai-engineering' else ()
            items, coverage = collect_selected(
                self, sources if sources is not None else [source for source, plan in self.plans.items()
                                                          if publication_channel(ident, plan)],
                on_progress=on_progress, exclude_adapters=exclude_adapters,
            )
            _, states = snapshot(self, coverage)
            for row in coverage:
                state = states.get(row['source'], {})
                row['next_eligible_fetch_at'] = state.get('next_eligible_fetch_at')
        if on_progress: on_progress('filtering')
        eligible = []
        reasons = {'outside_window': 0, 'undated': 0, 'excluded': 0, 'irrelevant': 0, 'already_reported': 0}
        editorial_noise = 0
        if ident == 'ai-engineering' and not fixtures:
            from radar.articles import _editorial_noise
            release_records = {
                record for plan in self.plans.values() if plan['adapter_id'] == 'releases'
                for record in plan['record_ids']
            }
        else:
            release_records = set()
        for item in items:
            fingerprint = hashlib.sha256((item.title + '\0' + item.description).encode()).hexdigest()
            if not fixtures:
                if ident == 'ai-engineering' and _editorial_noise(item, release_records):
                    editorial_noise += 1
                    reasons['excluded'] += 1
                    continue
                date = item.published_at or item.submitted_at
                if not date:
                    reasons['undated'] += 1; continue
                age = self.now() - datetime.fromisoformat(date).timestamp()
                if age < -300 or age > window_hours * 3600:
                    reasons['outside_window'] += 1; continue
                text = (item.title + ' ' + item.description).lower()
                if any(term.lower() in text for term in config['exclude']):
                    reasons['excluded'] += 1; continue
                terms=relevance_terms(ident,config)
                if not relevant_publication(ident, config, item):
                    reasons['irrelevant'] += 1; continue
                prior = self.con.execute('SELECT fingerprint FROM reported WHERE radar=? AND identity=?', (ident, item.identity)).fetchone()
                if window != 'weekly' and prior and prior[0] == fingerprint:
                    reasons['already_reported'] += 1; continue
            eligible.append(item)
        eligible = ranked_items(eligible, config['keywords'])[:min(7, config['report']['max_items'])]
        day_utc = datetime.fromtimestamp(self.now(), timezone.utc).strftime('%Y-%m-%d')
        if on_progress: on_progress('summarizing')
        bundle = parse_json(self.con.execute('SELECT bundle FROM radars WHERE id=?', (ident,)).fetchone()[0].encode())
        ai_summary = summarize_with_evidence(
            self.con, ident, eligible, day_utc=day_utc, api_key=api_key,
            ollama_endpoint=ollama_endpoint, owned_no_cloud=owned_no_cloud,
            allow_docker_host=allow_docker_host, transport=ai_transport,
            report_instructions=bundle.get('report_template', ''),
        )
        ai_mode = ai_summary['mode']
        report = render_report(eligible, config['keywords'], fixture=fixtures)
        if ai_mode != 'none':
            report = report.replace('Source metadata; no independent verification or AI summary.',
                                    'Source metadata with evidence-grounded AI summary; no independent verification.', 1)
        if ai_mode != 'none' or ai_summary.get('fallback_used'):
            report += '\n## Evidence-grounded summary\n\n'
            report += f"Mode: {ai_mode}"
            if ai_summary.get('fallback_used'):
                report += f" (extractive fallback: {ai_summary.get('fallback_reason')})"
            report += f"\n\n{ai_summary['executive_summary']}\n"
            for claim in ai_summary.get('claims', []):
                evidence_ids = ', '.join(claim.get('evidence_ids', [claim['evidence_id']]))
                report += f"- [{claim['kind']}] {claim['text']} (evidence {evidence_ids}: \"{claim['quote'][:120]}\")\n"
        context = {'sources': coverage, 'filtered': reasons, 'editorially_excluded_materials': editorial_noise, 'window': window, 'window_hours': window_hours, 'AI_mode': ai_mode, 'outbound_attempts': self.attempts - before_attempts, 'cache_hits': self.cache_hits - before_hits, 'preset_candidates': {k: len(bundle[k]['entries']) for k in ('people', 'sources', 'projects', 'discovery')}, 'scope': 'Selected reviewed endpoints only; remaining candidates not checked. One-page/detail limits may not cover the entire requested window.'}
        context['endpoint_counts'] = endpoint_counts(coverage)
        ai_config = self.ai_settings(ident)
        context.update(AI_configured_mode=ai_config['mode'], AI_model=ai_config['model'],
                       AI_status=('skipped_no_items' if not eligible else
                                  'fallback' if ai_summary.get('fallback_used') else
                                  'disabled' if ai_mode == 'none' else 'completed'))
        if ai_summary.get('fallback_used'):
            context['AI_fallback_reason'] = ai_summary.get('fallback_reason')
        context['registry_records'] = sum(context['preset_candidates'].values())
        context['associated_records'] = len({i for row in coverage for i in row.get('record_ids', [])})
        if window == 'weekly': context['recap'] = 'May include previously reported items; not a breaking-news claim.'
        report += '\nCoverage (source-level results; partial access is not no news):\n\n```json\n' + json.dumps(context, indent=2) + '\n```\n'
        if on_progress: on_progress('saving')
        # Items, report, history and reported markers commit as one unit.
        with self.con:
            self.con.execute('BEGIN IMMEDIATE')
            if idempotency_key is not None:
                previous=self.con.execute('SELECT r.id,r.markdown FROM idempotent_reports i JOIN reports r ON r.id=i.report WHERE i.request_key=?',
                                          (idempotency_key,)).fetchone()
                if previous:
                    self.con.rollback()
                    return {'report_id':previous[0],'report':previous[1]}
            added, duplicate = self.store.save(items, report, transactional=False)
            report_id = self.con.execute('SELECT last_insert_rowid()').fetchone()[0]
            self.con.execute('INSERT INTO report_runs VALUES (?,?,?)', (report_id, ident, json.dumps(coverage)))
            if idempotency_key is not None:
                self.con.execute('INSERT INTO idempotent_reports VALUES (?,?)',(idempotency_key,report_id))
            if not fixtures:
                from radar.source_checks import record
                record(self,coverage,transactional=False)
            for item in eligible if window != 'weekly' else []:
                fingerprint = hashlib.sha256((item.title + '\0' + item.description).encode()).hexdigest()
                self.con.execute('INSERT INTO reported VALUES (?,?,?) ON CONFLICT(radar,identity) DO UPDATE SET fingerprint=excluded.fingerprint', (ident, item.identity, fingerprint))
        return {'report_id': report_id, 'report': report, 'new': added, 'duplicates': duplicate, 'attempts': self.attempts - before_attempts, 'cache_hits': self.cache_hits - before_hits, 'coverage': coverage, 'items': [asdict(i) for i in eligible], 'context': context, 'ai_summary': ai_summary}

    def history(self, radar=None):
        return [{'id': row[0], 'created_at': row[1], 'radar': row[2]} for row in self.con.execute('SELECT reports.id,created_at,radar FROM reports LEFT JOIN report_runs ON reports.id=report_runs.report WHERE (? IS NULL OR radar=?) ORDER BY reports.id DESC LIMIT 100', (radar, radar))]

    def backup(self, destination):
        if destination.resolve() == self.store.path.resolve():
            raise ValueError('backup cannot overwrite database')
        fd = os.open(destination, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        target = sqlite3.connect(destination)
        try:
            self.con.backup(target)
        finally:
            target.close()

    @staticmethod
    def restore(backup_path, new_data_dir):
        src = Path(backup_path)
        dst_dir = Path(new_data_dir)
        if not src.is_file() or src.is_symlink():
            raise ValueError('backup source must be a regular file')
        dst_db = dst_dir / 'radar.sqlite3'
        if dst_dir.is_symlink():
            raise ValueError('restore destination directory must not be a symlink')
        if dst_db.exists() or dst_db.is_symlink():
            raise ValueError('restore destination database already exists; refusing overwrite')
        dst_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if dst_dir.is_symlink():
            raise ValueError('restore destination directory must not be a symlink')
        destination = dst_dir.stat()
        if (not stat.S_ISDIR(destination.st_mode) or destination.st_uid != os.getuid() or
                destination.st_mode & 0o077):
            raise ValueError('restore destination directory must be private (0700) and owned by the current user')
        src_con = sqlite3.connect(f'file:{src}?mode=ro', uri=True)
        created = False
        try:
            check = src_con.execute('PRAGMA integrity_check').fetchone()
            if not check or check[0] != 'ok':
                raise ValueError('backup failed SQLite integrity_check')
            fd = os.open(dst_db, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            created = True
            os.close(fd)
            dst_con = sqlite3.connect(dst_db)
            try:
                src_con.backup(dst_con)
            finally:
                dst_con.close()
        except BaseException:
            if created:
                dst_db.unlink(missing_ok=True)
            raise
        finally:
            src_con.close()
        return dst_db

    def prune_retention(self, *, max_items=2000, max_reports=200):
        with self.con:
            self.con.execute(
                'DELETE FROM reports WHERE id NOT IN (SELECT id FROM reports ORDER BY id DESC LIMIT ?)',
                (max_reports,),
            )
            self.con.execute(
                'DELETE FROM report_runs WHERE report NOT IN (SELECT id FROM reports)'
            )
            self.con.execute(
                'DELETE FROM observation_channels WHERE identity NOT IN '
                '(SELECT identity FROM items ORDER BY retrieved_at DESC LIMIT ?)',
                (max_items,),
            )
            self.con.execute(
                'DELETE FROM observations WHERE identity NOT IN '
                '(SELECT identity FROM items ORDER BY retrieved_at DESC LIMIT ?)',
                (max_items,),
            )
            self.con.execute(
                'DELETE FROM items WHERE identity NOT IN '
                '(SELECT identity FROM items ORDER BY retrieved_at DESC LIMIT ?)',
                (max_items,),
            )

    def fts5_available(self):
        try:
            row = self.con.execute("SELECT sqlite_compileoption_used('ENABLE_FTS5')").fetchone()
            return bool(row and row[0])
        except sqlite3.Error:
            return False

    def ai_settings(self, ident='ai-engineering'):
        return get_ai_settings(self.con, ident)

    def configure_ai(self, ident='ai-engineering', **kwargs):
        self.config(ident)
        return configure_ai_settings(self.con, ident, **kwargs)

    def deliver(self, report_id, chat_id, *, consent=False, token=None, transport=None):
        row = self.con.execute('SELECT markdown FROM reports WHERE id=?', (report_id,)).fetchone()
        if row is None:
            raise ValueError('unknown report')
        now_iso = datetime.fromtimestamp(self.now(), timezone.utc).isoformat()
        return deliver_telegram(
            self.con,
            report_id=report_id,
            chat_id=chat_id,
            text=row[0],
            token=token,
            consent=consent,
            now_iso=now_iso,
            transport=transport,
        )
