"""End-to-end analysis-container acceptance with the actual numerical renderer.

All transfers are explicitly authored fixtures, not application measurements.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from numerical_fixture import ROOT, make_transfer_fixture

CLI = Path(os.environ.get('PA_VAULT_BIN', ROOT / 'build/pa-vault'))
CUSTOM_RENDERER = ROOT / 'build-custom/install/bin/paramedir'
PARAMEDIR = shutil.which(os.environ.get('PARAMEDIR', str(CUSTOM_RENDERER) if CUSTOM_RENDERER.exists() else 'paramedir'))


class AnalysisWorkflow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='pa-analysis-workflow-', dir=os.environ.get('TMPDIR'))
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / 'vault'

    def cli(self, *args, ok=True):
        result = subprocess.run([str(CLI), '--vault', str(self.vault), *map(str, args)],
                                capture_output=True, text=True, timeout=120)
        if not ok:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            return result
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def analysis(self, title):
        return self.cli('analysis', 'create', '--title', title, '--code-name', 'Authored transfer code',
                        '--programming-model', 'MPI + CUDA', '--execution-environment', 'Test environment')

    def test_recommendation_is_a_shared_analysis_conclusion_not_an_evidence_field(self):
        a = self.analysis('Application analysis')
        e1 = self.cli('create', '--analysis', a['id'], '--title', 'Serialization observation')
        e2 = self.cli('create', '--analysis', a['id'], '--title', 'Transfer structure')
        r = self.cli('recommendation', 'create', '--analysis', a['id'], '--title', 'Overlap transfers',
                     '--notes', 'Supported by both observations', '--evidences', e1['id'] + ',' + e2['id'])
        self.assertEqual(r['analysis_id'], a['id'])
        self.assertCountEqual(r['evidence_ids'], [e1['id'], e2['id']])
        self.cli('delete', e1['id'], '--analysis', a['id'], ok=False)
        self.cli('edit', r['id'], '--type', 'recommendation', '--analysis', a['id'], '--evidences', e2['id'])
        self.cli('delete', e1['id'], '--analysis', a['id'])
        self.assertTrue(self.cli('verify', '--analysis', a['id'])['ok'])

    def test_application_metadata_does_not_capture_experiment_settings(self):
        a = self.analysis('Application metadata')
        self.assertEqual(a['code_name'], 'Authored transfer code')
        self.assertEqual(a['programming_model'], 'MPI + CUDA')
        self.assertEqual(a['execution_environment'], 'Test environment')
        for field in ['cores', 'compiler', 'compilation_flags', 'rank_count']:
            self.assertNotIn(field, a)
        self.cli('edit', a['id'], '--type', 'analysis', '--execution-environment', 'Other machine')
        self.assertEqual(self.cli('show', a['id'], '--type', 'analysis')['execution_environment'], 'Other machine')

    @unittest.skipUnless(PARAMEDIR, 'Actual paramedir needed for numerical analysis workflow')
    def test_two_experiments_and_two_findings_support_one_recommendation(self):
        a = self.analysis('Transfer analysis')
        table_trace, table_cfg = make_transfer_fixture(self.root / 'table')
        t1, c1 = make_transfer_fixture(self.root / 'scalar-one', scalar=True)
        t2, c2 = make_transfer_fixture(self.root / 'scalar-two', scalar=True, factor=2)
        inputs = [table_trace, table_cfg, t1, c1, t2, c2]
        before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
        table = self.cli('capture', '--analysis', a['id'], '--title', 'Transfer structure',
                         '--hint', 'Communication efficiency', '--group', 'Data movement',
                         '--trace', table_trace, '--cfg', table_cfg, '--kind', 'histogram',
                         '--result', 'table', '--presentation', 'table')
        table = self.cli('regenerate', table['id'], '--analysis', a['id'], '--paramedir', PARAMEDIR)
        self.assertEqual(table['views'][0]['numerical']['tables'][0]['rows'][0]['values'], [4096, 2048])
        comparison = self.cli('capture', '--analysis', a['id'], '--title', 'Experiment comparison',
                              '--hint', 'Communication efficiency', '--group', 'Data movement',
                              '--trace', t1, '--cfg', c1, '--kind', 'histogram', '--result', 'scalar',
                              '--label', 'Experiment one', '--metric', 'Transfer volume', '--unit', 'bytes')
        comparison = self.cli('capture', '--analysis', a['id'], '--title', 'Experiment two',
                              '--evidence', comparison['id'], '--trace', t2, '--cfg', c2,
                              '--kind', 'histogram', '--result', 'scalar', '--label', 'Experiment two',
                              '--metric', 'Transfer volume', '--unit', 'bytes')
        self.cli('regenerate', comparison['id'], '--analysis', a['id'], '--paramedir', PARAMEDIR)
        result = self.cli('compare', comparison['id'], '--analysis', a['id'])
        self.assertEqual([row['value'] for row in result['rows']], [4096, 8192])
        rec = self.cli('recommendation', 'create', '--analysis', a['id'], '--title', 'Reduce transferred volume',
                       '--notes', 'Supported by categorical structure and cross-experiment comparison',
                       '--evidences', table['id'] + ',' + comparison['id'])
        b = self.analysis('Separate application analysis')
        other = self.cli('create', '--analysis', b['id'], '--title', 'Unrelated finding',
                         '--hint', 'Communication efficiency', '--group', 'Data movement')
        self.cli('edit', rec['id'], '--analysis', a['id'], '--type', 'recommendation',
                 '--evidences', table['id'] + ',' + other['id'], ok=False)
        self.assertCountEqual(self.cli('show', rec['id'], '--analysis', a['id'], '--type', 'recommendation')['evidence_ids'],
                              [table['id'], comparison['id']])
        exported = self.cli('export', '--analysis', a['id'])
        self.assertCountEqual([e['id'] for e in exported['evidence']], [table['id'], comparison['id']])
        self.assertEqual([r['id'] for r in exported['recommendations']], [rec['id']])
        self.assertTrue(self.cli('verify', '--analysis', a['id'])['ok'])
        self.assertEqual(before, {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs})


if __name__ == '__main__':
    unittest.main()
