"""Offline by default; local comparison requires explicit opt-in.

Only installed model weights and the synthetic held-out corpus are used. The
runner processes the complete fixed corpus in bounded passes, retains partial
records, and never claims editorial acceptance or semantic quality.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

from radar.core import Item
from radar.inference import (OwnedOllamaServer, _call_provider, _inference_prompt,
                             build_evidence_bundle, validate_grounded_output,
                             verify_local_ollama_model)

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ('baseline', 'editorial')
CALLS_PER_PASS = 4
MAX_CHARGED_ATTEMPTS = 60
MAX_ATTEMPTS_PER_UNIT = 2
MAX_DURATION_SECONDS = 60 * 60
CALL_TIMEOUT_SECONDS = 60


def _digest(value):
    packed = json.dumps(value, ensure_ascii=False, sort_keys=True,
                        separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(packed).hexdigest()


def _case_passes(cases):
    """Two cases and two prompt profiles make at most four calls per pass."""
    cases_per_pass = CALLS_PER_PASS // len(PROFILES)
    for start in range(0, len(cases), cases_per_pass):
        yield cases[start:start + cases_per_pass]


def _revision():
    result = subprocess.run(
        ['git', 'rev-parse', '--verify', 'HEAD'], cwd=ROOT,
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
        timeout=5, check=True,
    )
    revision = result.stdout.strip().lower()
    if len(revision) != 40 or any(char not in '0123456789abcdef' for char in revision):
        raise ValueError('exact checked-out code revision is unavailable')
    return revision


def _incomplete_cases(cases, results):
    completed = set()
    for case_id in {row['case'] for row in results}:
        profiles = {row['profile'] for row in results if row['case'] == case_id}
        if profiles == set(PROFILES):
            completed.add(case_id)
    return [case['id'] for case in cases if case['id'] not in completed]


def _write_record(path, record, cases, started):
    record['elapsed_seconds'] = round(time.monotonic() - started, 3)
    record['incomplete_case_ids'] = _incomplete_cases(cases, record['results'])
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-local', action='store_true')
    parser.add_argument('--models-dir', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    corpus = json.loads((ROOT / 'evals/newspaper_heldout.json').read_text(encoding='utf-8'))
    cases = corpus['cases']
    planned_calls = len(cases) * len(PROFILES)
    if not args.run_local:
        print(json.dumps({
            'mode': 'offline_inventory_only', 'cases': len(cases),
            'planned_generations': planned_calls, 'generations_per_pass': CALLS_PER_PASS,
            'max_charged_attempts': MAX_CHARGED_ATTEMPTS,
            'max_attempts_per_unit': MAX_ATTEMPTS_PER_UNIT,
            'max_duration_seconds': MAX_DURATION_SECONDS, 'models_started': 0,
        }))
        return
    if not args.models_dir or not args.output:
        parser.error('explicit models-dir and output required for local evaluation')
    if args.output.exists():
        parser.error('output must be a new path; evaluation records cannot be overwritten or resumed')
    if not args.models_dir.is_dir():
        parser.error('existing local model store required')
    if any(not (args.models_dir / name).is_dir() for name in ('manifests', 'blobs')):
        parser.error('existing local model store required')
    try:
        revision = _revision()
    except (OSError, subprocess.SubprocessError, ValueError):
        parser.error('evaluation requires an exact checked-out Git revision')

    started_at = datetime.now(timezone.utc).isoformat()
    started = time.monotonic()
    deadline = started + MAX_DURATION_SECONDS
    results = []
    failures = []
    record = {
        'schema_version': 1,
        'mode': 'local_prompt_comparison',
        'synthetic': True,
        'code_revision': revision,
        'profile_schema_version': 'newspaper-local-comparison-v1',
        'model_name': 'qwen3.5:4b',
        'provider': 'local',
        'model_weight_digest': None,
        'corpus_digest': _digest(corpus),
        'corpus_case_count': len(cases),
        'language': 'ru',
        'started_at': started_at,
        'elapsed_seconds': 0.0,
        'charged_attempts': 0,
        'max_charged_attempts': MAX_CHARGED_ATTEMPTS,
        'max_calls_per_pass': CALLS_PER_PASS,
        'max_attempts_per_unit': MAX_ATTEMPTS_PER_UNIT,
        'max_duration_seconds': MAX_DURATION_SECONDS,
        'failures': failures,
        'incomplete_case_ids': [case['id'] for case in cases],
        'results': results,
        'human_review_required': True,
        'quality_status': 'unverified',
        'acceptance_decision': 'not_evaluated',
        'validation_scope': 'Synthetic prompt comparison only; does not establish semantic quality.',
    }
    try:
        with args.output.open('x', encoding='utf-8') as output:
            output.write(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
    except OSError:
        parser.error('output must be a new writable file path')

    try:
        with tempfile.TemporaryDirectory(prefix='openradar-evaluation-') as temporary:
            store = Path(temporary)
            for name in ('manifests', 'blobs'):
                target = args.models_dir / name
                (store / name).symlink_to(target.resolve(), target_is_directory=True)

            with OwnedOllamaServer(store, port=11436) as server:
                verified = verify_local_ollama_model(
                    server.endpoint, 'qwen3.5:4b', owned_no_cloud=True)
                record['model_weight_digest'] = verified['digest']
                for pass_number, pass_cases in enumerate(_case_passes(cases), start=1):
                    pass_attempts = 0
                    for case in pass_cases:
                        item = Item('synthetic-heldout', 'https://example.org/' + case['id'],
                                    case['title'], description=case['text'])
                        evidence = build_evidence_bundle([item])
                        for profile in PROFILES:
                            if (time.monotonic() >= deadline or
                                    record['charged_attempts'] >= MAX_CHARGED_ATTEMPTS or
                                    pass_attempts >= CALLS_PER_PASS):
                                break
                            unit = f"{case['id']}:{profile}"
                            record.setdefault('attempts_per_unit', {})
                            attempts = record['attempts_per_unit'].get(unit, 0)
                            if attempts >= MAX_ATTEMPTS_PER_UNIT:
                                failures.append({'unit': unit, 'code': 'attempt_limit_reached'})
                                continue

                            baseline = (
                                'Summarize this source in Russian. Return JSON with executive_summary and '
                                'claims containing evidence_id, quote, kind and text. Do not invent facts.\n' +
                                json.dumps(evidence)
                            )
                            prompt = (_inference_prompt(evidence, language='ru')
                                      if profile == 'editorial' else baseline)
                            began = time.monotonic()
                            remaining = max(0.0, deadline - began)
                            timeout = min(CALL_TIMEOUT_SECONDS, remaining)
                            if timeout <= 0:
                                break
                            record['attempts_per_unit'][unit] = attempts + 1
                            record['charged_attempts'] += 1
                            pass_attempts += 1
                            try:
                                raw = _call_provider(
                                    'local', 'qwen3.5:4b', prompt,
                                    ollama_endpoint=server.endpoint,
                                    timeout_seconds=timeout,
                                )
                                try:
                                    parsed = validate_grounded_output(raw, evidence, language='ru')
                                    error = None
                                except (ValueError, KeyError, TypeError):
                                    parsed, error = None, 'grounding_or_language_validation_failed'
                                result = {'case': case['id'], 'profile': profile, 'raw': raw,
                                          'parsed': parsed, 'validated': parsed is not None,
                                          'error': error}
                                result['output_sha256'] = 'sha256:' + hashlib.sha256(
                                    raw.encode('utf-8')).hexdigest()
                                if error:
                                    failures.append({'unit': unit, 'code': error})
                            except (ValueError, OSError):
                                result = {'case': case['id'], 'profile': profile,
                                          'validated': False, 'error': 'local_generation_failed'}
                                failures.append({'unit': unit, 'code': 'local_generation_failed'})
                            result['duration_seconds'] = round(time.monotonic() - began, 3)
                            result['attempt'] = record['attempts_per_unit'][unit]
                            result['pass'] = pass_number
                            results.append(result)
                            _write_record(args.output, record, cases, started)
                            print(json.dumps({key: value for key, value in result.items()
                                              if key not in ('raw', 'parsed')}), flush=True)
                        if (time.monotonic() >= deadline or
                                record['charged_attempts'] >= MAX_CHARGED_ATTEMPTS or
                                pass_attempts >= CALLS_PER_PASS):
                            break
                    _write_record(args.output, record, cases, started)
                    if (time.monotonic() >= deadline or
                            record['charged_attempts'] >= MAX_CHARGED_ATTEMPTS):
                        break
    except (ValueError, OSError):
        failures.append({'stage': 'local_model_setup', 'code': 'local_setup_failed'})
        _write_record(args.output, record, cases, started)
        raise

    _write_record(args.output, record, cases, started)


if __name__ == '__main__':
    main()
