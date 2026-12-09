import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import evaluate_newspaper_local as evaluation


class FakeServer:
    endpoint = 'http://127.0.0.1:11436'

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class LocalEditorialEvaluationTests(unittest.TestCase):
    def test_default_mode_reports_full_corpus_and_starts_no_model(self):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['evaluate_newspaper_local.py']), \
                patch.object(evaluation, 'OwnedOllamaServer') as server, \
                patch.object(evaluation, '_call_provider') as generate, \
                contextlib.redirect_stdout(output):
            evaluation.main()

        result = json.loads(output.getvalue())
        self.assertEqual(result['mode'], 'offline_inventory_only')
        self.assertEqual(result['cases'], 9)
        self.assertEqual(result['planned_generations'], 18)
        self.assertEqual(result['generations_per_pass'], 4)
        self.assertEqual(result['max_charged_attempts'], 60)
        self.assertEqual(result['max_attempts_per_unit'], 2)
        self.assertEqual(result['max_duration_seconds'], 3600)
        self.assertEqual(result['models_started'], 0)
        server.assert_not_called()
        generate.assert_not_called()

    def test_fixed_corpus_is_chunked_to_at_most_four_calls_per_pass(self):
        corpus = json.loads((evaluation.ROOT / 'evals/newspaper_heldout.json').read_text())['cases']
        passes = list(evaluation._case_passes(corpus))
        self.assertEqual([len(group) for group in passes], [2, 2, 2, 2, 1])
        self.assertEqual([case['id'] for group in passes for case in group],
                         [case['id'] for case in corpus])
        self.assertTrue(all(len(group) * len(evaluation.PROFILES) <= 4 for group in passes))

    def test_full_opt_in_run_records_identity_bounds_and_incomplete_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            models = root / 'models'
            (models / 'manifests').mkdir(parents=True)
            (models / 'blobs').mkdir()
            output = root / 'comparison.json'
            argv = ['evaluate_newspaper_local.py', '--run-local', '--models-dir', str(models),
                    '--output', str(output)]
            calls = []

            def generate(provider, model, prompt, **kwargs):
                calls.append({'provider': provider, 'model': model, 'timeout': kwargs['timeout_seconds']})
                return '{"synthetic": true}'

            with patch.object(sys, 'argv', argv), \
                    patch.object(evaluation, '_revision', return_value='a' * 40), \
                    patch.object(evaluation, 'OwnedOllamaServer', FakeServer), \
                    patch.object(evaluation, 'verify_local_ollama_model',
                                 return_value={'model': 'qwen3.5:4b', 'digest': 'sha256:test'}), \
                    patch.object(evaluation, '_call_provider', side_effect=generate), \
                    patch.object(evaluation, 'validate_grounded_output', return_value={'ok': True}), \
                    patch.object(evaluation.time, 'monotonic', return_value=100.0), \
                    contextlib.redirect_stdout(io.StringIO()):
                evaluation.main()

            record = json.loads(output.read_text())
            self.assertEqual(len(calls), 18)
            self.assertTrue(all(0 < call['timeout'] <= 60 for call in calls))
            self.assertTrue(all(result['output_sha256'] == 'sha256:' + hashlib.sha256(
                b'{"synthetic": true}').hexdigest() for result in record['results']))
            self.assertEqual(record['code_revision'], 'a' * 40)
            self.assertEqual(record['profile_schema_version'], 'newspaper-local-comparison-v1')
            self.assertEqual(record['model_weight_digest'], 'sha256:test')
            self.assertEqual(record['corpus_case_count'], 9)
            self.assertEqual(record['language'], 'ru')
            self.assertEqual(record['charged_attempts'], 18)
            self.assertEqual(record['incomplete_case_ids'], [])
            self.assertEqual(record['acceptance_decision'], 'not_evaluated')
            self.assertEqual(record['quality_status'], 'unverified')
            self.assertTrue(record['human_review_required'])

    def test_local_run_requires_explicit_model_store_and_output(self):
        with patch.object(sys, 'argv', ['evaluate_newspaper_local.py', '--run-local']), \
                patch.object(evaluation, 'OwnedOllamaServer') as server, \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            evaluation.main()
        server.assert_not_called()

    def test_existing_output_cannot_be_overwritten_or_used_to_resume(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            models = root / 'models'
            models.mkdir()
            output = root / 'existing.json'
            output.write_text('{}')
            with patch.object(sys, 'argv', ['evaluate_newspaper_local.py', '--run-local',
                    '--models-dir', str(models), '--output', str(output)]), \
                    patch.object(evaluation, 'OwnedOllamaServer') as server, \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                evaluation.main()
            server.assert_not_called()
            self.assertEqual(output.read_text(), '{}')

    def test_partial_case_selection_is_not_supported(self):
        with patch.object(sys, 'argv', ['evaluate_newspaper_local.py', '--run-local', '--max-cases', '2']), \
                patch.object(evaluation, 'OwnedOllamaServer') as server, \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            evaluation.main()
        server.assert_not_called()


if __name__ == '__main__':
    unittest.main()
