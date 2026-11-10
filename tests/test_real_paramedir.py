"""Optional acceptance test using the installed, real Paraver numerical renderer.

The tiny trace below is a deliberately authored test fixture, not measured data.
The CFG is the supplied Paraver CUDA configuration, not a fake renderer response.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(os.environ.get('PA_VAULT_BIN', ROOT / 'build/pa-vault'))
PARAMEDIR = shutil.which(os.environ.get('PARAMEDIR', 'paramedir'))


@unittest.skipUnless(PARAMEDIR, 'real paramedir is not installed')
class RealParamedir(unittest.TestCase):
    def test_cfg_to_real_numeric_artifacts_and_revisions(self):
        with tempfile.TemporaryDirectory(prefix='pa-real-', dir=os.environ.get('TMPDIR')) as tmp:
            root = Path(tmp)
            trace = root / 'tiny.prv'
            trace.write_text('#Paraver (01/01/2026 at 00:00):1000_ns:0:1:1(1:1)\n'
                             '2:0:1:1:1:100:63000006:14\n'
                             '2:0:1:1:1:800:63000006:0\n')
            trace.with_suffix('.pcf').write_text('DEFAULT_OPTIONS\n\nLEVEL THREAD\nUNITS NANOSEC\n'
                                                '\nEVENT_TYPE\n0 63000006 CUDA kernel execution\n'
                                                'VALUES\n0 End\n14 Test kernel\n')
            cfg = ROOT / 'wxparaver-4.12-carm/src/paraver-cfgs/CUDA/cuda_kernel.cfg'
            vault = root / 'vault'

            def cli(*args):
                result = subprocess.run([str(CLI), '--vault', str(vault), *map(str, args)],
                                        capture_output=True, text=True, timeout=90)
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)

            evidence = cli('capture', '--title', 'Authored CUDA test fixture', '--trace', trace,
                           '--cfg', cfg, '--hint', 'GPU efficiency', '--group', 'Kernel structure')
            generated = cli('regenerate', evidence['id'], '--paramedir', PARAMEDIR)
            view = generated['views'][0]
            self.assertEqual(view['provenance']['exit_code'], 0)
            self.assertIn('paraver', view['provenance']['version'].lower())
            outputs = [vault / item['path'] for item in view['artifacts']]
            self.assertTrue(outputs)
            self.assertTrue(any(p.suffix == '.csv' and p.stat().st_size > 0 for p in outputs))
            self.assertTrue(any('14' in p.read_text() for p in outputs))
            self.assertEqual(cli('show', evidence['id']), generated)
            self.assertGreaterEqual(len(cli('history', evidence['id'])), 2)
            self.assertTrue(cli('verify')['ok'])


if __name__ == '__main__':
    unittest.main()
