import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class InstallationSupportClaimsTests(unittest.TestCase):
    def test_installation_docs_distinguish_smoke_evidence_from_supported_targets(self):
        docs = (ROOT / 'docs' / 'installation.md').read_text()

        self.assertIn('macOS 26.6.2 arm64 (Darwin 25.6.0, Python 3.14.7, uv 0.12.7)', docs)
        self.assertIn('Clean Git checkout and versioned source release archive `OpenRadar-0.1.0.tar.gz`', docs)
        self.assertIn('Launcher smoke check only.', docs)
        self.assertIn('No full native release certification.', docs)
        self.assertIn('Ubuntu 24.04.5 x86_64', docs)
        self.assertIn('CI launcher smoke only.', docs)
        self.assertIn('No full native release certification.', docs)
        self.assertIn('CI clean Git clone and versioned source release archive `OpenRadar-0.1.0.tar.gz`', docs)
        self.assertIn('| Other Linux and macOS/architecture combinations |', docs)
        self.assertIn('| Unverified. |', docs)
        self.assertIn('| Published release archive |', docs)
        self.assertIn('not published as a GitHub release', docs)


if __name__ == '__main__':
    unittest.main()
