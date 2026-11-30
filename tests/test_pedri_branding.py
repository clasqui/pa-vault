"""Public PEDRI identity and backwards-compatible vault selection."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get('PEDRI_BIN', ROOT / 'build/pedri'))
NAME = 'Performance Evidence Documentation, Reasoning, and Insight'


class PedriBrandingTests(unittest.TestCase):
    def test_browser_identity(self):
        html = (ROOT / 'web/index.html').read_text()
        self.assertIn('<title>PEDRI', html)
        self.assertIn(NAME, html)
        self.assertNotIn('PA Vault', html)

    def test_cli_identity_without_creating_a_vault(self):
        for option in ('--help', '--version'):
            with self.subTest(option=option), tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as folder:
                result = subprocess.run([str(BIN), option], cwd=folder, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                identity = json.loads(result.stdout)
                self.assertEqual(identity['name'], 'PEDRI')
                self.assertEqual(identity['description'], NAME)
                self.assertEqual(list(Path(folder).iterdir()), [])

    def test_vault_selection_and_legacy_compatibility(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as folder:
            cwd = Path(folder)
            env = {k: v for k, v in os.environ.items() if k not in ('PEDRI_HOME', 'PA_VAULT_HOME')}

            def init(extra=(), settings=None):
                result = subprocess.run([str(BIN), *extra, 'init'], cwd=cwd,
                                        env=dict(env, **(settings or {})), capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                return Path(json.loads(result.stdout)['vault'])

            self.assertEqual(init(), cwd / 'pedri-data')
            self.assertEqual(init(settings={'PA_VAULT_HOME': str(cwd / 'legacy-env')}), cwd / 'legacy-env')
            settings = {'PA_VAULT_HOME': str(cwd / 'legacy-env'), 'PEDRI_HOME': str(cwd / 'new-env')}
            self.assertEqual(init(settings=settings), cwd / 'new-env')
            self.assertEqual(init(('--vault', str(cwd / 'explicit')), settings), cwd / 'explicit')
            (cwd / 'pedri-data').rename(cwd / 'pa-vault-data')
            self.assertEqual(init(), cwd / 'pa-vault-data')
            (cwd / 'pedri-data').mkdir()
            self.assertEqual(init(), cwd / 'pedri-data')


if __name__ == '__main__':
    unittest.main()
