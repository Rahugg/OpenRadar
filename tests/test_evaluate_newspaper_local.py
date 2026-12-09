import contextlib
import io
import json
import sys
import unittest
from unittest.mock import patch

from scripts import evaluate_newspaper_local


class LocalEditorialEvaluationTests(unittest.TestCase):
    def test_default_mode_only_reports_offline_inventory(self):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['evaluate_newspaper_local.py', '--max-cases', '2']), \
                patch.object(evaluate_newspaper_local, 'OwnedOllamaServer') as server, \
                patch.object(evaluate_newspaper_local, '_call_provider') as generate, \
                contextlib.redirect_stdout(output):
            evaluate_newspaper_local.main()

        self.assertEqual(json.loads(output.getvalue()), {
            'mode': 'offline_inventory_only',
            'cases': 9,
            'planned_generations': 4,
            'models_started': 0,
        })
        server.assert_not_called()
        generate.assert_not_called()

    def test_local_run_requires_explicit_model_store_and_output(self):
        with patch.object(sys, 'argv', ['evaluate_newspaper_local.py', '--run-local']), \
                patch.object(evaluate_newspaper_local, 'OwnedOllamaServer') as server, \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            evaluate_newspaper_local.main()

        server.assert_not_called()

    def test_invalid_case_bound_fails_before_starting_model(self):
        with patch.object(sys, 'argv', ['evaluate_newspaper_local.py', '--run-local', '--max-cases', '10']), \
                patch.object(evaluate_newspaper_local, 'OwnedOllamaServer') as server, \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            evaluate_newspaper_local.main()

        server.assert_not_called()


if __name__ == '__main__':
    unittest.main()
