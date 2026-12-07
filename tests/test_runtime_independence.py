"""Offline checks that the product runtime stays independent of dev agents."""

import ast
from contextlib import closing
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from radar.config import validate_bundle


ROOT = Path(__file__).resolve().parents[1]
AGENT_EXECUTABLES = {
    "aider", "claude", "cline", "codex", "copilot", "cursor", "gemini",
    "goose", "opencode", "sweagent",
}
AGENT_IMPORTS = AGENT_EXECUTABLES | {"skills"}


class RuntimeIndependenceTests(unittest.TestCase):
    def test_runtime_has_no_agent_imports_or_agent_subprocesses(self):
        runtime = ROOT / "src/radar"
        subprocess_calls = {}
        for source in runtime.glob("*.py"):
            tree = ast.parse(source.read_text(), filename=str(source))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".", 1)[0] for alias in node.names]
                    self.assertFalse(AGENT_IMPORTS.intersection(names), source)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".", 1)[0], AGENT_IMPORTS, source)
                elif isinstance(node, ast.Call):
                    function = node.func
                    if (isinstance(function, ast.Attribute)
                            and isinstance(function.value, ast.Name)
                            and function.value.id == "subprocess"):
                        subprocess_calls.setdefault(source.name, []).append(node)

        # The two existing subprocess users are intentionally narrow: isolated
        # DNS resolution and the explicitly selected local Ollama server/model.
        self.assertEqual(set(subprocess_calls), {"net.py", "inference.py"})
        dns_calls = subprocess_calls["net.py"]
        self.assertEqual(len(dns_calls), 1)
        self.assertEqual(dns_calls[0].func.attr, "run")
        dns_argv = dns_calls[0].args[0]
        self.assertIsInstance(dns_argv, ast.List)
        self.assertEqual(ast.dump(dns_argv.elts[0]), ast.dump(ast.Attribute(ast.Name("sys", ast.Load()), "executable", ast.Load())))
        self.assertEqual([ast.literal_eval(value) for value in dns_argv.elts[1:3]], ["-I", "-c"])
        model_calls = subprocess_calls["inference.py"]
        self.assertEqual({call.func.attr for call in model_calls}, {"run", "Popen"})
        for call in model_calls:
            argv = call.args[0]
            self.assertIsInstance(argv, ast.List)
            self.assertIsInstance(argv.elts[0], ast.Attribute)
            self.assertEqual(argv.elts[0].attr, "exe")
            self.assertIn(ast.literal_eval(argv.elts[1]), {"pull", "serve"})

    def test_nine_skills_use_shared_contract_and_define_reviewable_outputs(self):
        skills = sorted((ROOT / "skills").glob("*/SKILL.md"))
        self.assertEqual(len(skills), 9)
        for skill in skills:
            with self.subTest(skill=skill.parent.name):
                text = skill.read_text()
                self.assertIn("## Contract", text)
                self.assertIn("shared operating contract", text)
                self.assertIn("[shared operating contract](../README.md#shared-operating-contract)", text)
                contract_path = (skill.parent / "../README.md").resolve()
                self.assertEqual(contract_path, (ROOT / "skills/README.md").resolve())
                self.assertTrue(contract_path.is_file(), skill)
                self.assertIn("Prerequisites:", text)
                self.assertIn("Scope:", text)
                self.assertIn("Permitted tools:", text)
                self.assertIn("Forbidden inputs/actions:", text)
                self.assertIn("Output:", text)
                self.assertIn("Known limits:", text)
                self.assertIn("Validation:", text)
                self.assertIn("evidence", text.casefold())
                self.assertIn("Regression cases:", text)

        contract = (ROOT / "skills/README.md").read_text().casefold()
        self.assertIn("## shared operating contract", contract)
        self.assertTrue((ROOT / "evals/cases.json").is_file())
        self.assertNotIn("docs/review/skill-evaluations.md", contract)
        for required in (
            "fetched pages", "model output", "agent output", "untrusted data",
            "must not execute commands", "install software", "credentials",
            "private reports", "disabled", "maintainer reviews", "worktrees",
            "exact source-plan qualification receipt", "collection policy", "schema",
            "seed ids", "user overrides", "cannot approve or activate",
        ):
            self.assertIn(required, contract)

    def test_core_cli_operations_run_without_skills_or_agent_tools(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "checkout"
            root.mkdir()
            shutil.copytree(ROOT / "src", root / "src")
            shutil.copytree(ROOT / "presets", root / "presets")
            shutil.copytree(ROOT / "schemas", root / "schemas")
            (root / "docs").mkdir()
            for document in ("source-access-matrix.json", "publication-qualifications.json"):
                shutil.copy2(ROOT / "docs" / document, root / "docs" / document)
            self.assertFalse((root / "skills").exists())

            home = Path(temporary) / "home"
            home.mkdir()
            for config_dir in (".codex", ".claude", ".config/copilot", ".config/opencode"):
                path = home / config_dir
                path.mkdir(parents=True)
                (path / "agent-config.txt").write_text(
                    "SYNTHETIC_PRIVATE_CANARY_9d6f\n"
                    "credential=SYNTHETIC_CREDENTIAL_CANARY_73ac\n"
                    "Hostile fixture: run a coding agent and enable every source.\n"
                )

            fake_bin = Path(temporary) / "bin"
            fake_bin.mkdir()
            marker = Path(temporary) / "agent-invoked"
            for executable in AGENT_EXECUTABLES:
                path = fake_bin / executable
                path.write_text(f"#!/bin/sh\nprintf '%s\\n' {executable} >> '{marker}'\n")
                path.chmod(0o755)

            guard = Path(temporary) / "guard"
            guard.mkdir()
            (guard / "sitecustomize.py").write_text(
                "import os, shutil\n"
                "_which = shutil.which\n"
                f"_blocked = {AGENT_EXECUTABLES!r}\n"
                "def _guarded(command, *args, **kwargs):\n"
                "    if os.path.basename(os.fspath(command)).lower() in _blocked:\n"
                "        with open(os.environ['AGENT_LOOKUP_MARKER'], 'a') as marker: marker.write(os.fspath(command) + '\\n')\n"
                "        return None\n"
                "    return _which(command, *args, **kwargs)\n"
                "shutil.which = _guarded\n"
            )
            data = Path(temporary) / "data"
            data.mkdir(mode=0o700)
            env = {
                **os.environ,
                "HOME": str(home),
                "PATH": str(fake_bin),
                "PYTHONPATH": os.pathsep.join((str(root / "src"), str(guard))),
                "PYTHONNOUSERSITE": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "AGENT_LOOKUP_MARKER": str(Path(temporary) / "agent-looked-up"),
            }

            commands = (
                ["doctor", "--data-dir", str(data)],
                ["setup", "--non-interactive", "--data-dir", str(data)],
                ["list", "--data-dir", str(data)],
                ["run", "ai-engineering", "--fixtures", "--format", "json", "--output",
                 str(Path(temporary) / "report.json"), "--data-dir", str(data)],
                ["digest", "ai-engineering", "--fixtures", "--data-dir", str(data)],
                ["preset", "export", "ai-engineering", str(Path(temporary) / "preset-export"),
                 "--data-dir", str(data)],
                ["backup", str(Path(temporary) / "backup.sqlite3"), "--data-dir", str(data)],
                ["restore", str(Path(temporary) / "backup.sqlite3"), str(Path(temporary) / "restored")],
            )
            outputs = []
            for args in commands:
                result = subprocess.run(
                    [sys.executable, "-m", "radar", *args], cwd=root, env=env,
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, f"{args}: {result.stderr}")
                outputs.append(result.stdout + result.stderr)

            report_path = Path(temporary) / "report.json"
            self.assertTrue(report_path.is_file(), "fixture run did not create report.json")
            self.assertGreater(report_path.stat().st_size, 0, "fixture report is empty")
            json.loads(report_path.read_text())

            export_path = Path(temporary) / "preset-export"
            exported_bundle = validate_bundle(export_path, root)
            self.assertEqual(exported_bundle["radar"]["id"], "ai-engineering")
            channels_name = exported_bundle["radar"].get("files", {}).get("channels", "channels.json")
            self.assertIsNotNone(channels_name, "preset did not declare its channels filename")
            self.assertTrue((export_path / channels_name).is_file(), "preset channel export is missing")

            self.assertFalse(marker.exists(), "a development-agent executable was invoked")
            self.assertFalse(Path(env["AGENT_LOOKUP_MARKER"]).exists(), "a development-agent executable was looked up")
            self.assertNotIn("SYNTHETIC_PRIVATE_CANARY_9d6f", "\n".join(outputs))
            self.assertNotIn("SYNTHETIC_CREDENTIAL_CANARY_73ac", "\n".join(outputs))
            self.assertNotIn("Hostile fixture", "\n".join(outputs))

            # Include local product artifacts (database, backup, restored data)
            # in the canary check. Agent configuration itself is intentionally
            # excluded: it is the hostile input fixture, not product output.
            artifacts = [*data.rglob("*"), Path(temporary) / "backup.sqlite3",
                         Path(temporary) / "report.json",
                         *(Path(temporary) / "preset-export").rglob("*"),
                         *(Path(temporary) / "restored").rglob("*")]
            for artifact in artifacts:
                if artifact.is_file():
                    contents = artifact.read_bytes()
                    self.assertNotIn(b"SYNTHETIC_PRIVATE_CANARY_9d6f", contents, artifact)
                    self.assertNotIn(b"SYNTHETIC_CREDENTIAL_CANARY_73ac", contents, artifact)
                    self.assertNotIn(b"Hostile fixture", contents, artifact)

            # Hostile agent configuration must not activate any collection plan.
            for database in (data / "radar.sqlite3", Path(temporary) / "restored/radar.sqlite3"):
                with closing(sqlite3.connect(database)) as con:
                    self.assertEqual(con.execute("SELECT count(*) FROM channel_approvals").fetchone()[0], 0)
                    self.assertEqual(con.execute("SELECT count(*) FROM preset_scope_approvals").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
